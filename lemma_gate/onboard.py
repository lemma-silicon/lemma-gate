"""``lemma-gate init``: from a directory of RTL to a lemma.yaml that runs.

It reads the files that it is given and nothing else, and asks no model. From them it finds:

- the design: the module that the assertions are bound to, or the one that no other module uses,
  with every file that it needs, packages first;
- the assertions: files with ``bind``, or a checker whose ports have the names of the design;
- the clock and the reset with its level, from the design as slang elaborates it (switch.py). Only
  if slang cannot do that, they come from the text of the clocked blocks, and a note says so;
- the front end: slang, or sv2v if slang cannot elaborate the design;
- the Verilator rules that the RTL breaks today. They are waived by name in the config.

A choice that it cannot make is an error that says which option makes it. What the gate will not
like later, such as an operator that the engine cannot check, is said now.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import faults, formal, lint, lowering, ports, suite, switch, tools
from .config import Assurance, Config, ConfigError, Formal, Lint, Mutation, Reset, Suite, load
from .lexer import CLOSERS, OPENERS, LexError, Token, match_forward, tokenize
from .lowering import Aside, UnsupportedSVA, lower, parsed
from .tools import ToolError

SOURCES, HEADERS = (".sv", ".v", ".sva"), (".svh", ".vh")
_TEST = re.compile(r"(^|_)(tb|test|testbench)(_|$)")
_CLOCK = re.compile(r"(clk|clock|_ck)(_?[a-z]{0,6}\d*)?(_?i)?$|^(clk|clock)(_|$)")
_NO_CLOCK = re.compile(r"(^|_)(en|enable|gate|sel|valid|ready|req|ack|div|cfg)(_i)?$")
_RESET = re.compile(r"(rst|reset)")
_LOW = re.compile(r"(rst|reset)(_?n|_?ni|_?b|_?l)(_i|\d)?$|_n(i)?$|_b$")
_SIMULATION = {"$finish", "$stop", "$dumpfile", "$dumpvars", "$monitor"}
_ASSERTING = {"assert", "assume", "cover", "restrict"}
# A macro with such a name holds an assertion in most code bases, as `ASSERT(name, property) does.
_ASSERTING_MACRO = re.compile(r"`\w*(ASSERT|ASSUME|COVER|CHECK_PROP)\w*", re.IGNORECASE)
_DIRECTIVES = {
    "`include", "`define", "`undef", "`undefineall", "`ifdef", "`ifndef", "`elsif", "`else",
    "`endif", "`timescale", "`default_nettype", "`resetall", "`line", "`pragma", "`celldefine",
    "`endcelldefine", "`begin_keywords", "`end_keywords",
}  # fmt: skip
_DEFINE = re.compile(r"^[ \t]*`define[ \t]+(\w+)((?:\\\r?\n|[^\n])*)", re.MULTILINE)
# What the engine says at a statement that it cannot check: file:line: ERROR: ...
_ENGINE_ERROR = re.compile(
    r"^(?P<file>[^\s:]+):(?P<line>\d+): (?:ERROR|error): (?P<what>.+)$", re.M
)
_ENGINE_LIMIT = re.compile(r"unsupported|not supported|no global clocking|not valid in concurrent")
_STATEMENT = re.compile(r"\b(?P<label>[A-Za-z_]\w*): (?P<directive>assert|assume|cover) ")
MIRROR_MARKER = ".lemma-mirror"  # a folder with what lemma-gate mirror wrote
# How many mutants a first run grades. It should end while the user still watches.
FIRST_RUN = 60
LARGE = 1500  # word-level cells from which on the settings for large designs help


class OnboardError(ValueError):
    """The files do not say enough. The message names the option that does."""


@dataclass(frozen=True)
class Choices:
    """What the user decides. The defaults are those of ``init``."""

    defines: dict[str, str] = field(default_factory=dict)  # for every file
    sva_defines: tuple[str, ...] = ()  # for the assertions only
    set_aside: bool = False  # take out what the engine cannot check, and name it
    inline: bool = False  # grade the assertions in the RTL too
    assurance: bool = False
    strict: tuple[str, ...] = ()  # fault classes that are graded in full
    targets: tuple[str, ...] = ()  # files or modules in which faults are planted; none: all
    max_mutants: int = 0  # 0: FIRST_RUN
    depth: int = 0
    method: str | None = None  # in place of mutation.method; it is not written to lemma.yaml


@dataclass(frozen=True)
class Port:
    name: str
    direction: str
    kind: str  # its type as text, with packed dimensions, or ""
    unpacked: str = ""

    @property
    def one_bit(self) -> bool:
        return not self.unpacked and self.kind in ("", "logic", "bit")


@dataclass
class Source:
    """One file and what its text declares and uses."""

    path: Path
    text: str
    tokens: list[Token]
    modules: list[str] = field(default_factory=list)
    packages: list[str] = field(default_factory=list)
    interfaces: list[str] = field(default_factory=list)
    binds: list[tuple[str, str]] = field(default_factory=list)  # (target, checker)
    includes: set[str] = field(default_factory=set)
    macros: set[str] = field(default_factory=set)  # that the file uses
    asserts: int = 0
    immediate: int = 0

    @property
    def declares(self) -> list[str]:
        return [*self.packages, *self.interfaces, *self.modules]


@dataclass
class Found:
    """The project as ``init`` sees it."""

    top: str
    clock: str
    reset: Reset | None
    rtl: list[Path]
    headers: list[Path]
    sva: list[Path]
    starter: str = ""  # the text of a new checker, if there are no assertions
    binding: str = ""  # the text of a new bind file, if a checker is not bound
    more_clocks: list[str] = field(default_factory=list)
    more_resets: list[Reset] = field(default_factory=list)
    macros: bool = False  # the assertions, or some of them, come from macros
    inner: int = 0  # assertions in the RTL
    aside: dict[str, Aside] = field(default_factory=dict)  # what was taken out, by name
    notes: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # the gate stops at these


# ------------------------------------------------------------------- Reading files


def collect(paths: Iterable[Path]) -> list[Path]:
    """Every HDL file below the paths, without hidden folders and the output of lemma-gate."""
    found: dict[Path, None] = {}
    for path in paths:
        if path.is_file():
            found[path.resolve()] = None
        elif path.is_dir():
            for folder, inner, names in os.walk(path.resolve()):
                here = Path(folder)
                inner[:] = sorted(
                    d for d in inner
                    if not d.startswith(".")
                    and not any((here / d / m).is_file() for m in (formal.MARKER, MIRROR_MARKER))
                )  # fmt: skip
                for name in sorted(names):
                    if name.endswith((*SOURCES, *HEADERS)) and not name.startswith("."):
                        found[here / name] = None
        else:
            raise OnboardError(f"there is no {path}")
    return list(found)


def read(path: Path) -> Source:
    text = path.read_text(encoding="utf-8")
    source = Source(path, text, tokenize(text))
    words = [t.text for t in source.tokens] + [""] * 4
    for i, word in enumerate(words[:-4]):
        before, after = words[i - 1] if i else "", words[i + 1]
        if word in ("module", "package", "interface") and before not in ("bind", "virtual"):
            name = words[i + 2] if after in ("automatic", "static") else after
            if re.fullmatch(r"[A-Za-z_]\w*", name):
                getattr(source, f"{word}s").append(name)
        elif word == "bind" and re.fullmatch(r"[A-Za-z_]\w*", words[i + 2]):
            source.binds.append((after, words[i + 2]))
        elif word == "`include" and source.tokens[i + 1].kind == "string":
            source.includes.add(Path(after.strip('"')).name)
        elif word in _ASSERTING and after == "property":
            source.asserts += word == "assert"
        elif word == "assert" and after in ("(", "#", "final"):
            source.immediate += 1
        elif word.startswith("`") and word not in _DIRECTIVES and before not in ("`define",):
            source.macros.add(word)
            source.asserts += bool(_ASSERTING_MACRO.fullmatch(word)) and after == "("
    return source


def read_all(paths: Iterable[Path]) -> tuple[list[Source], list[str]]:
    sources, notes = [], []
    for path in paths:
        try:
            sources.append(read(path))
        except UnicodeDecodeError:
            notes.append(f"{path.name} was left out, because it is not UTF-8 text. Convert it, for "
                         "example with iconv -f latin1 -t utf-8")  # fmt: skip
        except LexError as error:
            notes.append(f"{path.name} was left out: {error}")
    return sources, notes


# --------------------------------------------------------------------- The design


def port_list(source: Source, name: str) -> tuple[str, str, list[Port]]:
    """(imports, parameters, ports) of a module, also if its ports are declared in the body."""
    try:
        text = ports.ansi(source.text, name)
        tokens, first, opening, close = ports.find_header(text, name)
    except ConfigError as error:
        raise OnboardError(f"{error}, so no assertion can observe it") from error
    head = tokens[first + 2 : opening]
    at = next((k for k, t in enumerate(head) if t.text == "#"), None)
    parameters = ""
    if at is not None:
        end = match_forward(head, at + 1)
        parameters = text[head[at + 1].end : head[end].start].strip()
        head = head[:at]
    imports = text[head[0].start : head[-1].end] if head else ""
    found: list[Port] = []
    direction = kind = ""
    for part in _entries(tokens[opening + 1 : close]):
        if part[0].text in ("input", "output", "inout"):
            direction, kind, part = part[0].text, "", part[1:]
            fresh = True
        else:
            fresh = False
        name_at = _name_of(part)
        given = _type(text, part[:name_at])
        kind = given if fresh or given else kind
        if part[name_at].kind != "ident":
            continue
        rest = part[name_at + 1 :]
        cut = next((k for k, t in enumerate(rest) if t.text == "="), len(rest))
        found.append(Port(part[name_at].text, direction, kind, _slice(text, rest[:cut])))
    return imports, parameters, found


def _entries(tokens: list[Token]) -> list[list[Token]]:
    parts: list[list[Token]] = [[]]
    depth = 0
    for token in tokens:
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        if token.text == "," and depth == 0:
            parts.append([])
        else:
            parts[-1].append(token)
    return [p for p in parts if p]


def _name_of(part: list[Token]) -> int:
    """The place of the name: the last word outside of brackets, before a default value."""
    depth, found = 0, 0
    for k, token in enumerate(part):
        if token.text == "=" and depth == 0:
            break
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        if token.kind == "ident" and depth == 0:
            found = k
    return found


def _type(text: str, part: list[Token]) -> str:
    """The type of a port as a checker declares it: a value, and no net."""
    kept = [t for t in part if t.text not in ("wire", "var", "reg", "tri", "uwire")]
    shown = _slice(text, kept)
    if not shown and len(kept) != len(part):
        return "logic"
    return f"logic {shown}" if shown.startswith("[") or shown.startswith("signed") else shown


def _slice(text: str, part: list[Token]) -> str:
    return " ".join(text[part[0].start : part[-1].end].split()) if part else ""


def macro_bodies(sources: list[Source]) -> dict[str, list[Token]]:
    """{`NAME: the tokens of all its definitions, and of those of the macros that it uses}."""
    direct: dict[str, list[Token]] = {}
    for source in sources:
        for name, body in _DEFINE.findall(source.text):
            try:
                direct.setdefault(f"`{name}", []).extend(tokenize(body.replace("\\\n", "\n")))
            except LexError:
                continue  # half a string or a comment, which only the preprocessor can read

    def whole(name: str, seen: tuple[str, ...]) -> list[Token]:
        tokens = list(direct[name])
        for inner in {t.text for t in direct[name]} & set(direct) - {*seen, name}:
            tokens += whole(inner, (*seen, name))
        return tokens

    return {name: whole(name, ()) for name in direct}


def uses(source: Source, names: set[str], bodies: dict[str, list[Token]] | None = None) -> set[str]:
    """Which of these modules, packages and interfaces the text of a file refers to.

    A macro can hold an instance too. ``bodies`` are the macros of the project.
    """
    found = _named(source.tokens, names)
    for macro in sorted(source.macros & set(bodies or {})):
        found |= _named(bodies[macro], names)
    return found


def _named(tokens: list[Token], names: set[str]) -> set[str]:
    found = set()
    for i, token in enumerate(tokens[:-1]):
        if token.kind != "ident" or token.text not in names:
            continue
        before, after = tokens[i - 1].text if i else "", tokens[i + 1]
        if before in ("module", "package", "interface", ".", "endmodule", ":"):
            continue
        if after.kind == "ident" or after.text in ("#", "::", ".", "("):
            found.add(token.text)
    return found


def _is_test(source: Source, name: str) -> bool:
    if _TEST.search(name.lower()):
        return True
    words = {t.text for t in source.tokens}
    try:
        return bool(words & _SIMULATION) and not port_list(source, name)[2]
    except (OnboardError, LexError):
        return bool(words & _SIMULATION)


def discover(
    paths: list[Path], top: str = "", sva: Iterable[Path] = (), clock: str = "", reset: str = "",
    choices: Choices = Choices(),
) -> Found:  # fmt: skip
    """Everything that the config needs. ``paths`` and ``sva`` are what the user named."""
    sources, notes = read_all(collect([*paths, *sva]))
    try:
        return _discover(sources, notes, top, sva, clock, reset, choices)
    except OnboardError as error:
        if not notes:
            raise
        raise OnboardError(f"{error}. Note that {'; '.join(notes)}") from error


def _discover(
    sources: list[Source], notes: list[str], top: str, sva: Iterable[Path], clock: str,
    reset: str, choices: Choices,
) -> Found:  # fmt: skip
    given = {p.resolve() for p in collect(sva)}
    checkers = {checker for s in sources for _, checker in s.binds}
    included = {name for s in sources for name in s.includes}

    def is_sva(s: Source) -> bool:
        if s.path in given:
            return True
        if given:  # then only a checker that a given file binds is one too
            named = {c for g in sources if g.path in given for _, c in g.binds}
            return bool(named & set(s.modules))
        return bool(s.binds) or bool(checkers & set(s.modules))

    headers = [
        s.path for s in sources if s.path.suffix in HEADERS or s.path.name in included
    ]  # fmt: skip
    plain = [s for s in sources if s.path not in headers]
    asserting = [s for s in plain if is_sva(s)]
    design = [s for s in plain if not is_sva(s)]
    top = top or _find_top(design, asserting)
    owner = _owner(design, top)
    if owner is None:
        mixed = _owner(asserting, top)
        if mixed:
            _refuse_mixed(mixed, top)
        raise OnboardError(f"no file declares module {top}")
    loose = []
    bodies = macro_bodies(sources)
    if any(s.binds for s in asserting):
        # A directory can hold the checkers of several blocks. Those of other blocks stay out.
        inside = set(_closure(design, owner, [], bodies))
        modules = {m for s in design if s.path in inside for m in s.modules}
        asserting, others = _of_this_design(asserting, modules)
        if others:
            notes.append(f"not bound to {top}, and left out: {_listed(others)}")
        if not asserting:
            raise OnboardError(f"no 'bind' among the assertions names {top} or a module below it")
    else:
        # With no 'bind' at all, a checker whose ports have the names of the design is bound here.
        asserting, loose = _unbound([*design, *asserting], owner, top)
        if given and not asserting:
            raise OnboardError(
                f"nothing binds the files of --sva to {top}, and no module in them has only ports "
                "with the names of the design"
            )
        design = [s for s in design if s not in asserting]
    rtl = _closure([*design, *asserting], owner, asserting, bodies)
    unused = [s for s in design if s.path not in rtl]
    if unused:
        notes.append(f"not needed by {top}, and left out: {_listed(unused)}")
    _, parameters, found_ports = port_list(owner, top)
    seen, why = _stage0(top, rtl, headers, choices.defines)
    if seen:
        clock_name, others = _clocks_of(seen, top, clock)
        first, *more = _resets_of(seen, top, reset, [clock_name, *others]) or [None]
        notes += _what_it_is(seen, [clock_name, *others], first)
    else:
        clock_name, others = _find_clock(owner, top, found_ports, clock)
        first, *more = _find_resets(owner, top, found_ports, reset, [clock_name, *others]) or [None]
        notes.append(f"the clock and the reset were read from the text of {top}, and not from the "
                     f"elaborated design, because {why}. Check them in lemma.yaml")  # fmt: skip
    if others:
        notes.append(
            f"{top} has {len(others) + 1} clocks, so the config says multiclock: true. Each clock "
            "can then rise in any step. Metastability is not modelled"
        )
    chosen = [s for s in design if s.path in rtl]
    found = Found(
        top, clock_name, first, rtl, headers, [s.path for s in asserting], notes=notes,
        more_clocks=others, more_resets=more,
        macros=any(_ASSERTING_MACRO.fullmatch(m) for s in asserting for m in s.macros),
        inner=sum(s.asserts for s in chosen),
    )  # fmt: skip
    if ports.ansi(owner.text, top) != owner.text:
        found.notes.append(
            f"{top} declares its ports in the body (Verilog-1995). Late-output faults (class "
            "temporal) are not made for it; those of the other classes are"
        )
    if found.reset is None:
        found.notes.append("no reset was found; name it with --reset if there is one")
    _look_at_assertions(found, asserting, chosen, choices)
    if loose:
        found.binding = _bind(top, loose, parameters)
        found.notes.append(f"{', '.join(s.modules[0] for s, _ in loose)} was not bound to {top}; "
                           "a bind file connects its ports by name")  # fmt: skip
    if not asserting and not (choices.inline and found.inner):
        found.starter = starter(owner, top, clock_name, found.reset, seen)
    return found


def _listed(sources: list[Source]) -> str:
    names = [s.path.name for s in sources]
    return ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")


def _of_this_design(
    asserting: list[Source], modules: set[str]
) -> tuple[list[Source], list[Source]]:
    """(files that bind a checker to one of these modules, with those checkers; the others)"""
    kept = [s for s in asserting if any(target in modules for target, _ in s.binds)]
    wanted = {checker for s in kept for target, checker in s.binds if target in modules}
    names = {m for s in asserting for m in s.declares}
    while True:
        more = [s for s in asserting if s not in kept and wanted & set(s.declares)]
        if not more:
            break
        kept += more
        wanted |= set().union(*(uses(s, names) for s in more))  # a checker can use another one
    kept = [s for s in asserting if s in kept]
    return kept, [s for s in asserting if s not in kept]


def _refuse_mixed(source: Source, top: str) -> None:
    raise OnboardError(
        f"{source.path.name} holds both {top} and its checker or 'bind'. Move the assertions to a "
        "file of their own, so that the gate can tell what it grades"
    )


def _is_checker(source: Source, name: str) -> bool:
    """A module with assertions that drives nothing."""
    if not source.asserts or len(source.modules) != 1:
        return False
    try:
        return all(p.direction == "input" for p in port_list(source, name)[2])
    except (OnboardError, LexError):
        return False


def _owner(sources: list[Source], module: str) -> Source | None:
    owners = [s for s in sources if module in s.modules]
    if len(owners) > 1:
        names = " and ".join(str(s.path) for s in owners)
        raise OnboardError(f"module {module} is declared twice, in {names}; name the right files")
    return owners[0] if owners else None


def _find_top(design: list[Source], asserting: list[Source]) -> str:
    modules = {m for s in design for m in s.modules}
    for source in asserting:
        for target, _ in source.binds:
            if target in source.modules:
                _refuse_mixed(source, target)
    if not modules:
        raise OnboardError("no file declares a module")
    bound = sorted({target for s in asserting for target, _ in s.binds} & modules)
    if len(bound) == 1:
        return bound[0]
    if len(bound) > 1:
        raise OnboardError(f"the assertions are bound to {', '.join(bound)}; choose with --top")
    used = set().union(*(uses(s, modules) for s in design))
    own = {m for s in design for m in s.modules if not _is_test(s, m) and not _is_checker(s, m)}
    # A module that only a testbench uses is a top too.
    inner = set().union(
        *(uses(s, modules) for s in design if not all(_is_test(s, m) for m in s.modules)), set()
    )
    roots = sorted(own - inner) or sorted(own - used)
    if len(roots) == 1:
        return roots[0]
    if not roots:
        raise OnboardError("every module is used by another one; choose with --top")
    raise OnboardError(f"there are {len(roots)} top modules: {', '.join(roots)}; "
                       "choose with --top")  # fmt: skip


def _closure(
    sources: list[Source], owner: Source, asserting: list[Source], bodies: dict[str, list[Token]]
) -> list[Path]:
    """The files that the design and its checkers need, each after those that it needs."""
    names: dict[str, list[Source]] = {}
    for s in sources:
        for name in s.declares:
            names.setdefault(name, []).append(s)
    ordered: dict[Path, None] = {}
    open_: set[Path] = set()

    def visit(source: Source) -> None:
        if source.path in ordered or source.path in open_:
            return
        open_.add(source.path)
        for name in sorted(uses(source, set(names), bodies)):
            owners = [s for s in names[name] if s is not source]
            if len(owners) > 1:
                raise OnboardError(
                    f"{name} is declared twice, in {owners[0].path} and {owners[1].path}; name the "
                    "right files"
                )
            if owners and owners[0] not in asserting:
                visit(owners[0])
        ordered[source.path] = None

    # A checker can need a package that the design does not.
    packages = {n for s in sources for n in s.packages}
    for checker in asserting:
        for name in sorted(uses(checker, packages)):
            if names[name][0] not in asserting:
                visit(names[name][0])
    visit(owner)
    by_path = {s.path: s for s in sources}
    return sorted(ordered, key=lambda p: bool(by_path[p].modules))  # packages first, else as is


# --------------------------------------------------------------- Clock and reset


def _stage0(
    top: str, rtl: list[Path], headers: list[Path], defines: dict[str, str]
) -> tuple[switch.Switch | None, str]:
    """(the design as slang elaborates it, "") or (None, why there is none)."""
    folders = [w for d in dict.fromkeys(h.parent for h in headers) for w in ("-I", str(d))]
    first = ""
    for extra in ({}, {"SYNTHESIS": ""}):  # in the order of choose_frontend
        given = {**defines, **extra}
        words = [w for k, v in given.items() for w in ("-D", f"{k}={v}" if v else k)]
        try:
            files = [str(p) for p in rtl]
            names = {str(p): p.name for p in rtl}
            return switch.read(top, files, Path.cwd(), (), [*words, *folders], names), ""
        except ToolError as error:
            first = first or str(error)
    return None, first


def _clocks_of(seen: switch.Switch, top: str, given: str) -> tuple[str, list[str]]:
    if given:
        first, *more = given.replace(",", " ").split()
        for name in (first, *more):
            if not seen.port(name):
                raise OnboardError(f"--clock: {name} is not a port of {top}")
        return first, more
    names = list(dict.fromkeys(c["signal"] for c in seen.clocks))
    if not names:
        raise OnboardError(
            f"no input of {top} clocks a register; name the clock with --clock. A block without a "
            "clock cannot be graded"
        )
    return names[0], names[1:]


def _resets_of(seen: switch.Switch, top: str, given: str, clocks: list[str]) -> list[Reset]:
    """One reset, or with several clocks every one that works without a clock."""
    levels: dict[str, str] = {}
    for row in seen.resets:
        levels.setdefault(row["signal"], row["active"])
    if given:
        found = []
        for word in given.replace(",", " ").split():
            name, _, level = word.partition(":")
            if not seen.port(name) or level not in ("", "low", "high"):
                raise OnboardError(f"--reset takes a port of {top}, as in rst_n or rst_n:low")
            found.append(Reset(name, level or levels.get(name) or _level(name)))
        return found
    rows = [r for r in seen.resets if r["signal"] not in clocks]
    if len(clocks) > 1 and any(r["kind"] == switch.ASYNCHRONOUS for r in rows):
        rows = [r for r in rows if r["kind"] == switch.ASYNCHRONOUS]
    names = list(dict.fromkeys(r["signal"] for r in rows))
    return [Reset(n, levels[n]) for n in (names if len(clocks) > 1 else names[:1])]


def _what_it_is(seen: switch.Switch, clocks: list[str], reset: Reset | None) -> list[str]:
    """One line on what the clock, the reset and the parameters are, and where that stands."""
    said = []
    for row in seen.clocks:
        if row["signal"] == clocks[0]:
            said.append(f"{row['signal']} clocks {row['blocks']} block(s), first at "
                        f"{row['file']}:{row['line']}")  # fmt: skip
            break
    for row in seen.resets:
        if reset and (row["signal"], row["active"]) == (reset.signal, reset.active):
            said.append(f"{row['signal']} is a reset, {row['kind']} and active {row['active']}, "
                        f"first at {row['file']}:{row['line']}")  # fmt: skip
            break
    if off := [name for name, on in seen.flags.items() if not on]:
        said.append(f"switched off by a parameter: {', '.join(off)}")
    return [f"elaborated with slang: {'; '.join(said)}"] if said else []


def _blocks(owner: Source, top: str) -> list[tuple[str, str]]:
    """(event, reset condition) of each clocked block of the top module."""
    tokens = owner.tokens
    start = next(k for k in range(len(tokens)) if tokens[k].text == "module"
                 and top in (tokens[k + 1].text, tokens[k + 2].text))  # fmt: skip
    end = next((k for k in range(start, len(tokens)) if tokens[k].text == "endmodule"), len(tokens))
    return [(e, c) for e, c, _ in faults.clocked_blocks(tokens, (start, end))]


def _edges(event: str) -> list[tuple[str, str]]:
    return re.findall(r"(posedge|negedge) (\w+)", event)


def _find_clock(
    owner: Source, top: str, found: list[Port], given: str
) -> tuple[str, list[str]]:  # fmt: skip
    inputs = [p.name for p in found if p.direction == "input" and p.one_bit]
    if given:
        first, *more = given.replace(",", " ").split()
        for name in (first, *more):
            if name not in [p.name for p in found]:
                raise OnboardError(f"--clock: {name} is not a port of {top}")
        return first, more
    counts: Counter[str] = Counter()
    for event, condition in _blocks(owner, top):
        for _, name in _edges(event):
            if name in inputs and name not in condition.split() and not _RESET.search(name.lower()):
                counts[name] += 1
    named = [n for n in inputs if _CLOCK.search(n.lower()) and not _NO_CLOCK.search(n.lower())]
    candidates = [n for n, _ in counts.most_common()] or named
    if not candidates:
        raise OnboardError(
            f"no clock was found among the inputs of {top}; name it with --clock. A block without "
            "a clock cannot be graded"
        )
    return candidates[0], [n for n in dict.fromkeys([*candidates[1:], *named])
                           if n != candidates[0]]  # fmt: skip


def _find_reset(owner: Source, top: str, found: list[Port], given: str, clock: str) -> Reset | None:
    inputs = [p.name for p in found if p.direction == "input" and p.one_bit]
    if given:
        name, _, level = given.partition(":")
        if name not in [p.name for p in found] or level not in ("", "low", "high"):
            raise OnboardError(f"--reset takes a port of {top}, as in rst_n or rst_n:low")
        return Reset(name, level or _level(name))
    seen: Counter[tuple[str, str]] = Counter()
    for event, condition in _blocks(owner, top):
        words = condition.split()
        for edge, name in _edges(event):
            if name in inputs and name != clock:
                seen[name, "low" if edge == "negedge" else "high"] += 1
        for k, word in enumerate(words):
            if word in inputs and word != clock:
                inverted = k > 0 and words[k - 1] in ("!", "~")
                seen[word, "low" if inverted or "== 1'b0" in condition else "high"] += 1
    if seen:
        (name, level), _ = seen.most_common(1)[0]
        return Reset(name, level)
    named = [n for n in inputs if _RESET.search(n.lower()) and n != clock]
    return Reset(named[0], _level(named[0])) if named else None


def _find_resets(
    owner: Source, top: str, found: list[Port], given: str, clocks: list[str]
) -> list[Reset]:
    """One reset, or with several clocks every input that is named like one."""
    if given:
        words = given.replace(",", " ").split()
        return [r for w in words if (r := _find_reset(owner, top, found, w, clocks[0]))]
    first = _find_reset(owner, top, found, "", clocks[0])
    if first is None or len(clocks) == 1:
        return [first] if first else []
    named = [
        p.name for p in found
        if p.direction == "input" and p.one_bit and _RESET.search(p.name.lower())
        and p.name not in (first.signal, *clocks)
    ]  # fmt: skip
    return [first, *(Reset(n, _level(n)) for n in named)]


def _level(name: str) -> str:
    return "low" if _LOW.search(name.lower()) else "high"


# -------------------------------------------------------------------- Assertions


def _unbound(
    design: list[Source], owner: Source, top: str
) -> tuple[list[Source], list[tuple[Source, list[str]]]]:
    """Checkers without ``bind``: modules with assertions whose ports all exist in the design."""
    inside = {t.text for t in owner.tokens if t.kind == "ident"}
    modules = {m for s in design for m in s.modules}
    used = set().union(*(uses(s, modules) for s in design))
    checkers, loose = [], []
    for source in design:
        name = source.modules[0] if source.modules else ""
        if source is owner or name in used or not _is_checker(source, name):
            continue
        found = port_list(source, name)[2]
        if found and all(p.name in inside for p in found):
            checkers.append(source)
            loose.append((source, [p.name for p in found]))
    return checkers, loose


def _bind(top: str, loose: list[tuple[Source, list[str]]], parameters: str) -> str:
    own = set(_parameter_names(parameters))
    text = ["// Written by lemma-gate init: it connects each checker by the names of its ports.\n"]
    for source, names in loose:
        checker = source.modules[0]
        wanted = [n for n in _parameter_names(port_list(source, checker)[1]) if n in own]
        values = f" #({', '.join(f'.{n}({n})' for n in wanted)})" if wanted else ""
        links = ",\n".join(f"  .{n}({n})" for n in names)
        text.append(f"bind {top} {checker}{values} u_{checker} (\n{links}\n);\n")
    return "\n".join(text)


def _parameter_names(parameters: str) -> list[str]:
    """The parameters that an instance can set. A local one or a type is not among them."""
    names, local = [], False
    for part in _entries(tokenize(parameters)):
        if part[0].text in ("parameter", "localparam"):
            local = part[0].text == "localparam"
        if not local and not any(t.text == "type" for t in part):
            names.append(part[_name_of(part)].text)
    return names


def _look_at_assertions(
    found: Found, asserting: list[Source], design: list[Source], choices: Choices
) -> None:
    """Say now what the gate would say later about each suite."""
    count = 0
    texts = {str(s.path): s.text for s in asserting}
    try:
        renames = lowering.distinct(texts) if not found.macros and not choices.set_aside else []
    except UnsupportedSVA:
        renames = []  # the loop below says what is wrong
    found.notes += _named_again(renames)
    for source in asserting:
        # What is made by a macro is read later, when the tools have expanded it.
        if not found.macros and not choices.set_aside:
            try:
                own = [r for r in renames if r.file == str(source.path)]
                text = lowering.renamed(source.text, own)
                count += len(lower(text, source.path.name).assertions)
            except UnsupportedSVA as error:
                found.problems.append(str(error))
        if source.immediate:
            found.notes.append(
                f"{source.path.name} has {source.immediate} immediate assertion(s). Only "
                "'assert property' is graded"
            )
    later = found.macros or choices.set_aside
    if asserting and not count and not found.problems and not later:
        found.problems.append("the SVA files hold no 'assert property'")
    inner = sum(s.asserts + s.immediate for s in design)
    if inner and not choices.inline:
        found.notes.append(
            f"{inner} assertion(s) stand inside the RTL. They are checked, and they never count "
            "as the reason for a kill; to grade them, use --inline or move them to a checker"
        )


def _named_again(renames: list[lowering.Rename]) -> list[str]:
    return [
        f"{r.label} is used more than once; the one at {Path(r.file).name}:{r.line} is called "
        f"{r.name}"
        for r in renames
    ]


def starter(
    owner: Source, top: str, clock: str, reset: Reset | None, seen: switch.Switch | None = None
) -> str:
    """A checker with every port, one assertion that is always true, and examples to adapt."""
    imports, parameters, found = port_list(owner, top)
    name = f"{top}_sva"
    width = max(len(p.kind or "logic") for p in found)
    lines = ",\n".join(
        f"  input {(p.kind or 'logic').ljust(width)} {p.name}{' ' * bool(p.unpacked)}{p.unpacked}"
        for p in found
    )
    head = f" #(\n  {parameters}\n)" if parameters else ""
    values = _parameter_names(parameters)
    passed = f" #({', '.join(f'.{v}({v})' for v in values)})" if values else ""
    links = ",\n".join(f"  .{p.name}({p.name})" for p in found)
    off = ""
    if reset:
        off = f" disable iff ({'!' * (reset.active == 'low')}{reset.signal})"
    at = f"@(posedge {clock})"
    running = f"{'!' * (reset.active == 'high')}{reset.signal}" if reset else "1'b1"
    outputs = [p.name for p in found if p.direction == "output"]
    out = outputs[0] if outputs else "an_output"
    under = f"{'!' * (reset.active == 'low')}{reset.signal}" if reset else "in_reset"
    elaborated = ""
    if seen and seen.parameters:
        shown = ", ".join(f"{p['name']} = {p['value']}" for p in seen.parameters)
        elaborated = f"\n//\n// Elaborated with {shown}."
    return f"""\
// Starter checker for {top}, written by lemma-gate init.
//
// a_placeholder is always true, so it notices no fault. It is here so that the gate runs, and the
// first report lists the faults that nothing catches yet. Replace it with your own assertions.\
{elaborated}
module {name}{f" {imports}" if imports else ""}{head} (
{lines}
);

  a_placeholder: assert property ({at} {running} || !({running}));
  c_out_of_reset: cover property ({at} {running});

  // Examples to adapt. A property can also be named, and ##[1:3], $past, $stable and $rose work.
  //
  // a_reset: assert property ({at} {under} |=> {out} == '0);
  // a_hold:  assert property ({at}{off} valid && !ready |=> valid && $stable(data));
  // a_reply: assert property ({at}{off} request |-> ##[1:4] response);

endmodule

bind {top} {name}{passed} u_{name} (
{links}
);
"""


# ------------------------------------------------------------- Front end and lint


def choose_frontend(
    config: Config, progress: Callable[[str], None] = lambda _: None
) -> tuple[Config, str]:
    """The config with the first front end that elaborates the RTL and its assertions, and "" or
    the reason why none does. Without the tools it stays as it is."""
    attempts = [replace(config, frontend="slang")]
    if "SYNTHESIS" not in config.defines:
        # Many designs hide simulation code, and assertions that no engine reads, behind it.
        attempts.append(replace(attempts[0], defines={**config.defines, "SYNTHESIS": ""}))
    if tools.shutil.which("sv2v") and not (config.suite.inline or config.multiclock):
        attempts.append(replace(config, frontend="verilog"))
    first = ""
    for attempt in attempts:
        error = elaborate(attempt)
        used = attempt.frontend + " with SYNTHESIS defined" * (attempt.defines != config.defines)
        progress(f"front end    {used}: {'ok' if not error else 'cannot elaborate the design'}")
        if not error:
            return attempt, ""
        first = first or error
    return config, first


def elaborate(config: Config) -> str:
    """Read the design with its assertions as the gate does. Return an error, or ""."""
    with tempfile.TemporaryDirectory(prefix="lemma-init-") as scratch:
        try:
            workspace = formal.Workspace(config, Path(scratch) / "work")
            words = [*workspace.reader(), *workspace.tops(), *ports.arguments(config)]
            staged = dict(workspace.job_files(None))
            words += [
                f"../{staged[n]}" if n in workspace.inline else n for n in workspace.job_sources()
            ]
            script = f"{' '.join(words)}; hierarchy -check -top {config.top}"
            code, output = tools.run(["yosys", "-q", "-p", script], workspace.path / "src", 300)
        except (ToolError, UnsupportedSVA, ConfigError) as error:
            return str(error)
    if code == 0:
        return ""
    lines = [line.strip() for line in output.splitlines() if "error:" in line.lower()]
    return "\n".join(lines[:5]) or output.strip()[-300:]


def refused(config: Config, error: str) -> dict[str, Aside]:
    """The statements that ``error`` is about, if it says that the engine lacks something.

    An error of another kind, for example a name that does not exist, is for the user to repair.
    """
    places = {
        (m["file"], int(m["line"])): m["what"] for m in _ENGINE_ERROR.finditer(error)
        if _ENGINE_LIMIT.search(m["what"])
    }  # fmt: skip
    if not places:
        return {}
    found = {}
    with tempfile.TemporaryDirectory(prefix="lemma-init-") as scratch:
        workspace = formal.Workspace(config, Path(scratch) / "work")
        for name, lowered in workspace.lowered.items():
            lines = lowered.text.split("\n")
            staged = f"../inline/{name}" if name in workspace.inline else name
            for (file, line), what in places.items():
                if file not in (name, staged) or line > len(lines):
                    continue
                for m in _STATEMENT.finditer(lines[line - 1]):
                    if m["label"] in lowered.lines:
                        found[m["label"]] = Aside(m["label"], m["directive"], line, what)
    return found


def waivers(config: Config) -> tuple[tuple[str, ...], list[str]]:
    """The Verilator rules that the RTL breaks today, and the errors that cannot be waived.

    Verilator gets the assertions as the gate will give them to it. So this says no more and no
    less than a run of the gate, also for a suite with macros or with ``$global_clock``.
    """
    with tempfile.TemporaryDirectory(prefix="lemma-init-") as scratch:
        workspace = formal.Workspace(config, Path(scratch).resolve() / "work")
        found = lint.check(config, prepared=workspace.prepared())
    messages = found["rtl_strict"]["messages"]
    rules = {m["rule"] for m in messages if m["severity"] == "warning" and m["rule"]}
    errors = [
        f"Verilator: {m['file']}:{m['line']}: {m['message']}"
        for m in [*messages, *found["rtl_with_sva"]["messages"]]
        if m["severity"] == "error"
    ]
    return tuple(sorted(rules)), list(dict.fromkeys(errors))[:5]


# ------------------------------------------------------------------------ Writing


def _targets(found: Found, named: tuple[str, ...]) -> list[Path]:
    """The RTL files that ``--target`` names, by a path, a file name or a module."""
    chosen = {}
    for name in named:
        owners = [
            p for p in found.rtl if p == Path(name).resolve() or p.name == name
            or name in read(p).modules
        ]  # fmt: skip
        if len(owners) != 1:
            raise OnboardError(f"--target: {name} names {len(owners)} RTL files of the design")
        chosen[owners[0]] = None
    return [p for p in found.rtl if p in chosen]


def read_suite(found: Found, config: Config, choices: Choices) -> Config:
    """The config with the section ``suite`` that these assertions need.

    The macros are expanded here for the first time. So this is where it shows which statements
    the engine cannot check. With ``set_aside`` each of them is named in the config, and
    otherwise each is a problem.
    """
    inline = choices.inline and bool(found.inner)
    expanded = found.macros or inline
    settings = Suite(expanded, choices.sva_defines if expanded else (), (), inline)
    config = replace(config, suite=settings)
    if not settings.expand_macros and not choices.set_aside:
        return config
    count, inner = 0, 0
    with tempfile.TemporaryDirectory(prefix="lemma-init-") as scratch:
        for path in config.inputs:
            staged = Path(scratch) / config.name(path)
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        texts = {}
        for path in (*config.sva, *(config.rtl if inline else ())):
            name = config.name(path)
            try:
                text = suite.expand(config, name, Path(scratch))
                if path not in config.rtl or parsed(text, name)[1]:
                    lowering.distinct({name: text})  # each statement can be read
                    texts[name] = text
            except (ToolError, UnsupportedSVA) as error:
                found.problems.append(str(error))
        renames = lowering.distinct(texts)
        found.notes += [n for n in _named_again(renames) if n not in found.notes]
        modules = {config.name(p) for p in config.rtl}
        for name, text in texts.items():
            rtl = name in modules
            try:
                text = lowering.renamed(text, [r for r in renames if r.file == name])
                read = lower(text, name, set_aside=True, rtl=rtl)
            except UnsupportedSVA as error:
                found.problems.append(str(error))
                continue
            count += len(read.assertions)
            inner += len(read.assertions) if rtl else 0
            for aside in read.aside:
                if choices.set_aside:
                    found.aside[aside.name] = aside
                else:
                    found.problems.append(f"{name}:{aside.line}: {aside.reason}")
    if not count and not found.problems:
        found.problems.append("no assertion is left that can be graded")
    if inline and not inner:  # the macros in the RTL made something else
        settings = replace(settings, inline=False)
    return replace(config, suite=replace(settings, set_aside=tuple(sorted(found.aside))))


def write(
    found: Found, out: Path, force: bool, progress: Callable[[str], None],
    choices: Choices = Choices(),
) -> Config:  # fmt: skip
    """Write lemma.yaml, and the starter or bind file that it needs. Return the config."""
    folder = out.resolve().parent
    new = {out.resolve(): ""}
    if found.starter:
        new[folder / f"{found.top}_sva.sv"] = found.starter
    if found.binding:
        new[folder / f"{found.top}_bind.sv"] = found.binding
    for path in new:
        if path.exists() and not force:
            raise OnboardError(f"{path} exists; use --force to replace it, or another --out")
    folder.mkdir(parents=True, exist_ok=True)
    for path, text in new.items():
        if text:
            path.write_text(text, encoding="utf-8")
            found.sva.append(path)
    for path in (*found.rtl, *found.headers, *found.sva):
        if not re.fullmatch(r"[\w./+-]+", os.path.relpath(path, folder)):
            raise OnboardError(f"the tools cannot read a path with this name: {path}")

    config = Config(
        path=out.resolve(), top=found.top, clock=found.clock, reset=found.reset,
        rtl=tuple(found.rtl), sva=tuple(found.sva), headers=tuple(found.headers),
        formal=Formal(depth=choices.depth or (24 if found.more_clocks else Formal.depth)),
        lint=Lint(), defines=dict(choices.defines),
        mutation=Mutation(
            targets=tuple(
                Path(os.path.relpath(p, folder)).as_posix()
                for p in _targets(found, choices.targets)
            ),
            max_mutants=choices.max_mutants or FIRST_RUN, strict_coverage_classes=choices.strict,
            method=choices.method or Mutation.method,
        ),
        multiclock=bool(found.more_clocks), more_clocks=tuple(found.more_clocks),
        more_resets=tuple(found.more_resets), assurance=Assurance(enabled=choices.assurance),
    )  # fmt: skip
    checked = bool(tools.shutil.which("yosys") and tools.shutil.which("verilator"))
    if checked and not found.problems:
        config = read_suite(found, config, choices)
    if checked and not found.problems:
        config, error = choose_frontend(config, progress)
        while error and choices.set_aside and (more := refused(config, error)):
            found.aside |= more
            names = tuple(sorted(found.aside))
            config = replace(config, suite=replace(config.suite, set_aside=names))
            config, error = choose_frontend(config, lambda _: None)
            progress(f"front end    without {', '.join(more)}: "
                     f"{'ok' if not error else 'cannot elaborate the design'}")  # fmt: skip
        if error:
            found.problems.append(f"no front end elaborates the design:\n{error}")
        else:
            rules, errors = waivers(config)
            config = replace(config, lint=Lint(rules))
            found.problems += errors
    elif not checked:
        found.notes.append("Verilator and Yosys are not on PATH, so nothing was elaborated. See "
                           "the README for OSS CAD Suite, or use the Docker image")  # fmt: skip
    cells = cells_of(config) if checked and not found.problems else 0
    out.write_text(render(config, cells, found.aside), encoding="utf-8")
    return load(out, choices.method)


def cells_of(config: Config) -> int:
    from . import scaling

    if config.frontend != "slang":
        return 0
    with tempfile.TemporaryDirectory(prefix="lemma-init-") as scratch:
        workspace = formal.Workspace(config, Path(scratch) / "work")
        return scaling.describe(config, workspace.path / "src")["yosys_cell_count"]


FIRST_ANSWER = """\
  # A first answer in minutes. If this leaves faults out, the grade is that of a sample, and it
  # passes only if its 95 % lower bound meets the threshold. A larger number, or
  # "sampling: sequential", gives a result to rely on.
"""
# The sealed benchmarks hold the hash of a file with this text.
FIRST_ANSWER_BOUNDED = """\
  # A first answer in minutes. For a result to rely on, see "lemma-gate sample-size".
"""


def render(config: Config, cells: int = 0, aside: dict[str, Aside] | None = None) -> str:
    """The text of lemma.yaml, with a line on each choice that the user may want to change."""
    aside = aside or {}
    base = config.path.parent

    def files(name: str, paths: tuple[Path, ...]) -> str:
        if not paths:
            return f"{name}: []\n"
        rows = "".join(f"  - {Path(os.path.relpath(p, base)).as_posix()}\n" for p in paths)
        return f"{name}:\n{rows}"

    reset = "# reset: {signal: rst_n, active: low}   # none was found\n"
    if config.reset:
        reset = f"reset: {{signal: {config.reset.signal}, active: {config.reset.active}}}\n"
    if config.multiclock:
        more = ", ".join(f"{{signal: {r.signal}, active: {r.active}}}" for r in config.more_resets)
        reset += (
            "# Each clock can rise in any step of the model, whatever the others do.\n"
            f"multiclock: true\nmore_clocks: [{', '.join(config.more_clocks)}]\n"
        ) + (f"more_resets: [{more}]\n" if more else "")
    defines = ", ".join(f'{k}: "{v}"' for k, v in config.defines.items())
    waived = ", ".join(config.lint.waive)
    why = (
        "  # Verilator -Wall reports these rules on the RTL today. They are waived, so that the\n"
        "  # verdict is about the assertions. Remove one, and the gate fails until it is fixed.\n"
        if waived
        else ""
    )
    classes = ", ".join(config.mutation.strict_coverage_classes)
    strict = f"  strict_coverage_classes: [{classes}]\n" if classes else (
        "  # strict_coverage_classes: [cwe_1262, cwe_1280, cwe_1271, temporal]\n"
    )  # fmt: skip
    targets = "".join(f"    - {name}\n" for name in config.mutation.targets)
    if targets:
        targets = "  # Faults are planted in these files only.\n  targets:\n" + targets
    unreached = "".join(f"    - {name}\n" for name in config.formal.known_unreached)
    if unreached:
        unreached = (
            "  # Not reached within the depth. The reports show each one as never triggered.\n"
            f"  known_unreached:\n{unreached}"
        )
    steps = "steps" if config.multiclock else "cycles"
    extra = _render_suite(config.suite, aside)
    if config.assurance.enabled:
        extra += "# Audit the assertions that pass: dead clauses, assumptions, kills of each one.\n"
        extra += "assurance:\n  enabled: true\n"
    large = ""
    if cells >= LARGE and not config.multiclock:  # slicing is for one clock only
        large = (
            f"  # The design has {cells} word-level cells, so each solver job gets only the logic\n"
            "  # that its question can see.\n  cone_slicing: true\n"
        )
    every = "operator, temporal, cwe_1262, cwe_1280, cwe_1271"
    if config.mutation.certified:
        every = "operator, temporal, security, rtl_bugs"
    return f"""\
# Written by lemma-gate init. Run it with: lemma-gate check --config {config.path.name}
version: 1
top: {config.top}
clock: {config.clock}
{reset}frontend: {config.frontend}
{f"defines: {{{defines}}}" + chr(10) if defines else ""}
{files("rtl", config.rtl)}{files("headers", config.headers) if config.headers else ""}
# The assertions to grade, written by a person or by a tool. They are not changed.
{files("sva", config.sva)}
{extra}lint:
{why}  waive: [{waived}]
formal:
  depth: {config.formal.depth}                # {steps} that the bounded checks look at
  timeout: 300
{unreached}\
mutation:
  seed: 1
{FIRST_ANSWER if config.mutation.certified else FIRST_ANSWER_BOUNDED}\
  max_mutants: {config.mutation.max_mutants}
{targets}\
  fault_classes: [{every}]
  # Grade every security and timing fault, however many there are:
{strict}  tuning_threshold: 0.9
  held_out_threshold: 0.9
{large}"""


def _render_suite(settings: Suite, aside: dict[str, Aside]) -> str:
    """The section ``suite``, with the reason next to each statement that is taken out."""
    if not settings.used:
        return ""
    lines = ["suite:"]
    if settings.expand_macros:
        lines.append("  expand_macros: true      # the assertions are written with macros")
    if settings.inline:
        lines.append("  inline: true             # grade the assertions in the RTL files too")
    if settings.defines:
        lines.append(f"  defines: [{', '.join(settings.defines)}]")
    if settings.set_aside:
        lines.append("  # Not read by the open-source engine. The reports name each of them.")
        lines.append("  set_aside:")
        for name in settings.set_aside:
            reason = " ".join(aside[name].reason.split()) if name in aside else ""
            lines += [f"    # {reason}"] if reason else []
            lines.append(f"    - {name}")
    return "\n".join(lines) + "\n"
