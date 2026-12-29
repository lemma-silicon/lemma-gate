"""Sequences of IEEE 1800 as finite automata, and the monitors that run them in a netlist.

yosys-slang reads no sequence. This module reads one, builds a nondeterministic automaton for it,
and writes the registers that run the automaton next to the design:

    delays           a ##2 b      a ##[1:3] b      a ##[1:$] b
    repetition       a [*3]       a [*1:4]         a [*1:$]         (a ##1 b) [*2]
    combinations     e throughout s                s intersect t

on both sides of ``|->`` and ``|=>``. An edge of the automaton is ``(guard, target)``: in this cycle
all expressions of the guard are true, and the target is active in the next cycle. The target
``ACCEPT`` says that the sequence matches in this cycle.

The two sides of an implication ask different questions, so they are run in different ways.

**Left side.** Every match counts, whichever attempt it belongs to. So one bit for each state is
enough, and attempts that overlap share it. This is also exact for ``##[1:$]``.

**Right side.** Each attempt needs a match of its own. An attempt fails in the first cycle in which
no state of it is left and it has not matched. So the states of two attempts must not be mixed:

- if the sequence has a longest match, there is a bit for each state and each age of an attempt. One
  attempt starts in a cycle, so an age belongs to one attempt (``_by_age``);
- if it has none, as in ``b [*1:$] ##1 c``, attempts are told apart by the set of states that they
  are in. Two attempts in the same set have the same future (``_by_set``).

``##[1:$] c`` alone can never fail on the right side: IEEE 1800 reads a sequence in an assertion as
weak, so an attempt may wait for ever. A property that no trace can violate is refused with the
strong form to write in its place, see liveness.py.

What a sequence means here is compared in tests/test_sva_nfa.py with Verilator, with expansions into
sequences without a range, and with a second reading of the standard that keeps every attempt apart.

``shape`` and ``shape_of_tree`` give the same description of a sequence from the text and from the
syntax tree of slang. formal.py stops if the two differ, so a mistake of the reader here cannot
change what is proven.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from itertools import product

from .lexer import CLOSERS, OPENERS, Token, match_forward

MAX_DELAY = 16  # cycles, in one ##k, ##[m:n], [*k] or [*m:n]
MAX_LENGTH = 32  # cycles, in the longest match of one side
MAX_BITS = 512  # registers of one property
MAX_CHOICES = 8  # different guards that leave one set of states, see ``_by_set``
ACCEPT = -1
TEMPORAL = ("##", "[*", "throughout", "intersect")

Fail = Callable[[Token, str], Exception]
Boolean = Callable[[list[Token]], str]
Guard = frozenset[str]
Edge = tuple[Guard, int]
ALWAYS: Guard = frozenset()


# ------------------------------------------------------------------------- What a sequence is


@dataclass(frozen=True)
class Is:
    """A boolean expression, true in one cycle."""

    text: str


@dataclass(frozen=True)
class Chain:
    """``(low, high, item)``: each item so many cycles after the end of the one before it. A high of
    None is ``$``."""

    parts: tuple[tuple[int, int | None, Sequence], ...]


@dataclass(frozen=True)
class Times:
    item: Sequence
    low: int
    high: int | None


@dataclass(frozen=True)
class Throughout:
    text: str
    item: Sequence


@dataclass(frozen=True)
class Both:
    """``intersect``: both match, from the same cycle to the same cycle."""

    left: Sequence
    right: Sequence


Sequence = Is | Chain | Times | Throughout | Both


def chain(parts: Iterable[tuple[int, int | None, Sequence]]) -> Sequence:
    """A chain in one form: ``##1 (##2 b ##1 c)`` is ``##3 b ##1 c``, and ``##0 b`` alone is b."""
    flat: list[tuple[int, int | None, Sequence]] = []
    for low, high, item in parts:
        if isinstance(item, Chain):
            (first, last, inner), *rest = item.parts
            both = None if high is None or last is None else high + last
            flat += [(low + first, both, inner), *rest]
        else:
            flat.append((low, high, item))
    return flat[0][2] if len(flat) == 1 and flat[0][:2] == (0, 0) else Chain(tuple(flat))


def later(sequence: Sequence, cycles: int) -> Sequence:
    return chain([(cycles, cycles, sequence)])


