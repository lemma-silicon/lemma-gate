"""Formal checks of the golden RTL, and grading of mutants, with SymbiYosys."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from . import engines, history, lowering, multiclock, ports, suite, switch
from .classes import OPERATOR
from .config import Config, ConfigError
from .mutate import Mutant
from .tools import SbyResult, ToolError, leaf, proven_outputs, read_slang, run, run_sby

Edit = Callable[[str, str], str]
MARKER = ".lemma-gate"
if TYPE_CHECKING:
    from .prepass import PrePass

RESET_ENVIRONMENT = "lemma_reset_env"
FIRST_MATCH = "lemma_first_match.v"  # see Workspace.prep_steps
_NO_RESULT = ("TIMEOUT", "UNKNOWN")
# What no assertion, cover or assumption reads is cut out. Without this, the outputs keep it.
SLICE = ["flatten", "delete -output o:*", "opt_clean -purge"]
CONVERTED = "lemma_rtl.v"  # the RTL after sv2v, with frontend: verilog


class Workspace:
    """The output directory: staged sources, SBY jobs and their results.

    Every tool runs on the staged copies, with paths relative to this
    directory. So each job can be replayed from here with one command.
    """

    def __init__(self, config: Config, path: Path, edit: Edit = lambda _, text: text):
        """``edit`` changes the text of a file with assertions, given its name and the text."""
        self.config = config
        self._edit = edit
        self.path = path.resolve()
        self.expected_assertions: set[str] = set()
        self.unrated: set[str] = set()  # suspected copies of the RTL, see distance.py
        self.triggers: set[str] = set()
        self.live: set[str] = set()  # assertions with s_eventually, see liveness.py
        self.fair: set[str] = set()  # assumptions with it
        self.proven: set[str] = set()  # groups with an unbounded proof, see check_golden
        self.refuted: list[dict] = []  # found by a proof that check_golden made apart
        self.fuse: set[str] = set()  # assertions whose proof the wall clock stopped
        self._assertions: dict[str, set[str]] = {}  # of each SVA file
        self._sva: dict[str, str] = {}  # with the macros expanded, if the config asks for it
        self.inline: dict[str, str] = {}  # the same for each RTL file that holds assertions
        self.not_built: set[str] = set()  # of those, what these parameters leave out
        self.lowered: dict[str, lowering.Lowered] = {}
        self._stage0: dict[str, str] = {}  # the SVA files as slang reads them
        self._switch: switch.Switch | switch.NoSwitch | None = None  # None: not read yet
        self._tops: list[str] = []  # modules besides the design that hold a bind
        self._create()
        for source in (*config.rtl, *config.headers):
            self._write(f"src/{config.name(source)}", source.read_text(encoding="utf-8"))
        names = [config.name(source) for source in config.sva]
        for name, source in zip(names, config.sva, strict=True):
            self._write(f"src/{name}", source.read_text(encoding="utf-8"))
        texts = {name: suite.expand(config, name, self.path / "src") for name in names}
        inside = self._rtl_with_assertions() if config.suite.inline else {}
        self.renames = lowering.distinct(texts | inside)
        self._stage0 = {name: self._with_names(name, text) for name, text in texts.items()}
        for name, text in texts.items():
            self.add_sva(name, edit(name, self._with_names(name, text)))
        if config.suite.inline:
            self._read_inline(inside)
        self._check_set_aside()
        self.prepass: PrePass | None = None  # set when the bank is drawn, see prepass.py
        self.environment = [f"{RESET_ENVIRONMENT}.sv"] if config.resets else []
        if config.resets:
            self._write(f"src/{RESET_ENVIRONMENT}.sv", _reset_environment(config))
        if config.mutation.certified:
            self._write(f"src/{FIRST_MATCH}", _FIRST_MATCH)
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
        command += [f"-I{folder}" for folder in config.include_names]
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

    def write_text(self, name: str, text: str) -> None:
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    _write = write_text

    def add_sva(self, name: str, text: str) -> None:
        """Lower one SVA file and stage it, replacing a file with the same name."""
        self._sva[name] = self.resolved(name, text)
        self._lower()

    def resolved(self, name: str, text: str) -> str:
        """The text with a number for each constant in a delay, as elaboration gives it."""
        if not self.config.mutation.certified:  # as in the releases before 1.0
            return text
        return lowering.resolved(text, name, self._constants, self.config.suite.set_aside)

    def _constants(self) -> dict | None:
        return found.constants if (found := self.switch) else None

    @property
    def switch(self) -> switch.Switch | None:
        """Stage 0: what slang says that the design is, or None if it cannot elaborate it."""
        if self._switch is None:
            try:
                self._switch = self._elaborated()
            except switch.NoSwitch as error:
                self._switch = error
        return self._switch if isinstance(self._switch, switch.Switch) else None

    @property
    def no_switch(self) -> str:
        """Why there is no switch, or ""."""
        return "" if self.switch else str(self._switch)

    def _elaborated(self) -> switch.Switch:
        config, staged = self.config, {f"../stage0/{n}": n for n in self._stage0}
        for name, text in self._stage0.items():
            self._write(f"stage0/{name}", text)
        files = [*self._rtl_files(), *staged]
        extra = [word for name in suite.wrappers(list(self._stage0.values()))
                 for word in ("--top", name)]  # fmt: skip
        return switch.read(config.top, files, self.path / "src", staged,
                           [*extra, *ports.arguments(config)], staged)  # fmt: skip

    def _lower(self) -> None:
        self.lowered = {n: self._engine_form(n, t) for n, t in self._sva.items()}
        self.lowered |= {n: self._engine_form(n, t, rtl=True) for n, t in self.inline.items()}
        self._assertions = {
            n: set(item.assertions) - self.not_built for n, item in self.lowered.items()
        }
        self.expected_assertions = set().union(*self._assertions.values())
        self.live = {n for item in self.lowered.values() for n in item.live} - self.not_built
        self.fair = {n for item in self.lowered.values() for n in item.fair}
        self.triggers = {
            t for item in self.lowered.values() for t in item.triggers
            if t.removeprefix(lowering.TRIGGER_PREFIX) not in self.not_built
        }  # fmt: skip
        self._same_as_slang()
        self._tops = suite.wrappers(list(self._sva.values()))
        for staged, item in self.lowered.items():
            self._write(f"{'inline' if staged in self.inline else 'src'}/{staged}", item.text)

    def _same_as_slang(self) -> None:
        """Does slang see the same delays, counts and operators in each sequence? The lowering reads
        the text. A mistake in it would change what is proven, so the syntax tree has to agree."""
        shapes = {
            (n, label): s for n, item in self.lowered.items() for label, s in item.shapes.items()
        }
        if not shapes or not self.config.mutation.certified or (seen := self.switch) is None:
            return
        for (name, label), shape in shapes.items():
            if (tree := seen.shapes.get(label)) and tree != {shape}:
                raise lowering.UnsupportedSVA(
                    f"{name}:{self.lowered[name].lines[label]}: '{label}' is read as {shape}, and "
                    f"slang reads {' and '.join(sorted(tree))}. Nothing is checked until both agree"
                )

    def _engine_form(self, name: str, text: str, rtl: bool = False) -> lowering.Lowered:
        config = self.config
        return lowering.lower(
            text, name, without=config.suite.set_aside, rtl=rtl, multiclock=config.multiclock,
            liveness=config.mutation.certified and config.frontend == "slang",
        )  # fmt: skip

    def _with_names(self, file: str, text: str) -> str:
        """The text in which each statement has a name of its own, see ``lowering.distinct``."""
        return lowering.renamed(text, [r for r in self.renames if r.file == file])

    def _rtl_with_assertions(self) -> dict[str, str]:
        """{file: text} of each RTL file that holds assertions, with its macros expanded."""
        names = [self.config.name(p) for p in self.config.rtl]
        texts = {n: suite.expand(self.config, n, self.path / "src") for n in names}
        return {n: text for n, text in texts.items() if lowering.parsed(text, n)[1]}

    def _read_inline(self, texts: dict[str, str]) -> None:
        """Take these RTL files into the suite, and find which assertions are in the design.

        A generate block can leave assertions out. Those are listed in the attestation.
        """
        folder = self.path / "src"
        self.inline = {n: self._edit(n, self._with_names(n, t)) for n, t in texts.items()}
        self._lower()
        words = [*self.reader(), *self.tops(False), *ports.arguments(self.config)]
        words += [f"../inline/{n}" if n in self.inline else n for n in self._rtl_files()]
        target = "../inline/found.json"
        steps = [" ".join(words), f"prep -flatten -top {self.config.top}", f"write_json {target}"]
        command = ["yosys", "-q", "-p", "; ".join(steps)]
        code, output = run(command, folder, timeout=self.config.formal.timeout)
        if code != 0:
            raise ToolError(f"the RTL does not elaborate with its assertions: {output[-300:]}")
        found = json.loads((folder / target).read_text(encoding="utf-8"))
        (folder / target).unlink()
        names = {leaf(cell) for cell in found["modules"][self.config.top]["cells"]}
        written = {a for n in self.inline for a in self.lowered[n].assertions}
        self.not_built = written - names
        self._lower()

    def _rtl_files(self) -> list[str]:
        return [self.config.name(p) for p in self.config.rtl]

    def changed_by_assertions(self) -> dict[str, str]:
        """{file: text} of the RTL that is another netlist without the assertions that it holds.

        The macros of a design can add registers for its assertions.
        """
        found = {}
        for file, text in self.inline.items():
            bare = lowering.without_statements(text, lowering.EVERY)
            source = (self.path / "src" / file).read_text(encoding="utf-8")
            if self.netlist(file, bare, "bare") != self.netlist(file, source, "as_it_is"):
                found[file] = source
        return found

    @property
    def sva(self) -> dict[str, str]:
        """{name: text} of the SVA files as they are read, with their macros expanded."""
        return dict(self._sva)

    def _check_set_aside(self) -> None:
        found = {a.name for item in self.lowered.values() for a in item.aside}
        missing = sorted(set(self.config.suite.set_aside) - found)
        if missing:
            raise ConfigError(f"'suite.set_aside': no SVA file has {', '.join(missing)}")

    def prepared(self) -> dict[str, Path]:
        """Copies of the SVA files for the second front end, or {} if it can read the files.

        In a copy the macros are expanded and what is set aside is taken out.
        """
        if not self.config.suite.used and not any("$global_clock" in t for t in self._sva.values()):
            return {}
        texts = self._sva | self.inline
        for name, text in texts.items():
            shown = lowering.for_a_second_reader(text, self.config.suite.set_aside)
            self._write(f"suite/{name}", shown)
        return {name: self.path / "suite" / name for name in texts}

    def add_proposal(self, name: str, text: str) -> Path:
        """Stage SVA that is not in the config. Return the file with the original text."""
        self.stage_proposal(name, text)
        if again := self.used_again(name, text):
            raise lowering.UnsupportedSVA(f"{name}: another file already has {', '.join(again)}")
        self.add_sva(name, text)
        self._write(f"proposal/{name}", text)
        return self.path / "proposal" / name

    def stage_proposal(self, name: str, text: str) -> None:
        """Let Stage 0 see a checker that is not in the config, for the constants in it."""
        if self._stage0.get(name) != text:
            self._stage0[name], self._switch = text, None

    def used_again(self, name: str, text: str) -> list[str]:
        """The labels of this SVA that an assertion of another file has already."""
        others = [set(item.assertions) for n, item in self.lowered.items() if n != name]
        own = lowering.lower(self.resolved(name, text), name).assertions
        return sorted(set(own) & set().union(*others))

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

    def tops(self, sva: bool = True) -> list[str]:
        """The arguments that name the design, and with the SVA each wrapper that binds it."""
        names = [self.config.top, *(self._tops if sva else [])]
        return [word for name in names for word in ("--top", name)]

    def reader(self, circuit: bool = False) -> list[str]:
        """The command that reads the sources. A check in the RTL that is only for simulation
        can wait for a time, which has no meaning here. ``circuit`` is for the RTL as it is.
        """
        if circuit:
            return [*read_slang(), *suite.circuit_only(self.config)]
        return [*read_slang(), *(["--ignore-timing"] if self.inline else [])]

    def script(self) -> list[str]:
        """The commands that read the design with its checkers."""
        config = self.config
        words = [*self.reader(), *self.tops(), *ports.arguments(config)]
        words += self.job_sources()
        return [*" ".join(words).split("; "), *self.prep_steps()]

    def prep_steps(self, flatten: bool = False) -> list[str]:
        """The commands that follow on the reader. Every netlist of a design is made with them.

        If two items of a ``unique case`` match at once, IEEE 1800 takes the first one. In Yosys it
        is a ``$pmux`` with two selects, which has no defined value: the SMT writer takes the first
        item, and the one for ABC the OR of both. The design never does this, but a mutant can, and
        its verdict must not depend on the engine. So the first match is written out.
        """
        config = self.config
        prep = f"prep {'-flatten ' if flatten else ''}-top {config.top}"
        if not config.mutation.certified:
            return [prep]
        before = [f"hierarchy -top {config.top}", "proc"] if config.frontend == "verilog" else []
        return [*before, f"techmap -map {FIRST_MATCH}", prep]

    def job_sources(self, sva: bool = True) -> list[str]:
        """The sources of a job, in the order in which they are read."""
        if not sva:
            return list(self._rtl)
        return [*self._rtl, *self._sva, *self.environment]

    def job_files(self, mutant: Mutant | None, inline: bool = True) -> list[tuple[str, str]]:
        """(name inside the job, path from this directory) of every staged source.

        ``inline`` is for a job that reads the assertions which stand in the RTL.
        """
        names = [*self._rtl, *(self.config.name(p) for p in self.config.headers), *self._sva]
        names += self.environment
        if self.config.mutation.certified:
            names.append(FIRST_MATCH)
        files = {name: f"src/{name}" for name in names}
        if inline:
            files |= {name: f"inline/{name}" for name in self.inline}
        if mutant and inline and mutant.file in self.inline:
            files[mutant.file] = f"mutants/{mutant.id}_inline.sv"
        elif mutant and self.config.frontend == "verilog":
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
        traces: bool = True,
        depth: int = 0,
        more: Iterable[str] = (),
        extra_files: Iterable[str] = (),
    ) -> None:
        """``depth`` is formal.depth unless it is given. ``more`` are options of SBY."""
        config = self.config
        timeout = timeout or (config.mutation if mutant else config.formal).timeout
        options = [f"mode {mode}"]
        if mode != "prove" or "smtbmc" in engine:
            options.append(f"depth {depth or config.formal.depth}")
        options += [f"timeout {timeout}", *more]
        options += multiclock.options(config)
        script = [*self.script(), *extra]
        sliced = mode == "cover" and config.mutation.cone_slicing
        if sliced or not traces:
            # Nobody reads the trace of a cover, and on a large design it takes longer to write
            # than to find.
            options.append("vcd off")
        if sliced:
            script += SLICE
        if mode == "prove":
            # ABC cannot read an x, for example from a select that is out of range. In a proof
            # such a bit can have any value in any cycle.
            script += ["techmap t:$shiftx", "setundef -anyseq"]
        files = [f"{name} {path}" for name, path in self.job_files(mutant)]
        if mode == "prove" and config.formal.history_registers:
            files = [f"history.json {self._with_history(job, script, mutant)}"]
            script = ["read_json history.json", f"prep -top {config.top}"]
        files += extra_files
        sections = {"options": options, "engines": [engine], "script": script, "files": files}
        self.write_sections(job, sections)

    @property
    def graded_assertions(self) -> set[str]:
        """The assertions whose kills count."""
        return self.expected_assertions - self.unrated

    def graded_only(self) -> list[str]:
        """The commands that leave the assertions of the suite and take out those that stand in
        the RTL. An assertion of the RTL is no part of what is graded, so it must not end a check.
        With ``suite.inline`` all of them are graded."""
        graded = self.graded_assertions
        extra = only(graded) if graded and (self.unrated or not self.inline) else []
        return [*extra, *(SLICE if self.config.mutation.cone_slicing else [])]

    def _with_history(self, job: str, script: list[str], mutant: Mutant | None) -> str:
        """Write the design with history registers as JSON. Return its path.

        It is read from the files that the job itself would read, so a mutant is a mutant here."""
        name, top = f"history/{job}.json", self.config.top
        folder = self.stage_sources(f"history/{job}", mutant)
        steps = [*script, "flatten", "opt_clean", "write_json history.json"]
        command = ["yosys", "-q", "-p", "; ".join(steps)]
        code, output = run(command, folder, timeout=self.config.formal.timeout)
        if code != 0:
            raise ToolError(f"no netlist for {job}: {output.strip()[-300:]}")
        netlist = json.loads((folder / "history.json").read_text(encoding="utf-8"))
        shutil.rmtree(folder)
        module = history.add(netlist["modules"][top], self.config)
        self._write(name, json.dumps({"modules": {top: module}}))
        return name

    def stage_sources(self, job: str, mutant: Mutant | None) -> Path:
        """A folder with the files that a job reads, for a netlist that is made without SBY."""
        folder = self.path / f"{job}_sources"
        for inside, path in self.job_files(mutant):
            (folder / inside).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.path / path, folder / inside)
        return folder

    def drop_sources(self, job: str) -> None:
        shutil.rmtree(self.path / f"{job}_sources")

    def write_sections(self, job: str, sections: dict[str, list[str]]) -> None:
        text = "\n".join(f"[{k}]\n" + "\n".join(v) + "\n" for k, v in sections.items())
        self._write(f"{job}.sby", text)

    def drop_answered(self, job: str) -> None:
        """With cone_slicing: the same for a question that several engines were asked. Its traces
        stay. Without this, the faults of a large design need more than 10 GB of disk."""
        if self.config.mutation.cone_slicing:
            for name in (job, *(f"{job}_{engine}" for engine in engines.NAMES)):
                self.drop_models(name)

    def drop_models(self, job: str) -> None:
        """Remove what a finished job can make again. On a large design it is 100 MB for each."""
        for part in ("model", "src"):
            shutil.rmtree(self.path / job / part, ignore_errors=True)
        for netlist in (self.path / job).parent.glob(f"{Path(job).name}*.json"):
            netlist.unlink()

    def write_mutant(self, mutant: Mutant) -> None:
        """Stage a mutant with the job that grades it."""
        self.stage_mutant(mutant)
        extra = SLICE if self.config.mutation.cone_slicing else []
        if self.config.mutation.certified:
            extra = self.graded_only()
        self.write_job(f"mutants/{mutant.id}", "bmc", self.config.formal.bmc_engine, mutant, extra)

    def stage_mutant(self, mutant: Mutant) -> None:
        original = next(p for p in self.config.rtl if self.config.name(p) == mutant.file)
        text = mutant.apply(original.read_text(encoding="utf-8"))
        self._write(f"mutants/{mutant.id}.sv", text)
        if mutant.file in self.inline:
            made = self.inline_form(mutant.file, f"../mutants/{mutant.id}.sv")
            self._write(f"mutants/{mutant.id}_inline.sv", made)
        if self.config.frontend == "verilog":
            error = self._convert(f"mutants/{mutant.id}.v", mutant, f"../mutants/{mutant.id}.sv")
            if error:
                raise ToolError(f"sv2v cannot convert mutant {mutant.id}: {error}")

    def inline_form(self, file: str, source: str) -> str:
        """What the engine reads of an RTL file that holds assertions, if its text is another one.
        ``source`` is the path of that text from the folder ``src``."""
        text = suite.expand(self.config, file, self.path / "src", source)
        text = self._edit(file, self._with_names(file, text))
        return self._engine_form(file, text, rtl=True).text

    def netlist(self, file: str, text: str, tag: str) -> str | None:
        """Hash of the elaborated RTL with ``file`` replaced by ``text``, or None if that is no
        design. With ``mutation.method: certified``, logic that depends on itself without a
        register in between is none either: no engine can give a verdict on it.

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
            words = [*self.reader(circuit=True), "--top", config.top]
            words += [*ports.arguments(config), *files]
            steps = [
                " ".join(words), *self.prep_steps(),
                *(["check"] if config.mutation.certified else []), "setattr -unset src *",
                "setattr -mod -unset src *", f"write_rtlil ../{folder}/netlist.il",
            ]  # fmt: skip
            command = ["yosys", "-q", "-p", "; ".join(steps)]
            code, said = run(command, self.path / "src", timeout=config.mutation.timeout)
            # prep warns of a loop with either method. "bounded" grades such a fault as before.
            looped = config.mutation.certified and "found logic loop" in said
            if code != 0 or looped:
                return None
            netlist = (self.path / folder / "netlist.il").read_text(encoding="utf-8")
        finally:
            shutil.rmtree(self.path / folder)
        # Generated names hold the path of the file, and yosys counts its own objects.
        return hashlib.sha256(netlist.replace(f"../{folder}/", "").encode()).hexdigest()


