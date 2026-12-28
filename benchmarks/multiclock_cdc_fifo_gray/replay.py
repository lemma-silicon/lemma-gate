#!/usr/bin/env python3
"""Prove and grade the clock domain crossing of this benchmark again, and compare the result.

    python3 benchmarks/multiclock_cdc_fifo_gray/replay.py

It fetches the pinned files first. It needs lemma-gate and the tools listed in
attestation.json, and no model. Exit code 0 means that the result is the recorded one, also if
the recorded verdict is FAIL.

The bytes of attestation.json are the same only on the platform that wrote it, because the Yosys
version line names its compiler. On another platform the cross-host digest is compared. It leaves
out that compiler, the container record, and which of several broken assertions the solver shows
for a killed mutant. --exact FILE also asks for the same bytes as FILE. If this is another release
of lemma-gate than the recorded one, its version is set to the recorded one before the comparison,
and the script says so.
"""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

from fetch import fetch

from lemma_gate import executive, html_report
from lemma_gate.config import load
from lemma_gate.pipeline import run_check
from lemma_gate.report import as_version, cross_host_digest, text
from lemma_gate.tools import default_jobs

HERE = Path(__file__).resolve().parent
METHOD = "bounded"  # of the release that sealed this record. Later ones grade in another way.
KEPT = ("attestation.json", "REPORT.md", "witnesses.json")


def grade(work: Path, out: Path | None, jobs: int, exact: Path | None) -> int:
    fetch(work)
    shutil.copyfile(HERE / "lemma.yaml", work / "lemma.yaml")
    shutil.copytree(HERE / "sva", work / "sva")
    result = run_check(load(work / "lemma.yaml", METHOD), work / "run", jobs, progress=print)
    if out:
        out.mkdir(parents=True, exist_ok=True)
        for name in KEPT:
            shutil.copyfile(work / "run" / name, out / name)
        html_report.write(out / "attestation.json", out / "report.html")
        executive.write(out / "attestation.json", out / "executive_triage.html")
    return 0 if compare(result, exact) else 1


def compare(result: dict, exact: Path | None) -> bool:
    """Print both digests, and say whether the result is the recorded one."""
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
    return same


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="keep the result in this new directory")
    parser.add_argument("--exact", type=Path, help="a recorded file that must be met exactly")
    parser.add_argument("--jobs", "--max-workers", type=int, default=min(2, default_jobs()))
    args = parser.parse_args()
    if args.out and args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    exact = args.exact and args.exact.resolve()
    with tempfile.TemporaryDirectory() as scratch:
        return grade(Path(scratch).resolve(), args.out and args.out.resolve(), args.jobs, exact)


if __name__ == "__main__":
    sys.exit(main())
