"""The audit of the assertions that pass: dead clauses, assumptions, reset and kills."""

import json

import pytest
from conftest import AT, GOOD

from lemma_gate import assurance, html_report, report
from lemma_gate.cli import main
from lemma_gate.executive import collect
from lemma_gate.executive import render as executive

pytestmark = pytest.mark.eda

# a_pop holds without `!in_valid`, because a full slot takes nothing, and without `out_valid`,
# because an empty one without input stays empty. a_hollow is true of any two signals.
WEAK = f"""
  a_hold: assert property ({AT} out_valid && !out_ready |=> out_valid);
  a_load: assert property ({AT} in_valid && in_ready |=> out_valid && out_data == $past(in_data));
  a_pop: assert property ({AT} out_valid && out_ready && !in_valid |=> !out_valid);
  a_hollow: assert property ({AT} out_valid |-> out_valid || in_ready);
"""
ON = {"enabled": True}


def gate(config, out, expected=None) -> dict:
    code = main(["check", "--config", str(config), "--out", str(out), "--jobs", "4"])
    assert expected in (None, code)
    return json.loads((out / "attestation.json").read_text())


@pytest.fixture(scope="module")
def weak(tmp_path_factory):
    from conftest import RTL, checker

    folder = tmp_path_factory.mktemp("weak")
    (folder / "slot.sv").write_text(RTL)
    (folder / "slot_sva.sv").write_text(checker(WEAK))
    (folder / "lemma.yaml").write_text(
        "version: 1\ntop: slot\nclock: clk\nreset: {signal: rst_n, active: low}\nrtl: [slot.sv]\n"
        "sva: [slot_sva.sv]\nformal: {depth: 10}\nassurance: {enabled: true}\n"
    )
    return gate(folder / "lemma.yaml", folder / "out"), folder / "out"


def test_a_dead_clause_is_found_with_the_stronger_property(weak):
    record = weak[0][assurance.RECORD]
    dead = {(d["assertion"], d["clause"]): d for d in record["clauses"]["dead"]}
    assert set(dead) == {("a_pop", "!in_valid"), ("a_pop", "out_valid"),
                         ("a_hollow", "in_ready"), ("a_hollow", "out_valid")}  # fmt: skip
    found = dead["a_pop", "!in_valid"]
    assert found["kind"] == "condition"
    assert found["stronger"] == f"{AT} out_valid && out_ready |=> !out_valid"
    assert record["clauses"]["undecided"] == [] and record["clauses"]["not_checked"] == 0
    rows = {r["name"]: r for r in record["assertions"]}
    assert rows["a_load"]["clauses_dead"] == 0 and rows["a_load"]["clauses_checked"] == 2


def test_the_stronger_property_is_tried_on_the_survivors(weak):
    result = weak[0]
    record, mutation = result[assurance.RECORD], result["stages"]["mutation"]
    survivors = {
        m["id"]: m
        for split in ("tuning", "held_out")
        for m in mutation[split]["mutants"]
        if m["class"] == "SURVIVED_REAL"
    }
    dead = {(d["assertion"], d["clause"]): d["would_catch"] for d in record["clauses"]["dead"]}
    assert dead["a_pop", "!in_valid"] and set(dead["a_pop", "!in_valid"]) <= set(survivors)
    assert dead["a_hollow", "in_ready"] == []  # `out_valid |-> out_valid` notices nothing


def test_every_kill_of_every_assertion_is_known(weak):
    result = weak[0]
    record, mutation = result[assurance.RECORD], result["stages"]["mutation"]
    rows = {r["name"]: r for r in record["assertions"]}
    assert rows["a_hollow"]["zero_kill"] and not rows["a_load"]["zero_kill"]
    assert record["kill_matrix"] == {"complete": True, "faults": 0 + sum(
        mutation[s]["killed"] for s in ("tuning", "held_out"))}  # fmt: skip
    for split in ("tuning", "held_out"):
        for row in mutation[split]["mutants"]:
            killers = {n for n, r in rows.items() if row["id"] in r["kills"][split]}
            assert set(row["killed_by"]) <= killers
            assert bool(killers) == (row["outcome"] == "killed")
            alone = {n for n, r in rows.items() if row["id"] in r["only_killer_of"]}
            assert alone == (killers if len(killers) == 1 else set())
    kinds = {(f["kind"], f["name"]) for f in record["findings"]}
    assert ("zero_kill", "a_hollow") in kinds and record["status"] == "REVIEW"


