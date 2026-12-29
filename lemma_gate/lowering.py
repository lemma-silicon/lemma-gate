"""Lower portable IEEE 1800 SVA to the subset that yosys-slang can elaborate.

yosys-slang accepts clocked properties whose body is a boolean expression. It
does not accept an implication. This module rewrites the two implications
that have an exact boolean form:

    disable iff (D) A |-> B    to    disable iff (D) !(A) || (B)
    disable iff (D) A |=> B    to    disable iff (D) !(T) || (B)
                                     where T = valid && $past(!(D) && (A))

``valid`` is 0 in the first cycle only. For each asserted implication the pass
also adds a cover of the trigger. If that cover is unreachable, the assertion
is vacuous.

Sequences on either side (``##k``, ``##[m:n]``, ``##[m:$]``, ``[*m:n]``, ``throughout``,
``intersect``) become automata, see sva_nfa.py, and ``$past(e, k)`` with k > 1 becomes a shift
register. The cover of such an assertion asks for one attempt that completes.

``s_eventually e`` is no property of single cycles. It becomes a register that says whether an
attempt still waits, and a mark that liveness.py turns into a question about loops.

Named properties and sequences, ``default clocking`` and ``default disable iff`` are written into
each assertion first, see inline.py.

A delay may be a constant expression of parameters. ``resolved`` writes it as a number first, with
the values that slang gives the parameters after elaboration.

Anything else that is temporal is an error, or is set aside by name if the caller asks for that.
A property is never dropped and never weakened silently. Line numbers are kept, so tool messages
point at the file that the user wrote. The hand-over files hold the SVA as written, see export.py.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Container, Mapping
from dataclasses import dataclass, field, replace

from . import sequence, sva_nfa
from .constants import Names, NoValue, evaluate
from .inline import inline
from .lexer import CLOSERS, OPENERS, Token, match_forward, tokenize

TRIGGER_PREFIX = "lemma_trigger_"
# Covers that carry the state of a liveness property: true in a cycle in which nothing is owed.
LIVE_PREFIX, FAIR_PREFIX = "lemma_live_", "lemma_fair_"

_TEMPORAL = {
    "[=", "[->", "[+", "#-#", "#=#", "|->", "|=>",
    "within", "first_match", "until", "s_until",
    "until_with", "s_until_with", "eventually", "s_eventually", "nexttime",
    "s_nexttime", "always", "s_always", "implies", "iff", "and", "or", "not",
    "strong", "weak", "accept_on", "reject_on", "sync_accept_on", "sync_reject_on",
}  # fmt: skip
_DIRECTIVES = {"assert", "assume", "cover", "restrict"}
GLOBAL_CLOCK = "$global_clock"
_ASSIGNING = {"=", "<=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}
_STATEMENT_STARTS = {";", "endfunction", "endtask", "begin", "end", "generate", "endproperty",
                     "endsequence", "endclocking"}  # fmt: skip
_INNER, _INNER_ENDS = ("function", "task", "begin"), ("endfunction", "endtask", "end")
_DECLARATIONS = {"property", "sequence", "clocking"}
# System functions that yosys-slang refuses in an assertion. The first one is in many suites.
_LACKING = {
    "$isunknown": "asks for unknown values (x and z), which the open-source engine does not have",
    **dict.fromkeys(
        ("$countbits", "$time", "$stime", "$realtime", "$random", "$urandom", "$urandom_range",
         "$test$plusargs", "$value$plusargs", "$itor", "$rtoi", "$ln", "$cast", "$past_gclk",
         "$rose_gclk", "$fell_gclk", "$stable_gclk", "$changed_gclk", "$future_gclk",
         "$rising_gclk", "$falling_gclk", "$steady_gclk", "$changing_gclk"),
        "is a function that the open-source engine does not have",
    ),
}  # fmt: skip
_MESSAGES = {"$error", "$fatal", "$warning", "$info", "$display"}


class UnsupportedSVA(ValueError):
    """The open-source engine cannot check this construct."""


@dataclass(frozen=True)
class Aside:
    """A statement that the engine cannot check, taken out and named in every report."""

    name: str
    directive: str
    line: int
    reason: str


@dataclass(frozen=True)
class Lowered:
    text: str
    assertions: tuple[str, ...]
    triggers: tuple[str, ...]
    aside: tuple[Aside, ...] = ()
    assumptions: tuple[str, ...] = ()
    covers: tuple[str, ...] = ()  # those of the source, without the triggers
    lines: dict[str, int] = field(default_factory=dict)  # of each statement that is left
    live: tuple[str, ...] = ()  # the assertions with s_eventually, see liveness.py
    fair: tuple[str, ...] = ()  # the assumptions with s_eventually
    shapes: dict[str, str] = field(default_factory=dict)  # of each property with a sequence


def lower(
    source: str,
    path: str = "<sva>",
    set_aside: bool = False,
    without: Container[str] = (),
    rtl: bool = False,
    multiclock: bool = False,
    liveness: bool = False,
) -> Lowered:
    """The same source, with each property in the form that the engine reads.

    What the engine cannot check is an error. With ``set_aside`` it is taken out instead, and
    ``aside`` names it. ``without`` names statements to take out in any case. With ``rtl`` the
    source is a part of the design, and nothing but its statements is touched. ``multiclock`` is
    for a model in which signals also change between two edges of the clock of a property.
    ``s_eventually`` is an error unless the caller checks ``live`` and ``fair`` (``liveness``).
    """

    def fail(token: Token, what: str) -> UnsupportedSVA:
        return UnsupportedSVA(f"{path}:{token.line}: {what}")

    source = inline(source, fail)
    if not rtl:
        source = free_signals(source)[0]
    tokens = tokenize(source)
    known = constants(tokens)
    out: list[str] = []
    copied = 0
    kept: dict[str, list[str]] = {name: [] for name in _DIRECTIVES}
    lines: dict[str, int] = {}
    triggers: list[str] = []
    aside: list[Aside] = []
    waiting: dict[str, list[str]] = {name: [] for name in _DIRECTIVES}
    shapes: dict[str, str] = {}
    i = 0
    while i < len(tokens):
        token = tokens[i]
        following = tokens[i + 1].text if i + 1 < len(tokens) else ""
        if token.text in _DECLARATIONS:
            raise fail(
                token,
                f"'{token.text}' declarations are not supported by the open-source engine; "
                "write the clock and the expression inside the assertion",
            )
        if token.text not in _DIRECTIVES or following != "property":
            i += 1
            continue

        found = _statement(tokens, i, fail)
        made = _NOTHING
        try:
            made = _lowered(tokens, found, known, fail, multiclock, liveness)
            if found.label in without:
                made = _NOTHING
                raise fail(token, "left out by choice, and not because the engine cannot check it")
        except UnsupportedSVA as error:
            if not set_aside and found.label not in without:
                raise
            reason = str(error).removeprefix(f"{path}:").partition(": ")[2]
            aside.append(Aside(found.label, found.directive, token.line, reason))
        if made.text:
            triggers += [TRIGGER_PREFIX + found.label] * made.trigger
            (waiting if made.eventual else kept)[found.directive].append(found.label)
            lines[found.label] = token.line
            shapes |= {found.label: made.shape} if made.shape else {}
        start, stop = tokens[found.first].start, tokens[found.end].end
        out += [source[copied:start], made.text, "\n" * source.count("\n", start, stop)]
        copied = stop
        i = found.end + 1

    out.append(source[copied:])
    every = [*kept["assert"], *waiting["assert"]]
    duplicates = {a for a in every if every.count(a) > 1}
    if duplicates:
        raise UnsupportedSVA(f"{path}: duplicate assertion labels: {sorted(duplicates)}")
    return Lowered(
        "".join(out), tuple(kept["assert"]), tuple(triggers), tuple(aside),
        tuple(kept["assume"]), tuple(kept["cover"]), lines,
        tuple(waiting["assert"]), tuple(waiting["assume"]), shapes,
    )  # fmt: skip


@dataclass(frozen=True)
class Rename:
    """The nth statement of a file, and its new name because another one has its label."""

    file: str
    place: int
    line: int
    label: str
    name: str


def distinct(texts: dict[str, str]) -> list[Rename]:
    """What to rename in these files, so that no two statements have the same name.

    IEEE 1800 lets each module use a label again. The tools report a statement by its label, so two
    assertions with one label would be counted as one, with the kills of both.
    """
    found = []
    for file, text in texts.items():

        def fail(token: Token, what: str, file: str = file) -> UnsupportedSVA:
            return UnsupportedSVA(f"{file}:{token.line}: {what}")

        tokens = tokenize(text)
        places = enumerate(_directives(tokens))
        found += [(file, n, tokens[i].line, _statement(tokens, i, fail).label) for n, i in places]
    taken, seen, renames = {label for *_, label in found}, set(), []
    for file, n, line, label in found:
        if label in seen:
            number = next(k for k in range(2, len(found) + 3) if f"{label}_{k}" not in taken)
            renames.append(Rename(file, n, line, label, f"{label}_{number}"))
            taken.add(renames[-1].name)
        seen.add(label)
    return renames


def renamed(source: str, renames: list[Rename]) -> str:
    """The source with these names. A statement without a label gets one."""
    names = {r.place: r.name for r in renames}
    if not names:
        return source
    tokens = tokenize(source)
    out, copied = [], 0
    for n, i in enumerate(_directives(tokens)):
        if n not in names:
            continue
        first = tokens[_statement(tokens, i, _fail_at_line).first]
        out += [source[copied : first.start], names[n]]
        copied = first.end
        if first is tokens[i]:
            out.append(": ")
            copied = first.start
    return "".join([*out, source[copied:]])


def _directives(tokens: list[Token]) -> list[int]:
    """Where each concurrent assertion, assumption or cover of a text begins."""
    return [
        i for i, token in enumerate(tokens[:-1])
        if token.text in _DIRECTIVES and tokens[i + 1].text == "property"
    ]  # fmt: skip


class _Every:
    def __contains__(self, _: object) -> bool:
        return True


EVERY: Container[str] = _Every()


def without_statements(source: str, names: Container[str]) -> str:
    """The source without these statements. Each line stays where it was."""
    return _rewritten(source, lambda found, _: "" if found.label in names else None)


def for_a_second_reader(source: str, names: Container[str]) -> str:
    """The source for another front end, without the statements in ``names``.

    One on ``$global_clock``, which Verilator does not know, stands there as the immediate
    statement that it is lowered to.
    """

    def write(found: Statement, tokens: list[Token]) -> str | None:
        if found.label in names:
            return ""
        if not any(t.text == GLOBAL_CLOCK for t in tokens[found.opening : found.close]):
            return None
        return _lowered(tokens, found, {}, _fail_at_line).text

    return _rewritten(source, write)


def _fail_at_line(token: Token, what: str) -> UnsupportedSVA:
    return UnsupportedSVA(f"line {token.line}: {what}")


def _rewritten(source: str, write: Callable[[Statement, list[Token]], str | None]) -> str:
    """The source with some statements replaced. ``write`` gives the new text, or None."""
    tokens = tokenize(source)
    out, copied = [], 0
    for i in _directives(tokens):
        found = _statement(tokens, i, _fail_at_line)
        text = write(found, tokens)
        if text is None:
            continue
        start, stop = tokens[found.first].start, tokens[found.end].end
        out += [source[copied:start], text, "\n" * source.count("\n", start, stop)]
        copied = stop
    return "".join([*out, source[copied:]])


@dataclass(frozen=True)
class Statement:
    """One concurrent assertion in the text, as places in the list of tokens."""

    directive: str
    label: str
    first: int  # its label, or the directive
    opening: int  # the "(" after "property"
    close: int
    end: int  # its last token


@dataclass(frozen=True)
class Parsed:
    """One statement with its clock, its disable condition and its property apart."""

    label: str
    directive: str
    line: int
    stop: int  # where its text ends in the source
    clock: str
    off: list[Token]
    content: list[Token]


def parsed(source: str, path: str = "<sva>") -> tuple[str, list[Parsed]]:
    """(source, statements) with named properties and defaults written into each statement."""

    def fail(token: Token, what: str) -> UnsupportedSVA:
        return UnsupportedSVA(f"{path}:{token.line}: {what}")

    source = inline(source, fail)
    tokens = tokenize(source)
    known, found = constants(tokens), []
    for i in _directives(tokens):
        one = _statement(tokens, i, fail)
        clock, off, body = _split_spec(tokens, one.opening + 1, one.close, one.label, fail)
        content = _unwrapped(_with_numbers(tokens[body : one.close], known))
        stop = tokens[one.end].end
        line = tokens[i].line
        found.append(Parsed(one.label, one.directive, line, stop, clock, off, content))
    return source, found


def _statement(tokens: list[Token], i: int, fail: sequence.Fail) -> Statement:
    """The statement whose directive is token ``i``."""
    directive = tokens[i].text
    if i + 2 >= len(tokens) or tokens[i + 2].text != "(":
        raise fail(tokens[i], f"malformed '{directive} property'")
    close = match_forward(tokens, i + 2)
    labelled = i >= 2 and tokens[i - 1].text == ":" and tokens[i - 2].kind == "ident"
    label = tokens[i - 2].text if labelled else f"{directive}_line_{tokens[i].line}"
    first = i - 2 if labelled else i
    end = close + 1
    at = end + (end < len(tokens) and tokens[end].text == "else")
    if at < len(tokens) and tokens[at].text == "begin":
        depth = 0
        for k in range(at, len(tokens)):
            depth += (tokens[k].text == "begin") - (tokens[k].text == "end")
            if depth == 0:
                return Statement(directive, label, first, i + 2, close, k)
        raise fail(tokens[i], f"'{label}' has an action block without its 'end'")
    while end < len(tokens) and tokens[end].text != ";":
        end += 1
    if end == len(tokens):
        raise fail(tokens[i], f"'{label}' has no closing ';'")
    return Statement(directive, label, first, i + 2, close, end)


def _only_reports(action: list[Token]) -> bool:
    """True if an action block holds messages only, one or a block of them."""
    words = [t.text for t in action]
    if words[:1] == ["else"]:
        words, action = words[1:], action[1:]
    if words[:1] != ["begin"]:
        return not words or words == [";"] or words[0] in _MESSAGES
    depth, fresh = 0, True
    for word in words[1:-1]:
        if depth == 0 and fresh and word != ";" and word not in _MESSAGES:
            return False
        depth += (word in OPENERS) - (word in CLOSERS)
        fresh = depth == 0 and word == ";"
    return True


def free_signals(source: str) -> tuple[str, tuple[str, ...]]:
    """(source, names) with each ``logic`` signal that nothing drives declared as a net.

    A formal tool lets such a signal take any value in any cycle, and suites use it to pick one
    index out of many. yosys-slang gives a variable without a driver the value x, but it leaves
    a net free. If a signal is driven after all, a net that is assigned in a process is an error
    of the front end, so nothing can change its meaning without notice.
    """
    tokens = tokenize(source)
    declared: list[tuple[int, list[str]]] = []
    driven: set[str] = set()
    depth = within = 0
    skip_to = -1
    for i, token in enumerate(tokens):
        word, before = token.text, tokens[i - 1].text if i else ";"
        within += (word in ("function", "task", "begin")) - (
            word in ("endfunction", "endtask", "end")
        )
        if i <= skip_to:
            continue
        if word in _DIRECTIVES and i + 2 < len(tokens) and tokens[i + 1].text == "property":
            if tokens[i + 2].text == "(":
                skip_to = match_forward(tokens, i + 2)
            continue
        if word == "logic" and depth == 0 and not within and before in _STATEMENT_STARTS:
            end = next((k for k in range(i, len(tokens)) if tokens[k].text == ";"), i)
            names = _plain_names(tokens[i + 1 : end])
            if names:
                declared.append((token.start, names))
        elif (word in _ASSIGNING and depth == 0) or word in ("++", "--"):
            driven.update(_targets(tokens, i))
        depth += (word in OPENERS) - (word in CLOSERS)
    out, copied, found = [], 0, []
    read = Counter(t.text for t in tokens if t.kind == "ident")
    for start, names in declared:
        free = [n for n in names if n not in driven and read[n] > 1]
        if len(free) == len(names):
            out += [source[copied:start], "wire "]
            copied = start
            found += free
    return "".join([*out, source[copied:]]), tuple(found)


def _plain_names(tokens: list[Token]) -> list[str]:
    """The names in ``[1:0] a, b``, or [] if one of them has a value from the start."""
    names, depth = [], 0
    for k, token in enumerate(tokens):
        if token.text == "=" and depth == 0:
            return []
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        following = tokens[k + 1].text if k + 1 < len(tokens) else ","
        if depth == 0 and token.kind == "ident" and following in (",", "["):
            names.append(token.text)
    return names


def _targets(tokens: list[Token], at: int) -> set[str]:
    """Every name between the start of a statement and its assignment."""
    found, k = set(), at - 1
    while k >= 0 and tokens[k].text not in (";", "begin", "end", "else", "assign", "always_comb"):
        if tokens[k].kind == "ident":
            found.add(tokens[k].text)
        k -= 1
    if tokens[at].text in ("++", "--") and at + 1 < len(tokens):
        found.add(tokens[at + 1].text)
    return found


def resolved(
    source: str,
    path: str,
    values: Callable[[], Mapping[str, Names] | None],
    leave: Container[str] = (),
) -> str:
    """The source with a number in place of each constant expression in a delay, a count or the
    depth of ``$past``. Lines stay where they are.

    ``values`` gives {module: {name: value}} after elaboration, with "" for the packages. It is
    asked only if there is something to work out. A text without such an expression is returned
    as it is, and so is everything if there are no values. ``leave`` names statements that are
    taken out later, so nothing in them has to have a value.
    """

    def fail(token: Token, what: str) -> UnsupportedSVA:
        return UnsupportedSVA(f"{path}:{token.line}: {what}")

    text = inline(source, fail)
    tokens = tokenize(text)
    places, module, statements = [], "", dict.fromkeys(_directives(tokens))
    for i, token in enumerate(tokens):
        if token.text in ("module", "interface") and i + 2 < len(tokens):
            module = tokens[i + 1 + (tokens[i + 1].text in ("automatic", "static"))].text
        elif token.text in ("endmodule", "endinterface"):
            module = ""
        if i in statements:
            one = _statement(tokens, i, fail)
            if one.label not in leave:
                places += [(module, one.label, *p) for p in _depths(tokens, one)]
    if not places or (table := values()) is None:
        return source
    out, copied = [], 0
    for module, label, first, stop in places:
        part = tokens[first:stop]
        try:
            value = evaluate(part, {**table.get("", {}), **table.get(module, {})})
        except NoValue as error:
            shown = text[part[0].start : part[-1].end]
            raise fail(part[0], f"'{label}' has the delay or depth '{shown}', which cannot be "
                                f"worked out: {error}") from error  # fmt: skip
        start, end = part[0].start, part[-1].end
        out += [text[copied:start], str(value), "\n" * text.count("\n", start, end)]
        copied = end
    return "".join([*out, text[copied:]])


def _depths(tokens: list[Token], statement: Statement) -> list[tuple[int, int]]:
    """(first token, the one after the last) of each delay, count or depth that is no number."""
    found = []
    for i in range(statement.opening, statement.close):
        word = tokens[i].text
        if word == "##" and tokens[i + 1].text == "[":
            parts = _bounds(tokens, i + 1)
        elif word == "##" and tokens[i + 1].text == "(":
            parts = [(i + 1, match_forward(tokens, i + 1) + 1)]
        elif word == "##" and tokens[i + 1].kind == "ident":
            parts = [(i + 1, i + 2 + 2 * (tokens[i + 2].text == "::"))]
        elif word == "[*":
            parts = _bounds(tokens, i)
        elif word == "$past" and tokens[i + 1].text == "(":
            parts = _bounds(tokens, i + 1, ",")[1:2]
        else:
            continue
        found += [
            (a, b) for a, b in parts
            if a < b and not (b == a + 1 and (tokens[a].text.isdigit() or tokens[a].text == "$"))
        ]  # fmt: skip
    return found


def _bounds(tokens: list[Token], opening: int, mark: str = ":") -> list[tuple[int, int]]:
    """The parts between two brackets, split at ``mark``. A ``?`` keeps its own colon."""
    close = match_forward(tokens, opening)
    parts, depth, choices, start = [], 0, 0, opening + 1
    for k in range(opening + 1, close):
        word = tokens[k].text
        if depth == 0 and word == mark and not (mark == ":" and choices):
            parts.append((start, k))
            start = k + 1
        elif depth == 0 and word in ("?", ":"):
            choices += 1 if word == "?" else -1
        depth += (word in OPENERS) - (word in CLOSERS)
    return [*parts, (start, close)]


def constants(tokens: list[Token]) -> dict[str, str]:
    """{name: number} of each ``localparam`` that is a plain number, for delays and counts.

    A ``parameter`` is left out, because an instance can give it another value.
    """
    found: dict[str, str] = {}
    twice = set()
    for i, token in enumerate(tokens):
        if token.text != "localparam":
            continue
        k = i + 1
        while k + 3 < len(tokens) and tokens[k].text != "=" and tokens[k].text != ";":
            k += 1
        name, number, after = tokens[k - 1], tokens[k + 1], tokens[k + 2].text
        if tokens[k].text == "=" and number.text.isdigit() and after in (";", ","):
            if name.text in found:
                twice.add(name.text)
            found[name.text] = number.text
    return {name: value for name, value in found.items() if name not in twice}


def _with_numbers(part: list[Token], known: dict[str, str]) -> list[Token]:
    """The names of constants in ``##N``, ``##[M:N]`` and ``[*N]`` written as numbers."""
    if not known:
        return part
    out, inside, depth = [], 0, 0
    for k, token in enumerate(part):
        before = part[k - 1].text if k else ""
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        if token.text == "[*" or (token.text == "[" and before == "##"):
            inside = depth
        elif inside and depth < inside:
            inside = 0
        if token.kind == "ident" and token.text in known and (inside or before == "##"):
            token = replace(token, kind="number", text=known[token.text])
        out.append(token)
    return out


