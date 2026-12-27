"""Faults that are read from the syntax tree of slang."""

import shutil

import pytest

from lemma_gate import ast_mutate, classes, formal, mutate, pipeline
from lemma_gate.config import load

slang = pytest.mark.skipif(not shutil.which("slang"), reason="slang is not on PATH")

DESIGN = """\
module slot #(parameter int unsigned W = 4, parameter bit WIDE = 0) (
    input  logic       clk,
    input  logic       rst_n,
    input  logic       in_valid,
    output logic       in_ready,
    input  logic [3:0] in_data,
    output logic       out_valid,
    input  logic       out_ready,
    output logic [3:0] out_data
);
  typedef enum logic [1:0] {IDLE, LOAD, HOLD} state_e;
  state_e state_q, state_d;
  logic [7:0] both;
  assign both = {in_data, out_data};
  assign in_ready = state_q == IDLE;
  assign out_valid = state_q == HOLD;
  always_comb begin
    state_d = state_q;
    case (state_q)
      IDLE: if (in_valid) state_d = LOAD;
      LOAD: state_d = HOLD;
      HOLD: if (out_ready) state_d = IDLE;
      default: state_d = IDLE;
    endcase
  end
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) state_q <= IDLE;
    else state_q <= state_d;
  end
  if (WIDE) begin : gen_wide
    always_ff @(posedge clk) out_data <= both[7:4] + 4'd3;
  end else begin : gen_narrow
    always_ff @(posedge clk)
      if (in_valid) out_data <= in_ready ? both[6:4] << 1 : both[W-1:0] + 4'd3;
  end
  a_inside: assert property (@(posedge clk) disable iff (!rst_n) state_q != 2'd3);
endmodule
"""


@pytest.fixture
def tree(project):
    config = load(project(design=DESIGN))
    return ast_mutate.read(config, config.rtl[0].parent)


def made(tree, family: str) -> list[tuple[str, str]]:
    """[(what stands there, what the edit puts there)] of one family."""
    return [(DESIGN[e.start : e.end], e.replacement) for e in tree.edits["slot.sv"]
            if e.fault_class == family]  # fmt: skip


def bounds(text: str) -> tuple[int, int]:
    """The two ends of a slice such as ``(W-1) + 1:(0) + 1``."""
    high, low = (eval(part, {"W": 4}) for part in text.split(":"))
    return high, low


@slang
def test_each_family_is_made_where_the_design_has_its_construct(tree):
    assert tree.engine == ast_mutate.SLANG and not tree.reason
    found = {family: made(tree, family) for family in classes.RTL_BUGS}
    assert all(found.values()), {k for k, v in found.items() if not v}
    slices = {(bounds(old), bounds(new)) for old, new in found["part_select"]}
    assert {((6, 4), (7, 5)), ((6, 4), (5, 4))} <= slices  # one bit off, one bit short
    assert any(">>" in new for _, new in found["shift_op"])
    assert len(found["ternary_mux"]) == 1
    assert len(found["case_drop"]) >= 3
    states = {"IDLE", "LOAD", "HOLD"}
    assert all(old in states and new in states - {old} for old, new in found["fsm_redirect"])


@slang
def test_only_logic_that_these_parameters_build_gets_a_fault(tree):
    """The branch gen_wide is not built, and the assertion is no part of the design."""
    wide = range(DESIGN.index("gen_wide"), DESIGN.index("gen_narrow"))
    inside = range(DESIGN.index("a_inside"), len(DESIGN))
    names = range(DESIGN.index("typedef"), DESIGN.index("state_e;"))
    for edit in tree.edits["slot.sv"]:
        for part in (wide, inside, names):
            assert edit.start not in part, DESIGN[edit.start : edit.end]


@slang
def test_a_slice_stays_inside_of_its_signal(tree):
    for _, new in made(tree, "part_select"):
        high, low = bounds(new)
        assert 7 >= high >= low >= 0


@slang
def test_another_parameter_gives_other_faults(project):
    config = load(project(design=DESIGN, parameters={"WIDE": 1}))
    wide = ast_mutate.read(config, config.rtl[0].parent)
    places = [DESIGN[e.start : e.end] for e in wide.edits["slot.sv"]]
    assert not made(wide, "ternary_mux")  # it stands in the other branch
    assert places


def test_without_a_tree_the_tokens_are_read_and_the_record_says_why(project, monkeypatch):
    config = load(project())
    monkeypatch.setattr(ast_mutate.switch, "available", lambda: False)
    monkeypatch.setattr(pipeline.dataflow, "trace", lambda *_: ({}, {}))
    found, record = pipeline.generated(config, config.rtl[0].parent)
    assert record == {"engine": "lexer", "reason": "slang is not installed"}
    text = config.rtl[0].read_text()
    assert [m.id for m in found] == [m.id for m in mutate.generate(text, "slot.sv", certified=True)]


@pytest.mark.eda
def test_every_fault_elaborates_and_none_is_lost(project, tmp_path):
    config = load(project(design=DESIGN, mutation={"fault_classes": ["operator", "rtl_bugs"],
                                                   "max_mutants": 0}))  # fmt: skip
    workspace = formal.Workspace(config, tmp_path / "work")
    bank = pipeline.build_bank(workspace, 4)
    graded = [*bank.tuning, *bank.held_out]
    assert {m.fault_class for m in graded} >= {"operator", "part_select", "case_drop",
                                               "fsm_redirect", "ternary_mux"}  # fmt: skip
    # A reset with the wrong level does not fit its edge, and the front end refuses it.
    assert {m.original for m in bank.stillborn} <= {"!", "!rst_n"}
    others = [*bank.stillborn, *bank.inactive, *bank.twins]
    assert len(graded) + len(others) == bank.generated
