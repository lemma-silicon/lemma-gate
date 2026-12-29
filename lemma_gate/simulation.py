"""The simulation of all mutants on one Verilator model. See metamutant.py for what it is for.

``Model`` makes the netlist: the design with every mutant, the lowered assertions, and one input
``mutsel``. It adds one more kind of select, a flip of each register and of each output of the
design. A flip that no assertion notices is a piece of state that the suite does not observe.

``Simulation`` compiles that netlist in parts, chooses the stimulus once, on the design, and runs
every mutant on it. The random numbers come from ``mutation.seed`` and from no clock, so another
machine gets the same traces. Traces of the solvers join them: those of the covers at
first, and the witnesses of the mutants in a last sweep. A solver may find another trace on another
machine, and so may this.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import time
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import formal, metamutant, multiclock, ports, schemata
from .config import Config
from .meter import METER
from .numbering import MARKS, MEMORIES, REGISTERS
from .tools import ToolError, leaf, run
from .witness import Layout

BENCH = Path(__file__).with_name("simulation.cpp")
WORD = 32
# Yosys can write these cells to Verilog only after it has replaced them.
_REPLACED = "simplemap t:$bwmux t:$bweqx %u t:$tribuf %u"
DATA, RESET_LOW, RESET_HIGH, CLOCK, CONSTANT = range(5)
MOST_PATTERNS, MOST_CONSTANTS, MOST_TRACES = 400, 400, 256
STORED = "lemma_stored"  # marks a net that a register drives, while its name is looked up
_NAMED = re.compile(
    rf'\(\* {STORED} = "(\w+)" \*\)(?:\s*\(\*.*?\*\))*\s*(?:reg|wire)\s+'
    r"(?:\[[^\]]*\]\s+)?(\S+?)\s*[;=]"
)
WHOLE, KILL, DIFFERENCE = range(3)  # when a mutant is done in a sweep


@dataclass(frozen=True)
class Stimulus:
    """The inputs of one sweep. They are chosen on the design, so every mutant gets the same."""

    number: int
    rows: list[list[int]]  # {episode: a number for each cycle}
    traces: list[str]  # where each trace comes from
    plain: int  # the first episodes, which use no trace
    free: bool = False  # may an input break an assume property of the suite?

    def origin(self, episode: int) -> str:
        """What an episode was made of."""
        if episode < self.plain:
            return "random"
        episode -= self.plain
        return self.traces[episode] if episode < len(self.traces) else "random with trace rows"


@dataclass(frozen=True)
class Kill:
    """A mutant that an assertion caught in the simulation."""

    episode: int
    cycle: int  # from 0
    assertions: tuple[str, ...]
    plain: bool = True  # the inputs are random, and no trace of a solver is in them


@dataclass
class Seen:
    """What the simulation saw of one mutant."""

    kills: list[Kill] = field(default_factory=list)
    # (episode, cycle) of each episode in which an output differed that the proofs compare
    differs: list[tuple[int, int]] = field(default_factory=list)
    # (episode, ports) of each episode in which any output differed from the design
    changed: list[tuple[int, tuple[str, ...]]] = field(default_factory=list)

    @property
    def first(self) -> Kill | None:
        """The one for the record. If there is a plain one it is that, since it does not depend on
        what a solver answered."""
        return min(self.kills, key=lambda k: (not k.plain, k.cycle, k.episode), default=None)

    @property
    def witness(self) -> tuple[int, int] | None:
        """(episode, cycle) of the shortest trace on which an output differs."""
        return min(self.differs, key=lambda w: (w[1], w[0]), default=None)


def compiler() -> str | None:
    """The C++ compiler for the model, or None."""
    return next((c for c in ("c++", "g++", "clang++") if shutil.which(c)), None)


def unavailable(config: Config) -> str:
    """Why there is no simulation for this config, or ""."""
    if config.frontend != "slang":
        return "the front end is sv2v"
    missing = [t for t in ("verilator", "make", "perl") if shutil.which(t) is None]
    if missing or compiler() is None:
        return f"{', '.join([*missing, *([] if compiler() else ['a C++ compiler'])])} not found"
    return ""


class Model:
    """The netlist of the meta-mutant with its assertions, as Verilog with one word for each
    direction."""

    def __init__(self, meta: metamutant.Meta, states: Iterable[str] = ()):
        self.meta = meta
        self._workspace = meta.workspace
        self._config = meta.workspace.config
        self._module = self._read()
        self._next = 1 + max(
            (b for c in self._module["cells"].values() for w in c["connections"].values()
             for b in w if isinstance(b, int)), default=1)  # fmt: skip
        self._next = max(self._next, 1 + max(
            (b for n in self._module["netnames"].values() for b in n["bits"]
             if isinstance(b, int)), default=1))  # fmt: skip
        self.assertions: list[str] = []
        self.environment: list[bool] = []  # for each assumption: is it about the reset only?
        self.flips: dict[int, tuple[str, str]] = {}  # {mutsel: (register or output, name)}
        self.inputs: list[tuple[str, int]] = []  # what each bit of the input word is
        self.outputs: list[tuple[str, int]] = []
        self._selects()
        self._add_flips(set(states))
        self._checks()
        self._steps()
        self._words()

    # ---------------------------------------------------------------- From the source

    def _read(self) -> dict:
        """The flat netlist of the design with the mutants and the checkers of the suite."""
        workspace, config = self._workspace, self._config
        for name in self.meta.files.keys() & workspace.inline.keys():
            made = workspace.inline_form(name, f"../{metamutant.FOLDER}/src/{name}")
            workspace.write_text(f"{metamutant.FOLDER}/inline/{name}", made)
        paths = {n: f"../{p}" for n, p in workspace.job_files(None) if p != f"src/{n}"}
        for name in self.meta.files:
            inside = "inline" if name in workspace.inline else "src"
            paths[name] = f"../{metamutant.FOLDER}/{inside}/{name}"
        words = [*workspace.reader(), *workspace.tops(), *ports.arguments(config)]
        words += [paths.get(name, name) for name in workspace.job_sources()]
        lowered = (
            multiclock.netlist_steps()
            if config.multiclock
            else ["async2sync", "chformal -lower", "chformal -assume -early"]
        )
        steps = [" ".join(words), *workspace.prep_steps(flatten=True), *lowered, _REPLACED,
                 "opt_clean", f"write_json ../{metamutant.FOLDER}/checked.json"]  # fmt: skip
        code, said = run(["yosys", "-q", "-p", "; ".join(steps)], workspace.path / "src",
                         timeout=config.formal.timeout)  # fmt: skip
        if code != 0:
            raise ToolError(f"no netlist for the simulation: {said.strip()[-300:]}")
        path = workspace.path / metamutant.FOLDER / "checked.json"
        module = json.loads(path.read_text(encoding="utf-8"))["modules"][config.top]
        path.unlink()
        metamutant.connect_holds(module)
        return module

    # ------------------------------------------------------------------------ Changes

    def _bit(self) -> int:
        self._next += 1
        return self._next - 1

    def _cell(self, kind: str, out: list[int], width: int = 1, **pins: list) -> None:
        given = {f"{p}_WIDTH": format(len(b), "032b") for p, b in {**pins, "Y": out}.items()
                 if kind != "$mux" and p != "S"}  # fmt: skip
        given |= {f"{p}_SIGNED": "0" for p in pins if kind != "$mux"}
        if kind == "$mux":
            given = {"WIDTH": format(width, "032b")}
        self._module["cells"][f"lemma_{len(self._module['cells'])}_{out[0]}"] = {
            "hide_name": 1, "type": kind, "parameters": given, "attributes": {},
            "port_directions": {**dict.fromkeys(pins, "input"), "Y": "output"},
            "connections": {**pins, "Y": out},
        }  # fmt: skip

    def _chosen(self, number: int) -> int:
        """A bit that is 1 if ``mutsel`` has this number."""
        made = self._bit()
        self._cell("$eq", [made], A=self._mutsel, B=list(format(number, "032b")[::-1]))
        return made

    def _selects(self) -> None:
        self._mutsel = [self._bit() for _ in range(WORD)]
        chosen: dict[int, int] = {}
        for mutant, bits in sorted(metamutant.select_bits(self._module, self.meta).items()):
            if mutant not in self.meta.numbers:
                continue  # it stays off, see PrePass.prepare
            one = self._chosen(self.meta.numbers[mutant])
            chosen |= dict.fromkeys(bits, one)
        for bit in {b for n, net in self._module["netnames"].items()
                    if leaf(n).startswith(schemata.SELECT)
                    for b in net["bits"] if isinstance(b, int)} - chosen.keys():  # fmt: skip
            chosen[bit] = "0"  # type: ignore[assignment]
        self._read_from(chosen)

    def _read_from(self, table: dict[int, int | str]) -> None:
        """Let everything that reads one bit read another one."""
        for cell in self._module["cells"].values():
            for pin, bits in cell["connections"].items():
                if cell["port_directions"][pin] == "input":
                    cell["connections"][pin] = [
                        table.get(b, b) if isinstance(b, int) else b for b in bits
                    ]
        for port in self._module["ports"].values():
            if port["direction"] != "input":
                port["bits"] = [table.get(b, b) if isinstance(b, int) else b for b in port["bits"]]

    def _add_flips(self, states: set[str]) -> None:
        """Each register and each output of the design can be inverted, one at a time. ``states``
        are the names of the registers, since the checkers have registers of their own."""
        targets: dict[tuple[str, str], list[int]] = {
            ("register", name): bits
            for name, bits in metamutant.state_bits(self._module).items() if name in states
        }  # fmt: skip
        for name, port in self._module["ports"].items():
            if port["direction"] != "input":
                bits = list(dict.fromkeys(b for b in port["bits"] if isinstance(b, int)))
                targets["output", name] = bits
        table: dict[int, int | str] = {}
        pending: list[tuple] = []
        number_of: dict[int, int] = {}
        self._flipped: dict[int, set[str]] = defaultdict(set)  # {mutsel: its cells}
        first = len(self.meta.numbers) + 1
        for number, (what, bits) in enumerate(sorted(targets.items()), first):
            bits = [b for b in bits if isinstance(b, int)]
            if not bits:
                continue
            self.flips[number] = what
            chosen = self._chosen(number)
            for bit in bits:
                before, made = table.get(bit, bit), self._bit()
                table[bit] = made
                number_of[made] = number
                pending.append((before, chosen, made))
        self._read_from(table)
        for before, chosen, made in pending:
            self._cell("$xor", [made], A=[before], B=[chosen])
            self._flipped[number_of[made]].add(next(reversed(self._module["cells"])))

    def _checks(self) -> None:
        """An assertion becomes an output that is 1 where it fails, and an assumption too."""
        self._fail: list = []
        self._broken: list = []
        cells = self._module["cells"]
        for name in sorted(cells):
            cell = cells[name]
            if cell["type"] in ("$assert", "$assume"):
                holds, on = cell["connections"]["A"], cell["connections"]["EN"]
                wrong, seen = self._bit(), self._bit()
                self._cell("$not", [wrong], A=holds)
                self._cell("$and", [seen], A=[wrong], B=on)
                if cell["type"] == "$assert":
                    self.assertions.append(leaf(name))
                    self._fail.append(seen)
                else:
                    self._broken.append(seen)
                    self.environment.append(name.startswith(f"u_{formal.RESET_ENVIRONMENT}."))
            if cell["type"] in MARKS:
                del cells[name]

    def _steps(self) -> None:
        """One clock for everything, as in the formal model."""
        self._clock = self._bit()
        self._ticks: set[int | str] = set()  # what clocked a register before
        first = None
        for cell in self._module["cells"].values():
            kind, pins = cell["type"], cell["connections"]
            if kind in ("$ff", "$_FF_"):
                cell["type"] = "$dff"
                cell["parameters"] = {"WIDTH": format(len(pins["D"]), "032b"), "CLK_POLARITY": "1"}
                pins["CLK"], cell["port_directions"]["CLK"] = [self._clock], "input"
            elif "CLK" in pins:
                self._ticks.update(pins["CLK"])
                pins["CLK"], cell["parameters"]["CLK_POLARITY"] = [self._clock], "1"
            elif kind in MEMORIES:
                for pin in ("RD_CLK", "WR_CLK"):
                    self._ticks.update(pins[pin])
                    pins[pin] = [self._clock] * len(pins[pin])
                    size = cell["parameters"][f"{pin}_POLARITY"]
                    cell["parameters"][f"{pin}_POLARITY"] = "1" * len(size)
            elif kind == "$initstate":
                first = first or self._first_step()
                cell["type"], cell["parameters"] = (
                    "$pos",
                    {"A_SIGNED": "0", "A_WIDTH": format(1, "032b"), "Y_WIDTH": format(1, "032b")},
                )
                pins["A"], cell["port_directions"]["A"] = [first], "input"
            elif kind in ("$dlatch", "$adlatch", "$sr", "$dlatchsr"):
                raise ToolError(f"the simulation does not know the cell {kind}")

    def _first_step(self) -> int:
        """A register that is 1 in the first cycle only."""
        made = self._bit()
        self._module["netnames"]["lemma_first"] = {
            "hide_name": 0, "bits": [made], "attributes": {"init": "1"}}  # fmt: skip
        self._late = {
            "hide_name": 1, "type": "$dff", "attributes": {},
            "parameters": {"WIDTH": format(1, "032b"), "CLK_POLARITY": "1"},
            "port_directions": {"CLK": "input", "D": "input", "Q": "output"},
            "connections": {"CLK": [self._clock], "D": ["0"], "Q": [made]},
        }  # fmt: skip
        return made

    _late: dict | None = None

    def _words(self) -> None:
        module, config = self._module, self._config
        if self._late:
            module["cells"]["lemma_first_step"] = self._late
        given: dict[int, tuple[str, int]] = {}
        for name, port in module["ports"].items():
            if port["direction"] == "input" and (config.multiclock or name != config.clock):
                given |= {b: (name, k) for k, b in enumerate(port["bits"]) if isinstance(b, int)}
        self.clocks = {given[bit][0] for bit in self._ticks & given.keys()}
        driven = {self._clock, *self._mutsel}
        self._steady: set[int] = set()
        for name in list(module["cells"]):
            cell = module["cells"][name]
            if cell["type"].startswith("$any") or cell["type"].startswith("$all"):
                if cell["type"].endswith("const"):
                    self._steady.update(cell["connections"]["Y"])
                del module["cells"][name]
                continue
            for pin, bits in cell["connections"].items():
                if cell["port_directions"][pin] == "output":
                    driven.update(b for b in bits if isinstance(b, int))
        read = {b for c in module["cells"].values() for p, w in c["connections"].items()
                if c["port_directions"][p] == "input" for b in w if isinstance(b, int)}  # fmt: skip
        read |= {b for b in [*self._fail, *self._broken] if isinstance(b, int)}
        shown = [(name, k, bit) for name, port in module["ports"].items()
                 if port["direction"] != "input" for k, bit in enumerate(port["bits"])]  # fmt: skip
        read |= {bit for _, _, bit in shown if isinstance(bit, int)}
        # Nothing drives these: a wire that a checker leaves open can have any value in any cycle.
        names: dict[int, tuple[str, int]] = {}
        for name, net in sorted(module["netnames"].items()):
            for k, bit in enumerate(net["bits"]):
                if isinstance(bit, int) and (bit not in names or not net["hide_name"]):
                    names.setdefault(bit, (name, k))
        free = sorted((read - driven - given.keys()), key=lambda b: (names.get(b, ("", 0)), b))
        bits = [*given, *free]
        self.inputs = [given.get(b) or names.get(b, (f"free_{b}", 0)) for b in bits]
        self.free = {k for k, b in enumerate(bits) if b not in given}
        self.steady = {k for k, b in enumerate(bits) if b in self._steady}
        self.outputs = [(name, k) for name, k, _ in shown]
        spare = 3 * WORD  # Verilator then has one type for every word, however short it is

        def word(name: str, direction: str, some: list) -> None:
            size = max(spare, -(-len(some) // WORD) * WORD)
            more = (
                [self._bit() for _ in range(size - len(some))]
                if direction == "input"
                else (["0"] * (size - len(some)))
            )
            module["ports"][name] = {"direction": direction, "bits": [*some, *more]}
            module["netnames"][name] = {"hide_name": 0, "bits": [*some, *more], "attributes": {}}
            self.sizes[name] = size // WORD

        self.sizes: dict[str, int] = {}
        module["ports"] = {}
        for net in module["netnames"].values():
            net["attributes"] = {k: v for k, v in net["attributes"].items() if k == "init"}
        word("lemma_in", "input", bits)
        word("lemma_out", "output", [bit for *_, bit in shown])
        word("lemma_fail", "output", self._fail)
        word("lemma_broken", "output", self._broken)
        for name, some in (("lemma_clk", [self._clock]), ("lemma_mutsel", self._mutsel)):
            module["ports"][name] = {"direction": "input", "bits": some}
            module["netnames"][name] = {"hide_name": 0, "bits": some, "attributes": {}}

    def reached(self, graded: Iterable[str]) -> set[int]:
        """The flips from which some path leads to one of these assertions, also through registers.
        What is not among them cannot change any of the checks."""
        cells, driver = self._module["cells"], {}
        for name, cell in cells.items():
            for pin, bits in cell["connections"].items():
                if cell["port_directions"][pin] == "output":
                    driver.update((b, name) for b in bits if isinstance(b, int))
        wanted = set(graded)
        fails = self._module["ports"]["lemma_fail"]["bits"]
        waiting = [b for b, n in zip(fails, self.assertions, strict=False) if n in wanted]
        seen: set[str] = set()
        while waiting:
            name = driver.get(waiting.pop())
            if name is None or name in seen:
                continue
            seen.add(name)
            cell = cells[name]
            for pin, bits in cell["connections"].items():
                if cell["port_directions"][pin] == "input":
                    waiting += [b for b in bits if isinstance(b, int)]
        return {number for number, some in self._flipped.items() if not seen.isdisjoint(some)}

    # -------------------------------------------------------------------- Hints from the logic

    def comparisons(self) -> tuple[list[dict[int, str]], list[tuple[int, int]]]:
        """(values of input bits that some comparison asks for, the constants with their widths).

        A random address hits no register. The logic says which addresses it knows. Both lists are
        in the order of their values and not of the cells: a cell is named after a signal, and
        another name for it must not give other inputs.
        """
        place = {b: k for k, b in enumerate(self._module["ports"]["lemma_in"]["bits"])}
        patterns: dict[tuple, dict[int, str]] = {}
        constants: dict[tuple[int, int], None] = {}
        for cell in self._module["cells"].values():
            if cell["type"] not in ("$eq", "$ne", "$eqx", "$nex", "$lt", "$le", "$gt", "$ge"):
                continue
            a, b = cell["connections"]["A"], cell["connections"]["B"]
            for one, other in ((a, b), (b, a)):
                fixed = [x if x in ("0", "1") else None for x in one]
                if None in fixed or len(one) < 2 or one is self._mutsel:
                    continue
                value = "".join(reversed([x for x in fixed if x]))
                if other[: len(self._mutsel)] == self._mutsel:
                    continue
                if len(one) <= 64:
                    constants.setdefault((len(one), int(value, 2)))
                asked = {place[y]: x for x, y in zip(fixed, other, strict=False)
                         if y in place and x}  # fmt: skip
                if len(asked) > 1:
                    patterns.setdefault(tuple(sorted(asked.items())), asked)
        found = [patterns[key] for key in sorted(patterns)]
        return found[:MOST_PATTERNS], sorted(constants)[:MOST_CONSTANTS]

    def write(self, folder: Path, name: str, numbers: set[int]) -> None:
        """The Verilog text of the model with these mutants. The select of each other one is 0 for
        good, so nothing is left of its logic. The ports are the same for every part."""
        module = self._numbered = self._numbered or self._pinned(folder)
        cells = dict(module["cells"])
        for key, cell in module["cells"].items():
            pins = cell["connections"]
            if cell["type"] == "$eq" and pins["A"] == self._mutsel:
                number = int("".join(reversed(pins["B"])), 2)
                if number not in numbers:
                    zero = ["0"] * len(self._mutsel)
                    cells[key] = {**cell, "connections": {**pins, "A": zero}}
        (folder / f"{name}.json").write_text(
            json.dumps({"modules": {"lemma": {**module, "cells": cells}}}), encoding="utf-8"
        )
        # Not opt_merge: two registers with one input can hold two values when the power comes on.
        steps = [f"read_json {name}.json", "setundef -zero", "opt_expr", "opt_muxtree", "opt_expr",
                 "opt_clean", f"write_verilog -noattr -simple-lhs {name}.v"]  # fmt: skip
        code, said = run(["yosys", "-q", "-p", "; ".join(steps)], folder,
                         self._config.formal.timeout)  # fmt: skip
        (folder / f"{name}.json").unlink()
        if code != 0:
            raise ToolError(f"no Verilog for the simulation: {said.strip()[-300:]}")

    _numbered: dict | None = None

    def _pinned(self, folder: Path) -> dict:
        """The model with a fixed name for each register, which every part then has. Without a name,
        Yosys gives it a number that depends on the mutants in the text. The names are those of the
        text with all of the mutants, so a part starts in the state in which that one would."""
        module = numbered(self._module)
        nets = module["netnames"]
        marked = {
            name: {**net, "attributes": {**net["attributes"], STORED: name[1:]}}
            if name in module["stored"] else net for name, net in nets.items()
        }  # fmt: skip
        stored = module.pop("stored")
        source = folder / "names.json"
        source.write_text(
            json.dumps({"modules": {"lemma": {**module, "netnames": marked}}}), encoding="utf-8"
        )
        steps = "read_json names.json; opt_clean; write_verilog -simple-lhs names.v"
        code, said = run(["yosys", "-q", "-p", steps], folder, self._config.formal.timeout)
        source.unlink()
        if code != 0:
            raise ToolError(f"no Verilog for the simulation: {said.strip()[-300:]}")
        text = folder / "names.v"
        names = {f"${k}": n for k, n in _NAMED.findall(text.read_text(encoding="utf-8"))}
        text.unlink()
        if missing := stored - names.keys():
            raise ToolError(f"{len(missing)} registers of the model have no name")
        return {**module, "netnames": {
            names.get(name, name): {**net, "hide_name": int(name not in names)
                                    if name in stored else net["hide_name"]}
            for name, net in nets.items()
        }}  # fmt: skip


def numbered(module: dict) -> dict:
    """The same circuit with a number for each cell and each net, and without any name.

    Verilator gives a register without a reset a random first value, and takes it from the name of
    the register. So a new name, or a new line above it, would start the design in another state.
    The numbers come from a walk that begins at the outputs and goes backwards through the pins.
    ``stored`` names the nets that a register drives.
    """
    cells, driver, first = module["cells"], {}, {}
    for name, cell in cells.items():
        for pin, bits in cell["connections"].items():
            if cell["port_directions"][pin] == "output":
                driver.update((b, name) for b in bits if isinstance(b, int))
    for net in module["netnames"].values():
        for bit, value in zip(net["bits"], reversed(net["attributes"].get("init", "")),
                              strict=False):  # fmt: skip
            if value in "01":
                first[bit] = value
    ports = module["ports"]
    waiting = [b for p in ports.values() if p["direction"] == "output" for b in p["bits"]][::-1]
    order: dict[str, None] = {}
    while waiting:
        name = driver.get(waiting.pop())
        if name is None or name in order:
            continue
        order[name] = None
        pins = cells[name]["connections"]
        sides = cells[name]["port_directions"]
        waiting += [b for p in sorted(pins) if sides[p] == "input" for b in pins[p]][::-1]
    nets = {n: {"hide_name": 0, "bits": p["bits"], "attributes": {}} for n, p in ports.items()}
    kept, stored = {}, set()
    for number, name in enumerate(order):
        cell = cells[name]
        kept[f"$c{number}"] = {**cell, "hide_name": 1, "attributes": {}}
        for pin in sorted(cell["connections"]):
            bits = cell["connections"][pin]
            if cell["port_directions"][pin] == "output":
                start = "".join(first.get(b, "x") for b in reversed(bits))
                told = {"init": start} if start.strip("x") else {}
                nets[f"$n{number}{pin}"] = {"hide_name": 1, "bits": bits, "attributes": told}
                if cell["type"] in REGISTERS:
                    stored.add(f"$n{number}{pin}")
    return {"attributes": {"top": "1"}, "ports": ports, "cells": kept, "netnames": nets,
            "stored": stored}  # fmt: skip


class Simulation:
    """A model with all of the mutants, in parts of ``meta_chunk_size``.

    A part is compiled when it is needed first. The stimulus is chosen on the first one, and the
    design is the same in all of them, so the size of a part changes what a sweep costs and not what
    it finds."""

    def __init__(self, model: Model, jobs: int):
        self.model, self._jobs = model, jobs
        self._workspace = model.meta.workspace
        self._config = self._workspace.config
        self._folder = self._workspace.path / metamutant.FOLDER
        size, count = self._config.simulation.meta_chunk_size, len(model.meta.numbers)
        size = size or max(count, 1)
        self._parts = [set(range(k, min(k + size, count + 1)))
                       for k in range(1, max(count, 1) + 1, size)]  # fmt: skip
        self._parts[0] |= set(model.flips)
        self.compiled: dict[int, float] = {}  # {part: seconds}
        self._plans: dict[int, list[str]] = {}
        self._shows: dict[tuple[int, int], str] = {}  # {(stimulus, power): what the design does}

    @property
    def parts(self) -> int:
        return len(self._parts)

    def _program(self, part: int) -> str:
        """The compiled model of one part."""
        built = f"built_{part}"
        program = f"{built}/lemma_sim"
        if part in self.compiled:
            return program
        began = time.monotonic()
        self.model.write(self._folder, f"model_{part}", self._parts[part])
        shutil.copyfile(BENCH, self._folder / "simulation.cpp")
        s = self.model.sizes
        flags = " ".join(
            f"-D{n}={s[k]}" for n, k in (("LEMMA_IN", "lemma_in"), ("LEMMA_OUT", "lemma_out"),
                                         ("LEMMA_ASSERTED", "lemma_fail"),
                                         ("LEMMA_ASSUMED", "lemma_broken"))
        )  # fmt: skip
        command = [
            "verilator", "--cc", "--exe", "--build", "-j", str(self._jobs), "-Wno-fatal",
            "-Wno-lint", "-Wno-style", "--x-assign", "0", "--x-initial", "unique", "-O3",
            "--output-split", "20000", "--top-module", "lemma", "--prefix", "Vlemma",
            "--Mdir", built, "-CFLAGS", f"-O1 -std=c++17 {flags}", "-MAKEFLAGS", "-s",
            "-o", "lemma_sim", f"model_{part}.v", "simulation.cpp",
        ]  # fmt: skip
        code, said = run(command, self._folder, timeout=self._config.formal.timeout)
        if code != 0 or not (self._folder / program).is_file():
            wrong = [x for x in said.splitlines() if "rror" in x] or said.splitlines()[-3:]
            raise ToolError(f"the model does not compile: {' '.join(wrong)[:300]}")
        for path in (self._folder / built).iterdir():
            if path.name != "lemma_sim":
                shutil.rmtree(path) if path.is_dir() else path.unlink()
        self.compiled[part] = round(time.monotonic() - began, 1)
        return program

    # --------------------------------------------------------------------- The stimulus

    def make(
        self, number: int, episodes: int, traces: Iterable[tuple[str, list[dict[str, str]]]] = (),
        free: bool = False,
    ) -> Stimulus:  # fmt: skip
        """Choose the inputs of a sweep. Every trace is an episode of its own, and its values are a
        pool for the random ones. The same ``number`` gives the same random choices.

        With ``free``, the inputs may break the assume properties of the suite. What the formal
        model says about the reset still holds. So a difference to the design that comes up there is
        a witness against the first question of the certifier, which has no other assumption."""
        settings = self._config.simulation
        chosen = list(traces)[:MOST_TRACES]
        # First the random inputs that rest on no trace, then the traces, and at last inputs that
        # are put together from the rows of the traces.
        around = episodes // 4 if chosen else 0
        plain = episodes - around
        lines = [f"run {plain + len(chosen) + around} {settings.cycles} "
                 f"{self._config.mutation.seed + number - 1} "
                 f"{4 * len(self._config.clocks) if self._config.multiclock else 1} "
                 f"{plain}"]  # fmt: skip
        lines += self._fields()
        patterns, constants = self._hints = self._hints or self.model.comparisons()
        for asked in patterns:
            lines.append("pattern " + " ".join(f"{k} {v}" for k, v in sorted(asked.items())))
        lines += [f"constant {width} {value}" for width, value in constants]
        place = {what: k for k, what in enumerate(self.model.inputs)}
        for _, rows in chosen:
            lines.append("trace")
            for row in rows:
                value = 0
                for port, bits in row.items():
                    for k, bit in enumerate(reversed(bits)):
                        if bit == "1" and (port, k) in place:
                            value |= 1 << place[port, k]
                lines.append(f"row {value:x}")
        names = list(dict.fromkeys(name for name, _ in self.model.outputs))
        numbers = {name: k for k, name in enumerate(names)}
        self._names = names
        lines.append("ports " + " ".join(str(numbers[name]) for name, _ in self.model.outputs))
        self._plans[number] = lines
        self._write_plan(number, free)
        self._ask(0, "make", number)
        return Stimulus(number, self._read_rows(number), [n for n, _ in chosen], plain, free)

    _hints: tuple | None = None

    def _fields(self) -> list[str]:
        """``field <lowest bit> <width> <kind> <group>`` for each field of each input."""
        layout = Layout(self._config, self._workspace.path)
        resets = {r.signal: RESET_LOW if r.active == "low" else RESET_HIGH
                  for r in self._config.resets}  # fmt: skip
        clocks = self._config.clocks if self._config.multiclock else ()
        first: dict[str, int] = {}
        size: dict[str, int] = defaultdict(int)
        for k, (name, _) in enumerate(self.model.inputs):
            first.setdefault(name, k)
            size[name] += 1
        inside: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for name, (port, low, width) in layout.places().items():
            if name != port and port in first:
                inside[port].append((low, width))
        lines = []
        for group, (name, low) in enumerate(first.items()):
            kind = resets.get(name, CLOCK if name in clocks else DATA)
            kind = CONSTANT if low in self.model.steady else kind
            parts = inside.get(name) or [(0, size[name])]
            if sum(width for _, width in parts) != size[name]:
                parts = [(0, size[name])]
            lines += [f"field {low + at} {width} {kind} {group}" for at, width in sorted(parts)]
        return lines

    def _write_plan(self, number: int, free: bool, power: int = 0) -> None:
        """The plan of a stimulus. The masks say what counts in this sweep."""
        graded = set() if free else self._workspace.graded_assertions
        targets = self._config.mutation.coi_targets
        masks = {
            "graded": ("lemma_fail", [n in graded for n in self.model.assertions]),
            "assumed": ("lemma_broken", [e or not free for e in self.model.environment]),
            # The proofs of equivalence compare these outputs, so only there it is a witness.
            "compared": ("lemma_out", [not targets or n in targets for n, _ in self.model.outputs]),
        }  # fmt: skip
        text = list(self._plans[number])
        word, episodes, cycles, seed, *more = text[0].split()
        text[0] = " ".join([word, episodes, cycles, str(int(seed) + power), *more])
        for name, (port, bits) in masks.items():
            words = [0] * self.model.sizes[port]
            for k, on in enumerate(bits):
                words[k // WORD] |= on << (k % WORD)
            text.append(f"{name} {' '.join(map(str, words))}")
        (self._folder / f"plan_{number}.txt").write_text("\n".join(text) + "\n", "utf-8")

    def _ask(self, part: int, mode: str, number: int, *arguments: str) -> list[str]:
        command = [str(self._folder / self._program(part)), mode, f"plan_{number}.txt",
                   f"stimulus_{number}.bin", *arguments]  # fmt: skip
        code, said = run(command, self._folder, timeout=self._config.simulation.timeout)
        lines = said.splitlines()
        if code != 0 or not lines:
            raise ToolError(f"the simulation stopped: {said.strip()[-300:] or code}")
        if lines[0].startswith("golden"):
            _, episode, cycle = lines[0].split()
            raise ToolError(f"an assertion fails on the design in cycle {cycle} of {episode}")
        return lines

    def _read_rows(self, number: int) -> list[list[int]]:
        data = (self._folder / f"stimulus_{number}.bin").read_bytes()
        size, at, rows = 4 * self.model.sizes["lemma_in"], 4, []
        for _ in range(struct.unpack_from("<I", data, 0)[0]):
            count = struct.unpack_from("<I", data, at)[0]
            at += 4
            rows.append([
                int.from_bytes(data[at + k * size : at + (k + 1) * size], "little")
                for k in range(count)
            ])  # fmt: skip
            at += count * size
        return rows

    def inputs(self, stimulus: Stimulus, episode: int, cycles: int) -> list[dict[str, str]]:
        """{port: bits} for each of the first cycles of an episode, as ``formal.replay_trace``
        takes them. Wires that nothing drives are not among them, and no clock is: all clocks of
        the formal model tick together, and a value for one of them would contradict that."""
        sizes: dict[str, int] = defaultdict(int)
        for k, (name, _) in enumerate(self.model.inputs):
            sizes[name] += k not in self.model.free and name not in self.model.clocks
        found = []
        for row in stimulus.rows[episode][:cycles]:
            bits = {name: ["0"] * size for name, size in sizes.items() if size}
            for k, (name, index) in enumerate(self.model.inputs):
                if name in bits and k not in self.model.free and row >> k & 1:
                    bits[name][sizes[name] - 1 - index] = "1"
            found.append({name: "".join(word) for name, word in bits.items()})
        return found

    # ------------------------------------------------------------------------- The sweep

    def sweep(
        self, stimulus: Stimulus, numbers: Iterable[int], until: int = WHOLE, power: int = 0
    ) -> dict[int, Seen]:
        """Run these mutants, each until the end of the stimulus, or until its first kill, or until
        the shortest trace is known on which an output differs. ``power`` chooses other first values
        for the registers without a reset, with the same inputs."""
        numbers = sorted(numbers)
        # What counts can have changed since.
        self._write_plan(stimulus.number, stimulus.free, power)
        found: dict[int, Seen] = {n: Seen() for n in numbers}
        for part, inside in enumerate(self._parts):
            if some := [n for n in numbers if n in inside]:
                self._program(part)
                self._run(stimulus, part, some, until, found, power)
        METER.simulated(len(numbers), sum(map(len, stimulus.rows)))
        return found

    def _run(
        self, stimulus: Stimulus, part: int, numbers: list[int], until: int, found: dict[int, Seen],
        power: int,
    ) -> None:  # fmt: skip
        shares = [numbers[k :: self._jobs] for k in range(min(self._jobs, len(numbers)))]

        def ask(k: int) -> list[str]:
            name = f"mutants_{stimulus.number}_{k}.txt"
            # The design runs first and last. It has to look like itself both times.
            text = "\n".join(f"{n} {until}" for n in (0, *shares[k], 0))
            (self._folder / name).write_text(text + "\n", encoding="utf-8")
            lines = self._ask(part, "run", stimulus.number, name)
            (self._folder / name).unlink()
            if lines[-1] != "end":
                raise ToolError("the simulation ended early")
            return lines[:-1]

        with ThreadPoolExecutor(self._jobs) as pool:
            for first, *lines in pool.map(ask, range(len(shares))):
                shown = first.removeprefix("design ")
                if self._shows.setdefault((stimulus.number, power), shown) != shown:
                    raise ToolError(f"the design does something else in part {part} of the model")
                for line in lines:
                    number, episode, killed, *rest = line.split()
                    if number == "0":
                        raise ToolError("the design does not behave like itself in the simulation")
                    plain = int(episode) < stimulus.plain
                    self._note(found[int(number)], int(episode), int(killed), rest, plain)

    def _note(self, seen: Seen, episode: int, killed: int, rest: list[str], plain: bool) -> None:
        if killed >= 0:
            names = {self.model.assertions[int(w[1:])] for w in rest if w[0] == "a"}
            seen.kills.append(Kill(episode, killed, tuple(sorted(names)), plain))
        at = next(int(w[1:]) for w in rest if w[0] == "d")
        if at >= 0:
            seen.differs.append((episode, at))
        if ports := tuple(self._names[int(w[1:])] for w in rest if w[0] == "p"):
            seen.changed.append((episode, ports))


# ------------------------------------------------------------------------- Traces of solvers

_TRACE = re.compile(r"trace(\d*)\.yw$")


def cover_traces(workspace: formal.Workspace, job: str = "golden_cover") -> list:
    """(name, rows) of each trace that reached a cover on the design."""
    found = []
    for path in sorted((workspace.path / job).glob("engine_*/trace*.yw"), key=_order):
        if rows := yosys_witness(path):
            found.append((f"cover:{path.stem}", rows))
    return found


def _order(path: Path) -> tuple[str, int]:
    number = _TRACE.search(path.name)
    return path.parent.name, int(number[1] or 0) if number else 0


def yosys_witness(path: Path) -> list[dict[str, str]]:
    """{port: bits} for each step of a ``.yw`` file, of the signals of the top module."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != "Yosys Witness Trace":
        return []
    rows = []
    for step in data["steps"]:
        bits, at, row = step["bits"][::-1], 0, {}
        for signal in data["signals"]:
            word = bits[at : at + signal["width"]]
            at += signal["width"]
            if len(signal["path"]) == 1 and not signal["init_only"] and word:
                name = signal["path"][0].lstrip("\\")
                before = row.get(name, "")
                whole = before.rjust(signal["offset"], "0") if signal["offset"] else ""
                row[name] = word[::-1].replace("?", "0").replace("x", "0") + whole
        rows.append(row)
    return rows


def keep_small(workspace: formal.Workspace) -> None:
    """Take out what a run can make again. The model of a large design has tens of megabytes."""
    folder = workspace.path / metamutant.FOLDER
    for path in [folder / "off", folder / "alone", *folder.glob("built_*")]:
        shutil.rmtree(path, ignore_errors=True)
    for path in folder.glob("model_*.v"):
        path.unlink()
