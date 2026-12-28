"""Compare the lowering with Verilator's own assertions on random stimulus.

Every property runs twice in one simulation: as written, and lowered. Both must fail in
exactly the same cycles. The trigger that the lowering adds, which decides whether an assertion
is vacuous, must be true in exactly the cycles in which Verilator covers it.
"""

import re
import shutil
import subprocess

import pytest

from lemma_gate import switch
from lemma_gate.lexer import match_forward, tokenize
from lemma_gate.lowering import UnsupportedSVA, lower, resolved

CYCLES = 25_000  # for each way to drive the reset, so 50,000 for each property

# {name: (disable iff, left side, operator, right side)}
IMPLICATIONS = {
    "p01": ("r", "a[0] && b", "|=>", "c"),
    "p02": ("r", "a[1]", "|->", "b || c"),
    "p03": ("", "a", "|=>", "b"),
    "p04": ("r", "a[2] && $rose(b)", "|=>", "$past(c) || $stable(a)"),
    "p05": ("r || c", "a[0]", "|=>", "a[1]"),
}
SEQUENCES = {
    # ##1 and ##k on the right side
    "s01": ("r", "a[0] && b", "|->", "##1 c"),
    "s02": ("r", "a[1]", "|->", "##3 b || c"),
    "s03": ("", "a[0]", "|->", "##2 b"),
    "s04": ("r", "a[2]", "|->", "b ##1 c"),
    "s05": ("r", "a[2]", "|->", "##1 b ##2 c ##1 a[0]"),
    "s06": ("r", "a[1]", "|=>", "##1 b"),
    "s07": ("r", "a[0]", "|=>", "b ##1 c"),
    "s08": ("r", "a[0]", "|->", "b ##0 c"),
    "s09": ("r", "a[0]", "|->", "##16 b"),
    "s10": ("r", "a[0]", "|->", "##16 (b || c) ##16 b"),
    # ##[m:n]
    "s11": ("r", "a == 3'd5", "|->", "##[1:3] c"),
    "s12": ("r", "a[0] && a[1]", "|->", "##[0:2] b && c"),
    "s13": ("r", "a[0]", "|=>", "##[0:2] c && b"),
    "s14": ("r", "a[0] && b && c", "|->", "##[1:16] a == 3'd7 && b"),
    "s15": ("r", "a[0]", "|->", "b ##[0:2] c"),
    "s16": ("r", "a[0]", "|->", "##2 b ##[2:4] c"),
    "s17": ("", "a[0] && b", "|->", "##[2:3] c"),
    # delays on the left side, and on both
    "s21": ("r", "a[0] ##1 b", "|->", "c"),
    "s22": ("r", "a[0] ##1 b", "|=>", "c"),
    "s23": ("", "a[0] ##2 b", "|->", "##[1:2] c"),
    "s24": ("r", "(a[0] ##1 b)", "|->", "(##1 c)"),
    "s25": ("r", "##1 a[0]", "|->", "b || c"),
    "s26": ("r", "a[2] ##3 b ##1 !c", "|->", "##1 c ##[1:3] a[1]"),
    "s27": ("r", "a[0] ##16 b", "|->", "##1 c"),
    "s28": ("r", "a[0] ##[2:2] b", "|->", "##[1:1] c"),
    # an attempt that the disable condition ends while it is open
    "s31": ("r || c", "a[0]", "|->", "##[1:3] a[1] && b"),
    "s32": ("c", "a[0] ##1 b", "|->", "##2 a[2]"),
    "s33": ("!b && c", "a[0]", "|=>", "a[1] ##3 b"),
    # $past(e, k) and the other sampled values
    "s41": ("r", "$past(b, 3) && a[0]", "|->", "c"),
    "s42": ("r", "a[0]", "|->", "##1 $past(a, 4) != a || $past(b && c, 8)"),
    "s43": ("r", "a[0]", "|->", "$past(b, 2) ##1 $past(c, 5)"),
    "s44": ("r", "a[0]", "|=>", "$past(a, 2) == a || $past($past(b, 2) ^ c, 3)"),
    "s45": ("r", "$past(a, 6) == 3'd3", "|=>", "##2 b"),
    "s46": ("r", "a[0]", "|->", "$past(s, 2) < 0 || $past(s, 3) > s"),
    "s47": ("r", "$rose(b)", "|->", "##1 $past(a[0]) || $stable(c) ##1 $fell(b) || c"),
    "s48": ("", "b", "|->", "$past(a, 7) != 3'd1"),
    # b [*k]
    "s61": ("r", "b [*3]", "|->", "c"),
    "s62": ("r", "a[0] ##1 b || a[1] [*2]", "|=>", "c"),
    "s63": ("", "a[0]", "|->", "b [*2] ##1 c"),
    "s64": ("r || c", "b [*2] ##2 a[1] [*1]", "|=>", "a[2]"),
    "s65": ("r", "a[2]", "|->", "##[1:2] b"),
    "s66": ("r", "a != 3'd0 [*16]", "|->", "c"),
    # no implication: an attempt starts in every cycle
    "s51": ("r", "", "", "b ##1 c"),
    "s52": ("r", "", "", "##[1:4] c"),
    "s53": ("r", "", "", "$past(a, 5) != 3'd2"),
}
COVERS = {
    "c01": ("r", "a[0] ##1 b ##2 c"),
    "c02": ("r", "a[0] ##[1:3] c"),
    "c03": ("", "a == 3'd1 ##2 b ##[0:2] c"),
    "c04": ("r", "a == $past(a, 3) && $past(b, 7)"),
}
# Delays, counts and depths made of parameters. slang says what they are in the instance, and
# Verilator reads them as they stand.
PARAMETERS = """#(parameter int LAT = 1, parameter logic [2:0] SPAN = 3'd2)"""
LOCAL = """
  localparam int DEPTH = LAT + $clog2(8);
  localparam bit EN = 1'b1;
"""
PACKAGE = "package held; localparam int unsigned HOLD = 2; endpackage\n"
OVERRIDE = "#(.LAT(3))"
SEQUENCES |= {
    "v01": ("r", "a[0] && b", "|->", "##LAT c"),
    "v02": ("r", "a[1]", "|->", "##(LAT + 1) b || c"),
    "v03": ("r", "a[0]", "|=>", "##[held::HOLD:DEPTH] c && b"),
    "v04": ("r", "a[2]", "|->", "##(DEPTH - LAT) b ##(EN ? held::HOLD : 7) c"),
    "v05": ("r", "a[0] ##SPAN b", "|->", "##[EN:LAT] c"),
    "v06": ("r", "b [*LAT]", "|->", "c"),
    "v07": ("", "a[0]", "|->", "b [*(held::HOLD)] ##1 c"),
    "v08": ("r", "$past(b, LAT) && a[0]", "|->", "$past(c, DEPTH - 1) || b"),
    "v09": ("r || c", "a[0]", "|=>", "##(LAT * 2 - DEPTH / 4) a[1]"),
    "v10": ("r", "a == SPAN", "|->", "##[$clog2(SPAN):(1 << held::HOLD)] c && b"),
}
COVERS["c05"] = ("r", "a[0] ##LAT b ##[EN:held::HOLD] c")
PORTS = ("(input logic clk, input logic r, input logic [2:0] a, input logic b, input logic c, "
         "input logic signed [3:0] s)")  # fmt: skip
