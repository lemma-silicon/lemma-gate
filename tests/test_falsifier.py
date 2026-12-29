"""NON_EQUIVALENT_SIM_WITNESS: a trace on which an output of the mutant differs from the design.

The claim is checked from the outside. Verilator runs the design and the mutant from their own
texts, next to each other, on the same inputs from the same state. No part of the meta-mutant, of
the model of simulation.py or of its test bench is in there."""

import json
import re
import subprocess

import pytest
from conftest import AT, RTL

from lemma_gate import equivalence, formal, pipeline, prepass, report
from lemma_gate.config import load

EVERY = {"fault_classes": ["operator", "temporal", "rtl_bugs"], "max_mutants": 0}
# Every register has a reset, so both circuits start alike in a simulator too. The environment never
# sends more than 7, and some of the faults show only then. Others change nothing at all.
DESIGN = RTL.replace(
    "  always_ff @(posedge clk) if (in_valid && in_ready) out_data <= in_data;",
    """  logic [3:0] kept;
  assign out_data = kept;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) kept <= 4'd0;
    else if (in_valid && in_ready) begin
      if (in_data > 4'd11) kept <= in_data - 4'd1;
      else if (in_data == 4'd9 && !out_valid) kept <= 4'd3;
      else kept <= (in_data & 4'd12) + (in_data & 4'd3);
    end""",
)
BODY = f"""
  m_small: assume property ({AT} in_data <= 4'd7);
  a_hold: assert property ({AT} out_valid && !out_ready |=> out_valid);
"""
INPUTS = ("rst_n", "in_valid", "in_data", "out_ready")


@pytest.fixture
def simulated(project, tmp_path):
    def run(name: str = "work", body: str = BODY, mutation: dict | None = None, **settings):
        path = project(body, design=DESIGN, simulation=settings,
                       mutation={**EVERY, **(mutation or {})})  # fmt: skip
        workspace = formal.Workspace(load(path), tmp_path / name)
        bank = pipeline.build_bank(workspace, 4)
        mutants = {m.id: m for m in (*bank.tuning, *bank.held_out)}
        prover = equivalence.prover(workspace)
        workspace.prepass.simulate(prover, list(mutants.values()))
        return workspace, mutants, prover

    return run


def first_difference(folder, mutants: dict, rows: dict[str, list[dict]]) -> dict[str, int | None]:
    """{mutant: the first cycle in which an output differs}, from the texts and nothing else."""
    text, blocks = DESIGN.replace("module slot", "module golden"), []
    for k, name in enumerate(rows):
        text += mutants[name].apply(DESIGN).replace("module slot", f"module mutant_{k}")
        steps = "".join(
            f"      {n}: {{rst_n, in_valid, in_data, out_ready}} = "
            f"7'b{''.join(row[i] for i in INPUTS)};\n" for n, row in enumerate(rows[name])
        )  # fmt: skip
        blocks.append(f"""
module bench_{k} (input logic clk, input int n);
  logic rst_n, in_valid, out_ready; logic [3:0] in_data;
  logic r0, v0, r1, v1; logic [3:0] d0, d1; bit found = 0;
  golden u0 (.*, .in_ready(r0), .out_valid(v0), .out_data(d0));
  mutant_{k} u1 (.*, .in_ready(r1), .out_valid(v1), .out_data(d1));
  always_comb case (n)
{steps}      default: {{rst_n, in_valid, in_data, out_ready}} = '0;
    endcase
  always @(posedge clk) if (n < {len(rows[name])} && !found && {{r0, v0, d0}} != {{r1, v1, d1}})
    begin found = 1; $display("differs {name} %0d", n); end
endmodule
""")
    last = 2 + max(map(len, rows.values()))
    calls = "".join(f"  bench_{k} b{k} (.*);\n" for k in range(len(rows)))
    text += (
        "".join(blocks)
        + f"""
module tb; logic clk = 0; int n = 0;
{calls}  always #5 clk = ~clk;
  always @(negedge clk) begin n = n + 1; if (n == {last}) $finish; end
endmodule
"""
    )
    folder.mkdir()
    (folder / "tb.sv").write_text(text)
    build = (
        "verilator --binary --timing -Wno-fatal -Wno-lint --x-initial 0 -j 2 --top-module tb tb.sv"
    )
    made = subprocess.run(build.split(), cwd=folder, capture_output=True, text=True)
    assert made.returncode == 0, made.stderr[-2000:]
    said = subprocess.run(["obj_dir/Vtb"], cwd=folder, capture_output=True, text=True).stdout
    seen = {name: int(n) for name, n in re.findall(r"^differs (\S+) (\d+)$", said, re.M)}
    return {name: seen.get(name) for name in rows}


