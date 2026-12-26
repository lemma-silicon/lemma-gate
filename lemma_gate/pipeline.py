"""The gate: every check in order, one verdict, one attestation."""

from __future__ import annotations

import tempfile
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import (
    assurance,
    equivalence,
    export,
    formal,
    lint,
    multiclock,
    mutate,
    portability,
    ports,
    report,
    salt,
    scaling,
    suite,
    tools,
    witness,
)  # fmt: skip
from .config import Config, ConfigError
from .lowering import UnsupportedSVA
from .meter import METER
from .thresholds import denominator, is_census, meets, shortfalls  # noqa: F401

NOT_RUN = {"status": "NOT_RUN"}
_NO_LINT = {"command": "", "exit_code": None, "messages": []}


@dataclass(frozen=True)
class Bank:
    """The two mutant sets of one design, fixed before any assertion is graded."""

    tuning: list[mutate.Mutant]
    held_out: list[mutate.Mutant]
    stillborn: list[mutate.Mutant]
    inactive: list[mutate.Mutant]
    twins: list[mutate.Mutant]
    generated: int
    salted: bool  # the salt itself is not kept
    sampling: dict = field(default_factory=dict)  # with stratified sampling only
    coi: dict = field(default_factory=dict)  # with coi_targets only
    strict: dict = field(default_factory=dict)  # with strict_coverage_classes only

    def sizes(self) -> dict[str, dict[str, int]]:
        """{split: {fault class: number of mutants}}."""
        return {
            name: dict(sorted(Counter(m.fault_class for m in split).items()))
            for name, split in (("tuning", self.tuning), ("held_out", self.held_out))
        }

    @property
    def commitments(self) -> dict[str, str]:
        return {
            "tuning_sha256": mutate.bank_sha256(self.tuning),
            "held_out_sha256": mutate.bank_sha256(self.held_out),
        }


def grade_nothing(prover: equivalence.Prover, mutants: list[mutate.Mutant], jobs: int) -> dict:
    """The score of a suite without assertions: no mutant is killed, and each gets a class."""
    rows = [{"id": m.id, "outcome": "survived", "killed_by": []} for m in mutants]
    return prover.classify({"mutants": rows}, mutants, jobs)


def build_bank(workspace: formal.Workspace, jobs: int) -> Bank:
    config = workspace.config
    settings = config.mutation
    everything = [
        mutant
        for path in config.mutated
        for mutant in mutate.generate(
            path.read_text(encoding="utf-8"),
            config.name(path),
            settings.fault_classes,
            config.multiclock,
        )
    ]
    population, coi = everything, {}
    if settings.coi_targets:
        found = scaling.cone(config, workspace.path / "src")
        sources = {config.name(p): p.read_text(encoding="utf-8") for p in config.mutated}
        population = scaling.prune(everything, found, sources)
        coi = found.record(len(everything), len(population))
    # Every mutant of a class with strict coverage is taken. The limits are for the others.
    classes = settings.strict_coverage_classes
    every, rest = _by_coverage(population, classes)
    if settings.stratified:
        # The order is public. What is secret is which of these mutants are held out.
        ordered = scaling.stratified_order(rest, settings.seed, "")
        size = scaling.sample_size(settings.max_mutants_per_split, settings.held_out_fraction)
        parts = formal.draw(workspace, ordered, size, jobs, every)
    else:
        drawn = mutate.select(rest, settings.seed, settings.max_mutants)
        parts = formal.triage(workspace, [*every, *drawn], jobs)
    secret = salt.read()
    # Both groups are split on their own, so that each limit holds for each split.
    halves = [
        mutate.partition(group, settings.seed, settings.held_out_fraction, secret)
        for group in _by_coverage(parts[0], classes)
    ]
    tuning, held_out = (mutate.by_position([*a, *b]) for a, b in zip(*halves, strict=True))
    sampling, strict = {}, {}
    if settings.stratified:
        drawn = tuple(_by_coverage(part, classes)[1] for part in parts)
        sampling = scaling.describe_sample(rest, drawn)
    if classes:
        strict = scaling.describe_strict(everything, population, parts, classes)
    return Bank(
        tuning, held_out, *parts[1:], len(everything), bool(secret), sampling, coi, strict
    )  # fmt: skip


