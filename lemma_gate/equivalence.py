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
import re
import threading
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import engines, formal, liveness, merge, multiclock, ports
from .config import Config, ConfigError, Qualifier
from .history import without_generated_names
from .mutate import Mutant
from .tools import OutOfMemory, SbyResult, ToolError, leaf, run, run_sby
from .trace import keep_top_signals, read_trace
from .verdicts import (  # noqa: F401
    CLASSES,
    DESIGN,
    EFFORT,
    EQUIVALENT,
    ESCAPE,
    KILLED,
    KILLED_LATE,
    KILLS,
    MASKED,
    PROTOCOL,
    REAL,
    UNDECIDED,
    count,
    rate,
    summarize,
)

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
# With local_state: how many registers are followed alone, and for how many frames of PDR.
LOCAL_TRIES, LOCAL_FRAMES = 12, 10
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
                design = self._netlist("plain", None, sva=False)
                if settings.certified:
                    design = without_cells(design, _all_assumptions(design))
                plain = merge.Circuit(design)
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
            "engines": [
                engines.budgeted("abc pdr", self._workspace.config.effort)
                if settings.certified
                else "abc pdr"
            ],
            "script": ["read_json miter.json", "prep -top miter"],
            "files": [f"miter.json {name}.json"],
        }
        self._workspace.write_sections(name, sections)
        status = engines.run(name, self._workspace.path).status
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
        try:
            gold = self._gold()
            gate = gold
            if mutant:
                gate = self._gates.get(mutant.id) or self._netlist(job, mutant)
        except OutOfMemory:
            raise
        except ToolError:
            return "ERROR"
        large = self._workspace.config.mutation.cone_slicing
        pair = share_start_state(gold, gate, large)
        self._write_miter(job, pair, options, engine, outputs, one_reset)
        status = run_sby(f"equivalence/{job}", self._workspace.path).status
        if large:
            self._workspace.drop_models(f"equivalence/{job}")
        return status

    def _gold(self) -> dict:
        """The netlist of the design, with every assumption. It is made once."""
        with self._lock:
            if self._design is None:
                self._design = self._netlist("design", None)
        return self._design

    def _write_miter(
        self, job: str, pair: tuple[dict, dict], options: list[str], engine: str, outputs: str,
        one_reset: bool = False,
    ) -> None:  # fmt: skip
        """The job that compares two netlists whose registers start alike."""
        directory = self._workspace.path / "equivalence"
        config = self._workspace.config
        settings = config.mutation
        if one_reset:
            for netlist in pair:
                reset_once(netlist, config)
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

    def _netlist(self, tag: str, mutant: Mutant | None, sva: bool | None = None) -> dict:
        """One flat circuit as Yosys JSON, with one-bit flip-flops and no assertions.

        The design has the assumptions of the SVA files, unless ``sva`` is false."""
        return self._netlists(tag, mutant, sva)[0]

    def _netlists(
        self, tag: str, mutant: Mutant | None, sva: bool | None = None, simple: bool = False,
        texts: dict[str, str] | None = None,
    ) -> list[dict]:  # fmt: skip
        """With ``simple``, there is a second one that is simplified in full. ``a + 0`` is ``a``
        in it, and that holds only if no bit of ``a`` is x. ``texts`` are files that take the place
        of others, as a mutant does: {name: path from the folder ``src``}."""
        workspace, config = self._workspace, self._workspace.config
        if mutant:
            workspace.write_mutant(mutant)
        # The design has the assumptions that stand in the RTL. A mutant is read as it is written.
        inline = mutant is None and texts is None
        plain = dict(workspace.job_files(None, inline=False))
        swapped = {
            name: f"../{path}"
            for name, path in workspace.job_files(mutant, inline)
            if path != plain[name]
        } | (texts or {})  # fmt: skip
        sva = mutant is None if sva is None else sva
        sources = [swapped.get(name, name) for name in workspace.job_sources(sva)]
        side = "gate" if mutant or texts else "gold"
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
        # Both sides get the same clean-up, so that an edit which changes nothing leaves the same
        # netlist. An x stays an x, because each side could use it in another way.
        tidy = ["opt -noff -keepdc"] if config.mutation.certified else []
        more = output.with_name(f"{tag}_simple.json")
        steps = [
            " ".join(words),
            *workspace.prep_steps(flatten=True),
            *flat,
            *tidy,
            "opt_clean",
            f"rename {config.top} {side}",
            f"write_json {output}",
            *(["opt -noff", "opt_clean", f"write_json {more}"] if simple else []),
        ]
        code, text = run(
            ["yosys", "-q", "-p", "; ".join(steps)],
            workspace.path / "src",
            timeout=config.mutation.equivalence_timeout,
        )
        if code != 0:
            raise ToolError(f"no netlist for {tag}: {text.strip()[-300:]}")
        found = []
        for name in (output, more) if simple else (output,):
            path = workspace.path / "src" / name
            module = json.loads(path.read_text(encoding="utf-8"))["modules"][side]
            path.unlink()
            found.append({"modules": {side: without_generated_names(module)}})
        return found