def test_the_record_is_in_every_report(weak):
    result, out = weak
    text = (out / "REPORT.md").read_text()
    assert "## Assurance of the assertions that pass" in text
    assert "| Zero kills | `a_hollow` |" in text and "`!in_valid` can be dropped" in text
    found = collect(out / "attestation.json")
    page, short = html_report.render(found), executive(found)
    assert 'id="assurance"' in page and "a_hollow" in page
    assert "The assertions that pass" in short and "a_hollow" in short
    assert short.count('class="sheet"') == 2
    # The findings are about quality. They do not change the verdict unless the config says so.
    assert "assurance" not in result["failed_stages"]
    assert result["attestation_sha256"] == report.digest(result)


def test_a_suite_without_a_weakness_gets_a_clean_record(project, tmp_path):
    result = gate(project(GOOD, assurance=ON), tmp_path / "out", 0)
    record = result[assurance.RECORD]
    assert not [f for f in record["findings"] if f["kind"] == "zero_kill"], record["findings"]
    assert record["environment"]["checked"]
    assert record["assumptions"] == []


def test_an_assumption_that_hides_a_case_or_an_input_is_found(project, tmp_path):
    body = (
        GOOD
        + f"""
  a_small: assert property ({AT} out_valid |-> out_data < 4);
  m_small: assume property (@(posedge clk) in_data < 4);
  m_stuck: assume property ({AT} !(out_valid && out_ready));
  m_free: assume property (@(posedge clk) in_data == in_data);
"""
    )
    known = {"depth": 10, "known_unreached": ["lemma_trigger_a_done"]}
    result = gate(project(body, assurance=ON, formal=known), tmp_path / "out")
    record = result[assurance.RECORD]
    found = {a["name"]: a for a in record["assumptions"]}
    assert found["m_small"]["fixes_inputs"] == {"in_data": "bits 3:2 are never 1"}
    assert found["m_small"]["needed_by"] == ["a_small"]
    assert found["m_stuck"]["hides"] == ["trigger of a_done"]
    assert found["m_stuck"]["needed_by"] == []
    assert not found["m_free"]["hides"] and not found["m_free"]["fixes_inputs"]
    kinds = {(f["kind"], f["name"]) for f in record["findings"]}
    assert {("over_constraint", "m_small"), ("over_constraint", "m_stuck"),
            ("never_triggered", "a_done")} <= kinds  # fmt: skip
    # Without a trigger each clause looks dead, so nothing is asked about them.
    assert not [d for d in record["clauses"]["dead"] if d["assertion"] == "a_done"]


def test_assumptions_that_contradict_each_other_stop_the_gate(project, tmp_path):
    """No assertion fails, because no run is longer than four cycles. BMC says so."""
    body = (
        """
  logic [2:0] age = '0;
  always @(posedge clk) if (age != 7) age <= age + 3'd1;
  m_one: assume property (@(posedge clk) age == 4 |-> in_valid);
  m_two: assume property (@(posedge clk) age == 4 |-> !in_valid);
"""
        + GOOD
    )
    result = gate(project(body, assurance=ON, formal={"depth": 16}), tmp_path / "out")
    assert "soundness" in result["failed_stages"]
    assert result[assurance.RECORD] == {"status": "NOT_RUN"}


def test_a_trigger_that_is_true_in_reset_only(project, tmp_path):
    body = (
        GOOD
        + """
  a_drop: assert property (@(posedge clk) $fell(out_valid) && !$past(out_ready) |-> in_ready);
"""
    )
    record = gate(project(body, assurance=ON), tmp_path / "out", 0)[assurance.RECORD]
    rows = {r["name"]: r["trigger"] for r in record["assertions"]}
    assert rows["a_drop"] == "in reset only"
    assert rows["a_reset"] == "reached"  # it names the reset, so this is what it is for
    assert ("reset_only", "a_drop") in {(f["kind"], f["name"]) for f in record["findings"]}


def test_a_finding_fails_the_gate_if_the_config_asks_for_it(project, tmp_path):
    body = GOOD + f"a_hollow: assert property ({AT} out_valid |-> out_valid || in_ready);"
    on = {"enabled": True, "fail_on": ["zero_kill"]}
    result = gate(project(body, assurance=on), tmp_path / "out", 1)
    assert result["failed_stages"] == ["assurance"]
    assert result[assurance.RECORD]["status"] == "FAIL"


def test_the_audit_is_off_unless_the_config_asks_for_it(project, tmp_path):
    result = gate(project(), tmp_path / "out", 0)
    assert assurance.RECORD not in result and "assurance" not in result["settings"]
