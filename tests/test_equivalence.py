"""Which survivors are proven equivalent, and what the kill rates make of them."""

import json

import pytest
from conftest import AT, GOOD, RTL

from lemma_gate import equivalence, formal, pipeline
from lemma_gate.cli import main
from lemma_gate.config import ConfigError, load
from lemma_gate.mutate import Mutant

ONE_GAP = "\n".join(line for line in GOOD.splitlines() if "a_done" not in line)
REDUNDANT = RTL.replace("else if (out_ready)", "else if (out_valid && out_ready)")


def gate(config, out) -> tuple[int, dict]:
    code = main(["check", "--config", str(config), "--out", str(out), "--jobs", "2"])
    return code, json.loads((out / "attestation.json").read_text())


def change(design: str, original: str, replacement: str) -> Mutant:
    """A mutant with a chosen edit, also one that the generator would not make."""
    assert design.count(original) == 1
    start = design.index(original)
    line = design.count("\n", 0, start) + 1
    return Mutant("chosen", "slot.sv", line, 1, "test", original, replacement, start,
                  start + len(original), "")  # fmt: skip


def verdict(project, tmp_path, design: str, mutant: Mutant, body: str = GOOD) -> str:
    workspace = formal.Workspace(load(project(body, design)), tmp_path / "work")
    survived = {"mutants": [{"id": mutant.id, "outcome": "survived"}]}
    return equivalence.Prover(workspace).classify(survived, [mutant], 1)["mutants"][0]["class"]


# ---------------------------------------------------------------------- Counting


def test_rates_leave_out_only_what_is_proven():
    classes = ["KILLED"] * 6 + ["PROVEN_EQUIVALENT"] * 2 + ["SURVIVED_REAL", "EQUIV_UNDECIDED"]
    found = equivalence.summarize([{"class": c} for c in classes])
    assert (found["raw_kill_rate"], found["effective_kill_rate"]) == (0.6, 0.75)
    assert pipeline.denominator(found, "raw") == 10
    assert pipeline.denominator(found, "effective") == 8


def test_nothing_left_to_grade_is_not_a_pass():
    found = equivalence.summarize([{"class": "PROVEN_EQUIVALENT"}])
    assert found["effective_kill_rate"] == 0.0
    assert not pipeline.meets(found["killed"], pipeline.denominator(found, "effective"), 0.0)


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({"threshold_basis": "adjusted"}, "must be one of: certified, effective, raw"),
        ({"threshold_basis": "certified", "method": "bounded"}, "certified"),
        ({"equivalence": False}, "needs 'mutation.threshold_basis: raw'"),
        ({"equivalence": 1}, "invalid value"),
        ({"equivalence_timeout": 0}, "at least 1"),
    ],
)
def test_settings_are_checked(project, settings, message):
    with pytest.raises(ConfigError, match=message):
        load(project(mutation=settings))


def test_failed_controls_prove_nothing(project, tmp_path, monkeypatch):
    monkeypatch.setattr(equivalence.Prover, "_prove", lambda *_: "PASS")
    rows = [{"id": "k", "outcome": "killed"}, {"id": "s", "outcome": "survived"}]
    mutants = [Mutant(i, "slot.sv", 1, 1, "", "", "", 0, 0, "") for i in "ks"]
    prover = equivalence.Prover(formal.Workspace(load(project()), tmp_path / "work"))
    found = prover.classify({"mutants": rows}, mutants, 1)
    assert found["equivalence_controls"]["killed_mutant"] == {"expected": "FAIL", "found": "PASS"}
    assert (found["proven_equivalent"], found["equiv_undecided"]) == (0, 1)


# ------------------------------------------------------------------------ Proofs


@pytest.mark.eda
def test_gate_reports_both_rates_and_judges_the_chosen_one(project, tmp_path):
    # Without a_done one real gap is open. The redundant guard gives an equivalent mutant.
    limits = {"tuning_threshold": 0.0, "held_out_threshold": 0.0, "method": "bounded"}
    _, result = gate(project(ONE_GAP, REDUNDANT, mutation=limits), tmp_path / "one")
    mutation = result["stages"]["mutation"]
    rows = mutation["tuning"]["mutants"] + mutation["held_out"]["mutants"]
    classes = {(m["original"], m["replacement"]): m["class"] for m in rows}
    assert classes[("out_valid", "1'b1")] == "PROVEN_EQUIVALENT"
    assert "SURVIVED_REAL" in classes.values()
    assert all((m["class"] == "KILLED") == (m["outcome"] == "killed") for m in rows)
    split = next(s for s in ("tuning", "held_out") if mutation[s]["proven_equivalent"])
    graded = mutation[split]
    assert graded["raw_kill_rate"] < graded["effective_kill_rate"]
    text = (tmp_path / "one" / "REPORT.md").read_text()
    assert f"{graded['raw_kill_rate']:.2%}" in text
    assert f"{graded['effective_kill_rate']:.2%}" in text

    # A threshold between the two rates is met by one of them only.
    between = (graded["raw_kill_rate"] + graded["effective_kill_rate"]) / 2
    for basis, failed in (("effective", False), ("raw", True)):
        settings = {**limits, f"{split}_threshold": round(between, 4), "threshold_basis": basis}
        _, result = gate(project(ONE_GAP, REDUNDANT, mutation=settings), tmp_path / basis)
        reasons = " ".join(result["stages"]["mutation"]["reasons"])
        assert (f"{split} {basis} kill rate" in reasons) is failed


