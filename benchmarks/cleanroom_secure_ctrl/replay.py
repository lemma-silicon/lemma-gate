#!/usr/bin/env python3
"""Repeat the sealed grade of this benchmark and compare it with the recorded one.

    python3 benchmarks/cleanroom_secure_ctrl/replay.py

It needs lemma-gate and the tools listed in attestation.json, and no model. Exit code 0 means
that the result is the recorded one, also if the recorded verdict is FAIL.

The bytes of attestation.json are the same only on the platform that wrote it, because
the Yosys version line names its compiler. On another platform the cross-host digest is
compared. It leaves out that compiler, the container record, and which of several broken
assertions the solver shows for a killed mutant. --exact FILE also asks for the same
bytes as FILE. If this is another release of lemma-gate than the recorded one, its version
is set to the recorded one before the comparison, and the script says so.

bug_hunt.py --check repeats the other part of the benchmark, the search for the planted bugs.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from lemma_agent.engine import replay, stage_inputs
from lemma_gate.agent_api import PROPOSAL
from lemma_gate.config import load
from lemma_gate.report import as_version, cross_host_digest, text
from lemma_gate.tools import default_jobs

HERE = Path(__file__).resolve().parent
METHOD = "bounded"  # of the release that sealed this record. Later ones grade in another way.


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
    args = parser.parse_args()
    if args.out and args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    with tempfile.TemporaryDirectory() as scratch:
        return grade(args.out or Path(scratch) / "out", args.jobs, args.exact)


if __name__ == "__main__":
    sys.exit(main())
