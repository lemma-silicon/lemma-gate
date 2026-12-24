"""What an agent sees of a surviving mutant: the ports, and nothing from the RTL."""

import json

import pytest
from conftest import AT, GOOD, RTL, checker

from lemma_gate import equivalence, formal, history, ports, witness
from lemma_gate.agent_api import AgentSession
from lemma_gate.config import ConfigError, load

SECRET_NAMES = ("held_word", "is_full")
# The same buffer as slot, with internal names that no response may show.
HIDDEN = """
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
  logic [3:0] held_word;
  logic is_full;
  assign in_ready = !is_full;
  assign out_valid = is_full;
  assign out_data = held_word;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      is_full <= 1'b0;
      held_word <= '0;
    end else if (in_valid && in_ready) begin
      is_full <= 1'b1;
      held_word <= in_data;
    end else if (out_ready) begin
      is_full <= 1'b0;
    end
  end
endmodule
"""
WEAK = checker(f"""
  a_ready: assert property ({AT} in_ready == !out_valid);
  c_full: cover property ({AT} out_valid);
""", name="proposal")  # fmt: skip


@pytest.fixture
def guard(project):
    return witness.LeakGuard(load(project(design=HIDDEN, sva=[])))


def shown(**changes) -> dict:
    """A response in the form of counterexample_feedback."""
    one = {"id": "m", "first_cycle": 0, "differs_in_cycle": 1,
           "inputs": {"in_valid": "0 1"},
           "golden_outputs": {"in_ready": "1 1"},
           "mutant_outputs": {"in_ready": "1 0"}}  # fmt: skip
    return {"reasons": [], "failed_assertions": [], "surviving_mutants": [{**one, **changes}]}


# -------------------------------------------------------------------- Leak guard


def test_a_witness_of_ports_passes(guard):
    assert guard.check(shown(), WEAK) == shown()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"inputs": {"is_full": "0 1"}}, "not a port: is_full"),
        ({"mutant_outputs": {"dut.held_word": "0 1"}}, "not a port"),
        ({"golden_outputs": {"in_ready": "is_full"}}, "other than values"),
        ({"mutated_line": "is_full <= 1'b0;"}, "internal name of the RTL: is_full"),
        ({"note": "assign   out_data =  held_word;"}, "a line of the RTL"),
        ({"note": "see slot.sv:14"}, "name of an RTL file"),
    ],
)
def test_the_guard_stops_what_is_not_a_port(guard, change, message):
    with pytest.raises(witness.LeakError, match=message):
        guard.check(shown(**change), WEAK)


def test_the_agent_may_use_a_word_that_the_rtl_also_has(guard):
    text = "a_x at step 3: is_full"
    assert guard.text(text, own={"is_full"}) == text
    with pytest.raises(witness.LeakError):
        guard.text(text)


def test_hexadecimal_keeps_unknown_bits():
    assert [witness.hexadecimal(b) for b in ("1", "01001", "11111111", "1x01", "z")] == [
        "1", "09", "ff", "x", "x",
    ]  # fmt: skip


# ------------------------------------------------------------ The real tools


@pytest.mark.eda
def test_feedback_never_holds_a_line_or_a_name_of_the_rtl(project, tmp_path):
    session = AgentSession(project(design=HIDDEN, sva=[], port_only_sva=True), tmp_path / "s", 2)
    baseline = session.baseline()
    assert (baseline["killed"], baseline["raw_kill_rate"]) == (0, 0.0)
    assert session.propose_sva(WEAK)["accepted"]
    score = session.evaluate_tuning()["tuning"]
    feedback = session.counterexample_feedback()
    assert len(feedback["surviving_mutants"]) == score["survived_real"] > 0
    assert feedback["mutants_without_witness"] == score["equiv_undecided"] == 0

    text = json.dumps(feedback)
    assert not any(name in text for name in SECRET_NAMES)
    assert not any(line in text for line in witness.logic_lines(HIDDEN))
    assert "slot.sv" not in text and "line" not in text
    names = ports.port_names(HIDDEN, "slot")
    for found in feedback["surviving_mutants"]:
        assert set(found) == {
            "id", "first_cycle", "differs_in_cycle", "inputs", "golden_outputs", "mutant_outputs",
        }  # fmt: skip
        golden, mutant = found["golden_outputs"], found["mutant_outputs"]
        assert set(found["inputs"]) == {"rst_n", "in_valid", "in_data", "out_ready"}
        assert set(golden) == {"in_ready", "out_valid", "out_data"} and set(golden) < names
        assert mutant and all(values != golden[name] for name, values in mutant.items())
        cycles = found["differs_in_cycle"] - found["first_cycle"] + 1
        for values in (*found["inputs"].values(), *golden.values(), *mutant.values()):
            assert len(values.split()) == cycles
        # The outputs agree until the last cycle.
        assert all(v.split()[:-1] == golden[n].split()[:-1] for n, v in mutant.items())


