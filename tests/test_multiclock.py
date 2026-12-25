"""Designs with two clocks: ``multiclock: true``."""

import json

import pytest
import yaml

from lemma_gate import html_report, mutate
from lemma_gate.cli import main
from lemma_gate.config import ConfigError, load
from lemma_gate.executive import render as executive
from lemma_gate.lowering import lower
from lemma_gate.tools import run_sby

# A level that crosses to another clock through two flip-flops. No assertion looks at busy_b.
CROSS = """\
module sync_level (
    input  logic       clk_a,
    input  logic       rst_a_n,
    input  logic       clk_b,
    input  logic       rst_b_n,
    input  logic       level_a,
    input  logic       en_a,
    output logic       level_b,
    output logic       held_a,
    output logic       busy_b
);
  logic meta;
  always_ff @(posedge clk_a or negedge rst_a_n) begin
    if (!rst_a_n) held_a <= 1'b0;
    else held_a <= level_a && en_a;
  end
  always_ff @(posedge clk_b or negedge rst_b_n) begin
    if (!rst_b_n) {level_b, meta} <= 2'b00;
    else {level_b, meta} <= {meta, held_a};
  end
  assign busy_b = meta || level_b;
endmodule
"""
PORTS = "clk_a, rst_a_n, clk_b, rst_b_n, level_a, en_a, level_b, held_a, busy_b"
BODY = """
  logic never_high = 1'b1;
  always @(posedge clk_a) if (level_a) never_high <= 1'b0;
  a_hold: assert property (@(posedge clk_a) disable iff (!rst_a_n) level_a && en_a |=> held_a);
  a_quiet: assert property (@(posedge clk_b) disable iff (!rst_b_n) never_high |-> !level_b);
  a_reset: assert property (@(posedge clk_b) !rst_b_n |-> !level_b);
  c_cross: cover property (@(posedge clk_b) level_b);
"""


@pytest.fixture
def crossing(tmp_path):
    def make(design: str = CROSS, body: str = BODY, **sections):
        links = ", ".join(f".{p.strip()}({p.strip()})" for p in PORTS.split(","))
        (tmp_path / "sync_level.sv").write_text(design)
        (tmp_path / "sync_level_sva.sv").write_text(
            f"module sync_level_sva (input logic {PORTS});\n{body}\nendmodule\n"
            f"bind sync_level sync_level_sva u_sva ({links});\n"
        )
        config = {
            "version": 1, "top": "sync_level", "multiclock": True,
            "clock": "clk_a", "more_clocks": ["clk_b"],
            "reset": {"signal": "rst_a_n", "active": "low"},
            "more_resets": [{"signal": "rst_b_n", "active": "low"}],
            "rtl": ["sync_level.sv"], "sva": ["sync_level_sva.sv"], "formal": {"depth": 14},
            "mutation": {"seed": 1, "fault_classes": ["operator", "temporal"],
                         "tuning_threshold": 0.1, "held_out_threshold": 0.1},
        } | sections  # fmt: skip
        path = tmp_path / "lemma.yaml"
        path.write_text(yaml.safe_dump(config))
        return path

    return make


def test_a_config_with_two_clocks_names_each_of_them(crossing):
    config = load(crossing())
    assert config.multiclock and config.clocks == ("clk_a", "clk_b")
    assert [r.signal for r in config.resets] == ["rst_a_n", "rst_b_n"]


def test_two_clocks_without_the_setting_are_an_error(crossing):
    with pytest.raises(ConfigError, match="multiclock"):
        load(crossing(multiclock=False))


def test_a_late_output_stays_on_its_own_clock():
    """held_a is on clk_a and level_b on clk_b. A register on the other clock is no such fault."""
    plain = CROSS.replace("{level_b, meta} <= {meta, held_a}",
                          "begin level_b <= meta; meta <= held_a; end")  # fmt: skip
    made = mutate.generate(plain, "sync_level.sv", ("temporal",), multiclock=True)
    late = {m.original: m.apply(plain) for m in made if m.category == "late"}
    assert set(late) == {"held_a", "level_b"}
    for name, clock in (("held_a", "clk_a"), ("level_b", "clk_b")):
        block = late[name][late[name].index(f"lemma_late_{name};") :]
        assert f"always_ff @(posedge {clock} or" in block


def test_an_output_without_a_clock_of_its_own_gets_no_late_fault():
    """busy_b is no register, and level_b is assigned in a concatenation. Both are skipped."""
    made = mutate.generate(CROSS, "sync_level.sv", ("temporal",), multiclock=True)
    assert {m.original for m in made} == {"held_a"}


def test_a_design_on_one_clock_keeps_the_faults_of_a_module_with_two_clock_ports():
    """OpenTitan's crossbar holds such a FIFO. Its recorded faults must not change."""
    made = mutate.generate(CROSS, "sync_level.sv", ("temporal",))
    late = {m.original: m.apply(CROSS) for m in made if m.category == "late"}
    assert set(late) == {"held_a", "level_b", "busy_b"}
    for name, text in late.items():
        block = text[text.index(f"lemma_late_{name};") :]
        assert "always_ff @(posedge clk_a or" in block


