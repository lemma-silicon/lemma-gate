"""Assertions that were written for another tool: macros, `ifdef, and those inside the RTL."""

import json

import pytest
import yaml
from conftest import AT, RTL

from lemma_gate import interop
from lemma_gate.cli import main
from lemma_gate.config import ConfigError, load

MACROS = """\
`ifndef ASSERTS_SVH
`define ASSERTS_SVH
`ifdef VERILATOR
  `define NOT_HERE
`endif
`define ASSERT(__name, __prop, __clk = clk, __rst = !rst_n) \\
`ifndef NOT_HERE \\
  __name: assert property (@(posedge __clk) disable iff ((__rst) !== '0) (__prop)) \\
  else $error("%s failed", `"__name`"); \\
`endif
`define ASSUME(__name, __prop, __clk = clk, __rst = !rst_n) \\
  __name: assume property (@(posedge __clk) disable iff ((__rst) !== '0) (__prop));
`endif
"""
# The checker of a formal testbench: macros, a define of its own, and one liveness property.
CHECKER = """\
`include "asserts.svh"
module slot_fpv (input logic clk, rst_n, in_valid, in_ready, out_valid, out_ready,
                 input logic [3:0] in_data, out_data);
  `ASSERT(Hold_A, out_valid && !out_ready |=> out_valid && $stable(out_data))
  `ASSERT(Load_A, in_valid && in_ready |=> out_valid && out_data == $past(in_data))
  `ASSERT(Drains_A, out_valid |-> strong(##[1:$] !out_valid))
`ifdef FPV_ON
  `ASSERT(Done_A, out_valid && out_ready |=> !out_valid)
`endif
endmodule
"""
BINDER = """\
module slot_bind_fpv;
  bind slot slot_fpv u_fpv (.*);
endmodule
"""
INLINE = RTL.replace("endmodule", """\
`include "asserts.svh"
  `ASSERT(Ready_A, in_ready == !out_valid)
  `ASSERT(Idle_A, !in_valid && !out_valid |=> !out_valid)
  if (0) begin : gen_other
    `ASSERT(Other_A, out_valid)
  end
endmodule""")  # fmt: skip


def write(folder, design=RTL, suite=None, sva=True, **sections):
    (folder / "asserts.svh").write_text(MACROS)
    (folder / "slot.sv").write_text(design)
    (folder / "slot_fpv.sv").write_text(CHECKER)
    (folder / "slot_bind.sv").write_text(BINDER)
    config = {
        "version": 1, "top": "slot", "clock": "clk", "reset": {"signal": "rst_n", "active": "low"},
        "rtl": ["slot.sv"], "headers": ["asserts.svh"],
        "sva": ["slot_fpv.sv", "slot_bind.sv"] if sva else [],
        "suite": {"expand_macros": True} | (suite or {}),
        "formal": {"depth": 8},
        "mutation": {"seed": 3, "tuning_threshold": 0.1, "held_out_threshold": 0.1},
    } | sections  # fmt: skip
    (folder / "lemma.yaml").write_text(yaml.safe_dump(config))
    return folder / "lemma.yaml"


LOW = {"tuning_threshold": 0.0, "held_out_threshold": 0.0}


def gate(path, out, expected=0):
    assert main(["check", "--config", str(path), "--out", str(out), "--jobs", "2"]) == expected
    return json.loads((out / "attestation.json").read_text())


def test_settings_of_a_suite_need_the_macros_to_be_expanded(tmp_path):
    with pytest.raises(ConfigError, match="expand_macros"):
        load(write(tmp_path, suite={"expand_macros": False, "defines": ["FPV_ON"]}))


