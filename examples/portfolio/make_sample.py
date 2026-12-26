#!/usr/bin/env python3
"""Make every file of this sample again: three modules are really graded, and one page shows all.

    python3 examples/portfolio/make_sample.py [--only axil_regs|esc_timer|cdc_fifo_gray|page]

It needs lemma-gate, its tools, and a network for the pinned upstream files of two benchmarks. No
number here is written by hand. The modules that portfolio.yaml calls planned have no record.
"""

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EXAMPLE = ROOT / "examples/axi_lite_handshake"
BENCHMARKS = {
    "esc_timer": "upstream_suite_alert_handler_esc_timer",
    "cdc_fifo_gray": "multiclock_cdc_fifo_gray",
}
LEFT_OUT = "a_r_misaligned"  # the assertion that the older suite of axil_regs did not have
POLICY = {
    "name": "sample-policy", "version": "1", "min_tuning_effectiveness": 0.85,
    "min_held_out_effectiveness": 0.85, "require_replay": True,
}  # fmt: skip


def gate(*words: object, allowed: tuple[int, ...] = (0,)) -> None:
    done = subprocess.run([sys.executable, "-m", "lemma_gate", *map(str, words)], check=False)
    if done.returncode not in allowed:
        sys.exit(f"lemma-gate {words[0]} ended with the exit code {done.returncode}")


def axil_regs(folder: Path) -> None:
    """The reference project under a policy, and the same with one assertion less as baseline."""
    raw = yaml.safe_load((EXAMPLE / "lemma.yaml").read_text())
    del raw["mutation"]["tuning_threshold"], raw["mutation"]["held_out_threshold"]
    config = yaml.safe_dump({**raw, "policy": POLICY}, sort_keys=False)
    suite = (EXAMPLE / raw["sva"][0]).read_text()
    older, found = re.subn(rf"  {LEFT_OUT}: assert property .*?;\n", "", suite, flags=re.DOTALL)
    assert found == 1
    with tempfile.TemporaryDirectory() as scratch:
        for name, text in (("baseline", older), ("current", suite)):
            project = Path(scratch).resolve() / name
            for file, content in ((raw["rtl"][0], (EXAMPLE / raw["rtl"][0]).read_text()),
                                  (raw["sva"][0], text), ("lemma.yaml", config)):  # fmt: skip
                (project / file).parent.mkdir(parents=True, exist_ok=True)
                (project / file).write_text(content)
            gate("check", "--config", project / "lemma.yaml", "--out", project / "out", "--replay",
                 "--mode", "observe", "--jobs", 2)  # fmt: skip
        keep(Path(scratch) / "current/out", folder, ("attestation.json", "witnesses.json"))
        keep(Path(scratch) / "baseline/out", folder / "baseline", ("attestation.json",))
    (folder / "lemma.yaml").write_text(config)
    pages(folder)


def benchmark(name: str, folder: Path) -> None:
    """A published benchmark, graded again. replay.py also compares it with its recorded result."""
    with tempfile.TemporaryDirectory() as scratch:
        out = Path(scratch) / "out"
        script = ROOT / "benchmarks" / BENCHMARKS[name] / "replay.py"
        subprocess.run([sys.executable, script, "--out", out, "--jobs", "2"], check=True)
        keep(out, folder, ("attestation.json", "witnesses.json"))
    pages(folder)


def keep(source: Path, folder: Path, names: tuple[str, ...]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes((source / name).read_bytes())


def pages(folder: Path) -> None:
    record = folder / "attestation.json"
    gate("report", "--attestation", record, "--out", folder / "report.html")
    gate("report", "--executive", "--attestation", record, "--out", folder / "executive.html")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", choices=("axil_regs", *BENCHMARKS, "page"))
    only = parser.parse_args().only
    if only in (None, "axil_regs"):
        axil_regs(HERE / "axil_regs")
    for name in BENCHMARKS:
        if only in (None, name):
            benchmark(name, HERE / name)
    if only in (None, "page"):
        gate("portfolio", "--manifest", HERE / "portfolio.yaml",
             "--out", HERE / "portfolio_report.html")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
