"""Stage 0: ports, parameters, clocks and resets as slang elaborates them, and delays from them."""

import json
import re
import shutil
from pathlib import Path

import pytest
from conftest import AT, GOOD, PORTS, RTL, checker

from lemma_gate import cli, formal, onboard, pipeline, ports, switch
from lemma_gate.config import ConfigError, load
from lemma_gate.constants import Constant, Differs, NoValue, evaluate, number
from lemma_gate.lexer import tokenize
from lemma_gate.lowering import UnsupportedSVA, resolved
from lemma_gate.tools import read_slang, run

ROOT = Path(__file__).resolve().parents[1]
DESIGNS = [
    *sorted(ROOT.glob("benchmarks/*/lemma.yaml")),
    ROOT / "examples/axi_lite_handshake/lemma.yaml",
]

# No name here says what the signal is. The reset is inverted on its way into one flip-flop, and
# goes there through a net. ``wipe`` clears a register on the clock and is no reset of the block.
ODD = """\
package kinds;
  typedef enum logic [2:0] {IDLE, BUSY} state_e;
  typedef struct packed { logic valid; state_e state; logic [1:0][3:0] data; } word_t;
endpackage
module cell_a #(parameter int DEPTH = 1) (input logic tick, input logic zap, input logic d,
                                          output logic q);
  localparam int TWICE = DEPTH * 2;
  always_ff @(posedge tick or posedge zap)
    if (zap) q <= '0;
    else q <= d;
endmodule
module odd import kinds::*; #(
    parameter int WIDTH = 5,
    parameter bit FAST = 1'b0,
    parameter type data_t = logic [WIDTH-1:0]
) (
    input  logic beat,
    input  logic calm,  // active low
    input  logic wipe,
    input  word_t word,
    input  data_t [1:0] pair,
    input  logic signed [3:0] level,
    input  logic [7:0] table_i [4],
    output logic [WIDTH-1:0] sum,
    output logic q
);
  localparam bit WIDE = WIDTH > 4;
  wire loud = ~calm;
  cell_a #(.DEPTH(2)) u_a (.tick(beat), .zap(loud), .d(word.valid), .q(q));
  if (FAST) begin : g_fast
    assign sum = pair[0];
  end else begin : g_slow
    always_ff @(posedge beat)
      if (wipe) sum <= '0;
      else sum <= sum + pair[1] + WIDTH'(level) + WIDTH'(table_i[0]);
  end
endmodule
"""


def elaborated(tmp_path: Path, text: str, top: str, *arguments: str) -> switch.Switch:
    (tmp_path / "d.sv").write_text(text)
    return switch.read(top, ["d.sv"], tmp_path, (), arguments)


# ------------------------------------------------------------------------ The design


@pytest.mark.eda
def test_what_a_design_is_does_not_depend_on_its_names(tmp_path):
    seen = elaborated(tmp_path, ODD, "odd")
    widths = {p["name"]: (p["direction"], p["width"], p["signed"]) for p in seen.ports}
    assert widths == {
        "beat": ("input", 1, False), "calm": ("input", 1, False), "wipe": ("input", 1, False),
        "word": ("input", 12, False), "pair": ("input", 10, False), "level": ("input", 4, True),
        "table_i": ("input", 8, False), "sum": ("output", 5, False), "q": ("output", 1, False),
    }  # fmt: skip
    assert seen.port("word")["fields"] == [
        {"name": "valid", "width": 1}, {"name": "state", "width": 3}, {"name": "data", "width": 8},
    ]  # fmt: skip
    assert seen.port("table_i")["unpacked"]
    assert [(c["signal"], c["edge"], c["blocks"]) for c in seen.clocks] == [("beat", "posedge", 2)]
    kinds = [(r["signal"], r["active"], r["kind"]) for r in seen.resets]
    assert kinds == [("calm", "low", "asynchronous"), ("wipe", "high", "synchronous")]
    assert {p["name"]: p["value"] for p in seen.parameters} == {"WIDTH": 5, "FAST": 0, "WIDE": 1}
    assert seen.flags == {"FAST": False, "WIDE": True}
    assert [b["name"] for b in seen.built] == ["g_slow"]


