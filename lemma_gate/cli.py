"""Command line: ``lemma-gate check``, ``lemma-gate report`` and ``lemma-gate export``."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

from . import __version__, interop, pipeline
from .config import ConfigError, load
from .html_report import ReportError, write
from .lexer import LexError
from .lowering import UnsupportedSVA
from .report import DIGEST, cross_host_digest
from .salt import SaltError
from .tools import ToolError, default_jobs

EXIT_PASS, EXIT_FAIL, EXIT_ERROR = 0, 1, 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lemma-gate",
        description="Deterministic RTL verification gate with held-out mutation grading.",
        epilog="Exit codes: 0 = the gate passed, 1 = the gate failed, 2 = the gate did not run.",
    )
    parser.add_argument("--version", action="version", version=f"lemma-gate {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("check", help="run the full gate")
    command.add_argument("--config", type=Path, default=Path("lemma.yaml"))
    command.add_argument("--out", type=Path, help="default: lemma-out next to the config")
    command.add_argument(
        "--jobs", "--max-workers", type=int, default=default_jobs(),
        help="solvers that run at once; default: one for each core and each 4 GB of memory",
    )  # fmt: skip
    page = commands.add_parser("report", help="write one HTML file about an attestation")
    page.add_argument("--attestation", type=Path, default=Path("attestation.json"),
                      help="the files beside it, such as evidence.json, are read too")  # fmt: skip
    page.add_argument("--out", type=Path, default=Path("report.html"))
    bridge = commands.add_parser("export", help="write an attestation in the format of other tools")
    bridge.add_argument("--attestation", type=Path, default=Path("attestation.json"))
    formats = ",".join(interop.FORMATS)
    bridge.add_argument("--format", default=formats, help="a list; default: %(default)s")
    bridge.add_argument("--out-dir", type=Path, default=Path("dist"))
    bridge.add_argument("--config", type=Path, help="lemma.yaml, if it is not near the attestation")
    bridge.add_argument(
        "--source-root",
        help="path from the root of the repository to the inputs; default: seen from here",
    )
    args = parser.parse_args(argv)
    if args.command == "report":
        return _report(args.attestation, args.out)
    if args.command == "export":
        return _export(args)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")

    try:
        config = load(args.config)
        out = args.out or config.path.parent / "lemma-out"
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


def _export(args: argparse.Namespace) -> int:
    """0 = the files were written. 1 = they were, but a front end does not accept the kit."""
    formats = [name for name in args.format.split(",") if name]
    try:
        evidence = interop.Evidence.read(args.attestation, args.config, args.source_root or "")
        if args.source_root is None and evidence.root and evidence.root.is_relative_to(Path.cwd()):
            prefix = evidence.root.relative_to(Path.cwd()).as_posix()
            evidence = replace(evidence, prefix="" if prefix == "." else prefix)
        written = interop.export(evidence, formats, args.out_dir)
    except (interop.InteropError, ConfigError) as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    for path in written:
        print(path)
    for path in written:
        if path.name == "MANIFEST.json":
            manifest = json.loads(path.read_text(encoding="utf-8"))
            print(f"commercial kit: {manifest['status']}")
            if any(p["status"] == "FAIL" for p in manifest["parsers"].values()):
                return EXIT_FAIL
    return EXIT_PASS


def _report(attestation: Path, out: Path) -> int:
    """0 = the page was written. Its verdict can still be FAIL."""
    try:
        write(attestation, out)
    except (ReportError, SaltError, KeyError) as error:
        what = f"a file has no {error}" if isinstance(error, KeyError) else error
        print(f"lemma-gate: error: {what}", file=sys.stderr)
        return EXIT_ERROR
    print(out)
    return EXIT_PASS