_FIRST_MATCH = """\
// The first item of a case that matches. The last select of a $pmux belongs to the first item.
module \\$pmux (A, B, S, Y);
  parameter WIDTH = 0;
  parameter S_WIDTH = 0;
  input [WIDTH-1:0] A;
  input [WIDTH*S_WIDTH-1:0] B;
  input [S_WIDTH-1:0] S;
  output [WIDTH-1:0] Y;
  wire [WIDTH*(S_WIDTH+1)-1:0] chain;
  assign chain[WIDTH-1:0] = A;
  assign Y = chain[WIDTH*S_WIDTH +: WIDTH];
  genvar k;
  generate
    for (k = 0; k < S_WIDTH; k = k + 1) begin : arm
      \\$mux #(.WIDTH(WIDTH)) choose (
        .A(chain[WIDTH*k +: WIDTH]), .B(B[WIDTH*k +: WIDTH]), .S(S[k]),
        .Y(chain[WIDTH*(k+1) +: WIDTH])
      );
    end
  endgenerate
endmodule
"""


def _reset_environment(config: Config) -> str:
    """The one assumption that lemma-gate adds: reset is active in the first cycle.

    A commercial tool gets this from its own reset command. The file is part of
    the harness and is not a deliverable.
    """
    if config.multiclock:
        return multiclock.reset_environment(config, RESET_ENVIRONMENT)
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
    engine = keep_going(formal.bmc_engine) if proposal else formal.bmc_engine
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
    prove_engine, ask = formal.prove_engine, run_sby
    if workspace.config.mutation.certified:
        prove_engine = engines.budgeted(prove_engine, workspace.config.effort)
        ask = engines.run
    workspace.fuse = set()
    for job in groups:
        limit = first_limit(formal.timeout) if job in short else 0
        workspace.write_job(
            job, "prove", prove_engine, extra=workspace.proof_scope(job), timeout=limit
        )
    names = ["golden_cover", *groups] if proposal else ["golden_bmc", "golden_cover", *groups]
    with ThreadPoolExecutor(jobs) as pool:
        runs = list(pool.map(lambda job: ask(job, workspace.path), names))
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
        bmc, merge(list(results.values())), workspace.expected_assertions, sorted(unproven),
        bool(workspace.live),
    )  # fmt: skip
    if still := sorted(set(unproven) & workspace.fuse):
        soundness["stopped_by_wall_clock"] = still
    names = [
        {"name": r.name, "label": r.label, "file": r.file, "line": r.line}
        for r in workspace.renames
    ]  # fmt: skip
    if names:
        soundness["renamed"] = names
    return {
        "soundness": {**soundness, "proof_jobs": list(groups)},
        "non_vacuity": judge_vacuity(
            cover, workspace.triggers, set(formal.required_covers), formal.known_unreached
        ),
    }


