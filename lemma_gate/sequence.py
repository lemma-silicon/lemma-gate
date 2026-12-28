"""Bounded sequences as shift registers: ``##k``, ``##[m:n]`` and ``$past(e, k)``.

yosys-slang reads no sequence. ``monitor`` writes the registers that follow one:

    a ##1 b ##2 c |-> d ##1 e ##[0:3] f

All elements stand at fixed distances, except that the last delay of the right side may be a
range. So one bit for each distance is enough. On the left side it says that an attempt which
began so many cycles ago has matched so far. On the right side it says that such an attempt is
still open. An open attempt fails in the first cycle in which it can no longer succeed: at a
fixed element that is false, or at the end of the range.

``disable iff`` clears every register, as it ends every attempt that is open.

Delays are plain numbers here, because the lowering works on the text. ``lowering.resolved`` puts
them there first, in place of each constant expression, as slang evaluates it. Every form that is
accepted here is compared with Verilator's own sequences in tests/test_lowering_semantics.py, and
what cannot be compared is refused:

- a range in another place on the right side, and a function such as ``$past`` in ``disable
  iff`` together with a delay. Verilator does not read them;
- a range on the left side. Verilator misses attempts that overlap there. IEEE 1800 asks for
  the right side after every match, which is one assertion for each delay.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .lexer import CLOSERS, OPENERS, Token, match_forward

MAX_DELAY = 16  # cycles, in one ##k or ##[m:n]
MAX_LENGTH = 32  # cycles, in one side of an implication
MAX_PAST = 8  # cycles, in $past(e, k)

Fail = Callable[[Token, str], Exception]
Boolean = Callable[[list[Token]], str]


@dataclass(frozen=True)
class Element:
    """A boolean expression, ``low`` to ``high`` cycles after the element before it."""

    low: int
    high: int
    text: str


@dataclass(frozen=True)
class Monitor:
    registers: str  # declaration and clocked update, or "" if nothing has to be remembered
    violated: str  # true in the first cycle in which an attempt has failed
    completed: str  # true in a cycle in which an attempt succeeds


# ------------------------------------------------------------------------ Reading


def parse(tokens: list[Token], label: str, fail: Fail, boolean: Boolean) -> list[Element]:
    """The elements of a sequence. ``boolean`` gives the text of one of its expressions."""
    if not tokens:
        return []
    if tokens[0].text == "(" and match_forward(tokens, 0) == len(tokens) - 1:
        inner = tokens[1:-1]
        if any(t.text == "##" for t in inner):
            return parse(inner, label, fail, boolean)
    parts, delays, start, depth, i = [], [], 0, 0, 0
    while i < len(tokens):
        if tokens[i].text == "##" and depth == 0:
            parts.append(tokens[start:i])
            low, high, start = _delay(tokens, i, label, fail)
            delays.append((low, high, tokens[i]))
            i = start
            continue
        depth += (tokens[i].text in OPENERS) - (tokens[i].text in CLOSERS)
        i += 1
    parts.append(tokens[start:])
    elements: list[Element] = []
    low = high = 0
    for number, part in enumerate(parts):
        if number:
            more = delays[number - 1]
            low, high = low + more[0], high + more[1]
            if not part:
                raise fail(more[2], f"'{label}' has a delay with no expression after it")
        if not part:
            continue
        if any(t.text == "##" for t in part):
            if part[0].text != "(" or match_forward(part, 0) != len(part) - 1:
                raise fail(part[0], f"'{label}' has '##' inside an expression, which the "
                                    "open-source engine cannot check")  # fmt: skip
            found = parse(part, label, fail, boolean)
        else:
            found = [Element(0, 0, boolean(part))]
        elements += [later(found[0], low, high), *found[1:]]
        low = high = 0
    if sum(e.high for e in elements) > MAX_LENGTH:
        raise fail(tokens[0], f"'{label}' has a sequence of more than {MAX_LENGTH} cycles, which "
                              "the open-source engine cannot check")  # fmt: skip
    return elements


def unrolled(tokens: list[Token], label: str, fail: Fail) -> list[Token]:
    """``b [*3]`` as ``(b ##1 b ##1 b)``. ``b`` is an expression between two delays.

    IEEE 1800 defines the repetition of a boolean in this way. A range such as ``[*1:3]`` is left
    in place, and the lowering refuses it.
    """
    while (at := next((k for k, t in enumerate(tokens) if t.text == "[*"), None)) is not None:
        words = [t.text for t in tokens[at + 1 : at + 3]]
        if len(words) < 2 or not words[0].isdigit() or words[1] != "]":
            break
        count, depth, start = int(words[0]), 0, at
        while start > 0:
            before = tokens[start - 1].text
            if depth == 0 and (before in OPENERS or before in ("|->", "|=>")):
                break
            if depth == 0 and (delay := _delay_that_ends(tokens, start - 1)) is not None:
                start = delay
                break
            depth += (before in CLOSERS) - (before in OPENERS)
            start -= 1
        item = tokens[start:at]
        if not item or not 1 <= count <= MAX_DELAY or any(t.text == "##" for t in item):
            raise fail(
                tokens[at],
                f"'{label}' has a repetition that the open-source engine cannot check; "
                f"repeat an expression, 1 to {MAX_DELAY} times",
            )
        line = tokens[at]

        def op(text: str, kind: str = "op", line: Token = line) -> Token:
            return Token(kind, text, line.start, line.line)

        whole = [op("("), *item, op(")")]
        more = [op("##"), op("1", "number"), *whole] * (count - 1)
        tokens = [*tokens[:start], op("("), *whole, *more, op(")"), *tokens[at + 3 :]]
    return tokens


def _delay_that_ends(tokens: list[Token], last: int) -> int | None:
    """The place after a delay whose last token is ``last``, or None."""
    if last >= 1 and tokens[last - 1].text == "##" and tokens[last].text.isdigit():
        return last + 1
    words = [t.text for t in tokens[max(0, last - 5) : last + 1]]
    if len(words) == 6 and words[:2] == ["##", "["] and words[-1] == "]":  # ##[m:n]
        return last + 1
    return None


def later(element: Element, low: int, high: int) -> Element:
    """The same element after ``low`` to ``high`` more cycles."""
    return Element(element.low + low, element.high + high, element.text)


def has_range(elements: list[Element]) -> bool:
    return any(e.low != e.high for e in elements)


def _delay(tokens: list[Token], i: int, label: str, fail: Fail) -> tuple[int, int, int]:
    """(low, high, index after the delay) for the "##" at ``i``."""
    words = [t.text for t in tokens[i + 1 : i + 6]] + [""] * 5
    if words[0].isdigit():
        low = high = int(words[0])
        after = i + 2
    elif words[0] == "[" and words[2] == ":" and words[4] == "]" and words[1].isdigit():
        if not words[3].isdigit():
            raise fail(tokens[i], f"'{label}' has a delay without a number as its end, which the "
                                  "open-source engine cannot check; use ##[m:n]")  # fmt: skip
        low, high, after = int(words[1]), int(words[3]), i + 6
    else:
        raise fail(tokens[i], f"'{label}' has a '##' delay that is not a plain number or a range "
                              "of numbers, which the open-source engine cannot check")  # fmt: skip
    if low > high:
        raise fail(tokens[i], f"'{label}' has an empty range ##[{low}:{high}]")
    if high > MAX_DELAY:
        raise fail(tokens[i], f"'{label}' has a delay of more than {MAX_DELAY} cycles, which the "
                              "open-source engine cannot check")  # fmt: skip
    return low, high, after


def _text(tokens: list[Token]) -> str:
    return " ".join(t.text for t in tokens)


# ------------------------------------------------------------------------ Writing


class _Registers:
    """One vector. Every bit takes its next value in each cycle, or 0 while disabled.

    ``ended`` is a signal that says at a clock edge that the bits of the last cycle do not count.
    """

    def __init__(self, name: str, ended: str = ""):
        self.name = name
        self._ended = ended
        self._following: list[str] = []

    def add(self, following: str) -> str:
        self._following.append(following)
        bit = f"{self.name}[{len(self._following) - 1}]"
        return f"({bit} && !{self._ended})" if self._ended else bit

    def render(self, clock: str, disable: str) -> str:
        if not self._following:
            return ""
        bits = ", ".join(reversed(self._following))
        value = f"({disable}) ? '0 : {{{bits}}}" if disable else f"{{{bits}}}"
        return (f"logic [{len(self._following) - 1}:0] {self.name} = '0; "
                f"always @({clock}) {self.name} <= {value}; ")  # fmt: skip


def monitor(
    name: str, clock: str, disable: str, left: list[Element], right: list[Element],
    ended: str = "",
) -> Monitor:  # fmt: skip
    """The registers and the verdict of ``left |-> right``. If ``left`` is empty, an attempt
    starts in every cycle. ``ended`` is the signal of ``disabled_since``."""
    registers = _Registers(name, ended)
    open_ = "1'b1"
    for element in left:
        for _ in range(element.low):
            open_ = registers.add(open_)
        open_ = f"({open_} && ({element.text}))"
    *fixed, last = right
    distance, due = 0, {}
    for element in fixed:
        distance += element.low
        due.setdefault(distance, []).append(f"({element.text})")
    first, end = distance + last.low, distance + last.high
    violated, completed = [], []
    for age in range(end + 1):
        true = [*due.get(age, []), *([f"({last.text})"] if age == end else [])]
        if true:
            violated.append(f"({open_} && !({' && '.join(true)}))")
        if age >= first:
            completed.append(f"({' && '.join([open_, *due.get(age, []), f'({last.text})'])})")
        if age < end:
            unmet = [f"!({last.text})"] if age >= first else []
            open_ = registers.add(" && ".join([open_, *true, *unmet]))
    return Monitor(registers.render(clock, disable), " || ".join(violated), " || ".join(completed))


def disabled_since(name: str, clock: str, disable: str) -> str:
    """The register ``name``: at a clock edge it says whether ``disable`` was true after the last.

    ``disable iff`` ends an attempt at any time, and not only at a clock edge. With one clock
    nothing changes between two edges. With several, an asynchronous reset can come and go there.
    """
    return (f"wire {name}_now = ({disable}) ? 1'b1 : 1'b0; logic {name} = 1'b0; "
            f"always @({clock} or posedge {name}_now) "
            f"if ({name}_now) {name} <= 1'b1; else {name} <= 1'b0; ")  # fmt: skip


# -------------------------------------------------------------------------- $past


def without_long_past(
    tokens: list[Token], name: str, clock: str, label: str, fail: Fail
) -> tuple[str, str]:
    """(registers, text) of an expression in which ``$past(e, k)`` with k > 1 is a register.

    The registers have no start value, so what lies before the first cycle can be anything.
    ``$past(e)`` stays as it is.
    """
    if not any(t.text == "$past" for t in tokens):
        return "", _text(tokens)
    declared: list[str] = []

    def rewrite(part: list[Token]) -> str:
        words, i = [], 0
        while i < len(part):
            if part[i].text != "$past" or i + 1 == len(part) or part[i + 1].text != "(":
                words.append(part[i].text)
                i += 1
                continue
            close = match_forward(part, i + 1)
            arguments = _arguments(part[i + 2 : close])
            inner = rewrite(arguments[0])
            cycles = _text(arguments[1]) if len(arguments) > 1 else "1"
            if len(arguments) > 2 or not cycles.isdigit() or not 1 <= int(cycles) <= MAX_PAST:
                raise fail(part[i], f"'{label}' uses $past in a form that the open-source engine "
                                    f"cannot check; use $past(expression, k) with a number k "
                                    f"from 1 to {MAX_PAST}")  # fmt: skip
            if len(arguments) == 1 or cycles == "1":
                words.append(f"$past ( {inner} )")
            else:
                words.append(_shift(inner, int(cycles)))
            i = close + 1
        return " ".join(words)

    def _shift(inner: str, cycles: int) -> str:
        own = [f"{name}_{len(declared)}_{k}" for k in range(1, cycles + 1)]
        steps = " ".join(f"{a} <= {b};" for a, b in zip(own, [inner, *own], strict=False))
        declared.append(f"var type({inner}) {', '.join(own)}; "
                        f"always @({clock}) begin {steps} end ")  # fmt: skip
        return own[-1]

    text = rewrite(tokens)
    return "".join(declared), text


def _arguments(tokens: list[Token]) -> list[list[Token]]:
    """The arguments of a call, split at the commas outside brackets."""
    found: list[list[Token]] = [[]]
    depth = 0
    for token in tokens:
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        if token.text == "," and depth == 0:
            found.append([])
        else:
            found[-1].append(token)
    return found
