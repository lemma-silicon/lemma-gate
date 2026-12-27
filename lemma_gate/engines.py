"""Several engines on one question, each with a budget that is counted and not timed.

A time limit gives another answer on a slow machine than on a fast one. So the engines get limits
that a machine cannot change:

    pdr   ABC's property directed reachability, ``-F`` time frames and ``-C`` conflicts for each
          call of its SAT solver
    kind  k-induction with yosys-smtbmc, up to ``k`` cycles
    ric3  the IC3 engine rIC3, if it is on PATH. It has no such budget, so it can only add an
          answer. That the budgets are used up is said only after it has ended as well.

Every engine is sound, so any proof or counterexample settles the question, whichever engine comes
first. The engines are started one after the other, because most questions end in a second. When
one has an answer, the others are stopped.

What a question can end with:

    PASS, FAIL  settled
    UNKNOWN     every engine ended by itself and used up its budget. Another machine with the same
                tools comes to the same end.
    TIMEOUT     a wall clock limit stopped an engine and none had an answer. This says something
                about the machine, and nothing about the question.
    ERROR       no engine could read the question
"""

from __future__ import annotations

import re
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from .config import Effort
from .meter import METER
from .tools import OutOfMemory, SbyResult, ToolError, run_sby

PDR, KIND, RIC3 = "pdr", "kind", "ric3"
HEAD_START = 3.0  # seconds before the next engine starts. It changes the cost, never the answer.
SETTLED = ("PASS", "FAIL")

# write(job, engine line of SBY, depth): writes the job of one engine. The depth is 0 if the engine
# takes none.
Write = Callable[[str, str, int], None]


@dataclass(frozen=True)
class Answer:
    status: str
    job: str = ""  # of the engine that settled it
    engine: str = ""
    result: SbyResult | None = None

    @property
    def settled(self) -> bool:
        return self.status in SETTLED

    @property
    def step(self) -> int | None:
        """The step of the counterexample. Engines can find different ones."""
        failures = self.result.failures if self.result else ()
        return min((f.step for f in failures), default=None)


def budgeted(engine: str, effort: Effort) -> str:
    """``abc pdr`` with the budget. SBY always passes ``-l``, which makes PDR try again without an
    end when a budget is used up. A second ``-l`` switches that off."""
    if not engine.startswith("abc pdr") or any(f in engine.split() for f in ("-F", "-C")):
        return engine
    return f"{engine} -l -F {effort.pdr_frames} -C {effort.pdr_conflicts}"


_BUDGET = re.compile(r"^(abc pdr.*?) -l -F \d+ -C \d+$", re.MULTILINE)


def run(job: str, cwd: Path, stop: threading.Event | None = None) -> SbyResult:
    """``run_sby`` for a job that can have the budget.

    With that second ``-l``, ABC also says "undecided" if nothing is left to do, because hashing
    has made every property constant. That is no budget that was used up. PDR without a budget
    proves such a job at once, so it is asked, and its answer counts.
    """
    result = run_sby(job, cwd, stop)
    if result.status == "UNKNOWN" and _nothing_left(cwd / job):
        path = cwd / f"{job}.sby"
        path.write_text(_BUDGET.sub(r"\1", path.read_text("utf-8")), encoding="utf-8")
        result = run_sby(job, cwd, stop)
    return result


def _nothing_left(folder: Path) -> bool:
    logs = [p.read_text("utf-8", "replace") for p in folder.glob("engine_*/logfile.txt")]
    return any("All outputs solved" in log and "Property UNDECIDED" in log for log in logs)


def has_ric3(effort: Effort) -> bool:
    """The plugin hook. ``auto`` takes rIC3 if it is there, and ``on`` needs it."""
    found = effort.ric3 != "off" and shutil.which("rIC3") is not None
    if effort.ric3 == "on" and not found:
        raise ToolError("'effort.ric3: on', and 'rIC3' is not on PATH")
    return found


def engines(effort: Effort, first: str = "abc pdr") -> dict[str, tuple[str, int]]:
    """{name: (engine line of SBY, depth)}, in the order in which they start."""
    found = {
        PDR: (budgeted(first, effort), 0),
        KIND: ("smtbmc bitwuzla", effort.induction_depth),
    }
    if has_ric3(effort):
        found[RIC3] = ("aiger rIC3 -e ic3", 0)
    return found


def describe(effort: Effort) -> dict:
    """The budgets, for the attestation."""
    return {
        "engines": {name: line for name, (line, _) in engines(effort).items()},
        "pdr_frames": effort.pdr_frames,
        "pdr_conflicts_per_call": effort.pdr_conflicts,
        "induction_depth": effort.induction_depth,
        "search_conflicts": effort.search_conflicts,
        "witness_margin": effort.witness_margin,
        "without_budget": [RIC3] if has_ric3(effort) else [],
        "wall_clock": "a fuse only: a check that it stops has no result, and the run no verdict",
    }


def prove(job: str, cwd: Path, effort: Effort, write: Write, first: str = "abc pdr") -> Answer:
    """Ask every engine, each in a job of its own. SBY can run several engines in one job, and it
    then ends all of them when the first one gives up."""
    lines = engines(effort, first)
    answers: dict[str, Answer] = {}
    failed: list[BaseException] = []
    change = threading.Condition()
    done = threading.Event()  # stops the engines that still run

    def ask(name: str) -> None:
        own, (engine, depth) = f"{job}_{name}", lines[name]
        try:
            write(own, engine, depth)
            result = run(own, cwd, done)
            answer = Answer(result.status, own, name, result)
        except OutOfMemory as error:
            answer = Answer("MEMORY", own, name)
            failed.append(error)
        except ToolError as error:
            answer = Answer("ERROR", own, name, SbyResult("ERROR", (), (), {}, str(error)))
        with change:
            answers[name] = answer
            change.notify_all()

    threads = []
    with change:
        for name in lines:
            thread = threading.Thread(target=ask, args=(name,), daemon=True)
            thread.start()
            threads.append(thread)
            limit = time.monotonic() + HEAD_START
            while len(answers) < len(threads) and time.monotonic() < limit:
                change.wait(limit - time.monotonic())
            if any(a.settled for a in answers.values()):
                break
        while len(answers) < len(threads) and not any(a.settled for a in answers.values()):
            change.wait()
        winner = next((answers[n] for n in lines if n in answers and answers[n].settled), None)
    done.set()
    for thread in threads:
        thread.join()
    if winner:
        METER.won(winner.engine)
        return winner
    if failed:
        raise failed[0]
    return worst([answers[name] for name in lines])


def worst(answers: list[Answer]) -> Answer:
    """No engine had an answer. The budgets are used up only if no clock stopped any engine."""
    for status in ("TIMEOUT", "UNKNOWN"):
        for answer in answers:
            if answer.status == status:
                return replace(answer, engine="")
    return replace(answers[0], status="ERROR", engine="")
