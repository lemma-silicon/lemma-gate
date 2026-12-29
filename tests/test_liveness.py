"""``s_eventually`` against designs whose answer is known: which wait ends, and which never does."""

import re
import subprocess
from itertools import pairwise

import pytest
import yaml

from lemma_gate import formal, liveness, pipeline
from lemma_gate.config import load

ARBITER = """\
module arbiter (
    input  logic       clk,
    input  logic       rst_n,
    input  logic [1:0] req,
    output logic [1:0] gnt
);
  logic last;
  always_comb begin
    gnt = '0;
    %s
  end
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) last <= 1'b0;
    else if (|gnt) last <= gnt[1];
endmodule
"""
FAIR = "if (req[0] && (last || !req[1])) gnt[0] = 1'b1; else if (req[1]) gnt[1] = 1'b1;"
STARVES = "if (req[0]) gnt[0] = 1'b1; else if (req[1]) gnt[1] = 1'b1;"

# Two parties that both step back when they see each other, and both come again after the same time.
LIVELOCK = """\
module backoff #(parameter logic [1:0] SECOND = 2'd2) (
    input logic clk, input logic rst_n, output logic [1:0] want, output logic done
);
  logic [1:0] a, b;
  assign want = {b == 0, a == 0};
  assign done = ^want;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin a <= '0; b <= '0; end
    else begin
      a <= a == 0 ? (&want ? 2'd2 : 2'd0) : a - 2'd1;
      b <= b == 0 ? (&want ? SECOND : 2'd0) : b - 2'd1;
    end
endmodule
"""
SLOT = """\
module slot (input logic clk, input logic rst_n, input logic push, input logic pop,
             output logic full);
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) full <= 1'b0;
    else if (full ? pop : push) full <= !full;
endmodule
"""
TIMER = """\
module timer (input logic clk, input logic rst_n, input logic go, output logic busy);
  logic [3:0] left;
  assign busy = left != 0;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) left <= '0;
    else if (busy) left <= left - 4'd1;
    else if (go) left <= 4'd9;
endmodule
"""
AT = "@(posedge clk) disable iff (!rst_n)"


def workspace(folder, top: str, rtl: str, ports: str, body: str) -> formal.Workspace:
    names = [p.split("]")[-1].split()[-1] for p in ports.split(",")]
    links = ", ".join(f".{n}({n})" for n in names)
    inputs = ", ".join(f"input logic {p.strip()}" for p in ports.split(","))
    (folder / "dut.sv").write_text(rtl)
    (folder / "checks.sv").write_text(
        f"module checks ({inputs});\n{body}\nendmodule\nbind {top} checks u_checks ({links});\n"
    )
    settings = {
        "version": 1, "top": top, "clock": "clk", "reset": {"signal": "rst_n", "active": "low"},
        "rtl": ["dut.sv"], "sva": ["checks.sv"],
    }  # fmt: skip
    (folder / "lemma.yaml").write_text(yaml.safe_dump(settings))
    config = load(folder / "lemma.yaml")
    work = formal.Workspace(config, folder / "work")
    for path in config.sva:
        work.add_sva(config.name(path), path.read_text())
    return work


ROUNDS = 60


