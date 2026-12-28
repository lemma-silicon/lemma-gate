#!/usr/bin/env python3
"""Show that the gap which the sealed suite leaves open can be closed from the ports.

    python3 benchmarks/opentitan_tlul_adapter_sram/gap_closure/check.py [OUT]

rmw_alert.sv holds one assertion. This proves it on the pinned RTL without a bound, reaches
its trigger and its cover, and runs it on the mutants of tlul_sram_byte.sv:328. NOT blind and
NOT part of any score: the author had read the RTL and these mutants. Exit code 0 means
proven, reached, and all of them killed.
"""

import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from fetch import fetch  # noqa: E402

from lemma_gate import formal, mutate  # noqa: E402
from lemma_gate.config import load  # noqa: E402
from lemma_gate.tools import run_sby  # noqa: E402

METHOD = "bounded"  # of the release that sealed this benchmark
FILE, LINE = "tlul_sram_byte.sv", 328
ATTEMPTS = 3  # of the unbounded proof at once; the first one that ends counts


def main() -> int:
    fetch(HERE.parent / "opentitan")
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="gap-"))
    base = load(HERE.parent / "lemma.yaml", METHOD)
    # No secret is needed: these mutants are found by their place, not by their split.
    env = tuple(p for p in base.sva if p.name == "sram_env.sv")
    workspace = formal.Workspace(replace(base, sva=env), out / "work")
    workspace.add_proposal("rmw_alert.sv", (HERE / "rmw_alert.sv").read_text())
    path = next(p for p in base.mutated if p.name == FILE)
    drawn = mutate.select(
        [m for p in base.mutated for m in mutate.generate(p.read_text(), base.name(p))],
        base.mutation.seed, base.mutation.max_mutants,
    )  # fmt: skip
    mutants = [m for m in drawn if m.file == base.name(path) and m.line == LINE]
    # ABC searches in another order each time. The same proof ends after 15 seconds or after 15
    # minutes, so it is started several times, and the slow ones do not matter.
    workspace.write_job("prove", "prove", "\n".join([base.formal.prove_engine] * ATTEMPTS))
    workspace.write_job("cover", "cover", base.formal.cover_engine)
    with ThreadPoolExecutor(2) as pool:
        prove, cover = pool.map(lambda job: run_sby(job, workspace.path), ("prove", "cover"))
    graded = formal.grade(workspace, mutants, 2)["mutants"]
    own = {"c_enable_withdrawn", "lemma_trigger_a_rmw_alert_raised"}
    reached = own <= {name for name, hit in cover.covers.items() if hit}
    print(f"proof    {prove.status}\nreached  {'yes' if reached else 'NO'}")
    for m in graded:
        print(f"mutant   {m['id']} {m['original']!r} -> {m['replacement']!r}: {m['outcome']}")
    ok = prove.status == "PASS" and reached and bool(graded)
    ok &= all(m["outcome"] == "killed" for m in graded)
    print("gap closed" if ok else "NOT closed")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