@pytest.mark.eda
def test_a_witness_is_what_the_mutant_does(project, tmp_path):
    """The mutant that forgets to store the data shows the data of the reset."""
    session = AgentSession(project(design=HIDDEN, sva=[], port_only_sva=True), tmp_path / "s", 2)
    session.propose_sva(WEAK)
    session.evaluate_tuning()
    survivors = session.counterexample_feedback()["surviving_mutants"]
    assert survivors
    for found in survivors:
        golden = {k: v.split() for k, v in found["golden_outputs"].items()}
        sent = {k: v.split() for k, v in found["inputs"].items()}
        for now in range(1, len(golden["out_valid"])):
            before = now - 1
            taken = sent["in_valid"][before] == golden["in_ready"][before] == "1"
            if sent["rst_n"][before] == sent["rst_n"][now] == "1" and taken:
                assert golden["out_valid"][now] == "1"
                assert golden["out_data"][now] == sent["in_data"][before]


STRUCT = """
package bus_pkg;
  typedef enum logic [1:0] {Idle, Busy} state_e;
  typedef struct packed { logic parity; logic [3:0] tag; } user_t;
  typedef struct packed { logic valid; state_e state; user_t user; logic [7:0] data; } req_t;
endpackage
"""


@pytest.mark.eda
def test_ports_are_split_into_the_fields_of_their_types(project, tmp_path):
    design = """
module slot import bus_pkg::*; #(parameter int W = 5) (
  input logic clk, input logic rst_n, input req_t req_i, input user_t [1:0] many_i,
  output logic [W-1:0] out_o, output req_t rsp_o);
  always_ff @(posedge clk or negedge rst_n) if (!rst_n) rsp_o <= '0; else rsp_o <= req_i;
  assign out_o = {many_i[1].tag, req_i.valid};
endmodule
"""
    path = project(design=design, rtl=["bus_pkg.sv", "slot.sv"], sva=[],
                   mutation={"targets": ["slot.sv"]}, files={"bus_pkg.sv": STRUCT})  # fmt: skip
    config = load(path)
    workspace = formal.Workspace(config, tmp_path / "work")
    layout = witness.Layout(config, workspace.path)
    value = "1" + "01" + "1" + "1010" + "11110000"
    assert layout.split("req_i", value) == {
        "req_i.valid": "1", "req_i.state": "1", "req_i.user.parity": "1", "req_i.user.tag": "a",
        "req_i.data": "f0",
    }  # fmt: skip
    assert list(layout.split("many_i", "0" * 10)) == [
        "many_i[1].parity", "many_i[1].tag", "many_i[0].parity", "many_i[0].tag",
    ]  # fmt: skip
    assert layout.split("out_o", "10001") == {"out_o": "11"}
    assert layout.split("unknown", "101") == {"unknown": "5"}


# ------------------------------------------------------------- History registers

LATE = """
module late (input logic clk, input logic rst_n, input logic go, input logic [31:0] add,
             output logic gone, output logic [31:0] sum);
  logic [31:0] total;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin total <= '0; gone <= '0; sum <= '0; end
    else begin gone <= go; if (go) total <= total + add; sum <= total; end
endmodule
"""


def late(project, right: str, **formal_settings):
    """The checker sees ``gone`` one cycle late, so its total lags behind that of the design."""
    body = f"""
module late_props (input logic clk, input logic rst_n, input logic gone,
                   input logic [31:0] add, input logic [31:0] sum);
  logic [31:0] model, older;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin model <= '0; older <= '0; end
    else begin older <= add; if (gone) model <= model + {right}; end
  a_sum: assert property (@(posedge clk) disable iff (!rst_n) sum == model);
  c_sum: cover property (@(posedge clk) disable iff (!rst_n) sum != 0);
endmodule
bind late late_props u_late_props (.*);
"""
    settings = {"history_registers": True, "prove_engine": "abc scorr -F 2; pdr"}
    return load(project(
        design=LATE, top="late", sva=["late.sva.sv"], files={"late.sva.sv": body},
        formal={"depth": 6, "timeout": 60, **settings, **formal_settings},
    ))  # fmt: skip


