"""Run the external tools and read their results."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from . import answers
from .meter import METER, Measured
from .salt import tool_environment

VERSION_COMMANDS = {
    "verilator": ["verilator", "--version"],
    "yosys": ["yosys", "-V"],
    "sby": ["sby", "--version"],
    "z3": ["z3", "--version"],
    "bitwuzla": ["bitwuzla", "--version"],
    "boolector": ["boolector", "--version"],
    "yices": ["yices-smt2", "--version"],
    "cvc5": ["cvc5", "--version"],
    "sv2v": ["sv2v", "--version"],
    "slang": ["slang", "--version"],
    "rIC3": ["rIC3", "--version"],
}
REQUIRED = ("verilator", "yosys", "sby")


class ToolError(RuntimeError):
    """A tool is missing or did not run. This is never a verdict on the design."""


class OutOfMemory(ToolError, MemoryError):
    """The system or the tool itself stopped a solver for lack of memory."""


_NO_MEMORY = re.compile(r"returncode=(?:-9|137)\b|std::bad_alloc|\bMemoryError\b|[Oo]ut of memory")
JOB_MEMORY = 4 * 2**30  # what one solver may need
GRACE = 120  # seconds after its own time limit in which SBY has to end


def default_jobs() -> int:
    """How many solvers may run at once: one for each core and for each 4 GB of memory."""
    try:
        memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError):
        memory = 2 * JOB_MEMORY
    return max(1, min(os.cpu_count() or 1, round(memory / JOB_MEMORY)))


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


# Another engine had the answer first. This is no result of any kind.
STOPPED = SbyResult("STOPPED", (), (), {}, "stopped, because another engine had the answer")


def run(command: list[str], cwd: Path, timeout: float | None = None) -> tuple[int, str]:
    """Run a command and return its exit code with stdout and stderr together."""
    try:
        with Measured(
            command, cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", env=tool_environment(),
        ) as process:  # fmt: skip
            try:
                output, _ = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired as error:
                raise ToolError(f"'{command[0]}' did not finish in {timeout} s") from error
            finally:
                if process.returncode is None:
                    process.kill()
    except FileNotFoundError as error:
        raise ToolError(f"'{command[0]}' is not on PATH") from error
    METER.memory(process.usage)
    return process.returncode, output


@cache
def slang_reader() -> str:
    """How this Yosys reads SystemVerilog: "plugin" or "built-in".

    Yosys 0.67 and later can have read_slang built in. The plugin is preferred
    if both exist, because only the plugin has the --formal option.
    """
    if run(["yosys", "-q", "-p", "plugin -i slang; help read_slang"], Path.cwd(), 60)[0] == 0:
        return "plugin"
    code, output = run(["yosys", "-p", "help read_slang"], Path.cwd(), 60)
    if code == 0 and "read_slang [options]" in output:
        return "built-in"
    raise ToolError(
        "this Yosys cannot read SystemVerilog: it has no slang plugin and no built-in read_slang "
        "(Yosys 0.67 or later, or OSS CAD Suite)"
    )


def read_slang() -> list[str]:
    """The start of a Yosys script that reads a design with its assertions."""
    if slang_reader() == "plugin":
        return ["plugin", "-i", "slang;", "read_slang", "--formal"]
    # The same macros as --formal: FORMAL is defined and SYNTHESIS is not.
    return ["read_slang", "--no-synthesis-define", "-D", "FORMAL"]


def versions(engines: tuple[str, ...]) -> dict[str, str]:
    """Return the version line of each tool that a run uses."""
    solvers = {word for engine in engines for word in engine.split() if word in VERSION_COMMANDS}
    found = {}
    for name in (*REQUIRED, *sorted(solvers)):
        found[name] = version(name)
    return found


@cache
def _known_version(name: str) -> str:
    return version(name)


def versions_of_job(text: str) -> str:
    """The versions of the tools that the text of an SBY job names, for answers.py."""
    names = {"yosys", "sby", *(word for word in text.split() if word in VERSION_COMMANDS)}
    return "; ".join(_known_version(name) for name in sorted(names))


def version(name: str) -> str:
    command = VERSION_COMMANDS[name]
    if shutil.which(command[0]) is None:
        raise ToolError(f"'{command[0]}' is not on PATH")
    code, output = run(command, Path.cwd(), timeout=60)
    lines = output.strip().splitlines()
    if code != 0 or not lines:
        raise ToolError(f"cannot read the version of '{name}'")
    return lines[0].strip()


# "Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/bin/clang++ 21.1.8)"
_YOSYS_BUILD = re.compile(r"(Yosys \S+ \(git sha1 [0-9a-f]+), .*\)")


def without_build_host(version_line: str) -> str:
    """A version line without the compiler and the path that Yosys was built with.

    The release and the source commit stay. Any other line is returned unchanged.
    """
    match = _YOSYS_BUILD.fullmatch(version_line)
    return f"{match[1]})" if match else version_line


def run_sby(job: str, cwd: Path, stop: threading.Event | None = None) -> SbyResult:
    """Run ``<job>.sby`` in ``cwd``. SBY writes its results to the directory ``<job>``.

    SBY keeps the time limit in the job. If it does not end by itself, it is stopped here. It is
    also stopped when ``stop`` is set, for example because another engine has the answer.
    """
    if stop and stop.is_set():
        return STOPPED
    store = answers.STORE
    if store and (output := store.recall(job, cwd)) is not None:
        return read_sby(cwd / job, output)
    limit = re.search(r"^timeout (\d+)$", (cwd / f"{job}.sby").read_text("utf-8"), re.MULTILINE)
    began = time.monotonic()
    try:
        process = Measured(
            ["sby", "-f", f"{job}.sby"], cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", env=tool_environment(),
        )  # fmt: skip
    except FileNotFoundError as error:
        raise ToolError("'sby' is not on PATH") from error
    try:
        output = _wait(process, int(limit[1]) + GRACE if limit else None, stop)
    except subprocess.TimeoutExpired:
        process.terminate()  # SBY then stops the solvers that it started
        try:
            process.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
        if stop and stop.is_set():
            return STOPPED
        return SbyResult("TIMEOUT", (), (), {}, "stopped after the time limit")
    except BaseException:
        process.terminate()
        raise
    finally:
        METER.job(time.monotonic() - began)
        METER.memory(process.usage)
    if _NO_MEMORY.search(output):
        raise OutOfMemory(f"not enough memory for {job}; use fewer workers")
    if store:
        store.keep(job, cwd, output)
    return read_sby(cwd / job, output)


def _wait(
    process: subprocess.Popen, seconds: float | None, stop: threading.Event | None
) -> str:  # fmt: skip
    """The output of a process. TimeoutExpired if the time is over or ``stop`` is set."""
    if stop is None:
        return process.communicate(timeout=seconds)[0]
    end = time.monotonic() + seconds if seconds else float("inf")
    while True:
        try:
            return process.communicate(timeout=0.1)[0]
        except subprocess.TimeoutExpired:
            if stop.is_set() or time.monotonic() > end:
                raise


_FAILED = re.compile(
    r"^(?:SBY .*summary:)?\s+failed assertion (\S+) at (\S+) step (\d+)", re.MULTILINE
)
_PROVED = re.compile(r"^Proved output +(\d+) in frame", re.MULTILINE)
_ERROR = re.compile(r"(?:ERROR|error): .*")


def read_sby(workdir: Path, output: str) -> SbyResult:
    status_file = workdir / "status"
    words = status_file.read_text().split() if status_file.is_file() else []
    status = words[0] if words else "ERROR"
    # The summary of SBY ends after 5 traces, and after 5 assertions of a trace. A job with
    # --keep-going asks for every false assertion. They are all in the file that is named like the
    # status. Any other job keeps to the summary, as each attestation since 0.3.0 does.
    job, whole = workdir / "config.sby", workdir / status
    if job.is_file() and "--keep-going" in job.read_text(encoding="utf-8") and whole.is_file():
        output += "\n" + whole.read_text(encoding="utf-8")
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


def proven_outputs(workdir: Path) -> set[str]:
    """The assertions that abc pdr proved in a job, also if the job ended without a result.

    An assertion that is in the design more than once is proven only if every copy is.
    """
    log, witness = workdir / "engine_0" / "logfile.txt", workdir / "model" / "design_aiger.ywa"
    if not (log.is_file() and witness.is_file()):
        return set()
    done = {int(m[1]) for m in _PROVED.finditer(log.read_text(encoding="utf-8"))}
    names = [leaf(path[-1]) for path in json.loads(witness.read_text("utf-8"))["asserts"]]
    return set(names) - {name for number, name in enumerate(names) if number not in done}


def leaf(name: str) -> str:
    """'dut.\\u_chk.a_ok' -> 'a_ok'"""
    return name.rsplit(".", 1)[-1].lstrip("\\")
