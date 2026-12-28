"""Locks, access checks, alarms and resets, found in the netlist. No name inside this design says
anything about security: the signals are called after animals."""

import pytest

from lemma_gate import ast_mutate, dataflow
from lemma_gate.classes import ACCESS_GUARD, LOCK_BYPASS
from lemma_gate.config import load

DESIGN = """\
module slot (
    input  logic       clk,
    input  logic       rst_n,
    input  logic       in_valid,
    output logic       in_ready,
    input  logic [3:0] in_data,
    output logic       out_valid,
    input  logic       out_ready,
    output logic [3:0] out_data,
    output logic       alert_o
);
  logic cat, dog, owl, fox, eel, hen, ant;
  assign hen = !rst_n;                          // the reset, the other way round
  assign owl = in_data == 4'd9;                 // the only address that may write
  assign dog = in_valid && !cat;                // a write that the lock lets through
  assign eel = in_valid && cat;                 // a write under the lock
  always_ff @(posedge clk or posedge hen) begin
    if (hen) begin
      cat <= 1'b0;
      fox <= 1'b0;
      out_valid <= 1'b0;
    end else begin
      if (out_ready) cat <= 1'b1;               // nothing ever clears it
      fox <= eel;
      if (dog && owl) out_valid <= in_data[0];
    end
  end
  always_ff @(posedge clk) ant <= in_valid;     // an ordinary register
  assign alert_o = fox;
  assign in_ready = ant;
  assign out_data = {3'b0, ant};
endmodule
"""


@pytest.fixture
def seen(project):
    config = load(project(design=DESIGN))
    folder = config.path.parent
    tree = ast_mutate.read(config, folder)
    found, record = dataflow.trace(config, folder, tree.instances)
    return found["slot.sv"], record


def tag(seen, name: str) -> str | None:
    known = seen[0].signal("slot", (name,))
    return known and known[0]


pytestmark = pytest.mark.eda


def test_a_lock_and_what_carries_it(seen):
    assert tag(seen, "cat") == LOCK_BYPASS
    assert tag(seen, "dog") in (LOCK_BYPASS, ACCESS_GUARD)  # both have to let the write through
    assert seen[1]["locks"] == 1


def test_an_address_check(seen):
    assert tag(seen, "owl") == ACCESS_GUARD


def test_what_alone_can_keep_an_alert_quiet(seen):
    assert {tag(seen, "fox"), tag(seen, "eel")} == {ACCESS_GUARD}


def test_the_reset_under_another_name(seen):
    assert seen[0].is_reset("slot", "hen")
    assert not seen[0].is_reset("slot", "cat")


def test_an_ordinary_register_is_none_of_them(seen):
    assert tag(seen, "ant") is None


def test_no_netlist_leaves_the_names_and_says_so(project, monkeypatch):
    config = load(project(design=DESIGN, frontend="verilog"))
    found, record = dataflow.trace(config, config.path.parent, {})
    assert found == {} and record == {"engine": "names only", "reason": "the front end is sv2v"}
