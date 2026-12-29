"""Load and validate lemma.yaml. Unknown or malformed settings are errors."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field, fields, replace
from functools import cached_property
from pathlib import Path
from typing import Any

import yaml

from . import profiles
from .classes import CLASSES, CLASSES_1_0, OPERATOR, SECURITY, SHORT, in_full
from .profiles import BLOCKING
from .salt import SALT_VARIABLE

REQUIREMENT_ID = r"[A-Za-z][\w.-]*"
_INCLUDE = re.compile(r'^\s*`include\s+"([\w./+-]+)"', re.MULTILINE)


class ConfigError(ValueError):
    """lemma.yaml cannot be used as written."""


@dataclass(frozen=True)
class Reset:
    signal: str
    active: str = "low"


@dataclass(frozen=True)
class Lint:
    waive: tuple[str, ...] = ()


@dataclass(frozen=True)
class Formal:
    depth: int = 20
    timeout: int = 600
    bmc_engine: str = "smtbmc bitwuzla"
    prove_engine: str = "abc pdr"
    cover_engine: str = "smtbmc z3"
    required_covers: tuple[str, ...] = ()
    # Covers and triggers (lemma_trigger_<assertion>) that are known not to be reached within the
    # depth, for example because a wide counter has to overflow first. The run goes on, and the
    # reports show each of them as an assertion that was never triggered.
    known_unreached: tuple[str, ...] = ()
    # Add a one-cycle history register for each register to the copy that is proven. See
    # history.py. It helps with checkers that follow the design one cycle later.
    history_registers: bool = False


@dataclass(frozen=True)
class Effort:
    """How hard the solvers try, see engines.py. Each limit is counted and none is a time, so a
    slow machine comes to the same end as a fast one. For ``mutation.method: certified``."""

    pdr_frames: int = 400  # abc pdr -F: time frames
    pdr_conflicts: int = 200_000  # abc pdr -C: conflicts in one call of the SAT solver
    induction_depth: int = 24  # cycles of the k-induction
    search_conflicts: int = 200_000  # abc bmc3 -C: the search for a witness before the proof
    # Cycles that a kill may come later than the first difference at an output.
    witness_margin: int = 4
    ric3: str = "auto"  # a second opinion only. auto: if it is on PATH; on: it must be; off


@dataclass(frozen=True)
class Simulate:
    """The simulation before the proofs, see simulation.py. It can only add kills, and only save
    time. For ``mutation.method: certified``."""

    mode: str = "auto"  # auto: if there is a C++ compiler; on: there must be one; off
    episodes: int = 96  # random runs from the reset on
    cycles: int = 64  # of a run; every eighth one is four times as long
    # Random runs for each mutant that no assertion has killed in the runs above, and as many that
    # may break the assume properties, for each mutant that still looks like the design. 0: none.
    deep_episodes: int = 768
    # Mutants in one compiled model. Less needs less memory and more time, and finds the same.
    # 0: all of them in one.
    meta_chunk_size: int = 128
    confirm: int = 3  # kills of each split that the formal engine repeats as a control
    timeout: int = 1800  # a fuse only


@dataclass(frozen=True)
class Mutation:
    # "certified" is the method of lemma-gate 1.0. "bounded" is that of the releases before, with
    # which their sealed records are replayed. See verdicts.py.
    method: str = "certified"
    seed: int = 1
    max_mutants: int = 100  # 0: every mutant
    held_out_fraction: float = 0.4
    tuning_threshold: float = 0.9
    held_out_threshold: float = 0.9
    timeout: int = 120
    # Prove which survivors no checker of the ports can kill. The rate that is judged leaves out
    # those that equal the design without any assumption of the suite ("certified"), those that
    # equal it under its assumptions ("effective"), or none ("raw"). Every rate is reported.
    equivalence: bool = True
    equivalence_timeout: int = 300
    equivalence_engine: str = "abc pdr"
    threshold_basis: str = "certified"
    # The RTL files to mutate. Empty: all of them. Limit this to the block under
    # test when the list holds packages and library cells.
    targets: tuple[str, ...] = ()
    # The kinds of faults to make, see faults.py. The default is that of the releases
    # before v0.5.0, so an older config gives the mutants that it always gave.
    fault_classes: tuple[str, ...] = (OPERATOR,)
    # The settings for a large design, see scaling.py. Each is off unless it is set.
    # Outputs of the top module. Mutants are made only in logic that can reach one of them, and
    # are compared with the design only there.
    coi_targets: tuple[str, ...] = ()
    # "equal" draws max_mutants, the same number for each fault class. "stratified" draws up to
    # max_mutants_per_split for each split, in proportion to the size of the classes, and adds
    # confidence intervals to both kill rates. "sequential" grades in the order of the seed, and
    # stops when it is clear on which side of the threshold the rate is.
    sampling: str = "equal"
    sequential_batch: int = 20  # mutants of a split between two looks at its rate
    max_mutants_per_split: int = 0
    # Give each solver job only the logic that its question can see.
    cone_slicing: bool = False
    # Between the induction step and the proof on the whole miter: follow only those registers over
    # time that the fault can change, see merge.py. It is for equivalent faults of a large design.
    local_state: bool = False
    # Classes of which every mutant is graded and none is left to a sample. max_mutants and
    # max_mutants_per_split then limit the other classes only. A class named here is also made.
    strict_coverage_classes: tuple[str, ...] = ()
    # Whole classes that are held out: no tuning score shows that such a fault exists. All of their
    # mutants are graded. A split inside each class only asks if a suite was fitted to single
    # faults. This asks if it was fitted to the kinds of faults that it was shown.
    holdout_families: tuple[str, ...] = ()
    # So many more classes, drawn by the secret salt. Then not even this file names them.
    holdout_families_drawn: int = 0
    # Take the outputs that carry an alert, an error, a lock or a privilege as coi_targets. They
    # are known by their names, see faults.py.
    security_coi: bool = False
    # The lower bound of the 95 % interval of a sample must meet the threshold, and not only the
    # measured rate. If every mutant was graded, there is no sampling error, and the rate counts.
    strict_ci_gate: bool = True

    @property
    def certified(self) -> bool:
        return self.method == "certified"

    @property
    def classified(self) -> bool:
        """True if there is more than operator mutants, and so a class to report for each."""
        return self.fault_classes != (OPERATOR,)

    @property
    def stratified(self) -> bool:
        return self.sampling == "stratified"

    @property
    def scaled(self) -> bool:
        """True if a setting for large designs is used. Then the attestation says how large the
        design is and what the run took."""
        return bool(self.coi_targets) or self.security_coi or self.stratified or self.cone_slicing

    @property
    def sequential(self) -> bool:
        return self.sampling == "sequential"


@dataclass(frozen=True)
class Suite:
    """How a suite that was written for another tool is read. Each setting is off by default."""

    # Expand the macros of the SVA files, such as `ASSERT, with the preprocessor of Verilator.
    expand_macros: bool = False
    # Macros that are defined for the SVA files only, for example FPV_ON.
    defines: tuple[str, ...] = ()
    # Statements that are taken out before the run. The attestation names each, with the reason.
    # A statement that the engine cannot check and that is not named here stops the run.
    set_aside: tuple[str, ...] = ()
    # Grade the assertions that stand in the RTL files too. They are part of a suite if the
    # authors of the design wrote them there. Without this setting they are checked, but a fault
    # that only they notice counts as a survivor.
    inline: bool = False

    @property
    def used(self) -> bool:
        return self != Suite()


@dataclass(frozen=True)
class Assurance:
    """The audit of the assertions that pass, see assurance.py."""

    enabled: bool = False
    # How many weakened or tightened copies of the assertions are checked. What is left out is
    # counted in the record.
    max_clauses: int = 200
    timeout: int = 120  # of one solver job
    # Findings that fail the gate. Without any, the record is for a person to read.
    fail_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class Policy:
    """What the customer accepts. lemma-gate measures; these rules are not part of its method.

    The first four are the thresholds of the gate under the name that belongs to a policy. Each of
    them can stand here or in ``mutation``, and not in both. After ``load`` they are always filled.
    """

    name: str = "gate-thresholds"
    version: str = "1"
    min_tuning_effectiveness: float | None = None  # mutation.tuning_threshold
    min_held_out_effectiveness: float | None = None  # mutation.held_out_threshold
    basis: str | None = None  # mutation.threshold_basis
    require_lower_bound: bool | None = None  # mutation.strict_ci_gate
    # The least share of the declared faults whose check ended, and of the graded faults with a
    # conclusive class. What is missing below 100 % is an open point, also if the policy allows it.
    min_completeness: float = 0.95
    min_certainty: float = 0.95
    # An open fault of these classes is an open point, whatever the rate is.
    review_open_faults: tuple[str, ...] = SECURITY
    # The SHA-256 of the held-out faults, declared before the run. See ``declare-holdout``.
    held_out_sha256: str = ""
    require_predeclared_holdout: bool = False
    require_replay: bool = False
    # With --mode enforce: does CONDITIONAL pass?
    accept_conditional: bool = False
    # The least share of the ``requirements`` that a proven assertion covers. 0: not asked.
    min_requirement_coverage: float = 0.0
    # Assertions that a person looked at and that are no copy of the RTL, although lemma-gate
    # suspects them. Without this, a suspect does not count for the certified kill rate.
    accepted_rtl_copies: tuple[str, ...] = ()
    # A named set of rules, see profiles.py. What this file says itself wins over it.
    profile: str = ""
    # With --mode enforce: does CONDITIONAL pass if no open point is blocking?
    accept_advisory: bool = False
    # The kinds of open points that are blocking. The others are advisory.
    blocking: tuple[str, ...] = BLOCKING


# {setting of the policy: the older name of the same threshold in ``mutation``}
POLICY_NAMES = {
    "min_tuning_effectiveness": "tuning_threshold",
    "min_held_out_effectiveness": "held_out_threshold",
    "basis": "threshold_basis",
    "require_lower_bound": "strict_ci_gate",
}


@dataclass(frozen=True)
class CopyCheck:
    """The search for assertions that repeat the RTL, see distance.py. It is on by default with
    ``mutation.method: certified``."""

    enabled: bool = True
    # "structure": an expression that is written like one in the design, and proven equal to it.
    # "meaning": every expression that is proven equal to a signal inside the design. This one
    # also suspects an independent assertion, if the specification is precise.
    rule: str = "structure"
    min_copied_cells: int = 8  # operators and registers of such an expression
    # For "meaning" only: an assertion with at least ``min_cells`` operators is a suspect too, if
    # that is this share of the logic behind the outputs that it reads.
    max_cone_share: float = 0.6
    min_cells: int = 12


@dataclass(frozen=True)
class Requirement:
    """One entry of ``requirements``. An assertion names it with ``// @req:<id>``."""

    id: str
    text: str = ""
    line: int = 0  # in lemma.yaml


