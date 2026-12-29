"""One grade on several machines, for a design whose proofs take longer than one job may run.

What happens to a mutant depends on the mutant, the suite, the settings and the tools, and on no
other mutant. So the mutants can be shared. The work has two phases:

    golden    one coordinator. It checks the design itself, elaborates all mutants, and runs the
              whole simulation: the kills, the falsifier and the fast proofs of prepass.py. What it
              finds goes into ``sim_survivors.json`` in the folder with the answers.
    proofs    N workers side by side. Each reads that file and grades its share of the survivors.
              No worker elaborates the mutants together, and none runs the simulation.

A share writes no record. The record comes from a complete run at the end, which makes every
question itself and finds the answers in the store. It reads the same file. Of the simulation it
runs only the last step, which starts from the witnesses that the workers found. If a share did not
finish, that run does the rest. So how the work was shared changes what a grade costs, and not what
it says. The telemetry says how many machines there were and adds up their time.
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
from .prepass import SURVIVORS
from .tools import OutOfMemory

GOLDEN, PROOFS = "golden", "proofs"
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
    """``golden`` or ``proofs:3/8``."""
    if text == GOLDEN:
        return Share(GOLDEN)
    match = re.fullmatch(rf"{PROOFS}:(\d+)/(\d+)", text)
    if not match or not 1 <= int(match[1]) <= int(match[2]):
        raise ValueError(f"'{text}' is no share: golden or proofs:NUMBER/OF")
    return Share(PROOFS, int(match[1]), int(match[2]))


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
    open_ = [m for half in halves for m in early.survivors(prover, half)]
    everything = sum(map(len, halves))
    if share.step == GOLDEN:
        METER.grading(False)
        METER.early(early.seconds)
        progress(f"simulated    {everything - len(open_)} of {everything} killed; "
                 f"{len(open_)} survivors in {SURVIVORS}")  # fmt: skip
        return
    if not early.from_file:
        progress(f"note         there is no {SURVIVORS} of this run, so it was simulated here")
    mine = share.mine(open_)
    progress(f"share        {len(mine)} of {len(open_)} mutants that are left to the solvers")
    rows: dict[str, dict] = {}

    def search(mutant: Mutant) -> None:
        if early.is_quiet(mutant):
            prover.witness(mutant)
        row = early.hidden(prover, mutant)
        rows[mutant.id] = row or formal.grade(workspace, [mutant], 1)["mutants"][0]

    _each(search, mine, jobs, progress)
    METER.grading(False)
    killed = {name for name, row in rows.items() if row["outcome"] == "killed"}
    progress(f"searched     {len(killed)} of {len(rows)} killed; the rest need proofs")

    def settle(mutant: Mutant) -> None:
        row = prover.settle(mutant, rows[mutant.id])
        stopped = f", stopped by {row['stopped_by']}" if "stopped_by" in row else ""
        progress(f"answered     {mutant.id} {row['class']}{stopped}")

    _each(settle, [m for m in mine if m.id in rows and m.id not in killed], jobs, progress)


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