def longest(sequence: Sequence) -> int | None:
    """The most cycles from the first to the last one of a match, or None if there is no limit."""
    if isinstance(sequence, Is):
        return 0
    if isinstance(sequence, Throughout):
        return longest(sequence.item)
    if isinstance(sequence, Both):
        known = [n for n in (longest(sequence.left), longest(sequence.right)) if n is not None]
        return min(known, default=None)
    if isinstance(sequence, Times):
        inner = longest(sequence.item)
        if inner is None or sequence.high is None:
            return None
        return sequence.high * (inner + 1) - 1
    total = 0
    for _, high, item in sequence.parts:
        inner = longest(item)
        if inner is None or high is None:
            return None
        total += high + inner
    return total


def shape(sequence: Sequence) -> str:
    """The structure without the expressions, for the comparison with the tree of slang."""

    def span(low: int, high: int | None) -> str:
        return f"{low}:{'$' if high is None else high}"

    if isinstance(sequence, Is):
        return "e"
    if isinstance(sequence, Times):
        if (sequence.low, sequence.high) == (1, 1):
            return shape(sequence.item)
        return f"{shape(sequence.item)}[*{span(sequence.low, sequence.high)}]"
    if isinstance(sequence, Throughout):
        return f"(e throughout {shape(sequence.item)})"
    if isinstance(sequence, Both):
        return f"({shape(sequence.left)} intersect {shape(sequence.right)})"
    return "(" + " ".join(f"##{span(a, b)} {shape(s)}" for a, b, s in sequence.parts) + ")"


# ------------------------------------------------------------------------- Reading the text


def read(tokens: list[Token], label: str, fail: Fail, boolean: Boolean) -> Sequence | None:
    """The sequence in these tokens, or None if there are none. ``boolean`` gives the text of an
    expression. Delays and counts are plain numbers here, see ``lowering.resolved``."""
    if not tokens:
        return None
    reader = _Reader(label, fail, boolean)
    found = reader.sequence(tokens)
    if (cycles := longest(found)) is not None and cycles > MAX_LENGTH:
        raise fail(tokens[0], f"'{label}' has a sequence of more than {MAX_LENGTH} cycles, which "
                              "the open-source engine cannot check")  # fmt: skip
    return found