# ------------------------------------------------------------------ The method "certified"

CERTIFIED_METHOD = (
    "structural comparison and one induction step on the netlists after opt and opt_clean, then a "
    "miter of {outputs}, first without any assume property and then with those of the suite; "
    "every proof is unbounded"
)
LOCAL_METHOD = (
    "; where the step fails, the registers that can differ are followed over all cycles, with "
    "every other register as a free input"
)
CERTIFIED_ASSUMPTIONS = [
    "reset is active in the first cycle, if the config names a reset",
    "both circuits power up in the same, arbitrary state",
    "PROVEN_EQUIVALENT_DESIGN uses no assume property of a user, and only this class leaves the "
    "denominator of the certified kill rate",
    "ASSUMPTION_MASKED also uses the assume properties, on the design side only, and names those "
    "that hide the fault",
]
_SETTLED, _BUDGET = ("PASS", "FAIL"), "UNKNOWN"
_ENVIRONMENT = f"u_{formal.RESET_ENVIRONMENT}."


def prover(workspace: formal.Workspace) -> Prover:
    """The one that belongs to ``mutation.method``."""
    return (Certifier if workspace.config.mutation.certified else Prover)(workspace)


class Certifier(Prover):
    """Settles each mutant that stage 1 left, in the order from cheap to expensive.

    1. Is the netlist the same, or equal by one induction step? Then it is equivalent.
    2. Does an output differ if the environment may do anything? If not, it is equivalent. Else
       there is a witness, and its inputs are replayed against the assertions (stage 2).
    3. Does an output differ while the assume properties hold? If not, they mask the fault, and
       taking them away one by one shows which of them do.
    4. Do the assertions hold on the mutant at every depth (stage 3)? Then it is a certified escape.

    What 1 to 3 find depends on the RTL and on the assume properties, and not on the assertions.
    So it is kept for the next proposal of an agent.
    """

    def __init__(self, workspace: formal.Workspace):
        super().__init__(workspace)
        self._shown: dict[str, tuple[list[dict[str, str]], bool]] = {}  # see ``show``

    def classify(self, graded: dict, mutants: Iterable[Mutant], jobs: int) -> dict:
        by_id = {m.id: m for m in mutants}
        killed = [r["id"] for r in graded["mutants"] if r["outcome"] == "killed"]
        controls = {}
        if len(killed) < len(graded["mutants"]):
            controls = self._controls_certified([by_id[i] for i in killed[:CONTROL_TRIES]])
        wrong = [c["found"] for c in controls.values() if c["found"] != c["expected"]]

        def settle(row: dict) -> dict:
            if row["outcome"] == "killed":
                return {"class": KILLED, **row}
            if wrong:  # a check that fails its own controls proves nothing
                limits = {"TIMEOUT": "time_limit", "UNKNOWN": None}
                stopped = next(filter(None, (limits.get(w, "tool_error") for w in wrong)), None)
                row = {**row, "class": UNDECIDED, "outcome": "unresolved"}
                return {**row, "stopped_by": stopped} if stopped else row
            return self.settle(by_id[row["id"]], row)

        with ThreadPoolExecutor(jobs) as pool:
            rows = list(pool.map(settle, graded["mutants"]))
        return {**summarize(rows, True), "equivalence_controls": controls, "mutants": rows}

    def _controls_certified(self, killed: list[Mutant]) -> dict[str, dict[str, str]]:
        """The design must equal itself, and a fault that an assertion sees must not equal it.

        An assertion may read an internal signal, so a killed mutant can have the outputs of the
        design. One of a few that differs is enough.
        """
        steps = not self._workspace.config.multiclock
        again = "FAIL"
        if steps:
            netlist = self._netlist("again", None, sva=False)
            plain = without_cells(netlist, _all_assumptions(netlist))
            again = "PASS" if self._equal_by_step("again", plain, solve=False) else "FAIL"
        if again != "PASS":
            again = self._ask("control_design", None, self._user_cells())[0]
        found = {"design_against_itself": {"expected": "PASS", "found": again}}
        tried, by_step = "PASS", ""
        for mutant in killed:
            tried = self._ask(
                f"control_{mutant.id}", mutant, self._user_cells(), limited=False
            )[0]  # fmt: skip
            by_step = self._trivially_equal(mutant) if tried == "FAIL" else ""
            self._gates.pop(mutant.id, None)
            if tried == "FAIL":
                break
        if killed:
            found["killed_mutant"] = {"expected": "FAIL", "found": tried}
        if killed and steps:
            answer = "PASS" if by_step else "FAIL"
            found["killed_mutant_by_step"] = {"expected": "FAIL", "found": answer}
        return found

    def settle(self, mutant: Mutant, row: dict) -> dict:
        """The class of one mutant that stage 1 left."""
        try:
            return self._settle(mutant, row)
        finally:
            self._gates.pop(mutant.id, None)

    def learn(self, mutant: str, **facts: object) -> None:
        """What another check found out about a mutant. What is known already stays."""
        known = self._known.setdefault(mutant, {})
        known |= {k: v for k, v in facts.items() if k not in known}

    def show(self, mutant: str, inputs: list[dict[str, str]], free: bool) -> None:
        """Inputs on which an output differs in the last cycle. The simulation found them. ``free``:
        they may break an assume property."""
        self._shown[mutant] = (inputs, free)

    def differs(self, mutant: Mutant) -> str:
        """FAIL if a miter finds a difference to the design, PASS if there is none at any depth."""
        try:
            return self._ask(f"witness_{mutant.id}", mutant, self._user_cells())[0]
        finally:
            self._gates.pop(mutant.id, None)

    def witness(self, mutant: Mutant) -> Path | None:
        """Settle whether an output differs from the design, and return the trace that shows it."""
        facts = self._known.setdefault(mutant.id, {})
        try:
            if "design" not in facts:
                facts |= self._design_facts(mutant)
            if facts["design"] == "FAIL" and "assumed" not in facts:
                facts |= self._assumed_facts(mutant)
        finally:
            self._gates.pop(mutant.id, None)
        return self.trace(mutant) if facts.get("assumed") == "FAIL" else None

    def is_hidden(self, mutant: Mutant) -> bool:
        """Is it known that no output differs for this suite?"""
        facts = self._known.get(mutant.id, {})
        return "PASS" in (facts.get("design"), facts.get("assumed"))

    # ------------------------------------------------------------------- One mutant

    def _other_clocks(self) -> frozenset[str]:
        """Each input that clocks a register. Without ``multiclock``, all of them tick together in
        the formal model, so a replay must not give one of them a value of its own."""
        if self._workspace.config.multiclock:
            return frozenset()
        module = _module(self._gold())
        clocks = {b for c in module["cells"].values() for b in c["connections"].get("C", ())}
        return frozenset(
            name for name, port in module["ports"].items()
            if port["direction"] == "input" and clocks.intersection(port["bits"])
        )  # fmt: skip

    def _settle(self, mutant: Mutant, row: dict) -> dict:
        """The row with its class, and with what the class rests on."""
        workspace, effort = self._workspace, self._workspace.config.effort
        facts = self._known.setdefault(mutant.id, {})
        if "design" not in facts:
            facts |= self._design_facts(mutant)
        shown = {k: facts[k] for k in ("design", "by", "witness_length")}
        if facts["design"] == "PASS":
            return self._close(row, DESIGN, {**shown, "assumed": None}, facts)

        # Stage 2. A shorter kill does not exist if stage 1 has ended, so go on from there.
        done = workspace.config.formal.depth if row["outcome"] == "survived" else 0
        search = _Search(workspace, mutant, done, self._other_clocks())
        if facts["witness_length"]:
            search.along(self._trace_of(f"design_{mutant.id}"), facts["witness_length"],
                         effort.witness_margin)  # fmt: skip
        if mutant.id in self._shown:
            search.follow(*self._shown[mutant.id], effort.witness_margin, self._other_clocks())
        if search.killed_by:
            return self._late(row, search, 2, {**shown, "assumed": None})

        if facts["design"] == "FAIL" and "assumed" not in facts:
            facts |= self._assumed_facts(mutant)
        assumed = facts.get("assumed")
        shown["assumed"] = assumed
        if assumed == "PASS":
            return self._close({**row, "masked_by": facts["masked_by"],
                                "masked_jointly": facts["masked_jointly"]},
                               MASKED, shown, facts)  # fmt: skip
        if facts.get("assumed_length"):
            search.along(self._trace_of(f"assumed_{mutant.id}"), facts["assumed_length"],
                         effort.witness_margin)  # fmt: skip
        if search.killed_by:
            return self._late(row, search, 2, shown)

        # Stage 3.
        proof = "PASS"  # no assertion sees anything if there is none
        if workspace.graded_assertions:
            answer = formal.prove_mutant(workspace, mutant)
            proof = answer.status
            if proof == "ERROR" and answer.result and answer.result.message:
                row = {**row, "error": answer.result.message[:300]}
            if proof == "FAIL":
                search.confirm(answer)
                if search.killed_by:
                    return self._late(row, search, 3, shown)
                proof = "ERROR"  # the assertion that fails is none of the suite
        if proof == "PASS" and workspace.live:
            proof, name, lasso = liveness.on_mutant(workspace, mutant)
            if proof == "FAIL" and lasso:
                search.waits(name, lasso)
                return {**self._late(row, search, 3, shown), "lasso": lasso.record()}
            proof = "ERROR" if proof == "FAIL" else proof  # a verdict without its trace is none
        row = {**row, "proof": proof, "engine_status": proof}
        if facts["design"] == "FAIL" and workspace.config.output_qualifiers:
            if "protocol" not in facts:
                facts |= self._protocol_facts(mutant)
            shown["protocol"] = facts["protocol"]
            if facts["protocol"] == "PASS":
                row["excused_by"] = facts["excused_by"]
                return self._close(row, PROTOCOL, shown, facts)
        if facts.get("by") == "simulation" and not facts.get(
            "assumed_length"
        ):  # a trace that is as short as possible is worth more
            answer, length = self._ask(f"assumed_{mutant.id}", mutant, frozenset())
            if answer == "FAIL":
                facts["witness_length"] = facts["assumed_length"] = length
                shown["witness_length"] = length
        if proof != "PASS":
            return self._close(row, EFFORT, shown, facts)
        return self._close(row, ESCAPE if facts["design"] == "FAIL" else UNDECIDED, shown, facts)

    def _close(self, row: dict, kind: str, shown: dict, facts: dict) -> dict:
        """A mutant that no assertion was seen to kill. A clock that stopped a check which the
        class rests on is named, because such a class is none."""
        ended = row.get("proof", "PASS") == "PASS"
        row = {**row, "class": kind, "equivalence": shown,
               "outcome": "survived" if ended else "unresolved"}  # fmt: skip
        if kind in (DESIGN, MASKED):  # then it does not matter how stage 1 ended
            row["engine_status"] = "PASS"
        if kind == DESIGN:
            return row
        rests = [facts["design"], facts.get("assumed"), facts.get("protocol"), row.get("proof"),
                 *facts.get("ablation", [])]  # fmt: skip
        for status, limit in (("TIMEOUT", "time_limit"), ("ERROR", "tool_error")):
            if status in rests:
                return {**row, "stopped_by": limit, "outcome": "unresolved"}
        return row

    def _late(self, row: dict, search: _Search, stage: int, shown: dict) -> dict:
        """A kill. It is early only if the clock had stopped stage 1 before it came so far."""
        late = search.kill_depth > self._workspace.config.formal.depth
        return {
            **row, "class": KILLED_LATE if late else KILLED, "outcome": "killed",
            "engine_status": "FAIL", "killed_by": search.killed_by, "stage": stage,
            "kill_depth": search.kill_depth, "equivalence": shown,
            **({} if search.least else {"kill_depth_is_least": False}),
        }  # fmt: skip

    # ------------------------------------------------------------ What the facts rest on

    def _design_facts(self, mutant: Mutant) -> dict:
        """Is the mutant equal to the design if the environment may do anything?"""
        try:
            by = self._trivially_equal(mutant)
        except OutOfMemory:
            raise
        except ToolError:
            by = ""
        if by:
            return {"design": "PASS", "by": by, "witness_length": None}
        status, length = self._ask(f"design_{mutant.id}", mutant, self._user_cells())
        return {"design": status, "by": "miter", "witness_length": length}

    def _trivially_equal(self, mutant: Mutant) -> str:
        """ "structure" if the logic behind the edit is the same after the clean-up of Yosys,
        "induction_step" if one step shows it, or "". It costs no proof over all cycles."""
        if self._workspace.config.multiclock:
            return ""  # merge.py knows registers of one clock only
        gate = self._gate(mutant)
        if self._equal_by_step(mutant.id, gate, solve=False) or self._equal_if_simple(mutant):
            return "structure"
        if self._equal_by_step(mutant.id, gate, solve=True):
            return "induction_step"
        if self._workspace.config.mutation.local_state and self._equal_by_state(mutant.id, gate):
            return "local_state"
        return ""

    def _equal_by_state(self, name: str, netlist: dict) -> bool:
        """True if following a few registers over time shows that a circuit equals the design.

        The induction step has failed. So ask it again for each register: which ones can get another
        next value? These are followed over all cycles, see ``merge.Step.over_time``. If that is no
        proof, they are tried one by one, because a register often differs only as long as another
        one is not followed. "No" is never an answer, it only leaves the mutant to the full miter.
        """
        config = self._workspace.config
        assert self._plain
        gold, registers = self._plain
        gate = merge.Circuit(netlist)
        matched, targets = _match(registers, _registers(gate.module)), config.mutation.coi_targets
        reset = (config.reset.signal, config.reset.active == "high") if config.reset else None

        def ask(tag: str, kept: Iterable[int], engine: str) -> tuple[str, list[list[int]]]:
            step = merge.Step(gold, gate, matched, targets, kept)
            words = step.open_words()
            job = f"equivalence/state_{name}_{tag}"
            (self._workspace.path / f"{job}.json").write_text(
                json.dumps(step.over_time(words, reset)), encoding="utf-8"
            )
            sections = {
                "options": ["mode prove", f"timeout {config.mutation.equivalence_timeout}",
                            "aigsmt none", "vcd off"],
                "engines": [engine],
                "script": ["read_json miter.json", "prep -top miter"],
                "files": [f"miter.json {job}.json"],
            }  # fmt: skip
            self._workspace.write_sections(job, sections)
            status = engines.run(job, self._workspace.path).status
            differ = _asserted(self._workspace.path / job) if status == "FAIL" else []
            self._workspace.drop_models(job)
            bits = [words[k][0] for k in differ if words[k][0]]
            return status, [b for b in bits if step.can_keep(b)]

        conflicts = config.effort.pdr_conflicts
        found, differ = ask("each", (), f"abc --keep-going pdr -C {conflicts}")
        if found == "PASS" or not differ:
            return found == "PASS"
        together = sorted(bit for bits in differ for bit in bits)
        alone = sorted(differ, key=lambda bits: (len(bits), bits))[:LOCAL_TRIES]
        tries = [together, *(alone if len(differ) > 1 else [])]
        engine = f"abc pdr -l -F {LOCAL_FRAMES} -C {conflicts}"
        return any(ask(str(k), kept, engine)[0] == "PASS" for k, kept in enumerate(tries))

    def _equal_if_simple(self, mutant: Mutant) -> bool:
        """The same for the netlists that Yosys simplified in full. A circuit in which an x can
        arise is left out, because there this step can change what a circuit does."""
        with self._lock:
            if self._simple is None:
                design = self._netlists("simple", None, sva=False, simple=True)[1]
                self._simple = without_cells(design, _all_assumptions(design))
        gate = self._gate(mutant, simple=True)
        if can_be_x(_module(self._simple)) or can_be_x(_module(gate)):
            return False
        gold, other = merge.Circuit(self._simple), merge.Circuit(gate)
        matched = _match(_registers(gold.module), _registers(other.module))
        targets = self._workspace.config.mutation.coi_targets
        return not merge.Step(gold, other, matched, targets).open_pairs()

    _simple: dict | None = None

    def text_is_design(self, tag: str, texts: dict[str, str]) -> str:
        """How the design with these files in it is shown to be the same circuit, or ""."""
        both = self._netlists(tag, None, False, not self._workspace.config.multiclock, texts)
        stand_in = Mutant(tag, "", 0, 0, "", "", "", 0, 0, "")
        self._gates[tag] = [without_cells(n, _all_assumptions(n)) for n in both]
        try:
            if by := self._trivially_equal(stand_in):
                return by
            job = f"design_{tag}"
            same = self._ask(job, stand_in, self._user_cells(), limited=False)[0] == "PASS"
            return "miter" if same else ""
        finally:
            self._gates.pop(tag, None)

    def _assumed_facts(self, mutant: Mutant) -> dict:
        """Is it equal while the assume properties hold, and which of them make it so?"""
        groups = self._assumptions()
        if not groups:
            return {"assumed": "FAIL", "assumed_length": None}
        status, length = self._ask(f"assumed_{mutant.id}", mutant, frozenset())
        found = {"assumed": status, "assumed_length": length}
        if status != "PASS":
            return found
        alone, seen = [], []
        for number, (pointer, cells) in enumerate(groups):
            answer, _ = self._ask(f"without_{mutant.id}_{number}", mutant, cells)
            seen.append(answer)
            if answer == "FAIL":
                alone.append(pointer)
        joint = not alone
        if joint:
            alone, more = self._least_mask(mutant, groups)
            seen += more
        return {**found, "masked_by": alone, "masked_jointly": joint, "ablation": seen}

    def _least_mask(self, mutant: Mutant, groups: list) -> tuple[list[dict], list[str]]:
        """No single assumption hides the fault, so another one takes over. Take them away for
        good, one after the other, as long as the fault stays hidden. All that is left is needed."""
        gone: frozenset[str] = frozenset()
        kept, seen = [], []
        for number, (pointer, cells) in enumerate(groups):
            answer, _ = self._ask(f"joint_{mutant.id}_{number}", mutant, gone | cells)
            seen.append(answer)
            if answer == "PASS":
                gone |= cells
            else:
                kept.append(pointer)
        return kept, seen

    def _protocol_facts(self, mutant: Mutant) -> dict:
        """Is it equal where the declared qualifiers say that the outputs mean something?"""
        rules = self._workspace.config.output_qualifiers
        status, _ = self._ask(f"protocol_{mutant.id}", mutant, frozenset(), rules)
        found: dict = {"protocol": status}
        if status != "PASS":
            return found
        needed, seen = [], []
        for number, rule in enumerate(rules):
            others = tuple(r for r in rules if r is not rule)
            answer, _ = self._ask(f"rule_{mutant.id}_{number}", mutant, frozenset(), others)
            seen.append(answer)
            if answer == "FAIL":
                needed.append(rule)
        config = self._workspace.config
        found["excused_by"] = [
            {"output": r.output, "qualifier": r.when, "file": config.name(config.path),
             "line": r.line, "rule_id": "output_qualifiers", "ast_kind": "YamlMapping"}
            for r in needed or rules
        ]  # fmt: skip
        return {**found, "ablation": seen}

    # ---------------------------------------------------------------------- One question

    def _gate(self, mutant: Mutant, simple: bool = False) -> dict:
        """The netlist of a mutant without any assumption, kept while the mutant is settled."""
        if mutant.id not in self._gates:
            both = self._netlists(
                f"gate_{mutant.id}", mutant, simple=not self._workspace.config.multiclock
            )
            self._gates[mutant.id] = [without_cells(n, _all_assumptions(n)) for n in both]
        return self._gates[mutant.id][simple]

    def _assumptions(self) -> list[tuple[dict, frozenset[str]]]:
        """(source pointer, cells) of each assume property that a user wrote, in source order."""
        groups: dict[tuple[str, int, str], set[str]] = defaultdict(set)
        for name, cell in _module(self._gold())["cells"].items():
            if cell["type"] == "$assume" and not name.startswith(_ENVIRONMENT):
                source = str(cell["attributes"].get("src", "")).split("|")[0]
                file, _, place = source.removeprefix("../inline/").rpartition(":")
                line = int(place.split(".")[0]) if place[:1].isdigit() else 0
                groups[file, line, leaf(name)].add(name)
        return [
            ({"name": name, "file": file, "line": line, "ast_kind": "ConcurrentAssertion",
              "rule_id": "assume"}, frozenset(cells))
            for (file, line, name), cells in sorted(groups.items())
        ]  # fmt: skip

    def _user_cells(self) -> frozenset[str]:
        return frozenset().union(*(cells for _, cells in self._assumptions()))

    def _ask(self, job: str, *question, **more) -> tuple[str, int | None]:
        """``_answer``, without the netlists that it leaves behind on a large design."""
        try:
            return self._answer(job, *question, **more)
        finally:
            self._workspace.drop_answered(f"equivalence/{job}")

    def _answer(
        self, job: str, mutant: Mutant | None, without: frozenset[str],
        rules: tuple[Qualifier, ...] = (), limited: bool = True,
    ) -> tuple[str, int | None]:  # fmt: skip
        """(status, length of the shortest witness) of one miter. ``without`` are the assumptions
        of the design that are left out. A search comes first, since most witnesses are short.
        Its depth is fixed, so a control searches it without the budget (``limited``)."""
        config, path = self._workspace.config, self._workspace.path
        try:
            gold = without_cells(self._gold(), without)
            gate = self._gate(mutant) if mutant else without_cells(gold, _all_assumptions(gold))
            if rules:
                gold, gate = (qualified(n, rules, self._fields()) for n in (gold, gate))
        except OutOfMemory:
            raise
        except ToolError:
            return "ERROR", None
        pair = share_start_state(gold, gate, True)
        limit = f"timeout {config.mutation.equivalence_timeout}"

        def search(depth: int, budget: str) -> int | None:
            for engine in (f"abc bmc3{budget}", "smtbmc bitwuzla"):
                options = ["mode bmc", f"depth {depth}", limit]
                self._write_miter(job, _copy(pair), options, engine, OUTPUTS)
                result = run_sby(f"equivalence/{job}", path)
                # A search that finds nothing says nothing, also if ABC used up its budget.
                if result.status != "ERROR":
                    break
            return self._length(job) if result.status == "FAIL" else None

        def write(own: str, engine: str, depth: int) -> None:
            options = ["mode prove", limit, *([f"depth {depth}"] if depth else [])]
            name = own.removeprefix("equivalence/")
            self._write_miter(name, _copy(pair), options, engine, OUTPUTS)

        depth = max(SEARCH_DEPTH, config.formal.depth) if config.multiclock else SEARCH_DEPTH
        budget = f" -C {config.effort.search_conflicts}" if limited else ""
        if mutant and (length := search(depth, budget)):
            return "FAIL", length
        answer = engines.prove(
            f"equivalence/{job}", path, config.effort, write, config.mutation.equivalence_engine
        )
        if answer.status != "FAIL":
            return answer.status, None
        # Another engine may find a longer witness first, so the shortest one is looked for. It is
        # no longer than this one, so the search ends without a budget.
        length = self._length(answer.job.removeprefix("equivalence/"))
        return "FAIL", (search(length, "") or length) if length else None

    def _length(self, job: str) -> int | None:
        """The cycles of a witness up to the first difference between the two sides."""
        path = self._trace_of(job)
        if path is None:
            return None
        trace = read_trace(path)
        sides = [
            {n.removeprefix(p): c for n, c in trace.top_signals().items() if n.startswith(p)}
            for p in ("gold_", "gate_")
        ]
        for cycle, row in enumerate(trace.rows):
            gold, gate = ({n: trace.value(row, c) for n, c in side.items()} for side in sides)
            if any(gold[n] != gate[n] for n in gold.keys() & gate.keys()):
                return cycle + 1
        return None

    def _fields(self) -> dict[str, tuple[str, int, int]]:
        """{name of a port or of a field: (port, lowest bit, width)}."""
        if self._layout is None:
            self._layout = witness_fields(self._workspace)
        return self._layout

    _layout: dict[str, tuple[str, int, int]] | None = None

    def trace(self, mutant: Mutant) -> Path | None:
        """A witness that keeps the assume properties, if there is one."""
        facts = self._known.get(mutant.id, {})
        for name, length in (("assumed", "assumed_length"), ("design", "witness_length")):
            if facts.get(name) != "FAIL" or not facts.get(length):
                continue
            job = f"{name}_{mutant.id}"
            if self._trace_of(job) is None:  # a resumed session has the facts only
                self._ask(job, mutant, frozenset() if name == "assumed" else self._user_cells())
                self._gates.pop(mutant.id, None)
            return self._trace_of(job)
        return None


