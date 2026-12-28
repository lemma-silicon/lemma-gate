"""Following a few registers over time, with every other register as a free input (local_state)."""

from __future__ import annotations

import pytest
import yaml

from lemma_gate import equivalence, formal
from lemma_gate.config import ConfigError, load
from lemma_gate.mutate import Mutant

eda = pytest.mark.eda

# A round-robin arbiter as in OpenTitan: a mask of all ones does the same as a mask of zeros. Its
# grant goes into registers and a counter, which one induction step cannot tell apart from it.
RTL = """module arb (
  input  logic       clk, rst_n,
  input  logic [2:0] req,
  input  logic       ready,
  output logic [2:0] gnt,
  output logic [7:0] seen
);
  logic [2:0] mask, masked, from, ones;
  assign masked = mask & req;
  assign from = (|masked) ? masked : req;
  assign ones = {|from, |from[1:0], from[0]};
  assign gnt = ready ? (ones ^ {ones[1:0], 1'b0}) : '0;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      mask <= 3'b000;
      seen <= 8'd0;
    end else if (|req) begin
      mask <= ready ? {ones[1:0], 1'b0} : ones;
      seen <= seen + {5'd0, gnt};
    end
  end
endmodule
"""
SVA = """module arb_sva (input logic clk, rst_n, input logic [2:0] req, input logic ready,
                input logic [2:0] gnt, input logic [7:0] seen);
  a_ready: assert property (@(posedge clk) disable iff (!rst_n) |gnt |-> ready);
endmodule
bind arb arb_sva u_sva (.*);
"""
CONFIG = {
    "version": 1,
    "top": "arb",
    "clock": "clk",
    "reset": {"signal": "rst_n", "active": "low"},
    "rtl": ["arb.sv"],
    "sva": ["arb_sva.sv"],
    "formal": {"depth": 6, "timeout": 60},
    "mutation": {"local_state": True, "timeout": 60, "equivalence_timeout": 60},
}


def workspace(tmp_path, **mutation):
    (tmp_path / "arb.sv").write_text(RTL)
    (tmp_path / "arb_sva.sv").write_text(SVA)
    config = {**CONFIG, "mutation": {**CONFIG["mutation"], **mutation}}
    (tmp_path / "lemma.yaml").write_text(yaml.safe_dump(config))
    return formal.Workspace(load(tmp_path / "lemma.yaml"), tmp_path / "out")


def edit(old: str, new: str) -> Mutant:
    assert RTL.count(old) == 1
    at = RTL.index(old)
    line = RTL[:at].count("\n") + 1
    return Mutant("edit", "arb.sv", line, 1, "", old, new, at, at + len(old), "")


def test_it_needs_the_method_that_knows_it(tmp_path):
    with pytest.raises(ConfigError, match="local_state"):
        workspace(tmp_path, method="bounded")


@eda
@pytest.mark.parametrize("on", [True, False])
def test_another_reset_value_that_does_the_same(tmp_path, on):
    prover = equivalence.prover(workspace(tmp_path, local_state=on))
    facts = prover._design_facts(edit("mask <= 3'b000", "mask <= 3'b111"))
    assert facts["design"] == "PASS"  # the full miter agrees
    assert facts["by"] == ("local_state" if on else "miter")


@eda
@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("mask <= 3'b000", "mask <= 3'b010"),  # differs only in the first grant after a reset
        ("seen <= 8'd0", "seen <= 8'd1"),
        ("{ones[1:0], 1'b0} : ones;", "ones : ones;"),  # the next state of the mask
        ("|from, |from[1:0]", "|from, |from"),
        ("ready ? (ones", "1'b1 ? (ones"),
    ],
)
def test_a_circuit_that_differs_is_never_called_equal(tmp_path, old, new):
    mutant = edit(old, new)
    prover = equivalence.prover(workspace(tmp_path))
    assert prover._trivially_equal(mutant) == ""
    assert prover._design_facts(mutant)["design"] == "FAIL"