def keep_going(engine: str) -> str:
    """The engine, told to look for every false assertion and not only for the first one."""
    if engine.startswith("smtbmc ") and "--keep-going" not in engine:
        return engine.replace("smtbmc ", "smtbmc --keep-going ", 1)
    return engine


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
    if workspace.config.mutation.certified:
        return _prove_each(workspace, group, checked, jobs, thorough)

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


def _prove_each(
    workspace: Workspace, group: str, checked: set[str], jobs: int, thorough: bool
) -> list[str]:
    """The same with every engine of the portfolio on each open assertion. ``workspace.fuse`` gets
    those that the wall clock stopped, since their budget may not be used up."""
    config = workspace.config
    left = sorted(workspace.in_group(group, checked) - proven_outputs(workspace.path / group))
    limit = config.formal.timeout if thorough else first_limit(config.formal.timeout)

    def prove(number: int) -> bool:
        name = left[number]

        def write(job: str, engine: str, depth: int) -> None:
            workspace.write_job(
                job, "prove", engine, extra=only([name]), timeout=limit, depth=depth
            )  # fmt: skip

        job = f"{group}_alone_{number}"
        answer = engines.prove(
            job, workspace.path, config.effort, write, config.formal.prove_engine
        )
        if answer.status == "TIMEOUT":
            workspace.fuse.add(name)
        if answer.status == "FAIL" and answer.result:
            workspace.refuted += [
                {"mode": "prove", "assertion": f.assertion, "location": f.location, "step": f.step}
                for f in answer.result.failures
                if f.assertion == name
            ]
        return answer.status == "PASS"

    with ThreadPoolExecutor(jobs) as pool:
        done = list(pool.map(prove, range(len(left))))
    return [name for name, proven in zip(left, done, strict=True) if not proven]


