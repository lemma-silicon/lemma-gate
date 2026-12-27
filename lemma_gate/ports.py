"""The black-box view of a design: its port list, and a check that SVA uses only that.

``stub`` cuts the body out of the top module. If the SVA still elaborates
against the stub, no property, helper or bind connection depends on an internal
signal. That is decided by the compiler, not by matching names.

What this cannot show: that an assertion was not written by someone who read
the RTL. A checker that computes the same function from the ports passes.
"""

from __future__ import annotations

from pathlib import Path

from .config import Config, ConfigError
from .lexer import CLOSERS, OPENERS, Token, match_forward, tokenize
from .tools import read_slang, run

_NET_OR_VAR = {"wire", "tri", "var", "wand", "wor", "uwire"}
_DIRECTIVES = {
    "`define", "`undef", "`ifdef", "`ifndef", "`elsif", "`else", "`endif",
    "`timescale", "`default_nettype", "`resetall",
}  # fmt: skip
# Where ``canonical`` puts no space.
_TIGHT_AFTER = ("(", "[", "{", ":", "::", "#", "'")
_TIGHT_BEFORE = (")", "]", "}", ":", "::", ",", ";", "'")


def declared_modules(source: str) -> set[str]:
    tokens = tokenize(source)
    found = set()
    for i, token in enumerate(tokens):
        if token.text == "module":
            name = i + 1 + (tokens[i + 1].text in ("automatic", "static"))
            found.add(tokens[name].text)
    return found


def is_package_file(source: str) -> bool:
    words = {t.text for t in tokenize(source)}
    return "package" in words and "module" not in words


def find_header(source: str, top: str) -> tuple[list[Token], int, int, int]:
    """Return (tokens, index of 'module', index of the port "(", index of its ")")."""
    tokens = tokenize(source)
    for i, token in enumerate(tokens[:-1]):
        if token.text != "module" or tokens[i + 1].text != top:
            continue
        j = i + 2
        while tokens[j].text != "(":
            if tokens[j].text == "#":
                j = match_forward(tokens, j + 1)
            elif tokens[j].text == "import":
                while tokens[j].text != ";":
                    j += 1
            elif tokens[j].text == ";":
                raise ConfigError(f"module {top} has no ANSI port list")
            j += 1
        close = match_forward(tokens, j)
        words = {t.text for t in tokens[j:close]}
        if not words & {"input", "output", "inout"}:
            raise ConfigError(f"module {top} has no ANSI port list")
        return tokens, i, j, close
    raise ConfigError(f"no RTL file declares module {top}")


def top_source(config: Config) -> Path:
    for path in config.rtl:
        if config.top in declared_modules(path.read_text(encoding="utf-8")):
            return path
    raise ConfigError(f"no RTL file declares module {config.top}")


def ansi(source: str, top: str) -> str:
    """The source, or for a Verilog-1995 module its header in the later style and no body.

    ``module m (a, q); parameter W = 1; input a; output reg [W-1:0] q;`` declares its ports in the
    body. Everything that reads a port list reads this.
    """
    tokens = tokenize(source)
    start = next(
        (k for k in range(len(tokens) - 1)
         if tokens[k].text == "module" and tokens[k + 1].text == top), None
    )  # fmt: skip
    if start is None:
        raise ConfigError(f"no RTL file declares module {top}")
    end = next((k for k in range(start, len(tokens)) if tokens[k].text == "endmodule"), len(tokens))
    head = start  # its first ";" that does not end an import
    while head < end and tokens[head].text != ";":
        if tokens[head].text == "import":
            head = next((k for k in range(head, end) if tokens[k].text == ";"), end)
        head += 1
    if {t.text for t in tokens[start:head]} & {"input", "output", "inout"}:
        return source
    found: dict[str, list[str]] = {"parameter": [], "port": []}
    depth = 0
    for i in range(head, end):
        text = tokens[i].text
        depth += (text in ("function", "task")) - (text in ("endfunction", "endtask"))
        kind = {"parameter": text}.get(text, "port" * (text in ("input", "output", "inout")))
        if kind and not depth:
            last = next(k for k in range(i, end) if tokens[k].text == ";")
            found[kind].append(" ".join(source[tokens[i].start : tokens[last].start].split()))
    if not found["port"]:
        raise ConfigError(f"module {top} has no port list with directions")
    values = f" #({', '.join(found['parameter'])})" if found["parameter"] else ""
    return f"module {top}{values} ({', '.join(found['port'])});\nendmodule\n"


def interface(source: str, top: str) -> str:
    """The module header as written: parameters and ports, and no body."""
    source = ansi(source, top)
    tokens, first, _, close = find_header(source, top)
    return source[tokens[first].start : tokens[close].end] + ";\nendmodule\n"


def canonical(source: str, top: str) -> str:
    """The same without the comments and the layout of the file: one port to a line."""
    tokens, _, opening, _ = find_header(interface(source, top), top)
    out, depth = [], 0
    for i, token in enumerate(tokens):
        depth += (token.text in OPENERS) - (token.text in CLOSERS)
        following = tokens[i + 1].text if i + 1 < len(tokens) else ""
        if token.text == ";" or (i >= opening and depth == 1 and token.text in ("(", ",")):
            gap = "\n  " if depth else "\n"
        elif token.text in _TIGHT_AFTER or following in _TIGHT_BEFORE:
            gap = ""
        else:
            gap = " "
        out += [token.text, gap]
    return "".join(out).rstrip() + "\n"


