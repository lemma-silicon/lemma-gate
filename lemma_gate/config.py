"""Load and validate lemma.yaml. Unknown or malformed settings are errors."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml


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


@dataclass(frozen=True)
class Mutation:
    seed: int = 1
    max_mutants: int = 100
    held_out_fraction: float = 0.4
    tuning_threshold: float = 0.9
    held_out_threshold: float = 0.9
    timeout: int = 120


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
    lint: Lint = Lint()
    formal: Formal = Formal()
    mutation: Mutation = Mutation()

    @property
    def inputs(self) -> tuple[Path, ...]:
        return (*self.rtl, *self.headers, *self.sva)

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

    defines = raw.get("defines") or {}
    if not isinstance(defines, dict):
        raise ConfigError("'defines' must be a mapping")
    for key, value in defines.items():
        if not re.fullmatch(r"\w+", str(key)) or not re.fullmatch(r"[\w']*", str(value)):
            raise ConfigError(f"'defines.{key}' must be a plain name and value")

    config = Config(
        path=path,
        top=_identifier(raw, "top"),
        clock=clock,
        reset=reset,
        rtl=_files(raw, "rtl", path.parent, required=True),
        sva=_files(raw, "sva", path.parent, required=True),
        headers=_files(raw, "headers", path.parent, required=False),
        defines={str(k): str(v) for k, v in defines.items()},
        lint=_section(raw, "lint", Lint),
        formal=_section(raw, "formal", Formal),
        mutation=_section(raw, "mutation", Mutation),
    )
    _check_ranges(config)
    return config


def _reject_unknown(raw: dict, known: set[str], where: str) -> None:
    unknown = sorted(str(key) for key in raw if key not in known)
    if unknown:
        raise ConfigError(f"{where}: unknown setting(s): {', '.join(unknown)}")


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
            ok = isinstance(value, list) and all(re.fullmatch(r"\w+", str(v)) for v in value)
            value = tuple(str(v) for v in value) if ok else value
        elif kind == "float":
            ok = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif kind == "int":
            ok = isinstance(value, int) and not isinstance(value, bool)
        else:
            ok = isinstance(value, str) and re.fullmatch(r"[\w .=-]+", value) is not None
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
    ):
        if value < 1:
            raise ConfigError(f"'{name}' must be at least 1")
    if not 0 < m.held_out_fraction < 1:
        raise ConfigError("'mutation.held_out_fraction' must be between 0 and 1")
    for name, value in (
        ("mutation.tuning_threshold", m.tuning_threshold),
        ("mutation.held_out_threshold", m.held_out_threshold),
    ):
        if not 0 <= value <= 1:
            raise ConfigError(f"'{name}' must be from 0 to 1")