@dataclass(frozen=True)
class Qualifier:
    """One entry of ``output_qualifiers``: ``output`` means something only while ``when`` is 1."""

    output: str
    when: str  # a one-bit port or field, with "!" in front for the other value
    line: int = 0  # in lemma.yaml


@dataclass(frozen=True)
class Agent:
    """Who may write the assertions: one model, named here before the run."""

    provider: str = ""
    model: str = ""
    effort: str = "high"
    max_rounds: int = 4
    # The silent scratchpad, see lemma_agent/scratchpad.py: how many candidates the model writes
    # for each requirement, over both tracks. 0 switches it off.
    candidates: int = 4
    # There is no fallback to another model. The setting exists so that a config can say so.
    allow_model_fallback: bool = False
    # For the provider cli_exec only, see CliExec in lemma_agent/providers.py.
    command: tuple[str, ...] = ()
    answer: str = "text"
    answer_field: str = "result"
    model_field: str = ""
    pass_env: tuple[str, ...] = ()
    # For the provider openai_compat only, see LocalOpenAI there.
    base_url: str = ""
    allow_public_endpoint: bool = False

    def record(self, certified: bool = True) -> dict[str, Any]:
        """The settings as JSON. Those of one provider are left out for the others. The address
        of a server in your network is nobody else's business, so it is left out always."""
        values = {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(self).items()}
        if not certified:
            del values["candidates"]  # releases before 1.0 had no scratchpad
        for provider, names in _OWN.items():
            for name in names:
                if provider != self.provider or name == "base_url":
                    del values[name]
        return values


