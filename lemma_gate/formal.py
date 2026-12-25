"""Formal checks of the golden RTL, and grading of mutants, with SymbiYosys."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from . import history, lowering, ports
from .classes import OPERATOR
from .config import Config, ConfigError
from .mutate import Mutant
from .tools import SbyResult, ToolError, proven_outputs, read_slang, run, run_sby

MARKER = ".lemma-gate"
RESET_ENVIRONMENT = "lemma_reset_env"
_NO_RESULT = ("TIMEOUT", "UNKNOWN")
# What no assertion, cover or assumption reads is cut out. Without this, the outputs keep it.
SLICE = ["flatten", "delete -output o:*", "opt_clean -purge"]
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
        self.proven: set[str] = set()  # groups with an unbounded proof, see check_golden
        self.refuted: list[dict] = []  # found by a proof that check_golden made apart
        self._assertions: dict[str, set[str]] = {}  # of each SVA file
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
        self._assertions = {n: set(item.assertions) for n, item in lowered}
        self.expected_assertions = set().union(*self._assertions.values())
        self.triggers = {t for _, item in lowered for t in item.triggers}
        for staged, item in lowered:
            self._write(f"src/{staged}", item.text)

    def add_proposal(self, name: str, text: str) -> Path:
        """Stage SVA that is not in the config. Return the file with the original text."""
        self.add_sva(name, text)
        self._write(f"proposal/{name}", text)
        return self.path / "proposal" / name

    # ----------------------------------------------------------- Unbounded proofs

    def proof_groups(self) -> dict[str, str]:
        """{job: SVA file}. Each SVA file gets a proof, so that one cannot slow down another.

        The first job also holds every assertion that is in no SVA file, but in the RTL.
        """
        files = [n for n, names in self._assertions.items() if names] or [""]
        return {"golden_prove" + f"_{k}" * (k > 0): name for k, name in enumerate(files)}

    def in_group(self, job: str, checked: set[str]) -> set[str]:
        """The assertions of a job, out of all those that BMC has ``checked``."""
        groups = self.proof_groups()
        if job != "golden_prove":
            return self._assertions[groups[job]]
        others = [self._assertions[f] for j, f in groups.items() if j != job]
        return (checked | self.expected_assertions) - set().union(*others)

    def proof_scope(self, job: str) -> list[str]:
        """The commands that leave the assertions of a job, and no other."""
        groups = self.proof_groups()
        if job != "golden_prove":
            return only(self._assertions[groups[job]])
        others = sorted(set().union(*(self._assertions[f] for j, f in groups.items() if j != job)))
        return [f"chformal -assert -remove {select(others)}"] if others else []

    # ------------------------------------------------------------------- Jobs

    def _script(self) -> list[str]:
        config = self.config
        words = [*read_slang(), "--top", config.top, *ports.arguments(config)]
        words += self.job_sources()
        return [*" ".join(words).split("; "), f"prep -top {config.top}"]

    def job_sources(self, sva: bool = True) -> list[str]:
        """The sources of a job, in the order in which they are read."""
        if not sva:
            return list(self._rtl)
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

    def write_job(
        self,
        job: str,
        mode: str,
        engine: str,
        mutant: Mutant | None = None,
        extra: Iterable[str] = (),
        timeout: int = 0,
    ) -> None:
        config = self.config
        timeout = timeout or (config.mutation if mutant else config.formal).timeout
        options = [f"mode {mode}"]
        if mode != "prove" or "smtbmc" in engine:
            options.append(f"depth {config.formal.depth}")
        options.append(f"timeout {timeout}")
        script = [*self._script(), *extra]
        if mode == "cover" and config.mutation.cone_slicing:
            # Nobody reads the trace of a cover, and on a large design it takes longer to write
            # than to find.
            options.append("vcd off")
            script += SLICE
        if mode == "prove":
            # ABC cannot read an x, for example from a select that is out of range. In a proof
            # such a bit can have any value in any cycle.
            script += ["techmap t:$shiftx", "setundef -anyseq"]
        files = [f"{name} {path}" for name, path in self.job_files(mutant)]
        if mode == "prove" and config.formal.history_registers:
            files = [f"history.json {self._with_history(job, script)}"]
            script = ["read_json history.json", f"prep -top {config.top}"]
        sections = {"options": options, "engines": [engine], "script": script, "files": files}
        self.write_sections(job, sections)

    def _with_history(self, job: str, script: list[str]) -> str:
        """Write the design with history registers as JSON. Return its path."""
        name, top = f"history/{job}.json", self.config.top
        (self.path / "history").mkdir(exist_ok=True)
        steps = [*script, "flatten", "opt_clean", f"write_json ../{name}"]
        command = ["yosys", "-q", "-p", "; ".join(steps)]
        code, output = run(command, self.path / "src", timeout=self.config.formal.timeout)
        if code != 0:
            raise ToolError(f"no netlist for {job}: {output.strip()[-300:]}")
        netlist = json.loads((self.path / name).read_text(encoding="utf-8"))
        module = history.add(netlist["modules"][top], self.config)
        self._write(name, json.dumps({"modules": {top: module}}))
        return name

    def write_sections(self, job: str, sections: dict[str, list[str]]) -> None:
        text = "\n".join(f"[{k}]\n" + "\n".join(v) + "\n" for k, v in sections.items())
        self._write(f"{job}.sby", text)

    def drop_models(self, job: str) -> None:
        """Remove what a finished job can make again. On a large design it is 100 MB for each."""
        for part in ("model", "src"):
            shutil.rmtree(self.path / job / part, ignore_errors=True)
        for netlist in (self.path / job).parent.glob(f"{Path(job).name}*.json"):
            netlist.unlink()

    def write_mutant(self, mutant: Mutant) -> None:
        original = next(p for p in self.config.rtl if self.config.name(p) == mutant.file)
        text = mutant.apply(original.read_text(encoding="utf-8"))
        self._write(f"mutants/{mutant.id}.sv", text)
        if self.config.frontend == "verilog":
            error = self._convert(f"mutants/{mutant.id}.v", mutant, f"../mutants/{mutant.id}.sv")
            if error:
                raise ToolError(f"sv2v cannot convert mutant {mutant.id}: {error}")
        extra = SLICE if self.config.mutation.cone_slicing else []
        self.write_job(f"mutants/{mutant.id}", "bmc", self.config.formal.bmc_engine, mutant, extra)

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


def check_golden(workspace: Workspace, jobs: int, proposal: str = "") -> dict:
    """Soundness (BMC and an unbounded proof) and non-vacuity of the golden RTL.

    ``proposal`` is for an agent session: the SVA file that changes from call to call. It
    gets less time, so that a hard assertion is found early. The proofs of the other
    files are kept, because a proposal can neither assume nor drive anything. BMC looks
    for every false assertion then, and not only for the first one. If there is one, the
    proposal has to change, so the covers and the proofs are left for the next call.
    """
    formal = workspace.config.formal
    workspace.refuted = []
    groups = workspace.proof_groups()
    if proposal:
        groups = {job: file for job, file in groups.items() if job not in workspace.proven}
    short = {job for job, file in groups.items() if proposal and file == proposal}
    engine = formal.bmc_engine
    if proposal and engine.startswith("smtbmc ") and "--keep-going" not in engine:
        engine = engine.replace("smtbmc ", "smtbmc --keep-going ", 1)
    workspace.write_job("golden_bmc", "bmc", engine)
    if proposal:
        early = run_sby("golden_bmc", workspace.path)
        if early.failures:
            skipped = replace(early, status="NOT_RUN", failures=(), covers={}, message="")
            return {
                "soundness": {
                    **judge_soundness(early, skipped, workspace.expected_assertions),
                    "proof_jobs": [],
                },
                "non_vacuity": judge_vacuity(skipped, set(), set()),
            }
    workspace.write_job("golden_cover", "cover", formal.cover_engine)
    for job in groups:
        limit = first_limit(formal.timeout) if job in short else 0
        workspace.write_job(
            job, "prove", formal.prove_engine, extra=workspace.proof_scope(job), timeout=limit
        )
    names = ["golden_cover", *groups] if proposal else ["golden_bmc", "golden_cover", *groups]
    with ThreadPoolExecutor(jobs) as pool:
        runs = list(pool.map(lambda job: run_sby(job, workspace.path), names))
    bmc, cover, *proofs = [early, *runs] if proposal else runs
    results = dict(zip(groups, proofs, strict=True))
    unproven: list[str] = []
    if bmc.status == "PASS" and {r.status for r in proofs} <= {"PASS", *_NO_RESULT}:
        for job, result in results.items():
            if result.status == "PASS":
                continue
            left = prove_open(workspace, job, set(bmc.assertions), jobs, job not in short)
            unproven += left
            if not left:
                results[job] = replace(result, status="PASS", message="")
    workspace.proven |= {job for job, r in results.items() if r.status == "PASS"} - short
    soundness = judge_soundness(
        bmc, merge(list(results.values())), workspace.expected_assertions, sorted(unproven)
    )
    return {
        "soundness": {**soundness, "proof_jobs": list(groups)},
        "non_vacuity": judge_vacuity(cover, workspace.triggers, set(formal.required_covers)),
    }


def merge(proofs: list[SbyResult]) -> SbyResult:
    """One result for proofs that cover the assertions together. It is the worst of them."""
    order = ("ERROR", "FAIL", *_NO_RESULT, "PASS")
    worst = min(proofs, key=lambda r: order.index(r.status) if r.status in order else -1)
    return replace(worst, failures=tuple(f for r in proofs for f in r.failures))


def prove_open(
    workspace: Workspace, group: str, checked: set[str], jobs: int, thorough: bool
) -> list[str]:
    """Go on after the proof of a group that did not end. Return what stays open.

    One hard assertion stops the proof of all of them. The group is the conjunction of
    its assertions, so separate unbounded proofs show the same. An assertion that the
    first proof settled is done. Each other one is tried alone for a short time. If
    ``thorough``, those that are left are tried together, as some are easier that way.
    """
    formal = workspace.config.formal

    def prove(job: str, some: list[str], limit: int) -> set[str]:
        workspace.write_job(job, "prove", formal.prove_engine, extra=only(some), timeout=limit)
        result = run_sby(job, workspace.path)
        if result.status == "PASS":
            return set(some)
        workspace.refuted += [
            {"mode": "prove", "assertion": f.assertion, "location": f.location, "step": f.step}
            for f in result.failures
            if f.assertion in some
        ]
        return proven_outputs(workspace.path / job) & set(some)

    left = sorted(workspace.in_group(group, checked) - proven_outputs(workspace.path / group))
    with ThreadPoolExecutor(jobs) as pool:
        found = pool.map(
            lambda k: prove(f"{group}_alone_{k}", [left[k]], first_limit(formal.timeout)),
            range(len(left)),
        )
        left = sorted(set(left) - set().union(*found))
    if len(left) > 1 and thorough:
        left = sorted(set(left) - prove(f"{group}_rest", left, formal.timeout))
    return left


def only(names: Iterable[str]) -> list[str]:
    """Remove every other assertion. These must be there: a proof of nothing passes."""
    names = sorted(names)
    own = select(names)
    return [
        f"select -assert-min {len(names)} {own}",
        f"chformal -assert -remove */t:$check {own} %d",
    ]


def select(names: list[str]) -> str:
    """The Yosys selection of these properties, in the top module or in an instance."""
    return " ".join(f"*/c:{n} */c:*.{n} %u" + " %u" * (k > 0) for k, n in enumerate(names))


def first_limit(timeout: int) -> int:
    return max(30, timeout // 4)


def judge_soundness(
    bmc: SbyResult, prove: SbyResult, expected: set[str], unproven: Iterable[str] = ()
) -> dict:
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
    if unproven:
        reasons.append("no unbounded proof: " + ", ".join(unproven))
    return {
        "status": "FAIL" if reasons else "PASS",
        "reasons": reasons,
        "bmc": bmc.status,
        "prove": prove.status,
        "assertions": list(bmc.assertions),
        "unproven": list(unproven),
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
) -> tuple[list[Mutant], list[Mutant], list[Mutant], list[Mutant]]:
    """Split mutants into (valid, stillborn, inactive, twins).

    A stillborn mutant does not elaborate. An inactive one gives exactly the
    netlist of the design, for example because it is in a generate branch that
    these parameters switch off. Neither says anything about the assertions.

    With several fault classes, two edits can give one netlist. Only one of them is graded,
    so that no fault counts twice or is in both sets. The others are the twins.
    """
    mutants = list(mutants)
    sources, golden = _golden_netlists(workspace, jobs)
    with ThreadPoolExecutor(jobs) as pool:
        found = list(
            pool.map(lambda m: workspace.netlist(m.file, m.apply(sources[m.file]), m.id), mutants)
        )
    valid, stillborn, inactive, twins = [], [], [], []
    first: dict[str, Mutant] = {}
    if workspace.config.mutation.classified:
        # An operator mutant is the twin of a mutant with a more exact class, not the reverse.
        order = sorted(
            range(len(mutants)),
            key=lambda k: (mutants[k].fault_class == OPERATOR, mutants[k].file, mutants[k].start,
                           mutants[k].id),
        )  # fmt: skip
        for k in order:
            first.setdefault(found[k] or mutants[k].id, mutants[k])
    for mutant, netlist in zip(mutants, found, strict=True):
        if netlist is None:
            stillborn.append(mutant)
        elif netlist == golden[mutant.file]:
            inactive.append(mutant)
        else:
            (valid if first.get(netlist, mutant) is mutant else twins).append(mutant)
    return valid, stillborn, inactive, twins


def _golden_netlists(workspace: Workspace, jobs: int) -> tuple[dict[str, str], dict[str, str]]:
    """({file: text}, {file: hash of the netlist of the design}) for each mutated file."""
    sources = {
        workspace.config.name(p): p.read_text(encoding="utf-8") for p in workspace.config.mutated
    }
    with ThreadPoolExecutor(jobs) as pool:
        found = pool.map(
            lambda item: workspace.netlist(item[1][0], item[1][1], f"golden{item[0]}"),
            enumerate(sources.items()),
        )
        golden = dict(zip(sources, found, strict=True))
    if None in golden.values():
        raise ToolError("the RTL does not elaborate, so no mutant can be graded")
    return sources, golden


def draw(
    workspace: Workspace,
    ordered: list[Mutant],
    wanted: int,
    jobs: int,
    every: Iterable[Mutant] = (),
) -> tuple[list[Mutant], list[Mutant], list[Mutant], list[Mutant]]:
    """The first ``wanted`` valid mutants in this order, and what was passed over to get them.

    ``every`` are mutants that are taken before, all of them, and that do not count as wanted.

    The parts are those of ``triage``. A mutant is a twin if an earlier one has its netlist.
    Only as many are elaborated as it takes, which does not depend on ``jobs``.
    """
    sources, golden = _golden_netlists(workspace, jobs)
    valid, stillborn, inactive, twins = [], [], [], []
    seen: set[str] = set()

    def examine(batch: list[Mutant]) -> None:
        found = pool.map(lambda m: workspace.netlist(m.file, m.apply(sources[m.file]), m.id), batch)
        for mutant, netlist in zip(batch, found, strict=True):
            if netlist is None:
                stillborn.append(mutant)
            elif netlist == golden[mutant.file]:
                inactive.append(mutant)
            elif netlist in seen:
                twins.append(mutant)
            else:
                seen.add(netlist)
                valid.append(mutant)

    with ThreadPoolExecutor(jobs) as pool:
        examine(sorted(every, key=lambda m: (m.file, m.start, m.id)))
        wanted, place = wanted + len(valid), 0
        while len(valid) < wanted and place < len(ordered):
            batch = ordered[place : place + wanted - len(valid)]
            place += len(batch)
            examine(batch)
    return valid, stillborn, inactive, twins


def grade(workspace: Workspace, mutants: Iterable[Mutant], jobs: int) -> dict:
    """Run every mutant. Only a counterexample to an assertion of the SVA files is a kill.

    An assertion inside the RTL does not count: it is not part of what is graded.
    """
    mutants = list(mutants)

    def one(mutant: Mutant) -> dict:
        workspace.write_mutant(mutant)
        result = run_sby(f"mutants/{mutant.id}", workspace.path)
        if workspace.config.mutation.cone_slicing:
            workspace.drop_models(f"mutants/{mutant.id}")
        killers = {f.assertion for f in result.failures} & workspace.expected_assertions
        killed = result.status == "FAIL" and bool(killers)
        outcome = "killed" if killed else "survived" if result.status == "PASS" else "unresolved"
        row = {
            "id": mutant.id,
            "file": mutant.file,
            "line": mutant.line,
            "column": mutant.column,
            "operator": mutant.category,
            "original": mutant.original,
            "replacement": mutant.note or mutant.replacement,
            "outcome": outcome,
            "engine_status": result.status,
            "killed_by": sorted(killers),
        }
        if workspace.config.mutation.classified:
            row["fault_class"] = mutant.fault_class
        return row

    with ThreadPoolExecutor(jobs) as pool:
        results = list(pool.map(one, mutants))
    if results and all(r["engine_status"] == "ERROR" for r in results):
        raise ToolError("every mutant run ended in a tool error; see mutants/*/logfile.txt")
    return {"mutants": results}
