#!/usr/bin/env python3
"""Run the sealed suite, unchanged, on designs with one planted bug each.

    python3 benchmarks/cleanroom_secure_ctrl/bug_hunt.py [--check]

For each file in bugs/ this writes to bug_hunt.json which assertions fail, which one fails first
and in which cycle, and the shortest counterexample as a trace of the ports. The trace also shows
the correct design under the same inputs: both designs run side by side on the inputs of the
counterexample, and the defective one must repeat its outputs exactly.

--check compares the result with the recorded bug_hunt.json instead. The failing assertions, the
first failure and its cycle must be the same. The input values may differ, because a solver can
find another counterexample of the same length.
"""

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from lemma_gate import formal, witness
from lemma_gate.agent_api import PROPOSAL
from lemma_gate.config import Config, load
from lemma_gate.ports import port_names
from lemma_gate.tools import leaf, read_slang, run_sby
from lemma_gate.trace import read_trace

HERE = Path(__file__).resolve().parent
METHOD = "bounded"  # of the release that sealed this record. Later ones grade in another way.
RTL = "rtl/secure_reg_alert_ctrl.sv"
TITLES = {
    "bug_01_late_alert": "The fatal alert comes one cycle late",
    "bug_02_lock_bypass": "A locked register can still be written",
    "bug_03_silent_error_drop": "The error of a refused access is lost",
}
LINE = re.compile(
    r"(?P<step>Checking assertions in step) (\d+)\.\."
    r"|(?P<failed>Assert failed in) [^:]+: (\S+)(?! \[failed before\])$"
    r"|(?P<trace>Writing trace to VCD file:) (\S+)",
    re.MULTILINE,
)
SAME = ("id", "detected", "assertion", "cycle", "failed_assertions", "rtl_sha256")


def hunt(name: str, suite: str, scratch: Path) -> dict:
    """What the suite says about one defective design."""
    folder = scratch / name
    (folder / "rtl").mkdir(parents=True)
    shutil.copyfile(HERE / "lemma.yaml", folder / "lemma.yaml")
    defective = (HERE / "bugs" / f"{name}.sv").read_text()
    (folder / RTL).write_text(defective)
    config = load(folder / "lemma.yaml", METHOD)
    workspace = formal.Workspace(config, folder / "work")
    workspace.add_proposal(PROPOSAL, suite)
    # Every assertion is checked, also after the first one has failed.
    engine = config.formal.bmc_engine.replace("smtbmc ", "smtbmc --keep-going ", 1)
    workspace.write_job("hunt", "bmc", engine)
    result = run_sby("hunt", workspace.path)
    if result.status not in ("PASS", "FAIL"):
        raise SystemExit(f"{name}: no result, {result.status} {result.message}")
    failed = failures(workspace.path / "hunt")
    found = {
        "id": name,
        "title": TITLES[name],
        "rtl_sha256": hashlib.sha256(defective.encode()).hexdigest(),
        "detected": bool(failed),
        "failed_assertions": sorted(failed),
        "assertion": None,
        "cycle": None,
        "trace": None,
    }
    if failed:
        step, first, path = min((step, name, path) for name, (step, path) in failed.items())
        # A clocked assertion is registered before it is checked, so it fails one step later.
        found |= {"assertion": first, "cycle": step - 1}
        found["trace"] = side_by_side(config, workspace, path, step)
    return found


def failures(job: Path) -> dict[str, tuple[int, Path]]:
    """{assertion: (step of its first failure, the trace that shows it)}, from the engine log.

    The summary of SBY names only some of them, and which ones depends on the solver.
    """
    found, waiting, step = {}, [], 0
    for match in LINE.finditer((job / "engine_0" / "logfile.txt").read_text()):
        value = next(v for v in match.groups()[1::2] if v)
        if match["step"]:
            step = int(value)
        elif match["failed"]:
            waiting.append(leaf(value))
        else:
            found |= {name: (step, job / value) for name in waiting}
            waiting = []
    return found


