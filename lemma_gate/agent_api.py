"""JSON interface for an agent that writes assertions.

    propose_sva -> evaluate_tuning -> counterexample_feedback -> (repeat)
                                                    -> seal_held_out_grade

The agent only proposes text. Every verdict comes from the tools. The agent sees
the design as a black box: of a surviving tuning mutant it gets a trace of the
ports, in which the outputs of the mutant and of the design differ. It gets no
line, line number or internal name of the RTL, see witness.py. Of the held-out
mutants it sees a commitment hash at the start, and one aggregate grade at the
end. After that grade the session is closed.

Two things this module cannot enforce, and the caller must:

- The split is a function of the RTL and the seed. An agent that can run code
  can compute it, unless LEMMA_GATE_HELD_OUT_SALT is set to a secret value.
- The sealed run writes the held-out mutants to the output directory. Keep that
  directory, and the environment of this process, away from the agent.
"""

from __future__ import annotations

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path
from typing import Any

from . import (
    distance,
    equivalence,
    formal,
    lint,
    liveness,
    pipeline,
    portability,
    ports,
    report,
    scaling,
    verdicts,
    witness,
)  # fmt: skip
from .config import Config, ConfigError, load
from .lexer import LexError, tokenize
from .lowering import UnsupportedSVA, lower
from .mutate import Mutant
from .salt import guard
from .tools import default_jobs, leaf
from .trace import read_vcd

PROPOSAL = "lemma_proposal.sv"

# A proposal may observe the design. It may not constrain it, drive it, or read files.
_FORBIDDEN = {
    "assume", "restrict", "defparam", "output", "inout", "ref", "force", "release",
    "`include", "$readmemh", "$readmemb", "$fopen", "$system",
}  # fmt: skip


_TRACE = re.compile(r"summary: counterexample trace: (\S+\.vcd)")
_FAILED = re.compile(r"summary:\s+failed assertion (\S+) at \S+ step (\d+)")
_SUGGESTION = re.compile(r";? ?\.*\s*Suggested alternative.*")


def _object(**properties: Any) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": sorted(properties),
        "additionalProperties": False,
    }


def _list(items: dict) -> dict:
    return {"type": "array", "items": items}


_TEXT, _COUNT, _FLAG = {"type": "string"}, {"type": "integer", "minimum": 0}, {"type": "boolean"}
_RATE = {"type": "number", "minimum": 0, "maximum": 1}
_SHA = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
_VALUES = {"type": "object", "additionalProperties": _TEXT}
_SCORE = _object(
    total=_COUNT, killed=_COUNT, proven_equivalent=_COUNT, survived_real=_COUNT,
    equiv_undecided=_COUNT, raw_kill_rate=_RATE, effective_kill_rate=_RATE,
    threshold=_RATE, threshold_basis={"enum": ["certified", "effective", "raw"]}, met=_FLAG,
)  # fmt: skip
# With mutation.method "certified" only. ``lower_bound`` is that of the basis, for all faults.
_SCORE["properties"] |= {
    "killed_late": _COUNT, "proven_equivalent_design": _COUNT, "assumption_masked": _COUNT,
    "protocol_equivalent": _COUNT, "certified_escapes": _COUNT, "killed_sim": _COUNT,
    "undecided_effort": _COUNT, "certified_kill_rate": _RATE, "lower_bound": _RATE,
}  # fmt: skip