class _Search:
    """How deep the assertions were searched on one mutant, and what was found."""

    def __init__(
        self, workspace: formal.Workspace, mutant: Mutant, done: int, clocks: frozenset[str]
    ):
        self._workspace, self._mutant, self._done = workspace, mutant, done
        self._clocks = clocks
        self.killed_by: list[str] = []
        self.kill_depth, self.least = 0, True

    def along(self, trace: Path | None, length: int, margin: int) -> None:
        """Stage 2: replay a witness, then search a little further than its first difference."""
        workspace, depth = self._workspace, length + margin
        if depth <= self._done or not workspace.graded_assertions:
            return  # stage 1 has seen every trace of this length
        if trace and not workspace.config.multiclock:
            # The inputs of the last cycle stay free. The solver often picks a reset there, which
            # an output does not mind and which switches the assertions off.
            inputs = trace_inputs(trace, workspace.config.clock, self._clocks)[: length - 1]
            self._take(formal.replay_trace(workspace, self._mutant, inputs, depth), least=False)
        self._to(self.kill_depth or depth)

    def confirm(self, answer: engines.Answer) -> None:
        """Stage 3 has a counterexample. Find the first cycle in which an assertion can fail."""
        self._take(answer.result, least=False)
        if self.killed_by:
            self._to(self.kill_depth)

    def follow(
        self, inputs: list[dict[str, str]], free: bool, margin: int, clocks: frozenset[str]
    ) -> None:  # fmt: skip
        """Stage 2 with a witness of the simulation: replay it, and leave some cycles after it to
        the solver. There is no search in all of its depth, since it can be long. Inputs that break
        an assume property kill nothing, so they are not replayed."""
        depth = len(inputs) + margin
        if free or depth <= self._done or self._workspace.config.multiclock:
            return
        if not self._workspace.graded_assertions:
            return
        rows = [{n: v for n, v in row.items() if n not in clocks} for row in inputs[:-1]]
        self._take(formal.replay_trace(self._workspace, self._mutant, rows, depth), least=False)

    def waits(self, name: str, lasso: liveness.Lasso) -> None:
        """A property with s_eventually fails in a loop, see liveness.py."""
        self.killed_by, self.kill_depth = [name], lasso.stem + lasso.loop

    def _to(self, depth: int) -> None:
        if depth <= self._done:
            return
        result = formal.search_deeper(self._workspace, self._mutant, self._done, depth)
        self._take(result, least=True)
        if result.status == "PASS":
            self._done = depth

    def _take(self, result: SbyResult | None, least: bool) -> None:
        if names := formal.killers(self._workspace, result):
            self.killed_by, self.least = names, least
            self.kill_depth = 1 + min(f.step for f in result.failures)