def only(names: Iterable[str]) -> list[str]:
    """Remove every other assertion. These must be there: a proof of nothing passes."""
    names = sorted(names)
    own = select(names)
    return [
        f"select -assert-min {len(names)} {own}",
        f"chformal -assert -remove */t:$check {own} %d",
    ]


def only_covers(names: Iterable[str]) -> list[str]:
    """The same for covers."""
    names = sorted(names)
    own = select(names)
    return [
        f"select -assert-min {len(names)} {own}",
        f"chformal -cover -remove */t:$check {own} %d",
    ]


def select(names: list[str]) -> str:
    """The Yosys selection of these properties, in the top module or in an instance."""
    return " ".join(f"*/c:{n} */c:*.{n} %u" + " %u" * (k > 0) for k, n in enumerate(names))


def first_limit(timeout: int) -> int:
    return max(30, timeout // 4)


def judge_soundness(
    bmc: SbyResult, prove: SbyResult, expected: set[str], unproven: Iterable[str] = (),
    live: bool = False,
) -> dict:  # fmt: skip
    """PASS only if every written assertion was elaborated, checked and proven. ``live``: there are
    others, which liveness.py checks."""
    missing = sorted(expected - set(bmc.assertions))
    reasons = []
    if not expected and not live:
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


def judge_vacuity(
    cover: SbyResult, triggers: set[str], required: set[str], known: Iterable[str] = ()
) -> dict:
    """PASS only if every cover and every implication trigger was reached.

    ``known`` are the ones that the config names as not reached. Each has to be there, and it has
    to be unreached: a name that is no longer true is a reason to fail.
    """
    known = set(known)
    unreached = sorted(n for n, reached in cover.covers.items() if not reached and n not in known)
    missing = sorted((triggers | required) - set(cover.covers))
    reasons = []
    if cover.status not in ("PASS", "FAIL"):
        reasons.append(f"cover: {cover.status} {cover.message}".strip())
    else:
        if not cover.covers:
            reasons.append(
                "there is no cover property and no implication, so nothing shows that the "
                "assertions are exercised. One 'cover property' is enough"
            )
        if unreached:
            reasons.append("unreachable: " + ", ".join(unreached))
        if missing:
            reasons.append("required but not found: " + ", ".join(missing))
        if wrong := sorted(n for n in known if cover.covers.get(n, True)):
            reasons.append(
                "named in known_unreached, but reached or not found: " + ", ".join(wrong)
            )
        if cover.status == "FAIL" and not reasons and not known:
            reasons.append("cover: FAIL")
    return {
        "status": "FAIL" if reasons else "PASS",
        "reasons": reasons,
        "covers": cover.covers,
        "required": sorted(required),
        **({"known_unreached": sorted(known)} if known else {}),
    }


# ----------------------------------------------------------------------- Mutants


# What a mutant is to the triage: None if it does not elaborate, () if it is not in the design that
# these parameters build, and else a value that is equal for two mutants with one circuit.
Look = Callable[[list[Mutant]], dict[str, object]]


def _look(workspace: Workspace, jobs: int) -> Look:
    """``Look`` with one elaboration for each mutant. metamutant.py needs one for all of them."""
    sources, golden = _golden_netlists(workspace, jobs)

    def netlist(mutant: Mutant) -> object:
        made = workspace.netlist(mutant.file, mutant.apply(sources[mutant.file]), mutant.id)
        return () if made == golden[mutant.file] else made

    def look(mutants: list[Mutant]) -> dict[str, object]:
        with ThreadPoolExecutor(jobs) as pool:
            return dict(zip([m.id for m in mutants], pool.map(netlist, mutants), strict=True))

    return look


def triage(
    workspace: Workspace, mutants: Iterable[Mutant], jobs: int, look: Look | None = None
) -> tuple[list[Mutant], list[Mutant], list[Mutant], list[Mutant]]:
    """Split mutants into (valid, stillborn, inactive, twins).

    A stillborn mutant does not elaborate. An inactive one gives exactly the
    netlist of the design, for example because it is in a generate branch that
    these parameters switch off. Neither says anything about the assertions.

    With several fault classes, two edits can give one netlist. Only one of them is graded,
    so that no fault counts twice or is in both sets. The others are the twins.
    """
    mutants = list(mutants)
    found = (look or _look(workspace, jobs))(mutants)
    valid, stillborn, inactive, twins = [], [], [], []
    first: dict[object, Mutant] = {}
    if workspace.config.mutation.classified:
        # An operator mutant is the twin of a mutant with a more exact class, not the reverse.
        order = sorted(mutants, key=lambda m: (m.fault_class == OPERATOR, m.file, m.start, m.id))
        for mutant in order:
            first.setdefault(found[mutant.id] or mutant.id, mutant)
    for mutant in mutants:
        mark = found[mutant.id]
        if mark is None:
            stillborn.append(mutant)
        elif mark == ():
            inactive.append(mutant)
        else:
            (valid if first.get(mark, mutant) is mutant else twins).append(mutant)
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
    look: Look | None = None,
) -> tuple[list[Mutant], list[Mutant], list[Mutant], list[Mutant]]:
    """The first ``wanted`` valid mutants in this order, and what was passed over to get them.

    ``every`` are mutants that are taken before, all of them, and that do not count as wanted.

    The parts are those of ``triage``. A mutant is a twin if an earlier one has its netlist.
    Only as many are elaborated as it takes, which does not depend on ``jobs``.
    """
    drawing = Drawing(workspace, jobs, look)
    passed: list[list[Mutant]] = [[], [], []]
    valid = drawing.examine(sorted(every, key=lambda m: (m.file, m.start, m.id)), passed)
    valid += drawing.take(ordered, wanted, passed)[0]
    return valid, *passed


