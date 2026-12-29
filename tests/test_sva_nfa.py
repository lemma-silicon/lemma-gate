"""The automata of sva_nfa.py against three references.

1. **Verilator**, on the property as it is written, for each form that Verilator reads as IEEE 1800
   defines it.
2. **Verilator, on sequences without a range**, for a range on the left side. IEEE 1800 asks for the
   right side after every match, so ``a ##[1:2] b |-> c`` is the same as one assertion with ##1 and
   one with ##2. Verilator misses matches that overlap if the range is in one assertion.
3. **sva_reference.py**, which keeps every attempt apart, for all of them and also for the forms
   that Verilator does not read.

Each comparison with Verilator runs 50,000 cycles, half of them with inputs that change at the
clock edge and half with inputs that change between two edges.
"""

import re
import shutil
import subprocess
from itertools import product
from random import Random

import pytest
from sva_reference import verdicts

from lemma_gate import sva_nfa, switch
from lemma_gate.lexer import match_forward, tokenize
from lemma_gate.lowering import lower

CYCLES = 25_000  # for each way to drive the inputs, so 50,000 for each property
SHORT = 1_500  # for the reference in Python

# {name: (disable iff, left side, operator, right side)}
AS_WRITTEN = {
    # a range as the last delay of the right side, and fixed delays on both sides
    "d01": ("r", "a[0] ##1 b", "|->", "##[1:3] c"),
    "d02": ("r", "a[0] ##2 b", "|=>", "##[0:4] c && a[1]"),
    "d03": ("r || c", "a[1] ##1 !b", "|->", "b ##1 a[0] ##[1:2] c"),
    "d04": ("", "a[0] && b", "|->", "##[2:5] c"),
    "d05": ("r", "a == 3'd5 ##0 b", "|->", "##16 c"),
    "d06": ("r", "a[2] ##1 a[1] ##1 a[0]", "|=>", "b ##2 c"),
    "d07": ("r", "a[0]", "|->", "##[1:16] a == 3'd7 && b"),
    "d08": ("r", "a[0] ##3 b", "|->", "##3 c ##0 b"),
    # [*m]
    "t01": ("r", "b [*3]", "|->", "c"),
    "t02": ("r", "a[0]", "|->", "b [*2] ##1 c"),
    "t03": ("r", "a[0] ##1 b [*2] ##1 a[1]", "|=>", "c"),
    "t04": ("", "a[2]", "|=>", "(b || c) [*4]"),
    "t05": ("r || c", "a[0] [*2] ##2 b", "|->", "##1 a[1] [*2]"),
    "t06": ("r", "a != 3'd0 [*16]", "|->", "c"),
    # throughout
    "g01": ("r", "a[0]", "|->", "b throughout (##[1:3] c)"),
    "g02": ("r", "a[1]", "|=>", "(b || c) throughout (a[0] ##2 a[1])"),
    "g03": ("", "a[0] && b", "|->", "(a != 3'd2) throughout (##[1:4] c)"),
    "g04": ("r || c", "a[2]", "|->", "b throughout (##1 a[0] ##1 a[1])"),
    "g05": ("r", "a[0] ##1 b", "|->", "!r throughout (##[0:2] c)"),
    "g06": ("r", "a[0]", "|->", "b throughout (a[0] [*2])"),
    # intersect of sequences of one length
    "i01": ("r", "a[0]", "|->", "(##1 b) intersect (##1 c)"),
    "i02": ("r", "a[1]", "|=>", "(b ##1 c) intersect (a[0] ##1 a[2])"),
    "i03": ("r", "a[0]", "|->", "(##2 b) intersect (c ##1 a[1] ##1 a[0])"),
    "i04": ("", "a[2] && b", "|->", "(b ##2 c) intersect (##1 a[0] ##1 1'b1)"),
    "i05": ("r", "a[0] ##1 b", "|->", "(##3 c) intersect (a[1] ##1 b ##2 a[2])"),
    "i06": ("r || c", "b", "|=>", "(a[0] ##2 a[1]) intersect (##1 b ##1 1'b1)"),
    "g07": ("r", "a[0] ##2 a[1]", "|=>", "(b || a[2]) throughout (##[1:2] c)"),
    "g08": ("r", "b && c", "|->", "(a != 3'd7) throughout (##[2:6] a[0] && b)"),
    "t07": ("r", "(b || c) [*4]", "|=>", "a[0] || a[1]"),
    "t08": ("r", "a[0]", "|->", "##2 (b || c) [*3]"),
    "d09": ("r", "a[0] ##0 b ##1 c", "|->", "##0 a[1] ##1 b"),
    "d10": ("!b && c", "a[0]", "|=>", "a[1] ##[1:3] b"),
    "d11": ("r", "a[0]", "|->", "##16 (b || c) ##16 b"),
    "d12": ("r", "a[0] ##16 b", "|->", "##1 c"),
    # no implication: an attempt starts in every cycle
    "n01": ("r", "", "", "b ##[1:3] c || a[0]"),
    "n02": ("r", "", "", "(b | c | a[0]) ##2 a[1]"),
    "n03": ("r", "", "", "(b || c) throughout (##[1:4] a[1])"),
}
# A range on the left side. Verilator gets one assertion for each way to write it without one.
LEFT = {
    "l01": ("r", "a[0] ##[1:2] b", "|->", "c"),
    "l02": ("r", "a[0] ##[1:4] b && c", "|=>", "a[1]"),
    "l03": ("", "a[0] ##[0:3] b", "|->", "##[1:2] c"),
    "l04": ("r", "a[0] ##[1:2] b ##[1:2] a[1]", "|->", "c"),
    "l05": ("r || c", "a[1] ##[2:3] b", "|->", "##1 a[0]"),
    "l06": ("r", "b [*1:3] ##1 c", "|->", "a[0]"),
    "l07": ("r", "a[0] ##1 b [*2:4]", "|=>", "c"),
    "l08": ("r", "a[2] [*1:2] ##[1:3] b", "|->", "##[1:3] c"),
    "l10": ("", "a[0] ##[1:2] b", "|->", "c throughout (##[1:2] a[1])"),
    "l11": ("r", "a[0] ##[1:16] a == 3'd6", "|->", "b"),
    "l12": ("r || c", "a[0] [*1:2] ##1 b ##[0:2] a[1]", "|=>", "a[2] ##1 b"),
    "l13": ("r", "##[1:2] a[0]", "|->", "b || c"),
    "l14": ("r", "a[0] ##[1:3] b ##1 c [*1:2]", "|->", "##[0:1] a[1]"),
    "l17": ("r", "(a[0] || c) ##[2:4] b ##1 a[1]", "|=>", "b || c"),
    "l18": ("", "a[2] ##1 b [*1:3] ##[1:2] c", "|->", "##2 a[0]"),
    "l19": ("r", "a[0] [*2:4]", "|->", "b"),
    "l20": ("r || c", "a[0] ##[1:3] b ##[0:2] a[2]", "|->", "##1 b ##[1:2] a[1]"),
    "l16": ("r", "a == 3'd4 ##[3:6] b", "|=>", "##[0:3] c"),
}
# ``##[1:$]`` and ``[*1:$]`` on the left side. The reference for Verilator is a register that a
# person would write.
OPEN_LEFT = {
    "o01": ("r", "a == 3'd5 ##[1:$] b", "|->", "c"),
    "o02": ("r || c", "a[0] ##[2:$] b && a[1]", "|=>", "a[2]"),
    "o03": ("r", "a[0] ##1 b [*1:$] ##1 c", "|->", "a[1]"),
}
OPEN_LEFT_BY_HAND = {
    "o01": ("logic o01_q = 0; always @(posedge clk) o01_q <= !r && (o01_q || a == 3'd5);",
            "o01_q && b", "|->", "c"),
    "o02": ("logic [1:0] o02_q = 0; always @(posedge clk) "
            "o02_q <= r || c ? '0 : {o02_q[1] || o02_q[0], a[0]};",
            "(o02_q[1] || o02_q[0] && 1'b0) && b && a[1]", "|=>", "a[2]"),
    "o03": ("logic [1:0] o03_q = 0; always @(posedge clk) "
            "o03_q <= r ? '0 : {|o03_q && b, a[0]};",
            "o03_q[1] && c", "|->", "a[1]"),
}  # fmt: skip
# ``[*m:n]`` with something after it on the right side. Verilator 5.055 does not try every count
# there, see ``test_verilator_gives_up_a_repetition_too_early``.
REPEATED_RIGHT = {
    "t11": ("r", "a[0]", "|->", "b [*1:3] ##1 c"),
    "t12": ("r", "a[1] && c", "|=>", "b [*2:4] ##1 a[0]"),
    "t13": ("r || c", "a[0]", "|->", "##1 b [*1:2] ##2 a[2]"),
    "t14": ("r", "a[0]", "|->", "b [*1:$] ##1 c"),
    "t15": ("r", "a[0] && !c", "|=>", "b [*2:$] ##1 c"),
    "t16": ("", "a[2] && b", "|->", "(b || a[1]) [*1:$] ##1 c || a[0]"),
    "t17": ("r", "a[0]", "|->", "a != 3'd3 [*1:5] ##1 b"),
    "t18": ("r", "a[0] ##1 b", "|->", "(b || c) [*1:$] ##1 a[1]"),
    "t19": ("r", "a[0] ##[1:3] b", "|->", "b [*1:3] ##1 c"),
    "t20": ("r", "a[0] ##[1:2] b", "|->", "b [*1:$] ##1 c"),
}
COVERS = {
    "c01": ("r", "a[0] ##1 b [*2] ##1 c"),
    "c02": ("r", "a == 3'd1 ##2 b ##[0:2] c"),
    "c03": ("r", "a[2] && b ##[1:4] c"),
}
# What Verilator 5.055 does not read, or reads in another way than IEEE 1800, see
# docs/MULTI_CYCLE_SVA.md. These have the reference in Python only.
NOT_IN_VERILATOR = {
    "x00": ("r", "", "", "b || c || a[0] ##2 a[1]"),
    "x01": ("r", "a[0]", "|->", "##[1:2] b ##1 c"),
    "x02": ("r", "a[0]", "|->", "##[1:3] b ##[1:3] c"),
    "x03": ("r", "a[0] ##[1:2] b", "|=>", "a[1] ##[0:2] b ##2 c"),
    "x04": ("r", "a[1]", "|->", "(b [*1:3] ##1 c) intersect (##[1:4] a[0])"),
    "x05": ("r", "(a[0] ##1 b) [*2]", "|->", "c"),
    "x06": ("r", "a[2]", "|->", "(a[0] ##1 b) [*1:2] ##1 c"),
    "x07": ("r || c", "(a[0] ##[1:2] b) [*1:2]", "|=>", "a[1]"),
    "x08": ("r", "(b throughout (a[0] ##[1:3] c))", "|->", "a[1]"),
    "x09": ("r", "((a[0] ##[1:3] b) intersect (c [*1:4]))", "|->", "a[1]"),
    "x10": ("r", "a[0]", "|->", "b throughout (##[1:$] c)"),
    "x11": ("", "a[0]", "|->", "b ##[1:$] c"),
    "x12": ("r", "a[0]", "|->", "(a[0] ##1 b) [*1:$] ##1 c"),
    "x13": ("r", "", "", "(b || c) ##[1:2] (a[0] || b) ##[1:2] c"),
    "x14": ("r", "a[0]", "|->", "(b || c) throughout ((a[1] ##[1:2] a[0]) intersect (##[1:$] c))"),
}
PORTS = "(input logic clk, input logic r, input logic [2:0] a, input logic b, input logic c)"
BENCH = """
module tb;
  logic clk = 0, r = 1, b = 0, c = 0; logic [2:0] a = 0;
  int n = 0; int unsigned x; int mode;
  native u_native (.*); lowered u_lowered (.*);
  always #5 clk = ~clk;
  always @({edge} clk) begin
    x = $urandom; mode = (n / 500) % 4;
    r {set} x[7:0] % 23 == 0; a {set} x[10:8];
    b {set} mode == 0 ? x[11] : mode == 3 ? x[14:12] == 0 : x[14:12] != 0;
    c {set} mode == 2 ? x[17:15] != 0 : x[17:15] < 3;
  end
  always @(posedge clk) begin
    if (n < {short}) $display("row %0d %b %b %b %b", n, r, a, b, c);
    n <= n + 1; if (n == {cycles}) begin $display("cycles %0d", n); $finish; end
  end
endmodule
"""
EVERY = AS_WRITTEN | LEFT | OPEN_LEFT | REPEATED_RIGHT | NOT_IN_VERILATOR