SCHEMAS: dict[str, dict[str, dict]] = {
    "propose_sva": {
        "request": _object(sva=_TEXT),
        "response": _object(
            accepted=_FLAG,
            proposal_sha256=_SHA,
            problems=_list(_TEXT),
            warnings=_list(_TEXT),
            held_out_sha256=_SHA,
        ),
    },
    "evaluate_tuning": {
        "request": _object(),
        "response": _object(
            proposal_sha256=_SHA,
            sound=_FLAG,
            non_vacuous=_FLAG,
            tuning={"anyOf": [_SCORE, {"type": "null"}]},
        ),
    },
    "counterexample_feedback": {
        "request": _object(),
        "response": _object(
            proposal_sha256=_SHA,
            reasons=_list(_TEXT),
            failed_assertions=_list(
                _object(
                    assertion=_TEXT,
                    location=_TEXT,
                    step=_COUNT,
                    first_cycle=_COUNT,
                    signals={"type": "object", "additionalProperties": _list(_TEXT)},
                )
            ),
            unproven=_list(_TEXT),
            surviving_mutants=_list(
                _object(
                    id=_TEXT, first_cycle=_COUNT, differs_in_cycle=_COUNT,
                    inputs=_VALUES, golden_outputs=_VALUES, mutant_outputs=_VALUES,
                )
            ),
            mutants_without_witness=_COUNT,
        ),
    },
    "seal_held_out_grade": {
        "request": _object(),
        "response": _object(
            proposal_sha256=_SHA,
            verdict={"enum": ["PASS", "FAIL"]},
            failed_stages=_list(_TEXT),
            held_out={"anyOf": [_SCORE, {"type": "null"}]},
            held_out_sha256=_SHA,
            attestation_sha256=_SHA,
        ),
    },
}  # fmt: skip


class ProtocolError(RuntimeError):
    """The caller used the interface in the wrong order or with a wrong request."""


