#!/usr/bin/env python3
"""Repeat a grade of this benchmark, or the proofs about the survivors, and compare.

    python3 benchmarks/opentitan_tlul_adapter_sram/replay.py               # the sealed grade
    python3 benchmarks/opentitan_tlul_adapter_sram/replay.py --baseline    # the baseline
    python3 benchmarks/opentitan_tlul_adapter_sram/replay.py --survivors   # equivalence.json

All of them fetch the pinned RTL first. They need lemma-gate 0.2 and the tools listed in
attestation.json. Exit code 0 means that the result is the recorded one.

The bytes of attestation.json are the same only on the platform that wrote it, because
the Yosys version line names its compiler. On another platform the cross-host digest is
compared. It leaves out that compiler, the container record, and which of several broken
assertions the solver shows for a killed mutant. Nothing else is left out.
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
from lemma_gate import equiv, pipeline
from lemma_gate.agent_api import PROPOSAL
from lemma_gate.config import load
from lemma_gate.report import cross_host_digest

HERE = Path(__file__).resolve().parent
ENVIRONMENT = "  - env/sram_env.sv\n"


def grade(out: Path, jobs: int, baseline: bool) -> int:
    # The salt was secret until the grade was sealed. It is published for this replay.
    os.environ["LEMMA_GATE_HELD_OUT_SALT"] = (HERE / "revealed_salt.txt").read_text().strip()
    config = load(HERE / "lemma.yaml")
    with tempfile.TemporaryDirectory() as scratch:
        bundle = Path(scratch) / "bundle"
        staged = stage_inputs(config, bundle)
        if baseline:
            # The configuration of the baseline has one line more: its checker.
            text = staged.read_text().replace(ENVIRONMENT, f"{ENVIRONMENT}  - baseline.sv\n")
            staged.write_text(text)
            shutil.copyfile(HERE / "baseline.sv", bundle / "baseline.sv")
            workspace = Path(scratch) / "out"
            result = pipeline.run_check(load(staged), workspace, jobs)
            out.mkdir(parents=True, exist_ok=True)
            for name in ("attestation.json", "REPORT.md"):
                shutil.copyfile(workspace / name, out / name)
        else:
            shutil.copyfile(HERE / PROPOSAL, bundle / PROPOSAL)
            result = replay(bundle, staged.name, out, jobs)
    expected = (HERE / ("baseline_" * baseline + "attestation.json")).read_bytes()
    found = (out / "attestation.json").read_bytes()
    recorded = json.loads(expected)
    for split in ("tuning", "held_out"):
        score = result["stages"]["mutation"][split]
        print(f"{split:<9} {score['killed']}/{score['total']} killed")
    same_bytes = found == expected
    same_result = cross_host_digest(result) == cross_host_digest(recorded)
    for name, data, record in (("recorded", expected, recorded), ("found", found, result)):
        print(f"{name:<9} file {hashlib.sha256(data).hexdigest()}")
        print(f"{'':<9} cross-host {cross_host_digest(record)}")
    if not same_bytes:
        for key in sorted(k for k in recorded | result if recorded.get(k) != result.get(k)):
            print(f"differs   {key}")
        shown = [
            {
                m["id"]: m["killed_by"]
                for split in ("tuning", "held_out")
                for m in data["stages"]["mutation"][split]["mutants"]
            }
            for data in (recorded, result)
        ]
        others = sum(shown[0][i] != shown[1].get(i) for i in shown[0])
        print(f"killed_by names another broken assertion for {others} mutant(s)")
        if recorded["tools"] != result["tools"]:
            print(f"tools     {result['tools']}")
    print(f"bytes     {'identical' if same_bytes else 'different'}")
    print(f"result    {'identical' if same_result else 'DIFFERENT'}, verdict {result['verdict']}")
    return 0 if same_result else 1


def survivors(out: Path, jobs: int) -> int:
    """Prove again which survivors of the recorded grade are equivalent to the design."""
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HERE / "attestation.json", out / "attestation.json")
    equiv.run(load(HERE / "lemma.yaml"), out, jobs, progress=lambda text: print(text, flush=True))
    same = (out / "equivalence.json").read_bytes() == (HERE / "equivalence.json").read_bytes()
    print(f"equivalence.json {'identical' if same else 'DIFFERENT'}")
    return 0 if same else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--baseline", action="store_true", help="grade baseline.sv instead")
    which.add_argument("--survivors", action="store_true", help="repeat equivalence.json instead")
    parser.add_argument("--out", type=Path, help="keep the result in this new directory")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.out and args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    fetch(HERE / "opentitan")
    with tempfile.TemporaryDirectory() as scratch:
        out = args.out or Path(scratch) / "out"
        if args.survivors:
            return survivors(out, args.jobs)
        return grade(out, args.jobs, args.baseline)


if __name__ == "__main__":
    sys.exit(main())
