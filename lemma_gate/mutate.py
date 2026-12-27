"""Deterministic RTL mutants, and their tuning / held-out split.

A mutant is one edit of the text. Most change one operator. The other fault classes are found
in faults.py and are made only if the config asks for them.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from fractions import Fraction

from . import ports
from .classes import AST_KIND, OPERATOR, TEMPORAL, rule_id
from .config import ConfigError
from .faults import Edit, Faults, Traced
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
# A statement that starts with one of these is no declaration with a type of the user.
_NO_TYPE = _FIXED | {
    "alias", "always", "always_comb", "always_ff", "always_latch", "assign", "begin", "break",
    "case", "casex", "casez", "class", "clocking", "continue", "deassign", "default", "defparam",
    "disable", "do", "else", "end", "endcase", "endfunction", "endgenerate", "endinterface",
    "endmodule", "endpackage", "endtask", "export", "extern", "final", "for", "force", "foreach",
    "forever", "fork", "function", "generate", "if", "initial", "interface", "join", "let",
    "modport", "priority", "property", "release", "repeat", "return", "sequence", "specify",
    "task", "timeprecision", "timeunit", "unique", "unique0", "virtual", "void", "wait", "while",
}  # fmt: skip
_NOT_OPERANDS = {"return", "if", "else", "begin", "case", "casez", "casex", "assign", "inside"}
# A directive runs to the end of its line, and further if the line ends in a backslash.
_DIRECTIVE_LINE = re.compile(r"(?:\\\r?\n|[^\n])*")
_ADDED = re.compile(r"lemma_(now|late)_")  # see faults._register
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
    canonical: str = ""  # the hash of what the edit is, see Canonical; "" in a bounded grade
    # The security class of the logic that it changes, if that is not its own class already.
    weakness: str = ""
    # The number of the statement in its file, counted in tokens, so that no line break moves it.
    statement: int = 0

    @property
    def pointer(self) -> dict[str, str]:
        """The rule that made it and the syntax node that it edits. File and line are apart."""
        kind = AST_KIND.get(self.category, "Expression")
        if self.category == "late" and self.fault_class != TEMPORAL:
            kind = "ContinuousAssign"  # the result of a check, and no output
        return {"ast_kind": kind, "rule_id": rule_id(self.fault_class, self.category)}

    def apply(self, source: str) -> str:
        return source[: self.start] + self.replacement + source[self.end :]


def generate(
    source: str, file: str, classes: Iterable[str] = (OPERATOR,), multiclock: bool = False,
    certified: bool = False, tree: Iterable[Edit] | None = None, traced: Traced | None = None,
) -> list[Mutant]:  # fmt: skip
    """Return every mutant of ``source`` that is in one of the fault classes, in source order.

    ``multiclock`` says that the clocks of the design are apart, see ``faults.Faults``. With
    ``certified`` neither the faults nor their identifiers depend on comments, on the layout or
    on the names of internal signals, see ``Canonical``.

    ``tree`` are the faults that ast_mutate.py found in this file. They take the place of those that
    are found in the tokens. ``traced`` says which signals of the file are a lock or an access
    check, as dataflow.py finds them in the netlist.
    """
    tokens = tokenize(source)
    fixed = _fixed_tokens(tokens, source)
    nonblocking = nonblocking_tokens(tokens)
    wanted = set(classes)
    found = _operators(tokens, source, fixed, nonblocking) if tree is None else list(tree)
    if wanted != {OPERATOR}:
        faults = Faults(tokens, source, fixed, nonblocking, multiclock, certified, traced)
        found = faults.refine(found)
    canonical = Canonical(tokens, source) if certified else None
    ends = [t.start for t in tokens if t.text == ";"]

    mutants = []
    for edit in sorted(found, key=lambda e: (e.start, e.end, e.replacement)):
        if edit.fault_class not in wanted:
            continue
        start, end = edit.start, edit.end
        mutated = source[:start] + edit.replacement + source[end:]
        if canonical:
            identity = json.dumps([file, *canonical.place(start, end, edit.replacement)])
        else:
            identity = json.dumps([file, start, end, edit.replacement, _sha(source)])
        whole = _sha(identity)
        shown = start if edit.at < 0 else edit.at
        mutants.append(
            Mutant(
                id=whole[:12],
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
                canonical=whole if canonical else "",
                weakness=edit.weakness,
                statement=bisect_left(ends, shown) + 1,
            )
        )
    return mutants


def _operators(
    tokens: list[Token], source: str, fixed: set[int], nonblocking: set[int]
) -> list[Edit]:
    """The operator faults, found in the tokens."""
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
            replacement = None if after in ("'", "{", "'{") else flip(token.text)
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
    return list(edits.values())


class Canonical:
    """A source as its compiler sees it: its tokens, with a number for each internal signal.

    The identifier of a mutant decides whether it is drawn, and into which split. If it came from
    the text, a new comment would change the grade.
    """

    def __init__(self, tokens: list[Token], source: str):
        self._starts = [t.start for t in tokens]
        self._ends = [t.end for t in tokens]
        internal = internal_signals(tokens, source)
        self._numbers: dict[str, str] = {}
        for k, token in enumerate(tokens):
            if token.text in internal and not _is_field(tokens, k):
                self._numbers.setdefault(token.text, f"signal {len(self._numbers)}")
        self._sha = _sha(json.dumps(self._words(tokens)))

    def _words(self, tokens: list[Token]) -> list[str]:
        """The registers that a fault adds have names made of the one that they stand behind."""
        words = []
        for k, token in enumerate(tokens):
            added = _ADDED.match(token.text)
            head, name = (added[0], token.text[added.end() :]) if added else ("", token.text)
            words.append(
                token.text if _is_field(tokens, k) else head + self._numbers.get(name, name)
            )
        return words

    def place(self, start: int, end: int, replacement: str) -> list:
        """What an edit is: where it stands among the tokens, and what it writes there."""
        first, last = bisect_left(self._starts, start), bisect_right(self._ends, end)
        return [self._sha, first, last, self._words(tokenize(replacement))]


def internal_signals(tokens: list[Token], source: str) -> set[str]:
    """The names that a declaration in the body of a module gives to a net, a variable, a type or a
    value of an enum. The fields of a struct are left out: they say what a part of a word is."""
    found: set[str] = set()
    named: set[str] = set()
    for name in {
        tokens[k + 1 + (tokens[k + 1].text in ("automatic", "static"))].text
        for k in range(len(tokens) - 2) if tokens[k].text == "module"
    }:  # fmt: skip
        try:
            named |= ports.port_names(source, name)
        except ConfigError:
            continue
    depth, fresh = 0, False
    for i, token in enumerate(tokens):
        if fresh and depth == 0:
            found |= set(_declared(tokens, i))
            if token.text == "typedef":
                found |= set(_type(tokens, i))
            elif token.text == "enum":
                found |= set(_values(tokens, i))
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        fresh = token.text in (";", "begin", "end", "endfunction", "endtask", "generate") or (
            token.text == ")" and depth == 0
        )
        if token.text == ":" and i and tokens[i - 1].text == "begin":
            fresh = False
        elif i > 1 and tokens[i - 1].text == ":" and tokens[i - 2].text in ("begin", "end"):
            fresh = True
    return found - named


def _declared(tokens: list[Token], i: int) -> Iterator[str]:
    """The names that the statement at token ``i`` declares, or none if it is no declaration."""
    k, typed = i, False
    if i + 3 >= len(tokens):  # the end of a file declares nothing
        return
    while tokens[k].text in ("var", "static", "automatic", "const"):
        k += 1
    if tokens[k].text in _DECLARATIONS - {"input", "output", "inout"}:
        k, typed = k + 1, True
        while tokens[k].text in ("signed", "unsigned", "logic", "reg", "bit"):
            k += 1
    elif tokens[k].text in ("enum", "struct", "union"):
        while tokens[k].text != "{" and k + 1 < len(tokens):
            k += 1
        k, typed = match_forward(tokens, k) + 1, True
    elif tokens[k].kind == "ident" and tokens[k].text not in _NO_TYPE:
        k += 3 if tokens[k + 1].text == "::" else 1
        typed = False
    else:
        return
    while k < len(tokens) and tokens[k].text == "[":
        k = match_forward(tokens, k) + 1
    if k + 1 < len(tokens) and typed and tokens[k + 1].kind == "ident":
        k += 1  # ``wire state_t next;``
    depth, name = 0, k
    while k + 1 < len(tokens) and tokens[k].text != ";":
        text = tokens[k].text
        if depth == 0 and k == name:
            if tokens[k].kind != "ident" or tokens[k + 1].text not in (";", ",", "=", "["):
                return
            yield text
        depth += (text in OPENERS) - (text in CLOSERS)
        if depth == 0 and text == ",":
            name = k + 1
        k += 1


def _type(tokens: list[Token], i: int) -> Iterator[str]:
    """``typedef enum logic {Idle, Busy} state_e;`` declares three names."""
    end = next((k for k in range(i, len(tokens)) if tokens[k].text == ";"), i)
    while end > i and tokens[i].text not in ("enum", "struct", "union", ";"):
        i += 1
    if tokens[i].text in ("struct", "union"):
        end = match_forward(tokens, next(k for k in range(i, end) if tokens[k].text == "{")) + 2
    if tokens[i].text == "enum":
        yield from _values(tokens, i)
    if end < len(tokens) and tokens[end].text == ";" and tokens[end - 1].kind == "ident":
        yield tokens[end - 1].text


def _values(tokens: list[Token], i: int) -> Iterator[str]:
    start = next((k for k in range(i, len(tokens)) if tokens[k].text in ("{", ";")), i)
    if tokens[start].text != "{":
        return
    k, end = start, match_forward(tokens, start)
    while k < end:
        if tokens[k].text in ("{", ",") and tokens[k + 1].kind == "ident":
            yield tokens[k + 1].text
        k = match_forward(tokens, k) + 1 if k > start and tokens[k].text in OPENERS else k + 1


def _is_field(tokens: list[Token], k: int) -> bool:
    """A name after a dot, or a key in ``'{lock: 1'b0}``. It belongs to a type or to a port."""
    if k and tokens[k - 1].text in (".", "::"):
        return True
    return (
        0 < k < len(tokens) - 1 and tokens[k + 1].text == ":" and tokens[k - 1].text in ("'{", ",")
    )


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
    mutants: Iterable[Mutant], seed: int, fraction: float, salt: str = "",
    families: Iterable[str] = (),
) -> tuple[list[Mutant], list[Mutant]]:  # fmt: skip
    """Split mutants into (tuning, held_out).

    The mutants are ordered by fault class, by category and then by keyed hash, and every
    n-th one is held out. So the split is reproducible, does not depend on the input
    order, and gives both sides a proportional share of each class and category. The classes in
    ``families`` are held out as a whole.
    """
    share, families, mutants = Fraction(str(fraction)), set(families), list(mutants)
    whole = [m for m in mutants if m.fault_class in families]
    mutants = [m for m in mutants if m.fault_class not in families]
    ordered = sorted(mutants, key=lambda m: (m.fault_class, m.category, rank(m, seed, salt)))
    tuning, held_out = [], []
    for k, mutant in enumerate(ordered):
        chosen = math.floor((k + 1) * share) > math.floor(k * share)
        (held_out if chosen else tuning).append(mutant)
    return by_position(tuning), by_position([*held_out, *whole])


def draw_families(
    mutants: Iterable[Mutant], seed: int, salt: str, count: int, named: Iterable[str]
) -> list[str]:
    """So many fault classes that have a mutant and are not named yet, drawn by the salt."""
    left = {m.fault_class for m in mutants} - set(named)
    ordered = sorted(left, key=lambda c: _sha(f"{salt}:{seed}:family:{c}"))
    return ordered[: min(count, len(left) - 1)]


def bank_sha256(mutants: Iterable[Mutant]) -> str:
    """The commitment to a bank: a hash of every field of every mutant in it.

    The fields that an operator mutant leaves at their default are not in its record, so the
    commitments of the releases before v0.5.0 stay the same.

    In a certified grade it is a hash of what each mutant is, and not of the text around it. A new
    comment in the RTL then leaves a hold-out that was declared before as it is.
    """
    mutants = by_position(mutants)
    if any(m.canonical for m in mutants):
        records = sorted([m.canonical, m.fault_class, m.category] for m in mutants)
        return _sha(json.dumps(records, separators=(",", ":")))
    records = [asdict(m) for m in mutants]
    for record in records:
        del record["canonical"], record["weakness"], record["statement"]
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


def nonblocking_tokens(tokens: list[Token]) -> set[int]:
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


def flip(literal: str) -> str | None:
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