# The reset and the data change with the clock edge, or between two edges.
BENCH = """
module tb;
  logic clk = 0, r = 1, b = 0, c = 0; logic [2:0] a = 0; logic signed [3:0] s = 0;
  int n = 0; int unsigned x;
  native #(.LAT(3)) u_native (.*); lowered #(.LAT(3)) u_lowered (.*);
  always #5 clk = ~clk;
  always @({edge} clk) begin
    x = $urandom;
    r {set} x[7:0] % 23 == 0; a {set} x[10:8]; b {set} x[11]; c {set} x[14:12] < 3;
    s {set} x[18:15];
  end
  always @(posedge clk) begin
    n <= n + 1; if (n == {cycles}) begin $display("cycles %0d", n); $finish; end
  end
endmodule
"""


def written() -> dict[str, str]:
    """{name: the statement without its semicolon}, as a user writes it."""
    found = {}
    for name, (off, left, operator, right) in (IMPLICATIONS | SEQUENCES).items():
        body = " ".join([f"disable iff ({off})" if off else "", left, operator, right])
        found[name] = f"{name}: assert property (@(posedge clk) {body})"
    for name, (off, body) in COVERS.items():
        iff = f"disable iff ({off}) " if off else ""
        found[name] = f"{name}: cover property (@(posedge clk) {iff}{body})"
    return found