@dataclass(frozen=True)
class Written:
    """One statement as the engine reads it."""

    text: str
    trigger: bool = False  # is a cover of its trigger with it?
    eventual: bool = False  # is it a liveness property?
    shape: str = ""  # of its sequences, see sva_nfa.shape


_NOTHING = Written("")


def _lowered(
    tokens: list[Token], found: Statement, known: dict[str, str], fail: sequence.Fail,
    multiclock: bool = False, liveness: bool = False,
) -> Written:  # fmt: skip
    directive, label, close = found.directive, found.label, found.close
    # An action block only reports. It cannot change the verdict, and yosys has no use for it,
    # but an unknown statement must not be dropped.
    if not _only_reports(tokens[close + 1 : found.end + 1]):
        raise fail(tokens[found.first], f"'{label}' has an action block that is not a message")

    clock, off, body = _split_spec(tokens, found.opening + 1, close, label, fail)
    for token in tokens[found.opening + 1 : close]:
        if token.text in _LACKING:
            raise fail(token, f"'{label}': {token.text} {_LACKING[token.text]}")
    # A concurrent assertion reads sampled values anyway, so $sampled(e) is e in its body.
    plain = [
        t for k, t in enumerate(tokens[body:close], body)
        if t.text != "$sampled" or tokens[k + 1].text != "("
    ]  # fmt: skip
    content = _negation(_unwrapped(_with_numbers(plain, known)))
    depth = 0
    implication = None
    eventually = _eventually(content) if liveness and not multiclock else None
    for j, token in enumerate(content):
        word = token.text
        if word in ("|->", "|=>") and depth == 0 and implication is None:
            implication = j
        elif word in _TEMPORAL and j != eventually:
            raise fail(
                token,
                f"'{label}' uses '{word}', which the open-source engine cannot check here; "
                # A mirror record keeps this text, so its digest depends on every word of it.
                "use one top-level |-> or |=>, bounded ## delays and boolean expressions",
            )
        depth += (word in OPENERS) - (word in CLOSERS)
    if implication is not None and directive in ("cover", "restrict"):
        raise fail(content[implication], f"'{label}': an implication in '{directive}'")

    if clock == GLOBAL_CLOCK:
        return Written(*_in_every_step(content, implication, off, directive, label, fail))

    prelude, count = "", 0

    def boolean(part: list[Token]) -> str:
        """The text of an expression. A long $past in it becomes a register."""
        nonlocal prelude, count
        name, count = f"lemma_past_{label}_{count}", count + 1
        registers, text = sequence.without_long_past(part, name, clock, label, fail)
        prelude += registers
        return text

    disable = " ".join(t.text for t in off)
    iff = f"disable iff ({disable}) " if disable else ""
    clocking = f"@({clock}) {iff}"
    ended = f"lemma_off_{label}" if multiclock and off and not any(
        t.kind == "sys" for t in off) else ""  # fmt: skip
    trigger = shape = ""
    if eventually is not None or any(t.text in sva_nfa.TEMPORAL for t in content):
        if any(t.kind == "sys" for t in off):
            raise fail(content[0], f"'{label}' has a system function in 'disable iff' and "
                                   "a sequence, which the open-source engine cannot "
                                   "check")  # fmt: skip
        sides = [[], content]
        if implication is not None:
            sides = [content[:implication], content[implication + 1 :]]
            if not all(sides):
                raise fail(content[implication], f"'{label}' has an empty operand")
        late = implication is not None and content[implication].text == "|=>"
        left = sva_nfa.read(sides[0], label, fail, boolean)
        name = f"lemma_seq_{label}"
        if eventually is not None:
            wanted = _inside(sides[1])[1:]
            simple = wanted and wanted[0].text != "["  # s_eventually [m:n] has a limit
            simple = simple and not any(t.text in sva_nfa.TEMPORAL for t in wanted)
            if directive not in ("assert", "assume") or not simple:
                raise fail(content[eventually], f"'{label}' uses 's_eventually' in a form that the "
                                                "open-source engine cannot check; write "
                                                "s_eventually with one expression in an assert or "
                                                "an assume")  # fmt: skip
            text = _waiting(name, clocking, clock, disable, left, late, boolean(wanted), label,
                            directive)  # fmt: skip
            shape = _joined(left, content, implication, "s_eventually")
            return Written(prelude + text, directive == "assert", True, shape)
        right = sva_nfa.read(sides[1], label, fail, boolean)
        assert right is not None
        shape = _joined(left, content, implication, sva_nfa.shape(right))
        if ended:
            prelude += sequence.disabled_since(ended, clock, disable)
        try:
            right = sva_nfa.later(right, 1) if late else right
            monitor = sva_nfa.monitor(name, clock, disable, left, right, ended)
        except sva_nfa.TooLarge as error:
            raise fail(content[0], f"'{label}' has a sequence that is too large for the "
                                   f"open-source engine: {error}") from error  # fmt: skip
        if directive == "cover":
            expression = monitor.completed
        elif not monitor.violated:
            raise fail(content[0], f"'{label}' can never fail: IEEE 1800 lets a sequence with "
                                   "##[m:$] in an assertion wait for ever. Write 's_eventually' "
                                   "with the expression that has to come")  # fmt: skip
        else:
            expression = f"!({monitor.violated})"
            trigger = monitor.completed if directive == "assert" else ""
        prelude += monitor.registers
    elif implication is None:
        expression = boolean(content)
    else:
        antecedent = boolean(content[:implication])
        consequent = boolean(content[implication + 1 :])
        if not antecedent or not consequent:
            raise fail(content[implication], f"'{label}' has an empty implication operand")
        if content[implication].text == "|->":
            condition = antecedent
        else:
            valid = f"lemma_valid_{label}"
            prelude += f"logic {valid} = 1'b0; always @({clock}) {valid} <= 1'b1; "
            enabled = f"!({disable}) && " if disable else ""
            condition = f"{valid} && $past({enabled}({antecedent}))"
            if ended:
                prelude += sequence.disabled_since(ended, clock, disable)
                condition = f"!{ended} && {condition}"
        expression = f"!({condition}) || ({consequent})"
        if directive == "assert":
            trigger = condition
    trailer = ""
    if trigger:
        trailer = f" {TRIGGER_PREFIX}{label}: cover property ({clocking}({trigger}));"
    return Written(
        f"{prelude}{label}: {directive} property ({clocking}({expression}));{trailer}",
        bool(trigger), shape=shape,
    )  # fmt: skip


