"""The gate: every check in order, one verdict, one attestation."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from . import formal, lint, mutate, portability, report, tools
from .config import Config

SALT_VARIABLE = "LEMMA_GATE_HELD_OUT_SALT"
NOT_RUN = {"status": "NOT_RUN"}


@dataclass(frozen=True)
class Bank:
    """The two mutant sets of one design, fixed before any assertion is graded."""

    tuning: list[mutate.Mutant]
    held_out: list[mutate.Mutant]
    stillborn: list[mutate.Mutant]
    generated: int
    salt: str

    @property
    def commitments(self) -> dict[str, str]:
        return {
            "tuning_sha256": mutate.bank_sha256(self.tuning),
            "held_out_sha256": mutate.bank_sha256(self.held_out),
        }


def build_bank(workspace: formal.Workspace, jobs: int) -> Bank:
    config = workspace.config
    settings = config.mutation
    everything = [
        mutant
        for path in config.rtl
        for mutant in mutate.generate(path.read_text(encoding="utf-8"), config.name(path))
    ]
    drawn = mutate.select(everything, settings.seed, settings.max_mutants)
    valid, stillborn = formal.split_stillborn(workspace, drawn, jobs)
    salt = os.environ.get(SALT_VARIABLE, "")
    tuning, held_out = mutate.partition(valid, settings.seed, settings.held_out_fraction, salt)
    return Bank(tuning, held_out, stillborn, len(everything), salt)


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

    linted = lint.check(config, written)
    progress(f"lint         {linted['status']}")

    golden = {"soundness": NOT_RUN, "non_vacuity": NOT_RUN}
    if linted["rtl_with_sva"]["exit_code"] == 0:
        golden = formal.check_golden(workspace, jobs)
    progress(f"soundness    {golden['soundness']['status']}")
    progress(f"non-vacuity  {golden['non_vacuity']['status']}")

    mutation: dict = dict(NOT_RUN)
    if all(part["status"] == "PASS" for part in golden.values()):
        mutation = _grade(workspace, jobs, progress)

    stages = {"lint": linted, "portability": portable, **golden, "mutation": mutation}
    attestation = report.build(config, source, versions, stages)
    report.write(workspace.path, attestation)
    return attestation


def _grade(workspace: formal.Workspace, jobs: int, progress: Callable[[str], None]) -> dict:
    settings = workspace.config.mutation
    bank = build_bank(workspace, jobs)
    result: dict = {
        "seed": settings.seed,
        "salted": bool(bank.salt),
        "generated": bank.generated,
        "drawn": len(bank.tuning) + len(bank.held_out) + len(bank.stillborn),
        "stillborn": [m.id for m in bank.stillborn],
        "commitments": bank.commitments,
    }
    reasons = []
    for name, mutants, threshold in (
        ("tuning", bank.tuning, settings.tuning_threshold),
        ("held_out", bank.held_out, settings.held_out_threshold),
    ):
        graded = formal.grade(workspace, mutants, jobs)
        graded["threshold"] = threshold
        if not mutants:
            reasons.append(f"the {name} split is empty")
        elif not meets(graded["killed"], graded["total"], threshold):
            reasons.append(f"{name} kill rate {graded['kill_rate']:.2%} is below {threshold:.2%}")
        result[name] = graded
        label = name.replace("_", "-")
        progress(f"{label:<12} {graded['killed']}/{graded['total']} killed")
    return {"status": "FAIL" if reasons else "PASS", "reasons": reasons, **result}


def meets(killed: int, total: int, threshold: float) -> bool:
    """Compare the exact rate, not a rounded one, with the threshold."""
    return total > 0 and Fraction(killed, total) >= Fraction(str(threshold))
