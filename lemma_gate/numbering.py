"""Which parts of a flat netlist change if some of its bits get a fixed value?

Every bit gets a number. Two bits with one number have the same value in every cycle, as long as
the registers hold the same: a cell gets its number from what it does and from the numbers of its
inputs. Registers, inputs and bits without a driver stand for themselves.

``Numbering.change`` fixes some bits and works out only what follows from that, up to the next
registers. So a question costs as much as the logic behind the bits, and not as much as the
design. Three parts of the gate ask such questions:

- metamutant.py: with the select of one mutant at 1, does anything differ, and is it the same as
  with the select of another mutant?
- dataflow.py: with a register at 0, does another one keep its value, whatever the inputs do?
- metamutant.py again: which registers can an assertion see at all?

Nothing here is a proof that two circuits differ. Two numbers can differ although the values are
always the same. The other direction is exact.
"""

from __future__ import annotations

import hashlib
import heapq
from collections import defaultdict
from collections.abc import Hashable, Iterable, Iterator
from functools import cached_property

Bit = int | str
_BITWISE = {"$and": "and", "$or": "or", "$xor": "xor", "$xnor": "xnor", "$_AND_": "and",
            "$_OR_": "or", "$_XOR_": "xor"}  # fmt: skip
_CONSTANT = ("0", "1", "x", "z")
_EQUAL = ("$eq", "$eqx", "$ne", "$nex")
REGISTERS = (
    "$ff", "$dff", "$dffe", "$sdff", "$sdffe", "$sdffce", "$adff", "$adffe", "$aldff", "$aldffe",
    "$dffsr", "$dffsre", "$dlatch", "$adlatch", "$dlatchsr", "$sr", "$_FF_", "$_DFF_P_",
    "$_DFF_N_",
)  # fmt: skip
MEMORIES = ("$mem", "$mem_v2")
# Cells that only say something about the design, and drive nothing.
MARKS = ("$scopeinfo", "$assert", "$assume", "$cover", "$check", "$print", "$live", "$fair")


class Loop(Exception):
    """With these bits fixed, some logic depends on itself without a register in between."""


MOST_VISITS = 200  # of one cell in one change. Only a loop needs more.


