"""JSON interface for an agent that writes assertions.

    propose_sva -> evaluate_tuning -> counterexample_feedback -> (repeat)
                                                    -> seal_held_out_grade

The agent only proposes text. Every verdict comes from the tools. The agent
sees the tuning mutants in full. Of the held-out mutants it sees a commitment
hash at the start, and one aggregate grade at the end. After that grade the
session is closed.

Two things this module cannot enforce, and the caller must:

- The split is a function of the RTL and the seed. An agent that can run code
  can compute it, unless LEMMA_GATE_HELD_OUT_SALT is set to a secret value.
- The sealed run writes the held-out mutants to the output directory. Keep that
  directory, and the environment of this process, away from the agent.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from itertools import pairwise
from pathlib import Path
from typing import Any

from . import equivalence, formal, lint, pipeline, portability, ports, report
from .config import Config, load
from .lexer import LexError, tokenize
from .lowering import UnsupportedSVA, lower
from .salt import guard
from .trace import read_vcd

PROPOSAL = "lemma_proposal.sv"

# A proposal may observe the design. It may not constrain it, drive it, or read files.
_FORBIDDEN = {
    "assume", "restrict", "defparam", "output", "inout", "ref", "force", "release",
    "`include", "$readmemh", "$readmemb", "$fopen", "$system",
}  # fmt: skip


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
_SCORE = _object(
    total=_COUNT, killed=_COUNT, proven_equivalent=_COUNT, survived_real=_COUNT,
    equiv_undecided=_COUNT, raw_kill_rate=_RATE, effective_kill_rate=_RATE,
    threshold=_RATE, threshold_basis={"enum": ["effective", "raw"]}, met=_FLAG,
)  # fmt: skip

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
                    id=_TEXT, file=_TEXT, line=_COUNT, column=_COUNT, operator=_TEXT,
                    original=_TEXT, replacement=_TEXT, mutated_line=_TEXT, outcome=_TEXT,
                )
            ),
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
        self._jobs = jobs or os.cpu_count() or 1
        self._workspace = formal.Workspace(self._config, self._out / "tuning")
        self._bank = pipeline.build_bank(self._workspace, self._jobs)
        self._prover = equivalence.Prover(self._workspace)
        self._proposal: str | None = None
        self._golden: dict | None = None
        self._tuning: dict | None = None
        self._sealed = False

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

    def propose_sva(self, sva: str) -> dict:
        """Replace the current proposal. It is added to the SVA files of the config."""
        self._require_open()
        if not isinstance(sva, str):
            raise ProtocolError("'sva' must be a string")
        self._proposal = self._golden = self._tuning = None
        problems, warnings = self._screen(sva)
        if not problems:
            original = self._workspace.add_proposal(PROPOSAL, sva)
            linted = lint.check(self._config, (original,))["rtl_with_sva"]
            if self._config.port_only_sva:
                problems = self._port_only(sva)
            if problems:
                pass
            elif linted["exit_code"] != 0:
                problems = [
                    f"{m['file']}:{m['line']}: {m['message']}"
                    for m in linted["messages"] if m["severity"] == "error"
                ] or ["Verilator rejected the proposal"]  # fmt: skip
            else:
                self._proposal = sva
        return {
            "accepted": not problems,
            "proposal_sha256": _sha(sva),
            "problems": problems,
            "warnings": warnings,
            "held_out_sha256": self._bank.commitments["held_out_sha256"],
        }

    def evaluate_tuning(self) -> dict:
        """Check the proposal on the golden RTL, then grade it on the tuning mutants."""
        self._require_open()
        proposal = self._require_proposal()
        # The sealed grade has a workspace of its own and proves everything again.
        self._golden = formal.check_golden(self._workspace, self._jobs, PROPOSAL)
        sound = self._golden["soundness"]["status"] == "PASS"
        live = self._golden["non_vacuity"]["status"] == "PASS"
        self._tuning = None
        if sound and live:
            self._tuning = pipeline.grade_split(
                self._prover, self._workspace, self._bank.tuning, self._jobs
            )
        return {
            "proposal_sha256": _sha(proposal),
            "sound": sound,
            "non_vacuous": live,
            "tuning": self._score(self._tuning, self._config.mutation.tuning_threshold),
        }

    def counterexample_feedback(self) -> dict:
        """Explain the last evaluation: failing traces, dead covers, surviving mutants.

        ``step`` is SBY's number. The last value of each signal is from the cycle
        in which the assertion was violated. A mutant that is proven equivalent is not
        listed, because no assertion on the ports can kill it. ``unproven`` names the
        assertions without a counterexample and without an unbounded proof in time.
        """
        self._require_open()
        proposal = self._require_proposal()
        if self._golden is None:
            raise ProtocolError("call evaluate_tuning first")
        failures = {}
        for failure in self._golden["soundness"]["failures"]:
            failures.setdefault(failure["assertion"], failure)
        return {
            "proposal_sha256": _sha(proposal),
            "reasons": [r for stage in self._golden.values() for r in stage["reasons"]],
            "failed_assertions": [self._explain(f) for f in failures.values()],
            "unproven": self._golden["soundness"]["unproven"],
            "surviving_mutants": [
                self._describe(m)
                for m in (self._tuning or {"mutants": []})["mutants"]
                if m["class"] not in (equivalence.KILLED, equivalence.EQUIVALENT)
            ],
        }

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
            lowered = lower(sva, PROPOSAL)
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
        score = {key: graded[key] for key in _SCORE["properties"] if key not in given}
        met = pipeline.meets(graded["killed"], pipeline.denominator(graded, basis), threshold)
        return {**score, "threshold": threshold, "threshold_basis": basis, "met": met}

    def _explain(self, failure: dict) -> dict:
        shown = f"failed assertion .*{re.escape(failure['assertion'])} at "
        traces = [
            trace
            for log in sorted(self._workspace.path.glob(f"golden_{failure['mode']}*/logfile.txt"))
            if re.search(shown, log.read_text(encoding="utf-8"))
            for trace in sorted(log.parent.glob("engine_*/trace*.vcd"))
        ]
        trace = (
            read_vcd(traces[0], failure["step"]) if traces else {"first_cycle": 0, "signals": {}}
        )
        if self._config.port_only_sva:
            trace["signals"] = self._visible(trace["signals"])
        return {key: failure[key] for key in ("assertion", "location", "step")} | trace

    def _visible(self, signals: dict) -> dict:
        """Keep the ports and the checkers. The trace also holds the inside of the design."""
        source = ports.top_source(self._config).read_text(encoding="utf-8")
        names = ports.port_names(source, self._config.top)
        files = [p.read_text(encoding="utf-8") for p in self._config.sva] + [self._proposal or ""]
        checkers = ports.bound_instances({str(i): text for i, text in enumerate(files)})
        return {
            name: values
            for name, values in signals.items()
            if (name.split(".")[0] in checkers if "." in name else name.split("[")[0] in names)
        }

    def _describe(self, result: dict) -> dict:
        mutant = next(m for m in self._bank.tuning if m.id == result["id"])
        path = next(p for p in self._config.rtl if self._config.name(p) == mutant.file)
        mutated = mutant.apply(path.read_text(encoding="utf-8")).split("\n")[mutant.line - 1]
        keys = ("id", "file", "line", "column", "operator", "original", "replacement", "outcome")
        return {key: result[key] for key in keys} | {"mutated_line": re.sub(r"\s+", " ", mutated)}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
