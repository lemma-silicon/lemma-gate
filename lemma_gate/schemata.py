"""Many mutants in one source text, each behind a select of its own.

A mutant is one edit of the text, and to elaborate a design again for each edit is most of the work
on a large one. Here all edits go into the text together. Each is an alternative that a free wire
chooses:

    x <= a + b;     if (lemma_mut_0_0[7]) x <= a - b;
                    else x <= a + b;

With every select at 0 the text is the design. With one select at 1 it is that mutant. The
alternatives are whole statements, so each expression keeps the width and the sign that it has on
its own: a condition is reduced to one bit first, and a continuous assignment gets a variable of
the type of its target for each alternative. A mutant that does not fit any of these forms is left
out, and is then elaborated by itself.

Each alternative stands on lines of its own. So a message of a tool points at the mutant that caused
it, see ``Text.owners``. The caller takes that one out and tries again.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from .classes import TEMPORAL
from .faults import assignments, clocked_blocks, end_of_module
from .lexer import CLOSERS, OPENERS, LexError, Token, match_forward, tokenize
from .mutate import Mutant, nonblocking_tokens

SELECT = "lemma_mut_"  # lemma_mut_<file>_<module>[<mutant>]
HOLD = "lemma_hold_"  # what a register keeps while an asynchronous reset is active
# Before a statement stands one of these, or the label of a block.
_BEFORE = {";", "begin", "else", ")", ":", "end", "endcase", "do", "fork", "join"}
_CASES = ("case", "casex", "casez")
_BEFORE = (";", "begin", "end", "generate", "endgenerate")  # what a new item can follow
_NETS = ("wire", "tri", "wand", "wor")
# These edits keep the type of what they change, so both alternatives have one width.
_SAME_TYPE = {"relational", "arithmetic", "constant"}


@dataclass(frozen=True)
class Text:
    """The source of one file with its mutants."""

    source: str
    selects: dict[str, tuple[str, int]]  # {mutant: (name of the wire, bit)}
    owners: dict[int, str]  # {line: the mutant that wrote it}

    def owner(self, line: int) -> str | None:
        return self.owners.get(line)


@dataclass
class _Unit:
    """A piece of the source that has alternatives. Units do not overlap."""

    kind: str  # statement, assign, net, condition, value
    start: int
    end: int
    first: int = 0  # the token at the start
    target: tuple[int, int] = (0, 0)  # positions of the assigned signal
    value: int = 0  # position of the assigned value
    mutants: list[Mutant] = field(default_factory=list)


class Schemata:
    """``number`` tells the files of a design apart, since all wires get names of their own."""

    def __init__(self, source: str, mutants: Iterable[Mutant], number: int = 0):
        self._source, self._number = source, number
        self._tokens = tokenize(source)
        self._starts = [t.start for t in self._tokens]
        self._assigned = assignments(self._tokens, nonblocking_tokens(self._tokens))
        self._modules = [
            (k, end_of_module(self._tokens, k), self._after_header(k))
            for k, t in enumerate(self._tokens) if t.text == "module"
        ]  # fmt: skip
        self._resets: set[int] = set()  # the bracket before the condition of an async reset
        self._blocks = self._async_blocks()
        self._mutants = sorted(mutants, key=lambda m: (m.start, m.end, m.id))
        self._units: dict[tuple[int, int], _Unit] = {}
        self._drops: list[tuple[Mutant, str, int, int]] = []  # case items, see _drop
        self._ports: dict[tuple[int, str], list[Mutant]] = defaultdict(list)
        self.placed: list[Mutant] = []
        for mutant in self._mutants:
            if self._place(mutant):
                self.placed.append(mutant)

    # ------------------------------------------------------------ Where an edit belongs

    def _index(self, position: int) -> int:
        """The token at a position, or the one before it."""
        return max(0, bisect_right(self._starts, position) - 1)

    def _module(self, position: int) -> int | None:
        for number, (first, last, body) in enumerate(self._modules):
            if body and self._starts[body - 1] < position and first < self._index(position) <= last:
                return number
        return None

    def _after_header(self, k: int) -> int:
        """The first token after the ``;`` that ends a module header, or 0."""
        tokens, i = self._tokens, k + 2
        while i < len(tokens):
            if tokens[i].text == "import":
                while tokens[i].text != ";":
                    i += 1
                i += 1
            elif tokens[i].text in OPENERS:
                i = match_forward(tokens, i) + 1
            elif tokens[i].text == ";":
                return i + 1
            elif tokens[i].text == "endmodule":
                return 0
            else:
                i += 1
        return 0

    def _async_blocks(self) -> list[tuple[int, int]]:
        """(always, last token under reset) of each block with an asynchronous reset."""
        found = []
        for i, token in enumerate(self._tokens):
            if token.text not in ("always_ff", "always"):
                continue
            for event, condition, under in clocked_blocks(self._tokens, (i, i + 1)):
                edges = event.split().count("posedge") + event.split().count("negedge")
                if edges > 1:
                    last = self.statement_end(under) if condition and under else None
                    body = self._body(i)
                    while self._tokens[body].text in ("begin", ":") or (
                        self._tokens[body - 1].text == ":"
                    ):
                        body += 1
                    if self._tokens[body].text == "if":
                        self._resets.add(body + 1)
                    found.append((i, last or self.statement_end(self._body(i)) or i))
        return found

    def _body(self, always: int) -> int:
        return match_forward(self._tokens, always + 2) + 1

    def _place(self, mutant: Mutant) -> bool:
        module = self._module(mutant.start)
        if module is None:
            return False
        if mutant.fault_class == TEMPORAL:
            self._ports[module, mutant.original].append(mutant)
            return True
        if mutant.category in ("case_item", "case_default"):
            return self._drop(mutant)
        first, last = self._index(mutant.start), self._index(max(mutant.start, mutant.end - 1))
        try:
            unit = self._unit(first, last, mutant)
        except (LexError, IndexError):
            return False
        if unit is None:
            return False
        self._units.setdefault((unit.start, unit.end), unit).mutants.append(mutant)
        return True

    def _unit(self, first: int, last: int, mutant: Mutant) -> _Unit | None:
        tokens = self._tokens
        for start, op, end in self._assigned:
            if not start <= first <= last <= end and not (
                start == first + 1 and tokens[first].text == "assign" and last == end
            ):
                continue
            before = tokens[start - 1].text if start else ""
            target = (tokens[start].start, tokens[op - 1].end)
            value = tokens[op + 1].start
            if any(t.text == "," for t in _flat(tokens, op + 1, end + 1)):
                return None
            if before == "assign":
                if first > op or mutant.category == "late":
                    return _Unit("assign", tokens[start - 1].start, tokens[end + 1].end, start - 1,
                                 target, value)  # fmt: skip
                return None
            labelled = start > 2 and tokens[start - 2].text == ":" and (
                tokens[start - 3].text in ("begin", "end")
            )  # fmt: skip
            if before in _BEFORE or labelled:
                if self._parenthesized(start):
                    return None  # the header of a loop
                return _Unit("statement", tokens[start].start, tokens[end + 1].end, start, target)
            return self._net(start, op, end, target, value) if first > op else None
        return self._condition(first, last) or self._return(first, last) or self._value(first, last)

    def _parenthesized(self, index: int) -> bool:
        """Is this token inside of brackets, seen from the start of its statement?"""
        depth = 0
        for k in range(index - 1, -1, -1):
            text = self._tokens[k].text
            depth += (text in CLOSERS) - (text in OPENERS)
            if depth < 0:
                return True
            if depth == 0 and text in ("begin", "end", "module", "endmodule"):
                return False
        return False

    def _net(
        self, start: int, op: int, end: int, target: tuple[int, int], value: int
    ) -> _Unit | None:
        """``wire [3:0] x = a + b;``: a declaration that is a continuous assignment as well."""
        k = start
        while k and self._tokens[k - 1].text not in _BEFORE:
            k -= 1
        if self._tokens[k].text not in _NETS or op != start + 1:
            return None
        if any(t.text == "," for t in _flat(self._tokens, k, start)):
            return None
        return _Unit("net", self._tokens[op].start, self._tokens[end + 1].end, op, target, value)

    def _around(self, first: int, last: int) -> tuple[int, int] | None:
        """The brackets around some tokens: (opening, closing)."""
        depth = 0
        for k in range(first - 1, -1, -1):
            text = self._tokens[k].text
            if text in CLOSERS:
                depth += 1
            elif text in OPENERS:
                if depth == 0:
                    close = match_forward(self._tokens, k)
                    return (k, close) if close > last else None
                depth -= 1
            elif depth == 0 and text in (";", "begin", "end", "module"):
                return None
        return None

    def _condition(self, first: int, last: int) -> _Unit | None:
        """The condition of the ``if`` that these tokens are in, however deep."""
        found = self._around(first, last)
        while found:
            opening, close = found
            if self._tokens[opening].text == "(" and self._tokens[opening - 1].text == "if":
                if any(t.text in ("&&&", "matches") for t in self._tokens[opening:close]):
                    return None
                if opening in self._resets:
                    return None  # a tool has to recognize the reset in it
                return _Unit("condition", self._tokens[opening].end, self._tokens[close].start,
                             opening + 1)  # fmt: skip
            found = self._around(opening, close)
        return None

    def _return(self, first: int, last: int) -> _Unit | None:
        k = first
        while k and self._tokens[k].text not in ("return", ";", "begin", "end", "endfunction"):
            k -= 1
        if self._tokens[k].text != "return" or k == first:
            return None
        end = last
        while self._tokens[end].text != ";":
            end += 1
        return _Unit("statement", self._tokens[k].start, self._tokens[end].end, k)

    def _value(self, first: int, last: int) -> _Unit | None:
        """What is connected to a port of an instance, the subject of a ``case``, or a label."""
        tokens = self._tokens
        found = self._around(first, last)
        while found:
            opening, close = found
            named = (
                opening > 1
                and tokens[opening - 2].text == "."
                and (tokens[opening - 1].kind == "ident")
            )
            if tokens[opening].text == "(" and (named or tokens[opening - 1].text in _CASES):
                return _Unit("value", tokens[opening].end, tokens[close].start, opening + 1)
            first, last = opening, close
            found = self._around(opening, close)
        # Or it is a label, which ends at a comma or at a colon.
        low, high, depth = first, last, 0
        while low and not (depth == 0 and tokens[low - 1].text in (
            ",", ";", "end", "endcase", ")", "begin", "inside")):  # fmt: skip
            text = tokens[low - 1].text
            depth += (text in CLOSERS) - (text in OPENERS)
            low -= 1
        while tokens[high + 1].text not in (",", ":", ";"):
            text = tokens[high + 1].text
            high = match_forward(tokens, high + 1) if text in OPENERS else high + 1
        if tokens[high + 1].text == ";" or self._case_of(low) is None:
            return None
        return _Unit("value", tokens[low].start, tokens[high].end, low)

    # ------------------------------------------------------------------ Case statements

    def _case_of(self, index: int) -> tuple[int, int] | None:
        """The tokens of the subject of the ``case`` whose items surround this token. None for a
        ``casez`` too, since its labels are patterns, and an expression loses the wildcards."""
        depth = 0
        for k in range(index - 1, -1, -1):
            text = self._tokens[k].text
            if text in ("end", "endcase", "endfunction"):
                depth += 1
            elif text == "begin":
                depth -= 1
            elif text in _CASES:
                if depth == 0:
                    close = match_forward(self._tokens, k + 1)
                    plain = text == "case" and self._tokens[close + 1].text != "inside"
                    return (k + 2, close - 1) if plain else None
                depth -= 1
            if depth < 0 or text in ("module", "always_comb", "always_ff", "always"):
                return None
        return None

    def _drop(self, mutant: Mutant) -> bool:
        """An item of a ``case`` that is taken out: its label never matches, or the statement after
        ``default`` does nothing."""
        first = self._index(mutant.start)
        if self._tokens[first].start != mutant.start:
            return False
        if mutant.category == "case_default":
            after = first + 1 + (self._tokens[first + 1].text == ":")
            self._drops.append((mutant, "default", self._starts[after], 0))
            return True
        subject = self._case_of(first)
        if subject is None:
            return False
        a, b = self._starts[subject[0]], self._tokens[subject[1]].end
        # ``A, B: x = 1;`` has two labels, and neither of them matches.
        begin = close = first
        while self._tokens[close].text != ":":
            text = self._tokens[close].text
            close = match_forward(self._tokens, close) + 1 if text in OPENERS else close + 1
            if close >= len(self._tokens):
                return False
            if self._tokens[close].text in (",", ":"):
                self._drops.append((mutant, self._source[a:b], self._starts[begin],
                                    self._tokens[close - 1].end))  # fmt: skip
                begin = close + 1
        return True

    def statement_end(self, i: int | None) -> int | None:
        """The last token of the statement that starts at token ``i``."""
        return statement_end(self._tokens, i) if i is not None else None

    # --------------------------------------------------------------------------- The text

    def text(self, without: Iterable[str] = ()) -> Text:
        """The source with every placed mutant, except those in ``without``."""
        gone = set(without)
        selects: dict[str, tuple[str, int]] = {}
        count: dict[int, int] = defaultdict(int)

        def select(mutant: Mutant) -> str:
            module = self._module(mutant.start) or 0
            wire = f"{SELECT}{self._number}_{module}"
            if mutant.id in selects:
                return f"{wire}[{selects[mutant.id][1]}]"
            selects[mutant.id] = wire, count[module]
            count[module] += 1
            return f"{wire}[{count[module] - 1}]"

        out = _Writer(self._source)
        renamed: dict[int, dict[str, str]] = defaultdict(dict)
        heads: dict[int, list[tuple[str, str | None]]] = defaultdict(list)
        for (module, port), mutants in sorted(self._ports.items()):
            some = [m for m in mutants if m.id not in gone]
            if not some:
                continue
            now = f"lemma_now_{port}"
            renamed[module][port] = now
            register, _, _ = some[0].replacement.partition(f" assign {port} = ")
            heads[module].append((register, some[0].id))
            shown = now
            for m in some:
                value = m.replacement.partition(f" assign {port} = ")[2].partition(";")[0]
                shown = f"{select(m)} ? ({value}) : {shown}"
            heads[module].append((f"assign {port} = {shown};", some[0].id))

        def names(text: str, module: int) -> str:
            return _renamed(text, renamed.get(module, {}))

        for mutant, subject, start, end in self._drops:
            if mutant.id in gone:
                continue
            module = self._module(mutant.start) or 0
            if subject == "default":
                out.insert(start, f"if ({select(mutant)}) ; else ", mutant.id)
            else:
                chosen = names(subject, module)
                out.insert(start, f"({select(mutant)} ? ~({chosen}) : (", mutant.id)
                out.insert(end, "))", mutant.id)
        for _, unit in sorted(self._units.items()):
            some = [m for m in unit.mutants if m.id not in gone]
            if some:
                self._write(out, unit, some, select, names)
        for module, (_, last, body) in enumerate(self._modules):
            if count[module]:
                wire = f"{SELECT}{self._number}_{module}"
                head = [(f"(* keep *) wire [{count[module] - 1}:0] {wire};", None), *heads[module]]
                out.insert(self._tokens[body - 1].end, "", None, before=True)
                for text, owner in head:
                    out.insert(self._tokens[body - 1].end, text, owner)
                self._rename(out, body, last, renamed.get(module, {}))
        source, owners = out.done()
        return Text(source, selects, owners)

    def _rename(self, out: _Writer, body: int, last: int, table: dict[str, str]) -> None:
        for k in range(body, last):
            token = self._tokens[k]
            if token.text in table and self._tokens[k - 1].text != ".":
                out.replace(token.start, token.end, table[token.text])

    def _write(self, out: _Writer, unit: _Unit, mutants: list[Mutant], select, names) -> None:
        module = self._module(unit.start) or 0
        source = self._source
        golden = names(source[unit.start : unit.end], module)

        def edited(mutant: Mutant, start: int, end: int) -> str:
            text = source[start : mutant.start] + mutant.replacement + source[mutant.end : end]
            return names(text, module)

        if unit.kind == "statement":
            parts, before = [], []
            for m in mutants:
                text = edited(m, unit.start, unit.end)
                if m.category == "not_reset" and (block := self._async(unit.first)) is not None:
                    hold = f"{HOLD}{self._number}_{m.id}"
                    target = names(source[slice(*unit.target)], module)
                    before.append((f"wire type({target}) {hold};", m.id, block))
                    text = f"{target} <= {hold};"
                elif m.category == "not_reset":
                    text = ";"
                parts.append((f"if ({select(m)}) {text}", m.id))
            for text, owner, block in before:
                out.insert(self._starts[block], text, owner)
            lines = [("begin", None)]
            lines += [(f"{'else ' * (k > 0)}{t}", o) for k, (t, o) in enumerate(parts)]
            lines += [(f"else {golden}", None), ("end", None)]
            out.replace_lines(unit.start, unit.end, lines)
        elif unit.kind == "condition":
            chain = [(f"{select(m)} ? |({edited(m, unit.start, unit.end)}) :", m.id)
                     for m in mutants]  # fmt: skip
            out.replace_lines(unit.start, unit.end, [*chain, (f"|({golden})", None)])
        elif unit.kind == "value":
            chain = []
            for m in mutants:
                text = edited(m, unit.start, unit.end)
                if m.category not in _SAME_TYPE:
                    text = f"$bits({golden})'({text})"
                chain.append((f"{select(m)} ? ({text}) :", m.id))
            lines = [("(", None), *chain, (f"({golden}))", None)]
            out.replace_lines(unit.start, unit.end, lines)
        else:
            self._write_assign(out, unit, mutants, select, names, edited, module)

    def _write_assign(self, out, unit, mutants, select, names, edited, module) -> None:
        """Each alternative is assigned to a variable that has the type of the target."""
        source = self._source
        target = names(source[slice(*unit.target)], module)
        base = f"lemma_w_{self._number}_{unit.start}"
        end = unit.end - 1  # without the semicolon
        lines: list[tuple[str, str | None]] = [
            (f"var type({target}) {base}; assign {base} = "
             f"{names(source[unit.value : end], module)};", None)
        ]  # fmt: skip
        shown = base
        for k, m in enumerate(mutants):
            own = f"{base}_{k}"
            if m.category == "late":
                register, _, rest = m.replacement.partition(" assign lemma_now_")
                now = "lemma_now_" + rest.partition(" ")[0]
                lines.append((f"{names(register, module)} assign {now} = {base};", m.id))
                own = now.replace("lemma_now_", "lemma_late_", 1)
            else:
                value = edited(m, unit.value, end)
                lines.append((f"var type({target}) {own}; assign {own} = {value};", m.id))
            shown = f"{select(m)} ? {own} : {shown}"
        last = (f"assign {target} = {shown};", None)
        if unit.kind == "net":
            out.replace_lines(unit.start, unit.end, [(";", None), *lines, last])
            return
        alone = unit.first and self._tokens[unit.first - 1].text in (")", "else", ":")
        around = ("begin", "end") if alone else ("", "")
        out.replace_lines(unit.start, unit.end,
                          [(around[0], None), *lines, last, (around[1], None)])  # fmt: skip

    def _async(self, index: int) -> int | None:
        """The ``always`` of the block with an asynchronous reset that this token is under."""
        return next((a for a, last in self._blocks if a < index <= last), None)


class _Writer:
    """Collects edits of a text and writes them together. An edit starts a new line if it has an
    owner, so that a line belongs to one mutant."""

    def __init__(self, source: str):
        self._source = source
        self._edits: list[tuple[int, int, int, list[tuple[str, str | None]]]] = []

    def insert(self, at: int, text: str, owner: str | None, before: bool = False) -> None:
        self._edits.append((at, at, -1 if before else len(self._edits), [(text, owner)]))

    def replace(self, start: int, end: int, text: str) -> None:
        """A short edit that stays on its line."""
        self._edits.append((start, end, len(self._edits), [(text, "")]))

    def replace_lines(self, start: int, end: int, lines: list[tuple[str, str | None]]) -> None:
        self._edits.append((start, end, len(self._edits), lines))

    def done(self) -> tuple[str, dict[int, str]]:
        out: list[str] = []
        owners: dict[int, str] = {}
        line, position = 1, 0

        def write(text: str) -> None:
            nonlocal line
            out.append(text)
            line += text.count("\n")

        # Of edits at one place, what is only put in comes first, and then the longest.
        for start, end, _, lines in sorted(
            self._edits, key=lambda e: (e[0], e[0] != e[1], -e[1], e[2])
        ):
            if start < position:
                continue  # inside of a unit that was written as a whole
            write(self._source[position:start])
            position = end
            if len(lines) == 1 and lines[0][1] == "":
                write(lines[0][0])
                continue
            for text, owner in lines:
                write("\n")
                first = line
                write(text)
                if owner:
                    owners |= dict.fromkeys(range(first, line + 1), owner)
            write("\n")
        write(self._source[position:])
        return "".join(out), owners


def statement_end(tokens: list[Token], i: int) -> int | None:
    """The last token of the statement that starts at token ``i``, or None at the end of a file."""
    try:
        return _statement_end(tokens, i)
    except (IndexError, LexError):
        return None


def _statement_end(tokens: list[Token], i: int) -> int:
    text = tokens[i].text
    if text in ("unique", "unique0", "priority"):
        return _statement_end(tokens, i + 1)
    if text in ("begin", "fork") or text in _CASES:
        opens, closes = ("begin", "fork", *_CASES), ("end", "endcase", "join", "join_any",
                                                     "join_none")  # fmt: skip
        depth, k = 0, i
        while True:
            depth += (tokens[k].text in opens) - (tokens[k].text in closes)
            if depth == 0:
                named = tokens[k].text == "end" and tokens[k + 1].text == ":"
                return k + 2 if named else k
            k += 1
    if text == "if":
        end = _statement_end(tokens, match_forward(tokens, i + 1) + 1)
        follows = end + 1 < len(tokens) and tokens[end + 1].text == "else"
        return _statement_end(tokens, end + 2) if follows else end
    if text in ("for", "while", "repeat", "foreach"):
        return _statement_end(tokens, match_forward(tokens, i + 1) + 1)
    k = i
    while tokens[k].text != ";":
        k = match_forward(tokens, k) + 1 if tokens[k].text in OPENERS else k + 1
    return k


def _flat(tokens: list[Token], first: int, end: int) -> Iterable[Token]:
    """The tokens that are in no brackets."""
    depth = 0
    for token in tokens[first:end]:
        depth -= token.text in CLOSERS
        if depth == 0:
            yield token
        depth += token.text in OPENERS


def _renamed(text: str, table: dict[str, str]) -> str:
    if not table or not any(name in text for name in table):
        return text
    out, copied, tokens = [], 0, tokenize(text)
    for k, token in enumerate(tokens):
        if token.text in table and not (k and tokens[k - 1].text == "."):
            out += [text[copied : token.start], table[token.text]]
            copied = token.end
    return "".join([*out, text[copied:]])
