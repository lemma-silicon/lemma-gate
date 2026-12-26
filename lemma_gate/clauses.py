"""Change one clause of a proven assertion, so that the assertion asks for more.

An assertion that is proven can still hold a clause that does nothing. Such a clause is found by
taking it away in the direction that makes the property stronger, and by asking again:

    en && start && !clr |=> state == Run        a condition of the trigger is dropped
    valid |-> !busy || ack                      an alternative of the answer is dropped
    req |-> ##[1:8] gnt                         the window is made shorter
    full |-> count >= 14                        a bound is made tighter
    disable iff (!rst_n || clr)                 a reason to look away is dropped

If the stronger property is still proven, the clause is dead: the design keeps a promise that the
assertion does not ask for, and a fault that breaks only this promise is not noticed. The stronger
property can be used as it is.

The other direction says nothing. A property without a part of its answer is weaker, so it holds
whenever the original does. And a condition that is inverted instead of dropped gives the same
result as one that is dropped: the property is proven where the condition is true, so it holds
where it is false exactly if it holds without it. Kupferman and Vardi, "Vacuity detection in
temporal model checking" (STTT 2003), give the general argument.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace

from .lexer import CLOSERS, OPENERS, Token, match_forward
from .lowering import Parsed, parsed

PREFIX = "lemma_cf_"
# Kinds of variants, and what a dead clause of that kind means. {clause} is its text.
CONDITION, ALTERNATIVE, WINDOW = "condition", "alternative", "window"
BOUND, BRANCH, DISABLE, CASE = "bound", "branch", "disable", "case"
MEANING = {
    CONDITION: "the condition `{clause}` can be dropped from the trigger",
    ALTERNATIVE: "the alternative `{clause}` is never needed",
    WINDOW: "the window `{clause}` is wider than the design needs",
    BOUND: "the bound `{clause}` can be tighter",
    BRANCH: "the branch `{clause}` is never needed",
    DISABLE: "the property also holds while `{clause}` is true, and it looks away then",
    CASE: "the case `{clause}` of the trigger never happens",
}
_ONE = "1'b1"
_ALL = ("'0", "'1")  # every bit of a branch, whatever its width
_EXCLUSIVE = ("^", "^~", "~^")
_CONSTANT = re.compile(r"\d*'?[bdhoBDHO]?[01]+")
_TIGHTER = {"<=": "<", ">=": ">"}
_LOOSER = {"<": "<=", ">": ">="}
_SIZED = {"~", "!", "&&", "||", "->", "<->", "inside"}  # and the comparisons, see below
_COMPARISONS = {"==", "!=", "===", "!==", "<", "<=", ">", ">=", "==?", "!=?"}
_SIZED |= _COMPARISONS
_UNARY_AFTER = {
    "(", "[", "{", "'{", ",", "?", ":", "=", "!", "~", "&&", "||", "&", "|", "^", "+", "-", "*",
    "/", "%", "->", "<->", "~^", "^~", "<<", ">>", "<<<", ">>>", *_COMPARISONS,
}  # fmt: skip


@dataclass(frozen=True)
class Variant:
    """An assertion with one clause changed. ``text`` is the property with its clock."""

    name: str
    assertion: str
    file: str
    line: int
    kind: str
    clause: str
    text: str

    @property
    def cover(self) -> bool:
        """True if the question is whether something can happen, and not whether it holds."""
        return self.kind == CASE

    @property
    def meaning(self) -> str:
        return MEANING[self.kind].format(clause=self.clause)


@dataclass(frozen=True)
class Edit:
    kind: str
    clause: str
    tokens: list[Token]
    widths: bool = False  # the change can give a bitwise operator another number of bits


# ------------------------------------------------------------------ Variants of a file


def variants(source: str, file: str, resets: frozenset[str]) -> list[Variant]:
    """Every variant of every assertion of one file, in the order of the source.

    The names are not set yet. ``resets`` are the names of the resets: a clause that only reads a
    reset is not worth a question.
    """
    text, statements = parsed(source, file)
    found: list[Variant] = []
    for item in statements:
        if item.directive != "assert":
            continue
        seen = {_joined(item.content)}
        for edit, off in _edits(item, text, resets):
            iff = f"disable iff ({_joined(off)}) " if off else ""
            body = _joined(edit.tokens)
            if edit.kind != DISABLE:
                if body in seen:
                    continue
                seen.add(body)
            whole = f"@({item.clock}) {iff}{body}"
            found.append(Variant("", item.label, file, item.line, edit.kind, edit.clause, whole))
    return found


def with_variants(source: str, file: str, chosen: list[Variant]) -> str:
    """The source with each variant behind the assertion that it comes from, on its line."""
    text, statements = parsed(source, file)
    out, copied = [], 0
    for item in statements:
        out.append(text[copied : item.stop])
        copied = item.stop
        out += [
            f" {v.name}: {'cover' if v.cover else 'assert'} property ({v.text});"
            for v in chosen
            if (v.assertion, v.file, v.line) == (item.label, file, item.line)
        ]
    return "".join([*out, text[copied:]])


def choose(found: list[Variant], most: int) -> list[Variant]:
    """At most ``most`` of them, taken in turns so that each assertion gets its share."""
    by_assertion: dict[tuple[str, str], list[Variant]] = {}
    for item in found:
        by_assertion.setdefault((item.file, item.assertion), []).append(item)
    turns = [
        (turn, order, item)
        for order, group in enumerate(by_assertion.values())
        for turn, item in enumerate(group)
    ]
    kept = {id(item) for _, _, item in sorted(turns, key=lambda t: t[:2])[:most]}
    chosen = [item for item in found if id(item) in kept]
    return [replace(item, name=f"{PREFIX}{k}") for k, item in enumerate(chosen)]


def _edits(item: Parsed, source: str, resets: frozenset[str]) -> Iterator[tuple[Edit, list[Token]]]:
    """(edit, disable condition) of one assertion."""
    look = _Clauses(source, resets)
    arrow = next((k for k, t in _outside(item.content) if t.text in ("|->", "|=>")), None)
    if arrow is None:
        for edit in look.sequence(item.content, 0):
            yield edit, item.off
    else:
        left, right = item.content[:arrow], item.content[arrow + 1 :]
        for edit in look.sequence(left, 1):
            if edit.kind == CASE:  # a question about the trigger alone
                yield edit, item.off
            else:
                yield replace(edit, tokens=[*edit.tokens, *item.content[arrow:]]), item.off
        for edit in look.sequence(right, 0):
            if edit.kind != CASE:
                yield replace(edit, tokens=[*item.content[: arrow + 1], *edit.tokens]), item.off
    for clause, off in look.disable(item.off):
        yield Edit(DISABLE, clause, item.content), off


# ------------------------------------------------------------- Clauses of an expression


class _Clauses:
    """Finds the edits. ``want`` is the value that makes the property stronger if a part of the
    expression has it: 1 in a trigger, 0 in an answer. Below ``!`` it is the other one. None means
    that neither does, as below ``==``. A clause is then left out as if it were not written, and
    the property has to hold in both forms, which asks for more in any case.
    """

    def __init__(self, source: str, resets: frozenset[str]):
        self._source, self._resets = source, resets

    def show(self, tokens: list[Token]) -> str:
        """The clause as the user wrote it, on one line."""
        if not tokens:
            return ""
        return " ".join(self._source[tokens[0].start : tokens[-1].end].split())

    def _worth(self, tokens: list[Token]) -> bool:
        names = {t.text for t in tokens if t.kind == "ident"}
        constant = len(tokens) == 1 and tokens[0].kind == "number"
        return bool(tokens) and not constant and not (names and names <= self._resets)

    # -------------------------------------------------------------------- Sequences

    def sequence(self, tokens: list[Token], want: int) -> Iterator[Edit]:
        """The edits of one side of an implication, with or without delays."""
        if _wrapped(tokens) and any(t.text == "##" for t in tokens):
            for edit in self.sequence(tokens[1:-1], want):
                yield _around(tokens[:1], edit, tokens[-1:])
            return
        start = 0
        for k, delay in [*_delays(tokens), (len(tokens), 0)]:
            part = tokens[start:k]
            repeat = next((n for n, t in _outside(part) if t.text == "[*"), len(part))
            item, times = part[:repeat], part[repeat:]
            for edit in self._element(item, want):
                inner = edit.tokens
                if times and len(inner) > 1 and not _wrapped(inner):
                    inner = [_op("("), *inner, _op(")")]
                yield Edit(edit.kind, edit.clause, [*tokens[:start], *inner, *times, *tokens[k:]])
            start = k + delay
            if not want and delay == 6:  # ## [ m : n ]
                yield from self._window(tokens, k)

    def _element(self, tokens: list[Token], want: int) -> Iterator[Edit]:
        if not tokens:
            return
        if want and not _conjunction(_bare(tokens)) and self._worth(tokens):
            yield Edit(CONDITION, self.show(tokens), [_number(_ONE)])
        for edit in self.expression(tokens, want):
            unsure = edit.widths and edit.kind not in (BOUND, CASE)
            yield _both(tokens, edit, want) if unsure else edit

    def _window(self, tokens: list[Token], at: int) -> Iterator[Edit]:
        low, high = tokens[at + 2], tokens[at + 4]
        if not (low.text.isdigit() and high.text.isdigit()) or int(low.text) >= int(high.text):
            return
        clause = self.show(tokens[at : at + 6])
        for place, value in ((at + 4, int(high.text) - 1), (at + 2, int(low.text) + 1)):
            changed = [*tokens]
            changed[place] = _number(str(value))
            yield Edit(WINDOW, clause, changed)

    # ------------------------------------------------------------------ Expressions

    def expression(self, tokens: list[Token], want: int | None) -> Iterator[Edit]:
        if len(tokens) < 2:
            return
        if _wrapped(tokens):
            for edit in self.expression(tokens[1:-1], want):
                yield _around(tokens[:1], edit, tokens[-1:])
            return
        # From the operator that binds least to the one that binds most, as in IEEE 1800.
        arrow, question = _arrow(tokens), _find(tokens, "?")
        if arrow is not None and question is not None:
            return  # slang and Verilator do not agree on which part of `a ? b : c -> d` is which
        if arrow is not None:
            if tokens[arrow].text == "->":
                yield from self._implies(tokens, arrow, want)
            else:
                yield from self._leaf(tokens, want)
            return
        if question is not None:
            widths = any(t.text == "~" for t in tokens)
            for edit in self._ternary(tokens, question, want):
                yield replace(edit, widths=edit.widths or widths)
            return
        for operator in ("||", "&&", "|", *_EXCLUSIVE, "&"):
            parts = _split(tokens, operator)
            if len(parts) == 1:
                continue
            if operator in _EXCLUSIVE:
                yield from self._leaf(tokens, want)
            else:
                yield from self._joined(parts, operator, want)
            return
        if tokens[0].text in ("!", "~") and _operand(tokens, 1) == len(tokens):
            flipped = None if want is None else 1 - want
            for edit in self.expression(tokens[1:], flipped):
                if edit.kind != CASE:
                    changed = _around(tokens[:1], edit, [])
                    yield replace(changed, widths=edit.widths or tokens[0].text == "~")
            return
        if tokens[0].text == "$past" and match_forward(tokens, 1) == len(tokens) - 1:
            end = next((k for k, t in _outside(tokens[2:-1]) if t.text == ","), len(tokens) - 3)
            for edit in self.expression(tokens[2 : 2 + end], want):
                yield _around(tokens[:2], edit, tokens[2 + end :])
            return
        yield from self._leaf(tokens, want)

    def _ternary(self, tokens: list[Token], question: int, want: int | None) -> Iterator[Edit]:
        colon, open_ = len(tokens), 0
        for k, token in _outside(tokens):
            if k > question:
                open_ += token.text == "?"
                if token.text == ":":
                    if not open_:
                        colon = k
                        break
                    open_ -= 1
        test, first = tokens[: question + 1], tokens[question + 1 : colon]
        second = tokens[colon + 1 :]
        if not second:
            return
        if want is None:
            yield Edit(BRANCH, self.show(second), first)
            yield Edit(BRANCH, self.show(first), second)
        else:
            constant = [_number(_ALL[want])]
            for part, changed in (
                (first, [*test, *constant, *tokens[colon:]]),
                (second, [*tokens[: colon + 1], *constant]),
            ):
                if self._worth(part):
                    yield Edit(BRANCH, self.show(part), changed)
        for edit in self.expression(first, want):
            yield _around(test, edit, tokens[colon:])
        for edit in self.expression(second, want):
            yield _around(tokens[: colon + 1], edit, [])

    def _implies(self, tokens: list[Token], arrow: int, want: int | None) -> Iterator[Edit]:
        left, right = tokens[:arrow], tokens[arrow + 1 :]
        if want != 1 and self._worth(left):
            yield Edit(ALTERNATIVE, self.show(left), right)
        flipped = None if want is None else 1 - want
        for edit in self.expression(left, flipped):
            yield _around([], edit, tokens[arrow:])
        for edit in self.expression(right, want):
            yield _around(tokens[: arrow + 1], edit, [])

    def _joined(self, parts: list[list[Token]], operator: str, want: int | None) -> Iterator[Edit]:
        """``a && b`` or ``a || b``, also in the form with one sign."""
        both = operator in ("&&", "&")
        between = [_op(operator)]
        # `~a & b` has as many bits as the wider one, and `a && b` below `&` has one. A change that
        # makes the other operand wider or narrower also changes the bits that `~` sets.
        widths = operator in ("&", "|") and any(t.text in _SIZED for p in parts for t in p)

        def join(items: list[list[Token]]) -> list[Token]:
            joined: list[Token] = []
            for item in items:
                joined += [*(between if joined else []), *item]
            return joined

        for k, part in enumerate(parts):
            before, after = parts[:k], parts[k + 1 :]
            if (want is None or want == both) and self._worth(part):
                kind = CONDITION if both else ALTERNATIVE
                yield Edit(kind, self.show(part), join([*before, *after]), widths)
            elif want == 1 and not both and self._worth(part):
                # Does this case of the trigger ever happen?
                yield Edit(CASE, self.show(part), part)
            for edit in self.expression(part, want):
                alone = edit.kind == CASE and not both
                changed = edit.tokens if alone else join([*before, edit.tokens, *after])
                yield replace(edit, tokens=changed, widths=edit.widths or widths)

    def _leaf(self, tokens: list[Token], want: int | None) -> Iterator[Edit]:
        """An expression without a logic operator outside of brackets, or one with ``^``."""
        compared = [k for k, t in _outside(tokens) if t.text in _COMPARISONS]
        inside = _find(tokens, "inside")
        alone = _arrow(tokens) is None and all(len(_split(tokens, o)) == 1 for o in _EXCLUSIVE)
        listed = inside is not None and match_forward(tokens, inside + 1) == len(tokens) - 1
        if inside is not None and listed and alone and not compared and want is not None:
            members = _split(tokens[inside + 2 : -1], ",")
            for k, member in enumerate(members if len(members) > 1 else []):
                left = [m for n, m in enumerate(members) if n != k]
                joined = [t for n, m in enumerate(left) for t in ([_op(",")] * (n > 0) + m)]
                kind, kept = (CASE, member) if want else (ALTERNATIVE, joined)
                yield Edit(kind, self.show(member), [*tokens[: inside + 2], *kept, tokens[-1]])
            return
        if len(compared) == 1 and alone and inside is None and want is not None:
            k = compared[0]
            other = (_LOOSER if want else _TIGHTER).get(tokens[k].text)
            zero = tokens[k].text == ">" and tokens[-1].text == "0"  # as if it was dropped
            if other and not zero:
                yield Edit(BOUND, self.show(tokens), [*tokens[:k], _op(other), *tokens[k + 1 :]])
        # Below an operator that compares or computes, a clause in parentheses is left out.
        k = 0
        while k < len(tokens):
            if tokens[k].text != "(":
                k = match_forward(tokens, k) + 1 if tokens[k].text in OPENERS else k + 1
                continue
            close = match_forward(tokens, k)
            called = k > 0 and (tokens[k - 1].kind in ("ident", "sys") or tokens[k - 1].text == "'")
            if not called:
                for edit in self.expression(tokens[k + 1 : close], None):
                    changed = _around(tokens[: k + 1], edit, tokens[close:])
                    yield changed if want is None else _both(tokens, changed, want)
            k = close + 1

    # ---------------------------------------------------------------------- Disable

    def disable(self, tokens: list[Token]) -> Iterator[tuple[str, list[Token]]]:
        """(clause, condition without it) for each reason to look away besides the reset."""
        around: tuple[list[Token], list[Token]] = [], []
        while tokens:
            close = match_forward(tokens, 0) if tokens[0].text == "(" else -1
            rest = [t.text for t in tokens[close + 1 :]]
            if close < 0 or (rest and rest not in (["!==", "'0"], ["!=", "'0"], ["!==", "1'b0"])):
                break
            around = [*around[0], tokens[0]], [*tokens[close:], *around[1]]
            tokens = tokens[1:close]
        for operator in ("||", "|"):
            parts = _split(tokens, operator)
            if len(parts) == 1:
                continue
            for k, part in enumerate(parts):
                if not self._worth(part):
                    continue
                left = [p for n, p in enumerate(parts) if n != k]
                joined = [t for n, p in enumerate(left) for t in ([_op(operator)] * (n > 0) + p)]
                yield self.show(part), [*around[0], *joined, *around[1]]
            return


# ----------------------------------------------------------------------------- Tokens


def _op(text: str) -> Token:
    return Token("op", text, 0, 0)


def _number(text: str) -> Token:
    return Token("number", text, 0, 0)


def _around(before: list[Token], edit: Edit, after: list[Token]) -> Edit:
    """The edit of a part, put back into the whole. A case of a trigger stays a part."""
    return replace(edit, tokens=[*before, *edit.tokens, *after])


def _both(tokens: list[Token], edit: Edit, want: int) -> Edit:
    """The expression as it was, together with the changed one, so that more is asked for."""
    joined = [_op("("), *tokens, _op(")"), _op("||" if want else "&&"), _op("("), *edit.tokens]
    return replace(edit, tokens=[_op("("), *joined, _op(")"), _op(")")])


def _outside(tokens: list[Token]) -> Iterator[tuple[int, Token]]:
    """(place, token) of each token outside of brackets, with the opening ones."""
    depth = 0
    for k, token in enumerate(tokens):
        if token.text in CLOSERS:
            depth -= 1
        if depth == 0 and token.text not in CLOSERS:
            yield k, token
        if token.text in OPENERS:
            depth += 1


def _wrapped(tokens: list[Token]) -> bool:
    return bool(tokens) and tokens[0].text == "(" and match_forward(tokens, 0) == len(tokens) - 1


def _bare(tokens: list[Token]) -> list[Token]:
    while _wrapped(tokens):
        tokens = tokens[1:-1]
    return tokens


def _find(tokens: list[Token], text: str) -> int | None:
    return next((k for k, t in _outside(tokens) if t.text == text), None)


def _conjunction(tokens: list[Token]) -> bool:
    """Whether ``&&`` is the operator that binds least, so that each part is asked by itself."""
    looser = _arrow(tokens) is not None or _find(tokens, "?") is not None
    return not looser and len(_split(tokens, "||")) == 1 and len(_split(tokens, "&&")) > 1


def _arrow(tokens: list[Token]) -> int | None:
    """The first ``->`` or ``<->``, which bind less than ``c ? a : b``. One in ``a`` is not it."""
    open_ = 0
    for k, token in _outside(tokens):
        open_ += (token.text == "?") - (token.text == ":")
        if token.text in ("->", "<->") and not open_:
            return k
    return None


def _operand(tokens: list[Token], k: int) -> int:
    """Where the operand ends that starts at ``k``: a name or a number, a call, an index."""
    while k < len(tokens) and tokens[k].kind == "op" and tokens[k].text not in OPENERS:
        k += 1  # more operators with one operand
    k = match_forward(tokens, k) + 1 if k < len(tokens) and tokens[k].text in OPENERS else k + 1
    while k < len(tokens) and (tokens[k].text in OPENERS or tokens[k].text in (".", "::", "'")):
        k = match_forward(tokens, k) + 1 if tokens[k].text in OPENERS else k + 1
        k += tokens[k - 1].text in (".", "::")
    return k


def _split(tokens: list[Token], operator: str) -> list[list[Token]]:
    """The operands of a binary operator outside of brackets. ``|a`` is no operand of ``|``."""
    parts: list[list[Token]] = [[]]
    places = {
        k for k, t in _outside(tokens)
        if t.text == operator and k and tokens[k - 1].text not in _UNARY_AFTER
    }  # fmt: skip
    for k, token in enumerate(tokens):
        if k in places:
            parts.append([])
        else:
            parts[-1].append(token)
    return parts if all(parts) else [tokens]


def _delays(tokens: list[Token]) -> list[tuple[int, int]]:
    """(place, number of tokens) of each delay outside of brackets."""
    return [
        (k, 6 if tokens[k + 1].text == "[" else 2) for k, t in _outside(tokens) if t.text == "##"
    ]


def _joined(tokens: list[Token]) -> str:
    """One line of source. Only what must be apart is apart, so that a report can show it."""
    text = " ".join(t.text for t in tokens)
    for wrong, right in (
        (r"([(\[{!~]) ", r"\1"), (r" ([)\]},;])", r"\1"), (r"(\w|\)|\]) \[(?!\*)", r"\1["),
        (r" \. ", "."), (r"(\$\w+) \(", r"\1("), (r"## ", "##"), (r"' (?=[({])", "'"),
        (r" :: ", "::"), (r"\[(\d+) : (\d+)\]", r"[\1:\2]"), (r"(\w) '", r"\1'"),
        (r"\[\* ", "[*"),
    ):  # fmt: skip
        text = re.sub(wrong, right, text)
    return text
