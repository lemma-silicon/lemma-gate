"""Commit and reveal: fix the hidden half of the faults in public, before anybody grades a suite.

    1. commit    ``lemma-gate commit-hash`` writes ``holdout_commitment.json``: the SHA-256 of the
                 held-out faults and the SHA-256 of the secret salt that chose them. The file says
                 nothing about which faults these are.
    2. publish   Put the file where a time stands beside it: a git commit, or a transparency log.
    3. run       ``lemma-gate check --publish`` refuses to start without the salt and the hash.
    4. reveal    Publish the salt after the run. ``lemma-gate commit-hash --check`` then makes the
                 faults again and compares both hashes, on any machine.

``--rekor`` signs the file with cosign, which writes an entry into the public log Rekor. This is the
only command of lemma-gate that uses the network, and only with this option. The log gets the hash
of the file, the signature and the identity that signs. It does not get the file.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from . import __version__, pipeline, salt, tools
from .config import Config

SCHEMA = "lemma-gate-commitment-1"
NAME = "holdout_commitment.json"
NOTE = (
    "The salt is secret until the run is published. Nothing here says which faults are held out. "
    "Who has the salt can make them again with: lemma-gate commit-hash --check " + NAME
)


def make(config: Config, jobs: int) -> dict:
    """The content of the file. It has no date: what publishes the file has to show one."""
    salt.for_publication()
    found = pipeline.held_out_commitment(config, jobs)
    m = config.mutation
    return {
        "schema_version": SCHEMA,
        "tool": f"lemma-gate {__version__}",
        "top": config.top,
        "held_out_sha256": found["held_out_sha256"],
        "held_out_faults": found["faults"],
        "salt_sha256": found["salt_sha256"],
        "settings": {
            "method": m.method, "seed": m.seed, "held_out_fraction": m.held_out_fraction,
            "fault_classes": list(m.fault_classes),
            "holdout_families_drawn_by_the_salt": m.holdout_families_drawn,
        },
        "rtl_sha256": {config.name(p): _sha256(p) for p in (*config.rtl, *config.headers)},
        "note": NOTE,
    }  # fmt: skip


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(commitment: dict) -> str:
    return salt.guard(json.dumps(commitment, indent=2) + "\n", NAME)


def differences(published: dict, config: Config, jobs: int) -> list[str]:
    """What the revealed salt does not reproduce. Another release of the tool may make other
    faults, so its version is compared as well."""
    if published.get("schema_version") != SCHEMA:
        return [f"this is no file of the kind {SCHEMA}"]
    again = make(config, jobs)
    return [
        f"{name}: published {published.get(name)!r}, found {again[name]!r}"
        for name in ("salt_sha256", "held_out_sha256", "held_out_faults", "top", "settings",
                     "rtl_sha256", "tool")
        if published.get(name) != again[name]
    ]  # fmt: skip


def log_in_rekor(path: Path) -> Path:
    """Sign the file with cosign and keep the proof of the entry beside it."""
    if not shutil.which("cosign"):
        raise tools.ToolError(
            "cosign is not installed, so nothing was sent. Commit the file to git instead, or see "
            "https://docs.sigstore.dev/cosign/system_config/installation/"
        )
    bundle = path.with_name(path.stem + ".sigstore.json")
    command = ["cosign", "sign-blob", "--yes", "--bundle", str(bundle), str(path)]
    done = subprocess.run(command, env=salt.tool_environment(), check=False)
    if done.returncode != 0 or not bundle.is_file():
        raise tools.ToolError("cosign did not sign the commitment, so it is in no public log")
    return bundle
