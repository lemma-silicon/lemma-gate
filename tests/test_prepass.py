"""All faults in one netlist, and the simulation before the proofs."""

import pytest
from conftest import AT, GOOD, RTL

from lemma_gate import equivalence, formal, pipeline, prepass, simulation, verdicts
from lemma_gate.config import load
from lemma_gate.report import cross_host_digest

eda = pytest.mark.eda
WEAK = f"""
  a_hold: assert property ({AT} out_valid && !out_ready |=> out_valid);
  a_reset: assert property (@(posedge clk) !rst_n |-> !out_valid);
  c_full: cover property ({AT} out_valid && !out_ready);
"""
EVERY = {"fault_classes": ["operator", "temporal", "rtl_bugs"], "max_mutants": 0}


@pytest.fixture
def grade(project, tmp_path):
    def run(name: str, body: str = GOOD, **sections) -> dict:
        path = project(body, mutation=EVERY, **sections)
        return pipeline.run_check(load(path), tmp_path / name, 4)

    return run


def rows(record: dict) -> dict[str, dict]:
    mutation = record["stages"]["mutation"]
    return {r["id"]: r for s in ("tuning", "held_out") for r in mutation[s]["mutants"]}


@eda
@pytest.mark.parametrize("body", [GOOD, WEAK], ids=["good", "weak"])
def test_the_simulation_changes_the_time_and_no_outcome(grade, body):
    """With it and without it, the same faults are killed, equivalent and escaped."""
    fast, slow = grade("fast", body), grade("slow", body, simulation={"mode": "off"})
    kind = {k: (r["class"] in verdicts.KILLS and "KILLED") or r["class"]
            for k, r in rows(fast).items()}  # fmt: skip
    assert kind == {k: (r["class"] in verdicts.KILLS and "KILLED") or r["class"]
                    for k, r in rows(slow).items()}  # fmt: skip
    seen = fast["stages"]["mutation"]["simulation"]
    assert seen["used"] and seen["killed"] >= 3
    assert seen["meta_mutant"]["elaborations"] == 1
    assert not slow["stages"]["mutation"]["simulation"]["used"]
    for split in ("tuning", "held_out"):
        a, b = (r["stages"]["mutation"][split] for r in (fast, slow))
        assert a["certified_kill_rate"] == b["certified_kill_rate"]


@eda
def test_a_kill_in_the_simulation_can_be_replayed(grade):
    record = grade("run")
    seen = record["stages"]["mutation"]["simulation"]
    assert set(seen["controls"]["confirmed_by_formal"].values()) == {"PASS"}
    assert seen["controls"]["design_is_silent"] == "PASS"
    killed = [r for r in rows(record).values() if r["class"] == verdicts.KILLED_SIM]
    assert killed
    for row in killed:
        assert row["killed_by"] and row["simulation"]["mutsel"] > 0
        assert row["kill_depth"] == row["simulation"]["cycle"] + 1


# A second clock that ticks with the first one, as OpenTitan's crossbar has three more of them.
TWO_CLOCKS = (
    RTL.replace("clk,", "clk, clk_too,", 1)
    .replace("output logic [3:0] out_data", "output logic [3:0] out_data, output logic seen")
    .replace("endmodule", "  always_ff @(posedge clk_too) seen <= in_valid;\nendmodule")
)


@eda
def test_a_replay_gives_no_value_to_a_second_clock(project, tmp_path):
    """The simulation takes the second clock for data. In the formal model it ticks with the first
    one, so a value for it contradicts the model, and no kill could be confirmed."""
    path = project(design=TWO_CLOCKS, mutation=EVERY)
    record = pipeline.run_check(load(path), tmp_path / "out", 4)
    seen = record["stages"]["mutation"]["simulation"]
    assert seen["used"], seen.get("reason")
    assert set(seen["controls"]["confirmed_by_formal"].values()) == {"PASS"}


@eda
def test_two_runs_give_the_same_result(grade):
    first, second = grade("first"), grade("second")
    assert cross_host_digest(first) == cross_host_digest(second)
    assert [r["class"] for r in rows(first).values()] == [r["class"] for r in rows(second).values()]