def _by_coverage(
    mutants: list[mutate.Mutant], strict: tuple[str, ...]
) -> tuple[list[mutate.Mutant], list[mutate.Mutant]]:
    """(mutants of the classes that are covered in full, all others), each in the same order."""
    return (
        [m for m in mutants if m.fault_class in strict],
        [m for m in mutants if m.fault_class not in strict],
    )


def run_check(
    config: Config,
    out: Path,
    jobs: int,
    extra_sva: dict[str, str] | None = None,
    progress: Callable[[str], None] = lambda _: None,
    keep_stopped: bool = False,
) -> dict:
    """Run the full gate, write attestation.json and REPORT.md, return the attestation.

    ``extra_sva`` holds properties that are not in the config, for example an
    agent's proposal. They are checked and hashed like the configured files.

    With ``keep_stopped``, a run that the memory of the machine or an unsupported property ends
    leaves a record too. Its verdict is NOT_ISSUED. Without it, the error goes to the caller.
    """
    extra_sva = extra_sva or {}
    versions = tools.versions(
        (config.formal.bmc_engine, config.formal.prove_engine, config.formal.cover_engine)
    )
    if config.frontend == "verilog":
        versions["sv2v"] = tools.version("sv2v")
    salt.read()  # an unusable salt stops the run before any work is done
    scaling.check_targets(config)
    METER.start()
    source = report.describe_source(config, extra_sva)
    try:
        workspace = formal.Workspace(config, out)
        written = tuple(workspace.add_proposal(name, text) for name, text in extra_sva.items())
    except UnsupportedSVA as error:
        if not keep_stopped:
            raise
        progress(f"unsupported  {error}")
        return _write_unread(config, out, source, versions, tuple(extra_sva), str(error))

    sva = {config.name(p): p.read_text(encoding="utf-8") for p in config.sva} | extra_sva
    findings = portability.check(workspace.sva)
    portable = {
        "status": "FAIL" if any(f.severity == "error" for f in findings) else "PASS",
        "findings": [f.as_dict() for f in findings],
    }
    progress(f"portability  {portable['status']}")

    stages: dict = {}
    if config.port_only_sva:
        stages["port_only"] = ports.check(config, sva, workspace.path)
        progress(f"port-only    {stages['port_only']['status']}")

    check_inline(workspace)
    linted = lint.check(config, written, workspace.prepared())
    progress(f"lint         {linted['status']}")

    golden = {"soundness": NOT_RUN, "non_vacuity": NOT_RUN}
    mutation: dict = dict(NOT_RUN)
    shown: dict = {"widths": {}, "witnesses": []}
    graded: dict[str, assurance.Graded] = {}
    assured = {"status": "NOT_RUN"} if config.assurance.enabled else None
    stage, stopped = "soundness", None
    try:
        if linted["rtl_with_sva"]["exit_code"] == 0:
            golden = formal.check_golden(workspace, jobs)
        progress(f"soundness    {golden['soundness']['status']}")
        progress(f"non-vacuity  {golden['non_vacuity']['status']}")
        stage = "mutation"
        ready = [*golden.values(), *stages.values()]
        if all(part["status"] == "PASS" for part in ready):
            mutation, shown, graded = _grade(workspace, jobs, progress)
        stage = "assurance"
        if assured:
            # It reads the triggers itself, so an assertion that is never triggered does not
            # stop it.
            if golden["soundness"]["status"] == "PASS":
                assured = assurance.audit(workspace, graded, jobs)
            progress(f"assurance    {assured['status']}")
    except tools.OutOfMemory as error:
        if not keep_stopped:
            raise
        stopped = {"kind": "memory_limit", "stage": stage, "detail": str(error)}
        progress(f"stopped      {error}")

    stages = {"lint": linted, "portability": portable, **stages, **golden, "mutation": mutation}
    read_suite = suite.describe(workspace) if config.suite.used else None
    exports = export.write(workspace.path / "export", config, sva)
    scale, telemetry = None, None
    if config.mutation.scaled and not stopped:
        scale = scaling.describe(config, workspace.path / "src")
        telemetry = METER.summary(jobs)
    attestation = report.build(
        config, source, versions, stages, exports, scale, telemetry, assured, read_suite,
        tuple(extra_sva), stopped,
    )  # fmt: skip
    report.write(workspace.path, attestation)
    report.write_witnesses(workspace.path, config, attestation, shown)
    return attestation


