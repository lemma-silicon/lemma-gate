"""The gate: every check in order, one verdict, one attestation."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import (
    equivalence,
    export,
    formal,
    lint,
    mutate,
    portability,
    ports,
    report,
    salt,
    scaling,
    tools,
    witness,
)  # fmt: skip
from .config import Config
from .meter import METER

NOT_RUN = {"status": "NOT_RUN"}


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
            path.read_text(encoding="utf-8"), config.name(path), settings.fault_classes
        )
    ]
    population, coi = everything, {}
    if settings.coi_targets:
        found = scaling.cone(config, workspace.path / "src")
        sources = {config.name(p): p.read_text(encoding="utf-8") for p in config.mutated}
        population = scaling.prune(everything, found, sources)
        coi = found.record(len(everything), len(population))
    if settings.stratified:
        # The order is public. What is secret is which of these mutants are held out.
        ordered = scaling.stratified_order(population, settings.seed, "")
        size = scaling.sample_size(settings.max_mutants_per_split, settings.held_out_fraction)
        parts = formal.draw(workspace, ordered, size, jobs)
    else:
        drawn = mutate.select(population, settings.seed, settings.max_mutants)
        parts = formal.triage(workspace, drawn, jobs)
    valid = parts[0]
    secret = salt.read()
    tuning, held_out = mutate.partition(valid, settings.seed, settings.held_out_fraction, secret)
    sampling = scaling.describe_sample(population, parts) if settings.stratified else {}
    return Bank(
        tuning, held_out, *parts[1:], len(everything), bool(secret), sampling, coi
    )  # fmt: skip


def run_check(
    config: Config,
    out: Path,
    jobs: int,
    extra_sva: dict[str, str] | None = None,
    progress: Callable[[str], None] = lambda _: None,
) -> dict:
    """Run the full gate, write attestation.json and REPORT.md, return the attestation.

    ``extra_sva`` holds properties that are not in the config, for example an
    agent's proposal. They are checked and hashed like the configured files.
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
    workspace = formal.Workspace(config, out)
    written = tuple(workspace.add_proposal(name, text) for name, text in extra_sva.items())

    sva = {config.name(p): p.read_text(encoding="utf-8") for p in config.sva} | extra_sva
    findings = portability.check(sva)
    portable = {
        "status": "FAIL" if any(f.severity == "error" for f in findings) else "PASS",
        "findings": [f.as_dict() for f in findings],
    }
    progress(f"portability  {portable['status']}")

    stages: dict = {}
    if config.port_only_sva:
        stages["port_only"] = ports.check(config, sva, workspace.path)
        progress(f"port-only    {stages['port_only']['status']}")

    linted = lint.check(config, written)
    progress(f"lint         {linted['status']}")

    golden = {"soundness": NOT_RUN, "non_vacuity": NOT_RUN}
    if linted["rtl_with_sva"]["exit_code"] == 0:
        golden = formal.check_golden(workspace, jobs)
    progress(f"soundness    {golden['soundness']['status']}")
    progress(f"non-vacuity  {golden['non_vacuity']['status']}")

    mutation: dict = dict(NOT_RUN)
    shown: dict = {"widths": {}, "witnesses": []}
    ready = [*golden.values(), *stages.values()]
    if all(part["status"] == "PASS" for part in ready):
        mutation, shown = _grade(workspace, jobs, progress)

    stages = {"lint": linted, "portability": portable, **stages, **golden, "mutation": mutation}
    exports = export.write(workspace.path / "export", config, sva)
    scale, telemetry = None, None
    if config.mutation.scaled:
        scale = scaling.describe(config, workspace.path / "src")
        telemetry = METER.summary(jobs)
    attestation = report.build(config, source, versions, stages, exports, scale, telemetry)
    report.write(workspace.path, attestation)
    report.write_witnesses(workspace.path, config, attestation, shown)
    return attestation


def _grade(
    workspace: formal.Workspace, jobs: int, progress: Callable[[str], None]
) -> tuple[dict, dict]:
    """The stage ``mutation``, and a witness for each survivor that a checker could kill."""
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
    reasons, witnesses = [], []
    layout = witness.Layout(workspace.config, workspace.path)
    for name, mutants, threshold in (
        ("tuning", bank.tuning, settings.tuning_threshold),
        ("held_out", bank.held_out, settings.held_out_threshold),
    ):
        graded = grade_split(prover, workspace, mutants, jobs)
        graded["threshold"] = threshold
        if settings.stratified:
            graded["sampled_size"] = graded["total"]
            graded["confidence_intervals"] = scaling.intervals(graded)
        basis = settings.threshold_basis
        if not mutants:
            reasons.append(f"the {name} split is empty")
        elif not denominator(graded, basis):
            reasons.append(f"every mutant of the {name} split is equivalent, so nothing was graded")
        elif not meets(graded["killed"], denominator(graded, basis), threshold):
            found = graded[f"{basis}_kill_rate"]
            reasons.append(f"{name} {basis} kill rate {found:.2%} is below {threshold:.2%}")
        result[name] = graded
        by_id = {m.id: m for m in mutants}
        for row in graded["mutants"]:
            path = prover.trace(by_id[row["id"]]) if row["class"] == equivalence.REAL else None
            shown = witness.extract(path, layout, workspace.config.clock) if path else None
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
    }  # fmt: skip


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
    return {
        "method": method.format(engine=config.mutation.equivalence_engine),
        "timeout": config.mutation.equivalence_timeout,
        "assumptions": equivalence.ASSUMPTIONS,
    }


def denominator(graded: dict, basis: str) -> int:
    """How many mutants the rate counts. Only a proven equivalent one is ever left out."""
    return graded["total"] - (graded["proven_equivalent"] if basis == "effective" else 0)


def meets(killed: int, total: int, threshold: float) -> bool:
    """Compare the exact rate, not a rounded one, with the threshold."""
    return total > 0 and Fraction(killed, total) >= Fraction(str(threshold))