def text(name: str, off: str, left: str, operator: str, right: str) -> str:
    iff = f"disable iff ({off}) " if off else ""
    return f"{name}: assert property (@(posedge clk) {iff}{left} {operator} {right});\n"


def without_ranges(left: str) -> list[str]:
    """Each sequence with one delay, or one count, in place of each range."""
    parts = re.split(r"(##\[\d+:\d+\]|\[\*\d+:\d+\])", left)
    ways = []
    for part in parts:
        if found := re.fullmatch(r"(##|\[\*)\[?(\d+):(\d+)\]", part):
            numbers = range(int(found[2]), int(found[3]) + 1)
            ways.append([f"##{k}" if found[1] == "##" else f"[*{k}]" for k in numbers])
        else:
            ways.append([part])
    return ["".join(way) for way in product(*ways)]


def natives() -> str:
    out = [text(name, *row) for name, row in AS_WRITTEN.items()]
    for name, (off, left, operator, right) in LEFT.items():
        out += [text(f"{name}_w{k}", off, way, operator, right)
                for k, way in enumerate(without_ranges(left))]  # fmt: skip
    for name, (registers, left, operator, right) in OPEN_LEFT_BY_HAND.items():
        out += [f"{registers}\n", text(name, OPEN_LEFT[name][0], left, operator, right)]
    for name, (off, body) in COVERS.items():
        out.append(f"{name}: cover property (@(posedge clk) disable iff ({off}) {body});\n")
    return "".join(out)


