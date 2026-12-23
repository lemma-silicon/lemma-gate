#!/usr/bin/env python3
"""Repeat the sealed grade: fetch the pinned RTL, run the gate, compare the bytes.

    python3 benchmarks/opentitan_tlul_adapter_sram/replay.py

It needs lemma-gate 0.2 and the tools listed in attestation.json. With other tool
versions the verdicts should agree, and the digest differs because the versions
are part of the attestation.
"""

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

HERE = Path(__file__).resolve().parent


def main() -> int:
    # The salt was secret until the grade was sealed. It is published for this replay.
    os.environ["LEMMA_GATE_HELD_OUT_SALT"] = (HERE / "revealed_salt.txt").read_text().strip()
    fetch(HERE / "opentitan")
    config = load(HERE / "lemma.yaml")
    with tempfile.TemporaryDirectory() as scratch:
        bundle = Path(scratch) / "bundle"
        stage_inputs(config, bundle)
        shutil.copyfile(HERE / PROPOSAL, bundle / PROPOSAL)
        out = Path(scratch) / "out"
        jobs = min(4, os.cpu_count() or 1)
        result = replay(bundle, config.name(config.path), out, jobs)
        found = (out / "attestation.json").read_bytes()
    expected = (HERE / "attestation.json").read_bytes()
    for split in ("tuning", "held_out"):
        score = result["stages"]["mutation"][split]
        print(f"{split:<9} {score['killed']}/{score['total']} killed")
    print(f"expected  {hashlib.sha256(expected).hexdigest()}")
    print(f"found     {hashlib.sha256(found).hexdigest()}")
    if found == expected:
        print(f"identical, verdict {result['verdict']}")
        return 0
    recorded = json.loads(expected)
    if recorded["tools"] != result["tools"]:
        print(f"other tool versions: {result['tools']}")
    same = recorded["stages"]["mutation"] == result["stages"]["mutation"]
    print(f"DIFFERENT, the mutation results are {'the same' if same else 'not the same'}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