# The settings that only one provider reads.
_OWN = {
    "cli_exec": ("command", "answer", "answer_field", "model_field", "pass_env"),
    "openai_compat": ("base_url", "allow_public_endpoint"),
}

FRONTENDS = ("slang", "verilog")
PROVIDERS = ("anthropic", "openai", "openai_compat", "claude-cli", "cli_exec")
EFFORTS = ("high", "xhigh", "max")
CANDIDATES = (0, 2, 4, 6, 8)
# What an agent is shown of a surviving mutant: how the ports differ, and nothing else.
WITNESS_MODES = ("port_miter_only",)
METHODS = ("certified", "bounded")
BASES = ("certified", "effective", "raw")
RIC3 = ("auto", "on", "off")
COPY_RULES = ("structure", "meaning")
ZERO_KILL, DEAD_CLAUSE, OVER_CONSTRAINT = "zero_kill", "dead_clause", "over_constraint"
FINDINGS = (ZERO_KILL, DEAD_CLAUSE, OVER_CONSTRAINT)
SAMPLINGS = ("equal", "stratified", "sequential")


@dataclass(frozen=True)
class Config:
    path: Path
    top: str
    clock: str
    reset: Reset | None
    rtl: tuple[Path, ...]
    sva: tuple[Path, ...]
    headers: tuple[Path, ...] = ()
    defines: dict[str, str] = field(default_factory=dict)
    parameters: dict[str, str] = field(default_factory=dict)
    frontend: str = "slang"
    port_only_sva: bool = False
    witness_mode: str = WITNESS_MODES[0]
    lint: Lint = Lint()
    formal: Formal = Formal()
    mutation: Mutation = Mutation()
    agent: Agent | None = None
    # Several clocks that have no fixed relation to each other, see multiclock.py.
    multiclock: bool = False
    more_clocks: tuple[str, ...] = ()  # every clock besides ``clock``
    more_resets: tuple[Reset, ...] = ()  # every reset besides ``reset``
    suite: Suite = Suite()
    assurance: Assurance = Assurance()
    policy: Policy = Policy()
    effort: Effort = Effort()
    simulation: Simulate = Simulate()
    copy_check: CopyCheck = CopyCheck()
    output_qualifiers: tuple[Qualifier, ...] = ()
    requirements: tuple[Requirement, ...] = ()
    policy_declared: bool = False  # True if the config has a section ``policy``; no setting
    # {setting: line} of lemma.yaml, for the source pointers of a record; no setting
    lines: dict[str, int] = field(default_factory=dict)
    options: tuple[str, ...] = ()  # of the command line, if they change the grade; no setting

    @property
    def inputs(self) -> tuple[Path, ...]:
        return (*self.rtl, *self.headers, *self.sva)

    @property
    def clocks(self) -> tuple[str, ...]:
        return (self.clock, *self.more_clocks)

    @property
    def resets(self) -> tuple[Reset, ...]:
        return (*([self.reset] if self.reset else []), *self.more_resets)

    @property
    def mutated(self) -> tuple[Path, ...]:
        """The RTL files that get mutants, in the order of ``rtl``."""
        base, targets = self.path.parent, self.mutation.targets
        chosen = {(base / t).resolve() for t in targets}
        return tuple(p for p in self.rtl if p in chosen or not targets)

    @property
    def root(self) -> Path:
        """The deepest directory that holds the config and every input file."""
        folders = [self.path.parent, *(p.parent for p in self.inputs), *self.include_folders]
        return Path(os.path.commonpath(folders))

    @cached_property
    def include_folders(self) -> tuple[Path, ...]:
        """Where ```include`` is looked up: the folder of each header, and for a name with a path,
        as in ``"common_cells/registers.svh"``, the folder that this path starts from."""
        asked = set()
        for path in self.inputs:
            asked |= set(_INCLUDE.findall(path.read_text(encoding="utf-8", errors="replace")))
        found = {header.parent for header in self.headers}
        for name in asked:
            for header in self.headers:
                if "/" in name and header.as_posix().endswith("/" + name):
                    found.add(header.parents[name.count("/")])
        return tuple(sorted(found))

    @property
    def include_names(self) -> list[str]:
        """The same folders as the tools see them, below ``root``."""
        return sorted(folder.relative_to(self.root).as_posix() for folder in self.include_folders)

    def name(self, path: Path) -> str:
        """The stable name of an input file: its POSIX path below ``root``."""
        return path.relative_to(self.root).as_posix()