def written() -> str:
    out = [text(name, *row) for name, row in EVERY.items()]
    out += [f"{name}: cover property (@(posedge clk) disable iff ({off}) {body});\n"
            for name, (off, body) in COVERS.items()]  # fmt: skip
    return "".join(out)


def reporting(source: str, side: str) -> str:
    """Let every property say in which cycle it fails, and every cover when it is reached."""
    tokens, out, copied = tokenize(source), [], 0
    for i, token in enumerate(tokens):
        if token.text not in ("assert", "cover") or tokens[i + 1].text != "property":
            continue
        close = match_forward(tokens, i + 2)
        name = tokens[i - 2].text.split("_w")[0]
        out += [source[copied : tokens[close].end], " else " if token.text == "assert" else " "]
        out.append(f'$display("{side} {name} %0d", ($time - 5) / 10);')
        copied = tokens[close + 1].end
    return "".join([*out, source[copied:]])


@pytest.fixture(
    scope="module", params=[("posedge", "<="), ("negedge", "=")], ids=["edge", "between"]
)
def ran(request, tmp_path_factory):
    """(rows of the inputs, {side: {property: the cycles in which it failed}})."""
    if shutil.which("verilator") is None or shutil.which("c++") is None:
        pytest.skip("needs Verilator and a C++ compiler")
    folder, (edge, sets) = tmp_path_factory.mktemp("nfa"), request.param
    bench = BENCH.replace("{edge}", edge).replace("{set}", sets)
    bench = bench.replace("{cycles}", str(CYCLES)).replace("{short}", str(SHORT))
    sides = {"native": natives(), "lowered": lower(written()).text}
    source = [
        f"module {side} {PORTS};\n{reporting(t, side)}endmodule\n" for side, t in sides.items()
    ]
    (folder / "tb.sv").write_text("".join([*source, bench]))
    build = (
        "verilator --binary --assert --coverage-user -Wno-fatal -Wno-lint -O1 -j 2 --top-module tb"
    )
    made = subprocess.run([*build.split(), "tb.sv"], cwd=folder, capture_output=True, text=True)
    assert made.returncode == 0, made.stderr[-3000:]
    assert "unsupported" not in made.stderr.lower(), made.stderr
    done = subprocess.run(["obj_dir/Vtb"], cwd=folder, check=True, capture_output=True, text=True)
    assert f"cycles {CYCLES}" in done.stdout
    rows = [m.split() for m in re.findall(r"^row \d+ (.*)$", done.stdout, re.M)]
    seen: dict[str, dict[str, set[int]]] = {"native": {}, "lowered": {}}
    for side, name, cycle in re.findall(r"^(native|lowered) (\w+) (\d+)$", done.stdout, re.M):
        seen[side].setdefault(name, set()).add(int(cycle))
    return rows, seen


