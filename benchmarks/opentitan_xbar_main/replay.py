#!/usr/bin/env python3
"""Repeat the sealed grade of this benchmark and compare it with the recorded one.

    python3 benchmarks/opentitan_xbar_main/replay.py

It fetches the pinned files first. It needs lemma-gate and the tools listed in
attestation.json, and no model. Exit code 0 means that the result is the recorded one,
also if the recorded verdict is FAIL.

Memory, solver times and the number of workers are measured, so they are never the same twice.
They stand in the field "telemetry", which is in no digest and is left out of every comparison
here. The bytes of the rest are the same only on the platform that wrote them, because the Yosys
version line names its compiler. On another platform the cross-host digest is compared. It
leaves out that compiler, the container record, and which of several broken assertions the solver
shows for a killed mutant. --exact FILE also asks for the same bytes as FILE. If this is another
release of lemma-gate than the recorded one, its version is set to the recorded one before the
comparison, and the script says so.

Two solvers run at once, as in the recorded run. Each needs up to 1 GB of memory.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from fetch import fetch

from lemma_agent.engine import replay, stage_inputs
from lemma_gate.agent_api import PROPOSAL
from lemma_gate.config import load
from lemma_gate.report import TELEMETRY, as_version, cross_host_digest, text, without_telemetry
from lemma_gate.tools import default_jobs

HERE = Path(__file__).resolve().parent


def grade(out: Path, jobs: int, exact: Path | None) -> int:
    # The salt was secret until the grade was sealed. It is published for this replay.
    os.environ["LEMMA_GATE_HELD_OUT_SALT"] = (HERE / "revealed_salt.txt").read_text().strip()
    with tempfile.TemporaryDirectory() as scratch:
        bundle = Path(scratch) / "bundle"
        staged = stage_inputs(load(HERE / "lemma.yaml"), bundle)
        shutil.copyfile(HERE / PROPOSAL, bundle / PROPOSAL)
        result = replay(bundle, staged.name, out, jobs)
    recorded = json.loads((HERE / "attestation.json").read_text())
    cost = result[TELEMETRY]
    print(
        f"telemetry peak {cost['peak_rss_mb']} MB, solver p50/p95/max "
        f"{cost['solver_p50_p95_max_s']} s, {cost['mutants_per_minute']} mutants/min, "
        f"{cost['wall_s']} s in total"
    )
    result, recorded = without_telemetry(result), without_telemetry(recorded)
    for split in ("tuning", "held_out"):
        score = result["stages"]["mutation"][split]
        print(
            f"{split:<9} {score['killed']}/{score['total']} killed, "
            f"{score['proven_equivalent']} proven equivalent, "
            f"{score['survived_real']} other survivors, {score['equiv_undecided']} undecided, "
            f"raw {score['raw_kill_rate']:.2%}, "
            f"effective {score['effective_kill_rate']:.2%}, 95 % intervals "
            f"{score['confidence_intervals']}"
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
        same_file = text(result) == text(without_telemetry(json.loads(exact.read_text())))
        same_text = "identical, byte for byte, without the telemetry"
        print(f"{exact.name}: {same_text if same_file else 'DIFFERENT'}")
        same = same and same_file
    return 0 if same else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="keep the result in this new directory")
    parser.add_argument("--exact", type=Path, help="a recorded file that must be met exactly")
    parser.add_argument("--jobs", "--max-workers", type=int, default=min(2, default_jobs()))
    args = parser.parse_args()
    if args.out and args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    fetch(HERE / "opentitan")
    with tempfile.TemporaryDirectory() as scratch:
        return grade(args.out or Path(scratch) / "out", args.jobs, args.exact)


if __name__ == "__main__":
    sys.exit(main())
