"""Compare the lowering with Verilator's own |-> and |=> on random stimulus.

The same properties run twice in one simulation: as written, and lowered. Both
must fail in exactly the same cycles.
"""

import re
import shutil
import subprocess

import pytest

from lemma_gate.lowering import lower

pytestmark = [
    pytest.mark.eda,
    pytest.mark.skipif(shutil.which("c++") is None, reason="needs a C++ compiler"),
]

PROPERTIES = {
    "p1": "disable iff (r) a[0] && b |=> c",
    "p2": "disable iff (r) a[1] |-> b || c",
    "p3": "a |=> b",
    "p4": "disable iff (r) a[2] && $rose(b) |=> $past(c) || $stable(a)",
    "p5": "disable iff (!r || c) a[0] |=> a[1]",
}
PORTS = "(input logic clk, input logic r, input logic [2:0] a, input logic b, input logic c)"
BENCH = """
module tb;
  logic clk = 0, r = 1, b = 0, c = 0; logic [2:0] a = 0; int n = 0;
  native u_native (.*); lowered u_lowered (.*);
  always #5 clk = ~clk;
  always @(posedge clk) begin
    r <= ($urandom % 6 == 0); a <= 3'($urandom); b <= 1'($urandom); c <= ($urandom % 3 == 0);
    n <= n + 1; if (n == 5000) $finish;
  end
endmodule
"""


def test_lowered_properties_fail_in_the_same_cycles(tmp_path):
    plain = [f"{k}: assert property (@(posedge clk) {v});" for k, v in PROPERTIES.items()]
    lowered = lower("\n".join(plain)).text

    def module(name: str, text: str) -> str:
        # The lowering drops messages, so they are added to both versions here.
        message = rf'\1 else $display("{name} \2 %0t", $time);'
        text = re.sub(r"((p\d): assert property \(.*?\));(?= lemma_trigger|\n|$)", message, text)
        return f"module {name}{PORTS};\n{text}\nendmodule\n"

    source = module("native", "\n".join(plain)) + module("lowered", lowered) + BENCH
    (tmp_path / "tb.sv").write_text(source)
    build = "verilator --binary --assert -Wno-fatal -Wno-lint -O0 -j 2 --top-module tb tb.sv"
    r = subprocess.run(build.split(), cwd=tmp_path, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(
            f"verilator failed ({r.returncode})\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}"
        )
    done = subprocess.run(["obj_dir/Vtb"], cwd=tmp_path, check=True, capture_output=True, text=True)

    failures = {"native": set(), "lowered": set()}
    for line in done.stdout.splitlines():
        words = line.split()
        if words and words[0] in failures:
            failures[words[0]].add((words[1], int(words[2])))
    assert {name for name, _ in failures["native"]} == set(PROPERTIES)
    assert failures["native"] == failures["lowered"]