def port_names(source: str, top: str) -> set[str]:
    """The port names: the last identifier of each entry, outside brackets."""
    source = ansi(source, top)
    tokens, _, opening, close = find_header(source, top)
    names: set[str] = set()
    depth, last, value = 0, "", False
    for token in tokens[opening + 1 : close + 1]:
        depth -= token.text in CLOSERS
        if (token.text == "," and depth == 0) or depth < 0:
            names.add(last)
            last, value = "", False
        elif depth == 0 and token.text == "=":
            value = True
        elif depth == 0 and token.kind == "ident" and not value:
            last = token.text
        depth += token.text in OPENERS
    return names - {""}


def bound_instances(sva: dict[str, str]) -> set[str]:
    """The instance names of the checkers: "bind top checker #(...) name (...);"."""
    found = set()
    for source in sva.values():
        tokens = tokenize(source)
        for i, token in enumerate(tokens):
            if token.text != "bind":
                continue
            j = i + 3
            if tokens[j].text == "#":
                j = match_forward(tokens, j + 1) + 1
            found.add(tokens[j].text)
    return found


def stub(source: str, top: str) -> str:
    """An empty module with the same ports, in which an unknown name is an error.

    Without ```default_nettype none``, a bind connection to an internal signal
    would silently create a new net. With it, every port needs its net type.
    """
    source = ansi(source, top)
    tokens, first, opening, close = find_header(source, top)
    out, copied = [], tokens[first].start
    for i in range(opening, close):
        following = tokens[i + 1].text
        implicit = following == "[" or tokens[i + 2].text in (",", ")", "[", "=")
        if (tokens[i].text in ("input", "inout") and following not in _NET_OR_VAR) or (
            tokens[i].text == "output" and following not in _NET_OR_VAR and implicit
        ):
            out += [source[copied : tokens[i].end], " wire"]
            copied = tokens[i].end
    out.append(source[copied : tokens[close].end])
    return "`default_nettype none\n" + "".join(out) + ";\nendmodule\n`default_nettype wire\n"


def write_stub(config: Config, directory: Path) -> str:
    """Write the stub of the top module. Return its path from ``directory``/src."""
    target = directory / "ports" / f"{config.top}_ports.sv"
    target.parent.mkdir(exist_ok=True)
    source = top_source(config).read_text(encoding="utf-8")
    target.write_text(stub(source, config.top), encoding="utf-8")
    return f"../ports/{target.name}"


def packages(config: Config) -> list[str]:
    """The names of the RTL files that hold only packages."""
    return [config.name(p) for p in config.rtl if is_package_file(p.read_text(encoding="utf-8"))]


def screen(sva: dict[str, str], top: str, rtl_modules: set[str]) -> list[str]:
    """Find what the stub cannot show: hidden text, other targets, copies of the RTL."""
    problems = []
    for file, source in sorted(sva.items()):
        tokens = tokenize(source)
        words = [t.text for t in tokens] + ["", ""]
        macros = {"`" + words[i + 1] for i, w in enumerate(words[:-2]) if w == "`define"}
        for i, token in enumerate(tokens):
            text = token.text
            what = ""
            if text == "$root":
                what = "'$root' reaches into the design"
            elif text == "`include":
                what = "'`include' hides text from this check"
            elif token.kind == "directive" and text not in _DIRECTIVES | macros:
                what = f"'{text}' is not defined in this file"
            elif text == "bind" and words[i + 1] != top:
                what = f"'bind {words[i + 1]}' does not attach to the ports of {top}"
            elif text == "." and i and words[i - 1] == top:
                what = f"'{top}.' reaches into the design"
            elif (
                text in rtl_modules
                and token.kind == "ident"
                and words[i - 1] not in ("bind", ".", "::")
                and (words[i + 1] == "#" or tokens[min(i + 1, len(tokens) - 1)].kind == "ident")
            ):
                what = f"it instantiates the design module '{text}'"
            if what:
                problems.append(f"{file}:{token.line}: {what}")
    return problems


def check(config: Config, sva: dict[str, str], directory: Path) -> dict:
    """PASS if the SVA elaborates against the ports of the top module alone.

    ``directory`` is a workspace whose ``src`` holds the staged sources.
    """
    texts = [p.read_text(encoding="utf-8") for p in config.rtl]
    modules = {name for text in texts for name in declared_modules(text)}
    problems = screen(sva, config.top, modules)
    script = [*read_slang(), "--top", config.top, *arguments(config)]
    script += [*packages(config), write_stub(config, directory)]
    code, output = run(
        ["yosys", "-q", "-p", " ".join([*script, *sva])], directory / "src", timeout=120
    )
    if code != 0:
        problems += [
            line.replace("ERROR: ", "").strip() + " (seen from the ports only)"
            for line in output.splitlines()
            if "ERROR: " in line and "elaboration failed" not in line
        ] or ["the SVA does not elaborate against the port list"]
    return {"status": "FAIL" if problems else "PASS", "problems": problems}


def arguments(config: Config) -> list[str]:
    """Defines, include directories and top-level parameters, for read_slang."""
    words = []
    for key, value in sorted(config.defines.items()):
        words += ["-D", f"{key}={value}" if value else key]
    for directory in config.include_names:
        words += ["-I", directory]
    for key, value in sorted(config.parameters.items()):
        words += ["-G", f"{key}={value}"]
    return words
