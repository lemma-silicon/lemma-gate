"""The agent loop, with the real tools. Every response must match its schema."""

import json

import jsonschema
import pytest
from conftest import AT, GOOD, checker

from lemma_gate import agent_api
from lemma_gate.agent_api import SCHEMAS, AgentSession, ProtocolError
from lemma_gate.tools import proven_outputs

pytestmark = pytest.mark.eda

GIVEN = ("hold", "load", "done", "idle", "ready", "reset")  # in GOOD

BASE = f"c_full: cover property ({AT} out_valid && !out_ready);"
STRONG = checker(GOOD.replace("c_full", "c_again"), name="proposal")
WEAK = checker(f"a_ready: assert property ({AT} in_ready == !out_valid);", name="proposal")
FALSE = checker(f"a_false: assert property ({AT} in_valid |=> !out_valid);", name="proposal")


@pytest.fixture
def session(project, tmp_path):
    return AgentSession(project(BASE), tmp_path / "session", jobs=2)


def call(session: AgentSession, method: str, **params) -> dict:
    jsonschema.validate(params, SCHEMAS[method]["request"])
    response = json.loads(json.dumps(session.handle({"method": method, "params": params})))
    jsonschema.validate(response, SCHEMAS[method]["response"])
    return response


def test_schemas_are_valid():
    for method in SCHEMAS.values():
        for schema in method.values():
            jsonschema.Draft202012Validator.check_schema(schema)


def test_loop_from_weak_to_strong_to_one_sealed_grade(session, tmp_path):
    start = call(session, "propose_sva", sva=WEAK)
    assert start["accepted"]
    weak = call(session, "evaluate_tuning")
    assert weak["sound"] and weak["non_vacuous"]
    feedback = call(session, "counterexample_feedback")
    assert len(feedback["surviving_mutants"]) == weak["tuning"]["total"] - weak["tuning"]["killed"]

    # Nothing about the held-out mutants is in a response or on disk before the grade.
    held_out = {m.id for m in session._bank.held_out}
    assert not held_out & {m["id"] for m in feedback["surviving_mutants"]}
    files = " ".join(str(p) for p in (tmp_path / "session").rglob("*"))
    assert not any(identifier in files for identifier in held_out)

    call(session, "propose_sva", sva=STRONG)
    strong = call(session, "evaluate_tuning")
    assert strong["tuning"]["killed"] > weak["tuning"]["killed"]

    grade = call(session, "seal_held_out_grade")
    assert grade["verdict"] == "PASS"
    assert grade["held_out"]["total"] == len(held_out)
    assert grade["held_out_sha256"] == start["held_out_sha256"]
    attestation = json.loads((tmp_path / "session/sealed/attestation.json").read_text())
    assert attestation["attestation_sha256"] == grade["attestation_sha256"]
    proposal = attestation["source"]["files_sha256"][agent_api.PROPOSAL]
    assert proposal == grade["proposal_sha256"]

    for method, params in (("seal_held_out_grade", {}), ("propose_sva", {"sva": STRONG})):
        with pytest.raises(ProtocolError, match="closed"):
            call(session, method, **params)


def test_false_assertion_returns_a_trace_and_no_grade(session):
    call(session, "propose_sva", sva=FALSE)
    result = call(session, "evaluate_tuning")
    assert (result["sound"], result["tuning"]) == (False, None)
    failure = call(session, "counterexample_feedback")["failed_assertions"][0]
    assert failure["assertion"] == "a_false"
    cycles = failure["first_cycle"] + len(failure["signals"]["out_valid"])
    assert cycles == failure["step"]
    assert not any("lemma" in name for name in failure["signals"])
    assert failure["signals"]["in_valid"][-2] == "1"
    assert failure["signals"]["out_valid"][-1] == "1"


