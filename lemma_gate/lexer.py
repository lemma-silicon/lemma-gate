"""A small SystemVerilog lexer.

It is not a parser. It finds token boundaries, so that the mutation generator,
the SVA lowering and the portability linter never match text that is inside a
comment or a string.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass


class LexError(ValueError):
    """The source holds text that is not a SystemVerilog token."""


@dataclass(frozen=True)
class Token:
    kind: str  # ident | sys | number | string | directive | op
    text: str
    start: int
    line: int

    @property
    def end(self) -> int:
        return self.start + len(self.text)


# Longest first, so that "|->" is never read as "|" and "->".
_OPERATORS = [
    "<<<=", ">>>=", "|->", "|=>", "<->", "===", "!==", "==?", "!=?", "<<<", ">>>", "<<=",
    ">>=", "[->", "#-#", "#=#", "&&&", "->>", "::", "++", "--", "+=", "-=", "*=",
    "/=", "%=", "&=", "|=", "^=", "==", "!=", "<=", ">=", "&&", "||", "**",
    "~&", "~|", "~^", "^~", "<<", ">>", "->", "+:", "-:", "##", "[*", "[=",
    "[+", "(*", "*)", "'{", ":=", ":/", ".*", "@@", "=>", "*>",
]  # fmt: skip

_TOKEN = re.compile(
    r"""
    (?P<skip>[\s\ufeff]+|\\\r?\n|//[^\n]*|/\*.*?\*/)
  | (?P<string>"(?:\\.|[^"\\])*")
  | (?P<number>(?:\d[\d_]*\s*)?'[sS]?[bBoOdDhH]\s*[0-9a-fA-FxXzZ?_]+
             | '[01xXzZ](?![\w'])
             | \d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d+)?(?:fs|ps|ns|us|ms|s)?(?!\w))
  | (?P<directive>`\w+|``|`\\?")
  | (?P<sys>\$\w+)
  | (?P<ident>[A-Za-z_][\w$]*|\\\S+)
  | (?P<op>"""
    # A comment can follow a colon at once: ``a ? b :/* c */ d`` has no ":/" in it.
    + "|".join(
        re.escape(op) + (r"(?![/*])" if op.endswith("/") else "")
        for op in sorted(_OPERATORS, key=len, reverse=True)
    )
    + r"""|[-+*/%&|^~!<>=?:;,.()\[\]{}@\#'$])
    """,
    re.VERBOSE | re.DOTALL,
)

OPENERS = {"(", "[", "{", "'{", "(*", "[*", "[=", "[->", "[+"}
CLOSERS = {")", "]", "}", "*)"}


def tokenize(source: str) -> list[Token]:
    """Return the tokens of ``source``, without comments and white space."""
    newlines = [m.start() for m in re.finditer("\n", source)]
    tokens: list[Token] = []
    pos = 0
    while pos < len(source):
        # "@(*)" and "(*)" are sensitivity lists, not attributes.
        star = re.compile(r"\(\s*\*\s*\)").match(source, pos)
        match = None if star else _TOKEN.match(source, pos)
        if star:
            line = bisect_right(newlines, pos) + 1
            tokens.append(Token("op", star.group(), pos, line))
            pos = star.end()
            continue
        if match is None:
            line = bisect_right(newlines, pos) + 1
            raise LexError(f"line {line}: cannot read {source[pos : pos + 10]!r}")
        kind = match.lastgroup or ""
        if kind != "skip":
            tokens.append(Token(kind, match.group(), pos, bisect_right(newlines, pos) + 1))
        pos = match.end()
    return tokens


def match_forward(tokens: list[Token], index: int) -> int:
    """Return the index of the token that closes the bracket at ``index``."""
    depth = 0
    for i in range(index, len(tokens)):
        if tokens[i].text in OPENERS:
            depth += 1
        elif tokens[i].text in CLOSERS:
            depth -= 1
            if depth == 0:
                return i
    raise LexError(f"line {tokens[index].line}: unbalanced {tokens[index].text!r}")