def loops(lasso: liveness.Lasso, folder, rtl: str, inputs: list[str], done: str) -> None:
    """Is this a real lasso? Verilator runs the design with the stem and then the loop 60 times.

    It knows nothing of the reduction. Every round has to look like the first one, and ``done``
    must not come in any of them.
    """
    assert lasso.loop >= 1 and lasso.stem >= 0
    assert len(lasso.rows) == lasso.stem + lasso.loop
    rows = lasso.rows[: lasso.stem] + lasso.rows[lasso.stem :] * ROUNDS
    outputs = [n for n in lasso.rows[0] if re.search(rf"output logic (\[\S+ )?{n}\b", rtl)]
    assert outputs
    width = {n: len(lasso.rows[0][n]) for n in [*inputs, *outputs]}
    declared = "".join(f"  logic [{w - 1}:0] {n};\n" for n, w in width.items())
    drive = "".join(
        f"      {k}: begin {' '.join(f'{n} = {width[n]}{chr(39)}b{row[n]};' for n in inputs)} end\n"
        for k, row in enumerate(rows)
    )
    shown = ", ".join(outputs)
    top = re.search(r"module (\w+)", rtl)[1]
    bench = (
        f"module tb;\n  logic clk = 0; int n = 0;\n{declared}  {top} u (.*);\n"
        f"  always #5 clk = ~clk;\n  always @(negedge clk) n = n + 1;\n"
        f"  always_comb case (n)\n{drive}      default: ;\n    endcase\n"
        f'  always @(posedge clk) begin $display("row %b {"%b " * len(outputs)}", {done}, {shown});'
        f" if (n == {len(rows) - 1}) $finish; end\nendmodule\n"
    )
    replay = folder / "replay"
    replay.mkdir()
    (replay / "tb.sv").write_text(rtl + bench)
    build = "verilator --binary --timing -Wno-fatal -Wno-lint --top-module tb tb.sv"
    made = subprocess.run(build.split(), cwd=replay, capture_output=True, text=True)
    assert made.returncode == 0, made.stderr[-2000:]
    ran = subprocess.run(["obj_dir/Vtb"], cwd=replay, capture_output=True, text=True).stdout
    seen = [line.split()[1:] for line in ran.splitlines() if line.startswith("row")]
    assert len(seen) == len(rows)
    first = seen[lasso.stem : lasso.stem + lasso.loop]
    for start in range(lasso.stem, len(rows), lasso.loop):
        assert seen[start : start + lasso.loop] == first
    assert {row[0] for row in first} == {"0"}
    assert [r[1:] for r in first] == [[r[n] for n in outputs] for r in lasso.rows[lasso.stem :]]


@pytest.mark.eda
@pytest.mark.parametrize(
    ("choice", "statuses"),
    [(FAIR, {"a_zero": "PASS", "a_one": "PASS"}), (STARVES, {"a_zero": "PASS", "a_one": "FAIL"})],
    ids=["round-robin", "fixed-priority"],
)
def test_an_arbiter_that_starves_a_port_is_found(tmp_path, choice, statuses):
    """The requests stay until they are granted. Then a fair arbiter serves both ports."""
    body = f"""
  m_stay: assume property ({AT} req[1] && !gnt[1] |=> req[1]);
  m_stay0: assume property ({AT} req[0] && !gnt[0] |=> req[0]);
  a_zero: assert property ({AT} req[0] |-> s_eventually gnt[0]);
  a_one: assert property ({AT} req[1] |-> s_eventually gnt[1]);"""
    work = workspace(
        tmp_path, "arbiter", ARBITER % choice, "clk, rst_n, [1:0] req, [1:0] gnt", body
    )
    found = {name: liveness.check(work, name) for name in work.live}
    assert {name: f.status for name, f in found.items()} == statuses
    for name, answer in found.items():
        if statuses[name] == "FAIL":
            loops(answer.lasso, tmp_path, ARBITER % choice, ["rst_n", "req"], "gnt[1]")
            assert answer.lasso.loop == 1  # both ask in every cycle, and port 0 wins
            row = answer.lasso.rows[-1]
            assert row["req"] == "11" and row["gnt"] == "01" and row["rst_n"] == "1"


@pytest.mark.eda
@pytest.mark.parametrize(("second", "status"), [(2, "FAIL"), (1, "PASS")])
def test_a_livelock_is_a_loop_in_which_every_register_moves(tmp_path, second, status):
    """With the same waiting time both parties meet again for ever, three cycles in each round."""
    rtl = LIVELOCK.replace("SECOND = 2'd2", f"SECOND = 2'd{second}")
    body = f"  a_done: assert property ({AT} s_eventually done);"
    work = workspace(tmp_path, "backoff", rtl, "clk, rst_n, [1:0] want, done", body)
    found = liveness.check(work, "a_done")
    assert found.status == status
    if status == "FAIL":
        loops(found.lasso, tmp_path, rtl, ["rst_n"], "done")
        assert found.lasso.loop == 3
        seen = [row["want"] for row in found.lasso.rows[-3:]]
        assert sorted(seen) == ["00", "00", "11"]


