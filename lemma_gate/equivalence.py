"""Decide which surviving mutants no checker of the ports could kill.

Each mutant that the assertions did not kill is compared with the design in a
miter: the same inputs drive both, and every output must be equal in every cycle.
Only an unbounded proof counts as equivalent. A counterexample means that
the mutant can be seen at the ports. Anything else is undecided, and an undecided
mutant counts as a gap. Most counterexamples are short, so a bounded search comes first.

What such a proof rests on, all of it written into the attestation:

- the ``assume property`` statements of the SVA files and the reset in the first
  cycle, as the design itself sees them. The mutant adds no assumption, because an
  assumption that reads a changed output could hide the change.
- both circuits power up in the same state. That state is arbitrary: a register
  without a reset can hold any value. A register that exists in only one of the
  two circuits is free on its own.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import formal, merge, multiclock, ports
from .config import Config
from .history import without_generated_names
from .mutate import Mutant
from .tools import OutOfMemory, ToolError, run, run_sby
from .trace import keep_top_signals

KILLED, EQUIVALENT = "KILLED", "PROVEN_EQUIVALENT"
REAL, UNDECIDED = "SURVIVED_REAL", "EQUIV_UNDECIDED"
CLASSES = (KILLED, EQUIVALENT, REAL, UNDECIDED)
METHOD = "miter of all outputs, unbounded proof with {engine}"
STEP_METHOD = (
    "one induction step over matched registers with abc pdr, and if that does not show the two "
    "equal, a miter of {outputs}, unbounded proof with {{engine}}"
)
ASSUMPTIONS = [
    "the assume properties of the SVA files, on the design side only",
    "reset is active in the first cycle, if the config names a reset",
    "both circuits power up in the same, arbitrary state",
]


def assumptions(config: Config) -> list[str]:
    """What the comparison of two circuits rests on."""
    if not config.multiclock:
        return ASSUMPTIONS
    resets = "every reset is active until each clock has risen once"
    return [ASSUMPTIONS[0], *([resets] if config.resets else []), ASSUMPTIONS[2]]


_VERDICTS = {"PASS": EQUIVALENT, "FAIL": REAL}
# The bounded search that comes before the proof. What it does not find is left to the proof.
# SBY checks what ABC finds in a second model. If the two disagree, there is no result, and the
# next engine searches in the second model itself.
SEARCH_ENGINES, SEARCH_DEPTH, SEARCH_TIMEOUT = ("abc bmc3", "smtbmc bitwuzla"), 16, 20
# With cone_slicing. On a large design, most of the time goes into the netlists and the trace.
LARGE_SEARCH_TIMEOUT = 120
OUTPUTS = "-make_outputs "  # the trace of a miter then has the outputs of both sides
CONTROL_TRIES = 3  # killed mutants that may serve as the control, until one has a result
_STEP = "$_FF_"  # with several clocks: a register that takes its input in every step
_FLIP_FLOPS = ("$_DFF_P_", "$_DFF_N_", _STEP)


class Prover:
    """Compares mutants with the design of one workspace. Verdicts are kept.

    A verdict depends on the RTL and on the assumptions, not on the assertions, so it
    stays valid for the next proposal of an agent.
    """

    def __init__(self, workspace: formal.Workspace):
        self._workspace = workspace
        self._design: dict | None = None
        self._plain: tuple[merge.Circuit, dict] | None = None  # for the induction step
        self._lock = threading.Lock()
        self._known: dict[str, str] = {}
        self._gates: dict[str, dict] = {}  # {mutant id: netlist} while a mutant is compared
        (workspace.path / "equivalence").mkdir(exist_ok=True)

    @property
    def known(self) -> dict[str, str]:
        """{mutant id: PASS, FAIL or the reason why there is no result}."""
        return dict(self._known)

    def recall(self, known: dict[str, str]) -> None:
        """Take over the verdicts of an earlier session on the same mutants."""
        self._known |= known

    def classify(self, graded: dict, mutants: Iterable[Mutant], jobs: int) -> dict:
        """Add a class to every mutant of ``formal.grade``, and the counts and both rates."""
        by_id = {m.id: m for m in mutants}
        killed = [m["id"] for m in graded["mutants"] if m["outcome"] == "killed"]
        open_ = [m["id"] for m in graded["mutants"] if m["outcome"] != "killed"]
        controls = {}
        if open_ and self._workspace.config.mutation.cone_slicing:
            controls = self._controls_large([by_id[i] for i in killed[:CONTROL_TRIES]])
        elif open_:
            controls = self._controls(by_id[killed[0]] if killed else None)
        if all(c["found"] == c["expected"] for c in controls.values()):
            missing = [i for i in open_ if i not in self._known]
            with ThreadPoolExecutor(jobs) as pool:
                found = pool.map(lambda i: self._compare(by_id[i]), missing)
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

    def _controls_large(self, killed: list[Mutant]) -> dict[str, dict[str, str]]:
        """The same two questions, asked in the way in which a large design is compared.

        The design is read a second time and must equal itself by structure. A killed mutant
        must differ in the miter, and the induction step alone must not call it equal.
        """
        try:
            again = self._netlist("again", None, sva=False)
            found = "PASS" if self._equal_by_step("again", again, solve=False) else "FAIL"
        except OutOfMemory:
            raise
        except ToolError:
            found = "ERROR"
        controls = {"design_against_itself": {"expected": "PASS", "found": found}}
        for mutant in killed:
            found = self._compare_large(mutant)
            if found in _VERDICTS:
                break
        if killed:
            controls["killed_mutant"] = {"expected": "FAIL", "found": found}
            try:
                gate = self._netlist(f"gate_{mutant.id}", mutant)
                equal = self._equal_by_step(mutant.id, gate, solve=True)
                found = "PASS" if equal else "FAIL"
            except OutOfMemory:
                raise
            except ToolError:
                found = "ERROR"
            controls["killed_mutant_by_step"] = {"expected": "FAIL", "found": found}
        return controls

    def trace(self, mutant: Mutant) -> Path | None:
        """The VCD file of a counterexample, with the ports of both sides, or None."""
        found = self._trace_of(f"search_{mutant.id}")
        if found is None and self._known.get(mutant.id) == "FAIL":
            # Too deep for the search, or a resumed session that has the verdict only.
            if self._search(mutant) != "FAIL":
                self._prove(f"search_{mutant.id}", mutant, OUTPUTS)
            found = self._trace_of(f"search_{mutant.id}")
        return found

    def _trace_of(self, job: str) -> Path | None:
        directory = self._workspace.path / "equivalence" / job
        return next(iter(sorted(directory.glob("engine_*/trace*.vcd"))), None)

    def _compare(self, mutant: Mutant) -> str:
        if self._workspace.config.mutation.cone_slicing:
            return self._compare_large(mutant)
        if self._search(mutant) == "FAIL":
            return "FAIL"
        return self._prove(f"miter_{mutant.id}", mutant)

    def _compare_large(self, mutant: Mutant) -> str:
        """The same, with an induction step before the search. It is quick for most mutants, and
        for one that is equivalent the search cannot find anything."""
        try:
            gate = self._gates[mutant.id] = self._netlist(f"gate_{mutant.id}", mutant)
            if self._equal_by_step(mutant.id, gate, solve=True):
                return "PASS"
            if self._search(mutant) == "FAIL":
                return "FAIL"
            return self._prove(f"miter_{mutant.id}", mutant)
        except OutOfMemory:
            raise
        except ToolError:
            return "ERROR"
        finally:
            self._gates.pop(mutant.id, None)

    def _equal_by_step(self, name: str, netlist: dict, solve: bool) -> bool:
        """True if one induction step shows that a circuit equals the design, see merge.py.

        Without ``solve``, only what is equal by structure counts, and no solver runs.
        """
        settings = self._workspace.config.mutation
        with self._lock:
            if self._plain is None:
                plain = merge.Circuit(self._netlist("plain", None, sva=False))
                self._plain = plain, _registers(plain.module)
        gold, registers = self._plain
        gate = merge.Circuit(netlist)
        matched = _match(registers, _registers(gate.module))
        step = merge.Step(gold, gate, matched, settings.coi_targets)
        pairs = step.open_pairs()
        if not pairs or not solve:
            return not pairs
        name = f"equivalence/step_{name}"
        (self._workspace.path / f"{name}.json").write_text(
            json.dumps(step.question(pairs)), encoding="utf-8"
        )
        sections = {
            "options": ["mode prove", f"timeout {settings.equivalence_timeout}"],
            "engines": ["abc pdr"],
            "script": ["read_json miter.json", "prep -top miter"],
            "files": [f"miter.json {name}.json"],
        }
        self._workspace.write_sections(name, sections)
        status = run_sby(name, self._workspace.path).status
        self._workspace.drop_models(name)
        return status == "PASS"

    def _search(self, mutant: Mutant) -> str:
        config = self._workspace.config
        settings = config.mutation
        longest = LARGE_SEARCH_TIMEOUT if settings.cone_slicing else SEARCH_TIMEOUT
        limit = min(longest, settings.equivalence_timeout)
        depth = max(SEARCH_DEPTH, config.formal.depth) if config.multiclock else SEARCH_DEPTH
        options = ["mode bmc", f"depth {depth}", f"timeout {limit}"]
        status = "ERROR"
        if settings.cone_slicing and self._workspace.config.reset:
            # First without a second reset, which leaves far less to search. A counterexample
            # that is found in this way is one of the whole miter.
            status = self._search_replayed(mutant, options, SEARCH_ENGINES[0], True)
            if status == "FAIL":
                return status
        for engine in SEARCH_ENGINES:
            # The solver that rebuilds the trace of ABC is slow on a large design. The simulator
            # of Yosys replays it instead, and has to see the outputs differ as well.
            if settings.cone_slicing and engine.startswith("abc"):
                status = self._search_replayed(mutant, options, engine, False)
            else:
                status = self._run(f"search_{mutant.id}", mutant, options, engine, OUTPUTS)
            if status != "ERROR":
                break
        return status

    def _search_replayed(
        self, mutant: Mutant, options: list[str], engine: str, one_reset: bool
    ) -> str:
        job, extra = f"search_{mutant.id}", ["aigsmt none", "vcd_sim on"]
        status = self._run(job, mutant, [*options, *extra], engine, OUTPUTS, one_reset)
        return "ERROR" if status == "FAIL" and not self._replayed(job) else status

    def _replayed(self, job: str) -> bool:
        """Did the outputs differ in the simulator too? The trace is cut down to the ports."""
        engine = self._workspace.path / "equivalence" / job / "engine_0"
        log, vcd = engine / "trace.log", engine / "trace.vcd"
        if not (log.is_file() and vcd.is_file()):
            return False
        keep_top_signals(vcd)
        return "Failed assertion" in log.read_text(encoding="utf-8")

    def same(self, file: str, source: str) -> bool:
        """Is the design proven to be the same circuit with this file as it is written?"""
        name = "inline_" + hashlib.sha256(file.encode()).hexdigest()[:12]
        whole = Mutant(name, file, 1, 1, "", source, source, 0, len(source), "")
        return self._prove(f"same_{name}", whole) == "PASS"

    def _prove(self, job: str, mutant: Mutant | None, outputs: str = "") -> str:
        settings = self._workspace.config.mutation
        options = ["mode prove", f"timeout {settings.equivalence_timeout}"]
        return self._run(job, mutant, options, settings.equivalence_engine, outputs)

    def _run(
        self, job: str, mutant: Mutant | None, options: list[str], engine: str, outputs: str,
        one_reset: bool = False,
    ) -> str:  # fmt: skip
        directory = self._workspace.path / "equivalence"
        config = self._workspace.config
        settings = config.mutation
        try:
            with self._lock:
                if self._design is None:
                    self._design = self._netlist("design", None)
            gate = self._design
            if mutant:
                gate = self._gates.get(mutant.id) or self._netlist(job, mutant)
            pair = share_start_state(self._design, gate, settings.cone_slicing)
            if one_reset:
                for netlist in pair:
                    reset_once(netlist, config)
        except OutOfMemory:
            raise
        except ToolError:
            return "ERROR"
        files = []
        for side, netlist in zip(("gold", "gate"), pair, strict=True):
            name = f"{job}_{side}.json"
            (directory / name).write_text(json.dumps(netlist), encoding="utf-8")
            files.append(f"{side}.json equivalence/{name}")
        compared = [
            command
            for side in ("gold", "gate")
            for command in merge.only_outputs(side, settings.coi_targets)
        ]
        last = [f"miter -equiv -make_assert {outputs}-flatten gold gate miter", "prep -top miter"]
        if config.multiclock:
            around = f"{job}_around.v"
            (directory / around).write_text(multiclock.compared(pair[0], config), encoding="utf-8")
            files.append(f"around.v equivalence/{around}")
            last = [
                "miter -equiv -make_outputs -flatten gold gate miter",
                "read_verilog -formal around.v",
                f"prep -flatten -top {multiclock.COMPARED}",
            ]
        sections = {
            "options": [*options, *multiclock.options(config)],
            "engines": [engine],
            "script": ["read_json gold.json", "read_json gate.json", *compared, *last],
            "files": files,
        }
        self._workspace.write_sections(f"equivalence/{job}", sections)
        status = run_sby(f"equivalence/{job}", self._workspace.path).status
        if settings.cone_slicing:
            self._workspace.drop_models(f"equivalence/{job}")
        return status

    def _netlist(self, tag: str, mutant: Mutant | None, sva: bool | None = None) -> dict:
        """One flat circuit as Yosys JSON, with one-bit flip-flops and no assertions.

        The design has the assumptions of the SVA files, unless ``sva`` is false."""
        workspace, config = self._workspace, self._workspace.config
        if mutant:
            workspace.write_mutant(mutant)
        # The design has the assumptions that stand in the RTL. A mutant is read as it is written.
        inline = mutant is None
        plain = dict(workspace.job_files(None, inline=False))
        swapped = {
            name: f"../{path}"
            for name, path in workspace.job_files(mutant, inline)
            if path != plain[name]
        }  # fmt: skip
        sva = mutant is None if sva is None else sva
        sources = [swapped.get(name, name) for name in workspace.job_sources(sva)]
        side = "gate" if mutant else "gold"
        output = Path("..") / "equivalence" / f"{tag}_netlist.json"
        words = [*workspace.reader(circuit=not inline), *workspace.tops(sva)]
        words += [*ports.arguments(config), *sources]
        properties = "chformal -assert -cover -live -fair -remove"
        flat = [
            "async2sync",
            "chformal -lower",
            properties,
            # A clocked assumption is registered. The miter is not, so an input that
            # breaks an assumption would be seen one cycle too late.
            "chformal -assume -early",
            "memory_map",
            "dffunmap",
            "simplemap t:$dff",
        ]
        if config.multiclock:  # here the miter looks when a clock rises, as an assumption does
            flat = [*multiclock.netlist_steps(), properties]
        steps = [
            " ".join(words),
            f"prep -flatten -top {config.top}",
            *flat,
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
        return {"modules": {side: without_generated_names(netlist["modules"][side])}}


def summarize(rows: list[dict]) -> dict:
    """The counts of each class and both kill rates, also for each fault class if there are any."""
    summary = count(rows)
    if any("fault_class" in r for r in rows):
        names = sorted({r["fault_class"] for r in rows})
        summary["by_fault_class"] = {
            name: count([r for r in rows if r["fault_class"] == name]) for name in names
        }
    return summary


def count(rows: list[dict]) -> dict:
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


def share_start_state(gold: dict, gate: dict, behind_reset: bool = False) -> tuple[dict, dict]:
    """Give every register bit without an initial value a start value from an input.

    The miter connects inputs of the same name, so a register that both circuits have
    starts with the same arbitrary value in both. Registers are matched by the names
    that they have in the source. A bit without a partner gets an input of its own.

    With ``behind_reset``, a register that has its name only behind the multiplexer of a reset
    is matched too. This matters if a reset is not active in the first cycle.
    """
    modules = [json.loads(json.dumps(next(iter(n["modules"].values())))) for n in (gold, gate)]
    registers = [_free_registers(m) for m in modules]
    if behind_reset:
        registers = [_registers(m) for m in modules]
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


def _registers(module: dict) -> dict[int, set[tuple[str, int]]]:
    return merge.names_behind_reset(module, _free_registers(module))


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
    outputs = []
    for cell in module["cells"].values():
        if cell["type"] in _FLIP_FLOPS:
            state, following = cell["connections"]["Q"][0], cell["connections"]["D"][0]
            outputs.append(state)
            if cell["type"] == _STEP and isinstance(following, int):
                # It holds what a register was one step ago. The name of the register is on the
                # value that goes in.
                names[state] = names[state] | names[following]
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
        pins = {p: b[0] for p, b in cell["connections"].items() if p == "C"}
        clock = (cell["type"], pins.get("C", 0))
        if clock not in first:
            first[clock] = new_bit()
            net(f"lemma_first_{len(first)}", first[clock], init="1")
            module["cells"][f"lemma_first_ff_{len(first)}"] = _cell(
                cell["type"], **pins, D="0", Q=first[clock]
            )
        stored = new_bit()
        net(f"lemma_stored_{stored}", stored)
        cell["connections"]["Q"] = [stored]
        module["cells"][f"lemma_start_mux_{stored}"] = _cell(
            "$_MUX_", A=stored, B=inputs[known[visible]], S=first[clock], Y=visible
        )


def reset_once(netlist: dict, config: Config) -> None:
    """Let the logic see a reset that is active in the first cycle only.

    The input stays, and an assumption says that it has the same value. So a counterexample
    shows the right input, and it is one of the circuit without this change.
    """
    assert config.reset is not None
    module = next(iter(netlist["modules"].values()))
    port = module["ports"][config.reset.signal]["bits"][0]
    clock = module["ports"][config.clock]["bits"][0]
    bits = [b for net in module["netnames"].values() for b in net["bits"] if isinstance(b, int)]
    bits += [b for c in module["cells"].values() for w in c["connections"].values() for b in w
             if isinstance(b, int)]  # fmt: skip
    seen, equal = max(bits) + 1, max(bits) + 2
    for cell in module["cells"].values():
        for pin, word in cell["connections"].items():
            if cell["port_directions"][pin] == "input":
                cell["connections"][pin] = [seen if b == port else b for b in word]
    low = config.reset.active == "low"
    module["netnames"]["lemma_reset_once"] = {
        "hide_name": 0, "bits": [seen], "attributes": {"init": "0" if low else "1"},
    }  # fmt: skip
    module["cells"]["lemma_reset_once_ff"] = _cell(
        "$_DFF_P_", C=clock, D="1" if low else "0", Q=seen
    )
    module["cells"]["lemma_reset_same"] = _cell("$_XNOR_", A=port, B=seen, Y=equal)
    module["cells"]["lemma_reset_assume"] = _cell("$assume", A=equal, EN="1")


def _cell(kind: str, **connections: int | str) -> dict:
    return {
        "hide_name": 0,
        "type": kind,
        "parameters": {},
        "attributes": {},
        "port_directions": {p: "output" if p in "QY" else "input" for p in connections},
        "connections": {port: [bit] for port, bit in connections.items()},
    }
