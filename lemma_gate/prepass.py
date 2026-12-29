"""What happens to the mutants before the formal engine sees them.

``PrePass`` belongs to one workspace. It is made when the bank is drawn, and it is asked twice:

- ``marks`` says of each mutant whether it elaborates, whether it changes anything, and which others
  are the same circuit. This needs the netlist only, see metamutant.py.
- ``before_formal`` runs the mutants of one split on the model of simulation.py. It returns a row
  for each that needs no search, and tells the certifier what it has learned about the others.

The steps go from cheap to expensive, and each one gets only what the one before has left:

1. Every mutant runs on random inputs that keep the assume properties, and on the covers.
2. Those that no assertion has killed run on many more of them.
3. **The falsifier.** Those that still look like the design run on inputs that may break the assume
   properties. If an output differs in any cycle, no proof of equivalence can succeed. This is a
   ``NON_EQUIVALENT_SIM_WITNESS``: a trace, and not a guess.
4. **The fast proof.** For the rest, a SAT solver is asked whether they compute something else
   within one cycle, see combinational.py.
5. Whatever is still open gets a proof or a witness from the certifier. Every witness, also those of
   the steps before, is the start of new runs for the mutants that are still alive.

Steps 1 to 4 need one machine and no search. What they find is written to ``sim_survivors.json``.
With an answer store (answers.py) that file is there for other machines too, and none of them runs
the simulation again, see shares.py.

If a control fails, or if there is no compiler, the formal engine gets every mutant. The record
says so under ``mutation.simulation``.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field

from . import (
    __version__,
    answers,
    combinational,
    equivalence,
    formal,
    metamutant,
    mutate,
    ports,
    simulation,
    tools,
)
from .metamutant import LOOP
from .mutate import Mutant
from .simulation import DIFFERENCE, KILL, WHOLE, Stimulus
from .tools import OutOfMemory, ToolError
from .verdicts import KILLED_SIM, KILLS

Mark = object  # None: stillborn, (): inactive, else equal for the same circuit
SURVIVORS = "sim_survivors.json"
SIM_WITNESS = "NON_EQUIVALENT_SIM_WITNESS"
PLAIN, DEEP, FREE, GUIDED = range(1, 5)  # the numbers of the sweeps. More guided ones follow.
CONTROLS = 6  # mutants that differ in the simulation, for which the fast proof must not succeed
GUIDES = 4  # episodes that start with one witness and go on at random


@dataclass
class Early:
    """What steps 1 to 4 found out about one mutant."""

    row: dict | None = None  # if an assertion killed it
    tests: list = field(default_factory=list)  # [(episode, port)] of step 1, see subsumption.py
    others: list = field(default_factory=list)  # the same with other power-up values, see shown()
    alike: bool = False  # in step 1 it did what the design does
    facts: dict = field(default_factory=dict)  # for the certifier
    # Inputs up to the first cycle in which an output differs, and whether they break an assumption
    witness: list[dict[str, str]] = field(default_factory=list)
    free: bool = False

    @property
    def quiet(self) -> bool:
        """Does it look like the design, and has nothing settled whether it is?"""
        return not self.row and "design" not in self.facts


class PrePass:
    def __init__(self, workspace: formal.Workspace, jobs: int):
        self._workspace, self._jobs = workspace, jobs
        self._config = workspace.config
        self.meta: metamutant.Meta | None = None
        self._changes: dict[str, tuple[bool, str]] = {}  # see metamutant.marks
        self._marks: dict[str, Mark] = {}
        self.same: set[str] = set()  # those that change nothing in the end
        self.why_not = ""  # why there is no meta-mutant, or no simulation
        self._sim: simulation.Simulation | None = None
        self._suite = ""  # the hash of the assertions that all of this is about
        self._checked = ""  # how the text with all mutants was shown to be the design
        self._mutants: dict[str, Mutant] = {}
        self._early: dict[str, Early] = {}
        self._alone: set[str] = set()  # those that no model has, so the formal engine gets them
        self._stimuli: dict[int, Stimulus] = {}
        self._guided = 0  # how many guided sweeps there were
        self._halves = 0  # how many halves of the bank had their sweeps
        self._from = ""  # the key of the file that everything came from, if it did
        self._told: dict = {}  # what that file says about the model
        self.controls: dict = {}
        self.counts: Counter[str] = Counter()
        self.seconds: dict[str, float] = {}
        self.observed: dict = {}

    # ---------------------------------------------------------------------------- Triage

    def prepare(self, mutants: Iterable[Mutant]) -> None:
        """Put all of these mutants into one text, and elaborate it. If another machine has done all
        of this, take what it found."""
        self._mutants |= {m.id: m for m in mutants}
        if not self._load():
            self._elaborate()

    def _elaborate(self) -> None:
        began = time.monotonic()
        mutants = list(self._mutants.values())
        try:
            self.meta = metamutant.build(self._workspace, mutants, self._jobs)
            self._changes = metamutant.marks(self.meta, self._jobs)
            # Such a mutant is no synchronous circuit. Yosys has the last word on it, so it is
            # elaborated alone, and the model never selects it.
            for name in [m for m, (_, change) in self._changes.items() if change == LOOP]:
                del self._changes[name], self.meta.numbers[name]
                self.meta.refused[name] = "it closes a combinational loop"
                self.meta.alone.append(self._mutants[name])
        except OutOfMemory:
            raise
        except ToolError as error:
            self.meta, self.why_not = None, str(error)
        self.seconds["elaborate"] = round(time.monotonic() - began, 1)

    def marks(self, mutants: Iterable[Mutant]) -> dict[str, Mark]:
        """What each mutant is, for ``formal.triage``."""
        began = time.monotonic()
        mutants = list(mutants)
        new = [m for m in mutants if m.id not in self._marks]
        for mutant in new:
            if mutant.id in self._changes:
                self._marks[mutant.id] = self._mark(mutant)
        alone = [m for m in new if m.id not in self._changes]
        self._marks |= metamutant.one_by_one(self._workspace, alone, self._jobs)
        spent = self.seconds.get("triage", 0.0) + time.monotonic() - began
        self.seconds["triage"] = round(spent, 1)
        return {m.id: self._marks[m.id] for m in mutants}

    def _mark(self, mutant: Mutant) -> Mark:
        used, change = self._changes[mutant.id]
        if not used:
            return ()
        if change:
            return change
        # Its logic is there, and the netlist is the same with it. So it is graded, and it is
        # equivalent to the design by structure.
        self.same.add(mutant.id)
        return ("same", mutant.id)

    # ------------------------------------------------------------------------- Simulation

    def before_formal(self, prover: equivalence.Certifier, mutants: list[Mutant]) -> dict:
        """{mutant: row} of each that the formal engine does not have to search: an assertion killed
        it in the simulation, or no output of it ever differs and the suite reads only outputs."""
        rows = self.simulate(prover, mutants)
        for mutant in mutants:
            if mutant.id not in rows and (row := self.hidden(prover, mutant)):
                rows[mutant.id] = row
        return rows

    def hidden(self, prover: equivalence.Certifier, mutant: Mutant) -> dict | None:
        """The row of a mutant that no assertion on the ports can see."""
        if not prover.is_hidden(mutant) or not self._reads_ports_only():
            return None
        return {
            **formal.described(self._config, mutant), "outcome": "survived",
            "engine_status": "PASS", "killed_by": [], "stage": None, "kill_depth": None,
        }  # fmt: skip

    def _reads_ports_only(self) -> bool:
        """Does the suite elaborate against the ports alone? Then what no output shows, no
        assertion can see."""
        if self._workspace.inline:
            return False
        texts = self._workspace.sva
        if texts != self._read:
            found = ports.check(self._config, texts, self._workspace.path)
            self._read, self._ports_only = dict(texts), found["status"] == "PASS"
        return self._ports_only

    _read: dict[str, str] | None = None
    _ports_only = False

    def survivors(self, prover: equivalence.Certifier, mutants: list[Mutant]) -> list[Mutant]:
        """Steps 1 to 4. Those that are left for the formal engine, on this machine or on others."""
        early = self._first(prover, mutants)
        return [m for m in mutants if m.id not in early or not early[m.id].row]

    @property
    def from_file(self) -> bool:
        """Did another machine run the simulation?"""
        return bool(self._from)

    def is_quiet(self, mutant: Mutant) -> bool:
        return mutant.id in self._early and self._early[mutant.id].quiet

    def simulate(self, prover: equivalence.Certifier, mutants: list[Mutant]) -> dict[str, dict]:
        """{mutant: row} of the kills in the simulation. What it learns goes to ``prover``."""
        early = self._first(prover, mutants)
        if not early:
            return {}
        rows = {name: found.row for name, found in early.items() if found.row}
        try:
            rows |= self._last(prover, mutants, early)
        except OutOfMemory:
            raise
        except ToolError as error:
            self._give_up(str(error))
            return {}
        self.counts["graded"] += len(mutants)
        self.counts["killed"] += len(rows)
        return rows

    def _first(self, prover: equivalence.Certifier, mutants: list[Mutant]) -> dict[str, Early]:
        """Steps 1 to 4 for these mutants, or what a file says about them."""
        self._another_suite()
        for mutant in mutants:
            if mutant.id in self.same:
                prover.learn(mutant.id, design="PASS", by="structure", witness_length=None)
        if any(m.id not in self._early for m in mutants if self._is_simulated(m)):
            if not self._ready(prover):
                return {}
            try:
                self._sweeps(prover, [m for m in mutants if self._is_simulated(m)])
            except OutOfMemory:
                raise
            except ToolError as error:
                self._give_up(str(error))
                return {}
            self._alone |= {m.id for m in mutants if m.id not in self._early}
            self._save()
        found = {m.id: self._early[m.id] for m in mutants if m.id in self._early}
        for name, early in found.items():
            if early.facts:
                prover.learn(name, **early.facts)
            if early.witness and not early.row:
                prover.show(name, early.witness, early.free)
        return found

    def _is_simulated(self, mutant: Mutant) -> bool:
        if self._from:  # that machine had all that could be simulated in its model
            return mutant.id in self._early
        return bool(self.meta) and mutant.id in self.meta.numbers and mutant.id not in self.same

    def _sweeps(self, prover: equivalence.Certifier, mutants: list[Mutant]) -> None:
        assert self._sim is not None
        deep = self._config.simulation.deep_episodes
        found = {m.id: Early() for m in mutants}
        self._sweep(PLAIN, mutants, found, WHOLE)
        if self._halves:
            self._other_power(mutants, found)
        self._halves += 1
        self.counts["simulated"] += len(mutants)

        def left(quiet: bool = False) -> list[Mutant]:
            return [m for m in mutants if not found[m.id].row
                    and not (quiet and found[m.id].facts)]  # fmt: skip

        if deep and left():
            self._stimulus(DEEP, deep)
            self._sweep(DEEP, left(), found, KILL)
        self._confirm([m for m in mutants if (row := found[m.id].row)
                       and row["simulation"]["sweep"] == PLAIN], found)  # fmt: skip
        self.counts["quiet"] += len(left(True))
        if deep and left(True) and not all(self._sim.model.environment):
            self._stimulus(FREE, deep, free=True)
            self._sweep(FREE, left(True), found, DIFFERENCE)
        differ = [m for m in mutants if found[m.id].witness]
        self._prove_fast(left(True), differ, found)
        shown = [m for m in differ if m.id in {q.id for q in left()} and found[m.id].free]
        self._check_witness(prover, shown)
        self.counts["sim_witness"] += len(shown)
        self._early |= found

    def _prove_fast(
        self, quiet: list[Mutant], differ: list[Mutant], found: dict[str, Early]
    ) -> None:
        """Step 4. A mutant that differs in the simulation is a control: it must have no proof."""
        if not quiet:
            return
        assert self.meta is not None
        began, meta = time.monotonic(), self.meta
        if self._questions is None:
            self._questions = combinational.Questions(
                meta.design, metamutant.select_bits(meta.design, meta),
                self._config.mutation.coi_targets,
            )  # fmt: skip
        ranked = sorted(differ, key=lambda m: mutate.rank(m, self._config.mutation.seed, "differ"))
        controls = [m.id for m in ranked[:CONTROLS]]
        folder = self._workspace.path / metamutant.FOLDER / "asked"
        equal = combinational.equal(
            self._questions, [*(m.id for m in quiet), *controls], folder, self._jobs
        )
        if wrong := equal & set(controls):
            raise ToolError(f"the fast proof says that {', '.join(sorted(wrong))} is the design")
        self.controls["fast_proof_says_no"] = "PASS" if controls else "nothing to ask"
        for name in equal:
            found[name].facts = {"design": "PASS", "by": "combinational", "witness_length": None}
        self.counts["fast_proofs"] += len(equal)
        self._spend("fast_proofs", began)

    _questions: combinational.Questions | None = None

    def _check_witness(self, prover: equivalence.Certifier, shown: list[Mutant]) -> None:
        """The formal engine looks for a difference too, for one mutant that the falsifier found. It
        elaborates that mutant from its own text."""
        if not shown or not self._config.simulation.confirm:
            return
        one = min(shown, key=lambda m: mutate.rank(m, self._config.mutation.seed, "witness"))
        answer = prover.differs(one)
        self.controls.setdefault("sim_witness_by_formal", {})[one.id] = answer
        if answer == "PASS":
            raise ToolError(f"the formal engine proves that {one.id}, which differs, is the design")

    def _last(
        self, prover: equivalence.Certifier, mutants: list[Mutant], early: dict[str, Early]
    ) -> dict[str, dict]:
        """Step 5: the kills of runs that begin with a witness."""
        alive = [m for m in mutants if m.id in early and not early[m.id].row]
        quiet = [m for m in alive if early[m.id].quiet]
        with ThreadPoolExecutor(self._jobs) as pool:
            paths = list(pool.map(prover.witness, quiet))
        traces = [(f"miter:{m.id}", equivalence.trace_inputs(path, self._clock))
                  for m, path in zip(quiet, paths, strict=True) if path]  # fmt: skip
        self.counts["solver_witness"] += len(traces)
        traces += [(f"simulation:{m.id}", early[m.id].witness) for m in alive
                   if early[m.id].witness]  # fmt: skip
        alive = [m for m in alive if not prover.is_hidden(m)]
        if not traces or not alive or not self._ready(prover):
            return {}
        found = {m.id: Early() for m in alive}
        number, self._guided = GUIDED + self._guided, self._guided + 1
        copies = min(GUIDES, simulation.MOST_TRACES // len(traces)) or 1
        self._stimulus(number, self._config.simulation.episodes, traces * copies)
        self._sweep(number, alive, found, KILL)
        return {name: one.row for name, one in found.items() if one.row}

    def _give_up(self, why: str) -> None:
        self.why_not, self._sim = why, None
        self._early.clear()
        self.controls["failed"] = why

    def _another_suite(self) -> None:
        """An agent can change the assertions. What they killed before says nothing then."""
        lowered = sorted(self._workspace.lowered.items())
        what = [{n: item.text for n, item in lowered}, sorted(self._workspace.graded_assertions)]
        suite = hashlib.sha256(json.dumps(what).encode()).hexdigest()
        if self._suite and suite != self._suite:
            self._early, self._stimuli, self._sim = {}, {}, None
            self._guided = self._halves = 0
        self._suite = suite

    def _ready(self, prover: equivalence.Certifier) -> bool:
        """Build the model, or build it again if the suite has changed since."""
        settings = self._config.simulation
        if settings.mode == "off":
            self.why_not = "simulation.mode is off"
            return False
        if missing := simulation.unavailable(self._config):
            if settings.mode == "on":
                raise ToolError(f"'simulation.mode: on', and there is none: {missing}")
            self.why_not = missing
            return False
        if self._from and self.meta is None:  # only the last step still needs a model
            self._elaborate()
        if self.meta is None or "failed" in self.controls:
            return False
        if not self._workspace.graded_assertions:
            return False
        if self._sim:
            return True
        began = time.monotonic()
        try:
            if not self._checked:
                self._checked = metamutant.is_the_design(self.meta, prover)
                self.controls["mutsel_0_is_the_design"] = self._checked or "not proven"
                if not self._checked:
                    raise ToolError("the text with every select at 0 is not proven to be it")
            states = metamutant.state_bits(self.meta.design)
            self._sim = simulation.Simulation(simulation.Model(self.meta, states), self._jobs)
            covers = simulation.cover_traces(self._workspace)
            self._stimulus(PLAIN, settings.episodes, covers)
            self.controls["design_is_silent"] = "PASS"
            if not self._from:
                self._observe()
        except OutOfMemory:
            raise
        except ToolError as error:
            self._give_up(str(error))
            return False
        finally:
            self._spend("model", began)
        return True

    def _spend(self, what: str, began: float) -> None:
        self.seconds[what] = round(self.seconds.get(what, 0.0) + time.monotonic() - began, 2)

    def _stimulus(self, number: int, episodes: int, traces=(), free: bool = False) -> None:
        """Both halves of the bank run on the same inputs, so they are chosen once."""
        assert self._sim is not None
        if number not in self._stimuli:
            covers = simulation.cover_traces(self._workspace) if number in (DEEP, FREE) else traces
            self._stimuli[number] = self._sim.make(number, episodes, covers, free)

    def _sweep(
        self, number: int, mutants: list[Mutant], found: dict[str, Early], until: int
    ) -> None:  # fmt: skip
        assert self.meta is not None and self._sim is not None
        began, sim, stimulus = time.monotonic(), self._sim, self._stimuli[number]
        numbers = {self.meta.numbers[m.id]: m for m in mutants}
        for mutsel, seen in sim.sweep(stimulus, numbers, until).items():
            early = found[numbers[mutsel].id]
            if number == PLAIN:
                early.tests = self._tests(seen)
                early.alike = not seen.changed and not seen.kills
            if at := seen.witness:
                episode, cycle = at
                if not early.witness or cycle + 1 < len(early.witness):
                    early.witness = sim.inputs(stimulus, episode, cycle + 1)
                    early.free = stimulus.free
                known = {"assumed": "FAIL", "assumed_length": None} if not stimulus.free else {}
                early.facts |= {"design": "FAIL", "by": "simulation", "witness_length": None,
                                **known}  # fmt: skip
            if (kill := seen.first) and not early.row:
                early.row = self._row(numbers[mutsel], mutsel, kill, stimulus)
        self._spend("sweeps", began)

    def _tests(self, seen: simulation.Seen) -> list[tuple[int, str]]:
        plain = self._stimuli[PLAIN].plain
        return sorted({(e, p) for e, some in seen.changed if e < plain for p in some})

    def _other_power(self, mutants: list[Mutant], found: dict[str, Early]) -> None:
        """Step 1 again for the held-out half, with other first values in the registers without a
        reset. Only ``shown`` reads it."""
        assert self.meta is not None and self._sim is not None
        began, numbers = time.monotonic(), {self.meta.numbers[m.id]: m.id for m in mutants}
        for mutsel, seen in self._sim.sweep(self._stimuli[PLAIN], numbers, WHOLE, power=1).items():
            found[numbers[mutsel]].others = self._tests(seen)
        self._spend("sweeps", began)

    def _row(self, mutant: Mutant, mutsel: int, kill: simulation.Kill, stimulus: Stimulus) -> dict:
        return {
            **formal.described(self._config, mutant), "outcome": "killed", "engine_status": "SIM",
            "killed_by": list(kill.assertions), "stage": 0, "class": KILLED_SIM,
            "kill_depth": kill.cycle + 1, "kill_depth_is_least": False,
            "simulation": {"mutsel": mutsel, "sweep": stimulus.number, "episode": kill.episode,
                           "cycle": kill.cycle, "stimulus": stimulus.origin(kill.episode)},
        }  # fmt: skip

    def shown(self, mutants: list[Mutant], before: list[dict] | None = None) -> dict[str, set]:
        """{mutant: the tests that show it}, see subsumption.py. A test is an output in one of the
        episodes that rest on no trace of a solver, so the tests are the same on every machine.

        ``before`` has the rows of the half that was graded first. If a solver had found witnesses
        for it, release 1.0 ran that half again on them, and then by accident kept the seed of that
        sweep for the power-up values of the second half. No class depends on it. But the sealed
        records have the minimal set with these values, so the same choice is made here."""
        kept = any(
            row["id"] in self._early and self._early[row["id"]].alike
            and (row["class"] in KILLS or (row.get("equivalence") or {}).get("assumed") == "FAIL")
            for row in before or ()
        )  # fmt: skip
        return {m.id: {tuple(t) for t in (one.others if kept else one.tests)}
                for m in mutants if (one := self._early.get(m.id))}  # fmt: skip

    def finish(self) -> None:
        """Take the model away when nothing more will be simulated."""
        if self._sim:
            simulation.keep_small(self._workspace)

    @property
    def _clock(self) -> str:
        return "" if self._config.multiclock else self._config.clock

    def _confirm(self, killed: list[Mutant], found: dict[str, Early]) -> None:
        """The formal engine runs a few of the kills again, on mutants that it elaborates from
        their own text. Which ones does not depend on the machine."""
        assert self._sim is not None
        some = sorted(killed, key=lambda m: mutate.rank(m, self._config.mutation.seed, "confirm"))

        def again(mutant: Mutant) -> str:
            row = found[mutant.id].row
            place, depth = row["simulation"], row["kill_depth"]
            self._workspace.stage_mutant(mutant)
            inputs = self._sim.inputs(self._stimuli[PLAIN], place["episode"], depth)
            result = formal.replay_trace(self._workspace, mutant, inputs, depth)
            killers = set(formal.killers(self._workspace, result) or [])
            # A register without a reset value is free in the formal model, so it can fail earlier.
            return "PASS" if killers else f"{result.status} without a kill"

        chosen = some[: self._config.simulation.confirm]
        with ThreadPoolExecutor(self._jobs) as pool:
            answers = dict(zip([m.id for m in chosen], pool.map(again, chosen), strict=True))
        self.controls.setdefault("confirmed_by_formal", {}).update(answers)
        if wrong := [i for i, answer in answers.items() if answer != "PASS"]:
            raise ToolError(f"the formal engine does not confirm the kill of {', '.join(wrong)}")

    # ------------------------------------------------------------- What the suite observes

    def _observe(self) -> None:
        """Invert each register and each output, one at a time. Does an assertion notice it?"""
        assert self._sim is not None
        model, workspace = self._sim.model, self._workspace
        seen = self._sim.sweep(self._stimuli[PLAIN], model.flips, KILL)
        near = model.reached(workspace.graded_assertions)
        self.observed = {"register": {}, "output": {}}
        for number, (kind, name) in sorted(model.flips.items(), key=lambda f: f[1]):
            kill = seen[number].first
            state = "observed" if kill else "in_cone" if number in near else "not_reached"
            self.observed[kind][name] = {
                "status": state, "by": list(kill.assertions) if kill else []
            }  # fmt: skip

    # ------------------------------------------------------------------------- The file

    def _key(self) -> str:
        """A hash of everything that steps 1 to 4 depend on: the sources, the suite as the engines
        read it, the settings, the faults and the release."""
        workspace, config = self._workspace, self._config
        files = {name: hashlib.sha256((workspace.path / path).read_bytes()).hexdigest()
                 for name, path in workspace.job_files(None)}  # fmt: skip
        what = {
            "release": __version__, "files": files, "top": config.top, "clocks": config.clocks,
            "resets": [asdict(r) for r in config.resets], "multiclock": config.multiclock,
            "defines": config.defines, "parameters": config.parameters,
            "graded": sorted(workspace.graded_assertions), "seed": config.mutation.seed,
            "targets": config.mutation.coi_targets, "simulation": asdict(config.simulation),
            "faults": sorted(self._mutants),
            "tools": [tools.version(name) for name in ("verilator", "yosys", "slang")],
        }  # fmt: skip
        return hashlib.sha256(json.dumps(what, sort_keys=True, default=str).encode()).hexdigest()

    def _load(self) -> bool:
        """Take what another machine found, if it was asked the same."""
        file = answers.STORE.folder / SURVIVORS if answers.STORE else None
        if file is None or not file.is_file() or self._config.simulation.mode == "off":
            return False
        found = json.loads(file.read_text(encoding="utf-8"))
        if found["key"] != self._key():
            return False
        self._from = found["key"]
        self._marks = {name: tuple(m) if isinstance(m, list) else m
                       for name, m in found["marks"].items()}  # fmt: skip
        self.same = set(found["same"])
        self._early = {name: Early(**one) for name, one in found["mutants"].items()}
        self.controls, self.observed = found["controls"], found["observed"]
        self.counts, self._told = Counter(found["counts"]), found["model"]
        self.seconds = found["seconds"]
        return True

    def _save(self) -> None:
        """``simulation/``: the source with all mutants, the table of selects, the stimulus, and
        ``sim_survivors.json`` for this run and for the machines that share the proofs."""
        assert self.meta is not None and self._sim is not None
        by_id, folder = self._mutants, metamutant.FOLDER
        table = [
            {"mutsel": k, "id": i, "file": by_id[i].file, "line": by_id[i].line,
             "column": by_id[i].column, **by_id[i].pointer, "original": by_id[i].original,
             "replacement": by_id[i].replacement}
            for i, k in sorted(self.meta.numbers.items(), key=lambda x: x[1])
        ]  # fmt: skip
        text = json.dumps({"mutants": table}, indent=1)
        self._workspace.write_text(f"{folder}/mutsel.json", text + "\n")
        inputs = {"words": self._sim.model.sizes["lemma_in"],
                  "bits": [list(b) for b in self._sim.model.inputs]}  # fmt: skip
        self._workspace.write_text(f"{folder}/inputs.json", json.dumps(inputs) + "\n")
        early = {name: asdict(one) for name, one in sorted(self._early.items())}
        left = sorted(self._alone.union(n for n, one in self._early.items() if not one.row))
        witnessed = [name for name in left if name in early and early[name]["witness"]]
        found = {
            "key": self._key(), "survivors": left, "non_equivalent": {SIM_WITNESS: witnessed},
            "mutants": early, "marks": self._marks, "same": sorted(self.same),
            "controls": self.controls, "observed": self.observed, "counts": dict(self.counts),
            "seconds": self.seconds, "model": self._described(),
        }  # fmt: skip
        text = json.dumps(found) + "\n"
        self._workspace.write_text(f"{folder}/{SURVIVORS}", text)
        if answers.STORE:
            (answers.STORE.folder / SURVIVORS).write_text(text, encoding="utf-8")

    def _described(self) -> dict:
        meta, sim = self.meta, self._sim
        assert meta is not None and sim is not None
        first = [s for n, s in self._stimuli.items() if n < GUIDED]
        return {
            "meta_mutant": {
                "elaborations": 1, "mutants_in_one_netlist": len(meta.numbers),
                "elaborated_alone": len(meta.alone), "models": sim.parts,
                "meta_chunk_size": self._config.simulation.meta_chunk_size,
            },
            "episodes": sum(len(s.rows) for s in first),
            "cycles": sum(len(rows) for s in first for rows in s.rows),
        }  # fmt: skip

    def record(self) -> dict:
        """For ``mutation.simulation`` in the attestation."""
        settings, counts = self._config.simulation, self.counts
        used = bool(self._early) and "failed" not in self.controls
        found: dict = {"used": used}
        if not used:
            found["reason"] = self.why_not or "nothing to simulate"
            if self.meta:
                found["meta_mutant"] = {
                    "elaborations": 1, "mutants_in_one_netlist": len(self.meta.numbers),
                    "elaborated_alone": len(self.meta.alone),
                }  # fmt: skip
        else:
            quiet = counts["quiet"]
            found |= {
                **(self._told or self._described()),
                "simulated": counts["simulated"], "killed": counts["killed"],
                "left_for_formal": counts["graded"] - counts["killed"],
                "seed": self._config.mutation.seed,
                "settings": {"episodes": settings.episodes, "cycles": settings.cycles,
                             "deep_episodes": settings.deep_episodes},
                "falsifier": {
                    "like_the_design_so_far": quiet, SIM_WITNESS: counts["sim_witness"],
                    "equal_by_fast_proof": counts["fast_proofs"],
                    "left_for_the_miter": quiet - counts["sim_witness"] - counts["fast_proofs"],
                },
            }  # fmt: skip
        if self.controls:
            found["controls"] = self.controls
        return found