def _joined(
    left: sva_nfa.Sequence | None, content: list[Token], implication: int | None, right: str
) -> str:
    """The shape of a property, as ``sva_nfa.shape_of_property`` writes it."""
    if left is None or implication is None:
        return right
    return f"{sva_nfa.shape(left)} {content[implication].text} {right}"


def _inside(content: list[Token]) -> list[Token]:
    """The tokens without parentheses around all of them."""
    while content and content[0].text == "(" and match_forward(content, 0) == len(content) - 1:
        content = content[1:-1]
    return content


def _eventually(content: list[Token]) -> int | None:
    """The place of ``s_eventually`` if it is the first word of the right side, or of a property
    without an implication."""
    depth, start = 0, 0
    for k, token in enumerate(content):
        if depth == 0 and token.text in ("|->", "|=>"):
            start = k + 1
            break
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
    inner = _inside(content[start:])
    if not inner or inner[0].text != "s_eventually":
        return None
    return next(k for k in range(start, len(content)) if content[k] is inner[0])


def _waiting(
    name: str, clocking: str, clock: str, disable: str, left: sva_nfa.Sequence | None, late: bool,
    wanted: str, label: str, directive: str,
) -> str:  # fmt: skip
    """The register that says whether an attempt still waits for ``wanted``.

    All attempts that wait are done in the same cycle, so one bit is enough for them. The mark is a
    cover, since that is the only statement which no other check minds.
    """
    registers = sva_nfa.Registers(name)
    begins = sva_nfa.matches(registers, left)
    if late:
        begins = registers.add(begins)
    owed = registers.new()
    now = f"({registers.read(owed)} || {begins})"
    registers.set(owed, f"({now} && !({wanted}))")
    met = f"!({now} && !({wanted}))" + (f" || ({disable})" if disable else "")
    mark = f"{LIVE_PREFIX if directive == 'assert' else FAIR_PREFIX}{label}"
    text = f"{registers.render(clock, disable)}{mark}: cover property (@({clock}) ({met}));"
    if directive == "assert":
        text += f" {TRIGGER_PREFIX}{label}: cover property ({clocking}({now} && ({wanted})));"
    return text


