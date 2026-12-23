"""Formal checks of the golden RTL, and grading of mutants, with SymbiYosys."""

from __future__ import annotations

import shutil
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import lowering
from .config import Config, ConfigError
from .mutate import Mutant
from .tools import SbyResult, ToolError, run, run_sby

MARKER = ".lemma-gate"
RESET_ENVIRONMENT = "lemma_reset_env"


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
        words = ["read_slang", "--formal", "--top", config.top]
        for key, value in sorted(config.defines.items()):
            words += ["-D", f"{key}={value}" if value else key]
        for directory in sorted({Path(config.name(h)).parent.as_posix() for h in config.headers}):
            words += ["-I", directory]
        words += [config.name(p) for p in config.rtl] + list(self._sva)
        if config.reset:
            words.append(f"{RESET_ENVIRONMENT}.sv")
        return ["plugin -i slang", " ".join(words), f"prep -top {config.top}"]

    def _files(self, mutant: Mutant | None) -> list[tuple[str, str]]:
        """(name inside the job, path from this directory) of every staged source."""
        names = [self.config.name(p) for p in (*self.config.rtl, *self.config.headers)]
        names += list(self._sva)
        if self.config.reset:
            names.append(f"{RESET_ENVIRONMENT}.sv")
        files = {name: f"src/{name}" for name in names}
        if mutant:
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
            "files": [f"{name} {path}" for name, path in self._files(mutant)],
        }
        text = "\n".join(f"[{k}]\n" + "\n".join(v) + "\n" for k, v in sections.items())
        self._write(f"{job}.sby", text)

    def write_mutant(self, mutant: Mutant) -> None:
        original = next(p for p in self.config.rtl if self.config.name(p) == mutant.file)
        text = mutant.apply(original.read_text(encoding="utf-8"))
        self._write(f"mutants/{mutant.id}.sv", text)
        self.write_job(f"mutants/{mutant.id}", "bmc", self.config.formal.bmc_engine, mutant)

    def elaborates(self, mutant: Mutant) -> bool:
        """True if Yosys can build the mutated design. The mutated file is removed again."""
        name = f"elaborate/{mutant.id}.sv"
        original = next(p for p in self.config.rtl if self.config.name(p) == mutant.file)
        self._write(name, mutant.apply(original.read_text(encoding="utf-8")))
        script = self._script()[1:]
        words = script[0].split()
        words = [f"../elaborate/{mutant.id}.sv" if w == mutant.file else w for w in words]
        try:
            command = ["yosys", "-q", "-m", "slang", "-p", "; ".join([" ".join(words), script[1]])]
            code, _ = run(command, self.path / "src", timeout=self.config.mutation.timeout)
        finally:
            (self.path / name).unlink()
        return code == 0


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


def split_stillborn(
    workspace: Workspace, mutants: Iterable[Mutant], jobs: int
) -> tuple[list[Mutant], list[Mutant]]:
    """Separate the mutants that elaborate from those that do not."""
    mutants = list(mutants)
    with ThreadPoolExecutor(jobs) as pool:
        verdicts = list(pool.map(workspace.elaborates, mutants))
    valid = [m for m, ok in zip(mutants, verdicts, strict=True) if ok]
    return valid, [m for m, ok in zip(mutants, verdicts, strict=True) if not ok]


def grade(workspace: Workspace, mutants: Iterable[Mutant], jobs: int) -> dict:
    """Run every mutant. Only a counterexample to an assertion counts as a kill."""
    mutants = list(mutants)

    def one(mutant: Mutant) -> dict:
        workspace.write_mutant(mutant)
        result = run_sby(f"mutants/{mutant.id}", workspace.path)
        killed = result.status == "FAIL" and bool(result.failures)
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
            "killed_by": sorted({f.assertion for f in result.failures}),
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
