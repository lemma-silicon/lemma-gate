"""Read the VCD trace of a counterexample into one row of values per clock cycle."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

CYCLES = 40  # how much of the lead-up to a failure to show
_HARNESS = re.compile(r"_witness_|\blemma_|\bu_lemma_|\bsmt_clock\b|\$")


@dataclass
class Trace:
    """Rows of {code: binary value}. A signal has a code, a width, and one or more names."""

    names: dict[str, list[tuple[str, ...]]] = field(default_factory=dict)  # scopes, then name
    widths: dict[str, int] = field(default_factory=dict)
    rows: list[dict[str, str]] = field(default_factory=list)

    def value(self, row: dict[str, str], code: str) -> str:
        """The value with all its bits. A VCD file may leave out leading ones."""
        value = row.get(code, "x")
        return value.rjust(self.widths[code], "0" if value[0] in "01" else value[0])

    def top_signals(self) -> dict[str, str]:
        """{name: code} of the signals of the top module."""
        return {path[-1]: code for code, group in self.names.items()
                for path in group if len(path) == 2}  # fmt: skip


def read_trace(path: Path) -> Trace:
    trace, scope = Trace(), []
    values: dict[str, str] = {}
    step_id, pending = "", False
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
            else:
                trace.names.setdefault(words[3], []).append((*scope, words[4]))
                trace.widths[words[3]] = int(words[2])
        elif words[0].startswith("#"):
            if pending:
                trace.rows.append(dict(values))
            pending = False
        elif not words[0].startswith("$"):
            if words[0][0] in "bB":
                value, name = words[0][1:], words[1]
            else:
                value, name = words[0][0], words[0][1:]
            values[name] = value
            pending |= name == step_id  # SBY writes the step number once per cycle
    if pending:
        trace.rows.append(dict(values))
    return trace


def read_vcd(path: Path, step: int, last: int = CYCLES) -> dict:
    """Return {"first_cycle": n, "signals": {name: [value, ...]}} up to a failure.

    ``step`` is the step that SBY reports. A clocked assertion is registered
    before it is checked, so it was violated one cycle earlier. The last value
    of each signal is from that cycle; the trace itself runs on.

    Only signals of the top module and of the checkers bound into it are kept.
    Values are binary strings.
    """
    trace = read_trace(path)
    rows = trace.rows[:step]
    kept = rows[-last:]
    signals = {
        ".".join(names[1:]): [trace.value(row, code) for row in kept]
        for code, group in trace.names.items()
        for names in group
        if len(names) <= 3 and not _HARNESS.search(" ".join(names))
    }
    return {"first_cycle": len(rows) - len(kept), "signals": dict(sorted(signals.items()))}