def _in_every_step(
    content: list[Token],
    implication: int | None,
    off: list[Token],
    directive: str,
    label: str,
    fail: sequence.Fail,
) -> tuple[str, bool]:
    """A property on ``$global_clock``: it is looked at in every step, and not at a clock edge.

    It suits an assumption about a signal that no clock samples, such as an asynchronous reset.
    """
    if any(t.text == "##" or t.kind == "sys" for t in content) or (
        implication is not None and content[implication].text == "|=>"
    ):
        raise fail(content[0], f"'{label}' looks at more than one step of $global_clock, which "
                               "the open-source engine cannot check; use a boolean "
                               "expression")  # fmt: skip
    text = " ".join(t.text for t in content)
    trigger = ""
    if implication is not None:
        trigger = " ".join(t.text for t in content[:implication])
        text = f"!({trigger}) || ({' '.join(t.text for t in content[implication + 1 :])})"
    disable = " ".join(t.text for t in off)
    joined, sign = ("&&", "!") if directive in ("cover", "restrict") else ("||", "")
    if disable:
        text = f"{sign}({disable}) {joined} ({text})"
        trigger = trigger and f"!({disable}) && ({trigger})"
    more = ""
    if trigger and directive == "assert":
        more = f" always_comb {TRIGGER_PREFIX}{label}: cover ({trigger});"
    return f"always_comb {label}: {directive} ({text});{more}", bool(more)