def trigger(name: str) -> str:
    """The trigger that the lowering adds, as one sequence for Verilator.

    With a delay it is an attempt that completes. Without one it is the left side, seen in the
    cycle in which the right side is checked.
    """
    off, left, operator, right = (IMPLICATIONS | SEQUENCES)[name]
    right = right[1:-1] if right.startswith("(#") else right
    leading = right.startswith("##")
    if "##" not in left + right and "[*" not in left + right:  # [*k] is a chain of ##1
        body = left + (" ##1 1'b1" if operator == "|=>" else "")
    else:
        link = {"|->": "" if leading else "##0", "|=>": "##1 1'b1" if leading else "##1"}
        body = f"{left} {link[operator]} {right}"
    iff = f"disable iff ({off}) " if off else ""
    return f"cover property (@(posedge clk) {iff}{body})"


def module(name: str, text: str) -> str:
    return f"module {name} {PARAMETERS}{PORTS};{LOCAL}{text}\nendmodule\n"


def in_numbers(text: str, folder) -> str:
    """The statements with the constants that slang finds in an instance with ``OVERRIDE``."""
    text = module("native", text)
    top = f"module probe{PORTS}; native {OVERRIDE} u_native (.*); endmodule\n"
    (folder / "probe.sv").write_text(PACKAGE + text + top)
    values = switch.read("probe", ["probe.sv"], folder).constants
    found = resolved(text, "native.sv", lambda: values)
    return found.split(LOCAL)[1].removesuffix("\nendmodule\n")


def reporting(text: str, side: str) -> str:
    """Let every property say when it fails, and every cover when it is reached."""
    tokens, out, copied = tokenize(text), [], 0
    for i, token in enumerate(tokens):
        if token.text not in ("assert", "cover") or tokens[i + 1].text != "property":
            continue
        close = match_forward(tokens, i + 2)
        name = tokens[i - 2].text
        report = f'$display("{side} {name} %0t", $time);'
        out += [text[copied : tokens[close].end], " else " if token.text == "assert" else " "]
        out.append(report)
        copied = tokens[close + 1].end
    return "".join([*out, text[copied:]])