def trace_inputs(
    path: Path, clock: str, without: frozenset[str] = frozenset()
) -> list[dict[str, str]]:
    """{port: bits} for each cycle of the trace of a miter."""
    trace = read_trace(path)
    inputs = {
        name.removeprefix("in_"): code
        for name, code in trace.top_signals().items()
        if name.startswith("in_") and not name.startswith("in_lemma_") and name != f"in_{clock}"
        and name.removeprefix("in_") not in without
    }  # fmt: skip
    return [{n: trace.value(row, code) for n, code in inputs.items()} for row in trace.rows]


def witness_fields(workspace: formal.Workspace) -> dict[str, tuple[str, int, int]]:
    from .witness import Layout  # it reads the types of the ports, which takes a tool

    return Layout(workspace.config, workspace.path).places()


def _module(netlist: dict) -> dict:
    return next(iter(netlist["modules"].values()))


def _asserted(folder: Path) -> list[int]:
    """The numbers k of the assertions ``lemma_equal_<k>`` that ABC found to be false."""
    names = json.loads((folder / "model" / "design_aiger.ywa").read_text("utf-8"))["asserts"]
    log = (folder / "engine_0" / "logfile.txt").read_text("utf-8", "replace")
    outputs = {int(n) for n in re.findall(r"^Output +(\d+) was asserted", log, re.MULTILINE)}
    return sorted(int(names[n][0].rsplit("_", 1)[1]) for n in outputs)


