#!/usr/bin/env python3
"""Can OpenTitan reach the case in which tlul_adapter_sram writes without a read?

    python3 benchmarks/opentitan_tlul_adapter_sram/reachability/check.py [OUT]

Three questions, on the pinned RTL with the parameters of sram_ctrl.sv (readback included):

  adapter    with the constraint "a refused request is not replaced": proven, unbounded
  control    without the constraint: there is a counterexample, so the constraint matters
  crossbar   tlul_socket_m1 keeps the constraint if every host does: proven, unbounded

Exit code 0 means that all three came out like that. That each host in OpenTitan holds a
refused request is not proven here. The maintainers state it in lowRISC/opentitan#30902.
"""

import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from fetch import fetch  # noqa: E402

from lemma_gate import formal  # noqa: E402
from lemma_gate.config import load  # noqa: E402
from lemma_gate.tools import read_slang, run_sby  # noqa: E402

METHOD = "bounded"  # of the release that sealed this benchmark
CONSTRAINT = re.compile(r"  m_not_replaced: assume property.*?;\n")
CROSSBAR = (
    "prim/rtl/prim_util_pkg.sv", "prim/rtl/prim_mubi_pkg.sv", "prim/rtl/prim_secded_pkg.sv",
    "prim/rtl/prim_count_pkg.sv", "tlul/rtl/tlul_pkg.sv", "tlul/rtl/tlul_socket_m1.sv",
    "tlul/rtl/tlul_fifo_sync.sv", "prim/rtl/prim_fifo_sync.sv", "prim/rtl/prim_fifo_sync_cnt.sv",
    "prim/rtl/prim_count.sv", "prim/rtl/prim_arbiter_ppc.sv", "prim/rtl/prim_leading_one_ppc.sv",
    "prim_generic/rtl/prim_buf.sv", "prim_generic/rtl/prim_flop.sv",
)  # fmt: skip


def adapter(out: Path, constrained: bool) -> str:
    base = load(HERE.parent / "lemma.yaml", METHOD)
    # sram_ctrl.sv also sets EnableReadback. Four cycles are enough: the proof is by
    # induction, and the counterexample is shorter.
    config = replace(
        base,
        sva=tuple(p for p in base.sva if p.name == "sram_env.sv"),
        parameters={**base.parameters, "EnableReadback": "1"},
        formal=replace(base.formal, depth=4, timeout=600),
    )
    rules = (HERE / "adapter_rules.sv").read_text()
    assert len(CONSTRAINT.findall(rules)) == 1
    workspace = formal.Workspace(config, out)
    workspace.add_proposal("adapter_rules.sv", rules if constrained else CONSTRAINT.sub("", rules))
    mode = "prove" if constrained else "bmc"
    workspace.write_job(mode, mode, "smtbmc bitwuzla")
    result = run_sby(mode, workspace.path)
    if not constrained:
        assert {f.assertion for f in result.failures} <= {"p_partial_write_has_grant"}
        return result.status
    workspace.write_job("cover", "cover", "smtbmc z3")
    reached = run_sby("cover", workspace.path).covers["c_partial_write"]
    return result.status if reached else "VACUOUS"


def crossbar(out: Path) -> str:
    out.mkdir(parents=True)
    ip = HERE.parent / "opentitan" / "hw" / "ip"
    sources = [str(ip.parent / "top_earlgrey/rtl/top_pkg.sv"), *(str(ip / n) for n in CROSSBAR)]
    sources.insert(5, sources.pop(0))  # after the packages of prim, before tlul_pkg
    read = " ".join([*read_slang(), "-D SYNTHESIS --top crossbar_rules", f"-I {ip}/prim/rtl",
                     *sources, str(HERE / "crossbar_rules.sv")])  # fmt: skip
    found = {}
    # ABC searches in another order each time, so the proof is started three times at once.
    for mode, engine in (("prove", "\n".join(["abc pdr"] * 3)), ("cover", "smtbmc z3")):
        (out / f"{mode}.sby").write_text(
            f"[options]\nmode {mode}\ntimeout 600\n" + "depth 6\n" * (mode == "cover")
            + f"[engines]\n{engine}\n[script]\n" + "\n".join(read.split("; "))
            + "\nprep -top crossbar_rules\n"
        )  # fmt: skip
        found[mode] = run_sby(mode, out)
    # abc pdr does not name what it proved. The cover job reads the same model and does.
    if "p_request_held" not in found["cover"].assertions:
        return "NOT ELABORATED"
    return found["prove"].status if found["cover"].status == "PASS" else "VACUOUS"


def main() -> int:
    fetch(HERE.parent / "opentitan")
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="reach-"))
    checks = {
        "adapter": ("PASS", lambda: adapter(out / "adapter", constrained=True)),
        "control": ("FAIL", lambda: adapter(out / "control", constrained=False)),
        "crossbar": ("PASS", lambda: crossbar(out / "crossbar")),
    }
    with ThreadPoolExecutor(len(checks)) as pool:
        running = {name: pool.submit(work) for name, (_, work) in checks.items()}
    ok = True
    for name, (expected, _) in checks.items():
        found = running[name].result()
        ok &= found == expected
        print(f"{name:<9} {found:<5} expected {expected}")
    print("as expected" if ok else "NOT as expected")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
