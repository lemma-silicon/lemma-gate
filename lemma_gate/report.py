"""attestation.json and REPORT.md.

The attestation holds no time, host name, user name or absolute path. So the
same inputs, tools and settings give the same bytes and the same digest.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

from . import __version__, action_plan, assurance, lvef, multiclock, panel, scaling, verdicts
from .config import Config
from .formal import RESET_ENVIRONMENT
from .lvef import unfinished
from .salt import guard
from .tools import ToolError, run, slang_reader, without_build_host

SCHEMA = "lemma-gate/attestation/v2"
DIGEST = "attestation_sha256"
NOT_ISSUED = "NOT_ISSUED"  # the verdict of a run that a limit ended before there was one
TELEMETRY = "telemetry"  # what the run took on this host; no part of any digest
WITNESSES, WITNESS_SCHEMA = "witnesses.json", "lemma-gate/witnesses/v1"
# Written by the Dockerfile. It names the pinned inputs of the image.
IMAGE_RECORD = Path("/etc/lemma-gate/image.json")

TELEMETRY_NOTE = (
    "measured on the host of this run and in no digest; peak_rss_mb is the largest single tool "
    "process, and a solver time includes the preparation by Yosys and SBY"
)

ONE_CLOCK = "Asynchronous resets are modelled as synchronous (the SBY default), with one clock."
LIMITS = [
    "BMC and mutant grading are bounded by formal.depth. A mutant that fails only later "
    "counts as survived.",
    "PROVEN_EQUIVALENT rests on an unbounded proof under the assumptions listed with it. The "
    "effective kill rate leaves these mutants out and the raw kill rate counts them. A mutant "
    "that is undecided counts as a gap in both.",
    "A kill rate measures these operators on this RTL. It is not a proof that the "
    "assertions are complete.",
    ONE_CLOCK,
    "The portability check reads the source against IEEE 1800. No commercial tool was run.",
    "A port-only check shows that the SVA uses no internal signal. It does not show that its "
    "author did not read the RTL.",
    "The digest shows that the content is unchanged. It is not a signature and does not "
    "show who made it.",
]


CERTIFIED_LIMITS = [
    "The first search on a mutant is bounded by formal.depth. A mutant that it does not kill gets "
    "an unbounded proof of the suite within the effort budget. CERTIFIED_ESCAPE says that the "
    "assertions cannot fail on it at any depth, and UNDECIDED_EFFORT that the budget was used up.",
    "The certified kill rate leaves out only what is proven equal to the design with no assume "
    "property of a user. Mutants that an assume property hides count as not killed. The effective "
    "kill rate leaves those out too, and the raw kill rate counts every mutant.",
    *LIMITS[2:],
]

# How the engines read a value. In the evidence of each record of LVEF 2.0 since 1.1.1.
SEMANTIC_MODEL, TWO_STATE = "semantic_model", "two_state_formal_only"
SEMANTIC_SINCE = (1, 1, 1)
SEMANTICS = {
    TWO_STATE: "Every signal is 0 or 1 in every cycle. The four-state values X and Z are out of "
    "scope: nothing is claimed about the propagation of X, about X-optimism or about tri-state "
    "nets. The gate is fail-closed there. An assertion with $isunknown or $countbits, or with a Z "
    "literal, is refused and never counted as passed. An X literal, an X that the RTL assigns and "
    "a register without a reset value stand for an arbitrary 0 or 1, and an assertion has to hold "
    "for both.",
}

STRICT_LIMIT = (
    "Strict coverage means that every mutant which lemma-gate makes for these classes was graded "
    "and none was sampled. It does not mean that every weakness of that kind was tried: locks, "
    "enables and checks are found by their names."
)


def digest(attestation: dict) -> str:
    """SHA-256 of the canonical JSON of an attestation, without its own digest and telemetry."""
    body = {k: v for k, v in attestation.items() if k not in (DIGEST, TELEMETRY)}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def cross_host_digest(attestation: dict) -> str:
    """The digest without what depends on the host: equal results on two platforms give
    the same value.

    Three things are left out: the compiler in the Yosys version line, the record of the
    container image, and the trace of each kill. If a mutant breaks several assertions in the same
    cycle, the solver shows a counterexample to one of them, and the same solver release
    can choose another one on another platform. That the mutant is killed stays in, with
    the outcome of every property, the tool releases, the inputs and the settings.

    With the method ``certified``, the traces of the solvers are also stimulus of the simulation.
    So another trace can move a kill from one stage or cycle to another one, and the counts of the
    stages with it. The class of every mutant that is not killed stays in.
    """
    body = {k: v for k, v in attestation.items() if k != "container"}
    body["stages"] = copy.deepcopy(attestation["stages"])
    mutation = body["stages"]["mutation"]
    certified = mutation.get("method") == "certified"
    for split in ("tuning", "held_out"):
        for mutant in mutation.get(split, {}).get("mutants", []):
            del mutant["killed_by"]
            if certified:
                _without_trace(mutant)
    if certified:
        mutation.pop("simulation", None)
        for score in (mutation.get(s, {}) for s in ("tuning", "held_out")):
            halves = [score[k] for k in ("sampled", "exhaustive") if k in score]
            for part in (score, *halves, *score.get("by_fault_class", {}).values()):
                for stage in ("killed_sim", "killed_late"):
                    part.pop(stage, None)
        for kind in mutation.get("state_and_output_coverage", {}).values():
            for one in kind.values():
                one.pop("by", None)
    body["tools"] = {k: without_build_host(v) for k, v in attestation["tools"].items()}
    return digest(body)


# What a row says about the trace that showed something, and not about the mutant.
_TRACE = ("stage", "kill_depth", "kill_depth_is_least", "simulation", "engine_status",
          "lasso")  # fmt: skip


def _without_trace(mutant: dict) -> None:
    killed = mutant["class"] in verdicts.KILLS
    for key in (*_TRACE, *(("equivalence",) if killed else ())):
        mutant.pop(key, None)
    if killed:
        mutant["class"] = verdicts.KILLED
    for key in ("by", "witness_length"):
        mutant.get("equivalence", {}).pop(key, None)


def text(attestation: dict) -> str:
    """The content of attestation.json."""
    return json.dumps(attestation, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def as_version(attestation: dict, version: str) -> dict:
    """The attestation as an earlier or later lemma-gate with the same result writes it.

    For a comparison with a recorded attestation. Only the version of lemma-gate itself and
    the digest over the file are replaced, and a release from before LVEF 1.0 did not write the
    fields of lvef.py, nor one from before 1.1.1 the semantic model. The telemetry is left out: no
    two runs take the same.
    """
    attestation = without_telemetry(attestation)
    if _release(version) < lvef.SINCE:
        attestation = {k: v for k, v in attestation.items() if k not in lvef.KEYS}
    if _release(version) < SEMANTIC_SINCE:
        attestation = {k: v for k, v in attestation.items() if k != SEMANTIC_MODEL}
    body = {**attestation, "tools": {**attestation["tools"], "lemma-gate": version}}
    return {**body, DIGEST: digest(body)}


def _release(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def same_result(one: dict, other: dict) -> bool:
    """Do two attestations have the same result, also if two releases of lemma-gate wrote them?"""
    version = min((a["tools"]["lemma-gate"] for a in (one, other)), key=_release)
    return len({cross_host_digest(as_version(a, version)) for a in (one, other)}) == 1


def without_telemetry(attestation: dict) -> dict:
    return {k: v for k, v in attestation.items() if k != TELEMETRY}


def describe_source(config: Config, extra_sva: dict[str, str]) -> dict:
    files = {config.name(p): _sha(p.read_bytes()) for p in (config.path, *config.inputs)}
    files |= {name: _sha(text.encode()) for name, text in extra_sva.items()}
    commit, dirty = _git_state(config)
    return {"git_commit": commit, "git_dirty": dirty, "files_sha256": dict(sorted(files.items()))}


def _git_state(config: Config) -> tuple[str | None, bool | None]:
    """The commit of the inputs, and whether an input differs from that commit."""
    # A CI container often runs as another user than the owner of the checkout.
    git = ["git", "-c", "safe.directory=*"]
    try:
        code, head = run([*git, "rev-parse", "--verify", "-q", "HEAD"], config.root, timeout=60)
        if code != 0:
            return None, None
        names = [config.name(p) for p in (config.path, *config.inputs)]
        code, status = run(
            [*git, "status", "--porcelain", "--ignored", "--", *names], config.root, timeout=60
        )
    except ToolError:
        return None, None
    return head.strip(), bool(status.strip()) if code == 0 else None


def build(
    config: Config,
    source: dict,
    versions: dict[str, str],
    stages: dict,
    exports: dict[str, str],
    scale: dict | None = None,
    telemetry: dict | None = None,
    assured: dict | None = None,
    read_suite: dict | None = None,
    extra_sva: tuple[str, ...] = (),
    stopped: dict | None = None,
    stage0: dict | None = None,
    copies: dict | None = None,
    traced: dict | None = None,
) -> dict:
    """``stopped`` names the limit that ended the run early. Then the gate gives no verdict.
    ``stage0`` is the design as slang elaborates it, ``copies`` is the record of distance.py and
    ``traced`` that of requirements.py."""
    failed = [name for name, stage in stages.items() if stage["status"] != "PASS"]
    if assured and assured["status"] == "FAIL":
        failed.append("assurance")
    assumptions = []
    if config.multiclock and config.resets:
        words = multiclock.assumption(config)
        assumptions.append(f"{words} (generated: src/{RESET_ENVIRONMENT}.sv)")
    elif config.reset:
        assumptions.append(
            f"{config.reset.signal} is active ({config.reset.active}) in the first cycle "
            f"(generated: src/{RESET_ENVIRONMENT}.sv)"
        )
    limits = CERTIFIED_LIMITS if config.mutation.certified else LIMITS
    attestation = {
        "schema": SCHEMA,
        "verdict": NOT_ISSUED if stopped else "FAIL" if failed else "PASS",
        "failed_stages": failed,
        "top": config.top,
        "source": source,
        "tools": {"lemma-gate": __version__, **versions},
        "settings": {
            "depth": config.formal.depth,
            "frontend": config.frontend,
            "read_slang": slang_reader(),
            "parameters": config.parameters,
            "mutated_files": [config.name(p) for p in config.mutated],
            "engines": {
                "bmc": config.formal.bmc_engine,
                "prove": config.formal.prove_engine,
                "cover": config.formal.cover_engine,
            },
            "generated_assumptions": assumptions,
        },
        "stages": stages,
        "exports_sha256": exports,
        "limits": _with_clocks(limits) if config.multiclock else limits,
        "replay": _replay(config, stages),
    }
    if config.mutation.certified:  # a record of the method "bounded" keeps its bytes
        attestation[SEMANTIC_MODEL] = TWO_STATE
    if config.multiclock:
        attestation["settings"]["multiclock"] = {
            "clocks": list(config.clocks),
            "resets": [{"signal": r.signal, "active": r.active} for r in config.resets],
        }
    if stage0:
        attestation["stage0"] = stage0
    if copies:
        attestation["copy_check"] = copies
    if traced:
        attestation["requirement_traceability"] = traced
    if read_suite:
        attestation["suite"] = read_suite
    if assured:
        attestation[assurance.RECORD] = assured
        attestation["settings"]["assurance"] = {
            "max_clauses": config.assurance.max_clauses,
            "timeout": config.assurance.timeout,
            "fail_on": list(config.assurance.fail_on),
        }
    if config.formal.history_registers:
        attestation["settings"]["history_registers"] = True
    if strict := config.mutation.strict_coverage_classes:
        attestation["settings"]["strict_coverage_classes"] = list(strict)
        attestation["limits"] = [*attestation["limits"], STRICT_LIMIT]
    if config.options:
        attestation["settings"]["command_line"] = list(config.options)
    if config.agent:
        author = config.agent.record(config.mutation.certified)
        attestation["agent"] = {**author, "witness_mode": config.witness_mode}
    if IMAGE_RECORD.is_file():
        attestation["container"] = json.loads(IMAGE_RECORD.read_text(encoding="utf-8"))
    if scale:
        attestation["design_scale"] = scale
        attestation["limits"] = [*attestation["limits"], *_scaling_limits(config)]
        attestation["settings"]["scaling"] = {
            "coi_targets": list(config.mutation.coi_targets),
            "sampling": config.mutation.sampling,
            "max_mutants_per_split": config.mutation.max_mutants_per_split,
            "cone_slicing": config.mutation.cone_slicing,
            **{k: True for k in ("security_coi", "strict_ci_gate") if getattr(config.mutation, k)},
        }
    if stopped:
        attestation["stopped"] = stopped
    attestation = lvef.complete(attestation, config, extra_sva)
    attestation[DIGEST] = digest(attestation)
    if telemetry:
        attestation[TELEMETRY] = {**telemetry, "note": TELEMETRY_NOTE}
    return attestation


def with_replay(attestation: dict, config: Config, extra_sva: tuple[str, ...], again: dict) -> dict:
    """The attestation with what a second run showed. Both are compared without telemetry."""
    status = lvef.IDENTICAL if digest(again) == attestation[DIGEST] else lvef.DIFFERENT
    body = {k: v for k, v in attestation.items() if k not in (DIGEST, TELEMETRY)}
    body = lvef.complete(body, config, extra_sva, status)
    body[DIGEST] = digest(body)
    if TELEMETRY in attestation:
        body[TELEMETRY] = attestation[TELEMETRY]
    return body


def semantics(attestation: dict) -> tuple[str, str]:
    """(the semantic model, what it means), or two empty texts for a record from before 1.1.1"""
    model = attestation.get(SEMANTIC_MODEL, "")
    return model, SEMANTICS.get(model, "")


def _with_clocks(limits: list[str]) -> list[str]:
    """The limits of a run with several clocks: how time and resets are modelled is different."""
    return [multiclock.LIMIT if line == ONE_CLOCK else line for line in limits]


def _scaling_limits(config: Config) -> list[str]:
    limits = [
        "The design size is in word-level Yosys cells. These are not gates, and a cell can be a "
        "wide adder or multiplexer.",
    ]
    if config.mutation.coi_targets:
        limits.append(
            "Mutants outside the cone of influence of coi_targets were not made, and the others "
            "were compared with the design at these outputs only. Nothing is claimed about the "
            "other outputs."
        )
    if config.mutation.stratified:
        of = " of the classes without strict coverage" * bool(
            config.mutation.strict_coverage_classes
        )
        limits.append(
            f"The kill rates{of} come from a sample. The confidence interval covers the sampling "
            "error for these mutation operators, and no other error."
        )
    return limits


def _replay(config: Config, stages: dict) -> list[dict]:
    """Commands that repeat the run, or one step of it."""
    options = "".join(f" {word}" for word in config.options)
    steps = [
        {"step": "full gate", "cwd": "config directory",
         "command": f"lemma-gate check --config {config.path.name}{options}"},
        {"step": "lint, RTL only", "cwd": "config directory",
         "command": stages["lint"]["rtl_strict"]["command"]},
        {"step": "lint, RTL with SVA", "cwd": "config directory",
         "command": stages["lint"]["rtl_with_sva"]["command"]},
    ]  # fmt: skip
    if stages["soundness"]["status"] != "NOT_RUN":
        steps += [
            {"step": job.replace("_", " "), "cwd": "output directory",
             "command": f"sby -f {job}.sby"}
            for job in ("golden_bmc", *stages["soundness"]["proof_jobs"], "golden_cover")
        ]  # fmt: skip
    if stages["mutation"]["status"] != "NOT_RUN":
        steps.append(
            {"step": "one mutant", "cwd": "output directory",
             "command": "sby -f mutants/<id>.sby"}
        )  # fmt: skip
    return steps


def write(directory: Path, attestation: dict) -> None:
    files = {"attestation.json": text(attestation), "REPORT.md": render(attestation)}
    for name, content in files.items():
        (directory / name).write_text(guard(content, name), encoding="utf-8")


def write_witnesses(directory: Path, config: Config, attestation: dict, shown: dict) -> None:
    """How the ports of each surviving mutant differ from the design, for the HTML report.

    ``shown`` holds "widths", the bits of each field of a port, and "witnesses".

    The file is not part of the attestation. A solver may find another input that shows the same
    difference, so two platforms can write different files for one result.
    """
    clocks = {"clocks": list(config.clocks)} if config.multiclock else {}
    data = {
        "schema": WITNESS_SCHEMA,
        "top": config.top,
        "clock": config.clock,
        **clocks,
        DIGEST: attestation[DIGEST],
        **shown,
    }
    content = json.dumps(data, indent=1) + "\n"
    (directory / WITNESSES).write_text(guard(content, WITNESSES), encoding="utf-8")


def render(attestation: dict) -> str:
    """Render REPORT.md. Everything in it comes from the attestation."""
    stages, source = attestation["stages"], attestation["source"]
    commit = source["git_commit"] or "not in a git commit"
    if source["git_dirty"]:
        commit += " (inputs have uncommitted changes)"
    lines = [
        f"# lemma-gate report: `{attestation['top']}`",
        "",
        *_disposition(attestation),
        f"**Verdict: {attestation['verdict']}**",
        "",
        f"- Attestation SHA-256: `{attestation[DIGEST]}`",
        f"- Cross-host SHA-256: `{cross_host_digest(attestation)}`",
        f"- Git commit: `{commit}`",
        *(
            [f"- Semantic model: `{model}`, see [Limits](#limits)"]
            if (model := semantics(attestation)[0])
            else []
        ),
        "",
        *table(("Stage", "Status", "Detail"), _stage_rows(stages)),
    ]

    lines += _dimensions(attestation)
    lines += _scale_and_cost(attestation)
    if names := stages["soundness"].get("renamed"):
        lines += ["", "Some labels are used more than once. Here each statement has its own name:"]
        lines += ["", *(f"- `{r['name']}` is `{r['label']}` at {panel.place(r)}" for r in names)]
    problems = _problems(stages)
    if problems:
        lines += ["", "## Findings", "", *(f"- {p}" for p in problems)]

    mutation = stages["mutation"]
    if mutation["status"] != "NOT_RUN":
        lines += ["", "## Mutants that were not killed", ""]
        certified = verdicts.is_certified(mutation["held_out"])
        shown = [(name.replace("_", "-"), verdicts.columns(mutation[name]))
                 for name in ("tuning", "held_out")]  # fmt: skip
        lines += table(("Split", *shown[0][1]), [(name, *s.values()) for name, s in shown])
        lines.append("")
        if certified:
            lines += _bounds(mutation)
        lines += _strict_coverage(mutation)
        lines += _by_fault_class(mutation)
        rows = [
            (name.replace("_", "-"), f"`{m['id']}`", f"{m['file']}:{m['line']}:{m['column']}",
             m["operator"], _code(m["original"]), _code(m["replacement"] or "(removed)"),
             m["class"], *([_code(verdicts.because(m))] if certified else []))
            for name in ("tuning", "held_out")
            for m in mutation[name]["mutants"]
            if m["outcome"] != "killed" or m["class"] == verdicts.KILLED_LATE
        ]  # fmt: skip
        header = ("Split", "Id", "Location", "Operator", "Original", "Mutant", "Class",
                  *(["Because"] if certified else []))  # fmt: skip
        lines += table(header, rows) if rows else ["None."]
        if open_ends := [m["id"] for name in ("tuning", "held_out")
                         for m in mutation[name]["mutants"] if unfinished(m)]:  # fmt: skip
            lines += [
                "",
                f"The solver stopped before it had checked every assertion on "
                f"{', '.join(f'`{i}`' for i in open_ends)}. An output differs there and no "
                "assertion was seen to fail, so each counts as a gap. With more time, one may.",
            ]
        salted = "seed and a secret salt" if mutation["salted"] else "public seed"
        lines += [
            "",
            f"Split by {salted} (seed {mutation['seed']}). "
            f"{mutation['generated']} mutants generated, {mutation['drawn']} drawn, "
            f"{len(mutation['stillborn'])} did not elaborate and {len(mutation['inactive'])} "
            "gave the netlist of the design; these are not counted."
            + (
                f" {len(mutation['duplicates'])} gave the netlist of another mutant."
                if "duplicates" in mutation
                else ""
            ),
            "",
            f"- Tuning bank: `{mutation['commitments']['tuning_sha256']}`",
            f"- Held-out bank: `{mutation['commitments']['held_out_sha256']}`",
            "",
            *([_effort(mutation["effort"])] if "effort" in mutation else []),
            f"Equivalence check: {mutation['equivalence']['method']}.",
            *(f"- Assumes: {a}." for a in mutation["equivalence"]["assumptions"]),
        ]

    lines += _assurance(attestation)
    lines += _traceability(attestation) + _stage0(attestation) + _suite(attestation)
    if agent := attestation.get("agent"):
        lines += ["", "## Author of the assertions, as named in the config", ""]
        lines += table(("Setting", "Value"), sorted(agent.items()))
    lines += ["", "## Assumptions", ""]
    lines += [f"- {a}" for a in attestation["settings"]["generated_assumptions"]] or [
        "- None added by lemma-gate."
    ]
    lines += ["- Any `assume property` in the SVA files listed below."]
    lines += ["", "## Inputs", ""]
    lines += table(
        ("File", "SHA-256"), [(f"`{k}`", f"`{v}`") for k, v in source["files_sha256"].items()]
    )
    lines += ["", "## Hand-over files", ""]
    lines += table(
        ("File in `export/`", "SHA-256"),
        [(f"`{k}`", f"`{v}`") for k, v in sorted(attestation["exports_sha256"].items())],
    )
    lines += ["", "Checked for portability as source text. Not run in a commercial tool."]
    lines += ["", "## Tools", ""]
    lines += table(("Tool", "Version"), sorted(attestation["tools"].items()))
    if container := attestation.get("container"):
        lines += ["", "## Container", ""]
        lines += table(("Pinned input", "Value"), sorted(container.items()))
    lines += ["", "## Replay", ""]
    lines += table(
        ("Step", "Run in", "Command"),
        [(s["step"], s["cwd"], _code(s["command"])) for s in attestation["replay"]],
    )
    model, meaning = semantics(attestation)
    said = [f"Semantic model `{model}`. {meaning}"] if model else []
    lines += ["", "## Limits", "", *(f"- {limit}" for limit in [*said, *attestation["limits"]]), ""]
    return "\n".join(lines)


def _disposition(attestation: dict) -> list[str]:
    """The first lines of a record with LVEF. The verdict of the gate stands below them."""
    if not lvef.is_record(attestation):
        return []
    return [f"**Disposition: {lvef.label(attestation)}** "
            f"({attestation['schema_version']})", "",
            attestation["disposition_basis"]["meaning"], "",
            f"_{attestation['decision_support']}_", ""]  # fmt: skip


def point(found: dict) -> str:
    """An open point as one line. The severity came with LVEF 2.0."""
    severity = f"[{found['severity']}] " if "severity" in found else ""
    return f"{severity}{found['count']} {found['text']}"


def dimension_rows(attestation: dict) -> list[tuple[str, str, str]]:
    """(dimension, value, detail) for the tables of all reports."""
    d = attestation["dimensions"]
    rows = []
    for split in lvef.SPLITS:
        score = d["assertion_effectiveness"][split]
        name = f"Assertion effectiveness, {split.replace('_', '-')}"
        if score is None:
            rows.append((name, "not graded", ""))
            continue
        kinds = [k for k in ("certified", "effective", "raw") if k in score]
        shown = [f"{kind} {with_interval(score[kind])}" for kind in kinds]
        detail = {
            lvef.SAMPLE: "a sample of the catalogue",
            lvef.CENSUS: "every fault that can be graded",
            lvef.MIXED: "a sample and classes that were graded in full, so no interval for both: "
            "see the parts in attestation.json",
        }[score["basis"]]
        rows.append((name, "; ".join(shown), detail))
        if minimal := score.get("minimal_set"):
            rows.append(_minimal_row(split, minimal))
    if "state_and_output_coverage" in d:
        rows += _influence_rows(d)
    complete, certain = d["assessment_completeness"], d["classification_certainty"]
    left = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in complete["not_finished"].items() if n)
    value = "not started"
    detail = (complete["stopped_by"] or {}).get("detail", "an earlier check did not pass")
    if complete["declared"] == 0:
        value, detail = "no fault", "the catalogue has none that can be graded"
    elif complete["declared"] is not None:
        value = f"{complete['percent']:g} %"
        detail = f"{complete['finished']} of {complete['declared']} fault checks ended"
        detail += f"; not ended: {left}" * bool(left)
    rows.append(("Assessment completeness", value, detail))
    value, detail = "nothing to classify", ""
    if certain["classified"] is not None:
        value = f"{certain['percent']:g} %"
        detail = (f"{certain['conclusive']} conclusive, {certain['undecided']} undecided, of "
                  f"{certain['classified']}")  # fmt: skip
    rows.append(("Classification certainty", value, detail))
    scope = d["catalogue_scope"]
    counts = [f"{'no' if scope[k] is None else scope[k]} {k}"
              for k in ("completed", "excluded", "unsupported", "inconclusive")]  # fmt: skip
    made = scope["faults"]
    detail = f"of {made['generated']} faults made; unsupported are statements" if made else ""
    rows.append(("Catalogue scope", ", ".join(counts), detail))
    rows.append(("Reproducibility status", d["reproducibility_status"], d["reproducibility_basis"]))
    rows.append(("Assessment mode", d["assessment_mode"], d["assessment_mode_basis"]))
    return rows


def _minimal_row(split: str, minimal: dict) -> tuple[str, str, str]:
    rate = minimal["certified_rate"]
    value = "none" if rate is None else (
        f"{minimal['killed']}/{minimal['elements']} = {rate:.2%}")  # fmt: skip
    detail = (f"{minimal['elements']} elements stand for {minimal['mutants']} faults: whoever "
              "notices these notices the others too")  # fmt: skip
    return f"Minimal set, {split.replace('_', '-')}", value, detail


def _influence_rows(dimensions: dict) -> list[tuple[str, str, str]]:
    """Beside the kill rate: what can the suite see, and what was it asked to check?"""
    seen, asked, rows = dimensions["state_and_output_coverage"], None, []
    for kind in ("registers", "outputs"):
        name = f"{kind.capitalize()} that influence an assertion"
        if not seen["measured"]:
            rows.append((name, "not measured", seen["reason"]))
            continue
        one = seen[kind]
        value = f"{one['observed']} of {one['total']}"
        if one["percent"] is not None:
            value += f", {one['percent']:g} %"
        rows.append((name, value, f"inverted one at a time; {one['in_cone']} more are read by an "
                     f"assertion, {one['not_reached']} by none"))  # fmt: skip
    if asked := dimensions["requirement_traceability"]:
        others = ", ".join(f"{asked[k]} {k}" for k in ("BOUNDED", "UNKNOWN", "MISSING"))
        rows.append(("Requirement traceability", f"{asked['PROVEN']} of {asked['of']} PROVEN",
                     others))  # fmt: skip
    return rows


def with_interval(rate: dict) -> str:
    if rate["rate"] is None:
        return "none"
    text = f"{rate['killed']}/{rate['counted']} = {rate['rate']:.2%}"
    if ci := rate.get("wilson_95") or rate.get("exact_95"):
        text += f" [{ci['low']:.2%}, {ci['high']:.2%}]"
        if exact := rate.get("lower_bound"):
            text += f", lower bound {exact['low']:.2%}"
        if places := rate.get("cluster_bootstrap_95"):
            text += f", by statement [{places['low']:.2%}, {places['high']:.2%}]"
    return text


BRACKETS = {
    lvef.VERSION_1: "Brackets: 95 % Wilson interval. There is no total score.",
    lvef.SCHEMA_VERSION: "Brackets: exact 95 % interval of a sample. A census has none, because "
    "nothing is estimated. The lower bounds of both splits hold together with 95 %. There is no "
    "total score.",
}


def criterion_rows(attestation: dict) -> list[tuple[str, str, str, str]]:
    return [
        (c["requirement"], c["set_by"], c["result"], c["measured"])
        for c in attestation["disposition_basis"]["criteria"]
    ]


def policy_line(attestation: dict) -> str:
    policy = attestation["acceptance_policy"]
    if profile := policy.get("profile"):
        changed = ", ".join(profile["changed"])
        said = f"with changes to {changed}" if changed else "unchanged"
        return (f"Policy profile {profile['name']}, version {profile['version']}, {said}. "
                f"Its name here: {policy['name']}, version {policy['version']}.")  # fmt: skip
    whose = "declared in lemma.yaml" if policy["declared_by_customer"] else (
        "the thresholds of the gate, because lemma.yaml has no section policy")  # fmt: skip
    return f"Policy {policy['name']}, version {policy['version']}: {whose}."


def _dimensions(attestation: dict) -> list[str]:
    if not lvef.is_record(attestation):
        return []
    lines = ["", "## Assessment dimensions", ""]
    lines += table(("Dimension", "Value", "Detail"), dimension_rows(attestation))
    lines += ["", BRACKETS[attestation["schema_version"]], ""]
    lines += [attestation["dimensions"]["catalogue_scope"]["statement"]]
    lines += ["", "## Acceptance criteria", "", policy_line(attestation), ""]
    lines += table(("Criterion", "Set by", "Result", "Measured"), criterion_rows(attestation))
    if points := attestation["disposition_basis"]["open_points"]:
        lines += ["", "Open points, which a person has to accept or close:", ""]
        lines += [f"- {point(p)}" for p in points]
    lines += ["", f"## {action_plan.TITLE}", ""]
    if steps := action_plan.steps(attestation):
        lines += table(action_plan.COLUMNS, [step.cells() for step in steps])
    else:
        lines.append("No step follows from this record.")
    return [*lines, "", f"_{attestation['decision_support']}_"]


def _assurance(attestation: dict) -> list[str]:
    """What the audit of the passing assertions found."""
    record = panel.record_of(attestation)
    if record is None:
        return []
    lines = ["", "## Assurance of the assertions that pass", ""]
    lines += table(("Question", "Result", "Detail"),
                    [(t.label, t.value, t.detail) for t in panel.tiles(record)])  # fmt: skip
    if record["findings"]:
        lines += ["", *table(
            ("Finding", "Name", "Location", "What was seen"),
            [(panel.TITLES[f["kind"]], f"`{f['name']}`", panel.place(f), f["text"])
             for f in record["findings"]],
        )]  # fmt: skip
    lines += ["", *table(
        ("Assertion", "Trigger", "Kills", "Clauses checked", "Dead"),
        [(f"`{r['name']}`", r["trigger"], panel.kills_of(r), r["clauses_checked"],
          r["clauses_dead"]) for r in record["assertions"]],
    )]  # fmt: skip
    if stronger := [d for d in record["clauses"]["dead"] if d["stronger"]]:
        lines += ["", "Each of these stronger properties is proven for the design as it is:", ""]
        lines += table(
            ("Assertion", "Stronger property", "Survivors that it would catch"),
            [(f"`{d['assertion']}`", _code(d["stronger"]),
              ", ".join(f"`{i}`" for i in d["would_catch"]) or "none") for d in stronger],
        )  # fmt: skip
    if record["assumptions"]:
        lines += ["", *table(
            ("Assumption", "Location", "Assertions that fail without it"),
            [(f"`{a['name']}`", panel.place(a), panel.resting_on(a))
             for a in record["assumptions"]],
        )]  # fmt: skip
    return [*lines, "", *(f"- {limit}" for limit in record["limits"])]


def stage0_rows(attestation: dict) -> list[tuple[str, str, str, str]]:
    """(rule, subject, decision, where that stands) of each decision of Stage 0."""
    found = attestation.get("stage0", {})
    return [
        (d["rule_id"], d["subject"] or "unnamed", d["decision"],
         ", ".join(f"{p['file']}:{p['line']}" for p in d["because"]))
        for d in found.get("dispatch", [])
    ]  # fmt: skip


def requirement_rows(attestation: dict) -> list[tuple[str, ...]]:
    """(requirement, status, what it says, assertions with their place, why) of the matrix."""
    found = attestation.get("requirement_traceability", {})
    return [
        (r["id"], r["status"], r["text"],
         ", ".join(f"{a['name']} ({a['file']}:{a['line']})" for a in r["assertions"]) or "none",
         r["because"])
        for r in found.get("requirements", [])
    ]  # fmt: skip


def copy_rows(attestation: dict) -> list[tuple[str, ...]]:
    """(assertion, its place, status, what stands in the RTL too) of each suspected copy."""
    rows = []
    for row in attestation.get("copy_check", {}).get("assertions", []):
        for found in row["copied"][:1]:
            what = f"{found['cells']} operators, as in "
            if rtl := found["rtl"]:
                what += f"{rtl['file']}:{rtl['line']}"
            else:
                what = f"{found['cells']} operators, {row['cone_share']:.0%} of the logic it checks"
            rows.append((row["name"], f"{row['file']}:{row['line']}", row["status"], what))
    return rows


def copy_summary(found: dict) -> str:
    """One sentence about the search for copies of the RTL."""
    if not found["checked"]:
        return f"Nobody looked for assertions that repeat the RTL: {found['reason']}."
    size = found["min_copied_cells"]
    rule = {
        "structure": f"an expression of {size} or more operators that is written like one in the "
        "design and proven equal to it",
        "meaning": f"an expression of {size} or more operators that is proven equal to a signal "
        "inside the design, or a monitor as large as the logic that it checks",
    }[found["rule"]]
    known = [r for r in found["assertions"] if r["status"] != "NOT_CHECKED"]
    said = f"{len(known)} assertions were searched for {rule}."
    if names := found["not_graded"]:
        return f"{said} The kills of {len(names)} do not count in any rate."
    return f"{said} No assertion is left out of the grading."


def _traceability(attestation: dict) -> list[str]:
    lines = []
    if found := attestation.get("requirement_traceability"):
        seen = found["coverage"]
        lines += ["", "## Requirements", "", f"{seen['proven']} of {seen['of']} are proven.", ""]
        if not found["declared"]:
            lines += ["lemma.yaml lists no `requirements`, so one without an assertion cannot be "
                      "seen here.", ""]  # fmt: skip
        head = ("Requirement", "Status", "Text", "Assertions", "Because")
        lines += table(head, requirement_rows(attestation))
    if found := attestation.get("copy_check"):
        lines += ["", "## Assertions that may repeat the RTL", "", copy_summary(found)]
        if rows := copy_rows(attestation):
            lines += ["", *table(("Assertion", "At", "Status", "In the design too"), rows)]
    return lines


def _stage0(attestation: dict) -> list[str]:
    found = attestation.get("stage0")
    if not found:
        return []
    lines = ["", "## Stage 0: the design after elaboration", ""]
    if "ports" not in found:
        return [*lines, f"slang did not elaborate the design, so nothing here rests on it: "
                        f"{found['reason']}"]  # fmt: skip
    lines.append(
        f"{len(found['ports'])} ports and {len(found['parameters'])} parameters, read from slang. "
        "attestation.json has each one with its width and its line."
    )
    if rows := stage0_rows(attestation):
        lines += ["", *table(("Rule", "Subject", "Decision", "From"),
                              [(r, f"`{s}`", d, w) for r, s, d, w in rows])]  # fmt: skip
    return lines


def _suite(attestation: dict) -> list[str]:
    """How a suite was read that was written for another tool."""
    read = attestation.get("suite")
    if not read:
        return []
    lines = ["", "## The suite as it was read", ""]
    lines.append(
        f"{read['assertions_checked']} of {read['assertions_written']} assertions were checked, "
        f"with {read['assumptions']} assumptions and {read['covers']} covers."
    )
    if read["free_signals"]:
        names = ", ".join(f"`{n}`" for n in read["free_signals"])
        lines.append(f"These signals of the suite have no driver and take any value: {names}.")
    if read["set_aside"]:
        lines += ["", "Taken out by name in lemma.yaml, and not counted as checked:", ""]
        lines += table(
            ("Statement", "Location", "Reason"),
            [(f"`{a['name']}`", panel.place(a), a["reason"]) for a in read["set_aside"]],
        )
    return lines


def _scale_and_cost(attestation: dict) -> list[str]:
    """The size of the design, the sample and what the run took, or nothing without them."""
    scale = attestation.get("design_scale")
    if not scale:
        return []
    rows = [
        ("Modules / instances", f"{scale['module_count']} / {scale['instance_count']}"),
        ("Yosys cells (word-level, not gates)", scale["yosys_cell_count"]),
        ("Flip-flop bits / memory bits", f"{scale['dff_count']} / {scale['memory_bits']}"),
        ("Port bits", scale["port_bits"]),
    ]
    mutation = attestation["stages"]["mutation"]
    if coi := mutation.get("coi"):
        rows.append(
            ("Cone of influence",
             f"{coi['yosys_cells_in_cone']} of {coi['yosys_cells_total']} cells "
             f"(-{coi['cell_reduction']:.1%}), {coi['mutants_in_cone']} of "
             f"{coi['mutants_before']} mutants (-{coi['mutant_reduction']:.1%})")
        )  # fmt: skip
    if sampling := mutation.get("sampling"):
        rows.append(
            ("Stratified sample", f"{sampling['sampled_size']} graded, {sampling['examined']} "
             f"examined, {sampling['population_size']} in the population")
        )  # fmt: skip
        for split in ("tuning", "held_out"):
            score = sampled(mutation[split])
            what = "kill rate of the sample" if score is not mutation[split] else "kill rate"
            for name, ci in mutation[split].get("confidence_intervals", {}).items():
                low, high = ci["wilson_ci_95_low"], ci["wilson_ci_95_high"]
                rows.append(
                    (f"{split.replace('_', '-').capitalize()} {name} {what}, 95 % interval",
                     f"{score[f'{name}_kill_rate']:.2%} [{low:.2%}, {high:.2%}]")
                )  # fmt: skip
        if mutation.get("strict_ci_gate"):
            rows.append(("Threshold", "also for the lower bound of the interval (strict_ci_gate)"))
    if found := mutation.get("simulation"):
        rows += simulation_rows(found, attestation.get(TELEMETRY, {}))
    if cost := attestation.get(TELEMETRY):
        median, high, most = cost["solver_p50_p95_max_s"]
        rows += [
            ("Peak memory of one tool process", f"{cost['peak_rss_mb']} MB"),
            ("Solver job p50 / p95 / max", f"{median} / {high} / {most} s"),
            ("Mutants graded per minute", cost["mutants_per_minute"]),
            ("Wall time", wall_time(cost)),
        ]
    return ["", "## Design scale and telemetry", "", *table(("What", "Value"), rows)]


def wall_time(cost: dict) -> str:
    """What a run took. If machines shared the proofs, their time is added up, see shares.py."""
    text = f"{cost['wall_s']} s with {cost['workers']} worker(s)"
    if "machines" not in cost:
        return text
    return (
        f"{text} on each machine: the sum of {cost['machines']} machines that shared the proofs, "
        f"{cost['elapsed_s']} s from start to end without waiting for a machine"
    )


def simulation_rows(found: dict, cost: dict) -> list[tuple[str, object]]:
    """What the simulation before the proofs did, and what it left for them."""
    if not found["used"]:
        return [("Simulation before the proofs", f"not used: {found['reason']}")]
    one, graded = found["meta_mutant"], found["killed"] + found["left_for_formal"]
    rows = [
        ("Mutants in one netlist", f"{one['mutants_in_one_netlist']}, and "
         f"{one['elaborated_alone']} elaborated alone"),
        ("Killed in the simulation", f"{found['killed']} of {graded} graded "
         f"({found['killed'] / max(graded, 1):.1%}), {found['left_for_formal']} left for the "
             "proofs"),
        ("Stimulus", f"{found['episodes']} episodes, {found['cycles']} cycles"),
    ]  # fmt: skip
    if cycles := cost.get("simulated_cycles"):
        rows.append(("Simulated cycles in all", cycles))
    return rows


def sampled(score: dict) -> dict:
    """The counts that the confidence intervals of a split are about."""
    return score.get("sampled", score)


def strict_rows(mutation: dict) -> list[tuple]:
    """(class, generated, outside the cone, not gradable, graded, killed, equivalent, gaps) of
    each class with strict coverage, over both splits. Nothing if there is none."""
    rows = []
    # Sorted, as in the file, so a report made from the file is the same as the first one.
    for name, made in sorted(mutation.get("strict_coverage", {}).get("by_fault_class", {}).items()):
        scores = [mutation[s].get("by_fault_class", {}).get(name) for s in ("tuning", "held_out")]
        if "fault_classes" not in mutation:  # operator mutants only
            scores = [mutation[s] for s in ("tuning", "held_out")]

        def total(key: str, scores: list = scores) -> int:
            return sum(s[key] for s in scores if s)

        idle = made["does_not_elaborate"] + made["no_effect"] + made["same_circuit_as_another"]
        rows.append(
            (name, made["generated"], made["outside_the_cone"], idle, total("total"),
             total("killed"), total("proven_equivalent"),
             total("survived_real") + total("equiv_undecided"))
        )  # fmt: skip
    return rows


def _bounds(mutation: dict) -> list[str]:
    """What the certified kill rate of a sample says about all faults, and how it was found."""
    rows, methods = [], []
    for split in ("tuning", "held_out"):
        low = mutation[split]["lower_bounds"]["certified"]
        methods.append(scaling.BOUND_METHODS[low["method"]])
        rows.append((split.replace("_", "-"), f"{low['killed']}/{low['counted']}",
                     low["population"], f"{low['low']:.2%}"))  # fmt: skip
    lines = []
    if set(methods) != {scaling.BOUND_METHODS[scaling.NO_ERROR]}:
        header = ("Split", "Killed of counted", "Faults in all, at most", "95 % lower bound")
        lines += ["What the sample says about the certified kill rate of all faults:", ""]
        lines += [*table(header, rows), ""]
    lines += [f"- {m[0].upper()}{m[1:]}." for m in dict.fromkeys(methods)]
    for split, end in mutation["population"].get("sequential", {}).items():
        if split != "batch":
            lines.append(f"- The {split.replace('_', '-')} split stopped after {end['graded']} "
                         f"mutants: {end['stopped_because']}.")  # fmt: skip
    return [*lines, ""]


def _strict_coverage(mutation: dict) -> list[str]:
    rows = strict_rows(mutation)
    if not rows:
        return []
    header = ("Fault class", "Generated", "Outside the cone", "Not gradable", "Graded", "Killed",
              "Proven equivalent", "Gaps")  # fmt: skip
    return [
        "### Strict coverage", "",
        "Every mutant of these classes was examined, and every one that can be graded was graded. "
        "Not gradable: it does not elaborate, changes nothing, or is the same circuit as another "
        "mutant.", "", *table(header, rows), "",
    ]  # fmt: skip


def _by_fault_class(mutation: dict) -> list[str]:
    """Both splits by fault class, or nothing if there are operator mutants only."""
    if "fault_classes" not in mutation:
        return []
    rows = [
        (name, split.replace("_", "-"), *verdicts.columns(s).values())
        for name in mutation["fault_classes"]
        for split in ("tuning", "held_out")
        for s in [mutation[split].get("by_fault_class", {}).get(name)]
        if s
    ]
    header = ("Fault class", "Split", *verdicts.columns(mutation["held_out"]))
    return ["### By fault class", "", *table(header, rows), "", "### Survivors", ""]


def _stage_rows(stages: dict) -> list[tuple[str, str, str]]:
    sound, vacuity, mutation = stages["soundness"], stages["non_vacuity"], stages["mutation"]
    messages = [m for r in ("rtl_strict", "rtl_with_sva") for m in stages["lint"][r]["messages"]]
    findings = stages["portability"]["findings"]
    waived = ", ".join(stages["lint"]["waived"])
    rows = [
        ("Lint and elaboration", stages["lint"]["status"],
         f"{len(messages)} message(s)" + (f", waived: {waived}" if waived else "")),
        ("SVA portability", stages["portability"]["status"], f"{len(findings)} finding(s)"),
    ]  # fmt: skip
    if "port_only" in stages:
        port_only = stages["port_only"]
        rows.append(
            ("Port-only SVA", port_only["status"], f"{len(port_only['problems'])} problem(s)")
        )
    detail = ""
    if sound["status"] != "NOT_RUN":
        count = len(sound["assertions"])
        detail = f"{count} assertion(s); BMC {sound['bmc']}, unbounded proof {sound['prove']}"
    rows.append(("Golden soundness", sound["status"], detail))
    detail = ""
    if vacuity["status"] != "NOT_RUN":
        reached = sum(vacuity["covers"].values())
        detail = f"{reached}/{len(vacuity['covers'])} covers and triggers reached"
    rows.append(("Non-vacuity", vacuity["status"], detail))
    for name, title in (("tuning", "Tuning kill rate"), ("held_out", "Held-out kill rate")):
        if mutation["status"] == "NOT_RUN":
            rows.append((title, "NOT_RUN", ""))
            continue
        split = mutation[name]
        ok = not any(name in reason for reason in mutation["reasons"])
        shown = "; ".join(
            f"{basis} {split['killed']}/{verdicts.denominator(split, basis)} = "
            f"{split[f'{basis}_kill_rate']:.2%}"
            for basis in reversed(verdicts.bases(split))
        )
        limit = f"(threshold {split['threshold']:.2%} on {mutation['threshold_basis']})"
        rows.append((title, "PASS" if ok else "FAIL", f"{shown} {limit}"))
    return rows


def _problems(stages: dict) -> list[str]:
    problems = []
    for run_name in ("rtl_strict", "rtl_with_sva"):
        for m in stages["lint"][run_name]["messages"]:
            place = f"{m['file']}:{m['line']}: " if m["file"] else ""
            problems.append(f"Verilator {m['severity']} {m['rule']} {place}{m['message']}")
    for f in stages["portability"]["findings"]:
        problems.append(f"{f['severity']} {f['rule']} {f['file']}:{f['line']}: {f['message']}")
    problems += [f"port-only: {p}" for p in stages.get("port_only", {}).get("problems", [])]
    for name in ("soundness", "non_vacuity", "mutation"):
        problems += [f"{name}: {reason}" for reason in stages[name].get("reasons", [])]
    return problems


def _effort(effort: dict) -> str:
    engines = "; ".join(f"`{line}`" for _, line in sorted(effort["engines"].items()))
    return (f"Effort budget of each proof: {engines}, with k-induction up to "
            f"{effort['induction_depth']} cycles. The wall clock decides no class.")  # fmt: skip


def table(header: tuple, rows: list[tuple]) -> list[str]:
    def line(cells: tuple) -> str:
        return "| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |"

    return [line(header), "|" + " --- |" * len(header), *(line(row) for row in rows)]


def _code(text: str) -> str:
    return f"`{text}`"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
