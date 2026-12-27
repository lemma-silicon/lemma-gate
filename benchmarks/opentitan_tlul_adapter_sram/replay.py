#!/usr/bin/env python3
"""Repeat a grade of this benchmark and compare it with the recorded one.

    python3 benchmarks/opentitan_tlul_adapter_sram/replay.py               # the sealed grade
    python3 benchmarks/opentitan_tlul_adapter_sram/replay.py --baseline    # the baseline

Both fetch the pinned RTL first. They need lemma-gate 0.3 or 0.4 and the other tools
listed in attestation.json. Exit code 0 means that the result is the recorded one.

The recorded files are from lemma-gate 0.3.0. A newer release writes its own version into
an attestation, so that version is set to the recorded one before the comparison. The
script says so when it does. --exact FILE also asks for the same bytes as FILE.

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
from lemma_gate import formal, pipeline
from lemma_gate.agent_api import PROPOSAL
from lemma_gate.config import load
from lemma_gate.report import as_version, cross_host_digest, text
from lemma_gate.tools import default_jobs

HERE = Path(__file__).resolve().parent
METHOD = "bounded"  # of the release that sealed this record. Later ones grade in another way.
TOO_SLOW = 3  # the time limit of that release stopped a proof. This says nothing about the result
SUITE = "  - base_suite.sv "
ATTEMPTS = 3  # of each unbounded proof of the design at once; the first one that ends counts


def start_proofs_several_times() -> None:
    """ABC searches in another order each time, and one of these proofs can take a minute or more
    than the 15 minutes that the config allows. That says nothing about the result, which is the
    same whichever attempt ends first. The settings in the attestation do not change."""
    write_job = formal.Workspace.write_job

    def write(self, job: str, mode: str, engine: str, *rest, **named) -> None:
        if mode == "prove" and job.startswith("golden_prove"):
            engine = "\n".join([engine] * ATTEMPTS)
        write_job(self, job, mode, engine, *rest, **named)

    formal.Workspace.write_job = write


def grade(out: Path, jobs: int, baseline: bool, exact: Path | None) -> int:
    # The salt was secret until the grade was sealed. It is published for this replay.
    os.environ["LEMMA_GATE_HELD_OUT_SALT"] = (HERE / "revealed_salt.txt").read_text().strip()
    config = load(HERE / "lemma.yaml", METHOD)
    with tempfile.TemporaryDirectory() as scratch:
        bundle = Path(scratch) / "bundle"
        staged = stage_inputs(config, bundle)
        if baseline:
            # The configuration of the baseline names its checker in place of the suite.
            staged.write_text(staged.read_text().replace(SUITE, "  - baseline.sv "))
            shutil.copyfile(HERE / "baseline.sv", bundle / "baseline.sv")
            workspace = Path(scratch) / "out"
            result = pipeline.run_check(load(staged, METHOD), workspace, jobs)
            out.mkdir(parents=True, exist_ok=True)
            for name in ("attestation.json", "REPORT.md"):
                shutil.copyfile(workspace / name, out / name)
        else:
            shutil.copyfile(HERE / PROPOSAL, bundle / PROPOSAL)
            result = replay(bundle, staged.name, out, jobs, METHOD)
    expected = (HERE / ("baseline_" * baseline + "attestation.json")).read_bytes()
    recorded = json.loads(expected)
    ours, theirs = (r["tools"]["lemma-gate"] for r in (result, recorded))
    if ours != theirs:
        print(f"version   this is lemma-gate {ours}; compared as if it were {theirs}")
        result = as_version(result, theirs)
    found = text(result).encode()
    if result["stages"]["mutation"]["status"] == "NOT_RUN":
        reasons = result["stages"]["soundness"]["reasons"]
        print(f"no grade  {'; '.join(reasons)}")
        return TOO_SLOW if any("TIMEOUT" in reason for reason in reasons) else 1
    for split in ("tuning", "held_out"):
        score = result["stages"]["mutation"][split]
        print(
            f"{split:<9} {score['killed']}/{score['total']} killed, "
            f"{score['proven_equivalent']} proven equivalent, raw {score['raw_kill_rate']:.2%}, "
            f"effective {score['effective_kill_rate']:.2%}"
        )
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
    if exact:
        same_file = found == exact.read_bytes()
        print(f"{exact.name}: {'identical, byte for byte' if same_file else 'DIFFERENT'}")
        return 0 if same_result and same_file else 1
    return 0 if same_result else 1


def main() -> int:
    """Exit code 0: the recorded result, 1: another one, 3: this machine is too slow to tell."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", action="store_true", help="grade baseline.sv instead")
    parser.add_argument("--out", type=Path, help="keep the result in this new directory")
    parser.add_argument("--exact", type=Path, help="a recorded file that must be met exactly")
    parser.add_argument("--jobs", "--max-workers", type=int, default=default_jobs())
    args = parser.parse_args()
    if args.out and args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    fetch(HERE / "opentitan")
    start_proofs_several_times()
    with tempfile.TemporaryDirectory() as scratch:
        return grade(args.out or Path(scratch) / "out", args.jobs, args.baseline, args.exact)


if __name__ == "__main__":
    sys.exit(main())
