#!/usr/bin/env python3
"""Write the tables of the certified benchmarks into README.md, from the sealed records.

    python3 benchmarks/certified_table.py            # update README.md
    python3 benchmarks/certified_table.py --check    # exit 1 if it is out of date

No figure is typed by hand. The speed beside a record is that of the older record of the same block,
if it was measured there. Both count the same step: the check of the faults against the assertions.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from lemma_gate import lvef

HERE = Path(__file__).resolve().parent
README = HERE.parent / "README.md"
SPLITS = (("held-out", "held_out"), ("tuning", "tuning"))
FILES = ("attestation.json", "attestation_x64_linux.json")
NAMES = (
    "upstream_suite_alert_handler_esc_timer",
    "opentitan_xbar_main",
    "opentitan_rv_timer",
    "multiclock_cdc_fifo_gray",
)


def record(name: str, file: str = "attestation.json", folder: str = "certified") -> dict | None:
    path = HERE / name / folder / file
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def total(data: dict, key: str) -> int:
    return sum(data["stages"]["mutation"][split][key] for _, split in SPLITS)


def share(part: int, whole: int) -> str:
    """100 % only if nothing is missing."""
    if part == whole:
        return "100 %"
    return f"{min(99.9, 100 * part / whole):.1f} %"


def rates(data: dict, basis: str) -> str:
    found = data["dimensions"]["assertion_effectiveness"]
    cells = []
    for words, split in SPLITS:
        one = found[split][basis]
        whole = one["elements"] if basis == "minimal_set" else one["counted"]
        cells.append(f"{share(one['killed'], whole)} {words} ({one['killed']}/{whole})")
    return "<br>".join(cells)


def wall(cost: dict) -> str:
    """What a run took. The time of machines that shared the proofs is added up."""
    if "machines" not in cost:
        return f"{cost['wall_s'] / 60:.0f} min"
    hours, start_to_end = cost["wall_s"] / 3600, cost["elapsed_s"] / 3600
    return f"{hours:.1f} h on {cost['machines']} machines together, {start_to_end:.1f} h elapsed"


def coverage(data: dict) -> str:
    seen = data["dimensions"]["state_and_output_coverage"]
    kinds = [seen[k] for k in ("registers", "outputs")]
    return share(sum(k["observed"] for k in kinds), sum(k["total"] for k in kinds))


def results(records: dict[str, dict]) -> list[str]:
    head = (
        "Block", "Faults", "Raw", "Certified", "Minimal set", "Proven to escape",
        "Hidden by an `assume`", "States and outputs noticed", "Disposition",
    )  # fmt: skip
    rows = []
    for name, data in records.items():
        rows.append((
            f"[`{data['top']}`](benchmarks/{name}/certified/REPORT.md)", total(data, "total"),
            rates(data, "raw"), rates(data, "certified"), rates(data, "minimal_set"),
            total(data, "certified_escapes"), total(data, "assumption_masked"), coverage(data),
            lvef.label(data),
        ))  # fmt: skip
    return table(head, rows)


def cost(records: dict[str, dict]) -> list[str]:
    head = (
        "Block", "Cells / flip-flops", "Host", "Killed in simulation", "Left for the solvers",
        "Faults per minute", "Before", "Peak memory", "Wall time",
    )  # fmt: skip
    rows = []
    for name, data in records.items():
        size = data["design_scale"]
        found = [one for file in FILES if (one := record(name, file))]
        if found[1:] == found[:1]:  # the record itself is from the x64 CI
            del found[1]
        for one in found:
            x64 = (one.get("container") or {}).get("platform") == "linux-x64"
            host, old = "x64 CI" if x64 else "laptop", record(name, FILES[x64], "") or {}
            spent, then = one["telemetry"], old.get("telemetry")
            sim, killed = total(one, "killed_sim"), total(one, "killed")
            before = "not measured"
            if then:
                times = spent["mutants_per_minute"] / then["mutants_per_minute"]
                before = f"{then['mutants_per_minute']:g}, so {times:.1f} times"
                if "machines" in spent:  # each of them repeats the simulation: no fair comparison
                    before = f"{then['mutants_per_minute']:g} on one machine"
            rows.append((
                f"`{data['top']}`", f"{size['yosys_cell_count']:,} / {size['dff_count']:,}",
                f"{host}, {spent['workers']} workers",
                f"{sim} of {killed} kills, {share(sim, killed)}",
                total(one, "total") - sim, f"{spent['mutants_per_minute']:g}", before,
                f"{spent['peak_rss_mb']:,.0f} MB", wall(spent),
            ))  # fmt: skip
    return table(head, rows)


def table(head: tuple, rows: list[tuple]) -> list[str]:
    lines = [head, ("---",) * len(head), *rows]
    return ["| " + " | ".join(str(c) for c in line) + " |" for line in lines]


def written(text: str) -> str:
    """README.md with both tables."""
    records = {name: data for name in NAMES if (data := record(name))}
    for mark, lines in (("results", results(records)), ("cost", cost(records))):
        start, end = rf"(<!-- certified {mark}: [^\n]*-->\n)", rf"(<!-- /certified {mark} -->)"
        pattern = re.compile(rf"{start}.*?{end}", re.S)
        body = "\n".join(lines) + "\n"
        text, count = pattern.subn(lambda m, body=body: m[1] + body + m[2], text)
        if count != 1:
            sys.exit(f"README.md has {count} places for the table '{mark}'")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    before = README.read_text(encoding="utf-8")
    after = written(before)
    if args.check:
        print("up to date" if before == after else "out of date")
        return int(before != after)
    README.write_text(after, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
