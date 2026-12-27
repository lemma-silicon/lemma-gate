"""lemma-gate init: from files to a config that runs, or an error that says what to add."""

import json
import re

import pytest
import yaml
from conftest import GOOD, PORTS, RTL, checker

from lemma_gate import cli, onboard, tools
from lemma_gate.config import load

OLD = """\
module fifo_ctrl (clk, reset, push, pop, count, full);
  parameter W = 3;
  input clk, reset, push, pop;
  output reg [W-1:0] count;
  output full;
  assign full = count == 3'd4;
  always @(posedge clk)
    if (reset) count <= 0;
    else if (push && !full && !pop) count <= count + 1;
endmodule
"""
BENCH = "module tb; slot dut (); initial #9 $finish; endmodule\n"


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """Write files, and give the function that finds what is in them."""
    monkeypatch.setattr(tools.shutil, "which", lambda _: None)  # no tool is needed to look

    def make(files: dict[str, str], *args, **more):
        for name, text in files.items():
            path = tmp_path / "p" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return onboard.discover([tmp_path / "p"], *args, **more)

    make.root = tmp_path / "p"
    return make


def names(paths) -> list[str]:
    return [p.name for p in paths]


def test_a_bound_checker_names_the_top(tree):
    found = tree({"rtl/slot.sv": RTL, "sva/chk.sv": checker(GOOD), "tb/tb.sv": BENCH})
    assert (found.top, found.clock) == ("slot", "clk")
    assert (found.reset.signal, found.reset.active) == ("rst_n", "low")
    assert names(found.rtl) == ["slot.sv"] and names(found.sva) == ["chk.sv"]
    assert not found.starter and not found.binding and not found.problems
    assert any("left out: tb.sv" in n for n in found.notes)


def test_without_assertions_a_starter_is_written_that_says_what_it_is(tree):
    found = tree({"slot.sv": RTL, "tb.sv": BENCH})
    assert found.top == "slot" and not found.sva
    assert "a_placeholder is always true" in found.starter
    assert all(f".{p}({p})" in found.starter for p in PORTS)
    assert "input logic [3:0] in_data" in found.starter


def test_a_checker_without_bind_is_connected_by_name(tree):
    found = tree({"slot.sv": RTL, "chk.sv": checker(GOOD, bind=False)})
    assert found.top == "slot" and names(found.sva) == ["chk.sv"]
    assert re.search(r"bind slot slot_sva u_slot_sva \(\s+\.clk\(clk\)", found.binding)


def test_verilog_1995_ports_and_a_synchronous_reset(tree):
    found = tree({"fifo.v": OLD})
    assert (found.top, found.reset.signal, found.reset.active) == ("fifo_ctrl", "reset", "high")
    assert "input logic [W-1:0] count" in found.starter and "parameter W = 3" in found.starter
    assert any("Verilog-1995" in n for n in found.notes)


def test_the_files_are_in_the_order_that_the_tools_need(tree):
    found = tree({
        "a_top.sv": "module top import p::*; (input clk, input t a, output t b);\n"
                    "  sub u (.clk, .a, .b);\nendmodule\n",
        "m_sub.sv": "module sub import p::*; (input clk, input t a, output t b);\n"
                    "  always_ff @(posedge clk) b <= a;\nendmodule\n",
        "z_pkg.sv": "package p; import q::*; typedef logic [N-1:0] t; endpackage\n",
        "zz_pkg.sv": "package q; parameter int N = 4; endpackage\n",
        "unused.sv": "module spare (input clk); endmodule\n",
        "defs.svh": "`define X 1\n",
    }, "top")  # fmt: skip
    assert names(found.rtl) == ["zz_pkg.sv", "z_pkg.sv", "m_sub.sv", "a_top.sv"]
    assert names(found.headers) == ["defs.svh"]
    assert any("unused.sv" in n for n in found.notes)


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"a.sv": RTL, "b.sv": RTL.replace("slot", "slab")}, r"2 top modules: slab, slot; .*--top"),
        ({"a.sv": RTL, "b.sv": RTL}, "declared twice"),
        ({"a.sv": "module m (input a, output b); assign b = a; endmodule"}, "--clock"),
        ({"a.sv": RTL + checker(GOOD)}, "a file of their own"),
        ({"a.txt": "x"}, "no file declares a module"),
    ],
)
def test_what_cannot_be_decided_names_the_option(tree, files, message):
    with pytest.raises(onboard.OnboardError, match=message):
        tree(files)


def test_options_win_over_what_is_found(tree):
    files = {"a.sv": RTL, "b.sv": RTL.replace("slot", "slab")}
    found = tree(files, "slab", reset="out_ready:high", clock="in_valid")
    assert (found.top, found.clock) == ("slab", "in_valid")
    assert (found.reset.signal, found.reset.active) == ("out_ready", "high")
    with pytest.raises(onboard.OnboardError, match="--reset takes a port"):
        tree(files, "slab", reset="nothing")


def test_a_second_clock_and_assertions_in_the_rtl_are_mentioned(tree):
    text = RTL.replace("input  logic       in_valid", "input logic clk_b, input logic in_valid")
    text = text.replace("endmodule", "always_ff @(posedge clk_b) q <= in_data;\n"
                        "assert property (@(posedge clk) 1);\nendmodule")  # fmt: skip
    found = tree({"slot.sv": text})
    assert found.more_clocks == ["clk_b"]
    assert any("2 clocks" in n and "multiclock: true" in n for n in found.notes)
    assert any("inside the RTL" in n for n in found.notes)


