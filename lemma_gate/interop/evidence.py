"""What the exporters read: one attestation, and the inputs that it names if they are there."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from ..config import Config, ConfigError, load
from ..lowering import TRIGGER_PREFIX
from ..report import DIGEST, SCHEMA, digest

SPLITS = ("tuning", "held_out")
_PLACE = re.compile(r"(?P<file>.+?):(?P<line>\d+)\.(?P<column>\d+)-(?P<last>\d+)\.(?P<end>\d+)")
_MACRO = re.compile(r"`(?:ASSERT|ASSUME|COVER)\w*\s*\(\s*")
_CONTROL = re.compile(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


class InteropError(ValueError):
    """An export cannot be made from what is there."""


@dataclass(frozen=True)
class Place:
    file: str
    line: int
    column: int = 1


@dataclass(frozen=True)
class Evidence:
    """``prefix`` is the path from the root of the repository to the root of the inputs."""

    attestation: dict
    directory: Path
    given_config: Path | None = None
    prefix: str = ""

    @classmethod
    def read(cls, path: Path, config: Path | None = None, prefix: str = "") -> Evidence:
        try:
            attestation = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise InteropError(f"cannot read {path}: {error}") from error
        if not isinstance(attestation, dict) or attestation.get("schema") != SCHEMA:
            raise InteropError(f"{path} is not an attestation of lemma-gate ({SCHEMA})")
        if attestation.get(DIGEST) != digest(attestation):
            raise InteropError(f"{path} was changed: its content does not match its digest")
        return cls(attestation, path.resolve().parent, config, prefix.strip("/"))

    # ----------------------------------------------------------------- Shortcuts

    @property
    def stages(self) -> dict:
        return self.attestation["stages"]

    @property
    def top(self) -> str:
        return self.attestation["top"]

    @property
    def version(self) -> str:
        return self.attestation["tools"]["lemma-gate"]

    @property
    def graded(self) -> bool:
        return self.stages["mutation"]["status"] != "NOT_RUN"

    def splits(self) -> list[tuple[str, dict]]:
        return [(name, self.stages["mutation"][name]) for name in SPLITS] if self.graded else []

    def shown(self, file: str) -> str:
        """The path of an input as the repository sees it."""
        return f"{self.prefix}/{file}" if self.prefix else file

    # ------------------------------------------------------------------ Inputs

    @cached_property
    def root(self) -> Path | None:
        """The directory that the names of the inputs start from, found by their hashes."""
        starts = [self.given_config.resolve().parent] if self.given_config else []
        starts += [self.directory, *list(self.directory.parents)[:3]]
        names = [
            n for n in self.attestation["source"]["files_sha256"] if n.endswith((".yaml", ".yml"))
        ]
        for start in starts:
            for folder in (start, *list(start.parents)[:4]):
                if any(self._matches(folder / name, name) for name in names):
                    return folder
        return None

    @cached_property
    def config(self) -> Config:
        """The config of the run. Its hash must be the one in the attestation."""
        if self.root is None:
            raise InteropError(
                "no config with the hash in the attestation was found; name it with --config"
            )
        for name in self.attestation["source"]["files_sha256"]:
            if name.endswith((".yaml", ".yml")) and self._matches(self.root / name, name):
                try:
                    return load(self.root / name)
                except ConfigError as error:
                    raise InteropError(f"{name}: {error}") from error
        raise InteropError("the config has changed since the run")

    def _matches(self, path: Path, name: str) -> bool:
        wanted = self.attestation["source"]["files_sha256"].get(name)
        return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == wanted

    @property
    def macros(self) -> bool:
        """The assertions are written with macros such as `ASSERT."""
        return bool(self.attestation.get("suite", {}).get("macros_expanded"))

    @cached_property
    def sva(self) -> dict[str, str]:
        """{name: text} of the checkers that are there, with the text that was graded."""
        found = {}
        for name in self.attestation["source"]["files_sha256"]:
            if not name.endswith((".sv", ".sva")):
                continue
            for folder in (self.root, self.directory, self.directory / "proposal"):
                if folder and self._matches(folder / name, name):
                    text = (folder / name).read_text(encoding="utf-8")
                    if re.search(r"\b(assert|cover|assume)\s+property\b", text) or (
                        self.macros and _MACRO.search(text)
                    ):
                        found[name] = text
                    break
        return found

    def place(self, label: str, location: str = "") -> Place:
        """Where a property is. ``location`` is that of a failure, for example a.sv:3.5-4.9."""
        match = _PLACE.fullmatch(location or "")
        known = self.attestation["source"]["files_sha256"]
        if match and match["file"] in known:
            return Place(match["file"], int(match["line"]), int(match["column"]))
        for row in self.stages.get("soundness", {}).get("renamed", []):
            if row["name"] == label:
                return Place(row["file"], row["line"], 1)
        for name, text in self.sva.items():
            written = rf"(?<![\w$]){re.escape(label)}\s*:"
            if self.macros:  # `ASSERT(Label_A, ...)
                written += rf"|{_MACRO.pattern}{re.escape(label)}\b"
            if found := re.search(written, text):
                line = text.count("\n", 0, found.start()) + 1
                return Place(name, line, found.start() - text.rfind("\n", 0, found.start()))
        return self.fallback

    @property
    def fallback(self) -> Place:
        """A finding must have a place in some tools. This one says: the run as a whole."""
        names = sorted(self.attestation["source"]["files_sha256"])
        return Place(next((n for n in names if n.endswith((".yaml", ".yml"))), names[0]), 1)


def clean(text: str) -> str:
    """Without the characters that XML cannot hold."""
    return _CONTROL.sub("?", text)


def triggers_of(covers: dict[str, bool]) -> dict[str, bool]:
    """{assertion: was its left side reached?}"""
    return {
        name.removeprefix(TRIGGER_PREFIX): reached
        for name, reached in covers.items()
        if name.startswith(TRIGGER_PREFIX)
    }


def written_covers(covers: dict[str, bool]) -> dict[str, bool]:
    """The covers that are in the source, without the triggers that lemma-gate adds."""
    return {n: reached for n, reached in covers.items() if not n.startswith(TRIGGER_PREFIX)}