class Drawing:
    """Takes mutants from a list in its order, and passes over those that cannot be graded.

    It remembers every netlist, so a mutant is a twin of any that was taken before.
    """

    def __init__(self, workspace: Workspace, jobs: int, look: Look | None = None):
        self._look = look or _look(workspace, jobs)
        self._seen: set[object] = set()

    def take(
        self, ordered: list[Mutant], wanted: int, passed: list[list[Mutant]]
    ) -> tuple[list[Mutant], int]:  # fmt: skip
        """The first ``wanted`` that can be graded, and how many were looked at to find them."""
        valid: list[Mutant] = []
        place = 0
        while len(valid) < wanted and place < len(ordered):
            batch = ordered[place : place + wanted - len(valid)]
            place += len(batch)
            valid += self.examine(batch, passed)
        return valid, place

    def examine(self, batch: list[Mutant], passed: list[list[Mutant]]) -> list[Mutant]:
        """Those that can be graded. The others go to ``passed``: stillborn, inactive, twins."""
        found = self._look(batch)
        valid = []
        for mutant in batch:
            made = found[mutant.id]
            if made is None:
                passed[0].append(mutant)
            elif made == ():
                passed[1].append(mutant)
            elif made in self._seen:
                passed[2].append(mutant)
            else:
                self._seen.add(made)
                valid.append(mutant)
        return valid