def load(path: str | Path, method: str | None = None) -> Config:
    """Read a config. ``method`` replaces ``mutation.method``, for the replay of a record that an
    earlier release sealed: its config cannot name a method, because its hash is in the record."""
    path = Path(path).resolve()
    try:
        text = path.read_text(encoding="utf-8")
        raw = yaml.safe_load(text)
    except OSError as error:
        raise ConfigError(f"cannot read {path}: {error.strerror}") from error
    except yaml.YAMLError as error:
        raise ConfigError(f"{path.name} is not valid YAML: {error}") from error
    if not isinstance(raw, dict):
        raise ConfigError(f"{path.name} must be a mapping")

    no_settings = {"path", "options", "policy_declared", "lines"}
    known = {f.name for f in fields(Config)} - no_settings | {"version"}
    _reject_unknown(raw, known, path.name)
    if raw.get("version") != 1:
        raise ConfigError("'version' must be 1")

    if (method or (raw.get("mutation") or {}).get("method")) != "bounded":  # it refuses a profile
        raw = profiles.fill(raw, POLICY_NAMES)
    clock = _identifier(raw, "clock")
    reset = None
    if raw.get("reset") is not None:
        reset = _reset(raw, "reset")

    frontend = raw.get("frontend", "slang")
    if frontend not in FRONTENDS:
        raise ConfigError(f"'frontend' must be one of: {', '.join(FRONTENDS)}")
    port_only = raw.get("port_only_sva", False)
    if not isinstance(port_only, bool):
        raise ConfigError("'port_only_sva' must be true or false")
    witness_mode = raw.get("witness_mode", WITNESS_MODES[0])
    if witness_mode not in WITNESS_MODES:
        raise ConfigError(f"'witness_mode' must be one of: {', '.join(WITNESS_MODES)}")

    multiclock = raw.get("multiclock", False)
    if not isinstance(multiclock, bool):
        raise ConfigError("'multiclock' must be true or false")
    lines = setting_lines(text)
    more_clocks, more_resets = raw.get("more_clocks") or [], raw.get("more_resets") or []
    if not isinstance(more_clocks, list) or not isinstance(more_resets, list):
        raise ConfigError("'more_clocks' and 'more_resets' must be lists")

    config = Config(
        path=path,
        top=_identifier(raw, "top"),
        clock=clock,
        reset=reset,
        rtl=_files(raw, "rtl", path.parent, required=True),
        sva=_files(raw, "sva", path.parent, required="sva" not in raw),
        headers=_files(raw, "headers", path.parent, required=False),
        defines=_names(raw, "defines", r"[\w']*"),
        parameters=_names(raw, "parameters", r"[\w']+"),
        frontend=frontend,
        port_only_sva=port_only,
        witness_mode=witness_mode,
        lint=_section(raw, "lint", Lint),
        formal=_section(raw, "formal", Formal),
        mutation=_section(raw, "mutation", Mutation),
        agent=_section(raw, "agent", Agent) if raw.get("agent") is not None else None,
        multiclock=multiclock,
        more_clocks=tuple(_identifier({"more_clocks": c}, "more_clocks") for c in more_clocks),
        more_resets=tuple(_reset({"more_resets": r}, "more_resets") for r in more_resets),
        suite=_section(raw, "suite", Suite),
        assurance=_section(raw, "assurance", Assurance),
        policy=_section(raw, "policy", Policy),
        effort=_section(raw, "effort", Effort),
        simulation=_section(raw, "simulation", Simulate),
        copy_check=_section(raw, "copy_check", CopyCheck),
        output_qualifiers=_qualifiers(raw, lines),
        requirements=_requirements(raw, lines),
        policy_declared=raw.get("policy") is not None,
        lines=lines,
    )
    config = _one_home(_with_method(config, raw, method), raw)
    mutation = config.mutation
    config = replace(
        config,
        mutation=replace(
            mutation,
            fault_classes=in_full(mutation.fault_classes),
            strict_coverage_classes=in_full(mutation.strict_coverage_classes),
            holdout_families=in_full(mutation.holdout_families),
        ),
    )
    _check_ranges(config)
    return _security_targets(_make_strict(hold_out(config, config.mutation.holdout_families)))


