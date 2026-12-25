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

Bounded sequences (``##k``, ``##[m:n]``) on either side become shift registers, see
sequence.py, and ``$past(e, k)`` with k > 1 does too. The cover of such an assertion asks for
one attempt that completes.

Named properties and sequences, ``default clocking`` and ``default disable iff`` are written into
each assertion first, see inline.py.

Anything else that is temporal is an error. A property is never dropped and
never weakened silently. Line numbers are kept, so tool messages point at the
file that the user wrote. The hand-over files hold the SVA as written, see export.py.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import sequence
from .inline import inline
from .lexer import CLOSERS, OPENERS, Token, match_forward, tokenize

TRIGGER_PREFIX = "lemma_trigger_"

_TEMPORAL = {
    "[*", "[=", "[->", "[+", "#-#", "#=#", "|->", "|=>",
    "throughout", "within", "intersect", "first_match", "until", "s_until",
    "until_with", "s_until_with", "eventually", "s_eventually", "nexttime",
    "s_nexttime", "always", "s_always", "implies", "iff", "and", "or", "not",
    "strong", "weak", "accept_on", "reject_on", "sync_accept_on", "sync_reject_on",
}  # fmt: skip
_DIRECTIVES = {"assert", "assume", "cover", "restrict"}
_DECLARATIONS = {"property", "sequence", "clocking"}


def _range_on_the_left(label: str, left: list[sequence.Element]) -> str:
    """What to write in place of ``a ##[m:n] b |-> c``, and why. For the user of the CLI."""
    ranges = [e for e in left if e.low != e.high]
    if len(ranges) == 1:
        first, last = ranges[0].low, ranges[0].high
        delays = " and ".join(f"##{k}" for k in ((first, last) if last - first == 1 else ()))
        delays = delays or f"##{first} to ##{last}"
        advice = f"{last - first + 1} assertions, with {delays} in place of ##[{first}:{last}]"
    else:
        advice = "one assertion for each combination of delays"
    return (
        f"'{label}' has a range on its left side, which the open-source engine cannot check. "
        f"Write {advice}. Together they mean the same in IEEE 1800: the right side is due after "
        "every match. Verilator misses matches that overlap, so there is no reference to test "
        "the range against (docs/MULTI_CYCLE_SVA.md)"
    )


class UnsupportedSVA(ValueError):
    """The open-source engine cannot check this construct."""


@dataclass(frozen=True)
class Lowered:
    text: str
    assertions: tuple[str, ...]
    triggers: tuple[str, ...]


def lower(source: str, path: str = "<sva>") -> Lowered:
    def fail(token: Token, what: str) -> UnsupportedSVA:
        return UnsupportedSVA(f"{path}:{token.line}: {what}")

    source = inline(source, fail)
    tokens = tokenize(source)
    out: list[str] = []
    copied = 0
    assertions: list[str] = []
    triggers: list[str] = []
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

        directive = token.text
        if i + 2 >= len(tokens) or tokens[i + 2].text != "(":
            raise fail(token, f"malformed '{directive} property'")
        close = match_forward(tokens, i + 2)
        labelled = i >= 2 and tokens[i - 1].text == ":" and tokens[i - 2].kind == "ident"
        label = tokens[i - 2].text if labelled else f"{directive}_line_{token.line}"
        first = i - 2 if labelled else i

        end = close + 1
        while end < len(tokens) and tokens[end].text != ";":
            end += 1
        if end == len(tokens):
            raise fail(token, f"'{label}' has no closing ';'")
        # An action block only reports. It cannot change the verdict, and yosys
        # has no use for it, but an unknown statement must not be dropped.
        action = [t.text for t in tokens[close + 1 : end]]
        if action and action[0] == "else":
            action = action[1:]
        if action and action[0] not in ("$error", "$fatal", "$warning", "$info", "$display"):
            raise fail(token, f"'{label}' has an action block that is not a message")

        clock, off, body = _split_spec(tokens, i + 3, close, label, fail)
        depth = 0
        implication = None
        for j in range(body, close):
            word = tokens[j].text
            if word in ("|->", "|=>") and depth == 0 and implication is None:
                implication = j
            elif word in _TEMPORAL:
                raise fail(
                    tokens[j],
                    f"'{label}' uses '{word}', which the open-source engine cannot check here; "
                    "use one top-level |-> or |=>, bounded ## delays and boolean expressions",
                )
            depth += (word in OPENERS) - (word in CLOSERS)
        if implication is not None and directive in ("cover", "restrict"):
            raise fail(tokens[implication], f"'{label}': an implication in '{directive}'")

        prelude, count = "", 0

        def boolean(part: list[Token]) -> str:
            """The text of an expression. A long $past in it becomes a register."""
            nonlocal prelude, count
            name, count = f"lemma_past_{label}_{count}", count + 1  # noqa: B023
            registers, text = sequence.without_long_past(part, name, clock, label, fail)  # noqa: B023
            prelude += registers
            return text

        disable = " ".join(t.text for t in off)
        iff = f"disable iff ({disable}) " if disable else ""
        clocking = f"@({clock}) {iff}"
        trigger = ""
        if any(t.text == "##" for t in tokens[body:close]):
            sides = [[], tokens[body:close]]
            if implication is not None:
                sides = [tokens[body:implication], tokens[implication + 1 : close]]
            left, right = [sequence.parse(side, label, fail, boolean) for side in sides]
            if not right or (implication is not None and not left):
                raise fail(tokens[implication or body], f"'{label}' has an empty operand")
            if sequence.has_range(left):
                raise fail(tokens[body], _range_on_the_left(label, left))
            if sequence.has_range(right[:-1]):
                raise fail(tokens[body], f"'{label}' has a range that is not the last delay, "
                                         "which the open-source engine cannot check")  # fmt: skip
            if any(t.kind == "sys" for t in off):
                raise fail(tokens[body], f"'{label}' has a system function in 'disable iff' and "
                                         "a delay, which the open-source engine cannot "
                                         "check")  # fmt: skip
            if implication is not None and tokens[implication].text == "|=>":
                right[0] = sequence.later(right[0], 1, 1)
            monitor = sequence.monitor(f"lemma_seq_{label}", clock, disable, left, right)
            if directive == "cover":
                expression = monitor.completed
            else:
                expression = f"!({monitor.violated})"
                trigger = monitor.completed if directive == "assert" else ""
            prelude += monitor.registers
        elif implication is None:
            expression = boolean(tokens[body:close])
        else:
            antecedent = boolean(tokens[body:implication])
            consequent = boolean(tokens[implication + 1 : close])
            if not antecedent or not consequent:
                raise fail(tokens[implication], f"'{label}' has an empty implication operand")
            if tokens[implication].text == "|->":
                condition = antecedent
            else:
                valid = f"lemma_valid_{label}"
                prelude += f"logic {valid} = 1'b0; always @({clock}) {valid} <= 1'b1; "
                enabled = f"!({disable}) && " if disable else ""
                condition = f"{valid} && $past({enabled}({antecedent}))"
            expression = f"!({condition}) || ({consequent})"
            if directive == "assert":
                trigger = condition
        trailer = ""
        if trigger:
            name = TRIGGER_PREFIX + label
            trailer = f" {name}: cover property ({clocking}({trigger}));"
            triggers.append(name)
        if directive == "assert":
            assertions.append(label)

        start, stop = tokens[first].start, tokens[end].end
        lowered = f"{prelude}{label}: {directive} property ({clocking}({expression}));{trailer}"
        out += [source[copied:start], lowered, "\n" * source.count("\n", start, stop)]
        copied = stop
        i = end + 1

    out.append(source[copied:])
    duplicates = {a for a in assertions if assertions.count(a) > 1}
    if duplicates:
        raise UnsupportedSVA(f"{path}: duplicate assertion labels: {sorted(duplicates)}")
    return Lowered("".join(out), tuple(assertions), tuple(triggers))


def _split_spec(tokens, index, close, label, fail):
    """Split '@(clock) disable iff (cond) body' and return (clock, tokens of cond, body index)."""
    if tokens[index].text != "@" or tokens[index + 1].text != "(":
        raise fail(tokens[index], f"'{label}' has no explicit clock; write @(posedge clk)")
    end = match_forward(tokens, index + 1)
    clock = " ".join(t.text for t in tokens[index + 2 : end])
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