def described(config: Config, mutant: Mutant) -> dict:
    """What a row says of the mutant itself."""
    row = {
        "id": mutant.id,
        "file": mutant.file,
        "line": mutant.line,
        "column": mutant.column,
        "operator": mutant.category,
        "original": mutant.original,
        "replacement": mutant.note or mutant.replacement,
    }
    if config.mutation.certified:
        row |= {**mutant.pointer, "statement": mutant.statement}
        if mutant.weakness:
            row["weakness"] = mutant.weakness
    if config.mutation.classified:
        row["fault_class"] = mutant.fault_class
    return row


def grade(workspace: Workspace, mutants: Iterable[Mutant], jobs: int) -> dict:
    """Run every mutant. Only a counterexample to an assertion of the SVA files is a kill.

    With ``mutation.method: certified`` this is stage 1 of three. It is a search up to
    formal.depth, which kills most faults in a second. What it leaves goes to ``replay_trace``,
    ``search_deeper`` (stage 2) and ``prove_mutant`` (stage 3), see equivalence.Certifier.

    An assertion inside the RTL does not count, unless ``suite.inline`` makes it a part of what is
    graded.
    """
    mutants = list(mutants)

    def one(mutant: Mutant) -> dict:
        workspace.write_mutant(mutant)
        result = run_sby(f"mutants/{mutant.id}", workspace.path)
        if workspace.config.mutation.cone_slicing:
            workspace.drop_models(f"mutants/{mutant.id}")
        return rowed(mutant, result)

    def rowed(mutant: Mutant, result: SbyResult) -> dict:
        killers = {f.assertion for f in result.failures} & workspace.graded_assertions
        killed = result.status == "FAIL" and bool(killers)
        outcome = "killed" if killed else "survived" if result.status == "PASS" else "unresolved"
        row = {
            **described(workspace.config, mutant),
            "outcome": outcome,
            "engine_status": result.status,
            "killed_by": sorted(killers),
        }
        if workspace.config.mutation.certified:
            step = min((f.step for f in result.failures), default=0)
            row |= {"stage": 1 if killed else None, "kill_depth": step + 1 if killed else None}
        return row

    if workspace.unrated and not workspace.graded_assertions:
        # Every assertion is a suspected copy of the RTL, so nothing is left that could notice one.
        nothing = SbyResult("PASS", failures=(), assertions=(), covers={}, message="")
        results = [rowed(mutant, nothing) for mutant in mutants]
        return {"mutants": results}
    with ThreadPoolExecutor(jobs) as pool:
        results = list(pool.map(one, mutants))
    if results and all(r["engine_status"] == "ERROR" for r in results):
        raise ToolError("every mutant run ended in a tool error; see mutants/*/logfile.txt")
    return {"mutants": results}


