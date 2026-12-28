"""The silent scratchpad: each check takes out the draft that is made for it, and nothing else."""

import json

import pytest
from conftest import AT, GOOD, RTL, checker
from test_agent_loop import BASE, PLAN, SECRET, SPEC, agent, block, record

from lemma_agent import plan, prompts, scratchpad
from lemma_agent.engine import AgentError
from lemma_agent.engine import run as run_agent
from lemma_gate.agent_api import AgentSession
from lemma_gate.config import ConfigError, load
from lemma_gate.salt import SALT_VARIABLE

PROTOCOL = f"""
  // @req:R0
  a_protocol_reset: assert property (@(posedge clk) !rst_n |-> !out_valid);
  // @req:R1
  a_protocol_ready: assert property ({AT} in_ready == !out_valid);
  // @req:R1
  a_protocol_ready_too: assert property ({AT} out_valid |-> !in_ready);
  // @req:R1
  a_protocol_false: assert property ({AT} in_valid |=> !out_valid);
  // @req:R1
  a_protocol_dead: assert property ({AT} out_valid && in_ready |-> 1'b0);
  // @req:R2
  a_protocol_load: assert property ({AT}
    in_valid && in_ready |=> out_valid && out_data == $past(in_data));
  // @req:R2
  a_protocol_clause: assert property ({AT} in_valid && in_ready && !out_valid |=> out_valid);
  // @req:R3
  a_protocol_inside: assert property ({AT} slot.out_valid |-> !in_ready);
"""
CORNER = f"""
  logic full;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) full <= 1'b0;
    else if (in_valid && in_ready) full <= 1'b1;
    else if (out_ready) full <= 1'b0;
  end
  // @req:R3
  a_corner_later: assert property ({AT} in_valid |-> s_eventually out_valid);
  // @req:R3
  a_corner_copy: assert property ({AT} out_valid == full);
  // @req:R3
  a_corner_done: assert property ({AT} out_valid && out_ready |=> !out_valid);
  // @req:R1
  a_corner_hold: assert property ({AT} out_valid |=> $stable(out_data));
"""
DRAFTS = {
    "protocol": checker(PROTOCOL, "lg_protocol_checker"),
    "corner": checker(CORNER, "lg_corner_checker"),
}
LEFT = {"a_protocol_reset", "a_protocol_ready", "a_protocol_load", "a_corner_done", "a_corner_hold"}
WANTED = ["R0", "R1", "R2", "R3"]
SMALL = {"min_copied_cells": 4}  # the design has no larger expression


@pytest.fixture
def session(project, tmp_path):
    config = load(project(BASE, port_only_sva=True, copy_check=SMALL))
    return AgentSession(config, tmp_path / "session", 4)


@pytest.mark.eda
def test_only_drafts_that_survive_every_check_come_out(session):
    found = scratchpad.Scratchpad(session, WANTED, 4).distil(DRAFTS)
    assert scratchpad._assertions(found.text) == LEFT
    checks = {c["check"]: c for c in found.record["checks"]}
    assert list(checks) == list(scratchpad.CHECKS)
    assert {name: c["dropped"] for name, c in checks.items()} == dict.fromkeys(checks, 1)
    assert found.record["drafts"] == {"protocol": 8, "corner": 4}
    assert found.record["survived"] == 5 and checks["syntax"]["drafts"] == 12
    assert found.record["not_decided"] == {"clauses": 0, "implications": 0}
    rows = {r["id"]: (r["drafts"], r["survived"]) for r in found.record["requirements"]}
    assert rows == {"R0": (1, 1), "R1": (5, 2), "R2": (2, 1), "R3": (4, 1)} and not found.open
    # The evidence says how many, and not which or why.
    assert not any(name in json.dumps(found.record) for name in ("a_protocol", "a_corner"))
    # The tags stay, so the requirement matrix of the sealed run can use them.
    assert found.text.count("@req:") >= 5
    assert session.propose_sva(found.text)["accepted"]


@pytest.mark.eda
def test_a_checker_that_cannot_be_read_does_not_take_the_other_with_it(session):
    broken = {**DRAFTS, "corner": DRAFTS["corner"].replace("logic full;", "logic full full;")}
    found = scratchpad.Scratchpad(session, WANTED, 4).distil(broken)
    assert scratchpad._assertions(found.text) == {n for n in LEFT if "protocol" in n}
    assert found.open == ["R3"]
    nothing = scratchpad.Scratchpad(session, WANTED, 4).distil({"protocol": "", "corner": ""})
    assert (nothing.text, nothing.open) == ("", WANTED)


@pytest.mark.eda
def test_equal_drafts_leave_the_first_one(session):
    one = f"// @req:R1\n  a_one: assert property ({AT} in_ready == !out_valid);"
    two = f"// @req:R1\n  a_two: assert property ({AT} !in_ready == out_valid);"
    other = f"// @req:R0\n  a_three: assert property ({AT} out_valid != in_ready);"
    text = checker("\n  ".join([one, two, other]), "lg_protocol_checker")
    found = scratchpad.Scratchpad(session, WANTED, 2).distil({"protocol": text})
    # The third says the same for another requirement, which would lose its only assertion.
    assert scratchpad._assertions(found.text) == {"a_one", "a_three"}


# ----------------------------------------------------------------------- A whole run


@pytest.fixture
def spec(tmp_path):
    path = tmp_path / "spec.md"
    path.write_text(SPEC)
    return path


