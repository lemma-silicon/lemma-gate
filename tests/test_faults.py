"""The fault classes beyond one wrong operator."""

import json

import pytest
from conftest import GOOD, RTL, checker

from lemma_gate import faults, formal, mutate, pipeline, verdicts
from lemma_gate.classes import (
    ACCESS_GUARD,
    CLASSES,
    CLASSES_1_0,
    LOCK_BYPASS,
    OPERATOR,
    RESET_LEAK,
    TEMPORAL,
)
from lemma_gate.cli import main
from lemma_gate.config import ConfigError, load
from lemma_gate.tools import run, run_sby

DESIGN = """\
module guarded (
    input  logic       clk_i,
    input  logic       rst_ni,
    input  logic       we_i,
    input  logic [7:0] addr_i,
    input  logic [7:0] wdata_i,
    input  logic       lock_i,
    output logic [7:0] cfg_o,
    output logic       err_o,
    output logic       alert_o
);
  localparam logic [7:0] CfgReset = 8'h5A;
  logic [7:0] cfg_q;
  logic       locked_q, alert_q, addr_err;
  assign addr_err = addr_i > 8'h0F;
  assign cfg_o    = cfg_q;
  assign err_o    = we_i && (addr_err || locked_q);
  assign alert_o  = alert_q;
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      cfg_q    <= CfgReset;
      locked_q <= 1'b0;
      alert_q  <= 1'b0;
    end else begin
      if (lock_i) locked_q <= 1'b1;
      if (we_i && !locked_q && !addr_err) cfg_q <= wdata_i;
      alert_q <= we_i && addr_err;
    end
  end
endmodule
"""


def made(source: str = DESIGN, classes: tuple[str, ...] = CLASSES_1_0) -> list[mutate.Mutant]:
    return mutate.generate(source, "guarded.sv", classes)


def lines(fault_class: str, category: str) -> set[str]:
    """The changed lines of these mutants. A deleted statement leaves its semicolon."""
    return {
        next(new.strip() for new, old in zip(m.apply(DESIGN).split("\n"), DESIGN.split("\n"),
                                             strict=False) if new != old)
        for m in made()
        if (m.fault_class, m.category) == (fault_class, category)
    }  # fmt: skip


def test_a_lock_that_does_not_hold():
    assert lines(LOCK_BYPASS, "guard") == {
        "if (we_i && 1'b1 && !addr_err) cfg_q <= wdata_i;",
        "if (we_i && locked_q && !addr_err) cfg_q <= wdata_i;",
        "if (we_i || !locked_q && !addr_err) cfg_q <= wdata_i;",
        "if (we_i && !locked_q || !addr_err) cfg_q <= wdata_i;",
        "if (1'b1 && !locked_q && !addr_err) cfg_q <= wdata_i;",
        "assign err_o    = 1'b1 && (addr_err || locked_q);",
        "assign err_o    = we_i || (addr_err || locked_q);",
        "assign err_o    = we_i && (addr_err && locked_q);",
        "assign err_o    = we_i && 1'b1;",
        "alert_q <= we_i || addr_err;",
        "alert_q <= 1'b1 && addr_err;",
    }
    assert lines(LOCK_BYPASS, "ignored") == {
        "assign err_o    = we_i && (addr_err || 1'b0);",
        "if (1'b0) locked_q <= 1'b1;",
    }  # and not "!1'b0", which would be the same circuit as an operator mutant above
    assert lines(LOCK_BYPASS, "constant") == {"if (lock_i) locked_q <= 1'b0;"}


def test_a_lock_that_is_read_back_is_not_a_bypass():
    copied = DESIGN.replace("assign alert_o  = alert_q;", "assign alert_o  = locked_q;")
    kinds = [m.category for m in made(copied) if copied.split("\n")[m.line - 1].endswith(
        "= locked_q;") and m.fault_class == LOCK_BYPASS]  # fmt: skip
    assert kinds == []


def test_a_check_that_is_weakened_or_late():
    assert lines(ACCESS_GUARD, "guard") == {
        "if (we_i && !locked_q && 1'b1) cfg_q <= wdata_i;",
        "if (we_i && !locked_q && addr_err) cfg_q <= wdata_i;",
    }
    assert lines(ACCESS_GUARD, "relational") == {"assign addr_err = addr_i >= 8'h0F;"}
    assert lines(ACCESS_GUARD, "constant") == {"assign addr_err = addr_i > 8'h0E;"}
    assert lines(ACCESS_GUARD, "ignored") == {
        "assign err_o    = we_i && (1'b0 || locked_q);",
        "alert_q <= we_i && 1'b0;",
    }
    (late,) = lines(ACCESS_GUARD, "late")
    assert late.startswith("var type(addr_err) lemma_now_addr_err, lemma_late_addr_err; always_ff")
    assert late.endswith("lemma_now_addr_err = addr_i > 8'h0F; assign addr_err = "
                         "lemma_late_addr_err;")  # fmt: skip