# --------------------------------------------------------- Stages 2 and 3 of a certified grade


def killers(workspace: Workspace, result: SbyResult | None) -> list[str]:
    """The assertions of the suite that a result shows to fail."""
    if result is None or result.status != "FAIL":
        return []
    return sorted({f.assertion for f in result.failures} & workspace.graded_assertions)


def replay_trace(
    workspace: Workspace, mutant: Mutant, inputs: list[dict[str, str]], depth: int
) -> SbyResult:
    """Stage 2: drive the mutant with the inputs that told it apart from the design.

    ``inputs`` holds a row of {port: bits} for each cycle. After the last row the inputs are free.
    It is a search along one path, so it is quick also where a search over all inputs is not. The
    assume properties stay: a trace that breaks one kills nothing.
    """
    lines = []
    for cycle, row in enumerate(inputs):
        lines.append(f"state {cycle}")
        for port, bits in sorted(row.items()):
            if set(bits) <= {"0", "1"}:
                value = {"0": "false", "1": "true"}.get(bits, f"#b{bits}")
                lines.append(f"assume (= [{port}] {value})")
    job = f"mutants/{mutant.id}_replay"
    workspace.write_text(f"{job}.smtc", "\n".join(lines) + "\n")
    workspace.write_job(
        job, "bmc", "smtbmc bitwuzla", mutant, workspace.graded_only(), depth=depth,
        more=["smtc trace.smtc"], extra_files=[f"trace.smtc {job}.smtc"],
    )  # fmt: skip
    return _run_and_drop(workspace, job)


