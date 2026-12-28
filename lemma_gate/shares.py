"""One grade on several machines, for a design whose proofs take longer than one job may run.

What happens to a mutant depends on the mutant, the suite, the settings and the tools, and on no
other mutant. So the mutants can be shared. The work has three steps, and the shares of one step
run side by side. Each share starts with the answers of the steps before it, see answers.py:

    golden       the checks of the design itself. It is one share.
    witnesses    a proof or a witness for each mutant that looks like the design in the simulation.
                 The simulation then runs all mutants on all witnesses, so the next step needs all.
    proofs       the search, the comparisons and the proofs for each mutant that is still open

A share writes no record. The record comes from a complete run at the end, which makes every
question itself and finds the answers in the store. If a share did not finish, that run does the
rest. So how the work was shared changes what a grade costs, and not what it says. The telemetry
says how many machines there were and adds up their time.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from . import answers, equivalence, formal
from .meter import METER
from .mutate import Mutant
from .tools import OutOfMemory

GOLDEN, WITNESSES, PROOFS = "golden", "witnesses", "proofs"
EVERY = 60.0  # seconds between two notes of what this machine has measured


@dataclass(frozen=True)
class Share:
    step: str
    number: int = 1
    of: int = 1

    def __str__(self) -> str:
        return f"{self.step}-{self.number}-of-{self.of}"

    def mine(self, mutants: Iterable[Mutant]) -> list[Mutant]:
        """Every ``of``-th mutant, in an order that says nothing about the two halves."""
        return sorted(mutants, key=lambda m: m.id)[self.number - 1 :: self.of]


def read(text: str) -> Share:
    """``golden``, ``witnesses:3/8`` or ``proofs:3/8``."""
    if text == GOLDEN:
        return Share(GOLDEN)
    match = re.fullmatch(rf"({WITNESSES}|{PROOFS}):(\d+)/(\d+)", text)
    if not match or not 1 <= int(match[2]) <= int(match[3]):
        raise ValueError(f"'{text}' is no share: golden, witnesses:NUMBER/OF or proofs:NUMBER/OF")
    return Share(match[1], int(match[2]), int(match[3]))


class Notes:
    """Writes what this machine measured into the store, again and again. A share can be cut off by
    a time limit, and what it took then still counts."""

    def __init__(self, share: Share, jobs: int):
        self._share, self._jobs = share, jobs
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._go_on, daemon=True)

    def __enter__(self) -> Notes:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._over.set()
        self._thread.join()
        self._write()

    def _go_on(self) -> None:
        while not self._over.wait(EVERY):
            self._write()

    def _write(self) -> None:
        if answers.STORE:
            answers.STORE.write_machine(str(self._share), METER.raw(self._share.step, self._jobs))


def work(
    share: Share,
    workspace: formal.Workspace,
    prover: equivalence.Certifier,
    halves: tuple[list[Mutant], list[Mutant]],
    jobs: int,
    progress: Callable[[str], None],
) -> None:
    """Find the answers of one share. The design itself has passed its checks."""
    early = workspace.prepass
    METER.grading(True)
    if share.step == WITNESSES:
        quiet = early.quiet(prover, [m for half in halves for m in half])
        mine = share.mine(quiet)
        progress(f"share        {len(mine)} of {len(quiet)} mutants without a witness")

        def witness(mutant: Mutant) -> None:
            path = prover.witness(mutant)
            progress(f"answered     {mutant.id} {'has a witness' if path else 'has none'}")

        _each(witness, mine, jobs, progress)
    else:
        open_ = []
        for half in halves:
            known = early.before_formal(prover, half)
            open_ += [m for m in half if m.id not in known]
        mine = share.mine(open_)
        progress(f"share        {len(mine)} of {len(open_)} mutants that are left to the solvers")

        def search(mutant: Mutant) -> None:
            rows.append(formal.grade(workspace, [mutant], 1)["mutants"][0])

        rows: list[dict] = []
        _each(search, mine, jobs, progress)
        METER.grading(False)
        killed = {r["id"] for r in rows if r["outcome"] == "killed"}
        progress(f"searched     {len(killed)} of {len(rows)} killed; the rest need proofs")
        by_id = {r["id"]: r for r in rows}

        def settle(mutant: Mutant) -> None:
            row = prover.settle(mutant, by_id[mutant.id])
            stopped = f", stopped by {row['stopped_by']}" if "stopped_by" in row else ""
            progress(f"answered     {mutant.id} {row['class']}{stopped}")

        _each(settle, [m for m in mine if m.id in by_id and m.id not in killed], jobs, progress)
    METER.grading(False)


def _each(
    do: Callable[[Mutant], None], mutants: list[Mutant], jobs: int, progress: Callable[[str], None]
) -> None:
    """A mutant that needs more memory than there is here is left to the run at the end."""

    def one(mutant: Mutant) -> None:
        try:
            do(mutant)
        except OutOfMemory as error:
            progress(f"left         {mutant.id}: {error}")

    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(one, mutants))
