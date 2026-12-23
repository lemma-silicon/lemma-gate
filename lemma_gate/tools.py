"""Run the external tools and read their results."""

from __future__ import annotations

import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

VERSION_COMMANDS = {
    "verilator": ["verilator", "--version"],
    "yosys": ["yosys", "-V"],
    "sby": ["sby", "--version"],
    "z3": ["z3", "--version"],
    "bitwuzla": ["bitwuzla", "--version"],
    "boolector": ["boolector", "--version"],
    "yices": ["yices-smt2", "--version"],
    "cvc5": ["cvc5", "--version"],
}
REQUIRED = ("verilator", "yosys", "sby")


class ToolError(RuntimeError):
    """A tool is missing or did not run. This is never a verdict on the design."""


@dataclass(frozen=True)
class Failure:
    assertion: str
    location: str
    step: int


@dataclass(frozen=True)
class SbyResult:
    status: str  # PASS | FAIL | UNKNOWN | TIMEOUT | ERROR
    failures: tuple[Failure, ...]
    assertions: tuple[str, ...]  # every assertion that was elaborated
    covers: dict[str, bool]  # every elaborated cover: was it reached?
    message: str  # first error line, if any


def run(command: list[str], cwd: Path, timeout: float | None = None) -> tuple[int, str]:
    """Run a command and return its exit code with stdout and stderr together."""
    try:
        done = subprocess.run(
            command, cwd=cwd, timeout=timeout, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", check=False,
        )  # fmt: skip
    except FileNotFoundError as error:
        raise ToolError(f"'{command[0]}' is not on PATH") from error
    except subprocess.TimeoutExpired as error:
        raise ToolError(f"'{command[0]}' did not finish in {timeout} s") from error
    return done.returncode, done.stdout


def versions(engines: tuple[str, ...]) -> dict[str, str]:
    """Return the version line of each tool that a run uses."""
    solvers = {word for engine in engines for word in engine.split() if word in VERSION_COMMANDS}
    found = {}
    for name in (*REQUIRED, *sorted(solvers)):
        command = VERSION_COMMANDS[name]
        if shutil.which(command[0]) is None:
            raise ToolError(f"'{command[0]}' is not on PATH")
        code, output = run(command, Path.cwd(), timeout=60)
        lines = output.strip().splitlines()
        if code != 0 or not lines:
            raise ToolError(f"cannot read the version of '{name}'")
        found[name] = lines[0].strip()
    return found


def run_sby(job: str, cwd: Path) -> SbyResult:
    """Run ``<job>.sby`` in ``cwd``. SBY writes its results to the directory ``<job>``."""
    _, output = run(["sby", "-f", f"{job}.sby"], cwd)
    return read_sby(cwd / job, output)


_FAILED = re.compile(r"summary:\s+failed assertion (\S+) at (\S+) step (\d+)")
_ERROR = re.compile(r"(?:ERROR|error): .*")


def read_sby(workdir: Path, output: str) -> SbyResult:
    status_file = workdir / "status"
    words = status_file.read_text().split() if status_file.is_file() else []
    status = words[0] if words else "ERROR"
    failures = {Failure(leaf(m[1]), m[2], int(m[3])) for m in _FAILED.finditer(output)}

    assertions, covers = set(), {}
    report = workdir / f"{workdir.name}.xml"
    if report.is_file():
        for case in ET.parse(report).getroot().iter("testcase"):
            name = leaf(case.get("id") or "")
            if case.get("type") == "ASSERT":
                assertions.add(name)
            elif case.get("type") == "COVER":
                reached = case.find("failure") is None and case.find("skipped") is None
                covers[name] = covers.get(name, True) and reached
    error = _ERROR.search(output)
    return SbyResult(
        status=status,
        failures=tuple(sorted(failures, key=lambda f: (f.step, f.assertion))),
        assertions=tuple(sorted(assertions)),
        covers=dict(sorted(covers.items())),
        message=error.group().strip() if error else "",
    )


def leaf(name: str) -> str:
    """'dut.\\u_chk.a_ok' -> 'a_ok'"""
    return name.rsplit(".", 1)[-1].lstrip("\\")
