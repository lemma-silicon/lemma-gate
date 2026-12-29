"""The fast proof of equivalence, against the proofs that elaborate each mutant by itself."""

import subprocess

import pytest
from conftest import GOOD

from lemma_gate import combinational, equivalence, formal, metamutant, pipeline
from lemma_gate.config import load

EVERY = {"fault_classes": ["operator", "temporal", "rtl_bugs"], "max_mutants": 0}
# Redundant logic on purpose. Several edits in it change nothing, and only a solver sees that.
REDUNDANT = """\
module slot (
    input  logic       clk,
    input  logic       rst_n,
    input  logic       in_valid,
    output logic       in_ready,
    input  logic [3:0] in_data,
    output logic       out_valid,
    input  logic       out_ready,
    output logic [3:0] out_data
);
  logic spare;
  assign in_ready = !out_valid || (out_valid && in_valid && !in_valid);
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) out_valid <= 1'b0;
    else if (in_valid && in_ready) out_valid <= 1'b1;
    else if (out_ready || (out_valid && !in_valid && out_ready)) out_valid <= 1'b0;
  end
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) spare <= 1'b0; else spare <= spare & in_valid;
  always_ff @(posedge clk)
    if (in_valid && in_ready) out_data <= (in_data & 4'hC) + (in_data & 4'h3) + {3'b0, spare};
endmodule
"""


@pytest.fixture
def asked(project, tmp_path):
    def ask(design: str, **mutation) -> tuple:
        path = project(GOOD, design=design, mutation={**EVERY, **mutation})
        workspace = formal.Workspace(load(path), tmp_path / "work")
        bank = pipeline.build_bank(workspace, 4)
        mutants = {m.id: m for m in (*bank.tuning, *bank.held_out)}
        meta = workspace.prepass.meta
        selects = metamutant.select_bits(meta.design, meta)
        questions = combinational.Questions(meta.design, selects)
        names = sorted(mutants.keys() & meta.numbers.keys())
        found = combinational.equal(questions, names, tmp_path / "asked", 4)
        return workspace, mutants, names, found

    return ask


@pytest.mark.eda
def test_what_it_calls_equal_is_proven_from_the_text_of_the_mutant_too(asked):
    workspace, mutants, names, found = asked(REDUNDANT)
    assert len(found) >= 3 and len(names) - len(found) >= 10
    prover = equivalence.prover(workspace)
    facts = {name: prover._design_facts(mutants[name]) for name in names}
    assert {facts[n]["design"] for n in found} == {"PASS"}
    equal = {n for n in names if facts[n]["design"] == "PASS"}
    assert found <= equal and 2 * len(found) >= len(equal)


@pytest.mark.eda
def test_a_mutant_that_differs_in_the_simulation_is_never_called_equal(asked):
    workspace, mutants, _, found = asked(REDUNDANT)
    early = workspace.prepass
    early.simulate(equivalence.prover(workspace), list(mutants.values()))
    different = {name for name, one in early._early.items() if one.witness}
    assert len(different) >= 10 and not different & found


@pytest.mark.eda
def test_a_question_without_an_answer_proves_nothing(asked, monkeypatch, tmp_path):
    monkeypatch.setattr(combinational, "run", lambda *_, **__: (1, "LEMMA 0\nERROR: no memory"))
    _, _, _, found = asked(REDUNDANT)
    trivial = {n for n in found}
    monkeypatch.undo()
    assert len(trivial) < len(asked(REDUNDANT)[3])


@pytest.mark.eda
def test_the_solver_can_say_no(tmp_path):
    """The words that stand for a proof, from this release of Yosys."""
    for name, claim, proven in (("yes", "(a & b) == (b & a)", True), ("no", "a == b", False)):
        text = f"module {name}(input a, b); always @* assert({claim}); endmodule\n"
        (tmp_path / f"{name}.sv").write_text(text)
        steps = f"read_verilog -formal {name}.sv; proc; chformal -lower; sat -prove-asserts {name}"
        command = ["yosys", "-Q", "-T", "-p", steps]
        said = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True).stdout
        assert ("no model found: SUCCESS!" in said) == proven
        assert ("model found: FAIL!" in said) != proven
