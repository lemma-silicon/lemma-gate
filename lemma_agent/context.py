"""Everything the agent sees at the start: the specification and the port list.

The body of the RTL is never read into the context. ``build`` checks that
afterwards, against the files themselves.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from lemma_gate import ports
from lemma_gate.config import Config
from lemma_gate.witness import logic_lines


class BlindnessError(RuntimeError):
    """Text from the body of the RTL was about to reach the agent."""


@dataclass(frozen=True)
class Context:
    text: str
    sources: dict[str, str]  # name -> SHA-256 of what was shown


def build(config: Config, specs: list[Path], interfaces: list[Path]) -> Context:
    """``interfaces`` are packages that define the types of the ports."""
    shown: list[tuple[str, str]] = [
        (f"specification: {p.name}", p.read_text(encoding="utf-8")) for p in specs
    ]
    for path in interfaces:
        text = path.read_text(encoding="utf-8")
        if not ports.is_package_file(text):
            raise BlindnessError(f"{path.name} is not a package, so it may hold design logic")
        shown.append((f"interface package: {path.name}", text))
    # The files of the config are not checked here: they are part of the reviewed
    # harness, and port_only_sva keeps internal signals out of them.
    leaked = body_lines(config) & {line for _, body in shown for line in logic_lines(body)}
    if leaked:
        raise BlindnessError(f"the context holds a line of the RTL body: {sorted(leaked)[0]!r}")
    top = ports.top_source(config).read_text(encoding="utf-8")
    header = ports.interface(top, config.top)
    shown.append((f"port list of {config.top}", header))
    if config.parameters:
        values = "\n".join(f"{k} = {v}" for k, v in sorted(config.parameters.items()))
        shown.append(("parameter values of this configuration", values))
    for path in config.sva:
        shown.append(
            (f"given environment and base checker: {path.name}", path.read_text(encoding="utf-8"))
        )
    text = "\n\n".join(f"===== {name} =====\n{body.strip()}" for name, body in shown)
    return Context(text, {name: hashlib.sha256(body.encode()).hexdigest() for name, body in shown})


def body_lines(config: Config) -> set[str]:
    """The distinctive lines of the design under test, without the port list."""
    lines: set[str] = set()
    for path in config.mutated:
        lines |= logic_lines(path.read_text(encoding="utf-8"))
    top = ports.top_source(config).read_text(encoding="utf-8")
    return lines - logic_lines(ports.interface(top, config.top))