def _all_assumptions(netlist: dict) -> frozenset[str]:
    return frozenset(n for n, c in _module(netlist)["cells"].items() if c["type"] == "$assume")


def can_be_x(module: dict) -> bool:
    """True if a bit of the circuit can be x: it is written so, it has no driver, or a cell gives
    one, for example a division by zero."""
    driven = {b for p in module["ports"].values() if p["direction"] == "input" for b in p["bits"]}
    read = [b for p in module["ports"].values() if p["direction"] == "output" for b in p["bits"]]
    for cell in module["cells"].values():
        if cell["type"] in merge.PARTIAL:
            return True
        for pin, bits in cell["connections"].items():
            if cell["port_directions"][pin] == "output":
                driven.update(bits)
            else:
                read += bits
    return any(b not in driven if isinstance(b, int) else b not in ("0", "1") for b in read)


def without_cells(netlist: dict, names: frozenset[str]) -> dict:
    """The netlist without these cells. What they read stays and drives nothing."""
    if not names:
        return netlist
    side, module = next(iter(netlist["modules"].items()))
    cells = {n: c for n, c in module["cells"].items() if n not in names}
    return {"modules": {side: {**module, "cells": cells}}}


def _copy(pair: tuple[dict, dict]) -> tuple[dict, dict]:
    return json.loads(json.dumps(pair[0])), json.loads(json.dumps(pair[1]))


