"""Fault classes beyond one wrong operator: lost timing, and four hardware weaknesses.

    temporal               an output is one cycle late, or loses a part of a pulse
    cwe_1262_lock_bypass   a register lock or a write enable does not hold
    cwe_1280_access_guard  an error, privilege or address check is weakened, or comes late
    cwe_1271_reset_leak    a register has a wrong value after reset, or keeps its old one

The numbers are those of the Common Weakness Enumeration (cwe.mitre.org): 1262, improper access
control for register interface; 1280, access control check implemented after asset is accessed;
1271, uninitialized value on reset for registers holding security settings.

A lock, an enable or a check is known by what it does in the netlist, see dataflow.py, and besides
that by its name, see ``_LOCKED`` and ``_ENABLE``. A reset is known by the condition of the ``if``
that opens a clocked block.

Which names count depends on the method of the gate. ``bounded`` reads every name. ``certified``
reads the names of ports and of struct fields only, since they belong to the interface: an internal
signal is a lock if it is assigned to or from a port that is one, or if the netlist says so,
whatever it is called. So the same circuit gets the same faults, also after somebody has renamed its
registers (see tests/test_channel28_invariance.py).

An operator mutant that is such a fault gets that class and is not made a second time. So one
fault is counted once and cannot be in both sets.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Protocol

from . import ports
from .classes import ACCESS_GUARD, LOCK_BYPASS, OPERATOR, RESET_LEAK, TEMPORAL
from .config import ConfigError
from .lexer import CLOSERS, OPENERS, Token, match_forward

# Whole words of a name, between underscores. A digit may follow.
_LOCKED = re.compile(r"_(locked|locks?|lck)\d*_")
_ENABLE = re.compile(r"_(regwen|wen|we|wren|wr_en|write_en|write_enable|unlocked)\d*_")
_ERROR = re.compile(
    r"_(errs?|errors?|illegal|invalid|viol|violations?|faults?|bad|oob|unmapped|misaligned|"
    r"unaligned|mismatch|parity|intg|integ|integrity|denied|addrmiss|addr_miss)\d*_"
)
_PERMIT = re.compile(
    r"_(priv|privileged|secure|allow|allowed|permit|permitted|legal|authorized|in_range|"
    r"addr_hit|addr_ok|mapped|aligned|ok|good|match)\d*_"
)
_RESET = re.compile(r"_(a?rst|a?reset|reset)(n|b)?\d*_")
# Outputs that report an attack or a fault, next to those that the patterns above know.
_ALARM = re.compile(r"_(alerts?|alarms?|esc|escalate|escalation|tamper|fatal|nmi)\d*_")
_NEXT_ITEM = {
    "always_ff",
    "always",
    "always_comb",
    "always_latch",
    "assign",
    "initial",
    "endmodule",
}
_ORDERED = {"<", "<=", ">", ">="}
_ONE_BIT = {"output", "logic", "wire", "reg", "bit", "var"}


@dataclass(frozen=True)
class Edit:
    """One edit of the text. ``scope`` are the tokens that say what the edit is about."""

    start: int
    end: int
    replacement: str
    category: str
    scope: tuple[int, int] = (0, 0)
    fault_class: str = OPERATOR
    original: str = ""  # what a report shows, if the edited text is too long for it
    note: str = ""
    at: int = -1  # the position that a report names, if it is not ``start``
    weakness: str = ""  # the security class of the logic behind it, see Mutant


@dataclass(frozen=True)
class Reference:
    """A signal as it is used, with its fields and indices: ``reg2hw.lock.q[3]``."""

    first: int
    last: int
    names: tuple[str, ...]


class Traced(Protocol):
    """What dataflow.py knows about the signals and the operators of one file."""

    def signal(self, module: str, names: tuple[str, ...]) -> tuple[str, str] | None:
        """(security class, value that switches the protection off) of a signal, or None."""

    def is_reset(self, module: str, name: str) -> bool:
        """Is this signal a reset input of the design, or its inverse?"""

    def logic(self, start: int, end: int) -> str:
        """The security class of the logic that a piece of the text makes, or ""."""


def security_outputs(source: str, top: str) -> tuple[str, ...]:
    """The outputs of a module that carry an alert, an error, a lock or a privilege, by name."""
    tokens, _, opening, close = ports.find_header(ports.ansi(source, top), top)
    return tuple(
        name
        for name, _, _ in _outputs(tokens, opening, close)
        if any(p.search(f"_{name.lower()}_") for p in (_ALARM, _LOCKED, _ERROR, _PERMIT))
    )


def permissive(names: tuple[str, ...]) -> tuple[str, str] | None:
    """(fault class, the constant that switches the protection off) of a signal, or None."""
    for name in names:
        if name[:1].isupper():
            return None  # a constant or a state
    words = [f"_{name.lower()}_" for name in names]
    for pattern, kind, value in (
        (_LOCKED, LOCK_BYPASS, "1'b0"), (_ENABLE, LOCK_BYPASS, "1'b1"),
        (_PERMIT, ACCESS_GUARD, "1'b1"), (_ERROR, ACCESS_GUARD, "1'b0"),
    ):  # fmt: skip
        if any(pattern.search(word) for word in words):
            return kind, value
    return None


class Faults:
    """Finds the edits of one file. ``fixed`` and ``nonblocking`` are from mutate.py.

    With ``multiclock`` a register that is added gets the clock of its signal. Without it the
    design is checked on one clock, and the register gets the first one of its module. With
    ``interface_only`` the names of internal signals mean nothing.
    """

    def __init__(
        self, tokens: list[Token], source: str, fixed: set[int], nonblocking: set[int],
        multiclock: bool = False, interface_only: bool = False, traced: Traced | None = None,
    ):  # fmt: skip
        self._tokens, self._source, self._fixed = tokens, source, fixed
        self._traced = traced
        self._multiclock = multiclock
        self._nonblocking = nonblocking
        self._assigned = assignments(tokens, nonblocking)
        self._targets = {k for first, op, _ in self._assigned for k in range(first, op)}
        self._references = list(_references(tokens))
        self._interface = None
        if interface_only:
            self._interface = _Interface(tokens, source, self._assigned, traced)
        self._resets = list(_reset_branches(tokens, self._interface))

    def refine(self, operators: list[Edit]) -> list[Edit]:
        """The operator mutants, each with its class, and the faults that they do not make."""
        edits = [self._sorted(e) for e in operators]
        known = {(e.start, e.end, e.replacement) for e in edits}
        for edit in (*self._switched_off(known), *self._after_reset(known), *self._late_checks(),
                     *self._outputs()):  # fmt: skip
            if (edit.start, edit.end, edit.replacement) not in known:
                known.add((edit.start, edit.end, edit.replacement))
                edits.append(edit)
        return edits

    # ------------------------------------------------------- Operator mutants, sorted

    def _sorted(self, edit: Edit) -> Edit:
        """An operator mutant gets the class of the weakness that it is. A fault of a family keeps
        its class, and only says that it touches security logic."""
        kind = self._class_of(edit)
        if self._traced and kind == OPERATOR and not self._in_reset(edit.start):
            kind = self._traced.logic(edit.start, edit.end) or OPERATOR
        if edit.fault_class == OPERATOR:
            return replace(edit, fault_class=kind)
        return replace(edit, weakness="" if kind == OPERATOR else kind)

    def _class_of(self, edit: Edit) -> str:
        if self._in_reset(edit.start):
            return RESET_LEAK if edit.category == "constant" else OPERATOR
        low, high = edit.scope
        removed = self._source[edit.start : edit.end]
        found = set()
        for reference in self._references:
            if not low <= reference.first <= high:
                continue
            kind = self._permissive(reference.names, reference.first)
            if kind is None:
                shown = self._known(reference.names, reference.first)[0]
                if removed in _ORDERED and any("addr" in n.lower() for n in shown):
                    found.add(ACCESS_GUARD)
                continue
            # Is a true value of this operand the one that lets the access through?
            lets_through = (kind[1] == "1'b1") != self._negated(reference)
            if (
                removed in ("!", "~")
                or (edit.replacement in ("1'b1", "||", "|") and lets_through)
                or (edit.replacement in ("&&", "&") and not lets_through)
                or (edit.category in ("guard", "bitwise") and self._computes(edit.start))
            ):
                found.add(kind[0])
        if LOCK_BYPASS in found:
            return LOCK_BYPASS
        # Everything else that computes a lock or a check belongs to it.
        return self._computes(edit.start) or (ACCESS_GUARD if found else OPERATOR)

    def _computes(self, position: int) -> str | None:
        """The class of the signal that is assigned here, if it is a lock or a check."""
        for first, op, last in self._assigned:
            if self._tokens[op].end <= position < self._tokens[last].end:
                kind = self._permissive(self._names(first, op), first)
                return kind[0] if kind else None
        return None

    def _known(self, names: tuple[str, ...], index: int) -> tuple[tuple[str, ...], bool]:
        """(the names that say what a signal is, whether it is the inverse of that)."""
        return self._interface.known(names, index) if self._interface else (names, False)

    def _permissive(self, names: tuple[str, ...], index: int) -> tuple[str, str] | None:
        """``permissive`` for a signal at a place in the source. What the netlist says about it
        comes first, since it does not depend on any name."""
        traced = self._traced if names else None
        if traced and (found := traced.signal(_module_name(self._tokens, index), names)):
            return found
        shown, inverted = self._known(names, index)
        kind = permissive(shown)
        if kind and inverted:
            return kind[0], "1'b0" if kind[1] == "1'b1" else "1'b1"
        return kind

    def _names(self, first: int, end: int) -> tuple[str, ...]:
        """The names of a target. With the interface only: its own and its fields, no index."""
        return tuple(
            t.text for k, t in enumerate(self._tokens[first:end], first)
            if t.kind == "ident"
            and (not self._interface or k == first or self._tokens[k - 1].text == ".")
        )  # fmt: skip

    def _negated(self, reference: Reference) -> bool:
        return reference.first > 0 and self._tokens[reference.first - 1].text in ("!", "~")

    def _in_reset(self, position: int) -> bool:
        return any(self._tokens[a].start <= position < self._tokens[b].end for a, b in self._resets)

    # ------------------------------------------------------------------- New faults

    def _switched_off(self, known: set[tuple[int, int, str]]) -> Iterator[Edit]:
        """A lock, an enable or a check that is read as if it always let the access through."""
        tokens = self._tokens
        for reference in self._references:
            first, last = reference.first, reference.last
            kind = self._permissive(reference.names, first)
            following = tokens[last + 1] if last + 1 < len(tokens) else tokens[last]
            before = tokens[first - 1].text if first else ""
            if (
                kind is None
                or first in self._fixed
                or first in self._targets
                or self._in_reset(tokens[first].start)
                or following.kind == "ident"
                or following.text in ("(", "#", "::", ":")
                or before in ("::", ":", "module", "function", "task", "endmodule")
                or (kind[0] == LOCK_BYPASS and self._is_copied(first, last))
            ):
                continue
            start, end = tokens[first].start, tokens[last].end
            negated = self._negated(reference)
            whole = (tokens[first - 1].start if negated else start, end, "1'b1")
            if whole in known and (kind[1] == "1'b1") != negated:
                continue  # an operator mutant removes the whole guard already
            yield Edit(start, end, kind[1], "ignored", fault_class=kind[0])

    def _is_copied(self, first: int, last: int) -> bool:
        """A lock that is only read back, as in ``rdata = locked;``, protects nothing there."""
        return any(
            (op + 1, end) == (first, last) and not self._permissive(self._names(start, op), start)
            for start, op, end in self._assigned
        )

    def _after_reset(self, known: set[tuple[int, int, str]]) -> Iterator[Edit]:
        """Registers that have a wrong value after reset, or that reset does not touch."""
        tokens = self._tokens
        for first, op, last in self._assigned:
            if op not in self._nonblocking or not self._in_reset(tokens[first].start):
                continue
            name = self._source[tokens[first].start : tokens[op - 1].end]
            start, end = tokens[first].start, tokens[last].end
            yield Edit(start, end, "", "not_reset", fault_class=RESET_LEAK,
                       original=" ".join(self._source[start:end].split()),
                       note=f"{name} is not reset")  # fmt: skip
            value = tokens[op + 1 : last + 1]
            names = all(t.kind == "ident" or t.text == "::" for t in value)
            if names and value:
                start = value[0].start
                yield Edit(start, end, f"({self._source[start:end]} ^ 1'b1)", "reset_value",
                           fault_class=RESET_LEAK)  # fmt: skip

    def _late_checks(self) -> Iterator[Edit]:
        """The result of a check that arrives one cycle after the access that it is about.

        An output that is late is a temporal fault, whatever its name is.
        """
        tokens = self._tokens
        outputs = self._output_names()
        for first, op, last in self._assigned:
            if first == 0 or tokens[first - 1].text != "assign" or op != first + 1:
                continue
            name = tokens[first].text
            kind = self._permissive((name,), first) if name not in outputs else None
            clocked = self._clock_of(self._module_of(first), name) if kind else None
            if not kind or kind[0] != ACCESS_GUARD or not clocked:
                continue
            now, late, register = _register(name, clocked)
            value = self._source[tokens[op + 1].start : tokens[last].end]
            yield Edit(tokens[first - 1].start, tokens[last].end,
                       f"{register} assign {now} = {value}; assign {name} = {late}", "late",
                       fault_class=ACCESS_GUARD, original=name, note=f"{name} is one cycle late",
                       at=tokens[first].start)  # fmt: skip

    def _outputs(self) -> Iterator[Edit]:
        """Outputs that are one cycle late, and one-bit outputs that lose a part of a pulse.

        The body keeps the value in time under another name. Only the port changes.
        """
        tokens = self._tokens
        for name in sorted(ports.declared_modules(self._source)):
            try:
                _, _, opening, close = ports.find_header(self._source, name)
            except ConfigError:
                continue
            body = close + 2  # after ");"
            within = (body, end_of_module(tokens, body))
            for port, position, one_bit in _outputs(tokens, opening, close):
                clocked = self._clock_of(within, port)
                if not clocked:
                    continue
                used = [
                    k for k in range(body, end_of_module(tokens, body))
                    if tokens[k].text == port and tokens[k - 1].text != "."
                ]  # fmt: skip
                if not used:
                    continue
                now, late, register = _register(port, clocked)
                text, copied = [], tokens[body - 1].end
                for k in used:
                    text += [self._source[copied : tokens[k].start], now]
                    copied = tokens[k].end
                kinds = [("late", late, "is one cycle late")]
                if one_bit:
                    kinds += [
                        ("pulse_lost", f"{now} && {late}", "loses the first cycle of each pulse"),
                        ("pulse_cut", f"{now} && !{late}", "keeps the first cycle of a pulse only"),
                    ]
                for category, value, note in kinds:
                    head = f" {register} assign {port} = {value};"
                    yield Edit(tokens[body - 1].end, copied, head + "".join(text), category,
                               fault_class=TEMPORAL, original=port, note=f"{port} {note}",
                               at=tokens[position].start)  # fmt: skip

    def _output_names(self) -> set[str]:
        found = set()
        for name in ports.declared_modules(self._source):
            try:
                _, _, opening, close = ports.find_header(self._source, name)
            except ConfigError:
                continue
            found |= {port for port, _, _ in _outputs(self._tokens, opening, close)}
        return found

    def _clock_of(self, within: tuple[int, int], name: str) -> tuple[str, str] | None:
        """(event, reset condition) for a register behind the signal ``name`` of a module.

        A block with a reset is preferred. In a multi-clock design a module can have several
        clocks. Then only a block that assigns the signal says which one is its clock. Without
        such a block there is no answer: a register on the clock of the other side would be a
        fault that no designer makes.
        """
        tokens = self._tokens
        look = self._interface
        blocks = [
            (event, condition) for event, condition, _ in clocked_blocks(tokens, within, look)
        ]
        if self._multiclock and len({_clock_name(*block) for block in blocks}) > 1:
            blocks = [
                (event, condition)
                for i in range(*within)
                for event, condition, _ in clocked_blocks(tokens, (i, i + 1), look)
                if _assigns(tokens, i, name)
            ]
        return next((b for b in blocks if b[1]), blocks[0] if blocks else None)

    def _module_of(self, index: int) -> tuple[int, int]:
        start = max((k for k in range(index) if self._tokens[k].text == "module"), default=0)
        return start, end_of_module(self._tokens, index)


class _Interface:
    """The names that belong to the interface of a module, and what internal signals are to them.

    ``held_q <= lock_i`` and ``assign locked_o = held_q`` both make held_q a lock. This follows
    assignments of one whole signal, also inverted, and nothing else.
    """

    def __init__(
        self, tokens: list[Token], source: str, assigned: list[tuple[int, int, int]],
        traced: Traced | None = None,
    ):  # fmt: skip
        self._tokens, self._traced = tokens, traced
        self._modules = [
            (k, end_of_module(tokens, k)) for k in range(len(tokens)) if tokens[k].text == "module"
        ]
        self._ports: list[set[str]] = []
        self._origin: list[dict[str, tuple[tuple[str, ...], bool]]] = []
        for start, end in self._modules:
            name = tokens[start + 1 + (tokens[start + 1].text in ("automatic", "static"))].text
            try:
                self._ports.append(ports.port_names(source, name))
            except ConfigError:
                self._ports.append(set())
            within = [a for a in assigned if start < a[0] < end]
            self._origin.append(self._followed(tokens, within, self._ports[-1]))

    def _followed(
        self, tokens: list[Token], assigned: list[tuple[int, int, int]], own: set[str]
    ) -> dict[str, tuple[tuple[str, ...], bool]]:
        links = []
        for first, op, last in assigned:
            left = _whole(tokens, first, op - 1)
            inverted = tokens[op + 1].text in ("!", "~")
            right = _whole(tokens, op + 1 + inverted, last)
            if left and right:
                links += [(left, right, inverted), (right, left, inverted)]
        found: dict[str, tuple[tuple[str, ...], bool]] = {}
        while True:
            fresh = {}
            for target, given, inverted in links:
                name = target[0]
                if name in own or len(target) > 1 or name in found or name in fresh:
                    continue
                if given[0] in own:
                    fresh[name] = (given, inverted)
                elif given[0] in found and len(given) == 1:
                    names, before = found[given[0]]
                    fresh[name] = (names, before != inverted)
            if not fresh:
                return found
            found |= fresh

    def is_reset(self, name: str, index: int) -> bool:
        """By the name of the port that it comes from, or by what the netlist says."""
        if any(_RESET.search(f"_{x.lower()}_") for x in self.known((name,), index)[0]):
            return True
        return bool(self._traced) and self._traced.is_reset(_module_name(self._tokens, index), name)

    def known(self, names: tuple[str, ...], index: int) -> tuple[tuple[str, ...], bool]:
        if not names:
            return (), False
        for (start, end), own, origin in zip(self._modules, self._ports, self._origin, strict=True):
            if start < index < end:
                if names[0] in own:
                    return names, False
                if len(names) > 1:
                    return names[1:], False  # the fields of an internal struct
                return origin.get(names[0], ((), False))
        return (), False


def _whole(tokens: list[Token], first: int, last: int) -> tuple[str, ...]:
    """The names of one signal without an index, as in ``lock_q`` or ``cfg.lock``, or ()."""
    part = tokens[first : last + 1]
    if not part or len(part) % 2 == 0 or any(
        (t.text != "." if k % 2 else t.kind != "ident") for k, t in enumerate(part)
    ):  # fmt: skip
        return ()
    return tuple(t.text for t in part[::2])


# ------------------------------------------------------------------- Reading the text


def _references(tokens: list[Token]) -> Iterator[Reference]:
    i = 0
    while i < len(tokens):
        if tokens[i].kind != "ident" or (i and tokens[i - 1].text == "."):
            i += 1
            continue
        names, last = [tokens[i].text], i
        while last + 1 < len(tokens):
            if tokens[last + 1].text == "." and tokens[last + 2].kind == "ident":
                last += 2
                names.append(tokens[last].text)
            elif tokens[last + 1].text == "[":
                last = match_forward(tokens, last + 1)
            else:
                break
        yield Reference(i, last, tuple(names))
        i += 1  # an index can hold a reference of its own


def assignments(tokens: list[Token], nonblocking: set[int]) -> list[tuple[int, int, int]]:
    """(first token of the target, operator, last token of the value) of each assignment."""
    found = []
    depth = 0
    for i, token in enumerate(tokens):
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        if depth or not (token.text == "=" or i in nonblocking):
            continue
        first = i
        while first > 0:
            text = tokens[first - 1].text
            if text in ("]", "}"):
                first = _match_backward(tokens, first - 1)
                if text == "}":
                    break
            elif text == "." or (
                tokens[first - 1].kind == "ident" and tokens[first].text in ("=", "<=", "[", ".")
            ):
                first -= 1
            else:
                break
        last, inner = i + 1, 0
        while last < len(tokens) and (inner or tokens[last].text != ";"):
            inner += (tokens[last].text in OPENERS) - (tokens[last].text in CLOSERS)
            last += 1
        if first < i and last - 1 > i:
            found.append((first, i, last - 1))
    return found


def _match_backward(tokens: list[Token], index: int) -> int:
    depth = 0
    for i in range(index, -1, -1):
        depth += (tokens[i].text in CLOSERS) - (tokens[i].text in OPENERS)
        if depth == 0:
            return i
    return index


def _reset_branches(
    tokens: list[Token], interface: _Interface | None = None
) -> Iterator[tuple[int, int]]:
    """(first, last) token of the statement that a clocked block runs under reset."""
    for _, _, first in clocked_blocks(tokens, (0, len(tokens)), interface):
        if first is None:
            continue
        if tokens[first].text == "begin":
            yield first, _end_of_block(tokens, first)
        else:
            last = first
            while tokens[last].text != ";":
                last += 1
            yield first, last


def clocked_blocks(
    tokens: list[Token], within: tuple[int, int], interface: _Interface | None = None
) -> Iterator[tuple[str, str, int | None]]:
    """(event, reset condition, first token under reset) of each block with a clock edge.

    A reset is known by its name. With ``interface`` it is a signal of the event list that the
    first condition looks at, or one that comes from a port with such a name.
    """
    for i in range(*within):
        if tokens[i].text not in ("always_ff", "always") or tokens[i + 1].text != "@":
            continue
        if tokens[i + 2].text != "(":
            continue
        close = match_forward(tokens, i + 2)
        event = tokens[i + 3 : close]
        if not any(t.text in ("posedge", "negedge") for t in event):
            continue
        words = " ".join(t.text for t in event)
        body = close + 1
        while tokens[body].text == "begin":
            body += 3 if tokens[body + 1].text == ":" else 1
        condition, under = "", None
        if tokens[body].text == "if" and tokens[body + 1].text == "(":
            end = match_forward(tokens, body + 1)
            names = [t.text for t in tokens[body + 2 : end] if t.kind == "ident"]
            edges = {t.text for t in event if t.kind == "ident"}
            if interface:
                named = [n in edges or interface.is_reset(n, body) for n in names]
            else:
                named = [bool(_RESET.search(f"_{n.lower()}_")) for n in names]
            if names and all(named):
                condition = " ".join(t.text for t in tokens[body + 2 : end])
                under = end + 1
        yield words, condition, under


def _clock_name(event: str, condition: str) -> str:
    """The clock of an event such as ``posedge clk or negedge rst_n``."""
    reset = set(condition.replace("!", " ").replace("~", " ").split())
    edges = re.findall(r"(?:posedge|negedge) ([\w$.]+)", event)
    return next((e for e in edges if e not in reset), edges[0] if edges else "")


def _assigns(tokens: list[Token], always: int, name: str) -> bool:
    """Whether the block that starts here has ``name <= ...`` or ``name[...] <= ...``."""
    for k in range(match_forward(tokens, always + 2) + 1, len(tokens)):
        if tokens[k].text in _NEXT_ITEM:
            break
        if tokens[k].text == name and tokens[k - 1].text in (";", "begin", "else", ")", ":"):
            after = k + 1
            while tokens[after].text == "[":
                after = match_forward(tokens, after) + 1
            if tokens[after].text == "<=":
                return True
    return False


def _register(name: str, clocked: tuple[str, str]) -> tuple[str, str, str]:
    """(name in time, name one cycle later, declaration) of a register behind a signal."""
    now, late = f"lemma_now_{name}", f"lemma_late_{name}"
    event, reset = clocked
    under = f"if ({reset}) {late} <= '0; else " if reset else ""
    return now, late, (f"var type({name}) {now}, {late}; "
                       f"always_ff @({event}) {under}{late} <= {now};")  # fmt: skip


def _module_name(tokens: list[Token], index: int) -> str:
    """The name of the module that a token is in."""
    start = max((k for k in range(index) if tokens[k].text == "module"), default=0)
    return tokens[start + 1 + (tokens[start + 1].text in ("automatic", "static"))].text


def end_of_module(tokens: list[Token], index: int) -> int:
    return next((k for k in range(index, len(tokens)) if tokens[k].text == "endmodule"),
                len(tokens))  # fmt: skip


def _end_of_block(tokens: list[Token], index: int) -> int:
    depth = 0
    for i in range(index, len(tokens)):
        depth += (tokens[i].text == "begin") - (tokens[i].text == "end")
        if depth == 0:
            return i
    return len(tokens) - 1


def _outputs(tokens: list[Token], opening: int, close: int) -> Iterator[tuple[str, int, bool]]:
    """(name, token, is it one bit) of each output without unpacked dimensions."""
    entry: list[int] = []
    direction, one_bit, depth = "", False, 0
    for i in range(opening + 1, close + 1):
        depth -= tokens[i].text in CLOSERS
        if (tokens[i].text != "," or depth) and i != close:
            entry.append(i)
            depth += tokens[i].text in OPENERS
            continue
        words = [tokens[k].text for k in entry]
        if words and words[0] in ("input", "output", "inout"):
            direction = words[0]
            one_bit = set(words[:-1]) <= _ONE_BIT
        if words and direction == "output" and tokens[entry[-1]].kind == "ident":
            yield words[-1], entry[-1], one_bit
        entry = []
