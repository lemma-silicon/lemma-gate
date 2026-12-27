"""Faults that are read from the syntax tree of slang, and not from the text.

``slang --ast-json`` elaborates the design. Its tree has the type and the width of every
expression, the value of every parameter, and only the generate branches that these parameters
build. So a fault made from it is about logic that exists, and a slice stays inside of its signal.
Names in macros, declarations and assertions are never touched.

Besides the operator faults of mutate.py there are seven families, after the bugs that designers
make in RTL:

    part_select     a slice that is one bit off or one bit short, an index that is one off
    shift_op        << in place of >>, and the other way round
    ternary_mux     the arms of ``c ? a : b`` swapped, which is the same as an inverted ``c``
    case_drop       one item of a case statement is missing, or the default is
    fsm_redirect    a state machine goes to another state of its type
    const_boundary  a constant is 0, 1, the largest value of its width, or the one below it
    concat_reorder  two neighbours in ``{a, b}`` swapped

Each fault is an edit of the text, with the place of the node that it changes. If slang cannot
elaborate the design, there is no tree, and mutate.py finds the operator faults in the tokens. The
record says which of the two it was.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import ports, switch
from .classes import (
    CASE_DROP,
    CONCAT_REORDER,
    CONST_BOUNDARY,
    FSM_REDIRECT,
    PART_SELECT,
    SHIFT_OP,
    TERNARY_MUX,
)
from .config import Config
from .constants import number
from .faults import Edit
from .lexer import Token, match_forward, tokenize
from .mutate import flip
from .schemata import statement_end
from .tools import run

SLANG, LEXER = "slang-ast", "lexer"
Node = dict[str, Any]

_SWAPS = {
    "Equality": ("==", "relational", "!="), "Inequality": ("!=", "relational", "=="),
    "CaseEquality": ("===", "relational", "!=="), "CaseInequality": ("!==", "relational", "==="),
    "LessThan": ("<", "relational", "<="), "LessThanEqual": ("<=", "relational", "<"),
    "GreaterThan": (">", "relational", ">="), "GreaterThanEqual": (">=", "relational", ">"),
    "Add": ("+", "arithmetic", "-"), "Subtract": ("-", "arithmetic", "+"),
    "Multiply": ("*", "arithmetic", "+"),
    "BinaryAnd": ("&", "bitwise", "|"), "BinaryOr": ("|", "bitwise", "&"),
    "BinaryXor": ("^", "bitwise", "|"),
    "LogicalAnd": ("&&", "guard", "||"), "LogicalOr": ("||", "guard", "&&"),
}  # fmt: skip
_SHIFTS = {
    "LogicalShiftLeft": ("<<", ">>"), "LogicalShiftRight": (">>", "<<"),
    "ArithmeticShiftLeft": ("<<<", ">>>"), "ArithmeticShiftRight": (">>>", "<<<"),
}  # fmt: skip
_ALWAYS = ("Always", "AlwaysComb", "AlwaysFF", "AlwaysLatch")
_LITERALS = ("IntegerLiteral", "UnbasedUnsizedIntegerLiteral")
_PATTERNS = ("SimpleAssignmentPattern", "StructuredAssignmentPattern",
             "ReplicatedAssignmentPattern")  # fmt: skip
WIDEST = 64  # bits of a constant that gets the values at the ends of its range


@dataclass(frozen=True)
class Tree:
    """The faults of each file, in source order."""

    edits: dict[str, tuple[Edit, ...]]
    engine: str = SLANG
    reason: str = ""  # why the engine is not slang
    instances: dict[str, str] = field(default_factory=dict)  # {path below the top: module}


def read(config: Config, folder: Path) -> Tree:
    """The faults of a design. ``folder`` holds its files under their names. Without a tree the
    answer holds no edits, and says why."""
    names = [config.name(p) for p in config.rtl]
    with tempfile.TemporaryDirectory(prefix="lemma-ast-") as scratch:
        target = Path(scratch) / "ast.json"
        command = ["slang", "-q", "--top", config.top, *ports.arguments(config), *names]
        command += ["--ast-json", str(target), "--ast-json-source-info"]
        if not switch.available():
            return Tree({}, LEXER, "slang is not installed")
        code, output = run(command, folder, timeout=switch.TIMEOUT)
        if code != 0 or not target.is_file():
            said = [line for line in output.splitlines() if "error:" in line] or ["no message"]
            return Tree({}, LEXER, f"slang cannot elaborate {config.top}: {said[0]}")
        design = json.loads(target.read_text(encoding="utf-8"))["design"]
    texts = {config.name(p): p.read_text(encoding="utf-8") for p in config.mutated}
    return Tree(_Walk(design, texts).edits(), instances=instances(design))


def instances(design: Node) -> dict[str, str]:
    """{path of an instance, as Yosys names it in a flat netlist: its module}. The top is ""."""
    found: dict[str, str] = {}
    bodies: dict[str, Node] = {}  # slang writes the body of equal instances once

    def body(n: Node) -> Node:
        own = n["body"]
        if isinstance(own, dict):
            bodies[str(own["addr"])] = own
            return own
        return bodies.get(own.split(" ")[0], {})

    def walk(members: list[Node], path: str) -> None:
        for n in members:
            kind, name = n.get("kind"), n.get("name", "")
            if kind == "Instance":
                own = f"{path}{name}"
                found[own] = str(body(n).get("definition", "")).split(" ")[-1]
                walk(body(n).get("members", []), f"{own}.")
            elif kind == "GenerateBlock" and not n.get("isUninstantiated"):
                walk(n.get("members", []), f"{path}{name or 'genblk' + str(n['constructIndex'])}.")
            elif kind == "GenerateBlockArray":
                for block in n.get("members", []):
                    inside = block.get("members", [])
                    index = next((m.get("value") for m in inside if m["kind"] == "Parameter"), None)
                    if block["kind"] == "GenerateBlock":
                        index = block["constructIndex"] if index is None else index
                        walk(inside, f"{path}{name}[{index}].")

    tops = [m for m in design["members"] if m["kind"] == "Instance"]
    for top in tops:
        found[""] = str(top["body"].get("definition", "")).split(" ")[-1]
        walk(top["body"].get("members", []), "")
    return found


class _File:
    """One source file: its tokens, and the positions that slang gives as line and column."""

    def __init__(self, text: str):
        self.text = text
        self.tokens = tokenize(text)
        self.starts = {t.start: k for k, t in enumerate(self.tokens)}
        self.ends = {t.end: k for k, t in enumerate(self.tokens)}
        self._lines = [0, *(m.end() for m in re.finditer("\n", text))]
        self._plain = text.isascii()

    def at(self, line: int, column: int) -> int:
        start = self._lines[line - 1]
        if self._plain:
            return start + column - 1
        end = self._lines[line] if line < len(self._lines) else len(self.text)
        before = self.text[start:end].encode()[: column - 1]  # slang counts bytes
        return start + len(before.decode(errors="ignore"))


@dataclass(frozen=True)
class _Place:
    """Where a node stands in the text."""

    file: str
    start: int
    end: int
    first: int  # its tokens
    last: int


class _Walk:
    def __init__(self, design: Node, texts: dict[str, str]):
        self._design = design
        self._files = {name: _File(text) for name, text in texts.items()}
        self._types = switch.Reader(design, set(), {})
        self._states: dict[str, tuple[list[str], int]] = {}  # {address: (names of a type, place)}
        self._constants: set[str] = set()  # addresses of the parameters
        self._found: dict[str, dict[tuple[int, int, str], Edit]] = defaultdict(dict)
        # {(file, target): {name of a parameter: places}} for states that are parameters
        self._encoded: dict[tuple[str, str], dict[str, list[_Place]]] = defaultdict(dict)
        self._index(design)

    def edits(self) -> dict[str, tuple[Edit, ...]]:
        self._walk()
        for (_, _), names in sorted(self._encoded.items()):
            legal = sorted(names)
            for k, name in enumerate(legal if len(legal) > 1 else []):
                for place in names[name]:
                    self._redirect(place, legal[(k + 1) % len(legal)])
        return {
            file: tuple(sorted(found.values(), key=lambda e: (e.start, e.end, e.replacement)))
            for file, found in self._found.items()
        }

    def _index(self, design: Node) -> None:
        stack: list[Any] = [design]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                if node.get("kind") == "EnumType":
                    members = [m for m in node.get("members", []) if m["kind"] == "EnumValue"]
                    names = [m["name"] for m in members]
                    for k, member in enumerate(members):
                        self._states[str(member["addr"])] = names, k
                elif node.get("kind") == "Parameter":
                    self._constants.add(str(node["addr"]))
                stack.extend(v for v in node.values() if isinstance(v, (dict, list)))

    # ------------------------------------------------------------------------ The tree

    def _walk(self) -> None:
        """Every statement and expression of the design. ``assigned`` marks what a target gets
        unchanged, and ``target`` is that target."""
        stack: list[tuple[Node, str]] = [
            (m, "") for m in self._design["members"] if m["kind"] == "Instance"
        ]
        while stack:
            node, target = stack.pop()
            kind = node.get("kind", "")
            for child, goes in self._visit(kind, node, target):
                if isinstance(child, dict):
                    stack.append((child, goes))
                elif isinstance(child, list):
                    stack += [(c, goes) for c in child if isinstance(c, dict)]

    def _visit(self, kind: str, n: Node, target: str) -> Iterator[tuple[Any, str]]:
        """Note the faults of a node, and return the nodes in it that can have faults."""
        if kind == "Instance":
            yield (
                [
                    c["expr"]
                    for c in n.get("connections", [])
                    if isinstance(c.get("expr"), dict) and c["expr"]["kind"] != "Assignment"
                ],
                "",
            )
            if isinstance(n.get("body"), dict):
                yield n["body"], ""
        elif kind in ("InstanceBody", "GenerateBlock", "GenerateBlockArray"):
            if not n.get("isUninstantiated"):
                yield n.get("members", []), ""
        elif kind == "InstanceArray":
            yield n.get("elements", n.get("members", [])), ""
        elif kind == "ContinuousAssign":
            yield n.get("assignment"), ""
        elif kind == "Net":
            yield n.get("initializer"), ""
        elif kind == "ProceduralBlock":
            if n.get("procedureKind") in _ALWAYS:
                yield n.get("body"), ""
        elif kind in ("Subroutine", "Block", "RepeatLoop", "ForLoop", "WhileLoop", "ForeachLoop"):
            yield n.get("body"), ""
        elif kind == "List":
            yield n.get("list", []), ""
        elif kind == "Timed":
            yield n.get("stmt"), ""
        elif kind == "Conditional":
            for condition in n.get("conditions", []):
                self._guard(condition["expr"])
                yield condition["expr"], ""
            yield n.get("ifTrue"), ""
            yield n.get("ifFalse"), ""
        elif kind == "Case":
            self._case(n)
            yield n.get("expr"), ""
            for item in n.get("items", []):
                yield item.get("expressions", []), ""
                yield item.get("stmt"), ""
            yield n.get("defaultCase"), ""
        elif kind in ("ExpressionStatement", "Return"):
            yield n.get("expr"), ""
        elif kind == "Assignment":
            left = n["left"]
            yield n["right"], left.get("symbol", "a target") if isinstance(left, dict) else ""
            if left.get("kind") == "ElementSelect" and "constant" not in left["selector"]:
                yield left.get("selector"), ""
        else:
            yield from self._expression(kind, n, target)

    def _expression(self, kind: str, n: Node, target: str) -> Iterator[tuple[Any, str]]:
        if kind == "BinaryOp":
            self._binary(n)
            yield n["left"], ""
            yield n["right"], ""
        elif kind == "UnaryOp":
            self._unary(n)
            yield n["operand"], ""
        elif kind == "ConditionalOp":
            self._ternary(n)
            yield [c["expr"] for c in n["conditions"]], ""
            yield n["left"], target
            yield n["right"], target
        elif kind == "Conversion":
            inner = n["operand"]
            if inner.get("kind") == "IntegerLiteral":
                self._literal(inner, self._types.type(n.get("type", "")).width)
            else:
                yield inner, target
        elif kind in _LITERALS:
            self._literal(n, self._types.type(n.get("type", "")).width)
        elif kind == "Concatenation":
            self._concatenation(n)
            yield n.get("operands", []), ""
        elif kind == "Replication":
            yield n.get("concat"), ""
        elif kind == "RangeSelect":
            self._range(n)
            yield n["value"], ""
            if "constant" not in n["left"]:
                yield n["left"], ""
        elif kind == "ElementSelect":
            self._element(n)
            yield n["value"], ""
            if "constant" not in n["selector"]:
                yield n["selector"], ""
        elif kind == "MemberAccess":
            yield n.get("value"), ""
        elif kind == "NamedValue" and target:
            self._state(n, target)
        elif kind == "Call":
            if not str(n.get("subroutine", "")).startswith("$"):
                yield n.get("arguments", []), ""
        elif kind == "Inside":
            yield n.get("left"), ""
        elif kind in _PATTERNS:
            yield n.get("elements", []), target

    # ------------------------------------------------------------------- Places and edits

    def _place(self, node: Node | None) -> _Place | None:
        """Where a node stands, or None if it comes from a macro or from another file."""
        if not node or "source_line_start" not in node:
            return None
        name = re.sub(r"^(\./)+", "", node.get("source_file_start", ""))
        file = self._files.get(name)
        if file is None or node.get("source_file_end") != node.get("source_file_start"):
            return None
        start = file.at(node["source_line_start"], node["source_column_start"])
        end = file.at(node["source_line_end"], node["source_column_end"])
        first, last = file.starts.get(start), file.ends.get(end)
        if first is None or last is None or last < first:
            return None
        if any(t.kind == "directive" for t in file.tokens[first : last + 1]):
            return None
        return _Place(name, start, end, first, last)

    def _text(self, place: _Place) -> str:
        return self._files[place.file].text[place.start : place.end]

    def _add(self, file: str, start: int, end: int, replacement: str, category: str,
             scope: tuple[int, int], kind: str = "", note: str = "") -> None:  # fmt: skip
        if self._files[file].text[start:end] == replacement:
            return
        extra = {"fault_class": kind, "note": note} if kind else {}
        edit = Edit(start, end, replacement, category, scope, **extra)
        self._found[file].setdefault((start, end, replacement), edit)

    # ----------------------------------------------------------------------- Operators

    def _between(self, n: Node, text: str) -> tuple[_Place, _Place, Token] | None:
        """The places of both operands, and the operator between them."""
        left, right = self._place(n["left"]), self._place(n["right"])
        if left is None or right is None or left.file != right.file:
            return None
        for token in self._files[left.file].tokens[left.last + 1 : right.first]:
            if token.text == text:
                return left, right, token
            if token.text != ")":
                return None
        return None

    def _binary(self, n: Node) -> None:
        op = n.get("op", "")
        if op in _SHIFTS:
            text, other = _SHIFTS[op]
            if found := self._between(n, text):
                left, right, token = found
                self._add(left.file, token.start, token.end, other, "shift_direction",
                          (left.first, right.last), SHIFT_OP)  # fmt: skip
        if op not in _SWAPS:
            return
        text, category, other = _SWAPS[op]
        found = self._between(n, text)
        if found is None:
            return
        left, right, token = found
        self._add(left.file, token.start, token.end, other, category, (left.first, right.last))
        if op == "LogicalAnd":
            for part in (left, right):
                self._add(part.file, part.start, part.end, "1'b1", "guard", (part.first, part.last))

    def _unary(self, n: Node) -> None:
        text = {"LogicalNot": "!", "BitwiseNot": "~"}.get(n.get("op", ""))
        place = self._place(n)
        if place is None or text is None:
            return
        token = self._files[place.file].tokens[place.first]
        if token.text == text:
            kind = "guard" if text == "!" else "bitwise"
            self._add(place.file, token.start, token.end, "", kind, (place.first, place.last))

    def _guard(self, condition: Node) -> None:
        """An ``if`` that is always taken. Each part of ``a && b`` has a fault of its own."""
        place = self._place(condition)
        if place and not (condition.get("kind") == "BinaryOp" and condition["op"] == "LogicalAnd"):
            self._add(place.file, place.start, place.end, "1'b1", "guard",
                      (place.first, place.last))  # fmt: skip

    def _literal(self, n: Node, width: int | None) -> None:
        place = self._place(n)
        if place is None or place.first != place.last:
            return
        file = self._files[place.file]
        token = file.tokens[place.first]
        following = file.tokens[place.first + 1].text if place.first + 1 < len(file.tokens) else ""
        if token.kind != "number" or following in ("'", "'{"):
            return
        scope = (place.first, place.first)
        flipped = flip(token.text)
        if flipped:
            self._add(place.file, place.start, place.end, flipped, "constant", scope)
        value = number(str(n.get("value", "")).replace(" ", ""))
        plain = "'" in token.text[:-1] and not re.search(r"'[sS]", token.text)
        if n["kind"] != "IntegerLiteral" or value is None or not width or not flipped:
            return
        if not 2 <= width <= WIDEST or not plain:
            return
        most = 2**width - 1
        for other in dict.fromkeys((0, 1, most - 1, most)):
            if other not in (value.value, value.value ^ 1):
                self._add(place.file, place.start, place.end, f"{width}'h{other:x}",
                          "boundary_value", scope, CONST_BOUNDARY)  # fmt: skip

    # ------------------------------------------------------------------------- Families

    def _swap(self, a: Node, b: Node, category: str, kind: str) -> None:
        """Two pieces of the text in the place of each other."""
        one, two = self._place(a), self._place(b)
        if one is None or two is None or one.file != two.file or one.end > two.start:
            return
        text = self._files[one.file].text
        middle = text[one.end : two.start]
        swapped = text[two.start : two.end] + middle + text[one.start : one.end]
        self._add(one.file, one.start, two.end, swapped, category, (one.first, two.last), kind)

    def _ternary(self, n: Node) -> None:
        if len(n.get("conditions", [])) == 1:
            self._swap(n["left"], n["right"], "arms_swapped", TERNARY_MUX)

    def _concatenation(self, n: Node) -> None:
        parts = n.get("operands", [])
        pairs = [(k, k + 1) for k in range(len(parts) - 1)]
        for a, b in dict.fromkeys(pairs[:1] + pairs[-1:]):
            self._swap(parts[a], parts[b], "operands_swapped", CONCAT_REORDER)

    def _bounds(self, node: Node) -> tuple[int, int] | None:
        """(lowest, highest) index of the outermost dimension of a value."""
        text = str(node.get("type", ""))
        for _ in range(8):
            address, _, rest = text.partition(" ")
            text = rest if address.isdigit() else text
            shape = text.split("$", 1)[1] if "$" in text else text[text.find("[") :]
            found = re.match(r"\[(-?\d+):(-?\d+)\]", shape)
            if found and "{" not in text:
                low, high = sorted((int(found[1]), int(found[2])))
                return low, high
            named = self._types.named.get(address)
            if named is None:
                return None
            text = str(named.get("target", named.get("baseType", "")))
        return None

    def _range(self, n: Node) -> None:
        left, right = self._place(n["left"]), self._place(n["right"])
        bounds = self._bounds(n["value"])
        values = [number(str(n[k].get("constant", "")).replace(" ", "")) for k in ("left", "right")]
        if left is None or right is None or bounds is None or left.file != right.file:
            return
        text = self._files[left.file].text
        a, b = self._text(left), self._text(right)
        scope = (left.first, right.last)
        if n.get("selectionKind") == "Simple":
            if None in values:
                return
            low, high = sorted(v.value for v in values if v)
            step = "+ 1" if high < bounds[1] else "- 1" if low > bounds[0] else ""
            if step:
                self._add(left.file, left.start, right.end, f"({a}) {step}:({b}) {step}",
                          "range_shifted", scope, PART_SELECT)  # fmt: skip
            if high > low:
                falls = values[0] and values[0].value == high
                shorter = f"({a}) - 1:{b}" if falls else f"{a}:({b}) - 1"
                self._add(left.file, left.start, right.end, shorter, "range_shorter", scope,
                          PART_SELECT)  # fmt: skip
            return
        step = "+ 1"
        if values[0] is not None and values[1] is not None:
            up = n.get("selectionKind") == "IndexedUp"
            top = values[0].value + (values[1].value - 1 if up else 0)
            least = values[0].value - (0 if up else values[1].value - 1)
            step = "+ 1" if top < bounds[1] else "- 1" if least > bounds[0] else ""
        if step:
            between = text[left.end : left.end]
            self._add(left.file, left.start, left.end, f"({a}) {step}{between}", "range_shifted",
                      (left.first, left.last), PART_SELECT)  # fmt: skip

    def _element(self, n: Node) -> None:
        place, bounds = self._place(n["selector"]), self._bounds(n["value"])
        if place is None or bounds is None or bounds[0] == bounds[1]:
            return
        text = self._text(place)
        value = number(str(n["selector"].get("constant", "")).replace(" ", ""))
        if value is None:
            moved = f"({text}) + 1'b1"  # which wraps, since an index has the width that it has
        else:
            moved = f"({text}) {'+ 1' if value.value < bounds[1] else '- 1'}"
        self._add(place.file, place.start, place.end, moved, "index_off",
                  (place.first, place.last), PART_SELECT)  # fmt: skip

    def _case(self, n: Node) -> None:
        for item in n.get("items", []):
            labels = [self._place(e) for e in item.get("expressions", [])]
            if not labels or labels[0] is None or not isinstance(item.get("stmt"), dict):
                continue
            tokens = self._files[labels[0].file].tokens
            colon = labels[0].first
            while tokens[colon].text != ":":
                close = tokens[colon].text in ("(", "[", "{", "'{")
                colon = match_forward(tokens, colon) + 1 if close else colon + 1
            self._drop(labels[0].file, labels[0].first, colon + 1, "case_item")
        place = self._start(n.get("defaultCase"))
        if place:
            file, first = place
            tokens = self._files[file].tokens
            before = first - 1 - (tokens[first - 1].text == ":")
            if tokens[before].text == "default" and tokens[first].text != ";":
                self._drop(file, before, first, "case_default")

    def _start(self, node: Node | None) -> tuple[str, int] | None:
        """The file and the first token of a statement, also if a macro stands in it."""
        if not node or "source_line_start" not in node:
            return None
        name = re.sub(r"^(\./)+", "", node.get("source_file_start", ""))
        file = self._files.get(name)
        if file is None:
            return None
        first = file.starts.get(file.at(node["source_line_start"], node["source_column_start"]))
        return None if first is None else (name, first)

    def _drop(self, file: str, first: int, statement: int, category: str) -> None:
        tokens = self._files[file].tokens
        last = statement_end(tokens, statement)
        if last is None:
            return
        start, end = tokens[first].start, tokens[last].end
        words = self._files[file].text[start : tokens[statement].start].split()
        label = " ".join(words).rstrip(": ")
        note = f"the item {label} is missing" if category == "case_item" else "there is no default"
        self._add(file, start, end, "", category, (first, last), CASE_DROP, note)

    def _state(self, n: Node, target: str) -> None:
        place = self._place(n)
        address, _, name = str(n.get("symbol", "")).partition(" ")
        if place is None:
            return
        if address in self._states:
            names, k = self._states[address]
            others = dict.fromkeys((names[(k + 1) % len(names)], names[k - 1]))
            for other in list(others)[: 1 if len(names) < 4 else 2]:
                if other != name:
                    self._redirect(place, other)
        elif address in self._constants and " " in target:
            self._encoded[place.file, target].setdefault(name, []).append(place)

    def _redirect(self, place: _Place, other: str) -> None:
        file = self._files[place.file]
        start = file.tokens[place.last].start  # after the name of a package
        self._add(place.file, start, place.end, other, "next_state", (place.first, place.last),
                  FSM_REDIRECT)  # fmt: skip


def families(edits: Iterable[Edit]) -> dict[str, int]:
    """How many faults each family has, for the record."""
    found: dict[str, int] = defaultdict(int)
    for edit in edits:
        found[edit.fault_class] += 1
    return dict(sorted(found.items()))
