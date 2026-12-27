"""Which signals are a lock, an access check or an alarm, read from the netlist and not from names.

A lock can be called ``channel_28``. What makes it one is what it does: once it is set it stays so
until reset, and while it is set another register cannot change. This module asks the flat netlist
such questions with numbering.py: fix a bit, and look what follows from that.

    lock        a register of up to 4 bits with a value that it keeps until reset, and that is not
                its reset value. With this value some other register keeps its own, whatever the
                inputs do. A lock that no port shows is found like any other.
                Every signal between the two that alone can hold the register is a part of the lock:
                a write enable, for example.                                  cwe_1262_lock_bypass
    check       a comparison of an input with a constant (an address, a command, a privilege) that
                decides whether a register can change, and the signals between the two.
                                                                              cwe_1280_access_guard
    alarm       a signal that alone can keep an alert or error output of the design quiet. The
                output is known by its name, since a port is a part of the interface.
                                                                              cwe_1280_access_guard
    reset       a signal that has the value of a reset input of the config, or its inverse. What a
                clocked block does under it is                                cwe_1271_reset_leak

The answers do not depend on the name of any signal inside of the design (tests/
test_channel28_invariance.py renames them all). Names of ports still count as they did, so this adds
faults and takes none away.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from . import multiclock, ports
from .classes import ACCESS_GUARD, LOCK_BYPASS
from .config import Config
from .faults import security_outputs
from .numbering import Bit, Numbering
from .tools import ToolError, read_slang, run

WIDEST_LOCK = 4  # bits. A lock in MuBi4 encoding has four.
MOST_GATES = 400  # signals between a lock and its registers that are tried one by one
ALARM_STAGES = 4  # registers between an alarm and its output
_COMPARES = ("$eq", "$ne", "$eqx", "$nex", "$lt", "$le", "$gt", "$ge")
_PLACE = re.compile(r"^(?:\./)*(?P<file>.+?):(?P<l1>\d+)\.(?P<c1>\d+)-(?P<l2>\d+)\.(?P<c2>\d+)$")

Tag = tuple[str, str]  # (security class, the value that switches the protection off)


@dataclass
class Traced:
    """What the netlist says about one file, see ``faults.Traced``."""

    signals: dict[tuple[str, str], Tag] = field(default_factory=dict)  # {(module, name): tag}
    resets: set[tuple[str, str]] = field(default_factory=set)
    # {(start, end) of an operator in the text: the class of what it computes, or ""}
    places: dict[tuple[int, int], str] = field(default_factory=dict)

    def signal(self, module: str, names: tuple[str, ...]) -> Tag | None:
        return self.signals.get((module, names[0])) if len(names) == 1 else None

    def is_reset(self, module: str, name: str) -> bool:
        return (module, name) in self.resets

    def logic(self, start: int, end: int) -> str:
        around = [p for p in self.places if p[0] <= start and end <= p[1]]
        return self.places[min(around, key=lambda p: p[1] - p[0])] if around else ""


def trace(
    config: Config, folder: Path, instances: dict[str, str]
) -> tuple[dict[str, Traced], dict]:
    """({name of a mutated file: what is known about it}, a summary for the record).

    ``instances`` are the module of each instance, see ``ast_mutate.instances``.
    ``folder`` holds the sources under their names. A design that does not elaborate, or that is
    not read by slang, has no answer, and the names are all that is left.
    """
    try:
        module, written = _netlists(config, folder)
    except ToolError as error:
        return {}, {"engine": "names only", "reason": str(error)[:200]}
    return _Search(config, module, written, instances).answer()


def _netlists(config: Config, folder: Path) -> tuple[dict, dict]:
    """The flat netlist, and the one before any optimization. Yosys moves an inverted reset into
    the registers, and then the signal that carried it is only in the second one."""
    if config.frontend != "slang":
        raise ToolError("the front end is sv2v")
    names = [config.name(p) for p in config.rtl]
    words = [*read_slang(), "--top", config.top, *ports.arguments(config), *names]
    targets = [folder.parent / name for name in ("dataflow.json", "dataflow_as_written.json")]
    steps = [" ".join(words), "design -save read", f"hierarchy -top {config.top}", "proc",
             "flatten", f"write_json ../{targets[1].name}", "design -load read",
             f"prep -flatten -top {config.top}",
             *(multiclock.netlist_steps() if config.multiclock else ["async2sync"]),
             "opt_clean", f"write_json ../{targets[0].name}"]  # fmt: skip
    code, said = run(["yosys", "-q", "-p", "; ".join(steps)], folder, config.formal.timeout)
    if code != 0:
        raise ToolError(f"no netlist for the data flow: {said.strip()[-200:]}")
    found = [json.loads(t.read_text(encoding="utf-8"))["modules"][config.top] for t in targets]
    for target in targets:
        target.unlink()
    return found[0], found[1]


@dataclass(frozen=True)
class _Register:
    name: str
    inputs: tuple[Bit, ...]
    outputs: tuple[int, ...]
    enable: Bit = "1"
    idle: str = "0"  # the value of ``enable`` with which it keeps its own


class _Search:
    def __init__(self, config: Config, module: dict, written: dict, instances: dict[str, str]):
        self._config, self._module, self._instances = config, module, instances
        self._written = written
        self._inactive: dict[int, str] = {}
        for reset in config.resets:
            bit = module["ports"][reset.signal]["bits"][0]
            self._inactive[bit] = "1" if reset.active == "low" else "0"
        self._numbers = Numbering(module, self._inactive)
        self._registers = [r for r in map(self._register, self._numbers.states) if r]
        self._after = self._reset_values()
        self._public = self._names()
        self._tags: dict[int, Tag] = {}
        self._why: dict[str, set[str]] = defaultdict(set)

    def answer(self) -> tuple[dict[str, Traced], dict]:
        self._locks()
        self._checks()
        self._alarms()
        found = self._by_source()
        summary = {"engine": "netlist", **{k: len(v) for k, v in sorted(self._why.items())}}
        return found, summary

    # --------------------------------------------------------------------- The registers

    def _register(self, name: str) -> _Register | None:
        cell = self._module["cells"][name]
        pins, given = cell["connections"], cell["parameters"]
        if "D" not in pins or cell["type"] not in ("$ff", "$dff", "$dffe", "$_FF_"):
            return None
        enable = pins["EN"][0] if "EN" in pins else "1"
        idle = "0" if int(str(given.get("EN_POLARITY", "1")), 2) else "1"
        return _Register(name, tuple(pins["D"]), tuple(pins["Q"]), enable, idle)

    def _reset_values(self) -> dict[int, str]:
        """{output of a register: its value while every reset is active}."""
        active = {b: "0" if v == "1" else "1" for b, v in self._inactive.items()}
        under = Numbering(self._module, active)
        found = {}
        for register in self._registers:
            for one, out in zip(register.inputs, register.outputs, strict=True):
                if (value := under.get(one)) in ("0", "1"):
                    found[out] = str(value)
        # After async2sync the reset stands behind the register, and what is stored is free.
        for cell in self._module["cells"].values():
            if cell["type"] == "$mux":
                pins = cell["connections"]
                for a, b, y in zip(pins["A"], pins["B"], pins["Y"], strict=True):
                    for stored in (a, b):
                        value = under.get(y) if isinstance(y, int) else None
                        if isinstance(stored, int) and value in ("0", "1"):
                            found.setdefault(stored, str(value))
        return found

    def _holds(self, register: _Register, changed: dict[int, Bit]) -> bool:
        """Does it keep its value in the next cycle, whatever is not fixed?"""
        get = self._numbers.get
        if get(register.enable, changed) == register.idle:
            return True
        return all(get(d, changed) == get(q, changed)
                   for d, q in zip(register.inputs, register.outputs, strict=True))  # fmt: skip

    def _held(self, changed: dict[int, Bit]) -> list[_Register]:
        """The registers that keep their value because of a change."""
        return [
            r for r in self._registers
            if not changed.keys().isdisjoint((*r.inputs, r.enable))
            and self._holds(r, changed) and not self._holds(r, {})
        ]  # fmt: skip

    # ------------------------------------------------------------------------- The searches

    def _locks(self) -> None:
        for lock in self._registers:
            size = len(lock.outputs)
            if size > WIDEST_LOCK:
                continue
            for number in range(2**size):
                value = [str(number >> k & 1) for k in range(size)]
                if value == [self._after.get(q) for q in lock.outputs]:
                    continue  # it never leaves this value, or it only starts with it
                changed = self._change(dict(zip(lock.outputs, value, strict=True)))
                idle = self._numbers.get(lock.enable, changed) == lock.idle
                if not idle and [self._numbers.get(d, changed) for d in lock.inputs] != value:
                    continue
                held = [r for r in self._held(changed) if r.name != lock.name]
                if not held:
                    continue
                self._why["locks"].add(lock.name)
                self._why["locked_registers"].update(r.name for r in held)
                if size == 1:
                    self._note(lock.outputs[0], LOCK_BYPASS, value[0])
                self._between(changed, held, LOCK_BYPASS)

    def _checks(self) -> None:
        inputs = {
            b for name, port in self._module["ports"].items() if port["direction"] == "input"
            for b in port["bits"] if isinstance(b, int) and b not in self._inactive
        }  # fmt: skip
        numbers = {self._numbers.get(b) for b in inputs}
        # A bus often keeps an address in a register before it looks at it.
        numbers |= {
            self._numbers.get(q)
            for r in self._registers
            for d, q in zip(r.inputs, r.outputs, strict=True)
            if self._latches(d, q, inputs)
        }
        for name, cell in self._module["cells"].items():
            if cell["type"] not in _COMPARES:
                continue
            a, b = ([self._numbers.get(x) for x in cell["connections"][p]] for p in "AB")
            sides = [s for s in (a, b) if all(x in ("0", "1") for x in s)]
            other = [s for s in (a, b) if len(s) > 1 and any(x in numbers for x in s)
                     and all(x in numbers or x in ("0", "1") for x in s)]  # fmt: skip
            if len(sides) != 1 or len(other) != 1:
                continue
            for value in ("0", "1"):
                changed = self._change({cell["connections"]["Y"][0]: value})
                if held := self._held(changed):
                    self._why["checks"].add(name)
                    self._why["checked_registers"].update(r.name for r in held)
                    self._note(cell["connections"]["Y"][0], ACCESS_GUARD, value)
                    self._between(changed, held, ACCESS_GUARD)

    def _latches(self, data: Bit, own: int, inputs: set[int]) -> bool:
        """Does a register only take over an input, or keep what it has?"""
        waiting, seen, taken = [data], set(), False
        while waiting:
            bit = waiting.pop()
            if not isinstance(bit, int) or bit in seen or bit == own:
                continue
            seen.add(bit)
            name = self._numbers.driver.get(bit)
            cell = self._module["cells"].get(name or "", {"type": ""})
            if bit in inputs:
                taken = True
            elif cell["type"] == "$mux":
                k = cell["connections"]["Y"].index(bit)
                waiting += [cell["connections"]["A"][k], cell["connections"]["B"][k]]
            else:
                return False
        return taken

    def _alarms(self) -> None:
        texts = [p.read_text(encoding="utf-8") for p in self._config.rtl]
        source = next((t for t in texts if self._config.top in ports.declared_modules(t)), "")
        source_of = dict(
            (q, d) for r in self._registers for d, q in zip(r.inputs, r.outputs, strict=True)
        )
        for name in security_outputs(source, self._config.top):
            bits = self._module["ports"].get(name, {}).get("bits", [])
            if len(bits) != 1 or not re.search(r"alert|alarm|err|esc|fatal|fault|intg|viol", name):
                continue
            target: Bit = bits[0]
            for _ in range(ALARM_STAGES):
                quiet = "1" if name.endswith(("_n", "_no")) else "0"
                self._why["alarms"].add(name)
                cone = self._cone(target)
                for bit in cone[:MOST_GATES]:
                    for value in ("0", "1"):
                        if self._numbers.get(target, self._change({bit: value})) == quiet:
                            # What silences the alarm is what an attacker wants.
                            self._note(bit, ACCESS_GUARD, "1" if value == "0" else "0")
                            break
                stored = [b for b in self._cone(target, True) if b in source_of]
                if len(stored) != 1:
                    break
                target = source_of[stored[0]]

    def _cone(self, target: Bit, ends: bool = False) -> list[int]:
        """The bits with a name that a bit depends on in this cycle, or the registers there."""
        waiting, seen, found = [target], {target}, []
        while waiting:
            bit = waiting.pop(0)
            if not isinstance(bit, int):
                continue
            if bit in (self._public if not ends else self._outputs):
                found.append(bit)
            for before in self._numbers._behind(bit, {}):
                if before not in seen:
                    seen.add(before)
                    waiting.append(before)
        return found

    @property
    def _outputs(self) -> set[int]:
        return {q for r in self._registers for q in r.outputs}

    def _change(self, fixed: dict[int, str]) -> dict[int, Bit]:
        self._numbers.forget()
        return self._numbers.change(fixed)

    def _between(self, changed: dict[int, Bit], held: list[_Register], kind: str) -> None:
        """The signals that got a constant value by this, and that alone hold a register too."""
        fixed = [(b, v) for b, v in changed.items() if v in ("0", "1") and b in self._drives]
        names = {r.name for r in held}
        for bit, value in fixed[:MOST_GATES]:
            if bit in self._tags:
                continue
            if any(r.name in names for r in self._held(self._change({bit: str(value)}))):
                self._note(bit, kind, str(value))

    @property
    def _drives(self) -> dict[int, str]:
        return self._numbers.driver

    def _note(self, bit: int, kind: str, holds: str) -> None:
        """``holds`` is the value with which the protection is on."""
        self._tags.setdefault(bit, (kind, "1'b0" if holds == "1" else "1'b1"))

    # -------------------------------------------------------------------- Back to the source

    def _names(self) -> set[int]:
        return {b for n in self._module["netnames"].values() if not n["hide_name"]
                and len(n["bits"]) == 1 for b in n["bits"] if isinstance(b, int)}  # fmt: skip

    def _by_source(self) -> dict[str, Traced]:
        texts = {self._config.name(p): _Text(p.read_text(encoding="utf-8"))
                 for p in self._config.mutated}  # fmt: skip
        found = {name: Traced() for name in texts}
        files = {m: name for name, text in texts.items() for m in ports.declared_modules(text.text)}
        get, tags = self._numbers.get, self._spread()
        for key in self._resets():
            if key[0] in files:
                found[files[key[0]]].resets.add(key)
        for name, net in self._module["netnames"].items():
            if net["hide_name"] or (key := self._declared(name)) is None:
                continue
            if (file := files.get(key[0])) is None:
                continue
            some = {tags.get(get(b)) for b in net["bits"] if isinstance(b, int)}
            if len(some) == 1 and (tag := some.pop()):
                found[file].signals.setdefault(key, tag)
        for cell in self._module["cells"].values():
            out = cell["connections"].get("Y")
            for part in str(cell["attributes"].get("src", "")).split("|") if out else []:
                if (at := _place(part)) and (text := texts.get(at[0])):
                    span = text.at(at[1], at[2]), text.at(at[3], at[4])
                    kinds = {tags[n][0] for b in out or () if (n := get(b)) in tags}
                    kind = LOCK_BYPASS if LOCK_BYPASS in kinds else next(iter(kinds), "")
                    places = found[at[0]].places
                    places[span] = places.get(span) or kind
        return found

    def _resets(self) -> set[tuple[str, str]]:
        """(module, name in it) of each signal that is a reset input or its inverse."""
        plain = Numbering(self._written)  # here a reset is a signal like any other
        inputs = [self._written["ports"][r.signal]["bits"][0] for r in self._config.resets]
        same = {plain.get(b) for b in inputs}
        same |= {plain._not(b) for b in same}
        return {
            key
            for name, net in self._written["netnames"].items()
            if not net["hide_name"]
            and len(net["bits"]) == 1
            and plain.get(net["bits"][0]) in same
            and (key := self._declared(name))
        }

    def _declared(self, name: str) -> tuple[str, str] | None:
        """(module, name in it) of a signal of the flat netlist."""
        path, _, leaf = name.rpartition(".")
        while path and path not in self._instances:
            path = path.rpartition(".")[0]
        return (self._instances[path], leaf) if path in self._instances else None

    def _spread(self) -> dict[Bit, Tag]:
        """{number: tag}. Two bits with one number are the same signal."""
        found: dict[Bit, Tag] = {}
        for bit, tag in self._tags.items():
            number = self._numbers.get(bit)
            if isinstance(number, int):
                found.setdefault(number, tag)
                inverse = self._numbers._inverted.get(number)
                if isinstance(inverse, int):
                    found.setdefault(inverse, (tag[0], "1'b0" if tag[1] == "1'b1" else "1'b1"))
        return found


def _place(source: str) -> tuple[str, int, int, int, int] | None:
    """(file, line, column, last line, last column) of the first place in a ``src``."""
    found = _PLACE.match(source.split("|")[0])
    if not found:
        return None
    return found["file"], int(found["l1"]), int(found["c1"]), int(found["l2"]), int(found["c2"])


class _Text:
    """The positions of lines and columns in a source."""

    def __init__(self, text: str):
        self.text = text
        self._lines = [0, *(m.end() for m in re.finditer("\n", text))]

    def at(self, line: int, column: int) -> int:
        return self._lines[min(line, len(self._lines)) - 1] + column - 1


def count(found: Iterable[Traced]) -> dict[str, int]:
    """How many signals have each class."""
    total: dict[str, int] = defaultdict(int)
    for one in found:
        for kind, _ in one.signals.values():
            total[kind] += 1
    return dict(sorted(total.items()))
