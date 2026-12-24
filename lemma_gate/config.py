"""Load and validate lemma.yaml. Unknown or malformed settings are errors."""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

from .classes import CLASSES, OPERATOR
from .salt import SALT_VARIABLE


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
    # Add a one-cycle history register for each register to the copy that is proven. See
    # history.py. It helps with checkers that follow the design one cycle later.
    history_registers: bool = False


@dataclass(frozen=True)
class Mutation:
    seed: int = 1
    max_mutants: int = 100
    held_out_fraction: float = 0.4
    tuning_threshold: float = 0.9
    held_out_threshold: float = 0.9
    timeout: int = 120
    # Prove which survivors no checker of the ports can kill, and judge the rate
    # without them ("effective") or with them ("raw"). Both rates are reported.
    equivalence: bool = True
    equivalence_timeout: int = 300
    equivalence_engine: str = "abc pdr"
    threshold_basis: str = "effective"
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
    # confidence intervals to both kill rates.
    sampling: str = "equal"
    max_mutants_per_split: int = 0
    # Give each solver job only the logic that its question can see.
    cone_slicing: bool = False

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
        return bool(self.coi_targets) or self.stratified or self.cone_slicing


@dataclass(frozen=True)
class Agent:
    """Who may write the assertions: one model, named here before the run."""

    provider: str = ""
    model: str = ""
    effort: str = "high"
    max_rounds: int = 4
    # There is no fallback to another model. The setting exists so that a config can say so.
    allow_model_fallback: bool = False
    # For the provider cli_exec only, see CliExec in lemma_agent/providers.py.
    command: tuple[str, ...] = ()
    answer: str = "text"
    answer_field: str = "result"
    model_field: str = ""
    pass_env: tuple[str, ...] = ()

    def record(self) -> dict[str, Any]:
        """The settings as JSON. Those of cli_exec are left out for the other providers."""
        values = {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(self).items()}
        if self.provider != "cli_exec":
            for name in _CLI_EXEC:
                del values[name]
        return values


_CLI_EXEC = ("command", "answer", "answer_field", "model_field", "pass_env")

FRONTENDS = ("slang", "verilog")
PROVIDERS = ("anthropic", "openai", "claude-cli", "cli_exec")
EFFORTS = ("high", "xhigh", "max")
# What an agent is shown of a surviving mutant: how the ports differ, and nothing else.
WITNESS_MODES = ("port_miter_only",)
BASES = ("effective", "raw")
SAMPLINGS = ("equal", "stratified")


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

    @property
    def inputs(self) -> tuple[Path, ...]:
        return (*self.rtl, *self.headers, *self.sva)

    @property
    def mutated(self) -> tuple[Path, ...]:
        """The RTL files that get mutants, in the order of ``rtl``."""
        base, targets = self.path.parent, self.mutation.targets
        chosen = {(base / t).resolve() for t in targets}
        return tuple(p for p in self.rtl if p in chosen or not targets)

    @property
    def root(self) -> Path:
        """The deepest directory that holds the config and every input file."""
        return Path(os.path.commonpath([self.path.parent, *(p.parent for p in self.inputs)]))

    def name(self, path: Path) -> str:
        """The stable name of an input file: its POSIX path below ``root``."""
        return path.relative_to(self.root).as_posix()


