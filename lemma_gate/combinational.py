"""Which mutants compute the same as the design within one cycle, asked without any elaboration.

The proofs of equivalence.py elaborate each mutant from its own text. On a large design that alone
takes minutes. But the netlist of metamutant.py holds every mutant already, so for most equivalent
mutants there is a question of a few hundred gates:

    Whatever the inputs and the registers hold, does the select of this mutant change the next value
    of a register, or an output?

If a SAT solver says that it never does, the mutant equals the design in every cycle, by induction:
both start in the same state, and equal states lead to equal outputs and equal states. No assumption
is used, not of the suite and not about the reset. "It can" is no verdict. The state that shows it
may be out of reach, so such a mutant goes on to the proofs over all cycles.

Only the logic between the edit and the next registers is in the question (``Numbering.change``
finds it), once as it is in the design and once with the select on. Of the logic that both sides
share, only DEPTH cells before the change are in there. Everything else is an input that can be
anything, which makes a proof harder and never easier. If some changed cell can give an x, or is no
function of its inputs, the mutant is left to the other proofs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import merge
from .numbering import MARKS, MEMORIES, REGISTERS, Loop, Numbering
from .tools import run

SECONDS = 5  # for one question. A mutant without an answer goes to the other proofs.
DEPTH = 4  # On the crossbar, this finds every proof that the whole logic finds.
BATCH, CELLS = 24, 5000  # Yosys holds the questions of a process in memory. No larger one is asked.
_DONE = re.compile(r"^LEMMA (\d+)$|^(SAT proof finished - no model found: SUCCESS!)", re.M)


class Questions:
    """The questions about the mutants of one meta-mutant."""

    def __init__(self, module: dict, selects: dict[str, list[int]], targets: Iterable[str] = ()):
        self._selects, self._targets = selects, set(targets)
        self._off = {b for bits in selects.values() for b in bits}
        self._numbers = Numbering(module, dict.fromkeys(self._off, "0"))
        self._free = 1 + max((b for c in module["cells"].values()
                              for w in c["connections"].values() for b in w
                              if isinstance(b, int)), default=1)  # fmt: skip

    def question(self, mutant: str, depth: int | None = DEPTH) -> dict | None:
        """A module that asserts that the select changes nothing, or None if this is no question
        about functions. The module without any cell says that nothing is behind the select."""
        numbers = self._numbers
        on = set(self._selects.get(mutant, ()))
        try:
            changed = numbers.change(dict.fromkeys(on, "1"))
        except Loop:
            return None
        finally:
            numbers.forget()
        cells, compared = numbers.cells, set()
        for bit in changed:
            for name in numbers.readers.get(bit, ()):
                kind = cells[name]["type"]
                if kind in REGISTERS or kind in MEMORIES:
                    compared.add(bit)
                elif kind not in merge.FUNCTIONS and kind not in MARKS:
                    return None
        for name, bits in numbers.outputs.items():
            if not self._targets or name in self._targets:
                compared |= changed.keys() & {b for b in bits if isinstance(b, int)}
        kept: dict[str, dict] = {}
        for name in {numbers.driver[b] for b in changed if b not in on}:
            if cells[name]["type"] not in merge.FUNCTIONS:
                return None  # for example a memory that is read at another address
            kept[f"gate_{name}"] = self._read(cells[name], on, changed)
        for name in self._behind(compared, kept, on, changed, depth):
            kept[f"gold_{name}"] = self._read(cells[name], set(), ())
        if any(cell["type"] in merge.PARTIAL for cell in kept.values()):
            return None
        pairs = sorted(compared - on)
        # A select that a register reads directly is a change that needs no solver.
        if compared & on:
            return None
        merge.compare(kept, "", [(b, b + self._free) for b in pairs], 2 * self._free)
        return merge.reachable(kept) if pairs else {"cells": {}}

    def _read(self, cell: dict, on: set[int], changed: Iterable[int]) -> dict:
        """The cell with every select as a constant, reading the changed side of what changes."""

        def seen(bit: int | str) -> int | str:
            if not isinstance(bit, int):
                return bit
            if bit in self._off:
                return "1" if bit in on else "0"
            return bit + self._free if bit in changed else bit

        side = cell["port_directions"]
        pins = {
            pin: [seen(b) for b in bits] if side[pin] == "input"
            else [b + self._free if on and isinstance(b, int) else b for b in bits]
            for pin, bits in cell["connections"].items()
        }  # fmt: skip
        return {**cell, "connections": pins}

    def _behind(self, compared: set[int], gates: dict[str, dict], on: set[int],
                changed: Iterable[int], depth: int | None) -> set[str]:  # fmt: skip
        """The cells of the design that either side needs. Those that both sides share are followed
        for ``depth`` cells only. What is behind them is then an input that can be anything."""
        waiting = [b for b in compared if b not in on]
        for cell in gates.values():
            waiting += [b for pin, bits in cell["connections"].items()
                        if cell["port_directions"][pin] == "input"
                        for b in bits if isinstance(b, int) and b < self._free]  # fmt: skip
        found: set[str] = set()
        level = 0
        while waiting and (depth is None or level <= depth):
            later: list[int] = []
            while waiting:
                bit = waiting.pop()
                name = self._numbers.driver.get(bit)
                if not name or name in found:
                    continue
                kind = self._numbers.cells[name]["type"]
                if kind not in merge.FUNCTIONS:
                    continue
                if kind in merge.PARTIAL and bit not in changed:
                    continue  # both sides read what it gives, whatever that is
                if depth is not None and level == depth and bit not in changed:
                    continue  # not below: a cell that drives a changed bit is always in there
                found.add(name)
                for other in self._numbers.inputs(name):
                    if other not in self._off:
                        (waiting if other in changed else later).append(other)
            waiting, level = later, level + 1
        return found


def equal(questions: Questions, mutants: list[str], folder: Path, jobs: int) -> set[str]:
    """Those that a proof shows to be the design."""
    asked = {m: q for m in mutants
             if (q := questions.question(m)) is not None and len(q["cells"]) <= CELLS}  # fmt: skip
    found = {m for m, q in asked.items() if not q["cells"]}
    left = [m for m in asked if m not in found]
    folder.mkdir(parents=True, exist_ok=True)

    batches: list[list[str]] = []
    size = 0
    for mutant in left:
        size += len(asked[mutant]["cells"])
        if not batches or len(batches[-1]) == BATCH or size > CELLS:
            batches.append([])
            size = len(asked[mutant]["cells"])
        batches[-1].append(mutant)

    def ask(k: int) -> set[str]:
        some = batches[k]
        source = folder / f"questions_{k}.json"
        modules = {f"q{n}": asked[m] for n, m in enumerate(some)}
        source.write_text(json.dumps({"modules": modules}), encoding="utf-8")
        steps = [f"read_json {source.name}", "simplemap", "techmap", "opt_clean"]
        for n in range(len(some)):
            steps += [f"log LEMMA {n}", f"sat -prove-asserts -timeout {SECONDS} q{n}"]
        _, said = run(["yosys", "-Q", "-T", "-p", "; ".join(steps)], folder,
                      timeout=60 + 2 * SECONDS * len(some))  # fmt: skip
        source.unlink()
        now, done = None, set()
        for match in _DONE.finditer(said):
            if match[1]:
                now = some[int(match[1])]
            elif now:
                done.add(now)
        return done

    with ThreadPoolExecutor(jobs) as pool:
        for some in pool.map(ask, range(len(batches))):
            found |= some
    return found
