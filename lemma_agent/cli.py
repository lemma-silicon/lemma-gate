"""Command line: ``lemma-agent run`` and ``lemma-agent replay``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from lemma_gate.config import ConfigError, load
from lemma_gate.lexer import LexError
from lemma_gate.lowering import UnsupportedSVA
from lemma_gate.salt import SaltError
from lemma_gate.tools import ToolError

from . import engine, prompts, providers
from .context import BlindnessError
from .plan import PlanError

ERRORS = (
    engine.AgentError, providers.ProviderError, BlindnessError, PlanError, ConfigError,
    LexError, SaltError, ToolError, UnsupportedSVA,
)  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lemma-agent",
        description="Write assertions from a specification; lemma-gate judges them.",
        epilog="Exit codes: 0 = sealed with PASS, 1 = sealed with FAIL, 2 = no result.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="plan, write, refine, seal and replay")
    run.add_argument("--config", type=Path, default=Path("lemma.yaml"))
    run.add_argument("--spec", type=Path, action="append", required=True, help="can be repeated")
    run.add_argument("--interface", type=Path, action="append", default=[],
                     help="a package that defines types of the ports; can be repeated")  # fmt: skip
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--provider", choices=("anthropic", "openai", "replay", "mailbox"),
                     default=os.environ.get("LEMMA_AGENT_PROVIDER", "anthropic"))  # fmt: skip
    run.add_argument("--model", default="")
    run.add_argument("--transcript", type=Path, help="for the providers replay and mailbox")
    run.add_argument("--rounds", type=int, default=engine.MAX_ROUNDS)
    run.add_argument("--allow-public-split", action="store_true",
                     help="run without a salt; the held-out grade is then not secret")  # fmt: skip
    again = commands.add_parser("replay", help="run the gate again on a sealed bundle")
    again.add_argument("--bundle", type=Path, required=True)
    again.add_argument("--config", default="lemma.yaml", help="its name in the bundle")
    again.add_argument("--out", type=Path, required=True)
    for command in (run, again):
        command.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args(argv)

    def progress(text: str) -> None:
        print(text, flush=True)

    try:
        if args.command == "replay":
            result = engine.replay(args.bundle, args.config, args.out, args.jobs)
            progress(f"{result['verdict']}  attestation sha256 {result['attestation_sha256']}")
            return 0 if result["verdict"] == "PASS" else 1
        provider = providers.create(args.provider, prompts.SYSTEM, args.model, args.transcript)
        result = engine.run(
            load(args.config), args.spec, args.interface, provider, args.out, args.jobs,
            args.rounds, args.allow_public_split, progress,
        )  # fmt: skip
    except ERRORS as error:
        print(f"lemma-agent: error: {error}", file=sys.stderr)
        return 2
    return 0 if result["grade"]["verdict"] == "PASS" and result["replay"]["identical"] else 1