def load(path: str | Path) -> Config:
    path = Path(path).resolve()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"cannot read {path}: {error.strerror}") from error
    except yaml.YAMLError as error:
        raise ConfigError(f"{path.name} is not valid YAML: {error}") from error
    if not isinstance(raw, dict):
        raise ConfigError(f"{path.name} must be a mapping")

    known = {f.name for f in fields(Config)} - {"path"} | {"version"}
    _reject_unknown(raw, known, path.name)
    if raw.get("version") != 1:
        raise ConfigError("'version' must be 1")

    clock = _identifier(raw, "clock")
    reset = None
    if raw.get("reset") is not None:
        reset = _section(raw, "reset", Reset)
        _identifier({"reset.signal": reset.signal}, "reset.signal")
        if reset.active not in ("low", "high"):
            raise ConfigError("'reset.active' must be low or high")

    frontend = raw.get("frontend", "slang")
    if frontend not in FRONTENDS:
        raise ConfigError(f"'frontend' must be one of: {', '.join(FRONTENDS)}")
    port_only = raw.get("port_only_sva", False)
    if not isinstance(port_only, bool):
        raise ConfigError("'port_only_sva' must be true or false")
    witness_mode = raw.get("witness_mode", WITNESS_MODES[0])
    if witness_mode not in WITNESS_MODES:
        raise ConfigError(f"'witness_mode' must be one of: {', '.join(WITNESS_MODES)}")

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
    )
    _check_ranges(config)
    return config


def _reject_unknown(raw: dict, known: set[str], where: str) -> None:
    unknown = sorted(str(key) for key in raw if key not in known)
    if unknown:
        raise ConfigError(f"{where}: unknown setting(s): {', '.join(unknown)}")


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
        elif kind == "float":
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif kind == "int":
            ok = isinstance(value, int) and not isinstance(value, bool)
        elif kind == "bool":
            ok = isinstance(value, bool)
        else:
            # An engine can be a list of ABC commands. A model name can hold a slash or a colon.
            pattern = r"[\w./:-]+" if cls is Agent else r"[\w .=;-]+"
            ok = isinstance(value, str) and re.fullmatch(pattern, value) is not None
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
        ("mutation.max_mutants", m.max_mutants),
        ("mutation.timeout", m.timeout),
        ("mutation.equivalence_timeout", m.equivalence_timeout),
    ):
        if value < 1:
            raise ConfigError(f"'{name}' must be at least 1")
    if config.agent:
        _check_agent(config.agent)
    for target in m.targets:
        if (config.path.parent / target).resolve() not in config.rtl:
            raise ConfigError(f"'mutation.targets': {target} is not in 'rtl'")
    if not m.fault_classes or not set(m.fault_classes) <= set(CLASSES):
        raise ConfigError(f"'mutation.fault_classes' must name some of: {', '.join(CLASSES)}")
    if len(set(m.fault_classes)) != len(m.fault_classes):
        raise ConfigError("'mutation.fault_classes' names a class twice")
    if m.threshold_basis not in BASES:
        raise ConfigError(f"'mutation.threshold_basis' must be one of: {', '.join(BASES)}")
    if m.sampling not in SAMPLINGS:
        raise ConfigError(f"'mutation.sampling' must be one of: {', '.join(SAMPLINGS)}")
    if m.stratified and m.max_mutants_per_split < 1:
        raise ConfigError("'mutation.sampling: stratified' needs 'mutation.max_mutants_per_split'")
    if m.max_mutants_per_split and not m.stratified:
        raise ConfigError("'mutation.max_mutants_per_split' needs 'mutation.sampling: stratified'")
    if len(set(m.coi_targets)) != len(m.coi_targets):
        raise ConfigError("'mutation.coi_targets' names an output twice")
    if m.scaled and config.frontend != "slang":
        raise ConfigError("the settings for a large design need 'frontend: slang'")
    if not m.equivalence and m.threshold_basis == "effective":
        raise ConfigError("'mutation.equivalence: false' needs 'mutation.threshold_basis: raw'")
    if not 0 < m.held_out_fraction < 1:
        raise ConfigError("'mutation.held_out_fraction' must be between 0 and 1")
    for name, value in (
        ("mutation.tuning_threshold", m.tuning_threshold),
        ("mutation.held_out_threshold", m.held_out_threshold),
    ):
        if not 0 <= value <= 1:
            raise ConfigError(f"'{name}' must be from 0 to 1")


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
    if agent.provider != "cli_exec":
        default = Agent()
        given = [n for n in _CLI_EXEC if getattr(agent, n) != getattr(default, n)]
        if given:
            raise ConfigError(f"'agent.{given[0]}' is for the provider cli_exec only")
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