def qualified(
    netlist: dict, rules: Iterable[Qualifier], places: dict[str, tuple[str, int, int]]
) -> dict:
    """The netlist with each qualified output at 0 while its own qualifier says that it means
    nothing. The qualifier itself is compared as it is, unless another rule is about it."""
    side, module = next(iter(json.loads(json.dumps(netlist))["modules"].items()))
    bits = [b for net in module["netnames"].values() for b in net["bits"] if isinstance(b, int)]
    bits += [b for c in module["cells"].values() for w in c["connections"].values() for b in w
             if isinstance(b, int)]  # fmt: skip
    following = max(bits, default=1) + 1
    before = {name: list(port["bits"]) for name, port in module["ports"].items()}
    for number, rule in enumerate(rules):
        port, low, width = _place(rule.output, places, module, "output")
        by, index, size = _place(rule.when.lstrip("!"), places, module)
        if size != 1:
            raise ConfigError(f"'output_qualifiers.{rule.output}': {rule.when} has {size} bits")
        enable = before[by][index]
        for k in range(low, low + width):
            kind = "$_ANDNOT_" if rule.when.startswith("!") else "$_AND_"
            module["cells"][f"lemma_qualified_{number}_{k}"] = _cell(
                kind, A=module["ports"][port]["bits"][k], B=enable, Y=following
            )
            module["ports"][port]["bits"][k] = following
            following += 1
    for name in {_place(r.output, places, module)[0] for r in rules}:
        net = module["netnames"].get(name, {"attributes": {}})
        bits = module["ports"][name]["bits"]
        module["netnames"][name] = {**net, "hide_name": 0, "bits": bits}
    return {"modules": {side: module}}


def _place(
    name: str, places: dict[str, tuple[str, int, int]], module: dict, direction: str = ""
) -> tuple[str, int, int]:
    port, low, width = places.get(name, (name, 0, 0))
    found = module["ports"].get(port)
    if found is None or (direction and found["direction"] != direction):
        what = f"no {direction or 'port'} of the design"
        raise ConfigError(f"'output_qualifiers': {name} is {what}")
    return port, low, width or len(found["bits"])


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