@pytest.mark.parametrize("clocks", [(), ("clk_b",)])
def test_the_config_of_a_large_design_can_be_read_with_any_number_of_clocks(tmp_path, clocks):
    """Slicing is for one clock. A config with both is refused, so init must not write it."""
    from lemma_gate.config import Config, Reset

    for name in ("a.sv", "a_sva.sv"):
        (tmp_path / name).write_text("")
    config = Config(path=tmp_path / "lemma.yaml", top="a", clock="clk", reset=Reset("rst_n", "low"),
                    rtl=(tmp_path / "a.sv",), sva=(tmp_path / "a_sva.sv",),
                    multiclock=bool(clocks), more_clocks=clocks)  # fmt: skip
    config.path.write_text(onboard.render(config, cells=onboard.LARGE))
    assert load(config.path).mutation.cone_slicing == (not clocks)


@pytest.mark.eda
def test_init_does_not_warn_of_what_the_gate_can_read(tmp_path):
    """Verilator does not know $global_clock. The gate gives it a copy that it can read."""
    from test_multiclock import BODY, CROSS, PORTS

    body = BODY + "  m_start: assume property (@($global_clock) rst_a_n |-> rst_b_n);\n"
    links = ", ".join(f".{p.strip()}({p.strip()})" for p in PORTS.split(","))
    (tmp_path / "sync_level.sv").write_text(CROSS)
    (tmp_path / "sva.sv").write_text(
        f"module sync_level_sva (input logic {PORTS});\n{body}\nendmodule\n"
        f"bind sync_level sync_level_sva u_sva ({links});\n"
    )
    words = ["init", str(tmp_path / "sync_level.sv"), "--sva", str(tmp_path / "sva.sv")]
    assert cli.main([*words, "--out", str(tmp_path / "lemma.yaml")]) == 0


def test_an_operator_that_the_engine_cannot_check_is_said_now(tree):
    bad = checker("a_x: assert property (@(posedge clk) in_valid |-> s_eventually out_valid);")
    found = tree({"slot.sv": RTL, "chk.sv": bad})
    assert len(found.problems) == 1 and "chk.sv" in found.problems[0]


def test_a_file_that_is_not_utf8_is_named_in_the_error(tree):
    tree.root.mkdir()
    (tree.root / "slot.sv").write_bytes(b"// r\xe9sum\xe9\n" + RTL.encode())
    with pytest.raises(onboard.OnboardError, match=r"no file declares.*slot\.sv .* not UTF-8"):
        tree({})


def test_a_byte_order_mark_and_windows_lines_change_nothing(tree):
    tree.root.mkdir()
    (tree.root / "slot.sv").write_bytes(("\ufeff" + RTL.replace("\n", "\r\n")).encode())
    found = tree({"chk.sv": checker(GOOD)})
    assert (found.top, found.clock, found.problems) == ("slot", "clk", [])


def test_a_label_that_is_used_twice_is_said(tree):
    second = checker(GOOD).replace("slot_sva", "slot_more")
    found = tree({"slot.sv": RTL, "one.sv": checker(GOOD), "two.sv": second})
    assert not found.problems
    assert any("is used more than once; the one at two.sv:" in n for n in found.notes)


def test_nothing_that_exists_is_replaced(tree, capsys):
    tree({"slot.sv": RTL, "chk.sv": checker(GOOD), "lemma.yaml": "mine"})
    words = ["init", str(tree.root), "--out", str(tree.root / "lemma.yaml")]
    assert cli.main(words) == 2 and "--force" in capsys.readouterr().err
    assert (tree.root / "lemma.yaml").read_text() == "mine"
    assert cli.main([*words, "--force"]) == 0
    config = load(tree.root / "lemma.yaml")
    assert (config.top, len(config.mutation.fault_classes)) == ("slot", 12)
    assert "not on PATH" in capsys.readouterr().out


@pytest.mark.eda
@pytest.mark.parametrize("suite", [checker(GOOD), ""])
def test_the_config_that_is_written_runs(tmp_path, monkeypatch, suite):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "slot.sv").write_text(RTL)
    if suite:
        (tmp_path / "chk.sv").write_text(suite)
    assert cli.main(["init", "."]) == 0
    text = (tmp_path / "lemma.yaml").read_text()
    settings = yaml.safe_load(text)
    assert settings["frontend"] == "slang" and settings["lint"]["waive"] == []
    (tmp_path / "lemma.yaml").write_text(text.replace("max_mutants: 60", "max_mutants: 12"))
    # The suite is graded either way. The starter notices nothing, and the gate says so.
    assert cli.main(["check", "--jobs", "2"]) in (0, 1)
    mutation = json.loads((tmp_path / "lemma-out/attestation.json").read_text())["stages"][
        "mutation"
    ]
    killed = mutation["tuning"]["killed"] + mutation["held_out"]["killed"]
    assert killed > 6 if suite else killed == 0


@pytest.mark.eda
def test_simulation_code_is_switched_off_if_the_front_end_needs_it(tmp_path, capsys):
    text = RTL.replace("endmodule", "`ifndef SYNTHESIS\n  import missing::*;\n`endif\nendmodule")
    (tmp_path / "slot.sv").write_text(text)
    (tmp_path / "chk.sv").write_text(checker(GOOD))
    out = tmp_path / "lemma.yaml"
    assert cli.main(["init", str(tmp_path), "--out", str(out)]) == 0
    assert load(out).defines == {"SYNTHESIS": ""}
