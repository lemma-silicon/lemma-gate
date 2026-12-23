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

Anything else that is temporal is an error. A property is never dropped and
never weakened silently. Line numbers are kept, so tool messages point at the
file that the user wrote.
"""

from __future__ import annotations

from dataclasses import dataclass

from .lexer import CLOSERS, OPENERS, Token, match_forward, tokenize

TRIGGER_PREFIX = "lemma_trigger_"

_TEMPORAL = {
    "##", "[*", "[=", "[->", "[+", "#-#", "#=#", "|->", "|=>",
    "throughout", "within", "intersect", "first_match", "until", "s_until",
    "until_with", "s_until_with", "eventually", "s_eventually", "nexttime",
    "s_nexttime", "always", "s_always", "implies", "iff", "and", "or", "not",
    "strong", "weak", "accept_on", "reject_on", "sync_accept_on", "sync_reject_on",
}  # fmt: skip
_DIRECTIVES = {"assert", "assume", "cover", "restrict"}
_DECLARATIONS = {"property", "sequence", "clocking"}


class UnsupportedSVA(ValueError):
    """The open-source engine cannot check this construct."""


@dataclass(frozen=True)
class Lowered:
    text: str
    assertions: tuple[str, ...]
    triggers: tuple[str, ...]


def lower(source: str, path: str = "<sva>") -> Lowered:
    tokens = tokenize(source)
    out: list[str] = []
    copied = 0
    assertions: list[str] = []
    triggers: list[str] = []

    def fail(token: Token, what: str) -> UnsupportedSVA:
        return UnsupportedSVA(f"{path}:{token.line}: {what}")

    def text(first: int, last: int) -> str:
        """Source text of tokens[first:last], on one line and without comments."""
        return " ".join(t.text for t in tokens[first:last])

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

        clock, disable, body = _split_spec(tokens, i + 3, close, label, fail)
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
                    "use one top-level |-> or |=> between boolean expressions",
                )
            depth += (word in OPENERS) - (word in CLOSERS)

        iff = f"disable iff ({disable}) " if disable else ""
        clocking = f"@({clock}) {iff}"
        prelude = trailer = ""
        if implication is None:
            expression = text(body, close)
        else:
            if directive in ("cover", "restrict"):
                raise fail(tokens[implication], f"'{label}': an implication in '{directive}'")
            antecedent = text(body, implication)
            consequent = text(implication + 1, close)
            if not antecedent or not consequent:
                raise fail(tokens[implication], f"'{label}' has an empty implication operand")
            if tokens[implication].text == "|->":
                trigger = antecedent
            else:
                valid = f"lemma_valid_{label}"
                prelude = f"logic {valid} = 1'b0; always @({clock}) {valid} <= 1'b1; "
                enabled = f"!({disable}) && " if disable else ""
                trigger = f"{valid} && $past({enabled}({antecedent}))"
            expression = f"!({trigger}) || ({consequent})"
            if directive == "assert":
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
    """Split '@(clock) disable iff (cond) body' and return (clock, cond, body index)."""
    if tokens[index].text != "@" or tokens[index + 1].text != "(":
        raise fail(tokens[index], f"'{label}' has no explicit clock; write @(posedge clk)")
    end = match_forward(tokens, index + 1)
    clock = " ".join(t.text for t in tokens[index + 2 : end])
    index = end + 1
    disable = ""
    if tokens[index].text == "disable":
        if tokens[index + 1].text != "iff" or tokens[index + 2].text != "(":
            raise fail(tokens[index], f"'{label}' has a malformed 'disable iff'")
        end = match_forward(tokens, index + 2)
        disable = " ".join(t.text for t in tokens[index + 3 : end])
        index = end + 1
    if index >= close:
        raise fail(tokens[index], f"'{label}' has an empty body")
    return clock, disable, index
