"""Constant expressions in delays: ``##(LATENCY + 1)``, ``b [*N]``, ``$past(q, pkg::DEPTH)``.

The values of the names come from slang, after elaboration (switch.py). Here only the arithmetic
around them is done, on numbers that are not negative.

SystemVerilog computes with the width of the operands: with two parameters of two bits, 3 + 1 is 0.
So each step keeps the width and the sign that IEEE 1800 gives it, and a result that would not fit
gives no answer. A delay without an answer is refused. It is never rounded or guessed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from .lexer import Token

_NUMBER = re.compile(r"(?:(\d+)\s*)?'(s?)([bodh])\s*([0-9a-f_]+)", re.IGNORECASE)
_BASES = {"b": 2, "o": 8, "d": 10, "h": 16}
_INT = (32, True)
# From weak to strong, as in table 11-2 of IEEE 1800.
_LEVELS = (("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="), ("<", "<=", ">", ">="),
           ("<<", ">>"), ("+", "-"), ("*", "/", "%"), ("**",))  # fmt: skip
_LOGIC = {"||", "&&", "==", "!=", "<", "<=", ">", ">="}
_CASTS = {"int": _INT, "unsigned": (32, False), "integer": _INT}


@dataclass(frozen=True)
class Constant:
    """A value with its width. ``value`` is None if the name has several, see ``others``."""

    value: int | None
    width: int = 32
    signed: bool = True
    others: tuple[str, ...] = ()  # "2 in u_a", "3 in u_b"

    @property
    def fits(self) -> bool:
        limit = 1 << (self.width - self.signed)
        return self.value is not None and 0 <= self.value < limit


class NoValue(ValueError):
    """The expression is no constant that this module can work out."""


class Differs(NoValue):
    """A name has another value in each instance."""


Names = Mapping[str, Constant]


def number(text: str) -> Constant | None:
    """``12``, ``8'hff`` or ``32'd3`` with its width. One with x or z has no value."""
    plain = text.replace("_", "")
    if plain.isdigit():
        return Constant(int(plain))
    found = _NUMBER.fullmatch(text.strip())
    if not found:
        return None
    width, signed, base, digits = found.groups()
    try:
        value = int(digits.replace("_", ""), _BASES[base.lower()])
    except ValueError:
        return None
    return Constant(value, int(width or 32), bool(signed))


def evaluate(tokens: list[Token], names: Names) -> int:
    """The value of a constant expression, or NoValue with the reason."""
    reader = _Reader(tokens, names)
    found = reader.choice()
    if reader.at != len(tokens):
        raise NoValue(f"'{tokens[reader.at].text}' cannot be read here")
    assert found.value is not None
    return found.value


class _Reader:
    def __init__(self, tokens: list[Token], names: Names):
        self.tokens, self.names, self.at = tokens, names, 0

    def _word(self, ahead: int = 0) -> str:
        at = self.at + ahead
        return self.tokens[at].text if at < len(self.tokens) else ""

    def _take(self, expected: str = "") -> str:
        word = self._word()
        if not word or (expected and word != expected):
            raise NoValue(f"'{expected or 'a value'}' is missing")
        self.at += 1
        return word

    def choice(self) -> Constant:
        condition = self._binary(0)
        if self._word() != "?":
            return condition
        self._take()
        yes = self.choice()
        self._take(":")
        no = self.choice()
        chosen = yes if condition.value else no
        return self._made(chosen.value, max(yes.width, no.width), yes.signed or no.signed)

    def _binary(self, level: int) -> Constant:
        if level == len(_LEVELS):
            return self._unary()
        left = self._binary(level + 1)
        while self._word() in _LEVELS[level]:
            operator = self._take()
            left = self._result(operator, left, self._binary(level + 1))
        return left

    def _result(self, operator: str, a: Constant, b: Constant) -> Constant:
        x, y = a.value, b.value
        assert x is not None and y is not None
        if operator in _LOGIC:
            truth = {"||": bool(x or y), "&&": bool(x and y), "==": x == y, "!=": x != y,
                     "<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[operator]  # fmt: skip
            return Constant(int(truth), 1, False)
        if operator in ("/", "%") and y == 0:
            raise NoValue("it divides by zero")
        if operator in ("<<", ">>", "**"):
            if y > 64:
                raise NoValue("it is out of range")
            made = {"<<": x << y, ">>": x >> y, "**": x**y}[operator]
            return self._made(made, a.width, a.signed)
        made = {"+": x + y, "-": x - y, "*": x * y, "|": x | y, "^": x ^ y, "&": x & y,
                "/": x // (y or 1), "%": x % (y or 1)}[operator]  # fmt: skip
        return self._made(made, max(a.width, b.width), a.signed or b.signed)

    def _made(self, value: int | None, width: int, signed: bool) -> Constant:
        found = Constant(value, width, signed)
        if not found.fits:
            raise NoValue(f"{value} does not fit into its {width} bits")
        return found

    def _unary(self) -> Constant:
        word = self._word()
        if word == "+":
            self._take()
            return self._unary()
        if word == "!":
            self._take()
            return Constant(int(not self._unary().value), 1, False)
        if word == "(":
            self._take()
            inner = self.choice()
            self._take(")")
            return inner
        if word == "$clog2":
            self._take()
            self._take("(")
            value = self.choice().value
            self._take(")")
            return Constant(max((value or 0) - 1, 0).bit_length())
        if word in _CASTS and self._word(1) == "'" and self._word(2) == "(":
            self.at += 3
            inner = self.choice()
            self._take(")")
            return self._made(inner.value, *_CASTS[word])
        return self._name_or_number()

    def _name_or_number(self) -> Constant:
        word = self._take()
        if self._word() == "::":
            self._take()
            word = f"{word}::{self._take()}"
        known = number(word) or self.names.get(word)
        if known is None:
            raise NoValue(f"{word} is no constant with a value")
        if known.others:
            raise Differs(f"{word} is {' and '.join(known.others)}")
        if not known.fits:
            raise NoValue(f"{word} has the value {known.value}")
        return known
