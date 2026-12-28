"""An attestation in the formats of other tools: SARIF, JUnit, UCIS, in-toto, and tool scripts.

Everything here reads a finished attestation. Nothing here changes a verdict, and no commercial
tool is run or needed.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from . import intoto, junit, kit, sarif, ucis
from .evidence import Evidence, InteropError

USUAL = ("sarif", "junit", "ucis", "commercial-kit")
FORMATS = (*USUAL, "in-toto")  # the last one is for a job that signs

__all__ = ["FORMATS", "USUAL", "Evidence", "InteropError", "export"]


def export(evidence: Evidence, formats: Iterable[str], out: Path) -> list[Path]:
    """Write the formats to ``out``. Return the files, in the order of ``formats``."""
    written: list[Path] = []
    out.mkdir(parents=True, exist_ok=True)
    for name in formats:
        if name not in FORMATS:
            raise InteropError(f"'{name}' is not one of: {', '.join(FORMATS)}")
        if name == "commercial-kit":
            written += kit.write(evidence, out / "commercial_kit")
            continue
        files = {
            "sarif": lambda: {"lemma-gate.sarif": sarif.render(evidence)},
            "junit": lambda: {"junit.xml": junit.render(evidence)},
            "ucis": lambda: ucis.render(evidence),
            "in-toto": lambda: {intoto.NAME: intoto.render(evidence)},
        }[name]()
        for file, text in files.items():
            (out / file).write_text(text, encoding="utf-8")
            written.append(out / file)
    return written