def test_a_register_that_reset_leaves_wrong():
    assert lines(RESET_LEAK, "not_reset") == {";"}
    notes = {m.note for m in made() if m.category == "not_reset"}
    assert notes == {"cfg_q is not reset", "locked_q is not reset", "alert_q is not reset"}
    assert lines(RESET_LEAK, "reset_value") == {"cfg_q    <= (CfgReset ^ 1'b1);"}
    assert lines(RESET_LEAK, "constant") == {"locked_q <= 1'b1;", "alert_q  <= 1'b1;"}


def test_outputs_that_lose_time():
    found = {(m.original, m.category, m.line) for m in made() if m.fault_class == TEMPORAL}
    one_bit = ("late", "pulse_lost", "pulse_cut")
    assert found == {("cfg_o", "late", 8), *(("err_o", c, 9) for c in one_bit),
                     *(("alert_o", c, 10) for c in one_bit)}  # fmt: skip


def test_the_classes_only_add_to_the_operator_mutants():
    everything, operators = made(), made(classes=(OPERATOR,))
    assert {m.id for m in operators} <= {m.id for m in everything}  # some have another class now
    assert all(m.fault_class == OPERATOR and not m.note for m in operators)
    assert len({m.id for m in everything}) == len(everything)
    assert {m.fault_class for m in everything} == set(CLASSES_1_0)
    only = made(classes=(TEMPORAL, RESET_LEAK))
    assert {m.fault_class for m in only} == {TEMPORAL, RESET_LEAK}


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("cfg_locked_q", (LOCK_BYPASS, "1'b0")), ("regwen_q", (LOCK_BYPASS, "1'b1")),
        ("reg_we", (LOCK_BYPASS, "1'b1")), ("wr_en_i", (LOCK_BYPASS, "1'b1")),
        ("addr_err", (ACCESS_GUARD, "1'b0")), ("parity_ok", (ACCESS_GUARD, "1'b1")),
        ("priv_i", (ACCESS_GUARD, "1'b1")), ("illegal_access", (ACCESS_GUARD, "1'b0")),
        ("clock_i", None), ("block_q", None), ("weight", None), ("StError", None),
        ("override", None), ("wdata_i", None),
    ],
)  # fmt: skip
def test_signals_are_known_by_whole_words(name, expected):
    assert faults.permissive((name,)) == expected


def test_both_splits_hold_every_class():
    tuning, held_out = mutate.partition(made(), 5, 0.4, "a secret salt of some length")
    for split in (tuning, held_out):
        assert {m.fault_class for m in split} == set(CLASSES_1_0)
    for name in CLASSES_1_0:
        total = sum(m.fault_class == name for m in made())
        held = sum(m.fault_class == name for m in held_out)
        assert abs(held - 0.4 * total) <= 1


def test_a_small_class_is_not_crowded_out_of_a_draw():
    drawn = mutate.select(made(), 1, 20)
    sizes = {name: sum(m.fault_class == name for m in drawn) for name in CLASSES_1_0}
    assert len(drawn) == 20 and min(sizes.values()) == 4
    assert mutate.select(made(), 1, 20) == mutate.select(made()[::-1], 1, 20)
    assert len(mutate.select(made(), 1, 1000)) == len(made())


def test_the_config_names_the_classes(project):
    assert load(project()).mutation.fault_classes == (OPERATOR,)
    chosen = load(project(mutation={"fault_classes": ["temporal", "operator"]})).mutation
    assert chosen.classified
    for wrong in (["magic"], [], ["temporal", "temporal"]):
        with pytest.raises(ConfigError, match="fault_classes"):
            load(project(mutation={"fault_classes": wrong}))


@pytest.mark.eda
def test_a_fault_with_two_texts_is_graded_once(project, tmp_path):
    twice = RTL.replace("if (in_valid && in_ready) out_data", "if ((in_valid_we)) out_data")
    enable = "  logic in_valid_we;\n  assign in_valid_we = in_valid && in_ready;\n"
    twice = twice.replace("  assign in_ready", f"{enable}  assign in_ready")
    # The enable is known by its internal name, which only the bounded method reads.
    settings = {"fault_classes": list(CLASSES_1_0), "method": "bounded"}
    config = load(project(design=twice, mutation=settings))
    bank = pipeline.build_bank(formal.Workspace(config, tmp_path / "work"), 2)
    assert [(m.fault_class, m.replacement) for m in bank.twins] == [(LOCK_BYPASS, "1'b1")]
    kept = {m.id for m in (*bank.tuning, *bank.held_out)}
    assert not kept & {m.id for m in bank.twins}
    assert sum(sum(split.values()) for split in bank.sizes().values()) == len(kept)


# What each temporal fault does, as a property between the design and the mutant.
MEANING = {
    "late": "bad == $past(good)",
    "pulse_lost": "bad == (good && $past(good))",
    "pulse_cut": "bad == (good && !$past(good))",
}


