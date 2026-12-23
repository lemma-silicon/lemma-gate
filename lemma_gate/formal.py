"""Formal checks of the golden RTL, and grading of mutants, with SymbiYosys."""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import lowering, ports
from .config import Config, ConfigError
from .mutate import Mutant
from .tools import SbyResult, ToolError, read_slang, run, run_sby

MARKER = ".lemma-gate"
RESET_ENVIRONMENT = "lemma_reset_env"
CONVERTED = "lemma_rtl.v"  # the RTL after sv2v, with frontend: verilog


class Workspace:
    """The output directory: staged sources, SBY jobs and their results.

    Every tool runs on the staged copies, with paths relative to this
    directory. So each job can be replayed from here with one command.
    """

    def __init__(self, config: Config, path: Path):
        self.config = config
        self.path = path.resolve()
        self.expected_assertions: set[str] = set()
        self.triggers: set[str] = set()
        self._sva: dict[str, str] = {}
        self._create()
        for source in (*config.rtl, *config.headers):
            self._write(f"src/{config.name(source)}", source.read_text(encoding="utf-8"))
        for source in config.sva:
            self.add_sva(config.name(source), source.read_text(encoding="utf-8"))
        if config.reset:
            self._write(f"src/{RESET_ENVIRONMENT}.sv", _reset_environment(config))
        self._rtl = [config.name(p) for p in config.rtl]
        if config.frontend == "verilog":
            # sv2v resolves packages away, and the checkers may still import them.
            packages = [
                config.name(p) for p in config.rtl
                if ports.is_package_file(p.read_text(encoding="utf-8"))
            ]  # fmt: skip
            self._rtl = [*packages, CONVERTED]
            error = self._convert(f"src/{CONVERTED}")
            if error:
                raise ToolError(f"sv2v cannot convert the RTL: {error}")

    def _convert(self, target: str, mutant: Mutant | None = None, source: str = "") -> str:
        """Write the RTL as plain Verilog to ``target``. Return an error, or ""."""
        config = self.config
        command = ["sv2v", f"--write={self.path / target}"]
        command += [f"-D{k}={v}" if v else f"-D{k}" for k, v in sorted(config.defines.items())]
        folders = {Path(config.name(h)).parent.as_posix() for h in config.headers}
        command += [f"-I{folder}" for folder in sorted(folders)]
        for path in config.rtl:
            name = config.name(path)
            command.append(source if mutant and name == mutant.file else name)
        (self.path / target).parent.mkdir(parents=True, exist_ok=True)
        code, output = run(command, self.path / "src", timeout=config.mutation.timeout)
        return "" if code == 0 else (output.strip().splitlines() or ["no message"])[0]

    def _create(self) -> None:
        if self.path.exists():
            if any(self.path.iterdir()) and not (self.path / MARKER).is_file():
                raise ConfigError(f"{self.path} is not empty and was not made by lemma-gate")
            shutil.rmtree(self.path)
        self.path.mkdir(parents=True)
        self._write(MARKER, "")
        self._write(".gitignore", "*\n")

    def _write(self, name: str, text: str) -> None:
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def add_sva(self, name: str, text: str) -> None:
        """Lower one SVA file and stage it, replacing a file with the same name."""
        self._sva[name] = text
        lowered = [(n, lowering.lower(t, n)) for n, t in self._sva.items()]
        self.expected_assertions = {a for _, item in lowered for a in item.assertions}
        self.triggers = {t for _, item in lowered for t in item.triggers}
        for staged, item in lowered:
            self._write(f"src/{staged}", item.text)

    def add_proposal(self, name: str, text: str) -> Path:
        """Stage SVA that is not in the config. Return the file with the original text."""
        self.add_sva(name, text)
        self._write(f"proposal/{name}", text)
        return self.path / "proposal" / name

    # ------------------------------------------------------------------- Jobs

    def _script(self) -> list[str]:
        config = self.config
        words = [*read_slang(), "--top", config.top, *ports.arguments(config)]
        words += self.job_sources()
        return [*" ".join(words).split("; "), f"prep -top {config.top}"]

    def job_sources(self) -> list[str]:
        """The sources of a job, in the order in which they are read."""
        reset = [f"{RESET_ENVIRONMENT}.sv"] if self.config.reset else []
        return [*self._rtl, *self._sva, *reset]

    def job_files(self, mutant: Mutant | None) -> list[tuple[str, str]]:
        """(name inside the job, path from this directory) of every staged source."""
        names = [*self._rtl, *(self.config.name(p) for p in self.config.headers), *self._sva]
        if self.config.reset:
            names.append(f"{RESET_ENVIRONMENT}.sv")
        files = {name: f"src/{name}" for name in names}
        if mutant and self.config.frontend == "verilog":
            files[CONVERTED] = f"mutants/{mutant.id}.v"
        elif mutant:
            files[mutant.file] = f"mutants/{mutant.id}.sv"
        return list(files.items())

    def write_job(self, job: str, mode: str, engine: str, mutant: Mutant | None = None) -> None:
        config = self.config
        options = [f"mode {mode}"]
        if mode != "prove" or "smtbmc" in engine:
            options.append(f"depth {config.formal.depth}")
        options.append(f"timeout {config.mutation.timeout if mutant else config.formal.timeout}")
        sections = {
            "options": options,
            "engines": [engine],
            "script": self._script(),
            "files": [f"{name} {path}" for name, path in self.job_files(mutant)],
        }
        self.write_sections(job, sections)

    def write_sections(self, job: str, sections: dict[str, list[str]]) -> None:
        text = "\n".join(f"[{k}]\n" + "\n".join(v) + "\n" for k, v in sections.items())
        self._write(f"{job}.sby", text)

    def write_mutant(self, mutant: Mutant) -> None:
        original = next(p for p in self.config.rtl if self.config.name(p) == mutant.file)
        text = mutant.apply(original.read_text(encoding="utf-8"))
        self._write(f"mutants/{mutant.id}.sv", text)
        if self.config.frontend == "verilog":
            error = self._convert(f"mutants/{mutant.id}.v", mutant, f"../mutants/{mutant.id}.sv")
            if error:
                raise ToolError(f"sv2v cannot convert mutant {mutant.id}: {error}")
        self.write_job(f"mutants/{mutant.id}", "bmc", self.config.formal.bmc_engine, mutant)

    def netlist(self, file: str, text: str, tag: str) -> str | None:
        """Hash of the elaborated RTL with ``file`` replaced by ``text``, or None.

        The hash covers every cell and wire, without source locations. Two equal
        hashes mean the same circuit. The files are removed again, because they
        would show which mutants exist.
        """
        config = self.config
        folder = f"elaborate/{tag}"
        source = f"../{folder}/{Path(file).name}"
        self._write(f"{folder}/{Path(file).name}", text)
        try:
            if config.frontend == "verilog":
                mutant = Mutant("", file, 0, 0, "", "", "", 0, 0, "")
                if self._convert(f"{folder}/{CONVERTED}", mutant, source):
                    return None
                files = [f"../{folder}/{CONVERTED}" if n == CONVERTED else n for n in self._rtl]
            else:
                files = [source if name == file else name for name in self._rtl]
            words = [*read_slang(), "--top", config.top, *ports.arguments(config), *files]
            steps = [
                " ".join(words), f"prep -top {config.top}", "setattr -unset src *",
                "setattr -mod -unset src *", f"write_rtlil ../{folder}/netlist.il",
            ]  # fmt: skip
            command = ["yosys", "-q", "-p", "; ".join(steps)]
            code, _ = run(command, self.path / "src", timeout=config.mutation.timeout)
            if code != 0:
                return None
            netlist = (self.path / folder / "netlist.il").read_text(encoding="utf-8")
        finally:
            shutil.rmtree(self.path / folder)
        # Generated names hold the path of the file, and yosys counts its own objects.
        return hashlib.sha256(netlist.replace(f"../{folder}/", "").encode()).hexdigest()


