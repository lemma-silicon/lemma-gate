#!/usr/bin/env python3
"""Check each rule of findings.sv on the pinned RTL, one at a time.

    python3 benchmarks/opentitan_tlul_adapter_sram/findings/check.py [OUT]

The f_* rules should FAIL and the g_* rule should PASS. Traces go to OUT.
"""

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from fetch import fetch  # noqa: E402

from lemma_agent import sva  # noqa: E402
from lemma_gate import formal  # noqa: E402
from lemma_gate.config import load  # noqa: E402


def main() -> int:
    fetch(HERE.parent / "opentitan")
    config = load(HERE.parent / "lemma.yaml")
    source = (HERE / "findings.sv").read_text()
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="findings-"))
    as_expected = True
    for name in sorted(sva.labels(source)):
        workspace = formal.Workspace(config, out / name)
        workspace.add_proposal("findings.sv", sva.remove(source, sva.labels(source) - {name}))
        result = formal.check_golden(workspace, 3)["soundness"]
        steps = [f["step"] for f in result["failures"] if f["mode"] == "bmc"]
        print(f"{result['status']}  {name}" + (f"  at step {steps[0]}" if steps else ""))
        as_expected &= result["status"] == ("FAIL" if name.startswith("f_") else "PASS")
    print("as expected" if as_expected else "NOT as expected")
    return 0 if as_expected else 1


if __name__ == "__main__":
    sys.exit(main())