class Numbering:
    """The numbers of one flat module, with some bits at a fixed value from the start."""

    def __init__(self, module: dict, fixed: dict[int, str] | None = None):
        self.module = module
        self.cells: dict[str, dict] = module["cells"]
        self.driver: dict[int, str] = {}
        self.readers: dict[int, set[str]] = defaultdict(set)
        # {bit: {(cell, position)}} for the cells in which bit k of the inputs is only in bit k of
        # the output. A wide multiplexer then costs one bit if one bit changes.
        self._slices: dict[int, set[tuple[str, int]]] = defaultdict(set)
        self.states: list[str] = []
        logic: list[str] = []
        for name, cell in self.cells.items():
            for pin, bits in cell["connections"].items():
                if cell["port_directions"][pin] == "output":
                    self.driver.update((b, name) for b in bits if isinstance(b, int))
                    continue
                sliced = self._is_sliced(cell, pin)
                for k, bit in enumerate(bits):
                    if isinstance(bit, int):
                        self.readers[bit].add(name)
                        if sliced:
                            self._slices[bit].add((name, k))
            if cell["type"] in REGISTERS:
                self.states.append(name)
            elif cell["type"] not in MARKS:
                logic.append(name)
        self.outputs = {
            name: port["bits"] for name, port in module["ports"].items()
            if port["direction"] != "input"
        }  # fmt: skip
        self._table: dict[Hashable, int] = {}  # what the module itself has
        self._new: dict[Hashable, int] = {}  # what a change has added, see ``forget``
        self._settled = False
        self._inverted: dict[Bit, Bit] = {}
        self._new_inverted: dict[Bit, Bit] = {}
        self._place = {name: k for k, name in enumerate(self._ordered(logic))}
        self._names = {k: name for name, k in self._place.items()}
        self._fixed = dict(fixed or {})
        self.value: dict[int, Bit] = {b: v for b, v in self._fixed.items()}
        for name in self._place:
            self.value.update(
                (b, v) for b, v in self._cell(name, self.value) if b not in self._fixed
            )
        self._settled = True

    @staticmethod
    def _is_sliced(cell: dict, pin: str) -> bool:
        kind, pins = cell["type"], cell["connections"]
        if kind == "$mux":
            return pin != "S"
        same = len({len(pins[p]) for p in ("A", "B", "Y") if p in pins}) == 1
        return same and (kind in _BITWISE or kind == "$not")

    def _slice(self, name: str, k: int, changed: dict[int, Bit]) -> tuple[Bit, Bit]:
        """(bit, its number) of position k of a sliced cell."""
        cell = self.cells[name]
        kind, pins = cell["type"], cell["connections"]
        a = self.get(pins["A"][k], changed)
        if kind == "$not":
            return pins["Y"][k], self._not(a)
        b = self.get(pins["B"][k], changed)
        if kind == "$mux":
            return pins["Y"][k], self._mux(a, b, self.get(pins["S"][0], changed))
        return pins["Y"][k], self._gate(_BITWISE[kind], a, b)

    def _ordered(self, logic: list[str]) -> list[str]:
        order: list[str] = []
        state: dict[str, bool] = {}
        wanted = set(logic)
        for root in logic:
            stack = [(root, False)]
            while stack:
                name, ready = stack.pop()
                if ready:
                    if not state[name]:
                        state[name] = True
                        order.append(name)
                    continue
                if name in state:
                    continue
                state[name] = False
                stack.append((name, True))
                for bit in self.inputs(name):
                    before = self.driver.get(bit)
                    if before in wanted and before not in state:
                        stack.append((before, False))
        return order

    def inputs(self, name: str) -> Iterator[int]:
        cell = self.cells[name]
        for pin, bits in cell["connections"].items():
            if cell["port_directions"][pin] == "input":
                yield from (b for b in bits if isinstance(b, int))

    def get(self, bit: Bit, changed: dict[int, Bit] | None = None) -> Bit:
        """The number of a bit, or "0", "1" or "x"."""
        if not isinstance(bit, int):
            return bit
        if changed is not None and bit in changed:
            return changed[bit]
        return self.value.get(bit, -bit)  # a bit that stands for itself

    def _number(self, key: Hashable) -> int:
        found = self._table.get(key) or self._new.get(key)
        if found is None:
            found = len(self._table) + len(self._new) + 1
            (self._new if self._settled else self._table)[key] = found
        return found

    # ------------------------------------------------------------------- One cell

    def _cell(self, name: str, changed: dict[int, Bit]) -> list[tuple[int, Bit]]:
        cell = self.cells[name]
        kind, pins, given = cell["type"], cell["connections"], cell["parameters"]
        base = None if changed is self.value else changed

        def read(pin: str) -> list[Bit]:
            return [self.get(b, base) for b in pins[pin]]

        def wide(pin: str, size: int) -> list[Bit]:
            bits = read(pin)
            signed = int(str(given.get(f"{pin}_SIGNED", "0")), 2) if f"{pin}_SIGNED" in given else 0
            both = "B" not in pins or int(str(given.get("B_SIGNED", "0")), 2)
            both = both and int(str(given.get("A_SIGNED", "0")), 2)
            fill = bits[-1] if signed and both and bits else "0"
            return [*bits, *[fill] * (size - len(bits))][:size]

        out = pins.get("Y")
        if out is None:
            return self._memory(name, cell, base)
        size = len(out)
        if kind in _BITWISE:
            a, b = wide("A", size), wide("B", size)
            found = [self._gate(_BITWISE[kind], x, y) for x, y in zip(a, b, strict=True)]
        elif kind in ("$not", "$_NOT_"):
            found = [self._not(x) for x in wide("A", size)]
        elif kind in ("$pos", "$buf", "$_BUF_"):
            found = wide("A", size)
        elif kind in ("$mux", "$_MUX_"):
            select = read("S")[0]
            found = [self._mux(a, b, select) for a, b in zip(read("A"), read("B"), strict=True)]
        elif kind == "$pmux":
            found = self._pmux(read("A"), read("B"), read("S"))
        elif kind in ("$logic_not", "$reduce_bool", "$reduce_or"):
            any_ = self._any(read("A"))
            found = [self._not(any_) if kind == "$logic_not" else any_]
        elif kind in ("$logic_and", "$logic_or"):
            word = "and" if kind == "$logic_and" else "or"
            found = [self._gate(word, self._any(read("A")), self._any(read("B")))]
        elif kind == "$reduce_and":
            found = [self._not(self._any([self._not(x) for x in read("A")]))]
        elif kind in _EQUAL:
            width = max(len(pins["A"]), len(pins["B"]))
            differ = [self._gate("xor", x, y) for x, y in
                      zip(wide("A", width), wide("B", width), strict=True)]  # fmt: skip
            any_ = self._any(differ)
            found = [any_ if kind.startswith("$ne") else self._not(any_)]
        else:
            key = (kind, tuple(sorted((k, str(v)) for k, v in given.items())),
                   tuple((p, tuple(read(p))) for p in sorted(pins)
                         if cell["port_directions"][p] == "input"))  # fmt: skip
            if kind.startswith("$any") or kind == "$initstate" or "Y" not in pins:
                key = ("free", name)
            found = [self._number((key, k)) for k in range(size)]
        found = [*found, *["0"] * (size - len(found))]
        return [(b, v) for b, v in zip(out, found, strict=True) if isinstance(b, int)]

    def _memory(self, name: str, cell: dict, base: dict | None) -> list[tuple[int, Bit]]:
        """What a port reads at once depends on the content and on the address."""
        pins, given = cell["connections"], cell["parameters"]
        if cell["type"] not in MEMORIES or "RD_DATA" not in pins:
            return []
        ports = int(given["RD_PORTS"], 2)
        clocked = given["RD_CLK_ENABLE"]
        width, wide = int(given["WIDTH"], 2), int(given["ABITS"], 2)
        found = []
        for port in range(ports):
            if clocked[-1 - port] == "1":
                continue  # its output is a register
            address = tuple(self.get(b, base) for b in pins["RD_ADDR"][port * wide :][:wide])
            for k in range(width):
                bit = pins["RD_DATA"][port * width + k]
                if isinstance(bit, int):
                    found.append((bit, self._number(("read", name, k, address))))
        return found

    def _not(self, a: Bit) -> Bit:
        if a in ("0", "1"):
            return "1" if a == "0" else "0"
        if a in ("x", "z"):
            return "x"
        inner = self._inverted.get(a) or self._new_inverted.get(a)
        if inner is not None:
            return inner
        made = self._number(("not", a))
        (self._new_inverted if self._settled else self._inverted)[made] = a
        return made

    def _gate(self, kind: str, a: Bit, b: Bit) -> Bit:
        if kind == "xnor":
            return self._not(self._gate("xor", a, b))
        if a == b and a not in ("x", "z"):
            return "0" if kind == "xor" else a
        pair = {a, b}
        opposite = pair.isdisjoint(("x", "z")) and a == self._not(b)
        if kind == "and":
            if "0" in pair or opposite:
                return "0"
            if "1" in pair:
                return b if a == "1" else a
        elif kind == "or":
            if "1" in pair or opposite:
                return "1"
            if "0" in pair:
                return b if a == "0" else a
        else:
            if "0" in pair:
                return b if a == "0" else a
            if "1" in pair:
                return self._not(b if a == "1" else a)
        return self._number((kind, *sorted((a, b), key=str)))

    def _any(self, bits: Iterable[Bit]) -> Bit:
        left = {b for b in bits if b != "0"}
        if "1" in left:
            return "1"
        if not left:
            return "0"
        if len(left) == 1:
            return next(iter(left))
        return self._number(("any", tuple(sorted(left, key=str))))

    def _mux(self, a: Bit, b: Bit, select: Bit) -> Bit:
        if select in ("0", "1"):
            return b if select == "1" else a
        if a == b:
            return a
        if (a, b) == ("0", "1"):
            return select
        if (a, b) == ("1", "0"):
            return self._not(select)
        if a == "0":
            return self._gate("and", select, b)
        if b == "1":
            return self._gate("or", select, a)
        return self._number(("mux", a, b, select))

    def _pmux(self, a: list[Bit], b: list[Bit], select: list[Bit]) -> list[Bit]:
        size = len(a)
        some = [(s, b[k * size :][:size]) for k, s in enumerate(select) if s != "0"]
        if not some:
            return a
        if len(some) == 1:
            return [self._mux(x, y, some[0][0]) for x, y in zip(a, some[0][1], strict=True)]
        found = []
        for k in range(size):
            arms = tuple((s, word[k]) for s, word in some)
            values = {v for _, v in arms}
            if len(values) == 1 and a[k] in values:
                found.append(a[k])
            else:
                found.append(self._number(("pmux", a[k], arms)))
        return found

    # ----------------------------------------------------------------- What follows

    def change(self, fixed: dict[int, str]) -> dict[int, Bit]:
        """{bit: its new number} of every bit that gets another one. ``fixed`` can hold registers
        and inputs, and what is behind the next register does not change."""
        changed: dict[int, Bit] = {}
        queue: list[int] = []
        waiting: dict[int, set[int] | None] = {}  # {cell: positions, or None for all of it}

        def touch(bit: int) -> None:
            sliced = self._slices.get(bit, ())
            for reader, k in sliced:
                place = self._place[reader]
                if place not in waiting:
                    waiting[place] = {k}
                    heapq.heappush(queue, place)
                elif (some := waiting[place]) is not None:
                    some.add(k)
            only = {reader for reader, _ in sliced}
            for reader in self.readers.get(bit, ()):
                place = self._place.get(reader)
                if place is None or (reader in only and self._selects(reader) != bit):
                    continue
                if place not in waiting:
                    heapq.heappush(queue, place)
                waiting[place] = None

        for bit, value in fixed.items():
            if self.get(bit) != value:
                changed[bit] = value
                touch(bit)
        visits: dict[int, int] = defaultdict(int)
        while queue:
            place = heapq.heappop(queue)
            visits[place] += 1
            if visits[place] > MOST_VISITS and self.knots:
                raise Loop(self._names[place])
            some, name = waiting.pop(place), self._names[place]
            made = (
                self._cell(name, changed)
                if some is None
                else [self._slice(name, k, changed) for k in sorted(some)]
            )
            for bit, number in made:
                if not isinstance(bit, int) or bit in fixed or bit in self._fixed:
                    continue
                if self.get(bit, changed) != number:
                    if self.get(bit) == number:
                        changed.pop(bit, None)
                    else:
                        changed[bit] = number
                    touch(bit)
        return changed

    def _selects(self, name: str) -> Bit | None:
        """The select of a multiplexer, which is in every bit of its output."""
        pins = self.cells[name]["connections"]
        return pins["S"][0] if "S" in pins else None

    # ------------------------------------------------------------------------- Loops

    def _behind(self, bit: int, changed: dict[int, Bit] | None) -> list[int]:
        """The bits that this one depends on within the cycle. With ``changed``, an input that a
        constant select switches off is none of them."""
        name = self.driver.get(bit)
        if (
            name is None
            or name not in self._place
            or (changed is not None and not isinstance(self.get(bit, changed), int))
        ):
            return []
        cell = self.cells[name]
        pins = cell["connections"]
        if cell["type"] in MEMORIES:
            found = list(pins["RD_ADDR"])
        elif cell["type"] == "$mux":
            k, select = pins["Y"].index(bit), pins["S"][0]
            shown = None if changed is None else self.get(select, changed)
            found = [select] if shown not in ("0", "1") else []
            found += [pins["A"][k]] if shown != "1" else []
            found += [pins["B"][k]] if shown != "0" else []
        elif self._is_sliced(cell, "A"):
            k = pins["Y"].index(bit)
            found = [pins[p][k] for p in ("A", "B") if p in pins]
        else:
            found = list(self.inputs(name))
        return [b for b in found if isinstance(b, int)]

    @cached_property
    def knots(self) -> frozenset[int]:
        """The bits that are on a loop if every select could be on at once. Only these can be on a
        loop for some values of the selects."""
        order: dict[int, int] = {}
        low: dict[int, int] = {}
        path: list[int] = []
        inside: set[int] = set()
        found: set[int] = set()
        for root in self.driver:
            if root in order:
                continue
            stack = [(root, iter(self._behind(root, None)))]
            order[root] = low[root] = len(order)
            path.append(root)
            inside.add(root)
            while stack:
                bit, rest = stack[-1]
                following = next(rest, None)
                if following is None:
                    stack.pop()
                    if stack:
                        low[stack[-1][0]] = min(low[stack[-1][0]], low[bit])
                    if low[bit] == order[bit]:
                        part = []
                        while not part or part[-1] != bit:
                            part.append(path.pop())
                            inside.discard(part[-1])
                        if len(part) > 1 or bit in self._behind(bit, None):
                            found.update(part)
                elif following not in order:
                    order[following] = low[following] = len(order)
                    path.append(following)
                    inside.add(following)
                    stack.append((following, iter(self._behind(following, None))))
                elif following in inside:
                    low[bit] = min(low[bit], order[following])
        return frozenset(found)

    def has_loop(self, changed: dict[int, Bit]) -> bool:
        """Does some bit depend on itself, with these values?"""
        state: dict[int, bool] = {}
        for root in self.knots:
            stack = [] if root in state else [(root, False)]
            while stack:
                bit, done = stack.pop()
                if done:
                    state[bit] = True
                elif state.get(bit) is False:
                    return True
                elif bit not in state:
                    state[bit] = False
                    stack.append((bit, True))
                    for before in self._behind(bit, changed):
                        if before in self.knots and state.get(before) is not True:
                            if state.get(before) is False:
                                return True
                            stack.append((before, False))
        return False

    def ends(self, changed: dict[int, Bit]) -> dict[tuple[str, str], tuple[Bit, ...]]:
        """What the changes do where a cycle ends: at the pins of the registers and memories, and at
        the outputs. An empty answer means that the circuit is the same."""
        found: dict[tuple[str, str], tuple[Bit, ...]] = {}
        touched = {r for bit in changed for r in self.readers.get(bit, ())}
        for name in touched:
            cell = self.cells[name]
            if cell["type"] in REGISTERS or cell["type"] in MEMORIES:
                for pin, bits in cell["connections"].items():
                    if cell["port_directions"][pin] == "input" and not (
                        changed.keys().isdisjoint(b for b in bits if isinstance(b, int))
                    ):
                        found[name, pin] = tuple(self.get(b, changed) for b in bits)
        for name, bits in self.outputs.items():
            if not changed.keys().isdisjoint(b for b in bits if isinstance(b, int)):
                found["", name] = tuple(self.get(b, changed) for b in bits)
        return found

    def digest(self, changed: dict[int, Bit]) -> str:
        """A hash of ``ends``, or "" if nothing changes. Equal hashes mean equal circuits, also if
        another process with the same module made one of them."""
        ends = self.ends(changed)
        if not ends:
            return ""
        terms = {number: key for key, number in self._new.items()}
        known: dict[Bit, str] = {}

        def inner(key: Hashable) -> list[Bit]:
            found, waiting = [], [key]
            while waiting:
                part = waiting.pop()
                if isinstance(part, tuple):
                    waiting.extend(part)
                elif isinstance(part, int) and part in terms and part not in known:
                    found.append(part)
            return found

        def shown(part: Hashable) -> str:
            if isinstance(part, tuple):
                words = [shown(p) for p in part]
                if part and part[0] in ("and", "or", "xor"):
                    words = [words[0], *sorted(words[1:])]
                elif part and part[0] == "any":
                    words = [words[0], *sorted(shown(p) for p in part[1])]
                return f"({' '.join(words)})"
            return known.get(part, f"{type(part).__name__[0]}{part}")

        def settle(number: Bit) -> None:
            stack = [number]
            while stack:
                if stack[-1] in known:
                    stack.pop()
                elif before := inner(terms[stack[-1]]):
                    stack += before
                else:
                    text = shown(terms[stack[-1]])
                    code = hashlib.blake2b(text.encode(), digest_size=16).hexdigest()
                    known[stack.pop()] = f"h{code}"

        for bits in ends.values():
            for bit in bits:
                if bit in terms and bit not in known:
                    settle(bit)
        lines = sorted(f"{k} {[known.get(b, b) for b in bits]}" for k, bits in ends.items())
        return hashlib.blake2b("\n".join(lines).encode(), digest_size=20).hexdigest()

    def forget(self) -> None:
        """Drop the numbers that changes have added. What ``change`` returned before is void."""
        self._new.clear()
        self._new_inverted.clear()

    def behind(self, bits: Iterable[int]) -> set[int]:
        """Every bit that these can depend on, also through registers and memories."""
        found = {b for b in bits if isinstance(b, int)}
        waiting = list(found)
        while waiting:
            name = self.driver.get(waiting.pop())
            if name is None:
                continue
            for bit in self.inputs(name):
                if bit not in found:
                    found.add(bit)
                    waiting.append(bit)
        return found