def _with_method(config: Config, raw: dict, method: str | None) -> Config:
    """The defaults of ``bounded`` are those of the releases that had only that method."""
    mutation = config.mutation if method is None else replace(config.mutation, method=method)
    if mutation.method not in METHODS:
        raise ConfigError(f"'mutation.method' must be one of: {', '.join(METHODS)}")
    if not mutation.certified:
        given = raw.get("mutation") or {}
        old = {"threshold_basis": "effective", "strict_ci_gate": False}
        mutation = replace(mutation, **{k: v for k, v in old.items() if k not in given})
    return replace(config, mutation=mutation)


def setting_lines(text: str) -> dict[str, int]:
    """{"policy.min_certainty": line} of every setting, and "requirements.<id>" of each entry."""
    found: dict[str, int] = {}

    def walk(node: yaml.Node, path: str) -> None:
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                name = f"{path}{key.value}"
                found[name] = key.start_mark.line + 1
                walk(value, f"{name}.")
        elif isinstance(node, yaml.SequenceNode):
            for item in node.value:
                if isinstance(item, yaml.MappingNode):
                    names = {k.value: v.value for k, v in item.value}
                    if isinstance(names.get("id"), str):
                        found[f"{path}{names['id']}"] = item.start_mark.line + 1
                elif isinstance(item, yaml.ScalarNode):
                    found[f"{path}{item.value}"] = item.start_mark.line + 1

    if node := yaml.compose(text, Loader=yaml.SafeLoader):
        walk(node, "")
    return found


def _qualifiers(raw: dict, lines: dict[str, int]) -> tuple[Qualifier, ...]:
    given = raw.get("output_qualifiers") or {}
    if not isinstance(given, dict):
        raise ConfigError("'output_qualifiers' must be a mapping of an output to its qualifier")
    for output, when in given.items():
        name = r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*"
        if not re.fullmatch(name, str(output)) or not re.fullmatch(f"!?{name}", str(when)):
            raise ConfigError(
                f"'output_qualifiers.{output}' must be a port or a field, with '!' in front for "
                "a qualifier that is active low"
            )
    return tuple(
        Qualifier(str(o), str(w), lines.get(f"output_qualifiers.{o}", 0)) for o, w in given.items()
    )


def _requirements(raw: dict, lines: dict[str, int]) -> tuple[Requirement, ...]:
    """Each entry is an id, or a mapping with ``id`` and ``text``."""
    given = raw.get("requirements") or []
    if not isinstance(given, list):
        raise ConfigError("'requirements' must be a list")
    found = []
    for entry in given:
        entry = {"id": entry} if isinstance(entry, str) else entry
        if (
            not isinstance(entry, dict)
            or not set(entry) <= {"id", "text"}
            or not all(isinstance(v, str) for v in entry.values())
            or not re.fullmatch(REQUIREMENT_ID, entry.get("id", ""))
        ):
            raise ConfigError(f"'requirements': {entry!r} is no id, and no mapping of id and text")
        found.append(Requirement(line=lines.get(f"requirements.{entry['id']}", 0), **entry))
    if len({r.id for r in found}) != len(found):
        raise ConfigError("'requirements' names an id twice")
    return tuple(found)


def _one_home(config: Config, raw: dict) -> Config:
    """Give the thresholds of the policy to the gate, and those of the gate to the policy."""
    given = raw.get("mutation") or {}
    policy, mutation = config.policy, config.mutation
    for ours, theirs in POLICY_NAMES.items():
        value = getattr(policy, ours)
        if value is None:
            policy = replace(policy, **{ours: getattr(mutation, theirs)})
        elif theirs in given:
            raise ConfigError(f"'policy.{ours}' and 'mutation.{theirs}' are one setting; keep one")
        else:
            mutation = replace(mutation, **{theirs: value})
    policy = replace(policy, review_open_faults=in_full(policy.review_open_faults))
    return replace(config, policy=policy, mutation=mutation)


def named_classes(names: Iterable[str]) -> tuple[str, ...]:
    """What follows ``--strict-coverage``, with the full names."""
    asked = in_full(tuple(dict.fromkeys(names)))
    if not asked or not set(asked) <= set(CLASSES):
        raise ConfigError(f"--strict-coverage must name some of: {', '.join((*SHORT, *CLASSES))}")
    return asked


def with_strict_coverage(config: Config, names: Iterable[str]) -> Config:
    """``--strict-coverage``: grade every mutant of these classes too. It can only add classes."""
    asked = named_classes(names)
    every = set(asked) | set(config.mutation.strict_coverage_classes)
    ordered = tuple(c for c in CLASSES if c in every)
    mutation = replace(config.mutation, strict_coverage_classes=ordered)
    shown = ",".join(c for c in CLASSES if c in asked)
    return _make_strict(replace(config, mutation=mutation, options=("--strict-coverage", shown)))


def hold_out(config: Config, families: Iterable[str]) -> Config:
    """Hold out these classes as a whole. A sample of a class would leave its rate open, and there
    is no second half that could make up for that, so every mutant of them is graded."""
    m, families = config.mutation, set(families)
    if not families:
        return config
    whole = tuple(c for c in CLASSES if c in families)
    strict = tuple(c for c in CLASSES if c in {*m.strict_coverage_classes, *families})
    mutation = replace(m, holdout_families=whole, strict_coverage_classes=strict)
    return replace(config, mutation=mutation)


