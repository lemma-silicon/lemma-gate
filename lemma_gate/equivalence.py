"""Decide which surviving mutants no checker of the ports could kill.

Each mutant that the assertions did not kill is compared with the design in a
miter: the same inputs drive both, and every output must be equal in every cycle.
Only an unbounded proof (abc pdr) counts as equivalent. A counterexample means that
the mutant can be seen at the ports. Anything else is undecided, and an undecided
mutant counts as a gap.

What such a proof rests on, all of it written into the attestation:

- the ``assume property`` statements of the SVA files and the reset in the first
  cycle, as the design itself sees them. The mutant adds no assumption, because an
  assumption that reads a changed output could hide the change.
- both circuits power up in the same state. That state is arbitrary: a register
  without a reset can hold any value. A register that exists in only one of the
  two circuits is free on its own.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import formal, ports
from .mutate import Mutant
from .tools import ToolError, read_slang, run, run_sby

KILLED, EQUIVALENT = "KILLED", "PROVEN_EQUIVALENT"
REAL, UNDECIDED = "SURVIVED_REAL", "EQUIV_UNDECIDED"
CLASSES = (KILLED, EQUIVALENT, REAL, UNDECIDED)
METHOD = "miter of all outputs, unbounded proof with abc pdr"
ASSUMPTIONS = [
    "the assume properties of the SVA files, on the design side only",
    "reset is active in the first cycle, if the config names a reset",
    "both circuits power up in the same, arbitrary state",
]
_VERDICTS = {"PASS": EQUIVALENT, "FAIL": REAL}
_FLIP_FLOPS = ("$_DFF_P_", "$_DFF_N_")


class Prover:
    """Compares mutants with the design of one workspace. Verdicts are kept.

    A verdict depends on the RTL and on the assumptions, not on the assertions, so it
    stays valid for the next proposal of an agent.
    """

    def __init__(self, workspace: formal.Workspace):
        self._workspace = workspace
        self._design: dict | None = None
        self._known: dict[str, str] = {}

    def classify(self, graded: dict, mutants: Iterable[Mutant], jobs: int) -> dict:
        """Add a class to every mutant of ``formal.grade``, and the counts and both rates."""
        by_id = {m.id: m for m in mutants}
        killed = [m["id"] for m in graded["mutants"] if m["outcome"] == "killed"]
        open_ = [m["id"] for m in graded["mutants"] if m["outcome"] != "killed"]
        controls = self._controls(by_id[killed[0]] if killed else None) if open_ else {}
        if all(c["found"] == c["expected"] for c in controls.values()):
            missing = [i for i in open_ if i not in self._known]
            with ThreadPoolExecutor(jobs) as pool:
                found = pool.map(lambda i: self._prove(f"miter_{i}", by_id[i]), missing)
                self._known |= dict(zip(missing, found, strict=True))
            verdicts = {i: _VERDICTS.get(self._known[i], UNDECIDED) for i in open_}
        else:  # A check that fails its own controls proves nothing.
            verdicts = dict.fromkeys(open_, UNDECIDED)
        rows = [{**m, "class": verdicts.get(m["id"], KILLED)} for m in graded["mutants"]]
        return {**summarize(rows), "equivalence_controls": controls, "mutants": rows}

    def _controls(self, killed: Mutant | None) -> dict[str, dict[str, str]]:
        """The design must equal itself, and a killed mutant must not equal the design."""
        cases = {"design_against_itself": (None, "PASS")}
        if killed:
            cases["killed_mutant"] = (killed, "FAIL")
        return {
            name: {"expected": expected, "found": self._prove(f"miter_{name}", mutant)}
            for name, (mutant, expected) in cases.items()
        }

    def _prove(self, job: str, mutant: Mutant | None) -> str:
        directory = self._workspace.path / "equivalence"
        directory.mkdir(exist_ok=True)
        try:
            if self._design is None:
                self._design = self._netlist("design", None)
            gate = self._netlist(job, mutant) if mutant else self._design
            pair = share_start_state(self._design, gate)
        except ToolError:
            return "ERROR"
        files = []
        for side, netlist in zip(("gold", "gate"), pair, strict=True):
            name = f"{job}_{side}.json"
            (directory / name).write_text(json.dumps(netlist), encoding="utf-8")
            files.append(f"{side}.json equivalence/{name}")
        sections = {
            "options": [
                "mode prove",
                f"timeout {self._workspace.config.mutation.equivalence_timeout}",
            ],
            "engines": ["abc pdr"],
            "script": [
                "read_json gold.json",
                "read_json gate.json",
                "miter -equiv -make_assert -flatten gold gate miter",
                "prep -top miter",
            ],
            "files": files,
        }
        self._workspace.write_sections(f"equivalence/{job}", sections)
        return run_sby(f"equivalence/{job}", self._workspace.path).status

    def _netlist(self, tag: str, mutant: Mutant | None) -> dict:
        """One flat circuit as Yosys JSON, with one-bit flip-flops and no assertions."""
        workspace, config = self._workspace, self._workspace.config
        if mutant:
            workspace.write_mutant(mutant)
        plain = dict(workspace.job_files(None))
        swapped = {
            name: f"../{path}"
            for name, path in workspace.job_files(mutant)
            if path != plain[name]
        }  # fmt: skip
        sources = [swapped.get(name, name) for name in workspace.job_sources(sva=mutant is None)]
        side = "gate" if mutant else "gold"
        output = Path("..") / "equivalence" / f"{tag}_netlist.json"
        words = [*read_slang(), "--top", config.top, *ports.arguments(config), *sources]
        steps = [
            " ".join(words),
            f"prep -flatten -top {config.top}",
            "async2sync",
            "chformal -lower",
            "chformal -assert -cover -live -fair -remove",
            # A clocked assumption is registered. The miter is not, so an input that
            # breaks an assumption would be seen one cycle too late.
            "chformal -assume -early",
            "memory_map",
            "dffunmap",
            "simplemap t:$dff",
            "opt_clean",
            f"rename {config.top} {side}",
            f"write_json {output}",
        ]
        code, text = run(
            ["yosys", "-q", "-p", "; ".join(steps)],
            workspace.path / "src",
            timeout=config.mutation.equivalence_timeout,
        )
        if code != 0:
            raise ToolError(f"no netlist for {tag}: {text.strip()[-300:]}")
        path = workspace.path / "src" / output
        netlist = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()
        return {"modules": {side: netlist["modules"][side]}}


def summarize(rows: list[dict]) -> dict:
    """The counts of each class and both kill rates."""
    counts = {name: sum(r["class"] == name for r in rows) for name in CLASSES}
    killed, total = counts[KILLED], len(rows)
    possible = total - counts[EQUIVALENT]
    return {
        "total": total,
        "killed": killed,
        "proven_equivalent": counts[EQUIVALENT],
        "survived_real": counts[REAL],
        "equiv_undecided": counts[UNDECIDED],
        "raw_kill_rate": rate(killed, total),
        "effective_kill_rate": rate(killed, possible),
    }


def rate(killed: int, total: int) -> float:
    return round(killed / total, 4) if total else 0.0


# ------------------------------------------------------------- Equal power-up state


def share_start_state(gold: dict, gate: dict) -> tuple[dict, dict]:
    """Give every register bit without an initial value a start value from an input.

    The miter connects inputs of the same name, so a register that both circuits have
    starts with the same arbitrary value in both. Registers are matched by the names
    that they have in the source. A bit without a partner gets an input of its own.
    """
    modules = [json.loads(json.dumps(next(iter(n["modules"].values())))) for n in (gold, gate)]
    registers = [_free_registers(m) for m in modules]
    partners = _match(*registers)
    left = {bit: f"lemma_start_{k}" for k, (bit, _) in enumerate(partners)}
    right = {bit: f"lemma_start_{k}" for k, (_, bit) in enumerate(partners)}
    for side, known in ((0, left), (1, right)):
        alone = [bit for bit in registers[side] if bit not in known]
        known |= {bit: f"lemma_start_{'ab'[side]}{k}" for k, bit in enumerate(alone)}
    every = sorted({*left.values(), *right.values()})
    for module, known in ((modules[0], left), (modules[1], right)):
        _start_from_inputs(module, known, every)
    return {"modules": {"gold": modules[0]}}, {"modules": {"gate": modules[1]}}


def _free_registers(module: dict) -> dict[int, set[tuple[str, int]]]:
    """{output bit: its source names} of each flip-flop without an initial value."""
    names: dict[int, set[tuple[str, int]]] = defaultdict(set)
    fixed: set[int] = set()
    for name, net in module["netnames"].items():
        start = str(net["attributes"].get("init", ""))
        for index, bit in enumerate(net["bits"]):
            if not isinstance(bit, int):
                continue
            if not net["hide_name"]:
                names[bit].add((name, index))
            if index < len(start) and start[-1 - index] in "01":
                fixed.add(bit)
    outputs = [
        c["connections"]["Q"][0] for c in module["cells"].values() if c["type"] in _FLIP_FLOPS
    ]
    return {bit: names[bit] for bit in outputs if isinstance(bit, int) and bit not in fixed}


def _match(
    gold: dict[int, set[tuple[str, int]]], gate: dict[int, set[tuple[str, int]]]
) -> list[tuple[int, int]]:
    """Pairs of register bits that share a source name with each other and no other bit."""
    owner = {name: bit for bit, names in gate.items() for name in names}
    wanted: dict[int, set[int]] = {
        bit: {owner[n] for n in names if n in owner} for bit, names in gold.items()
    }
    claims: dict[int, int] = defaultdict(int)
    for found in wanted.values():
        for bit in found:
            claims[bit] += 1
    return [
        (bit, next(iter(found)))
        for bit, found in wanted.items()
        if len(found) == 1 and claims[next(iter(found))] == 1
    ]


def _start_from_inputs(module: dict, known: dict[int, str], every: list[str]) -> None:
    """Put "first cycle ? start input : register" behind each register in ``known``."""
    used = [b for net in module["netnames"].values() for b in net["bits"] if isinstance(b, int)]
    for part in ("cells", "ports"):
        for item in module[part].values():
            groups = item["connections"].values() if part == "cells" else [item["bits"]]
            used += [b for bits in groups for b in bits if isinstance(b, int)]
    following = max(used, default=1) + 1

    def new_bit() -> int:
        nonlocal following
        following += 1
        return following - 1

    def net(name: str, bit: int, **attributes: str) -> None:
        module["netnames"][name] = {"hide_name": 0, "bits": [bit], "attributes": attributes}

    inputs = {}
    for name in every:
        inputs[name] = new_bit()
        module["ports"][name] = {"direction": "input", "bits": [inputs[name]]}
        net(name, inputs[name])

    first: dict[tuple[str, int], int] = {}
    for cell in list(module["cells"].values()):
        if cell["type"] not in _FLIP_FLOPS or cell["connections"]["Q"][0] not in known:
            continue
        visible = cell["connections"]["Q"][0]
        clock = (cell["type"], cell["connections"]["C"][0])
        if clock not in first:
            first[clock] = new_bit()
            net(f"lemma_first_{len(first)}", first[clock], init="1")
            module["cells"][f"lemma_first_ff_{len(first)}"] = _cell(
                cell["type"], C=clock[1], D="0", Q=first[clock]
            )
        stored = new_bit()
        net(f"lemma_stored_{stored}", stored)
        cell["connections"]["Q"] = [stored]
        module["cells"][f"lemma_start_mux_{stored}"] = _cell(
            "$_MUX_", A=stored, B=inputs[known[visible]], S=first[clock], Y=visible
        )


def _cell(kind: str, **connections: int | str) -> dict:
    return {
        "hide_name": 0,
        "type": kind,
        "parameters": {},
        "attributes": {},
        "port_directions": {p: "output" if p in "QY" else "input" for p in connections},
        "connections": {port: [bit] for port, bit in connections.items()},
    }