def side_by_side(config: Config, workspace: formal.Workspace, path: Path, step: int) -> dict:
    """The ports of both designs, on the inputs of the counterexample."""
    trace = read_trace(path)
    ports = {n: c for n, c in trace.top_signals().items()
             if n in port_names((HERE / RTL).read_text(), config.top)}  # fmt: skip
    rows = trace.rows[:step]
    golden = (HERE / RTL).read_text()
    header = golden[: golden.index(");")]
    inputs = re.findall(r"input\s+logic\s*(?:\[\d+:0\])?\s*(\w+)", header)
    inputs.remove(config.clock)
    outputs = [n for n in ports if n not in inputs and n != config.clock]

    def width(name: str) -> str:
        return f"[{trace.widths[ports[name]] - 1}:0]"

    # Ports of the wrapper, so that no signal is optimised away.
    names = [(f"in_{n}", n) for n in inputs]
    names += [(f"{side}_{n}", n) for n in outputs for side in ("gold", "gate")]
    declared = "".join(f",\n  output logic {width(n)} {shown}" for shown, n in names)
    values = "".join(
        f"      {k}: begin "
        + " ".join(
            f"in_{n} = {trace.widths[ports[n]]}'b{trace.value(row, ports[n]).replace('x', '0')};"
            for n in inputs
        )
        + " end\n"
        for k, row in enumerate(rows)
    )
    zero = " ".join(f"in_{n} = '0;" for n in inputs)

    def instance(module: str, side: str) -> str:
        links = [f".{config.clock}(clk)", *(f".{n}(in_{n})" for n in inputs),
                 *(f".{n}({side}_{n})" for n in outputs)]  # fmt: skip
        return f"  {module} u_{side} ({', '.join(links)});\n"

    text = (
        f"module both (input logic clk{declared});\n  logic [7:0] n = '0;\n"
        "  always @(posedge clk) n <= n + 8'd1;\n"
        f"  always_comb begin\n    {zero}\n    case (n)\n{values}      default: ;\n"
        f"    endcase\n  end\n{instance(config.top, 'gold')}{instance('defective', 'gate')}"
        f"  c_end: cover property (@(posedge clk) n == 8'd{step});\nendmodule\n"
    )
    defective = config.rtl[0].read_text().replace(f"module {config.top}", "module defective")
    for name, content in (("both", text), ("golden", golden), ("defective", defective)):
        (workspace.path / f"{name}.sv").write_text(content)
    files = ["golden.sv", "defective.sv", "both.sv"]
    workspace.write_sections("both", {
        "options": ["mode cover", f"depth {step + 2}", "timeout 120"],
        "engines": ["smtbmc bitwuzla"],
        "script": [*" ".join([*read_slang(), "--top", "both", *files]).split("; "),
                   "prep -top both"],
        "files": files,
    })  # fmt: skip
    result = run_sby("both", workspace.path)
    if result.status != "PASS":
        raise SystemExit(f"the side by side run did not finish: {result.status} {result.message}")
    found = next((workspace.path / "both" / "engine_0").glob("trace*.vcd"))
    again = read_trace(found)
    signals = again.top_signals()
    for k, row in enumerate(rows):
        for name in outputs:
            old = trace.value(row, ports[name])
            new = again.value(again.rows[k], signals[f"gate_{name}"])
            if old != new:
                raise SystemExit(f"cycle {k}: {name} is {new}, not {old} as in the counterexample")
    shown = witness.extract(found, witness.Layout(config, workspace.path), config.clock, step - 1)
    if shown is None:
        raise SystemExit("the outputs of both designs are equal, so the assertion is wrong")
    return shown


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare with bug_hunt.json")
    parser.add_argument("--suite", type=Path, default=HERE / PROPOSAL)
    parser.add_argument("--out", type=Path, default=HERE / "bug_hunt.json")
    args = parser.parse_args()
    suite = args.suite.read_text()
    with tempfile.TemporaryDirectory() as scratch:
        bugs = [hunt(name, suite, Path(scratch)) for name in TITLES]
    result = {
        "schema": "lemma-gate/bug-hunt/v1",
        "suite_sha256": hashlib.sha256(suite.encode()).hexdigest(),
        "clock": "clk_i",
        "bugs": bugs,
    }
    for bug in bugs:
        print(f"{bug['id']:<26} {'found' if bug['detected'] else 'MISSED':<7} "
              f"{bug['assertion'] or '-'}, cycle {bug['cycle']}, "
              f"{len(bug['failed_assertions'])} assertions fail")  # fmt: skip
    if args.check:
        recorded = json.loads((HERE / "bug_hunt.json").read_text())
        same = recorded["suite_sha256"] == result["suite_sha256"] and all(
            [a[k] for k in SAME] == [b[k] for k in SAME]
            for a, b in zip(recorded["bugs"], bugs, strict=True)
        )
        print(f"bug hunt: {'identical' if same else 'DIFFERENT'}")
        return 0 if same else 1
    args.out.write_text(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