@pytest.mark.eda
@pytest.mark.parametrize(("right", "status"), [("older", "PASS"), ("(older | 32'h4)", "FAIL")])
def test_history_registers_prove_a_late_model_and_refute_a_wrong_one(
    project, tmp_path, right, status
):
    workspace = formal.Workspace(late(project, right), tmp_path / "work")
    found = formal.check_golden(workspace, 2)["soundness"]
    assert (found["prove"], found["status"]) == (status, status)
    assert history.GUARD not in found["assertions"]


def test_generated_names_cannot_clash():
    module = {"cells": {"$auto$a.cc:1$7": 1, "a_ok": 2, "$b$3": 3}, "netnames": {"$auto$a$7": 4}}
    found = history.without_generated_names(module)
    assert found["cells"] == {"$lemma$cells$0": 1, "a_ok": 2, "$lemma$cells$2": 3}
    assert found["netnames"] == {"$lemma$netnames$0": 4}


@pytest.mark.eda
def test_history_registers_do_not_hide_a_deep_failure(project, tmp_path):
    """BMC does not get far enough. The proof on the copy has to find it."""
    deep = """
      logic [4:0] n;
      always_ff @(posedge clk or negedge rst_n) if (!rst_n) n <= '0; else n <= n + 5'd1;
      a_deep: assert property (@(posedge clk) n != 5'd20);
    """
    settings = {"history_registers": True, "depth": 5, "timeout": 60}
    config = load(project(GOOD + deep, RTL, formal=settings))
    found = formal.check_golden(formal.Workspace(config, tmp_path / "work"), 2)["soundness"]
    assert (found["bmc"], found["status"]) == ("PASS", "FAIL")
    assert {f["assertion"] for f in found["failures"]} == {"a_deep"}


@pytest.mark.eda
@pytest.mark.parametrize("history_registers", [False, True])
@pytest.mark.parametrize("select", ["table_q[out_data[1:0]]", "flat[{out_data[1:0], 2'b0} +: 4]"])
def test_a_select_that_can_be_out_of_range_is_proven(project, tmp_path, history_registers, select):
    """It gives x. The proof must take it as any value, and not end with a tool error."""
    body = f"""
      logic [2:0][3:0] table_q;
      logic [11:0] flat;
      logic [3:0] picked;
      assign flat = table_q;
      assign picked = {select};
      always_ff @(posedge clk or negedge rst_n) if (!rst_n) table_q <= '0; else table_q <= '0;
      a_in: assert property ({AT} out_data[1:0] != 2'd3 |-> picked == '0);
      %s
      c_in: cover property ({AT} out_data[1:0] == 2'd2);
    """
    settings = {"history_registers": history_registers, "timeout": 60}
    outside = f"a_out: assert property ({AT} picked == '0);"
    for extra, status in (("", "PASS"), (outside, "FAIL")):
        config = load(project(body % extra, formal=settings))
        workspace = formal.Workspace(config, tmp_path / f"work{status}")
        assert formal.check_golden(workspace, 2)["soundness"]["prove"] == status


# -------------------------------------------------------------- Search and proof


@pytest.mark.eda
def test_a_rejected_trace_is_searched_again_by_another_engine(project, tmp_path, monkeypatch):
    prover = equivalence.Prover(formal.Workspace(load(project(design=HIDDEN)), tmp_path / "work"))
    used, original = [], equivalence.Prover._run

    def run(self, job, mutant, options, engine, outputs):
        used.append(engine)
        if engine == equivalence.SEARCH_ENGINES[0]:
            return "ERROR"
        return original(self, job, mutant, options, engine, outputs)

    monkeypatch.setattr(equivalence.Prover, "_run", run)
    start = HIDDEN.index("held_word <= in_data")
    mutant = equivalence.Mutant("m", "slot.sv", 24, 1, "test", "in_data", "'0", start + 13,
                                start + 20, "")  # fmt: skip
    assert prover._search(mutant) == "FAIL" and used == list(equivalence.SEARCH_ENGINES)
    assert prover.trace(mutant) is not None


def test_only_the_port_witness_is_a_witness_mode(project):
    assert load(project()).witness_mode == "port_miter_only"
    with pytest.raises(ConfigError, match="witness_mode"):
        load(project(witness_mode="source_lines"))