@dataclass
class _Reader:
    label: str
    fail: Fail
    boolean: Boolean

    def sequence(self, tokens: list[Token]) -> Sequence:
        """Binds from weak to strong: intersect, throughout, ##, [*]. IEEE 1800 table 16-1."""
        if not any(t.text in TEMPORAL for t in tokens):
            return Is(self.boolean(tokens))
        places = _outside(tokens, "intersect")
        if places:
            sides = [tokens[a:b] for a, b in zip([0, *(p + 1 for p in places)],
                                                 [*places, len(tokens)], strict=True)]  # fmt: skip
            found = self._operand(sides[0], tokens[places[0]])
            for place, side in zip(places, sides[1:], strict=True):
                found = Both(found, self._operand(side, tokens[place]))
            return found
        if places := _outside(tokens, "throughout"):
            left, right = tokens[: places[0]], tokens[places[0] + 1 :]
            if not left or any(t.text in TEMPORAL for t in left):
                raise self.fail(tokens[places[0]], f"'{self.label}' needs an expression, and no "
                                                   "sequence, before 'throughout'")  # fmt: skip
            item = self._operand(right, tokens[places[0]])
            return Throughout(self.boolean(left), item)
        if places := _outside(tokens, "##"):
            return self._chain(tokens, places)
        return self._times(tokens)

    def _operand(self, tokens: list[Token], after: Token) -> Sequence:
        if not tokens:
            raise self.fail(after, f"'{self.label}' has nothing on one side of '{after.text}'")
        return self.sequence(tokens)

    def _chain(self, tokens: list[Token], places: list[int]) -> Sequence:
        parts: list[tuple[int, int | None, Sequence]] = []
        if places[0]:
            parts.append((0, 0, self.sequence(tokens[: places[0]])))
        for place, end in zip(places, [*places[1:], len(tokens)], strict=True):
            low, high, start = self._delay(tokens, place)
            if start >= end:
                raise self.fail(tokens[place], f"'{self.label}' has a delay with no expression "
                                               "after it")  # fmt: skip
            parts.append((low, high, self.sequence(tokens[start:end])))
        return chain(parts)

    def _delay(self, tokens: list[Token], at: int) -> tuple[int, int | None, int]:
        """(low, high, index after the delay) for the "##" at ``at``."""
        following = tokens[at + 1] if at + 1 < len(tokens) else tokens[at]
        if following.text.isdigit():
            low = high = int(following.text)
            return self._bounds(tokens[at], low, high, "delay"), high, at + 2
        if following.text == "[":
            close = match_forward(tokens, at + 1)
            words = [t.text for t in tokens[at + 2 : close]]
            low, last = self._span(tokens[at], words, "delay")
            return low, last, close + 1
        raise self.fail(tokens[at], f"'{self.label}' has a '##' delay that is not a plain number "
                                    "or a range of numbers, which the open-source engine cannot "
                                    "check")  # fmt: skip

    def _times(self, tokens: list[Token]) -> Sequence:
        counts = _outside(tokens, "[*")
        if not counts:
            if tokens[0].text != "(" or match_forward(tokens, 0) != len(tokens) - 1:
                raise self.fail(
                    tokens[0],
                    f"'{self.label}' has a sequence inside an expression, "
                    "which the open-source engine cannot check",
                )
            return self.sequence(tokens[1:-1])
        at = counts[0]
        close = match_forward(tokens, at)
        if len(counts) > 1 or close != len(tokens) - 1 or at == 0:
            raise self.fail(tokens[at], f"'{self.label}' has a repetition that the open-source "
                                        "engine cannot check; write an expression or a sequence "
                                        "in parentheses before it")  # fmt: skip
        words = [t.text for t in tokens[at + 1 : close]]
        if len(words) == 1 and words[0].isdigit():
            words = [words[0], ":", words[0]]
        low, high = self._span(tokens[at], words, "repetition")
        if low == 0:
            raise self.fail(
                tokens[at],
                f"'{self.label}' has a repetition of 0 times, which the "
                "open-source engine cannot check. It matches nothing at "
                "all; write the case without it as a second assertion",
            )
        return Times(self.sequence(tokens[:at]), low, high)

    def _span(self, at: Token, words: list[str], what: str) -> tuple[int, int | None]:
        if (
            len(words) != 3
            or words[1] != ":"
            or not words[0].isdigit()
            or not (words[2].isdigit() or words[2] == "$")
        ):
            raise self.fail(
                at,
                f"'{self.label}' has a {what} that is not a plain number or a range "
                "of numbers, which the open-source engine cannot check",
            )
        high = None if words[2] == "$" else int(words[2])
        return self._bounds(at, int(words[0]), high, what), high

    def _bounds(self, at: Token, low: int, high: int | None, what: str) -> int:
        if high is not None and low > high:
            raise self.fail(at, f"'{self.label}' has an empty range [{low}:{high}]")
        if max(low, high or 0) > MAX_DELAY:
            raise self.fail(at, f"'{self.label}' has a {what} of more than {MAX_DELAY} cycles, "
                                "which the open-source engine cannot check")  # fmt: skip
        return low


def _outside(tokens: list[Token], word: str) -> list[int]:
    """The places of a word that is inside no bracket."""
    found, depth = [], 0
    for k, token in enumerate(tokens):
        if depth == 0 and token.text == word:
            found.append(k)
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
    return found


# ------------------------------------------------------------------------- The tree of slang


class Unread(ValueError):
    """The tree has a node that no text accepted here gives."""


def shape_of_tree(node: dict) -> str:
    """``shape`` of a sequence in the output of ``slang --ast-json``."""
    return shape(_from_tree(node))


def shape_of_property(node: dict) -> str:
    """The same of a whole property, as ``lowering.Written.shape`` has it, or "?" if the tree holds
    something that the lowering refuses."""
    try:
        return _property(node["propertySpec"])
    except Unread:
        return "?"


_LINKS = {"OverlappedImplication": "|->", "NonOverlappedImplication": "|=>"}


def _property(node: dict) -> str:
    kind = node["kind"]
    if kind in ("Clocking", "DisableIff"):
        return _property(node["expr"])
    named = kind == "Simple" and node["expr"]["kind"] == "AssertionInstance"
    if named and "repetition" not in node:
        return _property(node["expr"]["body"])
    if kind == "Binary" and node["op"] in _LINKS:
        return f"{shape_of_tree(node['left'])} {_LINKS[node['op']]} {_property(node['right'])}"
    if kind == "Unary" and node["op"] == "SEventually" and "range" not in node:
        if shape_of_tree(node["expr"]) != "e":
            raise Unread("a sequence after s_eventually")
        return "s_eventually"
    return shape_of_tree(node)


