"""What happens to the mutants before the formal engine sees them.

``PrePass`` belongs to one workspace. It is made when the bank is drawn, and it is asked twice:

- ``marks`` says of each mutant whether it elaborates, whether it changes anything, and which others
  are the same circuit. This needs the netlist only, see metamutant.py.
- ``simulate`` runs the mutants of one split on the model of simulation.py. It returns a row for
  each that an assertion killed, and tells the certifier which of the others are known to differ.

Between two sweeps the certifier looks for a difference to the design for each mutant that looked
the same in the first one. Its witnesses are the stimulus of the second sweep.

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
from dataclasses import dataclass, field

from . import equivalence, formal, metamutant, mutate, ports, simulation
from .metamutant import LOOP
from .mutate import Mutant
from .tools import OutOfMemory, ToolError
from .verdicts import KILLED_SIM

Mark = object  # None: stillborn, (): inactive, else equal for the same circuit


@dataclass
class Found:
    """The simulation of the mutants of one split."""

    rows: dict[str, dict] = field(default_factory=dict)  # {mutant that was killed: its row}
    # {mutant: {(sweep, episode, port)}} where an output differed: the kill matrix
    matrix: dict[str, set[tuple[int, int, str]]] = field(default_factory=dict)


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
        self._suite = ""  # the hash of the assertions that the model was made with
        self._checked = ""  # how the text with all mutants was shown to be the design
        self._mutants: dict[str, Mutant] = {}
        self.controls: dict = {}
        self.counts: Counter[str] = Counter()
        self.seconds: dict[str, float] = {}
        self.observed: dict = {}
        self._shown: dict[str, set] = {}  # {mutant: the tests that show it}, see subsumption.py

    # ---------------------------------------------------------------------------- Triage

    def prepare(self, mutants: Iterable[Mutant]) -> None:
        """Put all of these mutants into one text, and elaborate it."""
        began = time.monotonic()
        mutants = list(mutants)
        self._mutants |= {m.id: m for m in mutants}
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
        rows = dict(self.simulate(prover, mutants).rows)
        if self._reads_ports_only():
            for mutant in mutants:
                if mutant.id not in rows and prover.is_hidden(mutant):
                    rows[mutant.id] = {
                        **formal.described(self._config, mutant), "outcome": "survived",
                        "engine_status": "PASS", "killed_by": [], "stage": None, "kill_depth": None,
                    }  # fmt: skip
        return rows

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

    def quiet(self, prover: equivalence.Certifier, mutants: list[Mutant]) -> list[Mutant]:
        """Those for which ``simulate`` will ask for a witness. For one share of a run."""
        if not self._ready(prover):
            return []
        assert self.meta is not None
        mine = [m for m in mutants if m.id in self.meta.numbers and m.id not in self.same]
        found = Found()
        self._sweep(mine, found)
        return self._left(mine, found)

    @staticmethod
    def _left(mutants: list[Mutant], found: Found) -> list[Mutant]:
        return [m for m in mutants if m.id not in found.rows and not found.matrix.get(m.id)]

    def simulate(self, prover: equivalence.Certifier, mutants: list[Mutant]) -> Found:
        """The kills in the simulation. Everything that it learns goes to ``prover``."""
        found = Found()
        for mutant in mutants:
            if mutant.id in self.same:
                prover.learn(mutant.id, design="PASS", by="structure", witness_length=None)
        if not self._ready(prover):
            return found
        assert self.meta is not None and self._sim is not None
        mine = [m for m in mutants if m.id in self.meta.numbers and m.id not in self.same]
        try:
            self._sweep(mine, found)
            self._second(prover, mine, found)
            self._confirm(mine, found)
        except OutOfMemory:
            raise
        except ToolError as error:
            self._give_up(str(error))
            return Found()
        for mutant in mine:
            # An input that keeps the assume properties, on which an output differs: the mutant is
            # not equivalent, with them and without them.
            if found.matrix.get(mutant.id):
                prover.learn(mutant.id, design="FAIL", by="simulation", witness_length=None,
                             assumed="FAIL", assumed_length=None)  # fmt: skip
            tests = found.matrix.get(mutant.id, ())
            plain = self._sim.plain
            self._shown[mutant.id] = {(e, p) for sweep, e, p in tests if sweep == 1 and e < plain}
        self.counts["graded"] += len(mutants)
        self.counts["simulated"] += len(mine)
        self.counts["killed"] += len(found.rows)
        self._save(found)
        return found

    def _give_up(self, why: str) -> None:
        self.why_not, self._sim = why, None
        self.controls["failed"] = why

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
        if self.meta is None or "failed" in self.controls:
            return False
        if not self._workspace.graded_assertions:
            return False
        texts = {n: item.text for n, item in sorted(self._workspace.lowered.items())}
        suite = hashlib.sha256(json.dumps(texts).encode()).hexdigest()
        if self._sim and suite == self._suite:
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
            self._suite = suite
            self._sim.make(simulation.cover_traces(self._workspace))
            self.controls["design_is_silent"] = "PASS"
            self._observe()
        except OutOfMemory:
            raise
        except ToolError as error:
            self._give_up(str(error))
            return False
        finally:
            self.seconds["model"] = round(time.monotonic() - began, 1)
        return True

    def _sweep(self, mutants: list[Mutant], found: Found) -> None:
        assert self.meta is not None and self._sim is not None
        began, sim = time.monotonic(), self._sim
        numbers = {self.meta.numbers[m.id]: m for m in mutants}
        for number, seen in sim.sweep(numbers).items():
            mutant = numbers[number]
            cells = {(sim.sweeps, e, p) for e, _, some in seen.differs for p in some}
            found.matrix.setdefault(mutant.id, set()).update(cells)
            if (kill := seen.first) and mutant.id not in found.rows:
                found.rows[mutant.id] = self._row(mutant, number, kill)
        spent = self.seconds.get("sweeps", 0.0) + time.monotonic() - began
        self.seconds["sweeps"] = round(spent, 2)

    def _row(self, mutant: Mutant, number: int, kill: simulation.Kill) -> dict:
        assert self._sim is not None
        return {
            **formal.described(self._config, mutant), "outcome": "killed", "engine_status": "SIM",
            "killed_by": list(kill.assertions), "stage": 0, "class": KILLED_SIM,
            "kill_depth": kill.cycle + 1, "kill_depth_is_least": False,
            "simulation": {"mutsel": number, "sweep": self._sim.sweeps, "episode": kill.episode,
                           "cycle": kill.cycle, "stimulus": self._sim.origin(kill.episode)},
        }  # fmt: skip

    def _second(self, prover: equivalence.Certifier, mutants: list[Mutant], found: Found) -> None:
        """Ask the certifier for a witness against each mutant that looked like the design, and run
        every mutant on all of the witnesses."""
        assert self._sim is not None
        quiet = self._left(mutants, found)
        if not quiet:
            return
        with ThreadPoolExecutor(self._jobs) as pool:
            paths = list(pool.map(prover.witness, quiet))
        traces = []
        for mutant, path in zip(quiet, paths, strict=True):
            if path:
                rows = equivalence.trace_inputs(path, self._clock)
                traces.append((f"miter:{mutant.id}", rows))
        if not traces:
            return
        first = self._sim.stimulus
        self._sim.make(traces)
        self._sweep(mutants, found)
        self._sim.recall(first)

    def shown(self, mutants: list[Mutant]) -> dict[str, set]:
        """{mutant: the tests that show it}, see subsumption.py. A test is an output in one of the
        episodes that rest on no trace of a solver, so the tests are the same on every machine."""
        return {m.id: self._shown[m.id] for m in mutants if m.id in self._shown}

    def finish(self) -> None:
        """Take the model away when nothing more will be simulated."""
        if self._sim:
            simulation.keep_small(self._workspace)

    @property
    def _clock(self) -> str:
        return "" if self._config.multiclock else self._config.clock

    def _confirm(self, mutants: list[Mutant], found: Found) -> None:
        """The formal engine runs a few of the kills again, on mutants that it elaborates from
        their own text. Which ones does not depend on the machine."""
        assert self._sim is not None
        killed = [m for m in mutants if m.id in found.rows
                  and found.rows[m.id]["simulation"]["sweep"] == 1]  # fmt: skip
        some = sorted(killed, key=lambda m: mutate.rank(m, self._config.mutation.seed, "confirm"))

        def again(mutant: Mutant) -> str:
            row = found.rows[mutant.id]
            place, depth = row["simulation"], row["kill_depth"]
            self._workspace.stage_mutant(mutant)
            inputs = self._sim.inputs(place["episode"], depth)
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
        seen = self._sim.sweep(model.flips, first_only=True)
        near = model.reached(workspace.graded_assertions)
        self.observed = {"register": {}, "output": {}}
        for number, (kind, name) in sorted(model.flips.items(), key=lambda f: f[1]):
            kill = seen[number].first
            state = "observed" if kill else "in_cone" if number in near else "not_reached"
            self.observed[kind][name] = {
                "status": state, "by": list(kill.assertions) if kill else []
            }  # fmt: skip

    # ------------------------------------------------------------------------- The record

    def _save(self, found: Found) -> None:
        """``simulation/``: the source with all mutants, the table of selects and the stimulus."""
        assert self.meta is not None and self._sim is not None
        by_id = self._mutants
        table = [
            {"mutsel": k, "id": i, "file": by_id[i].file, "line": by_id[i].line,
             "column": by_id[i].column, **by_id[i].pointer, "original": by_id[i].original,
             "replacement": by_id[i].replacement}
            for i, k in sorted(self.meta.numbers.items(), key=lambda x: x[1])
        ]  # fmt: skip
        folder = metamutant.FOLDER
        text = json.dumps({"mutants": table}, indent=1)
        self._workspace.write_text(f"{folder}/mutsel.json", text + "\n")
        inputs = {"words": self._sim.model.sizes["lemma_in"],
                  "bits": [list(b) for b in self._sim.model.inputs]}  # fmt: skip
        self._workspace.write_text(f"{folder}/inputs.json", json.dumps(inputs) + "\n")

    def record(self) -> dict:
        """For ``mutation.simulation`` in the attestation."""
        meta, sim = self.meta, self._sim
        settings = self._config.simulation
        found: dict = {"used": sim is not None}
        if sim is None:
            found["reason"] = self.why_not or "nothing to simulate"
        if meta:
            found["meta_mutant"] = {
                "elaborations": 1, "mutants_in_one_netlist": len(meta.numbers),
                "elaborated_alone": len(meta.alone),
            }  # fmt: skip
        if sim:
            found |= {
                "simulated": self.counts["simulated"], "killed": self.counts["killed"],
                "left_for_formal": self.counts["graded"] - self.counts["killed"],
                "episodes": len(sim.rows), "cycles": sum(map(len, sim.rows)),
                "seed": self._config.mutation.seed,
                "settings": {"episodes": settings.episodes, "cycles": settings.cycles},
            }  # fmt: skip
        if self.controls:
            found["controls"] = self.controls
        return found
