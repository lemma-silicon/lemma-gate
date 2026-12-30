#!/usr/bin/env python3
"""Repeat the sealed grade of this benchmark and compare it with the recorded one.

    python3 benchmarks/opentitan_rv_timer/replay.py

It fetches the pinned files first. It needs lemma-gate and the tools listed in
attestation.json, and no model. Exit code 0 means that the result is the recorded one,
also if the recorded verdict is FAIL.

The bytes of attestation.json are the same only on the platform that wrote it, because
the Yosys version line names its compiler. On another platform the cross-host digest is
compared. It leaves out that compiler, the container record, and which of several broken
assertions the solver shows for a killed mutant. --exact FILE also asks for the same
bytes as FILE. If this is another release of lemma-gate than the recorded one, its version
is set to the recorded one before the comparison, and the script says so.

Two solvers run at once, as in the recorded run. The check of some equivalent mutants takes
about a minute then, and the limit in lemma.yaml is 120 seconds. With more solvers than real
cores, or on a slow one, it can run out. That changes no rate, but the script reports a different
result. --time-scale 3 gives every solver job three times its limit. That can turn "no result in
time" into a result, and never one result into another. The comparison is the same.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from fetch import fetch

from lemma_agent.engine import replay, stage_inputs
from lemma_gate import equivalence, formal
from lemma_gate.agent_api import PROPOSAL
from lemma_gate.config import load
from lemma_gate.report import as_version, cross_host_digest, text
from lemma_gate.tools import default_jobs

HERE = Path(__file__).resolve().parent
METHOD = "bounded"  # of the release that sealed this record. Later ones grade in another way.


def more_time(scale: int) -> None:
    """Multiply the time limit in each job file by ``scale``."""

    def scaled(run_sby):
        def run(job: str, cwd: Path):
            path = cwd / f"{job}.sby"
            text = path.read_text("utf-8")
            text = re.sub(r"(?m)^timeout (\d+)$", lambda m: f"timeout {int(m[1]) * scale}", text)
            path.write_text(text, "utf-8")
            return run_sby(job, cwd)

        return run

    for module in (formal, equivalence):
        module.run_sby = scaled(module.run_sby)


def grade(out: Path, jobs: int, exact: Path | None) -> int:
    # The salt was secret until the grade was sealed. It is published for this replay.
    os.environ["LEMMA_GATE_HELD_OUT_SALT"] = (HERE / "revealed_salt.txt").read_text().strip()
    with tempfile.TemporaryDirectory() as scratch:
        bundle = Path(scratch) / "bundle"
        staged = stage_inputs(load(HERE / "lemma.yaml", METHOD), bundle)
        shutil.copyfile(HERE / PROPOSAL, bundle / PROPOSAL)
        result = replay(bundle, staged.name, out, jobs, METHOD)
    recorded = json.loads((HERE / "attestation.json").read_text())
    for split in ("tuning", "held_out"):
        score = result["stages"]["mutation"][split]
        print(
            f"{split:<9} {score['killed']}/{score['total']} killed, "
            f"{score['proven_equivalent']} proven equivalent, "
            f"{score['survived_real']} other survivors, raw {score['raw_kill_rate']:.2%}, "
            f"effective {score['effective_kill_rate']:.2%}"
        )
    ours, theirs = (r["tools"]["lemma-gate"] for r in (result, recorded))
    if ours != theirs:
        print(f"version   this is lemma-gate {ours}; compared as if it were {theirs}")
        result = as_version(result, theirs)
    for name, record in (("recorded", recorded), ("found", result)):
        print(f"{name:<9} file {hashlib.sha256(text(record).encode()).hexdigest()}")
        print(f"{'':<9} cross-host {cross_host_digest(record)}")
    same = cross_host_digest(result) == cross_host_digest(recorded)
    print(f"result    {'identical' if same else 'DIFFERENT'}, verdict {result['verdict']}")
    if exact:
        same_file = text(result) == exact.read_text()
        print(f"{exact.name}: {'identical, byte for byte' if same_file else 'DIFFERENT'}")
        same = same and same_file
    return 0 if same else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="keep the result in this new directory")
    parser.add_argument("--exact", type=Path, help="a recorded file that must be met exactly")
    parser.add_argument("--jobs", "--max-workers", type=int, default=min(2, default_jobs()))
    parser.add_argument("--time-scale", type=int, default=1, help="for a slower machine")
    args = parser.parse_args()
    if args.out and args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    fetch(HERE / "opentitan")
    if args.time_scale != 1:
        more_time(args.time_scale)
    with tempfile.TemporaryDirectory() as scratch:
        return grade(args.out or Path(scratch) / "out", args.jobs, args.exact)


if __name__ == "__main__":
    sys.exit(main())