def _unwrapped(content: list[Token]) -> list[Token]:
    """An implication without the parentheses around all of it, which a macro often adds."""
    while content and content[0].text == "(" and match_forward(content, 0) == len(content) - 1:
        depth = 0
        for token in content[1:-1]:
            if depth == 0 and token.text in ("|->", "|=>"):
                break
            depth += (token.text in OPENERS) - (token.text in CLOSERS)
        else:
            return content
        content = content[1:-1]
    return content


def _negation(content: list[Token]) -> list[Token]:
    """``not (e)`` of a boolean expression is ``!(e)``. Of a sequence it is left as it is."""
    if not content or content[0].text != "not" or len(content) < 2:
        return content
    rest = content[1:]
    whole = rest[0].text == "(" and match_forward(rest, 0) == len(rest) - 1
    if not whole or any(t.text in _TEMPORAL or t.text == "##" for t in rest):
        return content
    return [replace(content[0], kind="op", text="!"), *rest]


def _split_spec(tokens, index, close, label, fail):
    """Split '@(clock) disable iff (cond) body' and return (clock, tokens of cond, body index)."""
    if tokens[index].text != "@" or tokens[index + 1].text != "(":
        raise fail(tokens[index], f"'{label}' has no explicit clock; write @(posedge clk)")
    end = match_forward(tokens, index + 1)
    event = tokens[index + 2 : end]
    clock = " ".join(t.text for t in event)
    if clock == GLOBAL_CLOCK:
        event = []
    names = event[1:] if event and event[0].text in ("posedge", "negedge") else event
    if any(t.kind != "ident" and t.text not in (".", "[", "]") and t.kind != "number"
           for t in names):  # fmt: skip
        raise fail(tokens[index], f"'{label}' is clocked by the expression '{clock}', "
                                  "and not by a clock")  # fmt: skip
    index = end + 1
    disable: list[Token] = []
    if tokens[index].text == "disable":
        if tokens[index + 1].text != "iff" or tokens[index + 2].text != "(":
            raise fail(tokens[index], f"'{label}' has a malformed 'disable iff'")
        end = match_forward(tokens, index + 2)
        disable = tokens[index + 3 : end]
        index = end + 1
    if index >= close:
        raise fail(tokens[index], f"'{label}' has an empty body")
    return clock, disable, index
