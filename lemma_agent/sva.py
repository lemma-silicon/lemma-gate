"""Edits to a proposal: read it from an answer, list its properties, remove some."""

from __future__ import annotations

import re

from lemma_gate.lexer import match_forward, tokenize


def extract(answer: str) -> str:
    """The SystemVerilog block of an answer, or "" if there is none."""
    blocks = re.findall(r"```(?:systemverilog|verilog|sv)\s*\n(.*?)```", answer, re.DOTALL)
    return max(blocks, key=len) if blocks else ""


def _statements(source: str) -> dict[str, tuple[int, int]]:
    """{label: (start, end)} of every labelled concurrent assertion and cover."""
    tokens = tokenize(source)
    found = {}
    for i in range(2, len(tokens) - 2):
        if tokens[i].text not in ("assert", "cover") or tokens[i + 1].text != "property":
            continue
        if tokens[i - 1].text != ":" or tokens[i - 2].kind != "ident":
            continue
        end = match_forward(tokens, i + 2)
        while tokens[end].text != ";":
            end += 1
        found[tokens[i - 2].text] = (tokens[i - 2].start, tokens[end].end)
    return found


def labels(source: str) -> set[str]:
    return set(_statements(source))


def kinds(source: str) -> dict[str, str]:
    """{label: "assert" or "cover"}."""
    return {
        name: "assert" if re.match(r"\w+\s*:\s*assert\b", source[start:end]) else "cover"
        for name, (start, end) in _statements(source).items()
    }


def remove(source: str, names: set[str]) -> str:
    """Delete the named properties. The other lines keep their numbers."""
    for name, (start, end) in sorted(_statements(source).items(), key=lambda s: -s[1][0]):
        if name in names:
            source = source[:start] + "\n" * source.count("\n", start, end) + source[end:]
    return source