@pytest.mark.eda
def test_the_parameters_of_the_config_decide(tmp_path):
    seen = elaborated(tmp_path, ODD, "odd", "-G", "FAST=1", "-G", "WIDTH=3")
    assert seen.flags == {"FAST": True, "WIDE": False}
    assert (seen.port("sum")["width"], seen.port("pair")["width"]) == (3, 6)
    assert [b["name"] for b in seen.built] == ["g_fast"]
    assert [r["signal"] for r in seen.resets] == ["calm"]


@pytest.mark.eda
def test_every_decision_points_at_its_line(tmp_path):
    seen = elaborated(tmp_path, ODD, "odd")
    lines = ODD.splitlines()
    rows = {(d["rule_id"], d["subject"]): d for d in seen.dispatch}
    assert {rule for rule, _ in rows} == {"S0-CLOCK", "S0-RESET", "S0-FLAG", "S0-GENERATE"}
    for row in seen.dispatch:
        assert row["because"]
        for pointer in row["because"]:
            assert set(pointer) == {"file", "line", "ast_kind"} and pointer["file"] == "d.sv"
            assert 0 < pointer["line"] <= len(lines) and pointer["ast_kind"]

    def line(rule: str, subject: str) -> str:
        return lines[rows[rule, subject]["because"][0]["line"] - 1]

    assert "always_ff @(posedge tick or posedge zap)" in line("S0-RESET", "calm")
    assert "if (wipe)" in line("S0-RESET", "wipe")
    assert "parameter bit FAST" in line("S0-FLAG", "FAST")
    assert "g_slow" in line("S0-GENERATE", "g_slow")


@pytest.mark.eda
@pytest.mark.parametrize("path", DESIGNS, ids=lambda p: p.parent.name)
def test_the_ports_are_those_of_the_engine(path, tmp_path):
    """Two front ends, slang and yosys-slang, must see one interface."""
    try:
        config = load(path)
    except ConfigError:
        pytest.skip("the sources of this benchmark are not downloaded")
    workspace = formal.Workspace(config, tmp_path / "w")
    seen = workspace.switch
    assert seen, workspace.no_switch
    words = [*read_slang(), "--top", config.top, *ports.arguments(config), *workspace._rtl]
    script = f"{' '.join(words)}; proc; write_json {tmp_path}/design.json"
    code, output = run(["yosys", "-q", "-p", script], workspace.path / "src", 300)
    assert code == 0, output[-500:]
    made = json.loads((tmp_path / "design.json").read_text())["modules"][config.top]["ports"]
    assert {p["name"]: (p["direction"], p["width"]) for p in seen.ports} == {
        name: (port["direction"], len(port["bits"])) for name, port in made.items()
    }
    assert config.clock in [c["signal"] for c in seen.clocks]
    assert seen.against((r.signal, r.active) for r in config.resets) == []


@pytest.mark.eda
def test_an_error_in_the_design_gives_no_switch(tmp_path):
    with pytest.raises(switch.NoSwitch, match=r"d\.sv:\d+: .*nowhere"):
        elaborated(tmp_path, RTL.replace("= !out_valid", "= nowhere"), "slot")


def test_without_slang_there_is_no_guess(tmp_path, monkeypatch):
    monkeypatch.setattr(switch.shutil, "which", lambda _: None)
    with pytest.raises(switch.NoSwitch, match="not installed"):
        elaborated(tmp_path, RTL, "slot")


# ------------------------------------------------------------------- The constants