def test_one_clock_keeps_the_first_block_with_a_reset():
    from conftest import RTL

    late = [m for m in mutate.generate(RTL, "slot.sv", ("temporal",)) if m.category == "late"]
    assert {m.original for m in late} == {"in_ready", "out_valid", "out_data"}
    assert all("@(posedge clk or negedge rst_n)" in m.apply(RTL) for m in late)


# Each property next to a model of it that is written by hand. The model moves in every step. A bit
# of `run` is one attempt that is open, `off` ends all of them at any time, and `rise` is an edge
# of the clock, at which `a` and `b` have the values from just before it.
MODELS = {
    "a |=> b": ("run[0] && !b0", "{1'b0, a0}"),
    "a |-> ##2 b": ("run[1] && !b0", "{run[0], a0}"),
    "a |-> ##[1:2] b": ("run[1] && !b0", "{run[0] && !b0, a0}"),
    "a ##1 b |=> a": ("run[1] && !a0", "{run[0] && b0, a0}"),
    "a |-> b": ("a0 && !off0 && !b0", "2'b00"),
}


@pytest.mark.eda
@pytest.mark.parametrize("body", MODELS)
def test_a_reset_between_two_edges_ends_an_attempt(body, tmp_path):
    """The property fails in a run exactly if the model fails in it: both ways, for every run."""
    wrong, following = MODELS[body]
    for assumed, asserted in (("p", "m"), ("m", "p")):
        words = {"p": "assert", "m": "assert", assumed: "assume"}
        source = (
            "module two(input logic clk, off, a, b);\n"
            f"  p: assert property (@(posedge clk) disable iff (off) {body});\nendmodule\n"
        )
        lowered = lower(source, multiclock=True).text.partition(" lemma_trigger_p")[0]
        lowered = lowered.removesuffix("endmodule\n").replace("p: assert", f"p: {words['p']}")
        # Only the Verilog reader of Yosys knows the clock of the steps, so the model is apart.
        model = f"""
module both(input clk, off, a, b);
  two u(.clk(clk), .off(off), .a(a), .b(b));
  (* gclk *) wire step;
  reg c0 = 1'b1, off0 = 1'b1, a0 = 1'b0, b0 = 1'b0;
  reg [1:0] run = 2'b00;
  wire rise = clk && !c0;
  always @(posedge step) begin
    c0 <= clk; off0 <= off; a0 <= a; b0 <= b;
    run <= off ? 2'b00 : rise ? (off0 ? 2'b00 : {following}) : run;
  end
  always @* m: {words["m"]}(!(rise && !off0 && {wrong}));
endmodule
"""
        text = lowered + "\nendmodule\n"
        (tmp_path / "both.v").write_text(model)
        name = f"{asserted}_{len(body)}"
        (tmp_path / "two.sv").write_text(text)
        (tmp_path / f"{name}.sby").write_text(
            "[options]\nmode bmc\ndepth 14\nmulticlock on\n[engines]\nsmtbmc bitwuzla\n"
            "[script]\nplugin -i slang\nread_slang two.sv --top two\n"
            "read_verilog -formal both.v\nprep -top both\n[files]\ntwo.sv\nboth.v\n"
        )
        result = run_sby(name, tmp_path)
        assert result.status == "PASS", (assumed, result.message, text)


@pytest.mark.eda
def test_a_crossing_is_proven_and_its_faults_are_graded(crossing, tmp_path):
    out = tmp_path / "out"
    code = main(["check", "--config", str(crossing()), "--out", str(out), "--jobs", "2"])
    result = json.loads((out / "attestation.json").read_text())
    assert code == 0, result["failed_stages"]
    assert result["settings"]["multiclock"]
    assert result["stages"]["soundness"]["status"] == "PASS"
    rows = [m for s in ("tuning", "held_out") for m in result["stages"]["mutation"][s]["mutants"]]
    assert any(m["outcome"] == "killed" for m in rows)
    job = (out / "golden_bmc.sby").read_text()
    assert "multiclock on" in job
    # The waves of a survivor show both clocks, so an edge of either one can be read.
    witnesses = json.loads((out / "witnesses.json").read_text())
    assert witnesses["clocks"] == ["clk_a", "clk_b"] and witnesses["witnesses"]
    page = html_report.render(html_report.collect(out / "attestation.json"))
    assert "clk_b" in page
    assert executive(html_report.collect(out / "attestation.json")).count('class="sheet"') == 2


@pytest.mark.eda
def test_a_crossing_without_a_synchronizer_is_caught(crossing, tmp_path):
    """The data is compared on the other side in the same step: a real crossing error."""
    broken = CROSS.replace("else {level_b, meta} <= {meta, held_a};",
                           "else {level_b, meta} <= {held_a, held_a};")  # fmt: skip
    body = (
        BODY
        + """
  logic [1:0] rises = 2'd0;
  always @(posedge clk_b) if ((held_a || rises != 0) && rises != 2'd3) rises <= rises + 2'd1;
  a_two: assert property (@(posedge clk_b) disable iff (!rst_b_n) level_b |-> rises >= 2'd2);
"""
    )
    good = tmp_path / "good"
    assert main(["check", "--config", str(crossing(body=body)), "--out", str(good)]) == 0
    out = tmp_path / "out"
    assert main(["check", "--config", str(crossing(design=broken, body=body)), "--out",
                 str(out)]) == 1  # fmt: skip
    result = json.loads((out / "attestation.json").read_text())
    assert "soundness" in result["failed_stages"]
