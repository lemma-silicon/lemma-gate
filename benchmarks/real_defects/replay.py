#!/usr/bin/env python3
"""Repeat the real-defect benchmark and compare it with the recorded result.

    python3 benchmarks/real_defects/replay.py [--out NEW_DIRECTORY]

The recorded result has the class of each historical defect, the assertion that found it, its
cycle, and the certified kill rate of each suite. All of that has to be the same. The hash of each
attestation is left out, because its bytes name the platform. Exit code 0 means that the result is
the recorded one, also if a suite missed a defect.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from lemma_gate import real_defects
from lemma_gate.tools import default_jobs

HERE = Path(__file__).resolve().parent
RECORD = HERE / "real_defects.json"


def comparable(record: dict) -> dict:
    rows = json.loads(json.dumps(record["defects"]))
    for row in rows:
        row.get("planted_faults", {}).pop("attestation_sha256", None)
    return {**record, "defects": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="keep the result in this new directory")
    parser.add_argument("--jobs", "--max-workers", type=int, default=default_jobs())
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        out = args.out or Path(scratch) / "out"
        found = real_defects.run(
            HERE / "defects.yaml", out, args.jobs, progress=lambda line: print(line, flush=True)
        )
        text = json.dumps(found, indent=2, sort_keys=True) + "\n"
        (out / "real_defects.json").write_text(text, encoding="utf-8")
        shown = real_defects.text(found)
        (out / "REAL_DEFECTS.md").write_text(shown, encoding="utf-8")
    print("\n" + shown)
    recorded = json.loads(RECORD.read_text(encoding="utf-8"))
    same = comparable(found) == comparable(recorded)
    print("identical to the record" if same else "DIFFERENT from the record")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
