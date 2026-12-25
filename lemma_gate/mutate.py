"""Deterministic RTL mutants, and their tuning / held-out split.

A mutant is one edit of the text. Most change one operator. The other fault classes are found
in faults.py and are made only if the config asks for them.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from fractions import Fraction

from .classes import OPERATOR
from .faults import Edit, Faults
from .lexer import CLOSERS, OPENERS, Token, match_forward, tokenize

CATEGORIES = ("relational", "arithmetic", "bitwise", "guard", "constant")

_SWAPS = {
    "==": ("relational", "!="),
    "!=": ("relational", "=="),
    "===": ("relational", "!=="),
    "!==": ("relational", "==="),
    "<": ("relational", "<="),
    "<=": ("relational", "<"),
    ">": ("relational", ">="),
    ">=": ("relational", ">"),
    "+": ("arithmetic", "-"),
    "-": ("arithmetic", "+"),
    "*": ("arithmetic", "+"),
    "&": ("bitwise", "|"),
    "|": ("bitwise", "&"),
    "^": ("bitwise", "|"),
    "&&": ("guard", "||"),
    "||": ("guard", "&&"),
}
_ASSIGNMENTS = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", "<<<=", ">>>="}
# A statement that starts with one of these is a declaration up to "=" or ";".
_DECLARATIONS = {
    "input", "output", "inout", "logic", "wire", "reg", "bit", "byte", "int", "integer",
    "shortint", "longint", "tri", "var", "genvar", "signed", "unsigned",
}  # fmt: skip
# These statements are never mutated.
_FIXED = {
    "module", "import", "package", "parameter", "localparam", "typedef",
    "assert", "assume", "cover", "restrict", "bind",
}  # fmt: skip
_NOT_OPERANDS = {"return", "if", "else", "begin", "case", "casez", "casex", "assign", "inside"}
# A directive runs to the end of its line, and further if the line ends in a backslash.
_DIRECTIVE_LINE = re.compile(r"(?:\\\r?\n|[^\n])*")
_NUMBER = re.compile(r"(?P<head>\d*\s*'(?P<s>[sS]?)(?P<base>[bBoOdDhH])\s*)(?P<digits>\w+)")


@dataclass(frozen=True)
class Mutant:
    id: str
    file: str
    line: int
    column: int
    category: str
    original: str
    replacement: str
    start: int
    end: int
    source_sha256: str  # of the mutated file
    fault_class: str = OPERATOR
    note: str = ""  # what the edit does, if its text is too long for a report

    def apply(self, source: str) -> str:
        return source[: self.start] + self.replacement + source[self.end :]


def generate(
    source: str, file: str, classes: Iterable[str] = (OPERATOR,), multiclock: bool = False
) -> list[Mutant]:
    """Return every mutant of ``source`` that is in one of the fault classes, in source order.

    ``multiclock`` says that the clocks of the design are apart, see ``faults.Faults``.
    """
    tokens = tokenize(source)
    fixed = _fixed_tokens(tokens, source)
    nonblocking = _nonblocking(tokens)
    edits: dict[tuple[int, int, str], Edit] = {}

    def add(category: str, start: int, end: int, replacement: str, *scope: int) -> None:
        if source[start:end] != replacement:
            edit = Edit(start, end, replacement, category, (scope[0], scope[-1]))
            edits.setdefault((start, end, replacement), edit)

    for i, token in enumerate(tokens):
        if i in fixed or i in nonblocking:
            continue
        if token.kind == "number":
            after = tokens[i + 1].text if i + 1 < len(tokens) else ""
            replacement = None if after in ("'", "{", "'{") else _flip(token.text)
            if replacement:
                add("constant", token.start, token.end, replacement, i)
            continue
        if token.text in ("!", "~"):
            kind = "guard" if token.text == "!" else "bitwise"
            add(kind, token.start, token.end, "", i, i + 1)
        elif token.text in _SWAPS and i and _is_operand_end(tokens[i - 1]):
            category, replacement = _SWAPS[token.text]
            left, right = _conjuncts(tokens, i, nonblocking)
            add(category, token.start, token.end, replacement, left[0], right[1])
            if token.text == "&&":
                for first, last in (left, right):
                    add("guard", tokens[first].start, tokens[last].end, "1'b1", first, last)
        elif token.text == "if" and tokens[i + 1].text == "(":
            close = match_forward(tokens, i + 1)
            if not any(t.text == "&&" for t in _top_level(tokens[i + 2 : close])):
                first, last = i + 2, close - 1
                add("guard", tokens[first].start, tokens[last].end, "1'b1", first, last)

    wanted, found = set(classes), list(edits.values())
    if wanted != {OPERATOR}:
        found = Faults(tokens, source, fixed, nonblocking, multiclock).refine(found)
    mutants = []
    for edit in sorted(found, key=lambda e: (e.start, e.end, e.replacement)):
        if edit.fault_class not in wanted:
            continue
        start, end = edit.start, edit.end
        mutated = source[:start] + edit.replacement + source[end:]
        identity = json.dumps([file, start, end, edit.replacement, _sha(source)])
        shown = start if edit.at < 0 else edit.at
        mutants.append(
            Mutant(
                id=_sha(identity)[:12],
                file=file,
                line=source.count("\n", 0, shown) + 1,
                column=shown - (source.rfind("\n", 0, shown) + 1) + 1,
                category=edit.category,
                original=edit.original or " ".join(source[start:end].split()),
                replacement=edit.replacement,
                start=start,
                end=end,
                source_sha256=_sha(mutated),
                fault_class=edit.fault_class,
                note=edit.note,
            )
        )
    return mutants


def select(mutants: Iterable[Mutant], seed: int, limit: int) -> list[Mutant]:
    """Draw at most ``limit`` mutants. The draw depends only on the seed and the ids.

    Each fault class gets an equal share. What a small class leaves goes to the larger ones.
    """
    groups: dict[str, list[Mutant]] = defaultdict(list)
    for mutant in sorted(mutants, key=lambda m: rank(m, seed, "")):
        groups[mutant.fault_class].append(mutant)
    drawn: list[Mutant] = []
    for done, name in enumerate(sorted(groups, key=lambda name: (len(groups[name]), name))):
        drawn += groups[name][: (limit - len(drawn)) // (len(groups) - done)]
    return sorted(drawn, key=lambda m: rank(m, seed, ""))


def partition(
    mutants: Iterable[Mutant], seed: int, fraction: float, salt: str = ""
) -> tuple[list[Mutant], list[Mutant]]:
    """Split mutants into (tuning, held_out).

    The mutants are ordered by fault class, by category and then by keyed hash, and every
    n-th one is held out. So the split is reproducible, does not depend on the input
    order, and gives both sides a proportional share of each class and category.
    """
    share = Fraction(str(fraction))
    ordered = sorted(mutants, key=lambda m: (m.fault_class, m.category, rank(m, seed, salt)))
    tuning, held_out = [], []
    for k, mutant in enumerate(ordered):
        chosen = math.floor((k + 1) * share) > math.floor(k * share)
        (held_out if chosen else tuning).append(mutant)
    return by_position(tuning), by_position(held_out)


def bank_sha256(mutants: Iterable[Mutant]) -> str:
    """The commitment to a bank: a hash of every field of every mutant in it.

    The fields that an operator mutant leaves at their default are not in its record, so the
    commitments of the releases before v0.5.0 stay the same.
    """
    records = [asdict(m) for m in by_position(mutants)]
    for record in records:
        if record["fault_class"] == OPERATOR:
            del record["fault_class"], record["note"]
    return _sha(json.dumps(records, sort_keys=True, separators=(",", ":")))


def by_position(mutants: Iterable[Mutant]) -> list[Mutant]:
    return sorted(mutants, key=lambda m: (m.file, m.start, m.end, m.replacement))


def rank(mutant: Mutant, seed: int, salt: str) -> str:
    """A keyed hash: the place of a mutant in every order that is drawn by seed and salt."""
    return _sha(json.dumps([seed, salt, mutant.id]))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _is_operand_end(token: Token) -> bool:
    if token.kind == "ident":
        return token.text not in _NOT_OPERANDS
    return token.kind in ("number", "sys", "directive") or token.text in (")", "]", "}")


def _top_level(tokens: list[Token]) -> Iterable[Token]:
    depth = 0
    for token in tokens:
        depth -= token.text in CLOSERS
        if depth == 0:
            yield token
        depth += token.text in OPENERS


def _nonblocking(tokens: list[Token]) -> set[int]:
    """Indices of the "<=" tokens that assign and do not compare.

    Outside brackets, the first "<=" of a statement is an assignment, unless an
    assignment operator comes before it.
    """
    found: set[int] = set()
    depth, assigned = 0, False
    for i, token in enumerate(tokens):
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        if depth:
            continue
        if token.text in (";", "begin", "end", "else"):
            assigned = False
        elif token.text in _ASSIGNMENTS:
            assigned = True
        elif token.text == "<=" and not assigned:
            found.add(i)
            assigned = True
    return found


def _fixed_tokens(tokens: list[Token], source: str) -> set[int]:
    """Indices of tokens where a mutant would only change types, sizes or elaboration."""
    fixed: set[int] = set()
    i, depth, at_start = 0, 0, True
    while i < len(tokens):
        token, last = tokens[i], i
        if token.kind == "directive":
            line_start = source.rfind("\n", 0, token.start) + 1
            if not source[line_start : token.start].strip():
                line_end = _DIRECTIVE_LINE.match(source, token.start).end()
                while last + 1 < len(tokens) and tokens[last + 1].start < line_end:
                    last += 1
        elif token.text in _FIXED:
            last = _until(tokens, i, {";"})
        elif at_start and token.text in _DECLARATIONS:
            last = _until(tokens, i, {";", "="})
        elif token.text in ("for", "#") and tokens[i + 1].text == "(":
            last = match_forward(tokens, i + 1)
        elif token.text == "(*":
            last = match_forward(tokens, i)
        elif token.text == "[":
            close = match_forward(tokens, i)
            if any(t.text in (":", "+:", "-:") for t in _top_level(tokens[i + 1 : close])):
                last = close
        if last > i or token.kind == "directive":
            fixed.update(range(i, last + 1))
        else:
            depth += (token.text in OPENERS) - (token.text in CLOSERS)
        at_start = depth == 0 and tokens[last].text in (";", "begin", "end", ")", "*)", "else")
        i = last + 1
    return fixed


def _until(tokens: list[Token], index: int, stops: set[str]) -> int:
    depth = 0
    for i in range(index, len(tokens)):
        if depth == 0 and tokens[i].text in stops:
            return i
        depth += (tokens[i].text in OPENERS) - (tokens[i].text in CLOSERS)
    return len(tokens) - 1


def _conjuncts(tokens: list[Token], index: int, nonblocking: set[int]) -> list[tuple[int, int]]:
    """Token ranges of the two operands of the "&&" at ``index``."""
    stops = {"&&", "||", "?", ":", ",", ";", "begin", "else", "return"} | _ASSIGNMENTS

    def walk(step: int, inner: set[str], outer: set[str]) -> int:
        depth, i = 0, index + step
        while 0 <= i < len(tokens):
            text = tokens[i].text
            if depth == 0 and (text in stops or text in outer or i in nonblocking):
                break
            depth += (text in inner) - (text in outer)
            i += step
        return i - step

    left, right = walk(-1, CLOSERS, OPENERS), walk(1, OPENERS, CLOSERS)
    return [(left, index - 1), (index + 1, right)]


def _flip(literal: str) -> str | None:
    """Change a constant: invert its lowest bit, or add one to a plain integer."""
    if literal in ("'0", "'1"):
        return "'1" if literal == "'0" else "'0"
    if literal.isdigit():
        return str(int(literal) + 1)
    match = _NUMBER.fullmatch(literal)
    if not match or re.search(r"[xXzZ?]", match["digits"]):
        return None
    base = {"b": 2, "o": 8, "d": 10, "h": 16}[match["base"].lower()]
    digits = match["digits"].replace("_", "")
    value = int(digits, base) ^ 1
    spec = {2: "b", 8: "o", 10: "d", 16: "X" if digits.upper() == digits else "x"}[base]
    return match["head"] + format(value, f"0{len(digits)}{spec}")