@pytest.mark.parametrize(
    ("body", "problem"),
    [
        ("m: assume property (@(posedge clk) !in_valid);", "'assume' is not allowed"),
        ('`include "/etc/passwd"', "'`include' is not allowed"),
        ("wire lemma_valid_x;", "'lemma_valid_x' is not allowed"),
        ("wire k = $anyconst;", "exists only in Yosys"),
        ("a2: assert property (@(posedge clk) in_valid [*1:2]);", "open-source engine"),
        ("a2: assert property (@(posedge clk) no_such_signal);", "no_such_signal"),
        ("assign slot.out_valid = 1'b0;", "reaches into the design"),
        ("always @(posedge clk) slot.out_valid <= 1'b0;", "reaches into the design"),
    ],
)
def test_proposal_that_could_cheat_or_cannot_be_checked_is_rejected(session, body, problem):
    text = checker(f"a_ok: assert property ({AT} in_ready == !out_valid);\n{body}", "proposal")
    answer = call(session, "propose_sva", sva=text)
    assert not answer["accepted"]
    assert problem in " ".join(answer["problems"])
    with pytest.raises(ProtocolError, match="no accepted proposal"):
        call(session, "evaluate_tuning")


def test_wrong_order_and_wrong_params_are_errors(session):
    with pytest.raises(ProtocolError, match="no accepted proposal"):
        session.handle({"method": "evaluate_tuning"})
    with pytest.raises(ProtocolError, match="exactly these params"):
        session.handle({"method": "propose_sva", "params": {"text": ""}})
    with pytest.raises(ProtocolError, match="unknown method"):
        session.handle({"method": "_require_open"})
    call(session, "propose_sva", sva=WEAK)
    with pytest.raises(ProtocolError, match="evaluate_tuning first"):
        call(session, "counterexample_feedback")


def test_a_proposal_cannot_use_a_label_of_the_suite_again(project, tmp_path):
    session = AgentSession(project(GOOD), tmp_path / "session", jobs=2)
    label = f"a_{sorted(GIVEN)[0]}"
    text = checker(f"{label}: assert property ({AT} in_ready |-> !out_valid);", name="proposal")
    answer = call(session, "propose_sva", sva=text)
    assert not answer["accepted"]
    assert f"already has an assertion '{label}'" in " ".join(answer["problems"])


def test_given_assertions_are_proven_once_and_again_for_the_seal(project, tmp_path):
    # Only without a budget does ABC name the assertions that it proved one by one.
    path = project(GOOD, mutation={"method": "bounded"})
    session = AgentSession(path, tmp_path / "session", jobs=2)
    proposal = checker(f"a_new: assert property ({AT} in_ready |-> !out_valid);", name="proposal")
    tuning, sealed = tmp_path / "session" / "tuning", tmp_path / "session" / "sealed"
    for first in (True, False):
        assert call(session, "propose_sva", sva=proposal)["accepted"]
        assert call(session, "evaluate_tuning")["sound"]
        assert proven_outputs(tuning / "golden_prove") == {f"a_{n}" for n in GIVEN}
        assert proven_outputs(tuning / "golden_prove_1") == {"a_new"}
        if first:  # a second run would write it again
            (tuning / "golden_prove" / "status").unlink()
        assert not (tuning / "golden_prove" / "status").exists()
    call(session, "seal_held_out_grade")
    assert (sealed / "golden_prove/status").read_text().startswith("PASS")
    assert (sealed / "golden_prove_1/status").read_text().startswith("PASS")


def test_a_false_proposal_that_bmc_misses_is_shown_with_its_own_trace(session):
    deep = """
      logic [4:0] n;
      always_ff @(posedge clk or negedge rst_n) if (!rst_n) n <= '0; else n <= n + 5'd1;
      a_deep: assert property (@(posedge clk) n != 5'd9);
    """
    assert call(session, "propose_sva", sva=checker(deep, name="more"))["accepted"]
    assert not call(session, "evaluate_tuning")["sound"]
    (failure,) = call(session, "counterexample_feedback")["failed_assertions"]
    assert failure["assertion"] == "a_deep" and failure["signals"]["u_more.n"][-1] == "09"
