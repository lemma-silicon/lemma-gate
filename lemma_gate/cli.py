"""Command line: ``lemma-gate check --config lemma.yaml``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__, equiv, pipeline
from .config import ConfigError, load
from .lexer import LexError
from .lowering import UnsupportedSVA
from .report import DIGEST, cross_host_digest
from .salt import SaltError
from .tools import ToolError

EXIT_PASS, EXIT_FAIL, EXIT_ERROR = 0, 1, 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lemma-gate",
        description="Deterministic RTL verification gate with held-out mutation grading.",
        epilog="Exit codes: 0 = the gate passed, 1 = the gate failed, 2 = the gate did not run.",
    )
    parser.add_argument("--version", action="version", version=f"lemma-gate {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("check", "run the full gate"),
        ("equiv", "after check: prove which surviving mutants no assertion can kill"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--config", type=Path, default=Path("lemma.yaml"))
        command.add_argument("--out", type=Path, help="default: lemma-out next to the config")
        command.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")

    try:
        config = load(args.config)
        out = args.out or config.path.parent / "lemma-out"
        if args.command == "equiv":
            equiv.run(config, out, args.jobs, progress=lambda text: print(text, flush=True))
            print(f"\n{out / 'equivalence.json'}")
            return EXIT_PASS
        attestation = pipeline.run_check(
            config, out, args.jobs, progress=lambda text: print(text, flush=True)
        )
    except (ConfigError, LexError, SaltError, UnsupportedSVA, ToolError) as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR

    print(f"\n{attestation['verdict']}  {out / 'REPORT.md'}")
    print(f"attestation sha256 {attestation[DIGEST]}")
    print(f"cross-host sha256  {cross_host_digest(attestation)}")
    if attestation["failed_stages"]:
        print(f"failed: {', '.join(attestation['failed_stages'])}")
    return EXIT_PASS if attestation["verdict"] == "PASS" else EXIT_FAIL
