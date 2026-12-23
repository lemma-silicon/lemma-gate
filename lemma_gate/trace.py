"""Read the VCD trace of a counterexample into one row of values per clock cycle."""

from __future__ import annotations

import re
from pathlib import Path

CYCLES = 8  # how much of the lead-up to a failure to show
_HARNESS = re.compile(r"_witness_|\blemma_|\bu_lemma_|\bsmt_clock\b|\$")


def read_vcd(path: Path, step: int, last: int = CYCLES) -> dict:
    """Return {"first_cycle": n, "signals": {name: [value, ...]}} up to a failure.

    ``step`` is the step that SBY reports. A clocked assertion is registered
    before it is checked, so it was violated one cycle earlier. The last value
    of each signal is from that cycle; the trace itself runs on.

    Only signals of the top module and of the checkers bound into it are kept.
    Values are binary strings.
    """
    scope: list[str] = []
    names: dict[str, list[str]] = {}
    values: dict[str, str] = {}
    rows: list[dict[str, str]] = []
    step_id = ""
    pending = False

    for line in path.read_text(encoding="utf-8").splitlines():
        words = line.split()
        if not words:
            continue
        if words[0] == "$scope":
            scope.append(words[2])
        elif words[0] == "$upscope":
            scope.pop()
        elif words[0] == "$var":
            if words[4] == "smt_step":
                step_id = words[3]
            elif len(scope) <= 2 and not _HARNESS.search(" ".join([*scope, words[4]])):
                names.setdefault(words[3], []).append(".".join([*scope[1:], words[4]]))
        elif words[0].startswith("#"):
            if pending:
                rows.append(dict(values))
            pending = False
        elif not words[0].startswith("$"):
            if words[0][0] in "bB":
                value, name = words[0][1:], words[1]
            else:
                value, name = words[0][0], words[0][1:]
            values[name] = value
            pending |= name == step_id  # SBY writes the step number once per cycle
    if pending:
        rows.append(dict(values))

    rows = rows[:step]
    kept = rows[-last:]
    signals = {
        name: [row.get(code, "x") for row in kept]
        for code, group in names.items()
        for name in group
    }
    return {"first_cycle": len(rows) - len(kept), "signals": dict(sorted(signals.items()))}