def _write_unread(
    config: Config, out: Path, source: dict, versions: dict, extra_sva: tuple[str, ...], detail: str
) -> dict:
    """The record of a run that ended at a property which the engine cannot check."""
    stages = {
        "lint": {**NOT_RUN, "waived": [], "rtl_strict": _NO_LINT, "rtl_with_sva": _NO_LINT},
        "portability": {**NOT_RUN, "findings": []},
        "soundness": NOT_RUN, "non_vacuity": NOT_RUN, "mutation": NOT_RUN,
    }  # fmt: skip
    stopped = {"kind": "unsupported", "stage": "suite", "detail": detail}
    attestation = report.build(
        config, source, versions, stages, {}, extra_sva=extra_sva, stopped=stopped
    )
    report.write(out, attestation)
    report.write_witnesses(out, config, attestation, {"widths": {}, "witnesses": []})
    return attestation


def replayed(
    config: Config, out: Path, jobs: int, first: dict, progress: Callable[[str], None]
) -> dict:
    """Run the gate again in a new directory, and write into the record whether it agrees."""
    if first.get("stopped"):
        return first
    progress("\nreplay       the same run again, in a new directory")
    with tempfile.TemporaryDirectory(prefix="lemma-replay-") as scratch:
        again = run_check(config, Path(scratch) / "out", jobs, None, progress, keep_stopped=True)
    attestation = report.with_replay(first, config, (), again)
    progress(f"replay       {attestation['dimensions']['reproducibility_status']}")
    report.write(out, attestation)
    shown = out / report.WITNESSES
    if shown.is_file():  # it names the attestation that it belongs to
        text = shown.read_text(encoding="utf-8").replace(
            first[report.DIGEST], attestation[report.DIGEST]
        )
        shown.write_text(text, encoding="utf-8")
    return attestation


def held_out_commitment(config: Config, jobs: int) -> dict:
    """The hash and the size of the held-out set, before any assertion is graded."""
    scaling.check_targets(config)
    with tempfile.TemporaryDirectory(prefix="lemma-holdout-") as scratch:
        bank = build_bank(formal.Workspace(config, Path(scratch) / "work"), jobs)
    return {
        "held_out_sha256": bank.commitments["held_out_sha256"],
        "faults": len(bank.held_out),
        "salted": bank.salted,
    }


def check_inline(workspace: formal.Workspace) -> None:
    """The RTL that is graded with its assertions must be the same circuit as the RTL as it is.

    To switch the assertions on can switch on other code too. Equal netlists settle it, and
    otherwise an unbounded proof has to.
    """
    prover = equivalence.Prover(workspace)
    for file, source in workspace.changed_by_assertions().items():
        if not prover.same(file, source):
            raise ConfigError(
                f"'suite.inline': with its assertions switched on, {file} is not proven to be the "
                "same circuit"
            )