class AgentSession:
    """One attempt at one design: any number of proposals, then one sealed grade."""

    def __init__(self, config: str | Path | Config, out: str | Path, jobs: int | None = None):
        self._config = config if isinstance(config, Config) else load(config)
        self._out = Path(out)
        if self._config.mutation.sequential:
            raise ConfigError(
                "'mutation.sampling: sequential' is for lemma-gate check: an agent looks at its "
                "tuning mutants again and again, and that needs a sample of a fixed size"
            )
        self._jobs = jobs or default_jobs()
        self._workspace = formal.Workspace(self._config, self._out / "tuning")
        self._bank = pipeline.build_bank(self._workspace, self._jobs)
        self._prover = equivalence.prover(self._workspace)
        self._layout = witness.Layout(self._config, self._workspace.path)
        self._leaks = witness.LeakGuard(self._config)
        self._witnesses: dict[str, dict | None] = {}
        self._proposal: str | None = None
        self._golden: dict | None = None
        self._tuning: dict | None = None
        self._sealed = False
        self._given = bool(self._workspace.expected_assertions)
        self._scale = None
        if self._config.mutation.scaled:
            self._scale = scaling.describe(self._config, self._workspace.path / "src")

    def handle(self, message: dict) -> dict:
        """Dispatch ``{"method": name, "params": {...}}``."""
        method = message.get("method")
        params = message.get("params", {})
        if method not in SCHEMAS or not isinstance(params, dict):
            raise ProtocolError(f"unknown method or malformed params: {method!r}")
        expected = set(SCHEMAS[method]["request"]["properties"])
        if set(params) != expected:
            raise ProtocolError(f"{method} takes exactly these params: {sorted(expected)}")
        response = getattr(self, method)(**params)
        guard(json.dumps(response), "the agent")
        return response

    def baseline(self) -> dict | None:
        """The score of the suite before the first proposal. It is for the record.

        Without assertions no mutant is killed. This also sorts out the equivalent ones.
        """
        if self._given:
            return None
        graded = pipeline.grade_nothing(self._prover, self._bank.tuning, self._jobs)
        return self._score(self._bounded(graded), self._config.mutation.tuning_threshold)

    def _bounded(self, graded: dict) -> dict:
        """The score with its lower bounds. The held-out half is hidden, so what is known to be
        equivalent there is not taken into account, and the bound is a little lower for it."""
        if not self._config.mutation.certified:
            return graded
        return {**graded, "lower_bounds": scaling.bounds(self._bank.population, graded)}

    @property
    def commitments(self) -> dict:
        """The number of mutants in each split, and a hash of each split."""
        sizes = {"tuning": len(self._bank.tuning), "held_out": len(self._bank.held_out)}
        # What the salt has drawn stays hidden, so there is no number for each class then.
        if self._config.mutation.classified and not self._config.mutation.holdout_families_drawn:
            sizes["by_fault_class"] = self._bank.sizes()
        if self._scale:
            sizes["design_scale"] = self._scale
        sizes |= {
            k: v for k, v in (("sampling", self._bank.sampling), ("coi", self._bank.coi)) if v
        }
        return {**self._bank.commitments, **sizes}

    @property
    def verdicts(self) -> dict[str, Any]:
        """The equivalence verdicts so far. They depend on the RTL, not on a proposal."""
        return self._prover.known

    def recall(self, found: dict[str, Any]) -> None:
        """Take over the verdicts of an interrupted session. The seal does not use them."""
        ours = {m.id for m in self._bank.tuning}
        self._prover.recall({k: v for k, v in found.items() if k in ours})

    def propose_sva(self, sva: str) -> dict:
        """Replace the current proposal. It is added to the SVA files of the config."""
        self._require_open()
        if not isinstance(sva, str):
            raise ProtocolError("'sva' must be a string")
        self._proposal = self._golden = self._tuning = None
        self._workspace.unrated = set()
        problems, warnings = self._screen(sva)
        if not problems:
            original = self._workspace.add_proposal(PROPOSAL, sva)
            linted = lint.check(self._config, (original,))["rtl_with_sva"]
            if self._config.port_only_sva:
                problems = self._port_only(sva)
            if problems:
                pass
            elif linted["exit_code"] != 0:
                # Only what is about the proposal. A message on another file is about the RTL.
                problems = [
                    f"{m['file']}:{m['line']}: {_SUGGESTION.sub('', m['message'])}"
                    for m in linted["messages"]
                    if m["severity"] == "error" and m["file"].endswith(PROPOSAL)
                ] or ["Verilator rejected the proposal"]
            else:
                self._proposal = sva
        response = {
            "accepted": not problems,
            "proposal_sha256": _sha(sva),
            "problems": problems,
            "warnings": warnings,
            "held_out_sha256": self._bank.commitments["held_out_sha256"],
        }
        return self._leaks.check(response, sva)

    @property
    def workspace(self) -> formal.Workspace:
        """Where the tools work. It is for the trusted side of an agent, see
        lemma_agent/scratchpad.py. Nothing in it may be shown to the model."""
        return self._workspace

    def prove_proposal(self) -> dict:
        """Check the proposal on the design, and grade nothing. Not for the eyes of the model."""
        self._require_open()
        self._require_proposal()
        # The sealed grade has a workspace of its own and proves everything again.
        golden = formal.check_golden(self._workspace, self._jobs, PROPOSAL)
        self._golden = liveness.add(golden, self._workspace, self._jobs)
        self._tuning = None
        return self._golden

    def evaluate_tuning(self) -> dict:
        """Check the proposal on the golden RTL, then grade it on the tuning mutants."""
        golden, proposal = self.prove_proposal(), self._require_proposal()
        sound = golden["soundness"]["status"] == "PASS"
        live = golden["non_vacuity"]["status"] == "PASS"
        if sound and self._config.mutation.certified:
            distance.check(self._workspace)  # the seal does not count a copy of the RTL either
        if sound and live:
            graded = pipeline.grade_split(
                self._prover, self._workspace, self._bank.tuning, self._jobs
            )
            self._tuning = self._bounded(graded)
        return {
            "proposal_sha256": _sha(proposal),
            "sound": sound,
            "non_vacuous": live,
            "tuning": self._score(self._tuning, self._config.mutation.tuning_threshold),
        }

    def counterexample_feedback(self) -> dict:
        """Explain the last evaluation: failing traces, dead covers, surviving mutants.

        ``step`` is SBY's number. The last value of each signal is from the cycle
        in which the assertion was violated. Signals are the ports, field by field, and the
        inside of the checkers, in hexadecimal. A mutant is shown as a witness, see
        witness.py. A mutant that is proven equivalent, that an assumption hides or that the
        protocol excuses is not listed, because no assertion on the ports has to kill it.
        ``mutants_without_witness`` counts those that are neither settled nor told apart.
        ``unproven`` names the assertions without a counterexample and without an unbounded
        proof in time.
        """
        self._require_open()
        proposal = self._require_proposal()
        if self._golden is None:
            raise ProtocolError("call evaluate_tuning first")
        written = self._workspace.expected_assertions | self._workspace.live
        failures: dict[str, dict] = {}
        for failure in self._golden["soundness"]["failures"] + self._workspace.refuted:
            if failure["assertion"] in written:
                failures.setdefault(failure["assertion"], failure)
        inside = set(self._golden["soundness"]["assertions"]) - written
        survivors = [
            m["id"]
            for m in (self._tuning or {"mutants": []})["mutants"]
            if m["class"] in verdicts.OPEN
        ]
        witnesses = self._witness_all(survivors)
        response = {
            "proposal_sha256": _sha(proposal),
            "reasons": [
                _without(r, inside) for stage in self._golden.values() for r in stage["reasons"]
            ],
            "failed_assertions": [self._explain(f) for f in failures.values()],
            "unproven": [n for n in self._golden["soundness"]["unproven"] if n in written],
            "surviving_mutants": witnesses,
            "mutants_without_witness": len(survivors) - len(witnesses),
        }
        return self._leaks.check(response, proposal)

    def seal_held_out_grade(self) -> dict:
        """Run the full gate once, with the held-out mutants, and close the session."""
        self._require_open()
        proposal = self._require_proposal()
        self._sealed = True  # before the run, so that an error cannot buy a second try
        attestation = pipeline.run_check(
            self._config, self._out / "sealed", self._jobs, {PROPOSAL: proposal}
        )
        mutation = attestation["stages"]["mutation"]
        commitment = self._bank.commitments["held_out_sha256"]
        if mutation["status"] != "NOT_RUN" and (
            mutation["commitments"]["held_out_sha256"] != commitment
        ):
            raise ProtocolError("the RTL, the seed or the salt changed during the session")
        return {
            "proposal_sha256": _sha(proposal),
            "verdict": attestation["verdict"],
            "failed_stages": attestation["failed_stages"],
            "held_out": self._score(
                mutation.get("held_out"), self._config.mutation.held_out_threshold
            ),
            "held_out_sha256": commitment,
            "attestation_sha256": attestation[report.DIGEST],
        }

    # --------------------------------------------------------------- Internals

    def _require_open(self) -> None:
        if self._sealed:
            raise ProtocolError("the held-out grade was issued; this session is closed")

    def _require_proposal(self) -> str:
        if self._proposal is None:
            raise ProtocolError("there is no accepted proposal")
        return self._proposal

    def _screen(self, sva: str) -> tuple[list[str], list[str]]:
        """Reject text that could change the design, its environment or the harness."""
        try:
            tokens = tokenize(sva)
            problems = [
                f"{PROPOSAL}:{t.line}: '{t.text}' is not allowed in a proposal"
                for t in tokens
                if t.text in _FORBIDDEN or t.text.startswith("lemma_")
            ]
            problems += [
                f"{PROPOSAL}:{a.line}: '{a.text}.' reaches into the design; use the bind ports"
                for a, b in pairwise(tokens)
                if a.text in (self._config.top, "$root") and b.text == "."
            ]
            if problems:  # slang must not read a text that reaches for other files
                return problems, []
            self._workspace.stage_proposal(PROPOSAL, sva)
            lowered = lower(self._workspace.resolved(PROPOSAL, sva), PROPOSAL)
            problems += [
                f"{PROPOSAL}: the suite already has an assertion '{label}'; use another label"
                for label in self._workspace.used_again(PROPOSAL, sva)
            ]
            if not lowered.assertions:
                problems.append("the proposal has no 'assert property'")
        except (LexError, UnsupportedSVA) as error:
            return [str(error)], []
        findings = portability.check({PROPOSAL: sva})
        text = [f"{f.file}:{f.line}: {f.message}" for f in findings if f.severity == "error"]
        warnings = [f"{f.file}:{f.line}: {f.message}" for f in findings if f.severity != "error"]
        return problems + text, warnings

    def _port_only(self, sva: str) -> list[str]:
        files = {self._config.name(p): p.read_text(encoding="utf-8") for p in self._config.sva}
        return ports.check(self._config, files | {PROPOSAL: sva}, self._workspace.path)["problems"]

    def _score(self, graded: dict | None, threshold: float) -> dict | None:
        if graded is None:
            return None
        basis = self._config.mutation.threshold_basis
        given = ("threshold", "threshold_basis", "met")
        score = {k: graded[k] for k in _SCORE["properties"] if k not in given and k in graded}
        if "lower_bounds" in graded:
            score["lower_bound"] = graded["lower_bounds"][basis]["low"]
        settings, census = self._config.mutation, pipeline.is_census(self._bank.sampling)
        met = not pipeline.shortfalls("", graded, settings, threshold, census)
        return {**score, "threshold": threshold, "threshold_basis": basis, "met": met}

    def _explain(self, failure: dict) -> dict:
        path = self._trace_of(failure)
        trace = read_vcd(path, failure["step"]) if path else {"first_cycle": 0, "signals": {}}
        trace["signals"] = self._visible(trace["signals"])
        return {key: failure[key] for key in ("assertion", "location", "step")} | trace

    def _trace_of(self, failure: dict) -> Path | None:
        """The trace that SBY names for this failure. One job can have several traces."""
        root = self._workspace.path
        for log in sorted(root.glob(f"golden_{failure['mode']}*/logfile.txt")):
            path = Path()
            for line in log.read_text(encoding="utf-8").splitlines():
                if match := _TRACE.search(line):
                    path = root / match[1]
                match = _FAILED.search(line)
                found = (leaf(match[1]), int(match[2])) if match else None
                if found == (failure["assertion"], failure["step"]) and path.is_file():
                    return path
        return None

    def _visible(self, signals: dict) -> dict:
        """Keep the ports, split into fields, and the inside of the checkers. The clock is not
        shown, because there is one value in each cycle."""
        files = [p.read_text(encoding="utf-8") for p in self._config.sva] + [self._proposal or ""]
        checkers = ports.bound_instances({str(i): text for i, text in enumerate(files)})
        shown: dict[str, list[str]] = {}
        for name, values in signals.items():
            if name.split(".")[-1] == self._config.clock:
                continue
            if name in self._layout.names:
                rows = [self._layout.split(name, value) for value in values]
                shown |= {field: [row[field] for row in rows] for field in rows[0]}
            elif "." in name and name.split(".")[0] in checkers:
                shown[name] = [witness.hexadecimal(value) for value in values]
        return dict(sorted(shown.items()))

    def _witness_all(self, ids: list[str]) -> list[dict]:
        """The witnesses of these mutants, in the same order. Those without one are left out."""
        missing = [m for m in self._bank.tuning if m.id in ids and m.id not in self._witnesses]
        clock = self._config.clock

        def find(mutant: Mutant) -> dict | None:
            path = self._prover.trace(mutant)
            return witness.extract(path, self._layout, clock) if path else None

        with ThreadPoolExecutor(self._jobs) as pool:
            found = pool.map(find, missing)
            self._witnesses |= dict(zip((m.id for m in missing), found, strict=True))
        return [{"id": i} | self._witnesses[i] for i in ids if self._witnesses[i]]


def _without(reason: str, inside: set[str]) -> str:
    """A reason that does not name an assertion which stands in the RTL itself."""
    words = set(re.findall(r"[A-Za-z_][\w$]*", reason))
    return "an assertion inside the design did not pass" if words & inside else reason


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
