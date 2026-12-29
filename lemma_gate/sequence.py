"""Registers that an assertion needs besides its sequences: ``$past(e, k)`` and ``disable iff``.

The sequences themselves are in sva_nfa.py. Like everything that the lowering accepts, both are
compared with Verilator in tests/test_lowering_semantics.py.
"""

from __future__ import annotations

from collections.abc import Callable

from .lexer import CLOSERS, OPENERS, Token, match_forward

MAX_PAST = 8  # cycles, in $past(e, k)

Fail = Callable[[Token, str], Exception]


def _text(tokens: list[Token]) -> str:
    return " ".join(t.text for t in tokens)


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