@pytest.mark.eda
def test_each_property_fails_where_verilator_says_so(ran):
    _, seen = ran
    names = [*AS_WRITTEN, *LEFT, *OPEN_LEFT, *COVERS]
    assert len(names) >= 60
    quiet = [n for n in names if not seen["native"].get(n)]
    assert not quiet, "never violated or reached, so nothing was compared"
    different = {n: len(seen["native"][n] ^ seen["lowered"].get(n, set())) for n in names}
    assert not {n: count for n, count in different.items() if count}


def values(rows):
    """The value of an expression of the tables in a cycle."""
    names = {}

    def value(source: str, cycle: int) -> bool:
        if source not in names:
            python = re.sub(r"\b(\d+)\s*'\s*[bd]\s*(\d+)\b", r"\2", source).replace("&&", " and ")
            python = python.replace("||", " or ").replace("!=", "<>")
            python = python.replace("!", " not ").replace("<>", "!=")
            python = re.sub(r"\ba \[ (\d) \]", r"(a >> \1 & 1)", python)
            names[source] = compile(python.strip(), source, "eval")
        r, a, b, c = rows[cycle]
        env = {"r": r == "1", "a": int(a, 2), "b": b == "1", "c": c == "1"}
        return bool(eval(names[source], {}, env))

    return value


