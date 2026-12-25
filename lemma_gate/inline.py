"""Write named properties, named sequences and module defaults into each assertion.

People name their properties:

    default clocking @(posedge clk); endclocking
    default disable iff (!rst_n);
    property p_ack(r, a);  r |-> ##[1:3] a;  endproperty
    a_ack: assert property (p_ack(req, ack));

The engine reads one assertion at a time, with its clock and its body in place. This pass gives
it that. It works on the text and only replaces a name by what it stands for:

- an actual argument and a named sequence go in with parentheses around them;
- a named property that is the whole body goes in as it is;
- ``default clocking`` and ``default disable iff`` are used where an assertion has none. IEEE
  1800 gives them the scope of the module that they are in.

What it cannot replace exactly is an error: local variables, default values of arguments, a
clocking block with signals, a second clock, or a property that contains itself. Line numbers are
kept. lowering.py then reads the result, and refuses there what the engine cannot check.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .lexer import CLOSERS, OPENERS, Token, match_forward, tokenize

DIRECTIVES = {"assert", "assume", "cover", "restrict"}
MAX_DEPTH = 16  # of names inside names

Fail = Callable[[Token, str], Exception]


@dataclass(frozen=True)
class Named:
    """A declaration of a property or a sequence."""

    kind: str
    arguments: tuple[str, ...]
    body: list[Token]


@dataclass
class Scope:
    """What one module declares. Scope 0 is the text outside of every module."""

    names: dict[str, Named]
    clock: list[Token]
    disable: list[Token]


def inline(source: str, fail: Fail) -> str:
    """The same source with every name and default written out. Unchanged if there is none."""
    tokens = tokenize(source)
    scopes, removed, scope_of = _declarations(tokens, fail)
    if not removed:
        return source
    edits = [(tokens[a].start, tokens[b].end, "") for a, b in removed]
    inside = {k for a, b in removed for k in range(a, b + 1)}
    for i, token in enumerate(tokens):
        if i in inside or token.text not in DIRECTIVES or i + 2 >= len(tokens):
            continue
        if tokens[i + 1].text != "property" or tokens[i + 2].text != "(":
            continue
        close = match_forward(tokens, i + 2)
        known = [scopes[scope_of[i]], scopes[0]]
        body = _spec(tokens[i + 3 : close], known, fail)
        edits.append((tokens[i + 3].start, tokens[close - 1].end, body))
    out, copied = [], 0
    for start, end, text in sorted(edits):
        out += [source[copied:start], text, "\n" * source.count("\n", start, end)]
        copied = end
    return "".join([*out, source[copied:]])


# -------------------------------------------------------------------- Declarations


def _declarations(
    tokens: list[Token], fail: Fail
) -> tuple[list[Scope], list[tuple[int, int]], list[int]]:
    """(scopes, first and last token of each declaration, the scope of each token)."""
    scopes, removed = [Scope({}, [], [])], []
    scope_of, now, i = [0] * len(tokens), 0, 0
    while i < len(tokens):
        text, last = tokens[i].text, i
        before = tokens[i - 1].text if i else ""
        if text in ("module", "interface", "checker") and before not in ("virtual", "end"):
            scopes.append(Scope({}, [], []))
            now = len(scopes) - 1
        scope = scopes[now]
        if text in ("property", "sequence") and before not in (*DIRECTIVES, "expect"):
            last = _end(tokens, i, f"end{text}", fail)
            name, found = _named(tokens, i, last, fail)
            if name in scope.names:
                raise fail(tokens[i], f"'{name}' is declared twice")
            scope.names[name] = found
        elif text == "default" and tokens[i + 1].text == "clocking":
            last = _end(tokens, i, "endclocking", fail)
            scope.clock = _default_clock(tokens, i, last, fail)
        elif text == "default" and tokens[i + 1].text == "disable":
            last = next(k for k in range(i, len(tokens)) if tokens[k].text == ";")
            scope.disable = _without_parentheses(tokens[i + 3 : last])
        if last > i:
            removed.append((i, last))
        for k in range(i, last + 1):
            scope_of[k] = now
        if text in ("endmodule", "endinterface", "endchecker"):
            now = 0
        i = last + 1
    return scopes, removed, scope_of


def _end(tokens: list[Token], start: int, word: str, fail: Fail) -> int:
    """The last token of a declaration, with the name that may follow its end."""
    for k in range(start, len(tokens)):
        if tokens[k].text == word:
            named = k + 2 < len(tokens) and tokens[k + 1].text == ":"
            return k + 2 if named else k
    raise fail(tokens[start], f"'{tokens[start].text}' has no '{word}'")


def _named(tokens: list[Token], start: int, last: int, fail: Fail) -> tuple[str, Named]:
    kind, name, i = tokens[start].text, tokens[start + 1].text, start + 2
    arguments: list[str] = []
    if tokens[i].text == "(":
        close = match_forward(tokens, i)
        for part in _parts(tokens[i + 1 : close]):
            if any(t.text == "=" for t in part) or part[-1].kind != "ident":
                raise fail(tokens[i], f"'{name}' has an argument with a default value or a "
                                      "dimension, which the open-source engine cannot "
                                      "check")  # fmt: skip
            arguments.append(part[-1].text)
        i = close + 1
    if tokens[i].text != ";":
        raise fail(tokens[i], f"'{name}' has no ';' after its name")
    end = next(k for k in range(last, start, -1) if tokens[k].text == f"end{kind}")
    body = tokens[i + 1 : end]
    if body and body[-1].text == ";":
        body = body[:-1]
    if not body:
        raise fail(tokens[start], f"'{name}' is empty")
    if any(t.text == ";" for t in body):
        raise fail(tokens[start], f"'{name}' has a local variable, which the open-source engine "
                                  "cannot check")  # fmt: skip
    return name, Named(kind, tuple(arguments), body)


def _default_clock(tokens: list[Token], start: int, last: int, fail: Fail) -> list[Token]:
    at = next((k for k in range(start, last) if tokens[k].text == "@"), None)
    if at is None:
        raise fail(tokens[start], "'default clocking' names a block that is declared elsewhere; "
                                  "write its event here")  # fmt: skip
    if tokens[at + 1].text != "(":
        raise fail(tokens[at], "'default clocking' needs an event in parentheses")
    close = match_forward(tokens, at + 1)
    if tokens[close + 1].text != ";" or tokens[close + 2].text != "endclocking":
        raise fail(tokens[start], "a clocking block with signals or skews is not supported by the "
                                  "open-source engine")  # fmt: skip
    return tokens[at : close + 1]


# ------------------------------------------------------------------------- Writing


def _spec(tokens: list[Token], known: list[Scope], fail: Fail) -> str:
    """The text between the parentheses of one assertion, with its clock and disable condition."""
    if not tokens:
        return ""
    clock, disable, body = _split(tokens)
    expanded = _expand(body, known, fail, whole=True)
    again, off, rest = _split(expanded)
    if again and clock and _words(again) != _words(clock):
        raise fail(tokens[0], "this property has a second clock, which the open-source engine "
                              "cannot check")  # fmt: skip
    if off and disable:
        raise fail(tokens[0], "this property has 'disable iff' twice")
    clock = clock or again or next((s.clock for s in known if s.clock), [])
    disable = disable or off or next((s.disable for s in known if s.disable), [])
    guard = f"disable iff ({_words(disable)}) " if disable else ""
    return " ".join(f"{_words(clock)} {guard}{_words(rest)}".split())


def _split(tokens: list[Token]) -> tuple[list[Token], list[Token], list[Token]]:
    """(clock with its "@", disable condition, the rest) of a property."""
    clock: list[Token] = []
    disable: list[Token] = []
    if len(tokens) > 1 and tokens[0].text == "@" and tokens[1].text == "(":
        end = match_forward(tokens, 1)
        clock, tokens = tokens[: end + 1], tokens[end + 1 :]
    if len(tokens) > 2 and tokens[0].text == "disable" and tokens[2].text == "(":
        end = match_forward(tokens, 2)
        disable, tokens = tokens[3:end], tokens[end + 1 :]
    return clock, disable, tokens


def _expand(
    tokens: list[Token], known: list[Scope], fail: Fail, whole: bool = False, depth: int = 0
) -> list[Token]:
    out: list[Token] = []
    i = 0
    while i < len(tokens):
        token = tokens[i]
        found = None
        if token.kind == "ident" and (i == 0 or tokens[i - 1].text not in (".", "::")):
            found = next((s.names[token.text] for s in known if token.text in s.names), None)
        if found is None:
            out.append(token)
            i += 1
            continue
        if depth == MAX_DEPTH:
            raise fail(token, f"'{token.text}' contains itself")
        last, actual = i, []
        if i + 1 < len(tokens) and tokens[i + 1].text == "(":
            last = match_forward(tokens, i + 1)
            actual = _parts(tokens[i + 2 : last])
        if len(actual) != len(found.arguments) or any(a and a[0].text == "." for a in actual):
            raise fail(token, f"'{token.text}' takes {len(found.arguments)} argument(s) by "
                              "position")  # fmt: skip
        if last + 1 < len(tokens) and tokens[last + 1].text == ".":
            raise fail(token, f"'{token.text}.' is a method of a sequence, which the open-source "
                              "engine cannot check")  # fmt: skip
        values = dict(zip(found.arguments, actual, strict=True))
        body = [part for t in _marked(found.body) for part in _value(t, values)]
        # The names in an argument are those of the place where it is written. They are the
        # same here, because a name is only looked up in the module and outside of it.
        alone = whole and i == 0 and last == len(tokens) - 1
        body = _expand(body, known, fail, alone, depth + 1)
        out += body if alone else _wrapped(body, token)
        i = last + 1
    return out


def _marked(body: list[Token]) -> list[tuple[Token, bool]]:
    """Each token, and whether it can be an argument: a name that is not a field."""
    return [
        (t, t.kind == "ident" and (k == 0 or body[k - 1].text not in (".", "::")))
        for k, t in enumerate(body)
    ]


def _value(marked: tuple[Token, bool], values: dict[str, list[Token]]) -> list[Token]:
    token, free = marked
    if not free or token.text not in values:
        return [token]
    value = values[token.text]
    return value if len(value) == 1 else _wrapped(value, token)


def _wrapped(tokens: list[Token], at: Token) -> list[Token]:
    return [Token("op", "(", at.start, at.line), *tokens, Token("op", ")", at.start, at.line)]


def _parts(tokens: list[Token]) -> list[list[Token]]:
    """The entries of a list, split at each comma that is outside of brackets."""
    parts: list[list[Token]] = [[]]
    depth = 0
    for token in tokens:
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        if token.text == "," and depth == 0:
            parts.append([])
        else:
            parts[-1].append(token)
    return parts if tokens else []


def _without_parentheses(tokens: list[Token]) -> list[Token]:
    if tokens and tokens[0].text == "(" and match_forward(tokens, 0) == len(tokens) - 1:
        return tokens[1:-1]
    return tokens


def _words(tokens: list[Token]) -> str:
    return " ".join(t.text for t in tokens)
