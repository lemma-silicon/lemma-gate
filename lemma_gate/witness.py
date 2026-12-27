"""What an agent may see of a surviving mutant: the ports, and nothing else.

A mutant that is not equivalent to the design differs from it at an output, for some input.
The miter of equivalence.py finds such an input. A witness shows it as a trace of the ports:

    inputs            what drives both circuits, from reset on
    golden_outputs    how the design answers
    mutant_outputs    how the mutant answers, for each output that differs

It ends in the first cycle in which an output differs. It does not say where the mutant is, or
what was changed. ``LeakGuard`` checks every response to an agent before it is sent. It stops
the run if a line, a file or an internal name of the RTL is in it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import multiclock, ports
from .config import Config
from .lexer import tokenize
from .tools import run
from .trace import read_trace

LONGEST = 40  # cycles; a longer trace loses its start, and first_cycle says how much
_VALUES = re.compile(r"[0-9a-fx]+( [0-9a-fx]+)*")


class LeakError(RuntimeError):
    """Something from the inside of the design was about to reach the agent."""


# -------------------------------------------------------------------- Port fields


@dataclass(frozen=True)
class Field:
    """One field of a port. ``offset`` counts bits from the left, the most significant one."""

    name: str
    offset: int
    width: int


class Layout:
    """The fields of every port. Verilator reads them from the packages and the port list.

    The body of the design is not among the files that it gets, see ``ports.stub``.
    """

    def __init__(self, config: Config, directory: Path):
        source = ports.top_source(config).read_text(encoding="utf-8")
        self.names = ports.port_names(source, config.top)
        self._fields: dict[str, list[Field]] = {}
        for name, parts in _port_types(config, directory).items():
            offset, found = 0, []
            for suffix, width in parts:
                found.append(Field(name + suffix, offset, width))
                offset += width
            self._fields[name] = found

    @property
    def widths(self) -> dict[str, int]:
        """{field: bits}."""
        return {f.name: f.width for fields in self._fields.values() for f in fields}

    def places(self) -> dict[str, tuple[str, int, int]]:
        """{port or field: (port, its lowest bit in the port, bits)}."""
        found = {}
        for port, fields in self._fields.items():
            whole = sum(f.width for f in fields)
            found[port] = (port, 0, whole)
            found |= {f.name: (port, whole - f.offset - f.width, f.width) for f in fields}
        return found

    def split(self, port: str, value: str) -> dict[str, str]:
        """{field: hexadecimal value} of one binary value of a port."""
        fields = self._fields.get(port, [])
        if sum(f.width for f in fields) != len(value):
            return {port: hexadecimal(value)}  # an unpacked type; show it as one number
        return {f.name: hexadecimal(value[f.offset : f.offset + f.width]) for f in fields}

    def table(self, rows: list[dict[str, str]]) -> dict[str, str]:
        """{field: its value in each cycle} for rows of {port: binary value}."""
        split = [
            {k: v for name, value in row.items() for k, v in self.split(name, value).items()}
            for row in rows
        ]
        return {name: " ".join(row[name] for row in split) for name in (split or [{}])[0]}


def hexadecimal(bits: str) -> str:
    """Shorter than binary. A digit with an unknown bit is x."""
    bits = bits.lower().replace("z", "x")
    padded = bits.zfill(-(-len(bits) // 4) * 4)
    groups = [padded[i : i + 4] for i in range(0, len(padded), 4)]
    return "".join("x" if "x" in g else format(int(g, 2), "x") for g in groups)


def _port_types(config: Config, directory: Path) -> dict[str, list[tuple[str, int]]]:
    """{port: [(".field", width), ...]}, most significant first. Empty if Verilator cannot say."""
    stub = ports.write_stub(config, directory)
    command = ["verilator", "--json-only", "--quiet", "-Wno-fatal", "-Wno-lint",
               "--top-module", config.top, "--Mdir", "../ports/types",
               "--json-only-output", "../ports/types.json"]  # fmt: skip
    command += [f"-D{k}={v}" if v else f"-D{k}" for k, v in sorted(config.defines.items())]
    command += [f"-G{k}={v}" for k, v in sorted(config.parameters.items())]
    command += [f"-I{folder}" for folder in config.include_names]
    code, _ = run([*command, *ports.packages(config), stub], directory / "src", timeout=120)
    target = directory / "ports" / "types.json"
    if code != 0 or not target.is_file():
        return {}
    nodes = list(_walk(json.loads(target.read_text(encoding="utf-8"))))
    types = {n["addr"]: n for n in nodes if str(n.get("type", "")).endswith("DTYPE")}
    top = next(n for n in nodes if n.get("type") == "MODULE" and n.get("name") == config.top)
    found = {}
    for node in _walk(top):
        if node.get("type") == "VAR" and node.get("direction") in ("INPUT", "OUTPUT"):
            parts = _parts(types, node["dtypep"])
            if parts:
                found[node["name"]] = parts
    return found


def _walk(node: object):
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _parts(types: dict[str, dict], address: str) -> list[tuple[str, int]]:
    """The fields of a type, or [] for a type that is not packed."""
    node = types.get(address, {})
    kind = node.get("type")
    if kind == "BASICDTYPE":
        return [("", _size(node["range"]) if "range" in node else 1)]
    if kind in ("REFDTYPE", "ENUMDTYPE"):
        return _parts(types, node["refDTypep"])
    if kind == "STRUCTDTYPE" and node.get("packed"):
        members = [(m["name"], _parts(types, m["dtypep"])) for m in node["membersp"]]
        if all(parts for _, parts in members):
            return [(f".{n}{suffix}", width) for n, parts in members for suffix, width in parts]
    if kind == "PACKARRAYDTYPE":
        inner, count = _parts(types, node["refDTypep"]), _size(node["declRange"])
        if len(inner) == 1 and not inner[0][0]:
            return [("", count * inner[0][1])]
        left, right = _bounds(node["declRange"])
        step = 1 if right >= left else -1
        return [(f"[{i}]{suffix}", width)
                for i in range(left, right + step, step) for suffix, width in inner]  # fmt: skip
    return []


def _bounds(text: str) -> tuple[int, int]:
    left, _, right = text.strip("[]").partition(":")
    return int(left), int(right or left)


def _size(text: str) -> int:
    left, right = _bounds(text)
    return abs(left - right) + 1


# ------------------------------------------------------------------------ Witness


def extract(
    path: Path, layout: Layout, clock: str, until: int = -1, clocks: tuple[str, ...] = ()
) -> dict | None:
    """The witness in the trace of a miter, or None if no output of it differs.

    The miter calls its signals in_<port>, gold_<port> and gate_<port>. Everything else in
    the trace, for example the start values of registers, is left out. A witness ends with the
    first cycle that differs, or with cycle ``until`` if that is later.

    With several ``clocks``, a row is a step of the model and the clocks are among the inputs.
    The witness then ends in the step before the clock edge that samples the difference, and one
    more step shows that edge.
    """
    hidden = set() if clocks else {clock}
    trace = read_trace(path)
    sides: dict[str, list[dict[str, str]]] = {}
    for prefix in ("in_", "gold_", "gate_"):
        shown = {
            name.removeprefix(prefix): code
            for name, code in trace.top_signals().items()
            if name.startswith(prefix) and name.removeprefix(prefix) in layout.names - hidden
        }
        sides[prefix] = [
            {port: trace.value(row, code) for port, code in sorted(shown.items())}
            for row in trace.rows
        ]
    pairs = zip(sides["gold_"], sides["gate_"], strict=True)
    last = next((k for k, (gold, gate) in enumerate(pairs) if gold != gate), None)
    if clocks:
        edges = [{c: row[c] for c in clocks} for row in sides["in_"]]
        last = multiclock.first_difference(sides["gold_"], sides["gate_"], edges)
    if last is None:
        return None
    end = max(last, until) + 1 + bool(clocks)
    start = max(0, end - LONGEST)
    kept = slice(start, end)
    golden, mutant = layout.table(sides["gold_"][kept]), layout.table(sides["gate_"][kept])
    return {
        "first_cycle": start,
        "differs_in_cycle": last,
        "inputs": layout.table(sides["in_"][kept]),
        "golden_outputs": golden,
        "mutant_outputs": {name: v for name, v in mutant.items() if v != golden[name]},
    }


# --------------------------------------------------------------------- Leak guard


class LeakGuard:
    """Refuses a response to an agent that holds something from the body of the RTL.

    - The name of a signal must be a port, a field of a port, or a name inside a checker.
    - A text must not hold a line of the RTL, the name of an RTL file, or an identifier that
      exists only in the RTL. Identifiers without an underscore are not looked for in a text,
      because words such as ``step`` or ``active`` are also plain English.
    """

    def __init__(self, config: Config):
        design = [p for p in config.rtl if not ports.is_package_file(p.read_text("utf-8"))]
        public = [p.read_text("utf-8") for p in config.rtl if p not in design]
        public += [p.read_text("utf-8") for p in config.sva]
        texts = [p.read_text("utf-8") for p in design]
        source = ports.top_source(config).read_text("utf-8")
        header = ports.interface(source, config.top)
        self._ports = ports.port_names(source, config.top)
        self._files = {p.name for p in design}
        self._names = set().union(*map(_identifiers, texts))
        self._names -= set().union(*map(_identifiers, [*public, header])) | {config.top}
        self._lines = {line for t in texts for line in logic_lines(t)} - logic_lines(header)
        self._given = [p.read_text("utf-8") for p in config.sva]

    def check(self, response: dict, proposal: str) -> dict:
        """Return ``response``, or raise LeakError. ``proposal`` is what the agent wrote."""
        own = _identifiers(proposal)
        instances = ports.bound_instances(
            {str(i): text for i, text in enumerate([*self._given, proposal])}
        )
        for failure in response.get("failed_assertions", []):
            self._signals(failure["signals"], instances)
        for witness in response.get("surviving_mutants", []):
            for group in ("inputs", "golden_outputs", "mutant_outputs"):
                self._signals(witness[group], set())
        for text in _texts(response):
            self.text(text, own)
        return response

    def text(self, text: str, own: set[str] = frozenset()) -> str:
        """Return ``text``, or raise LeakError if it holds something from the RTL."""
        plain = _plain(text)
        for line in self._lines:
            if line in plain:
                raise LeakError(f"a line of the RTL: {line!r}")
        for file in self._files:
            if re.search(rf"(?<![\w.-]){re.escape(file)}\b", text):
                raise LeakError(f"the name of an RTL file: {file}")
        for word in set(re.findall(r"[A-Za-z_]\w*", text)) & self._names - own:
            if "_" in word:
                raise LeakError(f"an internal name of the RTL: {word}")
        return text

    def _signals(self, signals: dict[str, str | list[str]], instances: set[str]) -> None:
        for name, values in signals.items():
            values = values if isinstance(values, str) else " ".join(values)
            first = re.split(r"[.\[]", name)[0]
            if first not in self._ports and not ("." in name and first in instances):
                raise LeakError(f"a signal that is not a port: {name}")
            if not _VALUES.fullmatch(values):
                raise LeakError(f"{name} has something other than values")


def logic_lines(text: str) -> set[str]:
    """Lines that carry logic. Short lines, imports and bare declarations do not."""
    code = (_plain(line.split("//")[0]) for line in text.splitlines())
    return {
        line
        for line in code
        if len(line) >= 24
        and not line.startswith(("import ", "`"))
        and not _DECLARATION.fullmatch(line)
    }


# "logic [3:0] name;" or "pkg::type_t name;": no operator, call or assignment.
_DECLARATION = re.compile(r"[\w:]+(?: ?\[[^\]]*\])* ?\w+(?: ?\[[^\]]*\])*;")


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _identifiers(text: str) -> set[str]:
    return {t.text for t in tokenize(text) if t.kind == "ident"}


def _texts(node: object):
    """Every string of a response, except the values of signals, which are checked apart."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from _texts(item)
    elif isinstance(node, dict):
        for key, value in node.items():
            groups = ("signals", "inputs", "golden_outputs", "mutant_outputs")
            if key not in groups:
                yield from _texts(value)