NAMES = {
    "N": Constant(3), "ONE": Constant(1, 2, False), "TOP": Constant(3, 2, False),
    "p::K": Constant(4, 32, False), "NEG": Constant(-1), "TWO": Constant(None, others=("1", "2")),
}  # fmt: skip


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("N", 3), ("N + 1", 4), ("(N - 1) * 2", 4), ("p::K / 2", 2), ("$clog2(N)", 2),
        ("$clog2(1)", 0), ("$clog2(8)", 3), ("$clog2(9)", 4), ("N > 2 ? 5 : 6", 5), ("1 << N", 8),
        ("2 ** N % 5", 3), ("int'(TOP) + 1", 4), ("8'h0f & 3", 3), ("!N", 0), ("N == 3 && 1", 1),
        ("10 - 3 - 2", 5), ("16 / 4 / 2", 2), ("1 + 2 * 3", 7),
    ],
)  # fmt: skip
def test_constant_expressions_are_worked_out(text, value):
    assert evaluate(tokenize(text), NAMES) == value


@pytest.mark.parametrize(
    "text",
    ["TOP + ONE", "N - 4", "NEG", "MISSING", "N / 0", "4'bx1", "N +", "$bits(N)", "1 << 40", "N N"],
)
def test_what_is_not_certain_has_no_value(text):
    """TOP + ONE is 0 in SystemVerilog, since both have two bits. Nothing here says 4."""
    with pytest.raises(NoValue):
        evaluate(tokenize(text), NAMES)


def test_a_name_with_two_values_says_so():
    with pytest.raises(Differs, match="TWO is 1 and 2"):
        evaluate(tokenize("TWO + 1"), NAMES)
    assert number("32'd3") == Constant(3, 32, False) and number("1'bx") is None


# ------------------------------------------------------------------ Delays in a suite


def suite(body: str, parameters: str, more: str = "", given: str = "#(.LAT(1))") -> str:
    text = checker(body).replace("module slot_sva", f"module slot_sva {parameters}")
    return text.replace("bind slot slot_sva", f"bind slot slot_sva {given}") + more


LATENCY = "#(parameter int LAT = 4, parameter int LAST = LAT + 1)"
LOADS = f"a_late: assert property ({AT} in_valid && in_ready |-> ##LAT out_valid);"


def in_file(project, text: str, **sections):
    path = project(**sections)
    (path.parent / "slot_sva.sv").write_text(text)
    return load(path)


@pytest.mark.eda
def test_a_parameter_in_a_delay_has_the_value_of_the_instance(project, tmp_path):
    config = in_file(project, suite(f"{LOADS}\n{GOOD}", LATENCY))
    workspace = formal.Workspace(config, tmp_path / "w")
    assert "|-> ##1 out_valid" in workspace.sva["slot_sva.sv"]
    assert workspace.sva["slot_sva.sv"].count("\n") == suite(f"{LOADS}\n{GOOD}", LATENCY).count(
        "\n"
    )
    record = pipeline.run_check(config, tmp_path / "out", 2)
    assert record["stages"]["soundness"]["status"] == "PASS"
    assert "a_late" in record["stages"]["soundness"]["assertions"]
    [checked] = record["stage0"]["checkers"]
    assert checked["parameters"] == {"LAT": 1, "LAST": 2} and checked["module"] == "slot_sva"
    assert record["tools"]["slang"].startswith("slang version")
    text = (tmp_path / "out/REPORT.md").read_text()
    assert "Stage 0: the design after elaboration" in text and "checked with LAST = 2" in text


@pytest.mark.eda
def test_the_wrong_latency_is_still_found(project, tmp_path):
    config = in_file(project, suite(LOADS, LATENCY, given="#(.LAT(0))"))
    found = formal.check_golden(formal.Workspace(config, tmp_path / "w"), 2)["soundness"]
    assert found["status"] == "FAIL" and found["failures"][0]["assertion"] == "a_late"


@pytest.mark.eda
def test_two_instances_with_two_latencies_are_refused_by_name(project, tmp_path):
    more = "bind slot slot_sva #(.LAT(2)) u_second (.*);\n"
    config = in_file(project, suite(LOADS, LATENCY, more))
    with pytest.raises(UnsupportedSVA, match="LAT is 1 in u_slot_sva and 2 in u_second"):
        formal.Workspace(config, tmp_path / "w")
    # The same value in both is no conflict.
    config = in_file(project, suite(LOADS, LATENCY, more.replace("(2)", "(1)")))
    assert "##1 out_valid" in formal.Workspace(config, tmp_path / "w").sva["slot_sva.sv"]


