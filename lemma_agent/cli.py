"""Command line: ``lemma-agent preregister``, ``run`` and ``replay``."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from lemma_gate.agent_api import AgentSession
from lemma_gate.config import CANDIDATES, METHODS, PROVIDERS, Agent, Config, ConfigError, load
from lemma_gate.lexer import LexError
from lemma_gate.lowering import UnsupportedSVA
from lemma_gate.salt import SaltError
from lemma_gate.tools import ToolError, default_jobs
from lemma_gate.witness import LeakError

from . import engine, preregistration, prompts, providers
from .checkpoint import CheckpointError
from .context import BlindnessError
from .plan import PlanError

ERRORS = (
    engine.AgentError, preregistration.PreregistrationError, providers.ProviderError,
    BlindnessError, CheckpointError, ConfigError, LeakError, LexError, PlanError, SaltError,
    ToolError, UnsupportedSVA,
)  # fmt: skip
RESUMABLE = 3


class SettingsError(ConfigError):
    """The command line asks for something else than the config."""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lemma-agent",
        description="Write assertions from a specification; lemma-gate judges them.",
        epilog="Exit codes: 0 = sealed with PASS, 1 = sealed with FAIL, 2 = no result, "
        "3 = interrupted; run again with --resume.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("preregister", help="write PREREGISTRATION.json")
    run = commands.add_parser("run", help="plan, write, refine, seal and replay")
    for command in (register, run):
        command.add_argument("--config", type=Path, default=Path("lemma.yaml"))
        command.add_argument("--spec", type=Path, action="append", required=True,
                             help="can be repeated")  # fmt: skip
        command.add_argument("--interface", type=Path, action="append", default=[],
                             help="a package with types of the ports; can be repeated")  # fmt: skip
        command.add_argument("--out", type=Path, required=True)
    register.add_argument("--design", required=True, help="source and commit of the RTL")
    run.add_argument("--provider", default="",
                     choices=("", *PROVIDERS, "replay", "mailbox"),
                     help="default: that of the config, else LEMMA_AGENT_PROVIDER")  # fmt: skip
    run.add_argument("--model", default="", help="default: that of the config")
    run.add_argument(
        "--base-url", default="",
        help="for openai_compat: a server in your own network, such as http://localhost:11434/v1 "
             "(Ollama) or http://localhost:8000/v1 (vLLM)",
    )  # fmt: skip
    run.add_argument("--allow-public-endpoint", action="store_true",
                     help="let openai_compat send the prompt to a public address")  # fmt: skip
    run.add_argument("--preregistration", type=Path,
                     help="a committed file that must describe this run")  # fmt: skip
    run.add_argument("--resume", action="store_true", help="go on from checkpoint.json in --out")
    run.add_argument("--hide", type=Path, action="append", default=[],
                     help="one more directory that a local program must not read")  # fmt: skip
    run.add_argument("--transcript", type=Path, help="for the providers replay and mailbox")
    run.add_argument("--rounds", type=int, help="default: that of the config, or 4")
    run.add_argument("--candidates", type=int, choices=CANDIDATES,
                     help="drafts for each requirement that go through the silent scratchpad "
                          "before round 1; 0 switches it off; default: that of the config, "
                          "or 4")  # fmt: skip
    run.add_argument("--allow-public-split", action="store_true",
                     help="run without a salt; the held-out grade is then not secret")  # fmt: skip
    again = commands.add_parser("replay", help="run the gate again on a sealed bundle")
    again.add_argument("--bundle", type=Path, required=True)
    again.add_argument("--config", default="lemma.yaml", help="its name in the bundle")
    again.add_argument("--out", type=Path, required=True)
    again.add_argument("--method", choices=METHODS,
                       help="bounded for a bundle that a release before 1.0 sealed")  # fmt: skip
    for command in (register, run, again):
        command.add_argument("--jobs", "--max-workers", type=int, default=default_jobs(),
                             help="solvers that run at once")  # fmt: skip
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--max-workers must be at least 1")

    def progress(text: str) -> None:
        print(text, flush=True)

    try:
        if args.command == "replay":
            result = engine.replay(args.bundle, args.config, args.out, args.jobs, args.method)
            progress(f"{result['verdict']}  attestation sha256 {result['attestation_sha256']}")
            return 0 if result["verdict"] == "PASS" else 1
        config = load(args.config)
        if args.command == "preregister":
            return _register(config, args)
        name, model, effort, rounds = settings(config, args.provider, args.model, args.rounds)
        if args.base_url and name != "openai_compat":
            raise SettingsError("--base-url is for the provider openai_compat only")
        hidden = (config.path.parent, args.out, Path(__file__).parent.parent, *args.hide)
        provider = providers.create(
            name,
            prompts.SYSTEM,
            model,
            args.transcript,
            effort,
            tuple(map(_project, hidden)),
            config.agent,
            args.base_url,
            args.allow_public_endpoint,
        )
        result = engine.run(
            config, args.spec, args.interface, provider, args.out, args.jobs, rounds,
            args.allow_public_split, progress, args.preregistration, args.resume,
            drafts(config, args.candidates),
        )  # fmt: skip
    except engine.Interrupted as error:
        print(f"lemma-agent: interrupted: {error}", file=sys.stderr)
        return RESUMABLE
    except ERRORS as error:
        print(f"lemma-agent: error: {error}", file=sys.stderr)
        return 2
    return 0 if result["grade"]["verdict"] == "PASS" and result["replay"]["identical"] else 1


def settings(
    config: Config, provider: str, model: str, rounds: int | None
) -> tuple[str, str, str, int]:
    """Provider, model, effort and rounds. A config that names them cannot be overruled.

    A recording is an exception: it repeats what the named model once answered.
    """
    agent = config.agent
    if agent is None:
        provider = provider or os.environ.get("LEMMA_AGENT_PROVIDER", "anthropic")
        return provider, model, "high", engine.MAX_ROUNDS if rounds is None else rounds
    recorded = provider in ("replay", "mailbox")
    for name, asked, fixed in (
        ("provider", "" if recorded else provider, agent.provider),
        ("model", model, agent.model),
        ("rounds", rounds, agent.max_rounds),
    ):
        if asked not in ("", None, fixed):
            raise SettingsError(f"the config fixes the {name} to {fixed}")
    return provider or agent.provider, agent.model, agent.effort, agent.max_rounds


def drafts(config: Config, asked: int | None) -> int:
    """How many drafts for each requirement. The method "bounded" has no scratchpad."""
    if not config.mutation.certified:
        if asked:
            raise SettingsError("--candidates needs 'mutation.method: certified'")
        return 0
    if config.agent is None:
        return Agent().candidates if asked is None else asked
    if asked not in (None, config.agent.candidates):
        raise SettingsError(f"the config fixes the candidates to {config.agent.candidates}")
    return config.agent.candidates


def _project(path: Path) -> Path:
    """The git checkout around a path, or the path itself."""
    path = path.resolve()
    return next((p for p in (path, *path.parents) if (p / ".git").exists()), path)


def _register(config: Config, args: argparse.Namespace) -> int:
    with tempfile.TemporaryDirectory(prefix="lemma-register-") as scratch:
        commitments = AgentSession(config, Path(scratch) / "session", args.jobs).commitments
    data = preregistration.contract(config, args.spec, args.interface, commitments, args.design)
    args.out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"{args.out}: {commitments['tuning']} tuning and {commitments['held_out']} held-out "
          "mutants. Commit it before the run.")  # fmt: skip
    return 0