def _make_strict(config: Config) -> Config:
    """A class that must be covered in full is made, also if ``fault_classes`` leaves it out."""
    strict, made = config.mutation.strict_coverage_classes, config.mutation.fault_classes
    if set(strict) <= set(made):
        return config
    every = tuple(c for c in CLASSES if c in {*strict, *made})
    return replace(config, mutation=replace(config.mutation, fault_classes=every))


def _security_targets(config: Config) -> Config:
    if not config.mutation.security_coi:
        return config
    from . import faults, ports  # they need this module

    source = ports.top_source(config).read_text(encoding="utf-8")
    found = faults.security_outputs(source, config.top)
    if not found:
        raise ConfigError(
            f"'mutation.security_coi': no output of {config.top} is named like an alert, an "
            "error, a lock or a privilege; name the outputs in 'mutation.coi_targets'"
        )
    return replace(config, mutation=replace(config.mutation, coi_targets=found))


def _reject_unknown(raw: dict, known: set[str], where: str) -> None:
    unknown = sorted(str(key) for key in raw if key not in known)
    if unknown:
        raise ConfigError(f"{where}: unknown setting(s): {', '.join(unknown)}")


def _reset(raw: dict, key: str) -> Reset:
    reset = _section(raw, key, Reset)
    _identifier({f"{key}.signal": reset.signal}, f"{key}.signal")
    if reset.active not in ("low", "high"):
        raise ConfigError(f"'{key}.active' must be low or high")
    return reset


def _names(raw: dict, key: str, pattern: str) -> dict[str, str]:
    values = raw.get(key) or {}
    if not isinstance(values, dict):
        raise ConfigError(f"'{key}' must be a mapping")
    for name, value in values.items():
        plain = re.fullmatch(r"\w+", str(name)) and re.fullmatch(pattern, str(value))
        if not plain or (key == "parameters" and isinstance(value, bool)):
            raise ConfigError(f"'{key}.{name}' must be a plain name and value")
    return {str(k): str(v) for k, v in values.items()}


def _identifier(raw: dict, key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_]\w*", value):
        raise ConfigError(f"'{key}' must be a SystemVerilog identifier")
    return value


def _files(raw: dict, key: str, base: Path, required: bool) -> tuple[Path, ...]:
    entries = raw.get(key) or []
    if not isinstance(entries, list) or not all(isinstance(e, str) for e in entries):
        raise ConfigError(f"'{key}' must be a list of file names")
    if required and not entries:
        raise ConfigError(f"'{key}' must name at least one file")
    paths = []
    for entry in entries:
        path = (base / entry).resolve()
        if not path.is_file():
            raise ConfigError(f"'{key}': no such file: {entry}")
        # The tool scripts that lemma-gate writes separate file names by spaces.
        if not re.fullmatch(r"[\w./+-]+", entry):
            raise ConfigError(f"'{key}': unsupported character in file name: {entry!r}")
        paths.append(path)
    if len(set(paths)) != len(paths):
        raise ConfigError(f"'{key}' names a file twice")
    return tuple(paths)


def _section(raw: dict, key: str, cls: type) -> Any:
    values = raw.get(key)
    values = {} if values is None else values
    if not isinstance(values, dict):
        raise ConfigError(f"'{key}' must be a mapping")
    _reject_unknown(values, {f.name for f in fields(cls)}, f"'{key}'")
    clean: dict[str, Any] = {}
    for f in fields(cls):
        if f.name not in values:
            continue
        value, kind = values[f.name], str(f.type)
        if kind.startswith("tuple"):
            # A command is run without a shell, so any printable word is allowed in it.
            pattern = {"targets": r"[\w./+-]+", "command": r"[^\x00-\x1f]+"}.get(f.name, r"\w+")
            ok = isinstance(value, list) and all(re.fullmatch(pattern, str(v)) for v in value)
            value = tuple(str(v) for v in value) if ok else value
        elif kind.startswith("float"):
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif kind == "int":
            ok = isinstance(value, int) and not isinstance(value, bool)
        elif kind.startswith("bool"):
            ok = isinstance(value, bool)
        else:
            # An engine can be a list of ABC commands. A model name can hold a slash or a colon.
            pattern = r"[\w./:-]+" if cls is Agent else r"[\w .=;-]+"
            ok = isinstance(value, str) and re.fullmatch(pattern, value) is not None
            # A policy can write down that no holdout is declared. A model must have a name.
            ok = ok or (cls is Policy and value == f.default)
        if not ok:
            raise ConfigError(f"'{key}.{f.name}' has an invalid value: {value!r}")
        clean[f.name] = value
    try:
        return cls(**clean)
    except TypeError as error:
        raise ConfigError(f"'{key}' is incomplete: {error}") from error