def _reset_environment(config: Config) -> str:
    """The one assumption that lemma-gate adds: reset is active in the first cycle.

    A commercial tool gets this from its own reset command. The file is part of
    the harness and is not a deliverable.
    """
    assert config.reset is not None
    active = "!rst" if config.reset.active == "low" else "rst"
    return f"""// Generated by lemma-gate. Reset is active in the first cycle, then free.
module {RESET_ENVIRONMENT} (input logic clk, input logic rst);
  logic first = 1'b1;
  always @(posedge clk) first <= 1'b0;
  lemma_reset_first: assume property (@(posedge clk) (!first || {active}));
endmodule
bind {config.top} {RESET_ENVIRONMENT} u_{RESET_ENVIRONMENT} (
  .clk({config.clock}), .rst({config.reset.signal}));
"""


# -------------------------------------------------------------------- Golden RTL


def check_golden(workspace: Workspace, jobs: int) -> dict:
    """Soundness (BMC and an unbounded proof) and non-vacuity of the golden RTL."""
    formal = workspace.config.formal
    engines = {
        "bmc": formal.bmc_engine,
        "prove": formal.prove_engine,
        "cover": formal.cover_engine,
    }
    for mode, engine in engines.items():
        workspace.write_job(f"golden_{mode}", mode, engine)
    with ThreadPoolExecutor(jobs) as pool:
        runs = pool.map(lambda mode: run_sby(f"golden_{mode}", workspace.path), engines)
        results = dict(zip(engines, runs, strict=True))
    return {
        "soundness": judge_soundness(
            results["bmc"], results["prove"], workspace.expected_assertions
        ),
        "non_vacuity": judge_vacuity(
            results["cover"], workspace.triggers, set(formal.required_covers)
        ),
    }