@pytest.mark.eda
def test_the_survivors_are_the_first_proposal(project, spec, tmp_path, monkeypatch):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    config = project(BASE, port_only_sva=True, copy_check=SMALL)
    answers = [block(json.dumps(PLAN), "json"), *(block(t) for t in DRAFTS.values()),
               block(checker(GOOD.replace("c_full", "c_again"), "proposal"))]  # fmt: skip
    out = tmp_path / "out"
    code = agent(config, spec, record(tmp_path / "t", *answers), out, "--rounds", "2",
                 "--candidates", "4")  # fmt: skip
    evidence = json.loads((out / "evidence.json").read_text())
    assert code == 0 and evidence["replay"]["identical"], evidence["grade"]
    pad, first = evidence["scratchpad"], evidence["rounds"][0]
    assert pad["candidates_per_requirement"] == 4 and pad["survived"] == 5
    assert first["assertions_proven"] == 5 and first["rejected"] == {}
    assert first["tuning"]["killed"] > 0
    assert evidence["rejected_by_lemma_gate"]["list"] == []

    asked = sorted((out / "transcript").glob("*.prompt.md"))
    draft = [p.read_text() for p in asked[1:3]]
    assert "Protocol and safety" in draft[0] and "attacker" in draft[1]
    for text in draft:  # two of the four for each side, for each requirement
        assert "Write 2 different assertions" in text and "R0, R1, R2, R3" in text
    # The model is never told which draft went, or why.
    later = "".join(p.read_text() for p in asked[2:])
    assert "a_protocol_false" not in later and "subsum" not in later and "RTL_COPY" not in later


@pytest.mark.eda
def test_a_run_that_stops_after_the_drafts_goes_on(project, spec, tmp_path, monkeypatch):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    config = project(BASE, port_only_sva=True)
    draft = checker(PROTOCOL, "lg_protocol_checker")
    answers = [block(json.dumps(PLAN), "json"), block(draft), "Nothing."]
    transcript, out = record(tmp_path / "t", *answers), tmp_path / "out"
    words = (config, spec, transcript, out, "--rounds", "2", "--candidates", "4")
    assert agent(*words) != 0  # the answer of round 2 is not there yet
    last = block(checker(GOOD.replace("c_full", "c_again"), "proposal"))
    (transcript / "03.response.md").write_text(last)

    def never(*_):
        raise AssertionError("the drafts were checked twice")

    monkeypatch.setattr(scratchpad.Scratchpad, "distil", never)
    assert agent(*words, "--resume") == 0
    evidence = json.loads((out / "evidence.json").read_text())
    assert evidence["scratchpad"]["survived"] > 0 and evidence["replay"]["identical"]


@pytest.mark.eda
def test_without_a_survivor_the_model_writes_the_first_round(project, spec, tmp_path, monkeypatch):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    config = project(BASE, port_only_sva=True)
    good = block(checker(GOOD.replace("c_full", "c_again"), "proposal"))
    answers = [block(json.dumps(PLAN), "json"), "Nothing.", "Nothing.", good]
    out = tmp_path / "out"
    code = agent(config, spec, record(tmp_path / "t", *answers), out, "--rounds", "1",
                 "--candidates", "4")  # fmt: skip
    evidence = json.loads((out / "evidence.json").read_text())
    assert code == 0 and evidence["scratchpad"]["survived"] == 0
    fourth = (out / "transcript" / "03.prompt.md").read_text()
    assert fourth.startswith(prompts.WRITE.format(top="slot"))


# -------------------------------------------------------------------------- Settings


def test_the_number_of_drafts_is_a_setting(project, spec, tmp_path, capsys):
    config = project(BASE, port_only_sva=True, agent={"provider": "openai", "model": "m"})
    assert load(config).agent.candidates == 4
    transcript = record(tmp_path / "t")
    assert agent(config, spec, transcript, tmp_path / "o", "--candidates", "2") == 2
    assert "the config fixes the candidates to 4" in capsys.readouterr().err
    with pytest.raises(ConfigError, match="half of them for each track"):
        load(project(BASE, agent={"provider": "openai", "model": "m", "candidates": 3}))
    bounded = project(BASE, port_only_sva=True, mutation={"method": "bounded"})
    assert agent(bounded, spec, transcript, tmp_path / "o", "--candidates", "4") == 2
    assert "needs 'mutation.method: certified'" in capsys.readouterr().err
    with pytest.raises(AgentError, match="certified"):
        run_agent(load(bounded), [spec], [], None, tmp_path / "o", 1, candidates=4)


def test_the_plan_uses_the_ids_of_the_requirements(project):
    text = json.dumps(PLAN)
    assert plan.parse(text, ["R0", "R3"], tagged=True) == PLAN
    with pytest.raises(plan.PlanError, match="no obligation with the id 'LOCK-1'"):
        plan.parse(text, ["LOCK-1"])
    with pytest.raises(plan.PlanError, match="is no id"):
        plan.parse(text.replace('"R0"', '"R 1"'), tagged=True)
    traced = plan.trace(PLAN, {"a_new", "a_reset"}, {"R2": {"a_new"}})
    assert traced["open"] == ["R1", "R3"] and traced["unplanned_properties"] == []


def test_a_draft_belongs_to_the_requirement_of_its_tag():
    owners = scratchpad._tagged(DRAFTS["protocol"])
    assert owners["a_protocol_reset"] == "R0" and owners["a_protocol_inside"] == "R3"
    assert len(owners) == 8 and RTL
