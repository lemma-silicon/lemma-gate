"""The recorded strict grades: whole, about the sealed suites, and shown as they are.

They run no tool and need no download. The grades themselves are not repeated in CI.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest

from lemma_gate import executive, report, scaling

BENCHMARKS = Path(__file__).resolve().parent.parent / "benchmarks"
NAMES = ("opentitan_rv_timer", "opentitan_xbar_main")
WHERE_THEY_WENT = (
    "outside_the_cone",
    "graded",
    "does_not_elaborate",
    "no_effect",
    "same_circuit_as_another",
)


@pytest.fixture(params=NAMES)
def record(request) -> tuple[Path, dict]:
    folder = BENCHMARKS / request.param / "strict"
    return folder, json.loads((folder / "attestation.json").read_text())


def test_the_attestation_is_the_one_that_was_written(record):
    _, attestation = record
    assert report.digest(attestation) == attestation[report.DIGEST]


def test_every_input_is_an_input_of_the_sealed_grade(record):
    folder, attestation = record
    sealed = json.loads((folder.parent / "attestation.json").read_text())
    known = set(sealed["source"]["files_sha256"].values())
    config = hashlib.sha256((folder / "lemma.yaml").read_bytes()).hexdigest()
    suite = hashlib.sha256((folder.parent / "lemma_proposal.sv").read_bytes()).hexdigest()
    used = set(attestation["source"]["files_sha256"].values())
    assert suite in used and config in used
    assert used - {config} <= known


def test_no_security_or_temporal_fault_is_left_out(record):
    """Each generated fault is graded, or the record says why it cannot be."""
    _, attestation = record
    mutation = attestation["stages"]["mutation"]
    strict = mutation["strict_coverage"]
    for kind, found in strict["by_fault_class"].items():
        assert found["generated"] == sum(found[name] for name in WHERE_THEY_WENT), kind
        rows = [
            row
            for split in ("tuning", "held_out")
            for row in mutation[split]["mutants"]
            if row["fault_class"] == kind
        ]
        assert len(rows) == found["graded"], kind


def test_the_verdict_follows_from_the_counts(record):
    """PASS only if the lower end of the interval clears the threshold in both splits."""
    _, attestation = record
    mutation = attestation["stages"]["mutation"]
    assert mutation["strict_ci_gate"] is True
    clears = []
    for split in ("tuning", "held_out"):
        score = mutation[split]
        for part in ("exhaustive", "sampled"):
            left = score[part]["total"] - score[part]["proven_equivalent"]
            if not left:
                continue
            low = scaling.wilson(score[part]["killed"], left)[0]
            rate = score[part]["killed"] / left
            clears.append((low if part == "sampled" else rate) >= score["threshold"])
    assert (attestation["verdict"] == "PASS") == all(clears)
    assert bool(mutation["reasons"]) != all(clears)


def test_the_reports_name_every_fault_on_which_the_solver_stopped(record):
    folder, attestation = record
    text = (folder / "REPORT.md").read_text()
    assert text == report.render(attestation)
    stopped = [
        row["id"]
        for split in ("tuning", "held_out")
        for row in attestation["stages"]["mutation"][split]["mutants"]
        if report.unfinished(row)
    ]
    assert ("The solver stopped before" in text) == bool(stopped)
    page = (folder / "executive_triage.html").read_text()
    assert (f"On {len(stopped)} of them the solver did not finish" in page) == bool(stopped)
    assert ("uncommitted changes" in text) == ("not every input is in it" in page)


def without_generator(page: str) -> str:
    """The page without the tag that names the release of lemma-gate that drew it."""
    text, found = re.subn(r'<meta name="generator" content="lemma-gate [0-9.]+">', "", page)
    assert found == 1
    return text


def test_the_two_pages_are_made_from_this_attestation(record, tmp_path):
    folder, _ = record
    executive.write(folder / "attestation.json", tmp_path / "page.html")
    recorded = (folder / "executive_triage.html").read_text()
    drawn = (tmp_path / "page.html").read_text()
    assert without_generator(drawn) == without_generator(recorded)
    assert "://" not in recorded.replace("https://lemmasilicon.dev", "")
