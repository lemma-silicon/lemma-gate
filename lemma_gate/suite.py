"""Read an assertion suite that was written for another tool, without changing what it says.

Three things can stand between such a suite and the open-source engine, and each is a setting in the
section ``suite`` of lemma.yaml:

- macros such as ```ASSERT``. The preprocessor of Verilator expands them, with the macros that the
  suite needs and without those that Verilator defines for itself. Each line of the result is
  put back on its line in the file, so that every message still points at the source.
- a wrapper module that holds nothing but ``bind``. Nothing instantiates it, so it is
  elaborated as a second top.
- statements that the engine cannot check, such as liveness. They are named in ``set_aside``,
  taken out, and listed in the attestation with the reason. None is left out without a word.

A suite can also stand in the RTL itself. With ``inline: true`` the jobs that grade read a copy of
each RTL file in which its own assertions are expanded and lowered. Everything else, such as the
mutants and the proof that a mutant is equivalent, reads the files as they are.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from .config import Config
from .lexer import tokenize
from .lowering import free_signals
from .tools import ToolError, run

if TYPE_CHECKING:
    from .formal import Workspace

_LINE = re.compile(r'`line (\d+) "(.*)" ([0-2])')
# Verilator defines these. A suite reads them to hide its assertions from a simulator.
_NOT_FOR_A_SUITE = ("VERILATOR", "SYNTHESIS", "verilator")


def expand(config: Config, name: str, folder: Path, source: str = "") -> str:
    """The text of one file with its macros expanded. ``folder`` holds the staged sources.

    ``source`` is another file to read in its place, for example a mutant of it.
    """
    settings = config.suite
    source = source or name
    if not settings.expand_macros:
        return (folder / source).read_text(encoding="utf-8")
    defines = {k: v for k, v in config.defines.items() if k not in _NOT_FOR_A_SUITE}
    defines |= dict.fromkeys(settings.defines, "")
    command = ["verilator", "-E", *(f"-U{word}" for word in _NOT_FOR_A_SUITE)]
    command += [f"-D{k}={v}" if v else f"-D{k}" for k, v in sorted(defines.items())]
    command += [f"-I{folder}" for folder in config.include_names]
    code, output = run([*command, source], folder, timeout=120)
    if code != 0:
        lines = [line for line in output.splitlines() if line.startswith("%Error")]
        raise ToolError(f"cannot expand the macros of {name}: {(lines or ['no message'])[0]}")
    return on_their_lines(output, source)


def on_their_lines(output: str, name: str) -> str:
    """The output of ``verilator -E`` with each line where it is in the file ``name``.

    What a macro expands to stands on the line on which the macro was used. What comes from
    another file, with ```include``, stands on the line of the ```include``.
    """
    lines: dict[int, list[str]] = {}
    here, inside = 1, True
    for line in output.split("\n"):
        mark = _LINE.match(line.strip())
        if mark:
            inside = mark[2] == name
            if inside:
                here = int(mark[1])
            continue
        if line.strip():
            lines.setdefault(here, []).append(line.rstrip())
        here += inside
    last = max(lines, default=0)
    return "\n".join(" ".join(lines.get(k, [])) for k in range(1, last + 1)) + "\n"


def circuit_only(config: Config) -> list[str]:
    """Options for read_slang on the RTL as it is, if its own assertions are graded.

    They can have any form then. The engine reads them from a prepared copy and not from there.
    """
    return ["--ignore-timing", "--ignore-assertions"] if config.suite.inline else []


def wrappers(texts: list[str]) -> list[str]:
    """The modules that hold ``bind`` and are used by nobody: each has to be a top of its own."""
    found, used = [], set()
    for text in texts:
        words = [t.text for t in tokenize(text)] + [""] * 3
        name = ""
        for k, word in enumerate(words[:-3]):
            if word == "module":
                name = words[k + 1 + (words[k + 1] in ("automatic", "static"))]
            elif word == "endmodule":
                name = ""
            elif word == "bind":
                used.add(words[k + 2])
                if name and name not in found:
                    found.append(name)
    return [n for n in found if n not in used]


def describe(workspace: Workspace) -> dict:
    """What was read of the suite and what was not, for the attestation."""
    config, lowered = workspace.config, workspace.lowered
    aside = [
        {"name": a.name, "directive": a.directive, "file": name, "line": a.line,
         "reason": a.reason}
        for name, result in lowered.items()
        for a in result.aside
    ]  # fmt: skip
    checked = len(workspace.expected_assertions) + len(workspace.live)
    inline = {}
    if config.suite.inline:
        built = {
            name: sum(a not in workspace.not_built for a in lowered[name].assertions)
            for name in workspace.inline
        }
        inline = {"inline": {
            "assertions": {name: count for name, count in built.items() if count},
            "not_in_this_configuration": sorted(workspace.not_built),
        }}  # fmt: skip
    return {
        "macros_expanded": config.suite.expand_macros,
        "defines": list(config.suite.defines),
        "assertions_written": checked + sum(a["directive"] == "assert" for a in aside),
        "assertions_checked": checked,
        "assumptions": sum(len(result.assumptions) for result in lowered.values()),
        "covers": sum(len(result.covers) for result in lowered.values()),
        "set_aside": aside,
        **inline,
        "free_signals": sorted(
            f"{name}:{signal}"
            for name, text in workspace.sva.items()
            for signal in free_signals(text)[1]
        ),
    }
