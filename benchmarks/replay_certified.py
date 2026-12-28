#!/usr/bin/env python3
"""Grade a certified benchmark again, and compare the result with the recorded one.

    python3 benchmarks/replay_certified.py opentitan_rv_timer [--out NEW_DIRECTORY]

The folder ``certified`` of each benchmark has the config, the record, and the salt that was secret
until the record was sealed. The design and the assertions are those of the older record beside it.
Nothing here needs a model, and only the first step, which gets the pinned files of upstream,
needs a network.

What is compared is the cross-host digest: every input, setting and tool version, every property,
every fault with its outcome and its class. Times and memory are measured, so they are printed and
not compared. Exit code 0 means that the result is the recorded one, whatever its verdict is.

The proofs of a large block can be shared by several machines, see lemma_gate/shares.py. Each share
writes answers into a folder, and the run without ``--share`` reads them and writes the record:

    replay_certified.py opentitan_xbar_main --answers DIR --share golden
    replay_certified.py opentitan_xbar_main --answers DIR --share witnesses:1/8    (up to 8/8)
    replay_certified.py opentitan_xbar_main --answers DIR --share proofs:1/8       (up to 8/8)
    replay_certified.py opentitan_xbar_main --answers DIR --out NEW_DIRECTORY
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from lemma_gate import answers, lvef, pipeline, salt, shares
from lemma_gate.config import load
from lemma_gate.report import TELEMETRY, as_version, cross_host_digest
from lemma_gate.salt import SALT_VARIABLE
from lemma_gate.tools import default_jobs, versions_of_job

HERE = Path(__file__).resolve().parent
NAMES = sorted(p.parent.parent.name for p in HERE.glob("*/certified/lemma.yaml"))


def fetch(folder: Path) -> None:
    """The pinned files of upstream, if the benchmark has any."""
    script = folder / "fetch.py"
    if script.exists():
        subprocess.run([sys.executable, str(script)], check=True)


def say(line: str) -> None:
    print(f"{time.strftime('%H:%M:%S')}  {line}", flush=True)


def reveal(sealed: Path, out: Path) -> None:
    """The salt goes public with the record that it was secret for, and only if it is the one whose
    hash was published before the run."""
    promised = json.loads((sealed / "holdout_commitment.json").read_text(encoding="utf-8"))
    if (secret := salt.read()) and salt.commitment(secret) == promised["salt_sha256"]:
        (out / "revealed_salt.txt").write_text(secret + "\n", encoding="utf-8")
        print("The salt of the published hash is in revealed_salt.txt.")


def show(record: dict) -> None:
    mutation = record["stages"]["mutation"]
    for split in ("tuning", "held_out"):
        score = mutation.get(split)
        if score:
            of = score["total"] - score["proven_equivalent_design"]
            print(
                f"{split:<9} {score['killed']} of {of} certified ({score['killed_sim']} in the "
                f"simulation), {score['certified_escapes']} certified escapes, "
                f"{score['assumption_masked']} masked, "
                f"{score['proven_equivalent_design']} equivalent"
            )
    if cost := record.get(TELEMETRY):
        print(
            f"measured  {cost['mutants_per_minute']} faults/min, peak {cost['peak_rss_mb']} MB, "
            f"{cost['wall_s']} s in total"
        )
    print(f"result    {record['verdict']}, {lvef.label(record)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", choices=NAMES)
    parser.add_argument("--out", type=Path, help="keep the result in this new directory")
    parser.add_argument("--jobs", "--max-workers", type=int, default=default_jobs())
    parser.add_argument("--record", action="store_true", help="there is no record to compare yet")
    parser.add_argument("--answers", type=Path, metavar="DIR", help="a store of solver answers")
    parser.add_argument("--share", type=shares.read, help="do one share of the work, no record")
    args = parser.parse_args()
    if args.share and not args.answers:
        parser.error("--share needs --answers, the folder for what it finds")
    answers.use(args.answers, versions_of_job)  # before the change of the directory
    if args.out and args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    folder = HERE / args.name
    fetch(folder)
    sealed = folder / "certified"
    if (known := sealed / "revealed_salt.txt").exists():
        os.environ[SALT_VARIABLE] = known.read_text(encoding="utf-8").strip()
    os.chdir(sealed)
    config = load("lemma.yaml")
    with tempfile.TemporaryDirectory() as scratch:
        out = args.out or Path(scratch) / "out"
        if args.share:
            with shares.Notes(args.share, args.jobs):
                pipeline.run_check(config, out, args.jobs, progress=say, share=args.share)
            print(f"store     {answers.STORE.found} answers found, {answers.STORE.kept} added")
            return 0
        found = pipeline.run_check(config, out, args.jobs, progress=say, keep_stopped=True)
    if answers.STORE:
        print(f"store     {answers.STORE.found} answers found, {answers.STORE.kept} added")
    show(found)
    if args.record:
        return 0
    if not (sealed / "attestation.json").exists():
        print("There is no sealed record yet. This run may become it: see holdout_commitment.json.")
        if args.out and found["verdict"] != "NOT_ISSUED":
            reveal(sealed, args.out)
        return 1
    recorded = json.loads((sealed / "attestation.json").read_text(encoding="utf-8"))
    ours, theirs = (r["tools"]["lemma-gate"] for r in (found, recorded))
    if ours != theirs:
        print(f"version   this is lemma-gate {ours}; compared as if it were {theirs}")
        found = as_version(found, theirs)
    digests = [cross_host_digest(r) for r in (recorded, found)]
    print(f"recorded  cross-host {digests[0]}\nfound     cross-host {digests[1]}")
    same = digests[0] == digests[1]
    print("identical" if same else "DIFFERENT")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