@pytest.mark.eda
def test_an_unmodified_suite_is_read_and_what_is_left_out_is_named(tmp_path):
    """A wrapper module holds the bind, and no module instantiates it."""
    config = write(tmp_path, suite={"defines": ["FPV_ON"], "set_aside": ["Drains_A"]})
    result = gate(config, tmp_path / "out")
    assert set(result["stages"]["soundness"]["assertions"]) == {"Hold_A", "Load_A", "Done_A"}
    read = result["suite"]
    assert (read["assertions_written"], read["assertions_checked"]) == (4, 3)
    [aside] = read["set_aside"]
    assert (aside["name"], aside["file"], aside["line"]) == ("Drains_A", "slot_fpv.sv", 6)
    assert "strong" in aside["reason"]
    text = (tmp_path / "out" / "REPORT.md").read_text()
    assert "Drains_A" in text
    # A message names the line of the macro in the file as the author wrote it.
    evidence = interop.Evidence.read(tmp_path / "out" / "attestation.json", config)
    assert (evidence.place("Load_A").file, evidence.place("Load_A").line) == ("slot_fpv.sv", 5)


@pytest.mark.eda
def test_a_statement_that_cannot_be_checked_stops_the_gate_unless_it_is_named(tmp_path, capsys):
    assert main(["check", "--config", str(write(tmp_path)), "--out", str(tmp_path / "out")]) == 2
    assert "Drains_A" in capsys.readouterr().err


@pytest.mark.eda
def test_a_name_to_set_aside_must_exist(tmp_path, capsys):
    config = write(tmp_path, suite={"set_aside": ["Drains_A", "No_Such_A"]})
    assert main(["check", "--config", str(config), "--out", str(tmp_path / "out")]) == 2
    assert "No_Such_A" in capsys.readouterr().err


@pytest.mark.eda
@pytest.mark.parametrize("sva", [True, False], ids=["with a checker", "nothing but the RTL"])
def test_assertions_inside_the_rtl_can_be_graded(tmp_path, sva):
    """They kill faults like those of a checker. A generate block that is off holds none."""
    suite = {"inline": True, **({"set_aside": ["Drains_A"]} if sva else {})}
    result = gate(write(tmp_path, INLINE, suite, sva), tmp_path / "out")
    checked = set(result["stages"]["soundness"]["assertions"])
    assert checked == {"Ready_A", "Idle_A", *(["Hold_A", "Load_A"] if sva else [])}
    inline = result["suite"]["inline"]
    assert inline == {"assertions": {"slot.sv": 2}, "not_in_this_configuration": ["Other_A"]}
    killers = {
        name
        for split in ("tuning", "held_out")
        for m in result["stages"]["mutation"][split]["mutants"]
        for name in m["killed_by"]
    }
    assert "Ready_A" in killers


@pytest.mark.eda
def test_assertions_that_change_the_circuit_are_refused(tmp_path, capsys):
    """The macro switches on code that is not only for the assertions."""
    design = INLINE.replace(
        "  assign in_ready = !out_valid;",
        """\
`include "asserts.svh"
`ifdef VERILATOR_IS_OFF
  assign in_ready = 1'b0;
`else
  assign in_ready = !out_valid;
`endif""",
    )
    suite = {"inline": True, "set_aside": ["Drains_A"], "defines": ["VERILATOR_IS_OFF"]}
    assert main(["check", "--config", str(write(tmp_path, design, suite)), "--out",
                 str(tmp_path / "out")]) == 2  # fmt: skip
    assert "same circuit" in capsys.readouterr().err


@pytest.mark.eda
def test_a_cover_that_is_known_to_be_out_of_reach(project, tmp_path):
    body = f"""
  a_ready: assert property ({AT} in_ready == !out_valid);
  a_never: assert property ({AT} out_valid && in_ready |-> out_data == 0);
"""
    result = gate(project(body, mutation=LOW), tmp_path / "strict", 1)
    assert "non_vacuity" in result["failed_stages"]
    known = {"known_unreached": ["lemma_trigger_a_never"]}
    result = gate(project(body, formal=known, mutation=LOW), tmp_path / "named")
    assert result["stages"]["non_vacuity"]["status"] == "PASS"
    wrong = {"known_unreached": ["lemma_trigger_a_never", "lemma_trigger_a_ready"]}
    path = project(body.replace("in_ready == !out_valid", "in_valid |-> in_ready == !out_valid"),
                   formal=wrong, mutation=LOW)  # fmt: skip
    result = gate(path, tmp_path / "wrong", 1)
    assert "lemma_trigger_a_ready" in str(result["stages"]["non_vacuity"]["reasons"])
