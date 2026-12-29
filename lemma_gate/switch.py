"""Stage 0: what the design is after elaboration, read from slang and not guessed from text.

``slang --ast-json`` elaborates the RTL and its checkers with the parameters and defines of the
config. From its syntax tree come

- the ports with direction, exact width, sign and the fields of a packed struct;
- the parameters and local parameters of the design with their values;
- the clocks and resets with edge and polarity, followed through the hierarchy: a flip-flop in a
  submodule whose reset is ``~rst_ni`` says that rst_ni is active low;
- the checkers, each with the parameters that its instance has, and the generate blocks that
  these parameters build;
- the constants that a delay in a checker may use, see constants.py.

``dispatch`` is the table of the decisions that follow from it. Every entry names its rule and
points at the lines that it comes from. Comments, layout and the names of internal signals have no
part in any of this.

Without slang, or if slang cannot elaborate the design, there is no switch. The caller then says
so. It must not fill the gap with a guess and stay silent.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import ports, sva_nfa
from .config import Config
from .constants import Constant, number
from .tools import ToolError, run, shutil

TIMEOUT = 300  # seconds, a fuse only: slang needs less than one on every design tried
SYNCHRONOUS, ASYNCHRONOUS = "synchronous", "asynchronous"
_ERROR = re.compile(r"^(?P<file>[^\s:][^:]*):(?P<line>\d+):\d+: (?:fatal )?error: (?P<what>.+)$")
_DIRECTIONS = {"In": "input", "Out": "output", "InOut": "inout", "Ref": "ref"}
_ATOMS = {"logic": 1, "bit": 1, "reg": 1, "byte": 8, "shortint": 16, "int": 32, "integer": 32,
          "longint": 64, "time": 64}  # fmt: skip
_SIGNED = {"byte", "shortint", "int", "integer", "longint"}
_LITERALS = {"IntegerLiteral", "UnbasedUnsizedIntegerLiteral"}
Node = dict[str, Any]


class NoSwitch(ToolError):
    """slang could not elaborate the design. The message says why."""


@dataclass(frozen=True)
class Type:
    width: int | None
    signed: bool = False
    fields: tuple[tuple[str, int], ...] = ()  # of a packed struct, the most significant first
    unpacked: str = ""


@dataclass
class Switch:
    top: str
    ports: list[dict]
    parameters: list[dict]
    clocks: list[dict]
    resets: list[dict]
    checkers: list[dict]
    built: list[dict]  # the generate blocks of the design itself that its parameters build
    dispatch: list[dict] = field(default_factory=list)
    # {module: {name: value}} for each module, and "" for the packages (as pkg::NAME)
    constants: dict[str, dict[str, Constant]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)  # errors of slang in the checkers
    # {label: the shapes of its sequences} of each property in a checker, see sva_nfa.shape
    shapes: dict[str, set[str]] = field(default_factory=dict)

    def record(self) -> dict:
        """What stands in the attestation."""
        return {
            "source": "slang --ast-json", "top": self.top, "ports": self.ports,
            "parameters": self.parameters, "clocks": self.clocks, "resets": self.resets,
            "checkers": self.checkers, "generate_blocks_built": self.built,
            "dispatch": self.dispatch,
        }  # fmt: skip

    def metadata(self) -> dict:
        """The same for two texts of one design: no lines, files or internal names."""

        def bare(rows: list[dict], *also: str) -> list[dict]:
            return [{k: v for k, v in r.items() if k not in ("file", "line", *also)} for r in rows]

        return {"top": self.top, "ports": bare(self.ports), "parameters": bare(self.parameters),
                "clocks": bare(self.clocks), "resets": bare(self.resets),
                "checkers": bare(self.checkers),
                "dispatch": bare([d for d in self.dispatch if d["rule_id"] != "S0-GENERATE"],
                                 "because")}  # fmt: skip

    def against(self, resets: Iterable[tuple[str, str]]) -> list[str]:
        """What of these (reset, active level) the design contradicts in every use of it."""
        found = []
        for signal, level in resets:
            rows = [r for r in self.resets if r["signal"] == signal]
            if rows and all(r["active"] != level for r in rows):
                found.append(
                    f"{signal} is active {rows[0]['active']} in the design "
                    f"({rows[0]['file']}:{rows[0]['line']}), and lemma.yaml says active {level}"
                )
        return found

    @property
    def flags(self) -> dict[str, bool]:
        """The parameters of one bit, which usually switch a feature."""
        return {p["name"]: p["value"] == 1 for p in self.parameters if p["flag"]}

    def port(self, name: str) -> dict | None:
        return next((p for p in self.ports if p["name"] == name), None)


def available() -> bool:
    return shutil.which("slang") is not None


def read(
    top: str, files: Iterable[str], cwd: Path, checkers: Iterable[str] = (),
    arguments: Iterable[str] = (), names: Mapping[str, str] | None = None,
) -> Switch:  # fmt: skip
    """Elaborate ``files`` in ``cwd``. ``checkers`` are those of them that hold assertions, and an
    error in one of these does not hide what the design is. ``names`` are the names to report."""
    if not available():
        raise NoSwitch("slang is not installed")
    files, checkers = list(files), set(checkers)
    with tempfile.TemporaryDirectory(prefix="lemma-switch-") as scratch:
        target = Path(scratch) / "ast.json"
        command = ["slang", "-q", "--top", top, *arguments, *files, "--error-limit", "0"]
        command += ["--ast-json", str(target), "--ast-json-source-info"]
        code, output = run(command, cwd, timeout=TIMEOUT)
        errors = [m for line in output.splitlines() if (m := _ERROR.match(line))]
        fatal = [m for m in errors if m["file"] not in checkers]
        if fatal or not target.is_file() or (code != 0 and not errors):
            said = [f"{m['file']}:{m['line']}: {m['what']}" for m in fatal]
            said = said or output.strip().splitlines()[-1:] or ["no message"]
            raise NoSwitch(f"slang cannot elaborate {top}: {said[0]}")
        tree = json.loads(target.read_text(encoding="utf-8"))
    return understood(tree, top, checkers, names or {},
                      [f"{m['file']}:{m['line']}: {m['what']}" for m in errors])  # fmt: skip


def of(config: Config) -> Switch:
    """The design of a config by itself, without its checkers."""
    names = {str(p): config.name(p) for p in config.rtl}
    return read(config.top, names, config.root, (), ports.arguments(config), names)


def understood(
    tree: Node, top: str, checkers: set[str], names: Mapping[str, str], problems: list[str]
) -> Switch:
    """The switch from the syntax tree of slang."""
    reader = Reader(tree["design"], checkers, names)
    owner = next(
        (m for m in tree["design"]["members"] if m["kind"] == "Instance" and m["name"] == top), None
    )  # fmt: skip
    if owner is None:
        raise NoSwitch(f"slang found no top module {top}")
    reader.walk(owner["body"], ())
    clocks, resets = reader.clocks_and_resets()
    found = Switch(
        top, reader.ports, reader.parameters, clocks, resets, reader.checkers, reader.built,
        constants=reader.constants(), problems=problems, shapes=reader.shapes,
    )  # fmt: skip
    found.dispatch = _dispatch(found)
    return found


# ------------------------------------------------------------------------ The table


def _pointer(row: dict) -> dict:
    return {k: row[k] for k in ("file", "line", "ast_kind")}


def _dispatch(s: Switch) -> list[dict]:
    """The decisions that depend on what the design is, each with its rule and its reason."""
    rows = []

    def decide(rule: str, subject: str, decision: str, because: list[dict]) -> None:
        rows.append({"rule_id": rule, "subject": subject, "decision": decision,
                     "because": because})  # fmt: skip

    one = len({c["signal"] for c in s.clocks}) == 1
    for clock in s.clocks:
        decide("S0-CLOCK", clock["signal"], f"{clock['edge']}, "
               f"{'the only clock' if one else 'one of several clocks: multiclock'}",
               [_pointer(clock)])  # fmt: skip
    for reset in s.resets:
        decide("S0-RESET", reset["signal"], f"{reset['kind']}, active {reset['active']}",
               [_pointer(reset)])  # fmt: skip
    for p in s.parameters:
        if p["flag"]:
            decide("S0-FLAG", p["name"], "on" if p["value"] else "off", [_pointer(p)])
    for block in s.built:
        decide("S0-GENERATE", block["name"], f"built: {block['branch']}", [_pointer(block)])
    for checker in s.checkers:
        values = ", ".join(f"{k} = {v}" for k, v in sorted(checker["parameters"].items()))
        decide("S0-CHECKER", checker["instance"], f"checked with {values or 'no parameters'}",
               [_pointer(checker)])  # fmt: skip
    return rows


# ------------------------------------------------------------------------ The tree


@dataclass
class _Block:
    """One clocked block: its events, and which signals its first condition looks at."""

    events: list[tuple[Any, bool, str, dict]]  # (signal, inverted, edge, pointer)
    levels: list[tuple[Any, bool, dict]]  # (signal, active high, pointer)
    constant: bool  # the branch under the condition only assigns constants


class Reader:
    def __init__(self, design: Node, checkers: set[str], names: Mapping[str, str]):
        self._names, self._checkers = names, checkers
        self._bodies: dict[str, Node] = {}
        self.named: dict[str, Node] = {}  # the types that have a name, by their address
        self._given: dict[str, set[str]] = {}  # what a type parameter is in each instance
        self._known: dict[str, Type] = {}
        self._index(design)
        self._drivers: dict[tuple, tuple[tuple, bool] | None] = {}
        self._blocks: list[_Block] = []
        self._values: dict[str, dict[str, dict[str, Constant]]] = {}
        self._imports: dict[str, dict[str, None]] = {}  # {module: the pkg::NAME that it sees}
        self._inputs: dict[tuple, str] = {}
        self.ports: list[dict] = []
        self.parameters: list[dict] = []
        self.checkers: list[dict] = []
        self.built: list[dict] = []
        self.shapes: dict[str, set[str]] = {}
        self._packages(design)

    def _index(self, design: Node) -> None:
        """Every body and every type name. Equal instances share a body, which stands once."""
        stack: list[Any] = [design]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            kind = node.get("kind")
            if kind == "InstanceBody":
                self._bodies[str(node["addr"])] = node
                for m in node.get("members", []):
                    if m["kind"] == "TypeParameter" and "type" in m:
                        self._given.setdefault(f"{node['name']}.{m['name']}", set()).add(m["type"])
            elif kind in ("TypeAlias", "EnumType"):
                self.named[str(node["addr"])] = node
            stack.extend(v for v in node.values() if isinstance(v, (dict, list)))

    def place(self, node: Node, kind: str = "") -> dict:
        file = node.get("source_file") or node.get("source_file_start") or ""
        file = re.sub(r"^(\./)+", "", file)
        return {"file": self._names.get(file, file),
                "line": node.get("source_line") or node.get("source_line_start") or 0,
                "ast_kind": kind or node["kind"]}  # fmt: skip

    # ------------------------------------------------------------------- Types

    def type(self, text: str) -> Type:
        """The width and the fields of a type, as slang writes it. A width of None: not known."""
        text = text.strip()
        if text not in self._known:
            self._known[text] = Type(None)  # the answer for a type that is made of itself
            self._known[text] = self._measured(text)
        return self._known[text]

    def _measured(self, text: str) -> Type:
        address, _, rest = text.partition(" ")
        address, text = (address, rest) if address.isdigit() else ("", text)
        cut = _outside(text, "$[")
        if cut >= 0:
            inner = self.type(f"{address} {text[:cut]}")
            return Type(inner.width, inner.signed, inner.fields, text[cut + 1 :])
        base, count = text, 1
        while base.endswith("]") and (opening := _opening(base)) > 0:
            bounds = re.fullmatch(r"\[(-?\d+):(-?\d+)\]", base[opening:])
            if not bounds:
                return Type(None)
            count *= abs(int(bounds[1]) - int(bounds[2])) + 1
            base = base[:opening]
        words = base.split(" ")
        if words[0] in _ATOMS and len(words) <= 2:
            signed = words[1] == "signed" if len(words) == 2 else words[0] in _SIGNED
            return Type(_ATOMS[words[0]] * count, signed)
        if base.startswith(("struct packed", "union packed")) and "{" in base:
            inside = base[base.index("{") + 1 : base.rindex("}")]
            fields = tuple(self._field(part) for part in _parts(inside, ";"))
            if any(width is None for _, width in fields):
                return Type(None)
            sizes = [width or 0 for _, width in fields]
            whole = sum(sizes) if base.startswith("struct") else max(sizes)
            known = tuple((name, width or 0) for name, width in fields)
            return Type(whole * count, "signed" in base.split("{")[0], known if count == 1 else ())
        node, given = self.named.get(address), self._given.get(base, set())
        if node:
            inner = self.type(node["baseType"] if node["kind"] == "EnumType" else node["target"])
        elif len(given) == 1:
            inner = self.type(next(iter(given)))
        else:
            return Type(None)
        if inner.unpacked and count > 1:
            return Type(None)
        fields = inner.fields if count == 1 else ()
        return Type(inner.width and inner.width * count, inner.signed, fields, inner.unpacked)

    def _field(self, part: str) -> tuple[str, int | None]:
        text, _, name = part.strip().rpartition(" ")
        return name, self.type(text).width

    # --------------------------------------------------------------- Constants

    def _packages(self, design: Node) -> None:
        for unit in design["members"]:
            for member in unit.get("members", []):
                if member["kind"] == "Package":
                    for one in member.get("members", []):
                        if one["kind"] == "Parameter":
                            self._note("", member["name"], f"{member['name']}::{one['name']}", one)
                elif member["kind"] == "Parameter":
                    self._note("", "the compilation unit", member["name"], member)

    def _note(self, module: str, instance: str, name: str, node: Node) -> None:
        found = number(str(node.get("value", "")).replace(" ", ""))
        kind = self.type(node.get("type", ""))
        value = found.value if found else None
        one = Constant(value, kind.width or 32, kind.signed)
        self._values.setdefault(module, {}).setdefault(name, {})[instance] = one

    def constants(self) -> dict[str, dict[str, Constant]]:
        """One value for each name of a module, or what it is in each instance."""
        found: dict[str, dict[str, Constant]] = {}
        for module, names in self._values.items():
            for name, seen in names.items():
                kinds = set(seen.values())
                if len(kinds) == 1:
                    one = kinds.pop()
                else:
                    said = sorted(f"{c.value} in {where}" for where, c in seen.items())
                    one = Constant(None, others=tuple(said))
                found.setdefault(module, {})[name] = one
        packages = found.get("", {})
        for module, imported in self._imports.items():
            own = found.setdefault(module, {})
            for full in imported:  # a name of the module itself hides an imported one
                own.setdefault(full.rpartition("::")[2], packages[full])
        return found

    def _imported(self, module: str, package: str, name: str = "") -> None:
        for full in self._values.get("", {}):
            owner, _, short = full.rpartition("::")
            if owner == package and name in ("", short):
                self._imports.setdefault(module, {})[full] = None

    # --------------------------------------------------------------- Hierarchy

    def _body(self, given: Any) -> Node:
        return given if isinstance(given, dict) else self._bodies[str(given).split(" ")[0]]

    def walk(self, given: Any, path: tuple[str, ...]) -> None:
        body = self._body(given)
        where = ".".join(path) or body["name"]
        if not path:
            self._top_ports(body)
        self._members(body.get("members", []), path, body["name"], where)

    def _top_ports(self, body: Node) -> None:
        for m in body.get("members", []):
            if m["kind"] == "Port":
                kind = self.type(m["type"])
                shown = re.sub(r"\$\d+", "", re.sub(r"^\d+ ", "", m["type"]))
                self.ports.append({
                    "name": m["name"], "direction": _DIRECTIONS.get(m["direction"], "?"),
                    "width": kind.width, "signed": kind.signed, "type": shown,
                    "fields": [{"name": n, "width": w} for n, w in kind.fields],
                    "unpacked": kind.unpacked, **self.place(m),
                })  # fmt: skip
                if m["direction"] == "In" and "internalSymbol" in m:
                    self._inputs[(), _address(m["internalSymbol"])] = m["name"]
            elif m["kind"] == "InterfacePort":
                self.ports.append({
                    "name": m["name"], "direction": "interface", "width": None, "signed": False,
                    "type": _shown(m.get("interfaceDef", "")), "fields": [], "unpacked": "",
                    **self.place(m),
                })  # fmt: skip
            elif m["kind"] == "Parameter":
                kind = self.type(m["type"])
                value = number(str(m.get("value", "")).replace(" ", ""))
                shown = value.value if value and value.value is not None else m.get("value")
                self.parameters.append({
                    "name": m["name"], "value": shown, "width": kind.width,
                    "kind": "localparam" if m.get("isLocal") else "parameter",
                    "declared": "body" if m.get("isBody") else "header",
                    "flag": kind.width == 1 and shown in (0, 1), **self.place(m),
                })  # fmt: skip

    def _members(self, members: list[Node], path: tuple, module: str, where: str) -> None:
        for m in members:
            kind = m["kind"]
            if kind == "Parameter":
                self._note(module, where, m["name"], m)
            elif kind == "WildcardImport":
                self._imported(module, _shown(m["package"]))
            elif kind == "ExplicitImport":
                self._imported(module, _shown(m["package"]), m.get("importName", m["name"]))
            elif kind == "Instance":
                self._instance(m, path, module)
            elif kind in ("GenerateBlock", "GenerateBlockArray", "InstanceArray"):
                if m.get("isUninstantiated"):
                    continue
                if m.get("branchKind") and not path:
                    self.built.append({"name": m["name"], "branch": m["branchKind"],
                                       **self.place(m)})  # fmt: skip
                inner = f"{where}.{m['name']}" + (f"[{m['constructIndex']}]"
                                                  if "constructIndex" in m else "")  # fmt: skip
                self._members(m.get("members", []), path, module, inner)
            elif kind == "ContinuousAssign":
                assignment = m["assignment"]
                if assignment.get("kind") == "Assignment":
                    self._drives(path, assignment["left"], path, assignment["right"])
            elif kind in ("Net", "Variable") and "initializer" in m:
                self._driven((path, str(m["addr"])), path, m["initializer"])
            elif kind == "ProceduralBlock" and not self._in_checker(m):
                self._clocked(m, path)
            elif kind == "ProceduralBlock":
                self._property(m)

    def _property(self, node: Node) -> None:
        """The structure of a concurrent assertion, as slang understands it."""
        label, body = "", node.get("body")
        while isinstance(body, dict) and body.get("kind") == "Block":
            label = _shown(body.get("block", "")) or label
            body = body.get("body")
        if isinstance(body, dict) and body.get("kind") == "ConcurrentAssertion" and label:
            self.shapes.setdefault(label, set()).add(sva_nfa.shape_of_property(body))

    def _in_checker(self, node: Node) -> bool:
        return (node.get("source_file") or "") in self._checkers

    def _instance(self, m: Node, path: tuple, module: str) -> None:
        body, inner = self._body(m["body"]), (*path, m["name"])
        if body.get("source_file") in self._checkers:
            values = {p["name"]: p.get("value") for p in body.get("members", [])
                      if p["kind"] == "Parameter" and not p.get("isLocal")}  # fmt: skip
            self.checkers.append({
                "instance": ".".join(inner), "module": body["name"],
                "parameters": {k: _plain(v) for k, v in values.items()}, **self.place(m),
            })  # fmt: skip
        for c in m.get("connections", []):
            port, given = c["port"], c.get("expr")
            if not isinstance(given, dict) or not isinstance(port, dict):
                continue
            inside = port.get("internalSymbol")
            if not inside:
                continue
            here = (inner, _address(inside))
            if port.get("direction") == "In":
                self._driven(here, path, given)
            elif given.get("kind") == "Assignment":  # an output drives what it is connected to
                outer = _signal(given["left"])
                if outer and not outer[1]:
                    self._connect((path, outer[0]), here, False)
        self.walk(m["body"], inner)

    # -------------------------------------------------------- Clocks and resets

    def _connect(self, target: tuple, source: tuple, inverted: bool) -> None:
        self._drivers[target] = None if target in self._drivers else (source, inverted)

    def _driven(self, target: tuple, path: tuple, value: Node) -> None:
        found = _signal(value)
        if found:
            self._connect(target, (path, found[0]), found[1])

    def _drives(self, path: tuple, left: Node, where: tuple, right: Node) -> None:
        target = _signal(left)
        if target and not target[1]:
            self._driven((path, target[0]), where, right)

    def _input(self, key: tuple, inverted: bool) -> tuple[str, bool] | None:
        """The input of the design that a signal is, and whether it is inverted on the way."""
        for _ in range(100):
            if key in self._inputs:
                return self._inputs[key], inverted
            step = self._drivers.get(key)
            if step is None:
                return None
            key, inverted = step[0], inverted ^ step[1]
        return None

    def _clocked(self, node: Node, path: tuple) -> None:
        body = node.get("body")
        while isinstance(body, dict) and body.get("kind") == "Block":
            body = body.get("body")
        if not isinstance(body, dict) or body.get("kind") != "Timed":
            return
        timing = body["timing"]
        events = timing["events"] if timing["kind"] == "EventList" else [timing]
        found = []
        for e in events:
            if e.get("kind") != "SignalEvent" or e.get("edge") not in ("PosEdge", "NegEdge"):
                return
            signal = _signal(e["expr"])
            if signal is None:
                return
            place = self.place(node, "ProceduralBlock")
            found.append(((path, signal[0]), signal[1], e["edge"], place))
        first = _first_statement(body["stmt"])
        levels, constant = [], False
        if first and first["kind"] == "Conditional" and len(first["conditions"]) == 1:
            condition = first["conditions"][0]["expr"]
            place = self.place(condition, "Conditional")
            levels = [((path, a), high, place) for a, high in _levels(condition, True)]
            constant = _only_constants(first["ifTrue"])
        self._blocks.append(_Block(found, levels, constant))

    def clocks_and_resets(self) -> tuple[list[dict], list[dict]]:
        """Every input of the design that clocks or resets a register, the most used one first."""
        clocks: dict[tuple[str, str], list[dict]] = {}
        resets: dict[tuple[str, str, str], list[dict]] = {}
        for block in self._blocks:
            levels = {}
            for key, high, place in block.levels:
                named = self._input(key, not high)
                if named:
                    levels[named[0]] = ("low" if named[1] else "high", place)
            events = []
            for key, inverted, edge, place in block.events:
                named = self._input(key, inverted)
                if named:
                    rising = (edge == "PosEdge") != named[1]
                    events.append((named[0], rising, place))
            for name, rising, place in events:
                if len(block.events) > 1 and name in levels:
                    level = "high" if rising else "low"
                    resets.setdefault((name, level, ASYNCHRONOUS), []).append(place)
                else:
                    edge = "posedge" if rising else "negedge"
                    clocks.setdefault((name, edge), []).append(place)
            if len(block.events) == 1 and block.constant:
                for name, (level, place) in levels.items():
                    port = next(p for p in self.ports if p["name"] == name)
                    if port["width"] == 1 and not port["unpacked"]:
                        resets.setdefault((name, level, SYNCHRONOUS), []).append(place)
        return (
            _most_used([
                {"signal": n, "edge": e, "blocks": len(p), **p[0], "ast_kind": "SignalEvent"}
                for (n, e), p in clocks.items()
            ]),
            _most_used([
                {"signal": n, "active": a, "kind": k, "blocks": len(p), **p[0]}
                for (n, a, k), p in resets.items()
            ]),
        )  # fmt: skip


def _most_used(rows: list[dict]) -> list[dict]:
    """The order of the source decides between two that are used equally often. A reset without a
    clock comes before one that needs the clock, since a plain clear looks like the latter."""
    return sorted(rows, key=lambda r: (r.get("kind") == SYNCHRONOUS, -r["blocks"]))


# ---------------------------------------------------------------------- Expressions


def _address(symbol: str) -> str:
    return symbol.split(" ")[0]


def _shown(symbol: str) -> str:
    return symbol.split(" ")[-1]


def _plain(value: Any) -> Any:
    found = number(str(value).replace(" ", ""))
    return found.value if found and found.value is not None else value


def _signal(e: Node) -> tuple[str, bool] | None:
    """(address of the signal, inverted) of a name, also behind a conversion or a ``~``."""
    inverted = False
    while True:
        kind = e.get("kind")
        if kind == "NamedValue" and "constant" not in e:
            return _address(e["symbol"]), inverted
        if kind == "Conversion" or (
            kind == "UnaryOp" and e.get("op") in ("LogicalNot", "BitwiseNot")
        ):
            inverted ^= kind == "UnaryOp"
            e = e["operand"]
        else:
            return None


def _levels(e: Node, high: bool) -> list[tuple[str, bool]]:
    """(signal, whether it is 1) for each signal that alone makes a condition true."""
    kind, op = e.get("kind"), e.get("op")
    if (found := _signal(e)) is not None:
        return [(found[0], high != found[1])]
    if kind == "Conversion":
        return _levels(e["operand"], high)
    if kind != "BinaryOp":
        return []
    if op in ("LogicalOr", "BinaryOr"):
        return [*_levels(e["left"], high), *_levels(e["right"], high)]
    if op in ("Equality", "CaseEquality", "Inequality", "CaseInequality"):
        for one, other in ((e["left"], e["right"]), (e["right"], e["left"])):
            value = number(str(other.get("constant", other.get("value", ""))))
            if value and value.value in (0, 1) and (found := _signal(one)):
                same = op in ("Equality", "CaseEquality")
                return [(found[0], (bool(value.value) == same) != found[1])]
    return []


def _first_statement(s: Any) -> Node | None:
    while isinstance(s, dict) and s.get("kind") in ("Block", "List"):
        inner = s.get("body", s.get("list"))
        if isinstance(inner, list):
            inner = [x for x in inner if x.get("kind") not in ("Empty", "VariableDeclaration")]
            inner = inner[0] if inner else None
        s = inner
    return s if isinstance(s, dict) else None


def _only_constants(statement: Any) -> bool:
    """True if a branch assigns something, and nothing but constants."""
    found, stack = False, [statement]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            if node.get("kind") == "Assignment":
                if not _is_constant(node["right"]):
                    return False
                found = True
                continue
            stack.extend(v for k, v in node.items() if k != "conditions")
    return found


def _is_constant(e: Any) -> bool:
    if not isinstance(e, dict):
        return True
    if "constant" in e or e.get("kind") in _LITERALS:
        return True
    if e.get("kind") in ("NamedValue", "HierarchicalValue", "Call"):
        return False
    inner = [v for v in e.values() if isinstance(v, (dict, list))]
    return bool(inner) and all(
        _is_constant(x) for v in inner for x in (v if isinstance(v, list) else [v])
    )


# ----------------------------------------------------------------------------- Text


def _outside(text: str, wanted: str) -> int:
    depth = 0
    for k, char in enumerate(text):
        if depth == 0 and text.startswith(wanted, k):
            return k
        depth += (char in "{[(") - (char in "}])")
    return -1


def _opening(text: str) -> int:
    """Where the bracket starts that ends the text."""
    depth = 0
    for k in range(len(text) - 1, -1, -1):
        depth += (text[k] == "]") - (text[k] == "[")
        if depth == 0:
            return k
    return -1


def _parts(text: str, separator: str) -> list[str]:
    parts, depth, start = [], 0, 0
    for k, char in enumerate(text):
        if char == separator and depth == 0:
            parts.append(text[start:k])
            start = k + 1
        depth += (char in "{[(") - (char in "}])")
    return [p for p in [*parts, text[start:]] if p.strip()]