def parsed(name: str):
    off, left, operator, right = EVERY[name]

    def side(source: str):
        return sva_nfa.read(tokenize(source), name, lambda _, what: ValueError(what),
                            lambda part: " ".join(t.text for t in part))  # fmt: skip

    return side(left), operator == "|=>", side(right), " ".join(t.text for t in tokenize(off))


@pytest.mark.eda
@pytest.mark.parametrize("name", EVERY)
def test_each_property_fails_where_the_standard_says_so(ran, name):
    rows, seen = ran
    left, late, right, off = parsed(name)
    failed, _ = verdicts(left, late, right, off, SHORT, values(rows))
    assert failed, "never violated, so nothing was compared"
    assert failed == {c for c in seen["lowered"].get(name, ()) if c < SHORT}


GIVES_UP = """\
module gives_up;
  logic clk = 0;
  logic [3:0] n = 0;
  wire a = n == 1, b = n inside {1, 2}, c = n == 3;
  always #1 clk = ~clk;
  always @(posedge clk) begin n <= n + 1; if (n == 9) $finish; end
  range: assert property (@(posedge clk) a |-> b [*1:3] ##1 c) else $display("range %0d", n);
  two: assert property (@(posedge clk) a |-> b [*2] ##1 c) else $display("two %0d", n);
endmodule
"""


