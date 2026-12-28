"""What a run costs: the time of each solver job and the memory of each tool.

These numbers depend on the host, so they are never part of a digest. ``report.py`` puts them
into the attestation under the key ``telemetry``, which the digest leaves out.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterable


class Measured(subprocess.Popen):
    """A process that keeps the resource usage of itself and of the children it waited for."""

    usage: object | None = None

    def _try_wait(self, wait_flags: int) -> tuple[int, int]:
        """As in the standard library, with wait4 in place of waitpid."""
        try:
            pid, status, usage = os.wait4(self.pid, wait_flags)
        except ChildProcessError:
            return self.pid, 0
        if pid == self.pid:
            self.usage = usage
        return pid, status


def rss_mb(usage: object | None) -> float:
    """The peak resident memory in MB. macOS counts it in bytes, and Linux in kilobytes."""
    if usage is None:
        return 0.0
    unit = 1 if sys.platform == "darwin" else 1024
    return usage.ru_maxrss * unit / 2**20


class Meter:
    """The solver jobs and the largest tool process since ``start``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.start()

    def start(self) -> None:
        with self._lock:
            self._began = time.monotonic()
            self._jobs: list[float] = []
            self._peak = 0.0
            self._graded, self._grading = 0, 0.0
            self._won: dict[str, int] = {}
            self._cycles = 0
            self._early: dict[str, float] = {}
            self._opinions: dict[str, int] = {}
            self._since: float | None = None  # when the grading that still goes on began
            self._others: list[dict] = []  # what other machines measured, see shares.py

    def won(self, engine: str) -> None:
        """An engine of the portfolio had the answer first. On another host it may be another."""
        with self._lock:
            self._won[engine] = self._won.get(engine, 0) + 1

    def opinion(self, found: str, verdict: str) -> None:
        """rIC3 had an answer before the engines that decide were done, see engines.py."""
        kind = {"": "only_ric3", found: "agreed"}.get(verdict, "disagreed")
        with self._lock:
            self._opinions[kind] = self._opinions.get(kind, 0) + 1

    def job(self, seconds: float) -> None:
        with self._lock:
            self._jobs.append(seconds)

    def memory(self, usage: object | None) -> None:
        with self._lock:
            self._peak = max(self._peak, rss_mb(usage))

    def simulated(self, mutants: int, cycles: int) -> None:
        """``cycles`` is what each of these mutants ran."""
        with self._lock:
            self._cycles += mutants * cycles

    def early(self, seconds: dict[str, float]) -> None:
        """What the steps before the proofs took, see prepass.py."""
        with self._lock:
            self._early = dict(seconds)

    def graded(self, mutants: int, seconds: float) -> None:
        with self._lock:
            self._graded += mutants
            self._grading += seconds

    def grading(self, goes_on: bool) -> None:
        """The clock of the grading, for a share of a run that may be cut off at any time."""
        with self._lock:
            now = time.monotonic()
            if self._since is not None:
                self._grading += now - self._since
            self._since = now if goes_on else None

    def raw(self, step: str, workers: int) -> dict:
        """What this machine has measured so far, for the machine that writes the record."""
        with self._lock:
            now = time.monotonic()
            return {
                "step": step, "workers": workers, "wall_s": now - self._began,
                "grading_s": self._grading + (now - self._since if self._since else 0.0),
                "peak_rss_mb": self._peak, "jobs": self._jobs, "won": self._won,
                "opinions": self._opinions,
            }  # fmt: skip

    def absorb(self, others: list[dict]) -> None:
        """Take over what the machines that shared the proofs measured."""
        with self._lock:
            self._others += others
            for one in others:
                self._jobs += one["jobs"]
                self._peak = max(self._peak, one["peak_rss_mb"])
                self._grading += one["grading_s"]
                for mine, theirs in ((self._won, one["won"]), (self._opinions, one["opinions"])):
                    for name, count in theirs.items():
                        mine[name] = mine.get(name, 0) + count

    def _wall(self) -> dict:
        """With several machines, ``wall_s`` is the time of all of them added up, also where two
        did the same step. ``elapsed_s`` is what it takes if the shares of a step run together."""
        own = time.monotonic() - self._began
        if not self._others:
            return {"wall_s": round(own, 1)}
        steps: dict[str, float] = {}
        for one in self._others:
            steps[one["step"]] = max(steps.get(one["step"], 0.0), one["wall_s"])
        return {
            "wall_s": round(own + sum(one["wall_s"] for one in self._others), 1),
            "elapsed_s": round(own + sum(steps.values()), 1),
            "machines": 1 + len(self._others),
        }

    def summary(self, workers: int) -> dict:
        with self._lock:
            jobs = sorted(self._jobs)
            return {
                "peak_rss_mb": round(self._peak, 1),
                "solver_jobs": len(jobs),
                "solver_p50_p95_max_s": [round(percentile(jobs, q), 2) for q in (50, 95, 100)],
                "mutants_per_minute": round(60 * self._graded / self._grading, 1)
                if self._grading
                else 0.0,
                **self._wall(),
                "workers": workers,
                **({"simulated_cycles": self._cycles} if self._cycles else {}),
                **({"before_the_proofs_s": self._early} if self._early else {}),
                **(
                    {"second_opinion": dict(sorted(self._opinions.items()))}
                    if self._opinions
                    else {}
                ),
                **({"settled_by_engine": dict(sorted(self._won.items()))} if self._won else {}),
            }


def percentile(ordered: Iterable[float], q: int) -> float:
    """The nearest-rank percentile of sorted values: a value that did occur."""
    values = list(ordered)
    return values[max(0, -(-len(values) * q // 100) - 1)] if values else 0.0


METER = Meter()
