"""And-inverter graphs in the binary AIGER format: read, simulate, and prove pairs of signals equal.

Yosys writes the graph and ABC reduces it. What is in between is done here, because the question
"which of these many signals are the same" is asked for all of them at once, and not one by one.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .tools import ToolError, run

TRUE, FALSE = 1, 0
PATTERNS = 256  # that are simulated side by side
CYCLES = 40


@dataclass(frozen=True)
class Graph:
    """Literals as in AIGER: 2 * variable, plus 1 for the inverse. The variables are the inputs,
    then the latches, then the AND gates."""

    inputs: int
    latches: tuple[tuple[int, int], ...]  # (next value, start value: 0, 1, or its own literal)
    ands: tuple[tuple[int, int], ...]
    outputs: tuple[int, ...]
    names: dict[str, int]  # {"i3 name" without the number: literal} of inputs and outputs


def read(path: Path) -> Graph:
    data = path.read_bytes()
    end = data.index(b"\n")
    head = data[:end].split()
    if head[0] != b"aig" or any(int(n) for n in head[6:]):
        raise ToolError(f"{path.name} is not a plain binary AIGER file")
    _, inputs, latches, outputs, ands = map(int, head[1:6])
    at = end + 1

    def line() -> bytes:
        nonlocal at
        stop = data.index(b"\n", at)
        found, at = data[at:stop], stop + 1
        return found

    def number() -> int:
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value

    states = []
    for _ in range(latches):
        words = [int(w) for w in line().split()]
        states.append((words[0], words[1] if len(words) > 1 else 0))
    found = [int(line()) for _ in range(outputs)]
    gates = []
    for k in range(ands):
        left = 2 * (inputs + latches + k + 1) - number()
        gates.append((left, left - number()))
    names = {}
    for entry in data[at:].split(b"\n"):
        if entry == b"c":
            break
        kind, _, name = entry.partition(b" ")
        if kind[:1] == b"i":
            names[name.decode()] = 2 * (int(kind[1:]) + 1)
        elif kind[:1] == b"o":
            names[name.decode()] = found[int(kind[1:])]
    return Graph(inputs, tuple(states), tuple(gates), tuple(found), names)


def write(graph: Graph, path: Path) -> None:
    def number(value: int) -> bytes:
        out = bytearray()
        while value > 127:
            out.append(value & 127 | 128)
            value >>= 7
        return bytes([*out, value])

    first = graph.inputs + len(graph.latches) + 1
    sizes = (first - 1 + len(graph.ands), graph.inputs, len(graph.latches), len(graph.outputs),
             len(graph.ands))  # fmt: skip
    text = [f"aig {' '.join(map(str, sizes))}\n"]
    text += [f"{following} {start}\n" if start else f"{following}\n"
             for following, start in graph.latches]  # fmt: skip
    text += [f"{literal}\n" for literal in graph.outputs]
    gates = b"".join(
        number(2 * (first + k) - left) + number(left - right)
        for k, (left, right) in enumerate(graph.ands)
    )
    path.write_bytes("".join(text).encode() + gates)


def after_reset(graph: Graph, resets: dict[str, int]) -> tuple[Graph, int]:
    """(the same circuit from an arbitrary power-up state, a literal that is 1 after cycle 0).

    ``resets`` is {input: its active value}. Each reset is active in the first cycle, and free
    later. A register without a start value gets one from an input of its own, so nothing that
    is proven rests on a value that a chip does not have when it is switched on.
    """
    many = len(graph.latches)
    inputs = graph.inputs + many
    started = 2 * (inputs + 1)
    gates: list[tuple[int, int]] = []

    def both(a: int, b: int) -> int:
        if a == FALSE or b == FALSE or a == b ^ 1:
            return FALSE
        if a in (TRUE, b):
            return b
        if b == TRUE:
            return a
        gates.append((max(a, b), min(a, b)))
        return 2 * (inputs + 1 + many + len(gates))

    moved = [FALSE]  # {old variable: new literal}
    active = {graph.names[name]: value for name, value in resets.items()}
    for k in range(graph.inputs):
        old = new = 2 * (k + 1)
        if old in active:
            new = both(started, old) if active[old] == 0 else both(started, old ^ 1) ^ 1
        moved.append(new)
    for k, (_, start) in enumerate(graph.latches):
        stored = 2 * (inputs + 2 + k)
        first = start if start in (FALSE, TRUE) else 2 * (graph.inputs + 1 + k)
        moved.append(both(both(started, stored) ^ 1, both(started ^ 1, first) ^ 1) ^ 1)

    def new_one(literal: int) -> int:
        return moved[literal >> 1] ^ (literal & 1)

    for left, right in graph.ands:
        moved.append(both(new_one(left), new_one(right)))
    latches = [(TRUE, FALSE), *((new_one(n), FALSE) for n, _ in graph.latches)]
    names = {name: new_one(literal) for name, literal in graph.names.items()}
    outputs = tuple(map(new_one, graph.outputs))
    return Graph(inputs, tuple(latches), tuple(gates), outputs, names), started


def simulate(graph: Graph, literals: Iterable[int], seed: int = 28) -> dict[int, tuple[int, ...]]:
    """{literal: the values that it takes with random inputs}, without cycle 0. Two signals with
    different values are different. With equal ones they may be the same."""
    literals = sorted(set(literals))
    every, draw = (1 << PATTERNS) - 1, random.Random(seed)
    value = [0] * (2 * (graph.inputs + len(graph.latches) + len(graph.ands) + 1))
    value[TRUE] = every
    held = [draw.getrandbits(PATTERNS) for _ in range(graph.inputs)]
    state = [every if start == TRUE else 0 for _, start in graph.latches]
    still = draw.getrandbits(PATTERNS)  # patterns in which the inputs change seldom
    seen: dict[int, list[int]] = {literal: [] for literal in literals}
    first = 2 * (graph.inputs + 1)
    gates = first + 2 * len(graph.latches)
    for cycle in range(CYCLES):
        for k in range(graph.inputs):
            moves = draw.getrandbits(PATTERNS) & draw.getrandbits(PATTERNS) | ~still
            held[k] ^= draw.getrandbits(PATTERNS) & moves & every
            value[2 * k + 2], value[2 * k + 3] = held[k], held[k] ^ every
        for k, word in enumerate(state):
            value[first + 2 * k], value[first + 2 * k + 1] = word, word ^ every
        at = gates
        for left, right in graph.ands:
            word = value[left] & value[right]
            value[at], value[at + 1] = word, word ^ every
            at += 2
        if cycle:
            for literal in literals:
                seen[literal].append(value[literal])
        state = [value[following] for following, _ in graph.latches]
    return {literal: tuple(words) for literal, words in seen.items()}


def inverse(values: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(word ^ ((1 << PATTERNS) - 1) for word in values)


def equal(
    graph: Graph, started: int, pairs: list[tuple[int, int]], folder: Path, conflicts: int,
    timeout: float,
) -> list[bool]:  # fmt: skip
    """Which of these pairs of literals are proven to be the same in every cycle after the first.

    ABC finds the signals of the graph that correspond to each other by induction (``&scorr``).
    ``conflicts`` limits each of its questions, so the answer does not depend on the machine.
    """
    if not pairs:
        return []
    gates = list(graph.ands)
    first = graph.inputs + len(graph.latches) + 1

    def both(a: int, b: int) -> int:
        gates.append((max(a, b), min(a, b)))
        return 2 * (first + len(gates) - 1)

    outputs = []
    for a, b in pairs:
        if a == b:
            outputs.append(FALSE)
            continue
        same = both(both(a, b ^ 1) ^ 1, both(a ^ 1, b) ^ 1)
        outputs.append(both(started, same ^ 1))
    asked = Graph(graph.inputs, graph.latches, tuple(gates), tuple(outputs), {})
    write(asked, folder / "pairs.aig")
    (folder / "reduced.aig").unlink(missing_ok=True)
    steps = f"&read pairs.aig; &scorr -C {conflicts}; &write reduced.aig"
    code, said = run(["yosys-abc", "-c", steps], folder, timeout)
    if code or not (folder / "reduced.aig").is_file():
        raise ToolError(f"ABC gave no answer: {said.strip()[-300:]}")
    return [literal == FALSE for literal in read(folder / "reduced.aig").outputs]