def _from_tree(node: dict) -> Sequence:
    kind = node["kind"]
    if kind == "SequenceConcat":
        return chain([(e["min"], _end(e["max"]), _from_tree(e["sequence"]))
                      for e in node["elements"]])  # fmt: skip
    if kind in ("Simple", "SequenceWithMatch"):
        inner = node["expr"]
        if kind == "SequenceWithMatch":
            found = _from_tree(inner)
        else:
            named = inner["kind"] == "AssertionInstance"
            found = _from_tree(inner["body"]) if named else Is("")
        if (times := node.get("repetition")) is None:
            return found
        if times["kind"] != "Consecutive":
            raise Unread(times["kind"])
        return Times(found, times["min"], _end(times["max"]))
    if kind == "Binary" and node["op"] == "Throughout":
        return Throughout("", _from_tree(node["right"]))
    if kind == "Binary" and node["op"] == "Intersect":
        return Both(_from_tree(node["left"]), _from_tree(node["right"]))
    raise Unread(f"{kind} {node.get('op', '')}".strip())


def _end(value: object) -> int | None:
    return None if value == "$" else int(str(value))


# ------------------------------------------------------------------------- The automaton


@dataclass
class Automaton:
    """``edges[k]`` leave state k. State 0 is where an attempt starts."""

    edges: list[list[Edge]] = field(default_factory=list)

    @property
    def cyclic(self) -> bool:
        """Can an attempt stay for ever? After ``_tidy`` every state is reached from state 0."""
        done: set[int] = set()

        def loops(state: int, path: frozenset[int]) -> bool:
            if state in path:
                return True
            if state == ACCEPT or state in done:
                return False
            found = any(loops(t, path | {state}) for _, t in self.edges[state])
            done.add(state)
            return found

        return loops(0, frozenset())


def automaton(sequence: Sequence) -> Automaton:
    build = _Builder()
    start = build.edges_of(sequence, [(ALWAYS, ACCEPT)])
    build.states.append(start)
    return _tidy(build.states, len(build.states) - 1)


class _Builder:
    """Each part is built from what follows on it, so the last one comes first.

    ``follow`` are the edges that go on in the same cycle in which a part ends. An expression that
    ends a part and one that begins the next in the same cycle (``##0``) then share an edge.
    """

    def __init__(self) -> None:
        self.states: list[list[Edge]] = []

    def _state(self, edges: list[Edge]) -> int:
        self.states.append(edges)
        return len(self.states) - 1

    def edges_of(self, sequence: Sequence, follow: list[Edge]) -> list[Edge]:
        """The edges of the first cycle of a sequence."""
        if isinstance(sequence, Is):
            return [(guard | {sequence.text}, target) for guard, target in follow]
        if isinstance(sequence, Chain):
            for low, high, item in reversed(sequence.parts):
                follow = self._after(low, high, self.edges_of(item, follow))
            return follow
        if isinstance(sequence, Times):
            return self._repeated(sequence, follow)
        if isinstance(sequence, Throughout):
            known = len(self.states)
            edges = self.edges_of(sequence.item, follow)
            also = {sequence.text}
            for own in self.states[known:]:
                own[:] = [(guard | also, target) for guard, target in own]
            return [(guard | also, target) for guard, target in edges]
        return self._both(sequence, follow)

    def _after(self, low: int, high: int | None, edges: list[Edge]) -> list[Edge]:
        """Wait ``low`` to ``high`` cycles, then go on with ``edges``."""
        if high == 0:
            return edges
        count = max(low, 1) if high is None else high
        following = self._state(list(edges))
        if high is None:
            self.states[following].append((ALWAYS, following))
        for waited in range(count - 1, -1, -1):
            found = [*(edges if waited >= low else []), (ALWAYS, following)]
            if waited:
                following = self._state(found)
        return found

    def _repeated(self, sequence: Times, follow: list[Edge]) -> list[Edge]:
        low, high = sequence.low, sequence.high
        if high is None:
            again = self._state([])
            edges = self.edges_of(sequence.item, [*follow, (ALWAYS, again)])
            self.states[again] = list(edges)
            count = max(low, 1)
        else:
            edges, count = self.edges_of(sequence.item, follow), high
        for done in range(count - 1, 0, -1):
            leave = follow if done >= low else []
            following = [*leave, (ALWAYS, self._state(list(edges)))]
            edges = self.edges_of(sequence.item, following)
        return edges

    def _both(self, sequence: Both, follow: list[Edge]) -> list[Edge]:
        """The product of both. A pair can end only if both sides end."""
        sides = [automaton(sequence.left), automaton(sequence.right)]
        made: dict[tuple[int, int], int] = {}
        waiting: list[tuple[int, int]] = []

        def of(pair: tuple[int, int]) -> list[Edge]:
            found: list[Edge] = []
            every = product(sides[0].edges[pair[0]], sides[1].edges[pair[1]])
            for (one, left), (other, right) in every:
                if (left == ACCEPT) != (right == ACCEPT):
                    continue
                if left == ACCEPT:
                    found += [(one | other | guard, target) for guard, target in follow]
                    continue
                if (left, right) not in made:
                    made[left, right] = self._state([])
                    waiting.append((left, right))
                found.append((one | other, made[left, right]))
            return found

        first = of((0, 0))
        while waiting:
            pair = waiting.pop()
            self.states[made[pair]] = of(pair)
        return first