@eda
def test_a_false_kill_ends_the_simulation_and_not_the_grade(grade, monkeypatch):
    """If the formal engine cannot repeat a kill, no kill of the simulation counts."""
    monkeypatch.setattr(prepass.formal, "killers", lambda *_: [])
    given_up = []
    keep = prepass.PrePass._give_up
    monkeypatch.setattr(
        prepass.PrePass, "_give_up", lambda self, why: (given_up.append(why), keep(self, why))
    )
    monkeypatch.setattr(pipeline.formal, "grade", stop)
    with pytest.raises(Stopped):
        grade("run")
    assert "does not confirm the kill of" in given_up[0]


class Stopped(Exception):
    pass


def stop(workspace, mutants, jobs):
    """Every fault has come back to the formal engine."""
    assert len(list(mutants)) > 10
    raise Stopped


@eda
def test_without_a_compiler_the_proofs_do_everything(grade, monkeypatch):
    monkeypatch.setattr(simulation, "unavailable", lambda config: "there is no C++ compiler")
    seen = grade("run")["stages"]["mutation"]["simulation"]
    assert seen["used"] is False and seen["reason"] == "there is no C++ compiler"


@eda
def test_the_simulation_keeps_the_assumptions(project, tmp_path):
    """A fault that shows only on an input which an assume forbids is masked, and never killed."""
    body = GOOD + f"  m_small: assume property ({AT} in_data != 4'hF);\n"
    design = RTL.replace("out_data <= in_data;", "out_data <= in_data & 4'hF;")
    config = load(project(body, design=design, mutation=EVERY))
    workspace = formal.Workspace(config, tmp_path / "work")
    bank = pipeline.build_bank(workspace, 4)
    prover = equivalence.prover(workspace)
    found = workspace.prepass.simulate(prover, [*bank.tuning, *bank.held_out])
    sim = workspace.prepass._sim
    names = [name for name, *_ in sim.model.inputs]
    assert "in_data" in names and found
    plain = workspace.prepass._stimuli[prepass.PLAIN]
    steps = [step for episode in range(plain.plain) for step in sim.inputs(plain, episode, 64)]
    seen = {step["in_data"] for step in steps if step["rst_n"] == "1"}
    assert "1111" not in seen and len(seen) == 15  # every other value came up


@eda
def test_the_minimal_set_chooses_its_power_up_values_as_release_1_0_did(project, tmp_path):
    """The seed moves on if a solver had to show that a mutant of the first half differs."""
    workspace = formal.Workspace(load(project(GOOD, mutation=EVERY)), tmp_path / "work")
    bank, early = pipeline.build_bank(workspace, 4), workspace.prepass
    for half in (bank.tuning, bank.held_out):
        early.survivors(equivalence.prover(workspace), half)
    one, other = bank.tuning[0].id, bank.held_out[0].id
    early._early[other].tests, early._early[other].others = [(0, "a")], [(1, "b")]

    def chosen(alike: bool, kind: str, assumed: str | None) -> set:
        early._early[one].alike = alike
        row = {"id": one, "class": kind, "equivalence": {"assumed": assumed}}
        return early.shown(bank.held_out, [row])[other]

    assert chosen(True, "CERTIFIED_ESCAPE", "FAIL") == {(1, "b")}
    assert chosen(True, "KILLED", None) == {(1, "b")}
    assert chosen(False, "CERTIFIED_ESCAPE", "FAIL") == {(0, "a")}
    assert chosen(True, "PROVEN_EQUIVALENT_DESIGN", None) == {(0, "a")}
    assert early.shown(bank.held_out)[other] == {(0, "a")}


@eda
def test_registers_and_outputs_that_nothing_checks_are_named(grade):
    seen = grade("weak", WEAK)["stages"]["mutation"]["state_and_output_coverage"]
    assert seen["output"]["out_valid"]["status"] == "observed"
    assert seen["output"]["out_data"]["status"] == "not_reached"
    assert set(seen["output"]["out_valid"]["by"]) <= {"a_hold", "a_reset"}
