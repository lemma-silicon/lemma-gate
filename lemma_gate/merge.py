"""One induction step in place of a proof over all cycles, for a mutant of a large design.

The miter of equivalence.py holds both circuits in full, and a solver has to work through all
cycles of it. A mutant is one edit, so there is a much smaller question to ask first, the one
that a logic equivalence checker asks:

    If every register equals its partner in the other circuit, do both circuits then have
    the same outputs, and the same next value of every register?

If so, the circuits are equal in all cycles, because the partners start with the same value (see
``share_start_state``). To answer it, no register is needed. Its output is a free input that
both sides share. So the logic of both sides can be numbered: two cells of the same type, with
the same parameters and equal inputs, have equal outputs. Everything with equal numbers is
dropped, and only the logic behind the edit, up to the next register, is left for the solver.

A counterexample to the question is not a verdict. It may start in a state that the design
never reaches. Then the search and the proof on the whole miter follow as usual.

With ``mutation.local_state`` there is a question between the two. The registers with a next value
that can be another one are often few, such as the mask of one arbiter. Only they are followed
over all cycles, on both sides, and all others stay inputs (``Step.over_time``).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable

FLIP_FLOPS = ("$_DFF_P_", "$_DFF_N_")
# Cells whose outputs are a function of their inputs in the same cycle. Any other cell, for
# example a latch or $anyseq, is never taken as equal to one of the other circuit.
FUNCTIONS = {
    "$not", "$pos", "$neg", "$and", "$or", "$xor", "$xnor", "$reduce_and", "$reduce_or",
    "$reduce_xor", "$reduce_xnor", "$reduce_bool", "$shl", "$shr", "$sshl", "$sshr", "$shift",
    "$shiftx", "$lt", "$le", "$eq", "$ne", "$eqx", "$nex", "$ge", "$gt", "$add", "$sub", "$mul",
    "$div", "$mod", "$divfloor", "$modfloor", "$pow", "$logic_not", "$logic_and", "$logic_or",
    "$mux", "$pmux", "$bmux", "$demux", "$bwmux", "$bweqx", "$slice", "$concat", "$lut", "$sop",
    "$alu", "$macc", "$fa", "$lcu", "$buf",
    "$_BUF_", "$_NOT_", "$_AND_", "$_NAND_", "$_OR_", "$_NOR_", "$_XOR_", "$_XNOR_", "$_ANDNOT_",
    "$_ORNOT_", "$_MUX_", "$_NMUX_",
}  # fmt: skip
# Those that can give an x although no input is x.
PARTIAL = {"$shiftx", "$div", "$mod", "$divfloor", "$modfloor", "$pow"}
_Bit = int | str


class Circuit:
    """One flat module: its cells, what drives each bit, and an order to evaluate the logic."""

    def __init__(self, netlist: dict):
        self.module = next(iter(netlist["modules"].values()))
        self.cells: dict[str, dict] = self.module["cells"]
        self.start_of = _start_values(self.module)
        self.driver: dict[int, str] = {}
        for name, cell in self.cells.items():
            for bit in _pins(cell, "output"):
                self.driver[bit] = name
        self.read = {bit for cell in self.cells.values() for bit in _pins(cell, "input")}
        self.read |= {b for p in self.module["ports"].values() for b in p["bits"]
                      if isinstance(b, int)}  # fmt: skip
        self.order = self._order()

    def register(self, output: int) -> dict | None:
        """The flip-flop that drives a bit."""
        cell = self.cells.get(self.driver.get(output, ""), {"type": ""})
        return cell if cell["type"] in FLIP_FLOPS else None

    def fixed_like(self, other: Circuit) -> list[tuple[int, int]]:
        """Pairs of registers with the same name and the same fixed start value."""
        there = other.start_of
        return [(bit, there[key]) for key, bit in self.start_of.items() if key in there]

    def _order(self) -> list[str]:
        """The cells that are functions, each one after those that it reads."""
        order: list[str] = []
        state: dict[str, bool] = {}  # False: being visited, True: done
        for root in self.cells:
            stack = [(root, False)]
            while stack:
                name, ready = stack.pop()
                if ready:
                    state[name] = True
                    order.append(name)
                    continue
                if name in state or self.cells[name]["type"] not in FUNCTIONS:
                    continue
                state[name] = False
                stack.append((name, True))
                for bit in _pins(self.cells[name], "input"):
                    before = self.driver.get(bit)
                    if before is not None and before not in state:
                        stack.append((before, False))
        return order


def _pins(cell: dict, direction: str) -> Iterable[int]:
    for pin, bits in cell["connections"].items():
        if cell["port_directions"][pin] == direction:
            yield from (b for b in bits if isinstance(b, int))


def _start_values(module: dict) -> dict[tuple[str, int, str], int]:
    """{(name, index, start value): bit} of every named bit with a fixed start value."""
    found = {}
    for name, net in module["netnames"].items():
        value = str(net["attributes"].get("init", ""))
        for index, bit in enumerate(net["bits"]):
            known = index < len(value) and value[-1 - index] in "01"
            if isinstance(bit, int) and known and not net["hide_name"]:
                found[name, index, value[-1 - index]] = bit
    return found


class Step:
    """The induction step for the design and a mutant.

    ``matched`` pairs the registers of the two that start with the same, arbitrary value. The
    design is read without the SVA, just like the mutant, so no assumption is used here.
    """

    def __init__(
        self, gold: Circuit, gate: Circuit, matched: list[tuple[int, int]],
        targets: Iterable[str] = (), kept: Iterable[int] = (),
    ):  # fmt: skip
        """``kept`` are registers of the design that are not taken as equal, see ``over_time``."""
        self.sides = (gold, gate)
        candidates = [*matched, *gold.fixed_like(gate)]
        self._partners = {
            left: right
            for left, right in candidates
            if (one := gold.register(left)) and (other := gate.register(right))
            and one["type"] == other["type"]
        }  # fmt: skip
        self._kept = {left: self._partners.pop(left) for left in sorted(kept)}
        self._numbers = self._number()
        self._targets = set(targets)

    def _number(self) -> tuple[dict[int, int], dict[int, int]]:
        """A number for each bit of both circuits. Equal numbers mean equal values, if the
        partners are equal."""
        known: dict[tuple, int] = {}
        back = {right: left for left, right in self._partners.items()}
        shared = ({left: left for left in self._partners}, back)
        result = []
        for k, side in enumerate(self.sides):
            numbers: dict[int, int] = {}

            def value(bit: _Bit, k: int = k, numbers: dict[int, int] = numbers) -> _Bit:
                if isinstance(bit, str):
                    return bit
                if bit not in numbers:  # no driver, a loop, or a cell that is no function
                    pair = shared[k].get(bit)
                    key = ("alone", k, bit) if pair is None else ("register", pair)
                    numbers[bit] = known.setdefault(key, len(known))
                return numbers[bit]

            for name, port in side.module["ports"].items():
                if port["direction"] == "input":
                    for index, bit in enumerate(port["bits"]):
                        numbers[bit] = known.setdefault(("input", name, index), len(known))
            for name in side.order:
                cell = side.cells[name]
                reads = {
                    pin: tuple(value(b) for b in bits)
                    for pin, bits in cell["connections"].items()
                    if cell["port_directions"][pin] == "input"
                }
                for (pin, index), key in _meaning(cell, reads).items():
                    bit = cell["connections"][pin][index]
                    if isinstance(bit, int):
                        number = key if isinstance(key, int) else known.setdefault(key, len(known))
                        numbers[bit] = number
            for bit in side.read | {pair[k] for pair in self._kept.items()}:
                value(bit)
            result.append(numbers)
        return result[0], result[1]

    def open_pairs(self) -> list[tuple[_Bit, _Bit]]:
        """What the solver has to show equal: outputs and next values without equal numbers."""
        gold, gate = self.sides
        pairs = [
            pair
            for name, port in sorted(gold.module["ports"].items())
            if port["direction"] == "output" and (name in self._targets or not self._targets)
            for pair in zip(port["bits"], gate.module["ports"][name]["bits"], strict=True)
        ]
        for left, right in self._partners.items():
            one, other = gold.register(left), gate.register(right)
            assert one and other
            pairs += [(one["connections"][pin][0], other["connections"][pin][0]) for pin in "CD"]
        return [pair for pair in pairs if self._see(0, pair[0]) != self._see(1, pair[1])]

    def _see(self, side: int, bit: _Bit) -> _Bit:
        return bit if isinstance(bit, str) else self._numbers[side][bit]

    def question(self, pairs: list[tuple[_Bit, _Bit]]) -> dict:
        """A module ``miter`` without registers that asserts that these pairs are equal."""
        cells, moved, result = self._logic()
        compare(cells, "", [(a, moved(b)) for a, b in pairs], result)
        return {"modules": {"miter": reachable(cells)}}

    def _logic(self) -> tuple[dict[str, dict], Callable[[_Bit], _Bit], int]:
        """The logic of the design, that of the mutant where it is another one, how to find a bit
        of the mutant in there, and the first number that is free."""
        gold, gate = self.sides
        first: dict[int, int] = {}
        for bit, number in self._numbers[0].items():
            first.setdefault(number, bit)
        offset = 1 + max(self._numbers[0], default=1)

        def moved(bit: _Bit) -> _Bit:
            """The bit of the mutant, or the equal one of the design."""
            if isinstance(bit, str):
                return bit
            return first.get(self._numbers[1][bit], bit + offset)

        cells = {
            f"gold_{name}": cell for name, cell in gold.cells.items() if cell["type"] in FUNCTIONS
        }
        for name in gate.order:
            cell = gate.cells[name]
            if all(moved(b) != b + offset for b in _pins(cell, "output")):
                continue
            pins = {pin: [moved(b) for b in bits] if cell["port_directions"][pin] == "input"
                    else [b + offset if isinstance(b, int) else b for b in bits]
                    for pin, bits in cell["connections"].items()}  # fmt: skip
            cells[f"gate_{name}"] = {**cell, "connections": pins}
        return cells, moved, offset + 1 + max(self._numbers[1], default=1)

    # ------------------------------------------------------------------ A few registers over time

    def open_words(self) -> list[tuple[list[int], list[tuple[_Bit, _Bit]]]]:
        """The same as ``open_pairs``, for each output and each register of the source: (register
        bits of the design, or none for an output; what has to be equal)."""
        gold, gate = self.sides
        found: dict[tuple[str, str], tuple[list[int], list[tuple[_Bit, _Bit]]]] = {}
        for name, port in gold.module["ports"].items():
            if port["direction"] == "output" and (name in self._targets or not self._targets):
                pairs = zip(port["bits"], gate.module["ports"][name]["bits"], strict=True)
                found["output", name] = ([], list(pairs))
        words = {}
        for name, net in sorted(gold.module["netnames"].items()):
            words |= {bit: name for bit in net["bits"] if bit not in words}
        for left, right in self._partners.items():
            one, other = gold.register(left), gate.register(right)
            assert one and other
            bits, pairs = found.setdefault(("register", words.get(left, str(left))), ([], []))
            bits.append(left)
            pairs += [(one["connections"][pin][0], other["connections"][pin][0]) for pin in "CD"]
        for _, pairs in found.values():
            pairs[:] = [p for p in pairs if self._see(0, p[0]) != self._see(1, p[1])]
        return [found[key] for key in sorted(found) if found[key][1]]

    def can_keep(self, bits: Iterable[int]) -> bool:
        """Do these registers take a value in each step, at a rising edge of an input?"""
        gold, gate = self.sides
        inputs = {b for p in gold.module["ports"].values() if p["direction"] == "input"
                  for b in p["bits"]}  # fmt: skip
        for left in bits:
            one, other = gold.register(left), gate.register(self._partners[left])
            assert one and other
            clock = one["connections"]["C"][0]
            if one["type"] != "$_DFF_P_" or clock not in inputs:
                return False
            if self._see(0, clock) != self._see(1, other["connections"]["C"][0]):
                return False
        return True

    def over_time(
        self, words: list[tuple[list[int], list[tuple[_Bit, _Bit]]]], reset: tuple[str, bool] | None
    ) -> dict:
        """A module ``miter`` with one assertion ``equal_<k>`` for each of these words.

        The ``kept`` registers are in there twice, once for each circuit. Both start with the same,
        arbitrary value. Every other register is an input that both sides share, so it may take any
        value in any step. If all words are equal in every step, then so are the circuits: in the
        first cycle all registers are equal, and as long as those that are not kept are equal, the
        kept ones do what they do here, so the next values of the others are equal as well.

        ``reset`` is (name, active high) of the reset that is active in the first cycle.
        """
        gold, gate = self.sides
        cells, moved, free = self._logic()
        begun = free
        free += 1
        for left, right in self._kept.items():
            start, stored = free, (free + 1, free + 2)
            free += 3
            for k, (side, visible) in enumerate(((gold, left), (gate, right))):
                register = side.register(visible)
                assert register
                following = register["connections"]["D"][0]
                shown = visible if k == 0 else moved(visible)
                name = f"lemma_{'ab'[k]}{left}"
                cells[f"{name}_state"] = _cell(
                    "$_FF_", {}, D=[moved(following) if k else following], Q=[stored[k]]
                )
                cells[f"{name}_start"] = _cell(
                    "$_MUX_", {}, A=[start], B=[stored[k]], S=[begun], Y=[shown]
                )
        if self._kept:
            cells["lemma_begin"] = _cell("$_FF_", {}, D=["1"], Q=[begun])
            if reset:
                name, high = reset
                wire = gold.module["ports"][name]["bits"][0]
                kind = "$_OR_" if high else "$_ORNOT_"
                cells["lemma_reset"] = _cell(kind, {}, A=[begun], B=[wire], Y=[free])
                cells["lemma_reset_first"] = _cell("$assume", {}, A=[free], EN=["1"])
                free += 1
        for k, (_, pairs) in enumerate(words):
            compare(cells, f"_{k}", [(a, moved(b)) for a, b in pairs], free + k)
        module = reachable(cells)
        if self._kept:
            module["netnames"]["lemma_begun"] = {
                "hide_name": 0, "bits": [begun], "attributes": {"init": "0"}
            }  # fmt: skip
        return {"modules": {"miter": module}}


def compare(cells: dict, tag: str, pairs: list[tuple[_Bit, _Bit]], result: int) -> None:
    """Assert that these pairs are equal."""
    width = _number(len(pairs))
    parameters = {"A_SIGNED": _number(0), "B_SIGNED": _number(0), "A_WIDTH": width,
                  "B_WIDTH": width, "Y_WIDTH": _number(1)}  # fmt: skip
    cells[f"lemma_compare{tag}"] = _cell(
        "$eqx", parameters, A=[a for a, _ in pairs], B=[b for _, b in pairs], Y=[result]
    )
    cells[f"lemma_equal{tag}"] = _cell("$assert", {}, A=[result], EN=["1"])


def only_outputs(module: str, targets: Iterable[str]) -> list[str]:
    """The Yosys command that leaves only these outputs of a flat module, if there are any."""
    kept = union(f"{module}/w:{name}" for name in targets)
    return [f"delete -output {module}/o:* {kept} %d"] if kept else []


def union(patterns: Iterable[str]) -> str:
    """One Yosys selection of all patterns. An operator that follows takes the last item only."""
    return " ".join(f"{pattern}{' %u' * (k > 0)}" for k, pattern in enumerate(patterns))


_BITWISE = {
    "$and": "and", "$_AND_": "and", "$or": "or", "$_OR_": "or", "$xor": "xor", "$_XOR_": "xor",
    "$not": "not", "$_NOT_": "not",
}  # fmt: skip
_SYMMETRIC = {"$eq", "$ne", "$eqx", "$nex", "$add", "$mul", "$logic_and", "$logic_or"}
_ANY_ORDER = {"$reduce_and", "$reduce_or", "$reduce_bool", "$reduce_xor", "$logic_not"}


def _meaning(cell: dict, reads: dict[str, tuple]) -> dict[tuple[str, int], tuple | int]:
    """{(pin, index) of an output: what it computes}, with the same key for the same function.

    Yosys may split a word in one circuit where it does not in the other, or swap two operands.
    So a cell that works on each bit alone gets a key for each bit, and the order of operands is
    left out where it does not matter.
    """
    kind, outputs = cell["type"], {}
    size = len(cell["connections"]["Y"]) if "Y" in cell["connections"] else 0
    if kind in ("$mux", "$_MUX_"):
        for k, (a, b) in enumerate(zip(reads["A"], reads["B"], strict=True)):
            same = a == b and isinstance(a, int)
            outputs["Y", k] = a if same else ("mux", a, b, *reads["S"])
        return outputs
    if kind in _BITWISE and all(len(word) >= size for word in reads.values()):
        for k in range(size):
            operands = sorted((word[k] for word in reads.values()), key=str)
            outputs["Y", k] = (_BITWISE[kind], *operands)
        return outputs
    shape = tuple(sorted(cell["parameters"].items()))
    words = [bits for _, bits in sorted(reads.items())]
    if kind in _ANY_ORDER:
        words = [tuple(sorted(words[0], key=str))]
    elif kind in _SYMMETRIC and all(
        cell["parameters"][f"A_{what}"] == cell["parameters"][f"B_{what}"]
        for what in ("SIGNED", "WIDTH")
    ):
        words.sort(key=str)
    for pin, bits in cell["connections"].items():
        if cell["port_directions"][pin] == "output":
            for k in range(len(bits)):
                outputs[pin, k] = (kind, shape, tuple(words), pin, k)
    return outputs


def reachable(cells: dict[str, dict]) -> dict:
    """The module with what the assertions read. What nothing drives is an input."""
    driver = {bit: name for name, cell in cells.items() for bit in _pins(cell, "output")}
    waiting = [n for n, c in cells.items() if c["type"] in ("$assert", "$assume")]
    kept, inputs = set(waiting), set()
    while waiting:
        for bit in _pins(cells[waiting.pop()], "input"):
            before = driver.get(bit)
            if before is None:
                inputs.add(bit)
            elif before not in kept:
                kept.add(before)
                waiting.append(before)
    ports = {"lemma_free": {"direction": "input", "bits": sorted(inputs)}} if inputs else {}
    return {
        "attributes": {}, "ports": ports,
        "netnames": {n: {"hide_name": 0, "bits": p["bits"], "attributes": {}}
                     for n, p in ports.items()},
        "cells": {name: cell for name, cell in cells.items() if name in kept},
    }  # fmt: skip


def _cell(kind: str, parameters: dict, **connections: list) -> dict:
    return {
        "hide_name": 0,
        "type": kind,
        "parameters": parameters,
        "attributes": {},
        "port_directions": {p: "output" if p in "YQ" else "input" for p in connections},
        "connections": connections,
    }


def _number(value: int) -> str:
    return format(value, "032b")


# ------------------------------------------------------- Registers behind a reset


def names_behind_reset(module: dict, registers: dict[int, set]) -> dict[int, set]:
    """Names for registers that lost theirs to the multiplexer that makes a reset synchronous.

    For ``always_ff @(posedge clk or negedge rst_n)`` Yosys makes a register without a reset, and
    behind it a multiplexer that selects the reset value. The name in the source is that of the
    multiplexer. So a register without a name, that only such a multiplexer reads, gets the name
    of the output of it.
    """
    names: dict[int, set[tuple[str, int]]] = defaultdict(set)
    for name, net in module["netnames"].items():
        if not net["hide_name"]:
            for index, bit in enumerate(net["bits"]):
                if isinstance(bit, int):
                    names[bit].add((f"{name} before reset", index))
    readers: dict[int, list[tuple[dict, str, int]]] = defaultdict(list)
    for cell in module["cells"].values():
        for pin, bits in cell["connections"].items():
            if cell["port_directions"][pin] == "input":
                for index, bit in enumerate(bits):
                    if isinstance(bit, int):
                        readers[bit].append((cell, pin, index))
    found = dict(registers)
    for bit, own in registers.items():
        if own or len(readers[bit]) != 1:
            continue
        cell, pin, index = readers[bit][0]
        if cell["type"] not in ("$mux", "$_MUX_") or pin not in ("A", "B"):
            continue
        if isinstance(cell["connections"]["B" if pin == "A" else "A"][index], str):
            output = cell["connections"]["Y"][index]
            found[bit] = names[output] if isinstance(output, int) else set()
    return found