@pytest.mark.eda
def test_a_statement_that_is_set_aside_needs_no_value(project, tmp_path):
    more = "bind slot slot_sva #(.LAT(2)) u_second (.*);\n"
    aside = {"suite": {"set_aside": ["a_late"]}}
    config = in_file(project, suite(f"{LOADS}\n{GOOD}", LATENCY, more), **aside)
    workspace = formal.Workspace(config, tmp_path / "w")
    assert [a.name for a in workspace.lowered["slot_sva.sv"].aside] == ["a_late"]


def test_slang_is_asked_only_if_a_delay_needs_it():
    def never():
        raise AssertionError("nothing here needs a value")

    text = f"module m; {GOOD} a: assert property ({AT} x |-> ##[1:3] $past(y, 2)); endmodule"
    assert resolved(text, "m.sv", never) is text
    needed = "module m; a: assert property (@(posedge c) x |-> ##N y); endmodule"
    assert resolved(needed, "m.sv", lambda: None) is needed
    assert "##2 y" in resolved(needed, "m.sv", lambda: {"m": {"N": Constant(2)}})
    with pytest.raises(UnsupportedSVA, match=r"'a' has the delay or depth 'N'.*N is no constant"):
        resolved(needed, "m.sv", lambda: {"other": {"N": Constant(2)}})


@pytest.mark.eda
def test_the_method_of_the_older_releases_reads_the_text_only(project, tmp_path):
    config = in_file(project, suite(LOADS, LATENCY), mutation={"method": "bounded"})
    with pytest.raises(UnsupportedSVA, match="not a plain number"):
        formal.Workspace(config, tmp_path / "w")


# --------------------------------------------------------------- The gate and init


@pytest.mark.eda
def test_a_reset_with_the_wrong_level_stops_the_gate(project, tmp_path, capsys):
    path = project(reset={"signal": "rst_n", "active": "high"})
    assert cli.main(["check", "--config", str(path), "--out", str(tmp_path / "out")]) == 2
    said = capsys.readouterr().err
    assert "rst_n is active low in the design (slot.sv:12)" in said and "active high" in said


@pytest.mark.eda
def test_init_takes_clock_and_reset_from_the_elaborated_design(tmp_path):
    (tmp_path / "odd.sv").write_text(ODD)
    found = onboard.discover([tmp_path / "odd.sv"], "odd")
    assert (found.clock, found.more_clocks) == ("beat", [])
    assert (found.reset.signal, found.reset.active) == ("calm", "low")
    [note] = [n for n in found.notes if n.startswith("elaborated with slang")]
    assert "calm is a reset, asynchronous and active low" in note
    assert re.search(r"odd\.sv:\d+", note) and "switched off by a parameter: FAST" in note
    assert "WIDTH = 5, FAST = 0" in found.starter


@pytest.mark.eda
def test_init_says_when_it_could_only_read_the_text(tmp_path, monkeypatch):
    (tmp_path / "slot.sv").write_text(RTL)
    real = shutil.which
    monkeypatch.setattr(
        switch.shutil, "which", lambda n, **k: None if n == "slang" else real(n, **k)
    )
    found = onboard.discover([tmp_path / "slot.sv"])
    assert (found.clock, found.reset.signal, found.reset.active) == ("clk", "rst_n", "low")
    assert any("read from the text" in n and "slang is not installed" in n for n in found.notes)


def test_the_port_list_for_the_agent_has_no_comments():
    text = RTL.replace("input  logic       rst_n,", "input logic rst_n,  // clears the lock\n")
    assert ports.canonical(text, "slot") == ports.canonical(RTL, "slot")
    assert "clears" not in ports.canonical(text, "slot")
    assert all(re.search(rf"\b{p}\b", ports.canonical(RTL, "slot")) for p in PORTS)