def _check_ranges(config: Config) -> None:
    m, f = config.mutation, config.formal
    for name, value in (
        ("formal.depth", f.depth),
        ("formal.timeout", f.timeout),
        ("mutation.max_mutants", m.max_mutants + m.certified),
        ("mutation.timeout", m.timeout),
        ("mutation.equivalence_timeout", m.equivalence_timeout),
        ("assurance.max_clauses", config.assurance.max_clauses),
        ("assurance.timeout", config.assurance.timeout),
        ("mutation.sequential_batch", m.sequential_batch),
        ("effort.pdr_frames", config.effort.pdr_frames),
        ("effort.pdr_conflicts", config.effort.pdr_conflicts),
        ("effort.induction_depth", config.effort.induction_depth),
        ("effort.search_conflicts", config.effort.search_conflicts),
        ("simulation.episodes", config.simulation.episodes),
        ("simulation.cycles", config.simulation.cycles),
        ("simulation.timeout", config.simulation.timeout),
        ("copy_check.min_cells", config.copy_check.min_cells),
        ("copy_check.min_copied_cells", config.copy_check.min_copied_cells),
    ):
        if value < 1:
            raise ConfigError(f"'{name}' must be at least 1")
    if config.effort.ric3 not in RIC3:
        raise ConfigError(f"'effort.ric3' must be one of: {', '.join(RIC3)}")
    if config.simulation.mode not in RIC3:
        raise ConfigError(f"'simulation.mode' must be one of: {', '.join(RIC3)}")
    if config.simulation.confirm < 0:
        raise ConfigError("'simulation.confirm' must be at least 0")
    if min(config.simulation.deep_episodes, config.simulation.meta_chunk_size) < 0:
        raise ConfigError(
            "'simulation.deep_episodes' and 'simulation.meta_chunk_size' must be at least 0"
        )
    if config.effort.witness_margin < 0:
        raise ConfigError("'effort.witness_margin' must be at least 0")
    if config.copy_check.rule not in COPY_RULES:
        raise ConfigError(f"'copy_check.rule' must be one of: {', '.join(COPY_RULES)}")
    if not 0 < config.copy_check.max_cone_share <= 1:
        raise ConfigError("'copy_check.max_cone_share' must be above 0 and at most 1")
    _check_clocks(config)
    _check_method(config)
    if not set(config.assurance.fail_on) <= set(FINDINGS):
        raise ConfigError(f"'assurance.fail_on' must name some of: {', '.join(FINDINGS)}")
    if config.assurance.fail_on and not config.assurance.enabled:
        raise ConfigError("'assurance.fail_on' needs 'assurance.enabled: true'")
    _check_policy(config.policy, config.requirements)
    for name in ("defines", "inline"):
        if getattr(config.suite, name) and not config.suite.expand_macros:
            raise ConfigError(f"'suite.{name}' needs 'suite.expand_macros: true'")
    if config.suite.inline and config.frontend != "slang":
        raise ConfigError("'suite.inline' needs 'frontend: slang'")
    if config.agent:
        _check_agent(config.agent)
    for target in m.targets:
        if (config.path.parent / target).resolve() not in config.rtl:
            raise ConfigError(f"'mutation.targets': {target} is not in 'rtl'")
    if not m.fault_classes or not set(m.fault_classes) <= set(CLASSES):
        raise ConfigError(f"'mutation.fault_classes' must name some of: {', '.join(CLASSES)}")
    if not set(m.strict_coverage_classes) <= set(CLASSES):
        raise ConfigError(
            f"'mutation.strict_coverage_classes' must name some of: {', '.join(CLASSES)}"
        )
    whole, drawn = m.holdout_families, m.holdout_families_drawn
    if not set(whole) <= set(m.fault_classes):
        raise ConfigError("'mutation.holdout_families' must name some of the 'fault_classes'")
    if drawn < 0:
        raise ConfigError("'mutation.holdout_families_drawn' must be at least 0")
    if (whole or drawn) and len(whole) + drawn >= len(m.fault_classes):
        raise ConfigError("the held-out families must leave a fault class for the tuning split")
    for name in ("fault_classes", "strict_coverage_classes", "holdout_families"):
        if len(set(getattr(m, name))) != len(getattr(m, name)):
            raise ConfigError(f"'mutation.{name}' names a class twice")
    if m.security_coi and m.coi_targets:
        raise ConfigError("'mutation.security_coi' finds the 'mutation.coi_targets'; set only one")
    if m.strict_ci_gate and not m.stratified and not m.certified:
        raise ConfigError("'mutation.strict_ci_gate' needs 'mutation.sampling: stratified'")
    if m.threshold_basis not in BASES:
        raise ConfigError(f"'mutation.threshold_basis' must be one of: {', '.join(BASES)}")
    if m.sampling not in SAMPLINGS:
        raise ConfigError(f"'mutation.sampling' must be one of: {', '.join(SAMPLINGS)}")
    if m.stratified and m.max_mutants_per_split < 1:
        raise ConfigError("'mutation.sampling: stratified' needs 'mutation.max_mutants_per_split'")
    if m.max_mutants_per_split and m.sampling == "equal":
        raise ConfigError("'mutation.max_mutants_per_split' needs 'mutation.sampling: stratified'")
    if len(set(m.coi_targets)) != len(m.coi_targets):
        raise ConfigError("'mutation.coi_targets' names an output twice")
    if m.scaled and config.frontend != "slang":
        raise ConfigError("the settings for a large design need 'frontend: slang'")
    if not m.equivalence and m.threshold_basis != "raw":
        raise ConfigError("'mutation.equivalence: false' needs 'mutation.threshold_basis: raw'")
    if not 0 < m.held_out_fraction < 1:
        raise ConfigError("'mutation.held_out_fraction' must be between 0 and 1")
    for name, value in (
        ("mutation.tuning_threshold", m.tuning_threshold),
        ("mutation.held_out_threshold", m.held_out_threshold),
    ):
        if not 0 <= value <= 1:
            raise ConfigError(f"'{name}' must be from 0 to 1")


