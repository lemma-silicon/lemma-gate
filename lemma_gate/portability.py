"""Flag SVA that works in Yosys but is not portable IEEE 1800.

This is a source check against the language standard. It does not run a
commercial tool, and a clean result is not a statement by any tool vendor.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .lexer import match_forward, tokenize

_YOSYS_FUNCTIONS = {"$anyconst", "$anyseq", "$allconst", "$allseq", "$initstate"}
_YOSYS_ATTRIBUTES = {"anyconst", "anyseq", "allconst", "allseq", "gclk"}
_YOSYS_MACROS = {"FORMAL", "YOSYS", "SYMBIYOSYS"}
_DIRECTIVES = {"assert", "assume", "cover", "restrict"}
_TYPES = {"logic", "reg", "bit", "int", "integer"}


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    severity: str  # error | warning
    rule: str
    message: str

    def as_dict(self) -> dict:
        return asdict(self)


def check(sources: dict[str, str]) -> list[Finding]:
    """Check a set of SVA files. The keys are the names used in the findings."""
    findings: list[Finding] = []
    first_assertion = None
    has_bind = False
    for file, source in sorted(sources.items()):
        tokens = tokenize(source)
        words = [t.text for t in tokens] + [""] * 3
        has_bind |= "bind" in words
        default_clock = any(
            words[i] == "default" and words[i + 1] == "clocking" for i in range(len(tokens))
        )
        # A property that has its clock in its declaration needs none where it is used.
        clocked = {words[i + 1] for i, w in enumerate(words[:-3]) if w == "property"
                   and "@" in words[i + 2 : i + 2 + _up_to_the_clock(words[i + 2 :])]}  # fmt: skip
        depth = 0  # of begin/end, module bodies are 0

        def add(line: int, severity: str, rule: str, message: str, file: str = file) -> None:
            findings.append(Finding(file, line, severity, rule, message))

        for i, token in enumerate(tokens):
            text, following = token.text, words[i + 1]
            depth += (text == "begin") - (text == "end")
            if text in _YOSYS_FUNCTIONS:
                add(
                    token.line,
                    "error",
                    "yosys-function",
                    f"{text} exists only in Yosys; use an input or an undriven checker signal",
                )
            elif text == "(*":
                for inner in tokens[i + 1 : match_forward(tokens, i)]:
                    if inner.text in _YOSYS_ATTRIBUTES:
                        add(
                            inner.line,
                            "error",
                            "yosys-attribute",
                            f"(* {inner.text} *) has a formal meaning only in Yosys",
                        )
            elif text in ("`ifdef", "`ifndef", "`elsif") and following in _YOSYS_MACROS:
                add(
                    token.line,
                    "warning",
                    "yosys-macro",
                    f"{following} is a Yosys convention; other tools may skip this code",
                )
            elif text == "rand" and following in ("const", "reg", "logic"):
                add(
                    token.line,
                    "error",
                    "yosys-rand",
                    "'rand' on a module variable is a Yosys extension",
                )
            elif text == "restrict" and following != "property":
                add(
                    token.line,
                    "error",
                    "immediate-restrict",
                    "IEEE 1800 has 'restrict property' only",
                )
            elif text in _DIRECTIVES and following == "property":
                first_assertion = first_assertion or (file, token.line)
                needs = words[i + 3] != "@" and words[i + 3] not in clocked
                if words[i + 2] == "(" and needs and not default_clock:
                    add(
                        token.line,
                        "error",
                        "unclocked-property",
                        "a concurrent assertion needs a clocking event",
                    )
            elif text in _DIRECTIVES:
                first_assertion = first_assertion or (file, token.line)
            elif text == "initial":
                add(
                    token.line,
                    "warning",
                    "initial-state",
                    "formal tools start from the reset state; 'initial' may be ignored",
                )
            elif text in _TYPES and depth == 0 and _is_initialised(words, i):
                add(
                    token.line,
                    "warning",
                    "initial-state",
                    "formal tools start from the reset state; this initial value may be ignored",
                )
    if first_assertion and not has_bind:
        findings.append(
            Finding(*first_assertion, "warning", "no-bind",
                    "no 'bind' found; the checker cannot be attached without changing the RTL")
        )  # fmt: skip
    return sorted(findings, key=lambda f: (f.file, f.line, f.rule))


def _up_to_the_clock(words: list[str]) -> int:
    """How far to look for the "@" of a declaration: to the first word after its arguments."""
    return next((k + 2 for k, word in enumerate(words) if word == ";"), 0)


def _is_initialised(words: list[str], index: int) -> bool:
    """True for 'logic x = value;' in a module body."""
    for word in words[index + 1 :]:
        if word in (";", ",", ")", "") or word in _DIRECTIVES:
            return False
        if word == "=":
            return words[index - 1] not in ("localparam", "parameter", "(")
    return False