@pytest.mark.eda
@pytest.mark.skipif(shutil.which("c++") is None, reason="needs a C++ compiler")
@pytest.mark.parametrize(("edge", "sets"), [("posedge", "<="), ("negedge", "=")])
def test_lowered_properties_fail_in_the_same_cycles(tmp_path, edge, sets):
    statements = written()
    plain = in_numbers(";\n".join(statements.values()) + ";", tmp_path)
    assert not re.search(r"##\s*[\[(]?\s*(LAT|DEPTH|SPAN|EN|held)", plain)
    lowered = lower(plain).text
    native = ";\n".join(statements.values()) + ";\n"
    implications = [name for name, (_, left, *_) in (IMPLICATIONS | SEQUENCES).items() if left]
    native += "".join(f"lemma_trigger_{name}: {trigger(name)};\n" for name in implications)
    bench = BENCH.replace("{edge}", edge).replace("{set}", sets).replace("{cycles}", str(CYCLES))
    source = [
        module(side, reporting(text, side))
        for side, text in (("native", native), ("lowered", lowered))
    ]
    (tmp_path / "tb.sv").write_text("".join([PACKAGE, *source, bench]))
    build = ("verilator --binary --assert --coverage-user -Wno-fatal -Wno-lint -O1 -j 2 "
             "--top-module tb tb.sv")  # fmt: skip
    made = subprocess.run(build.split(), cwd=tmp_path, capture_output=True, text=True)
    assert made.returncode == 0, made.stdout + made.stderr
    assert "unsupported" not in made.stderr.lower(), made.stderr
    done = subprocess.run(["obj_dir/Vtb"], cwd=tmp_path, check=True, capture_output=True, text=True)
    assert f"cycles {CYCLES}" in done.stdout

    seen: dict[str, dict[str, set[int]]] = {"native": {}, "lowered": {}}
    for side, name, time in re.findall(r"^(native|lowered) (\w+) (\d+)$", done.stdout, re.M):
        seen[side].setdefault(name, set()).add(int(time))
    names = {*statements, *(f"lemma_trigger_{name}" for name in implications)}
    assert set(seen["native"]) == names  # each one was violated, or reached, at least once
    different = {n: len(seen["native"][n] ^ seen["lowered"].get(n, set())) for n in names}
    assert not {n: count for n, count in different.items() if count}


NAMED = """
  default clocking cb @(posedge clk); endclocking
  default disable iff (r);
  sequence two(x, y); x ##1 y; endsequence
  property p_next(x, y); x |-> ##1 y; endproperty
  property p_own(logic x); @(posedge clk) disable iff (r || c) a[0] |=> x; endproperty
  property p_range;
    a[1] && b |-> ##[1:3] c;
  endproperty : p_range
  n1: assert property (p_next(a[0] && b, c));
  n2: assert property (p_own(b || a[1]));
  n3: assert property (p_range);
  n4: assert property (two(a[0], b) |-> c);
  n5: assert property (b |-> !c);
  n6: assert property (@(posedge clk) disable iff (c) a[0] |-> b);
  property p_seen(x); x && !c; endproperty
  n7: cover property (p_seen(a[2]));
"""


@pytest.mark.eda
@pytest.mark.skipif(shutil.which("c++") is None, reason="needs a C++ compiler")
def test_named_properties_and_defaults_mean_what_verilator_reads(tmp_path):
    sides = {"native": NAMED, "lowered": lower(NAMED).text}
    assert "endproperty" not in sides["lowered"] and "default" not in sides["lowered"]
    bench = BENCH.replace("{edge}", "negedge").replace("{set}", "=").replace("{cycles}", "5000")
    source = [module(s, reporting(t, s)) for s, t in sides.items()]
    (tmp_path / "tb.sv").write_text("".join([PACKAGE, *source, bench]))
    build = "verilator --binary --assert --coverage-user -Wno-fatal -Wno-lint --top-module tb tb.sv"
    made = subprocess.run(build.split(), cwd=tmp_path, capture_output=True, text=True)
    assert made.returncode == 0, made.stdout + made.stderr
    done = subprocess.run(["obj_dir/Vtb"], cwd=tmp_path, check=True, capture_output=True, text=True)
    seen: dict[tuple[str, str], set[int]] = {}
    for side, name, time in re.findall(r"^(native|lowered) (n\d) (\d+)$", done.stdout, re.M):
        seen.setdefault((side, name), set()).add(int(time))
    for name in (f"n{k}" for k in range(1, 8)):
        assert seen["native", name] and seen["native", name] == seen["lowered", name], name