def _grade(
    workspace: formal.Workspace, jobs: int, progress: Callable[[str], None]
) -> tuple[dict, dict, dict[str, assurance.Graded]]:
    """The stage ``mutation``, a witness for each survivor that a checker could kill, and the
    mutants with their class.
    """
    settings = workspace.config.mutation
    bank = build_bank(workspace, jobs)
    prover = equivalence.Prover(workspace)
    result: dict = {
        "seed": settings.seed,
        "salted": bank.salted,
        "generated": bank.generated,
        "drawn": sum(
            map(len, (bank.tuning, bank.held_out, bank.stillborn, bank.inactive, bank.twins))
        ),
        "stillborn": [m.id for m in bank.stillborn],
        "inactive": [m.id for m in bank.inactive],
        "commitments": bank.commitments,
        "threshold_basis": settings.threshold_basis,
        "equivalence": describe_equivalence(workspace.config),
    }
    if settings.classified:
        result["fault_classes"] = list(settings.fault_classes)
        result["duplicates"] = [m.id for m in bank.twins]
    if bank.coi:
        result["coi"] = bank.coi
    if bank.sampling:
        result["sampling"] = bank.sampling
    if bank.strict:
        result["strict_coverage"] = bank.strict
    if settings.strict_ci_gate:
        result["strict_ci_gate"] = True
    reasons, witnesses, seen = [], [], {}
    layout = witness.Layout(workspace.config, workspace.path)
    for name, mutants, threshold in (
        ("tuning", bank.tuning, settings.tuning_threshold),
        ("held_out", bank.held_out, settings.held_out_threshold),
    ):
        graded = grade_split(prover, workspace, mutants, jobs)
        graded["threshold"] = threshold
        if settings.stratified:
            apart = scaling.split_by_coverage(graded, settings.strict_coverage_classes)
            graded["sampled_size"] = apart["sampled"]["total"]
            graded["confidence_intervals"] = scaling.intervals(apart["sampled"])
            if bank.strict:
                graded |= apart
        reasons += shortfalls(name, graded, settings, threshold, is_census(bank.sampling))
        result[name] = graded
        by_id = {m.id: m for m in mutants}
        seen |= {r["id"]: (name, by_id[r["id"]], r["class"]) for r in graded["mutants"]}
        for row in graded["mutants"]:
            path = prover.trace(by_id[row["id"]]) if row["class"] == equivalence.REAL else None
            config = workspace.config
            clocks = config.clocks if config.multiclock else ()
            shown = witness.extract(path, layout, config.clock, clocks=clocks) if path else None
            if shown:
                witnesses.append({"id": row["id"], "split": name, **shown})
        label = name.replace("_", "-")
        progress(
            f"{label:<12} {graded['killed']}/{graded['total']} killed, "
            f"{graded['proven_equivalent']} proven equivalent, "
            f"raw {graded['raw_kill_rate']:.2%}, effective {graded['effective_kill_rate']:.2%}"
        )
    return {"status": "FAIL" if reasons else "PASS", "reasons": reasons, **result}, {
        "widths": layout.widths, "witnesses": witnesses,
    }, seen  # fmt: skip


def grade_split(
    prover: equivalence.Prover, workspace: formal.Workspace, mutants: list[mutate.Mutant], jobs: int
) -> dict:
    """Grade one set of mutants, then classify the survivors if the config asks for it."""
    began = time.monotonic()
    graded = formal.grade(workspace, mutants, jobs)
    METER.graded(len(mutants), time.monotonic() - began)
    if workspace.config.mutation.equivalence:
        return prover.classify(graded, mutants, jobs)
    rows = [
        {**m, "class": equivalence.KILLED if m["outcome"] == "killed" else equivalence.UNDECIDED}
        for m in graded["mutants"]
    ]
    return {**equivalence.summarize(rows), "equivalence_controls": {}, "mutants": rows}


def describe_equivalence(config: Config) -> dict:
    if not config.mutation.equivalence:
        return {"method": "not run", "assumptions": []}
    method = equivalence.METHOD
    if config.mutation.cone_slicing:
        seen = "coi_targets" if config.mutation.coi_targets else "all outputs"
        method = equivalence.STEP_METHOD.format(outputs=seen)
    elif config.mutation.coi_targets:
        method = method.replace("all outputs", "coi_targets")
    method = method.format(engine=config.mutation.equivalence_engine)
    if config.multiclock:
        method += "." + multiclock.METHOD
    return {
        "method": method,
        "timeout": config.mutation.equivalence_timeout,
        "assumptions": equivalence.assumptions(config),
    }