def judge_soundness(bmc: SbyResult, prove: SbyResult, expected: set[str]) -> dict:
    """PASS only if every written assertion was elaborated, checked and proven."""
    missing = sorted(expected - set(bmc.assertions))
    reasons = []
    if not expected:
        reasons.append("the SVA files contain no concurrent assertion")
    if missing and bmc.status != "ERROR":
        reasons.append("not elaborated (is the checker bound?): " + ", ".join(missing))
    for mode, result in (("bmc", bmc), ("prove", prove)):
        if result.status != "PASS":
            detail = ", ".join(f"{f.assertion} at step {f.step}" for f in result.failures)
            reasons.append(f"{mode}: {result.status} {detail or result.message}".strip())
    return {
        "status": "FAIL" if reasons else "PASS",
        "reasons": reasons,
        "bmc": bmc.status,
        "prove": prove.status,
        "assertions": list(bmc.assertions),
        "failures": [
            {"mode": mode, "assertion": f.assertion, "location": f.location, "step": f.step}
            for mode, result in (("bmc", bmc), ("prove", prove))
            for f in result.failures
        ],
    }


def judge_vacuity(cover: SbyResult, triggers: set[str], required: set[str]) -> dict:
    """PASS only if every cover and every implication trigger was reached."""
    unreached = sorted(name for name, reached in cover.covers.items() if not reached)
    missing = sorted((triggers | required) - set(cover.covers))
    reasons = []
    if cover.status not in ("PASS", "FAIL"):
        reasons.append(f"cover: {cover.status} {cover.message}".strip())
    else:
        if not cover.covers:
            reasons.append("there is no cover property and no implication, so nothing shows "
                           "that the assertions are exercised")  # fmt: skip
        if unreached:
            reasons.append("unreachable: " + ", ".join(unreached))
        if missing:
            reasons.append("required but not found: " + ", ".join(missing))
        if cover.status == "FAIL" and not reasons:
            reasons.append("cover: FAIL")
    return {
        "status": "FAIL" if reasons else "PASS",
        "reasons": reasons,
        "covers": cover.covers,
        "required": sorted(required),
    }


# ----------------------------------------------------------------------- Mutants


def triage(
    workspace: Workspace, mutants: Iterable[Mutant], jobs: int
) -> tuple[list[Mutant], list[Mutant], list[Mutant]]:
    """Split mutants into (valid, stillborn, inactive).

    A stillborn mutant does not elaborate. An inactive one gives exactly the
    netlist of the design, for example because it is in a generate branch that
    these parameters switch off. Neither says anything about the assertions.
    """
    mutants = list(mutants)
    sources = {
        workspace.config.name(p): p.read_text(encoding="utf-8") for p in workspace.config.mutated
    }
    with ThreadPoolExecutor(jobs) as pool:
        golden = dict(
            zip(
                sources,
                pool.map(
                    lambda item: workspace.netlist(item[1][0], item[1][1], f"golden{item[0]}"),
                    enumerate(sources.items()),
                ),
                strict=True,
            )
        )
        if None in golden.values():
            raise ToolError("the RTL does not elaborate, so no mutant can be graded")
        found = list(
            pool.map(lambda m: workspace.netlist(m.file, m.apply(sources[m.file]), m.id), mutants)
        )
    valid, stillborn, inactive = [], [], []
    for mutant, netlist in zip(mutants, found, strict=True):
        if netlist is None:
            stillborn.append(mutant)
        else:
            (inactive if netlist == golden[mutant.file] else valid).append(mutant)
    return valid, stillborn, inactive


def grade(workspace: Workspace, mutants: Iterable[Mutant], jobs: int) -> dict:
    """Run every mutant. Only a counterexample to an assertion of the SVA files is a kill.

    An assertion inside the RTL does not count: it is not part of what is graded.
    """
    mutants = list(mutants)

    def one(mutant: Mutant) -> dict:
        workspace.write_mutant(mutant)
        result = run_sby(f"mutants/{mutant.id}", workspace.path)
        killers = {f.assertion for f in result.failures} & workspace.expected_assertions
        killed = result.status == "FAIL" and bool(killers)
        outcome = "killed" if killed else "survived" if result.status == "PASS" else "unresolved"
        return {
            "id": mutant.id,
            "file": mutant.file,
            "line": mutant.line,
            "column": mutant.column,
            "operator": mutant.category,
            "original": mutant.original,
            "replacement": mutant.replacement,
            "outcome": outcome,
            "engine_status": result.status,
            "killed_by": sorted(killers),
        }

    with ThreadPoolExecutor(jobs) as pool:
        results = list(pool.map(one, mutants))
    if results and all(r["engine_status"] == "ERROR" for r in results):
        raise ToolError("every mutant run ended in a tool error; see mutants/*/logfile.txt")
    killed = sum(r["outcome"] == "killed" for r in results)
    return {
        "total": len(results),
        "killed": killed,
        "kill_rate": round(killed / len(results), 4) if results else 0.0,
        "mutants": results,
    }