def test_every_form_that_is_accepted_is_compared():
    """The bounds are in the table above, so a wider bound needs a wider comparison."""
    from lemma_gate import sequence

    text = " ".join(" ".join(p) for p in SEQUENCES.values())
    assert f"##{sequence.MAX_DELAY} " in text and f":{sequence.MAX_DELAY}]" in text
    assert f", {sequence.MAX_PAST})" in text
    assert set(range(2, sequence.MAX_PAST + 1)) == {
        int(k) for k in re.findall(r"\$past\([^#]*?, (\d)\)", text)
    }
    assert sequence.MAX_LENGTH == 2 * sequence.MAX_DELAY  # s10


OVERLAP = """\
module overlap;
  logic clk = 0;
  logic [3:0] n = 0;
  wire a = n inside {1, 2}, b = n inside {3, 4}, c = n == 3;
  always #1 clk = ~clk;
  always @(posedge clk) begin n <= n + 1; if (n == 9) $finish; end
  range: assert property (@(posedge clk) a ##[1:2] b |-> c) else $display("range %0d", n);
  one: assert property (@(posedge clk) a ##1 b |-> c) else $display("one %0d", n);
  two: assert property (@(posedge clk) a ##2 b |-> c) else $display("two %0d", n);
endmodule
"""


@pytest.mark.eda
@pytest.mark.skipif(shutil.which("c++") is None, reason="needs a C++ compiler")
def test_verilator_misses_an_overlapping_match_of_a_left_side_range(tmp_path):
    """The reason why such a range is refused, see docs/MULTI_CYCLE_SVA.md.

    If this fails because "range 4" is printed, Verilator does what IEEE 1800 says. Then the
    form can be compared like all others, and accepted.
    """
    (tmp_path / "overlap.sv").write_text(OVERLAP)
    build = "verilator --binary --assert --timing -Wno-fatal -Wno-lint --Mdir obj overlap.sv"
    done = subprocess.run(build.split(), cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    ran = subprocess.run([tmp_path / "obj" / "Voverlap"], capture_output=True, text=True)
    failures = [s for s in ran.stdout.splitlines() if s.split()[0] in ("range", "one", "two")]
    assert failures == ["two 4"]


@pytest.mark.parametrize(
    ("left", "advice"),
    [
        ("a ##[1:2] b", "Write 2 assertions, with ##1 and ##2 in place of ##[1:2]."),
        ("a ##[0:3] b ##1 a", "Write 4 assertions, with ##0 to ##3 in place of ##[0:3]."),
        ("a ##[1:2] b ##[1:2] a", "Write one assertion for each combination of delays."),
    ],
)
def test_a_range_on_the_left_side_is_refused_with_what_to_write(left, advice):
    text = f"module m; a_x: assert property (@(posedge clk) {left} |-> c); endmodule"
    with pytest.raises(UnsupportedSVA) as error:
        lower(text, "m.sv")
    message = str(error.value)
    assert advice in message and "docs/MULTI_CYCLE_SVA.md" in message and "'a_x'" in message


@pytest.mark.parametrize(
    "body",
    [
        "a |-> ##[1:2] b ##1 c", "a[*1:2] |-> b", "a[*] |-> b", "a |-> b[->1]", "a |-> b[=1]",
        "a |-> b throughout (##1 c)", "a |-> (##1 b) within (##2 c)",
        "a |-> (##1 b) intersect (##1 c)", "a |-> s_eventually b", "a |-> ##[1:$] b",
        "a |-> nexttime b", "a |-> b until c", "a |-> strong(##1 b)",
        "first_match(a ##[1:2] b) |-> c", "a |-> (##1 b) and (##1 c)", "a |-> (##1 b) or (##1 c)",
        "a ##[1:2] b |-> c",
    ],
)  # fmt: skip
def test_the_forms_that_the_document_calls_refused_are(body):
    with pytest.raises(UnsupportedSVA, match="'a_x'"):
        lower(f"a_x: assert property (@(posedge clk) {body});")