def _check_method(config: Config) -> None:
    """What only the method ``certified`` can do."""
    m = config.mutation
    if m.certified:
        if m.sequential and m.strict_coverage_classes:
            raise ConfigError("'mutation.sampling: sequential' has no 'strict_coverage_classes'")
        if m.sequential and (m.holdout_families or m.holdout_families_drawn):
            raise ConfigError("'mutation.sampling: sequential' has no 'holdout_families'")
        return
    for name, used in (
        ("mutation.threshold_basis: certified", m.threshold_basis == "certified"),
        ("mutation.sampling: sequential", m.sequential),
        ("mutation.holdout_families", bool(m.holdout_families or m.holdout_families_drawn)),
        ("output_qualifiers", bool(config.output_qualifiers)),
        ("requirements", bool(config.requirements)),
        ("policy.min_requirement_coverage", config.policy.min_requirement_coverage > 0),
        ("policy.accepted_rtl_copies", bool(config.policy.accepted_rtl_copies)),
        ("policy.profile", bool(config.policy.profile)),
        ("mutation.max_mutants: 0", m.max_mutants == 0),
        ("the fault classes of RTL bugs", not set(m.fault_classes) <= set(CLASSES_1_0)),
    ):
        if used:
            raise ConfigError(f"'{name}' needs 'mutation.method: certified'")


def _check_policy(policy: Policy, requirements: tuple[Requirement, ...]) -> None:
    for name in ("min_tuning_effectiveness", "min_held_out_effectiveness", "min_completeness",
                 "min_certainty", "min_requirement_coverage"):  # fmt: skip
        if not 0 <= getattr(policy, name) <= 1:
            raise ConfigError(f"'policy.{name}' must be from 0 to 1")
    if policy.profile and policy.profile not in profiles.PROFILES:
        raise ConfigError(f"'policy.profile' must be one of: {', '.join(profiles.PROFILES)}")
    if not set(policy.blocking) <= set(profiles.POINTS):
        raise ConfigError(f"'policy.blocking' must name some of: {', '.join(profiles.POINTS)}")
    if not set(policy.review_open_faults) <= set(CLASSES):
        raise ConfigError(f"'policy.review_open_faults' must name some of: {', '.join(CLASSES)}")
    if policy.min_requirement_coverage and not requirements:
        raise ConfigError("'policy.min_requirement_coverage' needs a list of 'requirements'")
    if policy.held_out_sha256 and not re.fullmatch(r"[0-9a-f]{64}", policy.held_out_sha256):
        raise ConfigError("'policy.held_out_sha256' must be the 64 digits of declare-holdout")


def _check_clocks(config: Config) -> None:
    if config.mutation.local_state and (config.multiclock or not config.mutation.certified):
        raise ConfigError("'mutation.local_state' needs 'method: certified' and one clock")
    if not config.multiclock:
        if config.more_clocks or config.more_resets:
            raise ConfigError("'more_clocks' and 'more_resets' need 'multiclock: true'")
        return
    signals = [*config.clocks, *(r.signal for r in config.resets)]
    if len(set(signals)) != len(signals):
        raise ConfigError("a clock or reset is named twice")
    if config.frontend != "slang":
        raise ConfigError("'multiclock' needs 'frontend: slang'")
    if config.formal.history_registers or config.mutation.cone_slicing:
        raise ConfigError(
            "'multiclock' cannot be used with 'formal.history_registers' or 'mutation.cone_slicing'"
        )


def _check_agent(agent: Agent) -> None:
    if agent.allow_model_fallback:
        raise ConfigError("'agent.allow_model_fallback' must be false: a run has one model")
    if agent.provider not in PROVIDERS:
        raise ConfigError(f"'agent.provider' must be one of: {', '.join(PROVIDERS)}")
    if not agent.model:
        raise ConfigError("'agent.model' must name the model exactly")
    if agent.effort not in EFFORTS:
        raise ConfigError(f"'agent.effort' must be one of: {', '.join(EFFORTS)}")
    if not 1 <= agent.max_rounds <= 4:
        raise ConfigError("'agent.max_rounds' must be from 1 to 4")
    if agent.candidates not in CANDIDATES:
        raise ConfigError("'agent.candidates' must be 0, 2, 4, 6 or 8: half of them for each track")
    default = Agent()
    for provider, names in _OWN.items():
        given = [n for n in names if getattr(agent, n) != getattr(default, n)]
        if given and provider != agent.provider:
            raise ConfigError(f"'agent.{given[0]}' is for the provider {provider} only")
    if agent.provider != "cli_exec":
        return
    if not agent.command:
        raise ConfigError("'agent.command' must hold the program and its arguments")
    if agent.answer not in ("text", "json"):
        raise ConfigError("'agent.answer' must be text or json")
    if agent.answer == "text" and agent.model_field:
        raise ConfigError("'agent.model_field' needs 'agent.answer: json'")
    if not agent.model_field and not any("{model}" in word for word in agent.command):
        raise ConfigError(
            "'agent.command' must name the model with {model}, or 'agent.model_field' must say "
            "where the answer names it"
        )
    if SALT_VARIABLE in agent.pass_env:
        raise ConfigError(f"'agent.pass_env' must not hold {SALT_VARIABLE}")