@pytest.mark.eda
@pytest.mark.skipif(shutil.which("c++") is None, reason="needs a C++ compiler")
def test_verilator_gives_up_a_repetition_too_early(tmp_path):
    """b is true in cycles 1 and 2 and c in cycle 3, so ``b [*2] ##1 c`` matches. Then ``b [*1:3]
    ##1 c`` matches too (IEEE 1800-2023 16.9.2), and Verilator says that it fails.

    If this test fails, a later Verilator reads the form like the standard. Then REPEATED_RIGHT can
    move to AS_WRITTEN.
    """
    (tmp_path / "gives_up.sv").write_text(GIVES_UP)
    build = "verilator --binary --assert --timing -Wno-fatal -Wno-lint --Mdir obj gives_up.sv"
    done = subprocess.run(build.split(), cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    ran = subprocess.run([tmp_path / "obj" / "Vgives_up"], capture_output=True, text=True)
    lines = [s for s in ran.stdout.splitlines() if s.split()[0] in ("range", "two")]
    assert lines == ["range 2"]


LIVE = {
    "e01": "a[0] |-> s_eventually b",
    "e02": "a[0] ##[1:3] b |=> (s_eventually c)",
    "e03": "s_eventually !b",
}


@pytest.mark.eda
@pytest.mark.skipif(shutil.which("slang") is None, reason="needs slang")
def test_slang_reads_the_same_structure(tmp_path):
    """The text and the syntax tree of slang lead to the same delays, counts and operators."""
    source = "sequence s_two(x, y); x ##[1:2] y; endsequence\n" + written()
    source += "".join(f"{n}: assert property (@(posedge clk) {p});\n" for n, p in LIVE.items())
    source += "m1: assert property (@(posedge clk) (s_two(a[0], b) [*2]) |-> s_two(c, b));\n"
    (tmp_path / "checks.sv").write_text(f"module checks {PORTS};\n{source}endmodule\n")
    (tmp_path / "top.sv").write_text(f"module top {PORTS}; checks u_checks (.*); endmodule\n")
    seen = switch.read("top", ["top.sv", "checks.sv"], tmp_path, ["checks.sv"]).shapes
    shapes = lower(source, liveness=True).shapes
    assert set(shapes) == {*EVERY, *COVERS, *LIVE, "m1"}
    assert {name: seen[name] for name in shapes} == {name: {s} for name, s in shapes.items()}


MISSES = """\
module misses;
  logic clk = 0;
  logic [3:0] n = 0;
  wire b = 0, c = 0, d = 1;
  always #1 clk = ~clk;
  always @(posedge clk) begin n <= n + 1; if (n == 3) $finish; end
  logical: assert property (@(posedge clk) (b || c) ##2 d) else $display("logical %0d", n);
  bitwise: assert property (@(posedge clk) (b | c) ##2 d) else $display("bitwise %0d", n);
endmodule
"""


@pytest.mark.eda
@pytest.mark.skipif(shutil.which("c++") is None, reason="needs a C++ compiler")
def test_verilator_misses_a_failure_of_an_or_before_a_delay(tmp_path):
    """Both assertions say the same, and b and c are always 0. Verilator reports only the one that
    is written with ``|``. So x00 is not among the properties that are compared with it."""
    (tmp_path / "misses.sv").write_text(MISSES)
    build = "verilator --binary --assert --timing -Wno-fatal -Wno-lint --Mdir obj misses.sv"
    done = subprocess.run(build.split(), cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    ran = subprocess.run([tmp_path / "obj" / "Vmisses"], capture_output=True, text=True)
    failed = {s.split()[0] for s in ran.stdout.splitlines() if s.split()[0] in MISSES}
    assert failed == {"bitwise"}


@pytest.mark.parametrize("name", EVERY)
def test_both_ways_to_run_a_right_side_agree(name):
    """``_by_set`` and ``_by_age`` give the same verdict in each cycle, for random inputs."""
    left, late, right, _ = parsed(name)
    right = sva_nfa.later(right, 1) if late else right
    if sva_nfa.automaton(right).cyclic:
        pytest.skip("only one of them can run it")
    try:
        both = [
            run(sva_nfa.monitor("q", "c", "", left, right, by_set=way)) for way in (True, False)
        ]
    except sva_nfa.TooLarge:
        pytest.skip("too many sets")
    assert both[0] == both[1]


def run(monitor: sva_nfa.Monitor, cycles: int = 400) -> list[tuple[bool, bool]]:
    """The verdicts of a monitor in each cycle, worked out in Python."""
    random, state, seen = Random(1), 0, []

    def python(source: str):
        source = re.sub(r"(?<!\d)1'b([01])", r"\1", source)
        source = re.sub(r"\b\d+\s*'\s*[bd]\s*(\d+)\b", r"\1", source)
        source = source.replace("&&", " and ").replace("||", " or ").replace("!=", "<>")
        source = source.replace("!", " not ").replace("<>", "!=")
        source = re.sub(r"\bq\s*\[\s*(\d+)\s*\]", r"(q >> \1 & 1)", source)
        return compile(
            re.sub(r"\ba \[ (\d) \]", r"(a >> \1 & 1)", source).strip(), "monitor", "eval"
        )

    violated, completed = python(monitor.violated or "0"), python(monitor.completed or "0")
    found = re.search(r"<= \{(.*)\}; $", monitor.registers)
    following = [python(bit) for bit in found[1].split(", ")][::-1] if found else []
    for _ in range(cycles):
        now = {"q": state, "a": random.randrange(8), "b": random.random() < 0.7,
               "c": random.random() < 0.5, "r": False}  # fmt: skip
        seen.append((bool(eval(violated, {}, now)), bool(eval(completed, {}, now))))
        state = sum(bool(eval(bit, {}, now)) << k for k, bit in enumerate(following))
    return seen
