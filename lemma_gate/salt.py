"""The secret that splits the mutants. It enters through the environment only.

It is read here and nowhere else. It is never a setting in lemma.yaml, never
passed to a tool, and never part of a response, a report or an attestation.
"""

from __future__ import annotations

import hashlib
import os

SALT_VARIABLE = "LEMMA_GATE_HELD_OUT_SALT"
MINIMUM = 16  # characters; a short salt could be found by trying all of them
PUBLISHED = 32  # the least for a salt whose hash is published before the run


class SaltError(RuntimeError):
    """The salt is unusable, or it was about to leave this process."""


def read() -> str:
    """Return the salt, or "" for a public split."""
    salt = os.environ.get(SALT_VARIABLE, "")
    if salt and len(salt) < MINIMUM:
        raise SaltError(f"{SALT_VARIABLE} must have at least {MINIMUM} characters")
    return salt


def commitment(salt: str) -> str:
    """The hash that can be published before the run. The salt itself is shown after it, and then
    anybody can check that it is the one, and compute the split with it."""
    return hashlib.sha256(f"lemma-gate held-out salt v1\n{salt}".encode()).hexdigest()


def for_publication() -> str:
    """The salt of a run whose hold-out was declared before. Without one, or with one that a
    program could guess from its hash, the declaration would hide nothing."""
    salt = read()
    if not salt:
        raise SaltError(
            f"set {SALT_VARIABLE} to a random value first, for example with openssl rand -hex 32. "
            "Without it, anybody who has the RTL can compute the split"
        )
    if len(salt) < PUBLISHED:
        raise SaltError(
            f"{SALT_VARIABLE} must have at least {PUBLISHED} characters, because its hash is "
            "published"
        )
    return salt


def tool_environment() -> dict[str, str]:
    """The environment for a child process: everything except the salt."""
    return {k: v for k, v in os.environ.items() if k != SALT_VARIABLE}


def guard(text: str, where: str) -> str:
    """Return ``text``, or raise if it holds the salt."""
    salt = os.environ.get(SALT_VARIABLE, "")
    if salt and salt in text:
        raise SaltError(f"refusing to write the held-out salt to {where}")
    return text
