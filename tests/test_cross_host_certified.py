"""Which parts of a certified record may differ between two hosts, and which may not.

The base is a real record. A host may find a kill with another trace, in another stage or cycle.
It may not reach another class, name another assumption, or use another tool, input or salt."""

import copy
import json
from pathlib import Path

import pytest

from lemma_gate.report import cross_host_digest

FOLDER = Path(__file__).parents[1] / "benchmarks/upstream_suite_alert_handler_esc_timer/certified"
RECORD = json.loads((FOLDER / "attestation.json").read_text(encoding="utf-8"))
SAME = cross_host_digest(RECORD)


@pytest.fixture
def record() -> dict:
    return copy.deepcopy(RECORD)


def first(record: dict, wanted: str) -> dict:
    rows = record["stages"]["mutation"]["tuning"]["mutants"]
    return next(row for row in rows if row["class"] == wanted)


def test_reading_the_digest_changes_nothing(record):
    cross_host_digest(record)
    assert record == RECORD


@pytest.mark.parametrize("other", ["KILLED", "KILLED_LATE"])
def test_a_kill_may_move_to_another_stage(record, other):
    first(record, "KILLED_SIM")["class"] = other
    record["stages"]["mutation"]["tuning"]["killed_sim"] -= 1
    assert cross_host_digest(record) == SAME


def test_a_kill_may_have_another_trace(record):
    row = first(record, "KILLED_SIM")
    row["killed_by"], row["kill_depth"] = ["another_assertion"], 99
    assert cross_host_digest(record) == SAME


def test_the_measured_cost_is_not_a_result(record):
    record["telemetry"]["mutants_per_minute"] = 1
    record["telemetry"]["peak_rss_mb"] = 1
    assert cross_host_digest(record) == SAME


@pytest.mark.parametrize("before", ["CERTIFIED_ESCAPE", "ASSUMPTION_MASKED", "EQUIV_UNDECIDED"])
def test_no_survivor_may_become_a_kill(record, before):
    first(record, before)["class"] = "KILLED"
    assert cross_host_digest(record) != SAME


def test_no_kill_may_become_a_survivor(record):
    first(record, "KILLED_SIM")["class"] = "CERTIFIED_ESCAPE"
    assert cross_host_digest(record) != SAME


def test_the_masking_assumption_is_a_result(record):
    first(record, "ASSUMPTION_MASKED")["masked_by"] = ["another_assumption"]
    assert cross_host_digest(record) != SAME


@pytest.mark.parametrize("split", ["tuning", "held_out"])
@pytest.mark.parametrize("key", ["killed", "total", "certified_kill_rate", "certified_escapes"])
def test_every_count_and_rate_is_a_result(record, split, key):
    record["stages"]["mutation"][split][key] += 1
    assert cross_host_digest(record) != SAME


def test_the_inputs_the_commitment_and_the_disposition_are_results(record):
    changes = (
        (record["source"]["files_sha256"], "certified/lemma.yaml", "0" * 64),
        (record["stages"]["mutation"]["commitments"], "salt_sha256", "0" * 64),
        (record, "disposition", "CRITERIA_MET"),
        (record["tools"], "lemma-gate", "0.0.0"),
    )
    for where, key, value in changes:
        kept = where[key]
        where[key] = value
        assert cross_host_digest(record) != SAME, key
        where[key] = kept
    assert cross_host_digest(record) == SAME