def _tidy(states: list[list[Edge]], start: int) -> Automaton:
    """The same automaton without what can never accept, without edges that another one covers, and
    with one state for each set of edges. State 0 is the start."""
    useful = {ACCEPT}
    while more := {k for k, own in enumerate(states)
                   if k not in useful and any(t in useful for _, t in own)}:  # fmt: skip
        useful |= more
    same = {k: k for k in range(len(states))} | {ACCEPT: ACCEPT}
    while True:
        rows = {}
        for k, own in enumerate(states):
            edges = {(g, same[t]) for g, t in own if t in useful}
            rows[k] = frozenset(
                (g, t) for g, t in edges if not any(o < g and u == t for o, u in edges)
            )  # fmt: skip
        first: dict[frozenset[Edge], int] = {}
        merged = {k: first.setdefault(rows[k], k) for k in rows if k in useful}
        merged |= {k: k for k in rows if k not in useful} | {ACCEPT: ACCEPT}
        if merged == same:
            break
        same = merged
    order = {same[start]: 0}
    waiting, edges = [same[start]], []
    while waiting:
        found = []
        for guard, target in sorted(rows[waiting.pop(0)], key=lambda e: (sorted(e[0]), e[1])):
            if target != ACCEPT and target not in order:
                order[target] = len(order)
                waiting.append(target)
            found.append((guard, ACCEPT if target == ACCEPT else order[target]))
        edges.append(found)
    return Automaton(edges)


# ------------------------------------------------------------------------- The monitors


@dataclass(frozen=True)
class Monitor:
    registers: str  # declaration and clocked update, or "" if nothing has to be remembered
    violated: str  # true in the first cycle in which an attempt has failed, "" if none ever can
    completed: str  # true in a cycle in which an attempt succeeds


class TooLarge(ValueError):
    """The monitor needs more registers than are sensible. The message says how many."""


class Registers:
    """One vector. Every bit takes its next value in each cycle, or 0 while disabled.

    ``ended`` is a signal that says at a clock edge that the bits of the last cycle do not count.
    """

    def __init__(self, name: str, ended: str = ""):
        self.name, self._ended = name, ended
        self._following: list[str] = []

    def new(self) -> int:
        self._following.append("1'b0")
        if len(self._following) > MAX_BITS:
            raise TooLarge(f"it needs more than {MAX_BITS} registers")
        return len(self._following) - 1

    def set(self, bit: int, following: str) -> None:
        self._following[bit] = following

    def read(self, bit: int) -> str:
        name = f"{self.name}[{bit}]"
        return f"({name} && !{self._ended})" if self._ended else name

    def add(self, following: str) -> str:
        bit = self.new()
        self.set(bit, following)
        return self.read(bit)

    def render(self, clock: str, disable: str) -> str:
        if not self._following:
            return ""
        bits = ", ".join(reversed(self._following))
        value = f"({disable}) ? '0 : {{{bits}}}" if disable else f"{{{bits}}}"
        return (f"logic [{len(self._following) - 1}:0] {self.name} = '0; "
                f"always @({clock}) {self.name} <= {value}; ")  # fmt: skip


def monitor(
    name: str, clock: str, disable: str, left: Sequence | None, right: Sequence, ended: str = "",
    by_set: bool = False,
) -> Monitor:  # fmt: skip
    """The registers and the verdict of ``left |-> right``. Without ``left``, an attempt starts in
    every cycle. ``ended`` is the signal of ``sequence.disabled_since``. ``by_set`` is for the test
    that compares both ways to run a right side."""
    registers = Registers(name, ended)
    trigger = matches(registers, left)
    machine = automaton(right)
    run = _by_set if by_set or machine.cyclic else _by_age
    violated, completed = run(registers, machine, trigger)
    return Monitor(registers.render(clock, disable), _any(violated), _any(completed))


