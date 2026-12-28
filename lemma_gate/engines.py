"""Several engines on one question, each with a budget that is counted and not timed.

A time limit gives another answer on a slow machine than on a fast one. So the engines get limits
that a machine cannot change:

    pdr   ABC's property directed reachability, ``-F`` time frames and ``-C`` conflicts for each
          call of its SAT solver
    kind  k-induction with yosys-smtbmc, up to ``k`` cycles

Both are sound, so any proof or counterexample settles the question, whichever comes first. The
engines are started one after the other, because most questions end in a second. When one has an
answer, the other is stopped.

The IC3 engine rIC3 gives a second opinion, if it is on PATH. It has no budget that can be counted:
its ``--end`` is no bound for IC3, and what it solves in a minute on one machine it does not solve
on another. If its answer decided, a verdict could depend on the machine. So it never decides. It
starts late, on hard questions only, and is stopped when the two engines above have ended. If both
sides have an answer and they differ, a tool is wrong, and the question ends as ERROR. How often it
had an answer is in the telemetry, which no digest covers.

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
NAMES = (PDR, KIND, RIC3)
HEAD_START = 3.0  # seconds before the next engine starts. It changes the cost, never the answer.
OPINION_START = 10.0  # seconds before rIC3 starts, which never changes the answer either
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
    """``abc pdr`` with the budget, also after other commands (``abc scorr -F 2; pdr``). Those have
    limits of their own that are counted. SBY always passes ``-l``, which makes PDR try again
    without an end when a budget is used up. A second ``-l`` switches that off."""
    last = engine.removeprefix("abc ").split(";")[-1].split()
    if not engine.startswith("abc ") or last[:1] != ["pdr"] or {"-F", "-C"} & set(last):
        return engine
    return f"{engine} -l -F {effort.pdr_frames} -C {effort.pdr_conflicts}"


_BUDGET = re.compile(r"^(abc (?:.*; )?pdr.*?) -l -F \d+ -C \d+$", re.MULTILINE)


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
    """{name: (engine line of SBY, depth)} of those that decide, in the order of their start."""
    return {
        PDR: (budgeted(first, effort), 0),
        KIND: ("smtbmc bitwuzla", effort.induction_depth),
    }


OPINION = ("aiger rIC3 -e ic3", 0)


def describe(effort: Effort) -> dict:
    """The budgets, for the attestation."""
    return {
        "engines": {name: line for name, (line, _) in engines(effort).items()},
        "pdr_frames": effort.pdr_frames,
        "pdr_conflicts_per_call": effort.pdr_conflicts,
        "induction_depth": effort.induction_depth,
        "search_conflicts": effort.search_conflicts,
        "witness_margin": effort.witness_margin,
        "second_opinion": {RIC3: OPINION[0]} if has_ric3(effort) else {},
        "wall_clock": "a fuse only: a check that it stops has no result, and the run no verdict",
    }


def prove(job: str, cwd: Path, effort: Effort, write: Write, first: str = "abc pdr") -> Answer:
    """Ask every engine, each in a job of its own. SBY can run several engines in one job, and it
    then ends all of them when the first one gives up."""
    lines = engines(effort, first)
    every = {**lines, RIC3: OPINION} if has_ric3(effort) else lines
    answers: dict[str, Answer] = {}
    failed: list[BaseException] = []
    change = threading.Condition()
    done = threading.Event()  # stops the engines that still run

    def ask(name: str) -> None:
        own, (engine, depth) = f"{job}_{name}", every[name]
        try:
            write(own, engine, depth)
            result = run(own, cwd, done)
            answer = Answer(result.status, own, name, result)
        except OutOfMemory as error:
            answer = Answer("MEMORY", own, name)
            if name in lines:
                failed.append(error)
        except ToolError as error:
            answer = Answer("ERROR", own, name, SbyResult("ERROR", (), (), {}, str(error)))
        with change:
            answers[name] = answer
            change.notify_all()

    def decided() -> bool:
        own = [answers[n] for n in lines if n in answers]
        return len(own) == len(lines) or any(a.settled for a in own)

    threads = []
    with change:
        began = time.monotonic()
        for name in every:
            start = began + (OPINION_START if name == RIC3 else HEAD_START * len(threads))
            while not decided() and time.monotonic() < start:
                if name != RIC3 and len(answers) == len(threads):
                    break  # the one before has given up, so nothing is gained by waiting
                change.wait(start - time.monotonic())
            if decided():
                break
            thread = threading.Thread(target=ask, args=(name,), daemon=True)
            thread.start()
            threads.append(thread)
        while not decided():
            change.wait()
        winner = next((answers[n] for n in lines if n in answers and answers[n].settled), None)
        opinion = answers.get(RIC3)
    done.set()
    for thread in threads:
        thread.join()
    if opinion and opinion.settled:
        METER.opinion(opinion.status, winner.status if winner else "")
        if winner and winner.status != opinion.status:
            words = f"{winner.engine} says {winner.status}, and rIC3 says {opinion.status}"
            return Answer("ERROR", winner.job, "", SbyResult("ERROR", (), (), {}, words))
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
