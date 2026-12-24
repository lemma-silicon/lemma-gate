"""checkpoint.json: what an interrupted run needs to go on where it stopped.

It is written after every answer of the model and after every judged round, first to a
temporary file and then moved into place, so there is always one complete checkpoint. A
resumed run never asks the model again for an answer that it has, and never judges a
finished round again.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from lemma_gate.salt import guard

NAME = "checkpoint.json"
SCHEMA = "lemma-agent/checkpoint/v1"


class CheckpointError(RuntimeError):
    """There is no checkpoint, or it belongs to another run."""


class Checkpoint:
    """The state of one run. ``identity`` says which run: config, inputs, model and rules."""

    def __init__(self, path: Path, identity: dict[str, Any]):
        self.path = path
        self.data: dict[str, Any] = {
            "schema": SCHEMA,
            "identity": identity,
            "commitments": None,
            "baseline": None,
            "verdicts": {},
            "turns": [],
            "rounds": [],
            "final": None,
            "interruptions": [],
            "running": True,  # false after an interruption that the run itself recorded
        }

    @classmethod
    def resume(cls, path: Path, identity: dict[str, Any]) -> Checkpoint:
        if not path.is_file():
            raise CheckpointError(f"there is no {path} to resume from")
        checkpoint = cls(path, identity)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema") != SCHEMA:
            raise CheckpointError(f"{path} is not a {SCHEMA} file")
        changed = sorted(
            key for key in identity | data["identity"]
            if identity.get(key) != data["identity"].get(key)
        )  # fmt: skip
        if changed:
            raise CheckpointError(f"this is another run than the one in {path}: {changed}")
        checkpoint.data = data
        if data.get("running"):
            checkpoint.interrupted("the process was killed or crashed")
        data["running"] = True
        return checkpoint

    def interrupted(self, reason: str) -> None:
        self.data["interruptions"].append({"after_turn": len(self.data["turns"]),
                                           "reason": reason})  # fmt: skip
        self.data["running"] = False

    def save(self) -> None:
        write_atomically(self.path, json.dumps(self.data, indent=1, ensure_ascii=False) + "\n")


def write_atomically(path: Path, text: str) -> None:
    """Replace a file in one step. A crash leaves the old one or the new one."""
    guard(text, path.name)
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