def search_deeper(workspace: Workspace, mutant: Mutant, done: int, depth: int) -> SbyResult:
    """Stage 2: the search of stage 1, from the depth that it has ``done`` to a larger one.

    The first step in which an assertion fails is the least one, whatever solver finds it.
    """
    engine = workspace.config.formal.bmc_engine
    skip = [f"skip {done}"] if done and engine.startswith("smtbmc") else []
    job = f"mutants/{mutant.id}_deeper"
    workspace.write_job(job, "bmc", engine, mutant, workspace.graded_only(), depth=depth, more=skip)
    return _run_and_drop(workspace, job)


def prove_mutant(workspace: Workspace, mutant: Mutant) -> engines.Answer:
    """Stage 3: do the assertions hold on the mutant in every cycle?

    A proof says that they cannot see this fault at any depth. A counterexample is a kill. If the
    budgets of all engines are used up, neither is known, and the answer says so.
    """
    settings = workspace.config

    def write(job: str, engine: str, depth: int) -> None:
        extra = workspace.graded_only()
        workspace.write_job(job, "prove", engine, mutant, extra, depth=depth)

    job = f"mutants/{mutant.id}_prove"
    try:
        return engines.prove(
            job, workspace.path, settings.effort, write, settings.formal.prove_engine
        )
    finally:
        workspace.drop_answered(job)


def _run_and_drop(workspace: Workspace, job: str) -> SbyResult:
    result = run_sby(job, workspace.path)
    if workspace.config.mutation.cone_slicing:
        workspace.drop_models(job)
    return result