@pytest.mark.eda
def test_every_witness_has_a_cycle_in_which_an_output_differs(simulated, tmp_path):
    workspace, mutants, prover = simulated()
    found = {n: e for n, e in workspace.prepass._early.items() if e.witness}
    free = {n for n, e in found.items() if e.free}
    assert len(found) >= 15 and len(free) >= 2, (len(found), free)
    rows = {n: e.witness for n, e in found.items()}
    # The witness ends with the first difference, so the length is checked with it.
    assert first_difference(tmp_path / "outside", mutants, rows) == {
        n: len(e.witness) - 1 for n, e in found.items()
    }
    for name, early in found.items():
        assert prover._known[name]["design"] == "FAIL"
        breaks = any(int(r["in_data"], 2) > 7 and r["rst_n"] == "1" for r in early.witness)
        assert breaks or not early.free
        assert early.free or not breaks
    # A free one shows nothing about the question under the assumptions of the suite.
    assert all("assumed" not in found[n].facts for n in free)


@pytest.mark.eda
def test_the_outside_check_can_say_no(simulated, tmp_path):
    """The same check on inputs that show no difference: the reset stays on."""
    workspace, mutants, _ = simulated(deep_episodes=0)
    name = next(n for n, e in workspace.prepass._early.items() if e.witness)
    asleep = [{"rst_n": "0", "in_valid": "0", "in_data": "0000", "out_ready": "0"}] * 4
    assert first_difference(tmp_path / "outside", mutants, {name: asleep}) == {name: None}


@pytest.mark.eda
def test_what_the_miter_proves_equal_has_no_witness(simulated):
    """No proof for a mutant with a witness, and no witness for one with a proof."""
    workspace, mutants, _ = simulated(deep_episodes=512)
    early = workspace.prepass._early
    miter = equivalence.prover(workspace)  # it knows nothing of the simulation
    truth = {name: miter._design_facts(mutants[name])["design"] for name in early}
    assert set(truth.values()) == {"PASS", "FAIL"}
    assert {n for n, e in early.items() if e.witness} <= {
        n for n, t in truth.items() if t == "FAIL"
    }
    by_proof = {n for n, e in early.items() if e.facts.get("design") == "PASS"}
    assert by_proof and by_proof <= {n for n, t in truth.items() if t == "PASS"}


def results(workspace) -> str:
    found = {n: e.__dict__ for n, e in workspace.prepass._early.items()}
    return json.dumps(found, sort_keys=True, default=str)


@pytest.mark.eda
def test_the_size_of_a_part_changes_nothing(simulated):
    whole, _, _ = simulated("whole", meta_chunk_size=0)
    parts, _, _ = simulated("parts", meta_chunk_size=5)
    assert whole.prepass._sim.parts == 1 and parts.prepass._sim.parts >= 5
    assert results(whole) == results(parts)


@pytest.mark.eda
def test_a_part_with_another_design_is_noticed(simulated, monkeypatch):
    """The parts must have the same design in them. Here one of them starts in another state."""
    keep = prepass.simulation.Model.write

    def write(self, folder, name, numbers):
        keep(self, folder, name, numbers)
        path = folder / f"{name}.v"
        if name != "model_0":
            text = path.read_text().replace("lemma_out = {", "lemma_out = ~{", 1)
            path.write_text(text.replace("assign lemma_out[0] = ", "assign lemma_out[0] = !", 1))

    monkeypatch.setattr(prepass.simulation.Model, "write", write)
    workspace, _, _ = simulated(meta_chunk_size=5)
    assert "the design does something else in part" in workspace.prepass.why_not
    assert not workspace.prepass._early


@pytest.mark.eda
def test_a_difference_counts_only_at_the_outputs_that_the_proofs_compare(simulated):
    """With coi_targets the miter looks at some outputs only. A witness at another one would call a
    mutant different that the miter proves equal. The tests of the minimal set are about the design
    and not about the targets, so they name every output that differs, as in 1.0."""
    workspace, mutants, _ = simulated(mutation={"coi_targets": ["out_valid"]})
    early = workspace.prepass._early
    miter = equivalence.prover(workspace)
    for name, one in early.items():
        if one.witness:
            assert miter._design_facts(mutants[name])["design"] == "FAIL"
    assert {port for one in early.values() for _, port in one.tests} > {"out_valid"}


@pytest.mark.eda
def test_the_record_says_what_the_falsifier_did(project, tmp_path):
    path = project(BODY, design=DESIGN, mutation=EVERY)
    record = pipeline.run_check(load(path), tmp_path / "out", 4)
    seen = record["stages"]["mutation"]["simulation"]
    told = seen["falsifier"]
    assert told[prepass.SIM_WITNESS] >= 2
    assert told["like_the_design_so_far"] == sum(v for k, v in told.items()
                                                 if k != "like_the_design_so_far")  # fmt: skip
    assert set(seen["controls"]["sim_witness_by_formal"].values()) == {"FAIL"}
    assert seen["controls"]["fast_proof_says_no"] == "PASS"
    slow = project(BODY, design=DESIGN, mutation=EVERY, simulation={"mode": "off"})
    other = pipeline.run_check(load(slow), tmp_path / "slow", 4)
    kinds = [{m["id"]: "KILLED" if m["outcome"] == "killed" else m["class"]
              for s in ("tuning", "held_out") for m in r["stages"]["mutation"][s]["mutants"]}
             for r in (record, other)]  # fmt: skip
    assert kinds[0] == kinds[1]
    assert report.cross_host_digest(record)