@pytest.mark.eda
def test_register_without_reset_starts_with_any_value(project, tmp_path):
    # out_data has no reset. If both circuits started at zero, this change could not be
    # seen before the first load, and after it both hold the same data.
    design = RTL.replace(
        "  always_ff @(posedge clk) if",
        "  logic loaded;\n"
        "  always_ff @(posedge clk or negedge rst_n)\n"
        "    if (!rst_n) loaded <= 1'b0; else if (in_valid && in_ready) loaded <= 1'b1;\n"
        "  logic [3:0] store;\n  assign out_data = store;\n"
        "  always_ff @(posedge clk) if",
    ).replace("out_data <= in_data", "store <= in_data")
    masked = change(design, "assign out_data = store", "assign out_data = loaded ? store : 4'd0")
    assert verdict(project, tmp_path, design, masked) == "SURVIVED_REAL"


@pytest.mark.eda
def test_shared_start_state_is_not_a_difference(project, tmp_path):
    rewritten = change(RTL, "out_data <= in_data", "out_data <= ~(~in_data)")
    assert verdict(project, tmp_path, RTL, rewritten) == "PROVEN_EQUIVALENT"


@pytest.mark.eda
def test_assumption_on_a_changed_output_does_not_hide_the_change(project, tmp_path):
    # Only the design's own view of the environment counts. As an assumption about the
    # mutant, "in_ready is high when idle" would rule out every trace of the change.
    body = GOOD + f"m_env: assume property ({AT} !out_valid |-> in_ready);"
    stuck = change(RTL, "assign in_ready = !out_valid", "assign in_ready = 1'b0")
    assert verdict(project, tmp_path, RTL, stuck, body) == "SURVIVED_REAL"


@pytest.mark.eda
def test_assumption_about_the_inputs_is_used(project, tmp_path):
    body = GOOD + "m_env: assume property (@(posedge clk) !(in_valid && out_ready));"
    design = RTL.replace("else if (out_ready)", "else if (out_ready && !in_valid)")
    unseen = change(design, "out_ready && !in_valid", "out_ready")
    assert verdict(project, tmp_path, design, unseen, body) == "PROVEN_EQUIVALENT"


@pytest.mark.eda
@pytest.mark.parametrize(("method", "graded"), [("certified", False), ("bounded", True)])
def test_a_fault_that_makes_a_loop_is_set_aside_by_the_new_method_only(project, method, graded):
    """No engine can give a verdict on logic that depends on itself. The records of 0.3 to 0.9 count
    such a fault as undecided, and "bounded" has to give the same."""
    looped = RTL.replace("assign in_ready = ", "assign in_ready = in_ready ^ ")
    assert looped != RTL
    path = project(mutation={"seed": 7, "method": method})
    workspace = formal.Workspace(load(path), path.parent / "out")
    assert workspace.netlist("slot.sv", RTL, "design")
    assert bool(workspace.netlist("slot.sv", looped, "looped")) is graded


WEAK = f"""
  a_hold: assert property ({AT} out_valid && !out_ready |=> out_valid);
  c_full: cover property ({AT} out_valid && !out_ready);
"""


@pytest.mark.eda
@pytest.mark.parametrize("large", [True, False])
def test_the_netlists_of_an_answered_question_go_on_a_large_design(project, tmp_path, large):
    """On a crossbar they take 100 MB and more for each fault. No result may depend on them."""
    out = tmp_path / "out"
    settings = {"seed": 7, "max_mutants": 0, "cone_slicing": large}
    record = pipeline.run_check(load(project(WEAK, mutation=settings)), out, 2)
    classes = {
        row["id"]: row["class"]
        for split in ("tuning", "held_out")
        for row in record["stages"]["mutation"][split]["mutants"]
    }
    asked = {p.parent.name for p in (out / "equivalence").glob("*/config.sby")}
    assert "CERTIFIED_ESCAPE" in classes.values() and asked
    models = [*(out / "equivalence").glob("*/model"), *(out / "mutants").glob("*_prove_*/model")]
    assert bool(models) is not large
    escapes = [i for i, kind in classes.items() if kind == "CERTIFIED_ESCAPE"]
    assert any((out / "equivalence").glob(f"assumed_{escapes[0]}/engine_*/trace*.vcd")) or any(
        (out / "equivalence").glob(f"design_{escapes[0]}/engine_*/trace*.vcd")
    )