@pytest.mark.eda
@pytest.mark.parametrize(
    ("fairness", "status"),
    [("", "FAIL"), (f"m_pop: assume property ({AT} s_eventually pop);", "PASS")],
    ids=["may-never-answer", "answers"],
)
def test_a_fairness_assumption_decides(tmp_path, fairness, status):
    body = f"  a_out: assert property ({AT} full |-> s_eventually !full);\n  {fairness}"
    work = workspace(tmp_path, "slot", SLOT, "clk, rst_n, push, pop, full", body)
    found = liveness.check(work, "a_out")
    assert found.status == status
    if status == "FAIL":
        loops(found.lasso, tmp_path, SLOT, ["rst_n", "push", "pop"], "!full")
        assert found.lasso.loop == 1 and found.lasso.rows[-1]["pop"] == "0"


@pytest.mark.eda
def test_a_wait_that_ends_is_proven_and_the_lasso_is_the_shortest(tmp_path):
    """The timer always runs out. It is not always started again, and one idle cycle shows that."""
    body = f"""
  a_ends: assert property ({AT} busy |-> s_eventually !busy);
  a_late: assert property ({AT} go ##[1:2] busy |=> s_eventually !busy);
  a_runs: assert property ({AT} s_eventually busy);"""
    work = workspace(tmp_path, "timer", TIMER, "clk, rst_n, go, busy", body)
    found = {name: liveness.check(work, name) for name in work.live}
    assert {n: f.status for n, f in found.items()} == {
        "a_ends": "PASS", "a_late": "PASS", "a_runs": "FAIL",
    }  # fmt: skip
    lasso = found["a_runs"].lasso
    loops(lasso, tmp_path, TIMER, ["rst_n", "go"], "busy")
    assert lasso.loop == 1 and {row["busy"] for row in lasso.rows[lasso.stem :]} == {"0"}
    assert all(b["rst_n"] >= a["rst_n"] for a, b in pairwise(lasso.rows))


@pytest.mark.eda
def test_a_mutant_that_only_waits_for_ever_is_killed_by_its_lasso(tmp_path):
    """Only a liveness property says that the timer runs out. A timer that stands still breaks no
    other assertion, and an escape needs a proof that every wait ends."""
    body = f"""
  a_goes: assert property ({AT} go && !busy |=> busy);
  a_ends: assert property ({AT} busy |-> s_eventually !busy);
  m_go: assume property ({AT} s_eventually go);"""
    workspace(tmp_path, "timer", TIMER, "clk, rst_n, go, busy", body)
    record = pipeline.run_check(load(tmp_path / "lemma.yaml"), tmp_path / "gate", 2)
    sound, mutation = record["stages"]["soundness"], record["stages"]["mutation"]
    assert sound["status"] == "PASS" and "a_ends" in sound["assertions"]
    assert sound["liveness"]["properties"] == {"a_ends": {"status": "PASS"}}
    assert sound["liveness"]["fairness"] == ["m_go"]
    rows = mutation["tuning"]["mutants"] + mutation["held_out"]["mutants"]
    waits = [r for r in rows if "lasso" in r]
    assert waits and all(r["killed_by"] == ["a_ends"] for r in waits)
    assert all(r["kill_depth"] == r["lasso"]["stem"] + r["lasso"]["loop"] for r in waits)
    escapes = [r for r in rows if r["class"] == "CERTIFIED_ESCAPE"]
    assert all(r["proof"] == "PASS" for r in escapes)


@pytest.mark.eda
def test_a_design_that_can_wait_for_ever_does_not_pass(tmp_path):
    body = f"""
  a_fill: assert property ({AT} push && !full |=> full);
  a_out: assert property ({AT} full |-> s_eventually !full);"""
    workspace(tmp_path, "slot", SLOT, "clk, rst_n, push, pop, full", body)
    record = pipeline.run_check(load(tmp_path / "lemma.yaml"), tmp_path / "gate", 2)
    sound = record["stages"]["soundness"]
    assert sound["status"] == "FAIL" and record["verdict"] == "FAIL"
    assert [f["assertion"] for f in sound["failures"]] == ["a_out"]
    assert sound["liveness"]["properties"]["a_out"]["lasso"]["loop"] == 1
    assert "waits for ever, in a loop of 1 cycles" in sound["reasons"][0]
