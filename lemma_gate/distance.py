"""Is an assertion a second opinion about the design, or a copy of it?

An assertion that repeats the RTL is proven by construction. It notices every fault, because it
compares the design with itself, and it says nothing about the specification: the same mistake is
in both. So a high kill rate that rests on it means nothing.

For each assertion this module looks at its monitor. That is the logic which the checker adds
between the ports and the assertion. There are two rules, ``copy_check.rule``:

``structure``, the default
    A suspect holds an expression with at least ``min_copied_cells`` operators and registers that
    stands in the design too: the same operators, in the same tree, on the same signals, whatever
    the names are. That both are equal is then proven as well, from an arbitrary power-up state and
    without an assumption.

``meaning``
    A suspect holds an expression of that size that is proven equal to a signal inside the design,
    however it is written. Or its monitor has ``min_cells`` or more, and that is ``max_cone_share``
    of the logic behind the outputs that it reads.

``meaning`` is the wider rule, and it is not the default for a reason. A precise specification and
a correct design compute the same functions. Four suites in ``benchmarks`` were written blind, from
the specification and the ports, and ``meaning`` suspects most of their assertions. ``structure``
suspects none of them: the largest piece that they share with the design has six operators. The
numbers are in docs/LVEF_v2_0.md. The size and the share of each monitor are always recorded.

A suspect stays in the suite and has to hold. It does not take part in the grading, so no kill in
any rate rests on it, unless ``policy.accepted_rtl_copies`` names it.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from . import aig, formal, ports
from .config import ConfigError
from .tools import ToolError, leaf, run

SUSPECT, ACCEPTED = "RTL_COPY_SUSPECT", "ACCEPTED_COPY"
INDEPENDENT, NOT_CHECKED = "INDEPENDENT", "NOT_CHECKED"
STRUCTURE, MEANING = "structure", "meaning"
_NO_LOGIC = ("$check", "$assert", "$assume", "$cover", "$live", "$fair", "$print", "$scopeinfo")
_EITHER_WAY = {"$and", "$or", "$xor", "$xnor", "$logic_and", "$logic_or", "$eq", "$ne", "$eqx",
               "$nex", "$add", "$mul"}  # fmt: skip
# For one bit it does not matter which of the two was written.
_ONE_BIT = {"$and": "$logic_and", "$or": "$logic_or", "$not": "$logic_not"}
_KEEP = ("ARST_VALUE", "ARST_POLARITY", "SRST_VALUE", "SRST_POLARITY", "CLK_POLARITY",
         "ALOAD_POLARITY", "EN_POLARITY")  # fmt: skip
_CLOCKS = ("CLK", "C", "WR_CLK", "RD_CLK")
MOST_ROUNDS = 200
MOST_SHOWN = 3


@dataclass
class Monitor:
    """The logic that one assertion adds."""

    name: str
    file: str
    line: int
    cells: frozenset[str] = frozenset()
    reads: frozenset[int] = frozenset()  # bits of the design
    share: float = 0.0
    copied: list[dict] = field(default_factory=list)


def check(workspace: formal.Workspace) -> dict:
    """The record. It also tells the workspace which assertions take no part in the grading."""
    config = workspace.config
    settings, accepted = config.copy_check, set(config.policy.accepted_rtl_copies)
    if unknown := sorted(accepted - workspace.expected_assertions):
        raise ConfigError(f"'policy.accepted_rtl_copies': no assertion is named {unknown[0]}")
    workspace.unrated = set()
    record: dict = {
        "rule": settings.rule, "min_copied_cells": settings.min_copied_cells,
        "max_cone_share": settings.max_cone_share, "min_cells": settings.min_cells,
        "checked": False, "reason": "", "assertions": [], "not_graded": [],
    }  # fmt: skip
    if not settings.enabled:
        return {**record, "reason": "copy_check.enabled is false"}
    if config.multiclock:
        return {**record, "reason": "a design with several clocks is not looked at"}
    try:
        monitors = _Search(workspace).monitors()
    except ToolError as error:
        return {**record, "reason": f"the design with its checkers was not read: {error}"}
    rows = []
    for found in monitors:
        status = SUSPECT if found.copied else INDEPENDENT
        if status == SUSPECT and found.name in accepted:
            status = ACCEPTED
        if not found.cells and found.file in workspace.inline:
            status = NOT_CHECKED  # it stands in the RTL and reads it by design
        rows.append({
            "name": found.name, "file": found.file, "line": found.line,
            "ast_kind": "ConcurrentAssertion", "rule_id": f"distance.{settings.rule}",
            "status": status, "cells": len(found.cells), "cone_share": found.share,
            "copied": found.copied[:MOST_SHOWN],
        })  # fmt: skip
    workspace.unrated = {r["name"] for r in rows if r["status"] == SUSPECT}
    return {**record, "checked": True, "assertions": rows, "not_graded": sorted(workspace.unrated)}


class _Search:
    def __init__(self, workspace: formal.Workspace):
        self._workspace, self._rules = workspace, workspace.config.copy_check
        self._folder = workspace.path / "distance"
        self._folder.mkdir(exist_ok=True)
        self._module = self._netlist()
        self._cells = {
            name: cell for name, cell in self._module["cells"].items()
            if cell["type"] not in _NO_LOGIC
        }  # fmt: skip
        self._drivers = {
            bit: name for name, cell in self._cells.items() for bit in _bits(cell, "output")
        }  # fmt: skip
        checkers = set(workspace.sva) | set(workspace.environment)
        self._added = {n for n, c in self._cells.items() if _files(c) & checkers}

    def _netlist(self) -> dict:
        """The design with its checkers, flat, with each operator as it was written. No pass that
        joins equal cells runs, because it would join the copy with its original."""
        workspace, config = self._workspace, self._workspace.config
        words = [*workspace.reader(), *workspace.tops(), *ports.arguments(config)]
        words += workspace.job_sources()
        target = "../distance/design.json"
        steps = [" ".join(words), f"hierarchy -top {config.top}", "proc", "flatten",
                 "opt_expr -keepdc", "opt_clean", f"write_json {target}"]  # fmt: skip
        command = ["yosys", "-q", "-p", "; ".join(steps)]
        code, said = run(command, workspace.path / "src", config.formal.timeout)
        if code:
            raise ToolError(said.strip()[-300:])
        path = self._folder / "design.json"
        found = json.loads(path.read_text(encoding="utf-8"))["modules"][config.top]
        path.unlink()
        return found

    # ------------------------------------------------------------------- The monitors

    def monitors(self) -> list[Monitor]:
        found = []
        checks = {leaf(n): c for n, c in self._module["cells"].items() if c["type"] == "$check"}
        for file, lowered in self._workspace.lowered.items():
            for name in lowered.assertions:
                if name in self._workspace.not_built:
                    continue
                one = Monitor(name, file, lowered.lines[name])
                if name in checks:
                    self._measure(one, checks[name])
                found.append(one)
        wide = self._rules.rule == MEANING
        candidates = self._same_meaning(found) if wide else self._same_structure(found)
        self._prove(found, candidates)
        if wide:
            for one in found:
                if (
                    not one.copied
                    and len(one.cells) >= self._rules.min_cells
                    and one.share >= self._rules.max_cone_share
                ):
                    place = {"file": one.file, "line": one.line, "rtl": None}
                    one.copied.append({"kind": "cone_share", "cells": len(one.cells), **place})
        return found

    def _measure(self, one: Monitor, check: dict) -> None:
        given = [b for pin in ("A", "EN") for b in check["connections"][pin]]
        cells, reads = self._behind(given, self._added.__contains__)
        one.cells, one.reads = frozenset(cells), frozenset(reads)
        design, _ = self._behind(reads, lambda name: name not in self._added)
        one.share = round(len(cells) / len(design), 4) if design else 0.0

    def _behind(
        self, bits: Iterable, inside: Callable[[str], bool]
    ) -> tuple[set[str], set[int]]:  # fmt: skip
        """(the cells that these bits depend on, the bits where that logic ends)."""
        cells, ends, seen = set(), set(), set()
        todo = [b for b in bits if isinstance(b, int)]
        while todo:
            bit = todo.pop()
            if bit in seen:
                continue
            seen.add(bit)
            name = self._drivers.get(bit)
            if name is None or not inside(name):
                ends.add(bit)
            elif name not in cells:
                cells.add(name)
                todo += _bits(self._cells[name], "input")
        return cells, ends

    def _size(self, name: str) -> int:
        """How many cells of the checker an expression has, with those that it is made of."""
        output = _bits(self._cells[name], "output")
        return len(self._behind(output, self._added.__contains__)[0])

    def _large(self, monitors: list[Monitor]) -> list[str]:
        every = set().union(*(one.cells for one in monitors)) if monitors else set()
        return sorted(n for n in every if self._size(n) >= self._rules.min_copied_cells)

    # ------------------------------------------------------------------ The candidates

    def _same_structure(self, monitors: list[Monitor]) -> dict[str, str]:
        """{cell of a checker: a cell of the design with the same tree of operators behind it}."""
        large = self._large(monitors)
        if not large:
            return {}
        colours = self._colours()
        of_design: dict[str, str] = {}
        for name in sorted(set(self._cells) - self._added):
            of_design.setdefault(colours[name], name)
        return {n: of_design[colours[n]] for n in large if colours[n] in of_design}

    def _colours(self) -> dict[str, str]:
        """A colour for each cell. Two cells have the same one if they do the same with the same
        inputs, and so on back to the ports, also around a loop through registers."""
        source = {}
        for name, port in self._module["ports"].items():
            if port["direction"] == "input":
                source |= {bit: f"{name} {k}" for k, bit in enumerate(port["bits"])}
        place = {}
        for name, cell in self._cells.items():
            for pin, bits in _pins(cell, "output"):
                place |= {bit: (name, f"{pin} {k}") for k, bit in enumerate(bits)}
        shape = {}
        for name, cell in self._cells.items():
            kind, inputs = cell["type"], list(_pins(cell, "input"))
            if all(len(bits) == 1 for _, bits in (*inputs, *_pins(cell, "output"))):
                kind = _ONE_BIT.get(kind, kind)
            kept = [f"{k}={cell['parameters'][k]}" for k in _KEEP if k in cell["parameters"]]
            shape[name] = (kind, kept, inputs, cell["type"] in _EITHER_WAY)

        def word(bits: list, colours: dict[str, str]) -> str:
            said = []
            for bit in bits:
                if bit in source:
                    said.append(source[bit])
                elif bit in place:
                    said.append(f"{colours[place[bit][0]]} {place[bit][1]}")
                else:
                    said.append(f"={bit}" if isinstance(bit, str) else f"free {bit}")
            return ",".join(said)

        colours = {name: _hash(kind, kept) for name, (kind, kept, _, _) in shape.items()}
        known = len(set(colours.values()))
        for _ in range(MOST_ROUNDS):
            fresh = {}
            for name, (kind, kept, inputs, either) in shape.items():
                words = [("" if either else pin, word(bits, colours)) for pin, bits in inputs]
                fresh[name] = _hash(kind, kept, sorted(words))
            colours, before, known = fresh, known, len(set(fresh.values()))
            if known == before:
                break
        return colours

    def _same_meaning(self, monitors: list[Monitor]) -> dict[str, str]:
        """{cell of a checker: a cell of the design that had the same values in a simulation}. What
        is a port, its inverse or a constant tells nothing, so it is no candidate."""
        large = self._large(monitors)
        if not large:
            return {}
        graph, _, literal = self._graph
        # A signal and its inverse get the same signature: which of the two it is says nothing.
        seen = {
            lit: min((values, 0), (aig.inverse(values), 1))
            for lit, values in aig.simulate(graph, [aig.FALSE, *literal.values()]).items()
        }
        signature = {bit: seen[lit][0] for bit, lit in literal.items()}
        self._inverted = {bit: seen[lit][1] for bit, lit in literal.items()}
        plain = {signature[b] for p in self._module["ports"].values() for b in p["bits"]
                 if b in signature}  # fmt: skip
        plain.add(seen[aig.FALSE][0])
        holders: dict[tuple, set[str]] = defaultdict(set)
        for name in set(self._cells) - self._added:
            for bit in _bits(self._cells[name], "output"):
                holders[signature[bit]].add(name)
        found = {}
        for name in large:
            told = {signature[b] for b in _bits(self._cells[name], "output")} - plain
            owners = set.intersection(*(holders[s] for s in told)) if told else set()
            if owners:
                found[name] = min(owners)
        self._signature = signature
        return found

    # ----------------------------------------------------------------------- The proof

    @property
    def _graph(self) -> tuple[aig.Graph, int, dict[int, int]]:
        """(the design with its checkers from power-up on, "after cycle 0", {bit: literal})."""
        if self._made is None:
            self._made = self._to_graph()
        return self._made

    _made: tuple | None = None
    _signature: dict[int, tuple] | None = None
    _inverted: dict[int, int] | None = None

    def _to_graph(self) -> tuple[aig.Graph, int, dict[int, int]]:
        config, top = self._workspace.config, self._workspace.config.top
        shown = sorted(
            {b for c in self._cells.values() for b in _bits(c, "output")}
            | {b for p in self._module["ports"].values() for b in p["bits"] if isinstance(b, int)}
        )
        seen = {f"lemma_seen_{k}": {"direction": "output", "bits": [b]}
                for k, b in enumerate(shown)}  # fmt: skip
        module = {**self._module, "cells": self._cells,
                  "ports": {**self._module["ports"], **seen}}  # fmt: skip
        path = self._folder / "seen.json"
        path.write_text(json.dumps({"modules": {top: module}}), encoding="utf-8")
        steps = ["read_json seen.json", f"hierarchy -top {top}", "memory_map", "async2sync",
                 "dffunmap", "setundef -anyseq", "opt_clean", "techmap", "simplemap", "opt_clean",
                 "aigmap", "opt_clean", "write_aiger -symbols seen.aig"]  # fmt: skip
        command = ["yosys", "-q", "-p", "; ".join(steps)]
        code, said = run(command, self._folder, config.formal.timeout)
        path.unlink()
        if code:
            raise ToolError(said.strip()[-300:])
        graph = aig.read(self._folder / "seen.aig")
        resets = {r.signal: int(r.active == "high") for r in config.resets
                  if r.signal in graph.names}  # fmt: skip
        graph, started = aig.after_reset(graph, resets)
        return graph, started, {b: graph.names[f"lemma_seen_{k}"] for k, b in enumerate(shown)}

    def _prove(self, monitors: list[Monitor], candidates: dict[str, str]) -> None:
        """Write the pairs that are proven equal into their monitors, the largest first."""
        if not candidates:
            return
        graph, started, literal = self._graph
        pairs, places = [], defaultdict(list)
        for ours, theirs in sorted(candidates.items()):
            for a, b in self._matched(ours, theirs):
                places[ours].append(len(pairs))
                other = self._inverted and self._inverted[a] != self._inverted[b]
                pairs.append((literal[a], literal[b] ^ bool(other)))
        config = self._workspace.config
        proven = aig.equal(graph, started, pairs, self._folder, config.effort.pdr_conflicts,
                           config.formal.timeout)  # fmt: skip
        same = {n for n, asked in places.items() if asked and all(proven[k] for k in asked)}
        for one in monitors:
            mine = {name: self._size(name) for name in one.cells & same}
            inner: set[str] = set()
            for name in sorted(mine, key=lambda n: (-mine[n], n)):
                if name in inner:
                    continue  # a part of an expression that is listed already
                output = _bits(self._cells[name], "output")
                inner |= self._behind(output, self._added.__contains__)[0]
                file, line = _place(self._cells[name])
                rtl_file, rtl_line = _place(self._cells[candidates[name]])
                one.copied.append({
                    "kind": self._rules.rule, "cells": mine[name], "file": file, "line": line,
                    "rtl": {"file": rtl_file, "line": rtl_line},
                })  # fmt: skip

    def _matched(self, ours: str, theirs: str) -> list[tuple[int, int]]:
        """Which bits of the two have to be the same."""
        left = _bits(self._cells[ours], "output")
        right = _bits(self._cells[theirs], "output")
        if self._signature is None:
            return list(zip(left, right, strict=True)) if len(left) == len(right) else []
        by = {self._signature[b]: b for b in right}
        return [(b, by[self._signature[b]]) for b in left if self._signature[b] in by]


def _pins(cell: dict, direction: str) -> Iterable[tuple[str, list]]:
    for pin, bits in cell["connections"].items():
        if cell["port_directions"][pin] == direction and pin not in _CLOCKS:
            yield pin, bits


def _bits(cell: dict, direction: str) -> list[int]:
    return [b for _, bits in _pins(cell, direction) for b in bits if isinstance(b, int)]


def _files(cell: dict) -> set[str]:
    places = cell["attributes"].get("src", "").split("|")
    return {place.rsplit(":", 1)[0] for place in places if place}


def _place(cell: dict) -> tuple[str, int]:
    """(file, line) of the first place in the source that a cell comes from."""
    file, _, at = cell["attributes"].get("src", "").split("|")[0].rpartition(":")
    line = at.partition(".")[0]
    return file, int(line) if line.isdigit() else 0


def _hash(*parts: object) -> str:
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:20]