def matches(registers: Registers, sequence: Sequence | None) -> str:
    """True in each cycle in which some attempt of the sequence matches."""
    if sequence is None:
        return "1'b1"
    machine = automaton(sequence)
    bits = {k: registers.new() for k in range(1, len(machine.edges))}
    active = {0: "1'b1", **{k: registers.read(bit) for k, bit in bits.items()}}
    into: dict[int, list[str]] = {}
    for state, edges in enumerate(machine.edges):
        for guard, target in edges:
            into.setdefault(target, []).append(_all([active[state], *_words(guard)]))
    if 0 in into:  # it is always active, so nothing has to remember that it is
        into.pop(0)
    for state, bit in bits.items():
        registers.set(bit, _any(into[state]))
    return _any(into.get(ACCEPT, []))


def _by_age(registers: Registers, machine: Automaton, trigger: str) -> tuple[list, list]:
    """One bit for each state and each age that an attempt can have."""
    violated, completed = [], []
    now = {0: trigger}
    while now:
        accepted, onward, certain = [], {}, set()
        for state, active in now.items():
            for guard, target in machine.edges[state]:
                if target == ACCEPT:
                    accepted.append(_all([active, *_words(guard)]))
                    continue
                onward.setdefault(target, []).append(_all([active, *_words(guard)]))
                if not guard:
                    certain.add(state)
        completed += accepted
        goes_on = [*accepted, *(_any(terms) for terms in onward.values())]
        if len(now) == 1:  # the state is active anyway, so only the guards of its edges decide
            edges = machine.edges[next(iter(now))]
            accepted = [_all(_words(guard)) for guard, target in edges if target == ACCEPT]
            goes_on = [_all(_words(guard)) for guard, _ in edges]
        if certain != set(now):  # else some state of the attempt always goes on
            violated.append(_all([_any(now.values()), f"!{_any(goes_on)}"]))
        stop = [f"!{_any(accepted)}"] if accepted else []
        now = {t: registers.add(_all([_any(terms), *stop])) for t, terms in onward.items()}
    return violated, completed


def _by_set(registers: Registers, machine: Automaton, trigger: str) -> tuple[list, list]:
    """One bit for each set of states that an attempt can be in."""
    start = frozenset({0})
    steps: dict[frozenset[int], list[tuple[list[str], frozenset[int]]]] = {}
    waiting = [start]
    while waiting:
        states = waiting.pop(0)
        if states in steps:
            continue
        if len(steps) > MAX_BITS:
            raise TooLarge(f"it needs more than {MAX_BITS} registers")
        edges = [e for k in sorted(states) for e in machine.edges[k]]
        guards = sorted({g for g, _ in edges if g}, key=sorted)
        if len(guards) > MAX_CHOICES:
            raise TooLarge(f"{len(guards)} conditions decide in one cycle what an attempt does")
        steps[states] = []
        for choice in product((True, False), repeat=len(guards)):
            true = {ALWAYS, *(g for g, value in zip(guards, choice, strict=True) if value)}
            following = frozenset(t for g, t in edges if g in true)
            shown = [
                _all(_words(g)) if value else f"!{_all(_words(g))}"
                for g, value in zip(guards, choice, strict=True)
            ]
            following = frozenset({ACCEPT}) if ACCEPT in following else following
            steps[states].append((shown, following))
            if following and ACCEPT not in following:
                waiting.append(following)
    entered = {following for some in steps.values() for _, following in some}
    bits = {states: registers.new() for states in steps if states in entered}
    into: dict[frozenset[int], list[str]] = {}
    for states, some in steps.items():
        active = [registers.read(bits[states])] if states in bits else []
        active += [trigger] if states == start else []
        for shown, following in some:
            into.setdefault(following, []).append(_all([_any(active), *shown]))
    for states, bit in bits.items():
        registers.set(bit, _any(into[states]))
    return into.get(frozenset(), []), into.get(frozenset({ACCEPT}), [])


def _words(guard: Guard) -> list[str]:
    return [f"({text})" for text in sorted(guard)]


def _all(terms: Iterable[str]) -> str:
    kept = [t for t in dict.fromkeys(terms) if t != "1'b1"]
    return f"({' && '.join(kept)})" if len(kept) > 1 else kept[0] if kept else "1'b1"


def _any(terms: Iterable[str]) -> str:
    """The OR of the terms in parentheses, or "" if there are none."""
    kept = list(dict.fromkeys(terms))
    if "1'b1" in kept:
        return "1'b1"
    return f"({' || '.join(kept)})" if kept else ""
