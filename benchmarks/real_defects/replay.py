#!/usr/bin/env python3
"""Repeat the real-defect benchmark and compare it with the recorded result.

    python3 benchmarks/real_defects/replay.py [--out NEW_DIRECTORY] [--benchmark blind_defects]

The recorded result has the class of each historical defect, the assertion that found it, its
cycle, and the certified kill rate of each suite with the cross-host digest of its record. All of
that has to be the same. The digest covers the version of lemma-gate, so another release is compared
as if it were the one that made the record. Exit code 0 means that the result is the recorded one,
also if a suite missed a defect.

If the wall clock stopped a check of a grade, its digest is not compared, and everything else is.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from lemma_gate import __version__, real_defects
from lemma_gate.report import as_version, cross_host_digest
from lemma_gate.tools import default_jobs

HERE = Path(__file__).resolve().parent
# The benchmark, and the lemma-gate that made its record.
RECORDED_BY = {"real_defects": "1.0.0", "blind_defects": "1.1.0"}


def as_recorded(found: dict, out: Path, version: str) -> dict:
    """The result with the digests that ``version`` gives to the same grades."""
    rows = []
    for row in found["defects"]:
        grade = json.loads((out / row["id"] / "attestation.json").read_text(encoding="utf-8"))
        planted = row["planted_faults"]
        assert planted["cross_host_sha256"] == cross_host_digest(grade)
        same = cross_host_digest(as_version(grade, version))
        rows.append({**row, "planted_faults": {**planted, "cross_host_sha256": same}})
    return {**found, "defects": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="keep the result in this new directory")
    parser.add_argument("--jobs", "--max-workers", type=int, default=default_jobs())
    parser.add_argument("--benchmark", choices=sorted(RECORDED_BY), default="real_defects")
    args = parser.parse_args()
    folder, version = HERE.parent / args.benchmark, RECORDED_BY[args.benchmark]
    with tempfile.TemporaryDirectory() as scratch:
        out = args.out or Path(scratch) / "out"
        found = real_defects.run(
            folder / "defects.yaml", out, args.jobs, progress=lambda line: print(line, flush=True)
        )
        text = json.dumps(found, indent=2, sort_keys=True) + "\n"
        (out / "real_defects.json").write_text(text, encoding="utf-8")
        shown = real_defects.text(found)
        (out / "REAL_DEFECTS.md").write_text(shown, encoding="utf-8")
        if __version__ != version:
            print(f"this is lemma-gate {__version__}; compared as if it were {version}")
            found = as_recorded(found, out, version)
    print("\n" + shown)
    recorded = json.loads((folder / "real_defects.json").read_text(encoding="utf-8"))
    same, stopped = real_defects.same(json.loads(json.dumps(found)), recorded)
    if stopped:
        names = ", ".join(stopped)
        print(f"The wall clock stopped a check of {names}, here or in the record.")
        print("The digest depends on the machine there, so all but the digest is compared.")
    print("identical to the record" if same else "DIFFERENT from the record")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