@pytest.mark.eda
@pytest.mark.parametrize("category", MEANING)
def test_temporal_faults_do_what_they_say(tmp_path, category):
    (mutant,) = (m for m in made() if (m.original, m.category) == ("err_o", category))
    changed = mutant.apply(DESIGN).replace("module guarded", "module changed")
    links = ".clk_i, .rst_ni, .we_i, .addr_i, .wdata_i, .lock_i"
    (tmp_path / "both.sv").write_text(f"""{DESIGN}{changed}
module both (input logic clk_i, rst_ni, we_i, lock_i, input logic [7:0] addr_i, wdata_i);
  logic good, bad, started = 1'b0;
  guarded u_good ({links}, .cfg_o(), .err_o(good), .alert_o());
  changed u_bad ({links}, .cfg_o(), .err_o(bad), .alert_o());
  always @(posedge clk_i) started <= 1'b1;
  a_first: assume property (@(posedge clk_i) (started || !rst_ni));
  a_meaning: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (!started || !$past(rst_ni) || {MEANING[category]}));
endmodule
""")
    (tmp_path / "both.sby").write_text(
        "[options]\nmode prove\ntimeout 60\n[engines]\nabc pdr\n[script]\nplugin -i slang\n"
        "read_slang --formal --top both both.sv\nprep -top both\n[files]\nboth.sv\n"
    )
    if run(["yosys", "-q", "-p", "plugin -i slang"], tmp_path)[0] != 0:
        pytest.skip("no slang plugin")
    assert run_sby("both", tmp_path).status == "PASS"


@pytest.mark.eda
def test_the_gate_reports_each_class(project, tmp_path):
    config = project(mutation={"fault_classes": list(CLASSES), "tuning_threshold": 0.4})
    out = tmp_path / "out"
    assert main(["check", "--config", str(config), "--out", str(out), "--jobs", "2"]) == 0
    mutation = json.loads((out / "attestation.json").read_text())["stages"]["mutation"]
    assert mutation["fault_classes"] == list(CLASSES) and mutation["duplicates"] == []
    text = (out / "REPORT.md").read_text()
    for split in ("tuning", "held_out"):
        score = mutation[split]
        rows = score["mutants"]
        assert sum(s["total"] for s in score["by_fault_class"].values()) == score["total"]
        assert {r["fault_class"] for r in rows} == set(score["by_fault_class"])
        for name, part in score["by_fault_class"].items():
            killed = sum(r["class"] in verdicts.KILLS for r in rows if r["fault_class"] == name)
            assert part["killed"] == killed
            assert f"| {name} | {split.replace('_', '-')} | {part['total']} |" in text
    # Each survivor that is not equivalent has a trace of the ports that shows it.
    real = {r["id"] for s in ("tuning", "held_out") for r in mutation[s]["mutants"]
            if verdicts.real(r)}  # fmt: skip
    shown = json.loads((out / "witnesses.json").read_text())
    assert {w["id"] for w in shown["witnesses"]} == real and shown["clock"] == "clk"


SEQUENCES = (
    GOOD
    + """
  a_next: assert property (@(posedge clk) disable iff (!rst_n)
    in_valid && in_ready |-> ##1 out_valid && out_data == $past(in_data));
  a_gap: assert property (@(posedge clk) disable iff (!rst_n)
    out_valid && out_ready ##1 !in_valid |-> ##1 !out_valid && $past(in_ready, 1));
  a_held: assert property (@(posedge clk) disable iff (!rst_n)
    in_valid && in_ready ##1 !out_ready |-> ##[0:2] $past(in_data, 2) == out_data);
  c_two: cover property (@(posedge clk) disable iff (!rst_n)
    out_valid ##1 !out_valid ##1 out_valid);
"""
)


@pytest.mark.eda
def test_sequences_are_proven_and_false_ones_are_not(project, tmp_path):
    body = SEQUENCES.replace("##[0:2] $past(in_data, 2) == out_data", "##1 $past(in_data, 2) == "
                             "out_data || out_valid")  # fmt: skip
    workspace = formal.Workspace(load(project(body)), tmp_path / "good")
    found = formal.check_golden(workspace, 2)
    assert found["soundness"]["reasons"] == [] and found["non_vacuity"]["reasons"] == []
    assert found["non_vacuity"]["covers"]["lemma_trigger_a_gap"] is True

    wrong = (
        body
        + """
  a_two_late: assert property (@(posedge clk) disable iff (!rst_n)
    in_valid && in_ready |-> ##2 out_valid);
"""
    )
    workspace = formal.Workspace(load(project(wrong)), tmp_path / "bad")
    failures = formal.check_golden(workspace, 2)["soundness"]["failures"]
    assert {f["assertion"] for f in failures} == {"a_two_late"}

    dead = (
        body
        + """
  a_dead: assert property (@(posedge clk) disable iff (!rst_n)
    out_valid && in_ready |-> ##1 out_valid);
"""
    )
    workspace = formal.Workspace(load(project(dead)), tmp_path / "dead")
    found = formal.check_golden(workspace, 2)
    assert found["non_vacuity"]["reasons"] == ["unreachable: lemma_trigger_a_dead"]


def test_the_hand_over_file_keeps_the_sequence_as_written(project):
    from lemma_gate import export

    text = checker(SEQUENCES)
    exported = export.render(load(project(SEQUENCES)), {"slot_sva.sv": text})["bind_sva.sv"]
    assert "|-> ##1 out_valid && out_data == $past(in_data)" in exported
    assert "lemma_" not in exported
