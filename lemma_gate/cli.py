"""Command line: ``lemma-gate mirror``, ``init``, ``check``, ``report``, ``export`` and
``sample-size``."""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

from . import __version__, executive, html_report, interop, mirror, onboard, pipeline, scaling
from .config import ConfigError, load, named_classes, with_strict_coverage
from .html_report import ReportError
from .lexer import LexError
from .lowering import UnsupportedSVA
from .report import DIGEST, cross_host_digest
from .salt import SaltError
from .tools import ToolError, default_jobs

EXIT_PASS, EXIT_FAIL, EXIT_ERROR = 0, 1, 2
DESCRIPTION = """\
Grade the assertions that you already have, written by a person or by a tool.
lemma-gate plants faults in your RTL and counts how many your suite notices.
It needs no language model, no API key and no network.

  lemma-gate mirror rtl/ --sva sva/    all of it in one step: what do my assertions miss?

  lemma-gate init rtl/ --sva sva/      find the design, write lemma.yaml
  lemma-gate check                     grade the suite, write lemma-out/REPORT.md
  lemma-gate report --executive \\
    --attestation lemma-out/attestation.json    two pages for a manager
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lemma-gate",
        description=DESCRIPTION,
        epilog="Exit codes: 0 = the gate passed, 1 = the gate failed, 2 = the gate did not run.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"lemma-gate {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    _add_mirror(commands)
    _add_init(commands)
    command = commands.add_parser(
        "check", help="grade the assertions of a lemma.yaml: the full gate",
        description="Grade an existing suite of assertions. No model and no network is used.",
    )  # fmt: skip
    command.add_argument("--config", type=Path, default=Path("lemma.yaml"))
    command.add_argument("--out", type=Path, help="default: lemma-out next to the config")
    command.add_argument(
        "--jobs", "--max-workers", type=int, default=default_jobs(),
        help="solvers that run at once; default: one for each core and each 4 GB of memory",
    )  # fmt: skip
    command.add_argument(
        "--strict-coverage", metavar="CLASSES", default="",
        help="grade every mutant of these fault classes and sample none of them, for example "
             "cwe_1262,cwe_1280,cwe_1271,temporal",
    )  # fmt: skip
    page = commands.add_parser("report", help="write one HTML file about an attestation")
    page.add_argument("--attestation", type=Path, default=Path("attestation.json"),
                      help="the files beside it, such as evidence.json, are read too")  # fmt: skip
    page.add_argument("--executive", action="store_true",
                      help="two printed pages: the verdict, and what to fix first")  # fmt: skip
    page.add_argument("--out", type=Path,
                      help="default: report.html, or executive_triage.html")  # fmt: skip
    bridge = commands.add_parser("export", help="write an attestation in the format of other tools")
    bridge.add_argument("--attestation", type=Path, default=Path("attestation.json"))
    formats = ",".join(interop.FORMATS)
    bridge.add_argument("--format", default=formats, help="a list; default: %(default)s")
    bridge.add_argument("--out-dir", type=Path, default=Path("dist"))
    bridge.add_argument("--config", type=Path, help="lemma.yaml, if it is not near the attestation")
    bridge.add_argument(
        "--source-root",
        help="path from the root of the repository to the inputs; default: found from here",
    )
    _add_sample_size(commands)
    args = parser.parse_args(argv)
    if args.command == "init":
        return _init(args)
    if args.command == "mirror":
        if args.max_workers < 1:
            parser.error("--max-workers must be at least 1")
        return _mirror(args)
    if args.command == "report":
        return _report(args)
    if args.command == "export":
        return _export(args)
    if args.command == "sample-size":
        return _sample_size(args)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")

    try:
        config = load(args.config)
        if args.strict_coverage:
            names = args.strict_coverage.replace(",", " ").split()
            config = with_strict_coverage(config, names)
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


# ------------------------------------------------------------------------- init


def _add_mirror(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "mirror", help="grade the assertions that you already have, in one command",
        description="Find the design and its assertions, plant faults, and write what escaped: a "
                    "two-page summary, a report with waveforms, SARIF, JUnit and an attestation. "
                    "No assertion is written or changed, and no model and no network is used.",
        epilog="Exit codes: 0 = the suite meets the thresholds, 1 = it does not, or it does not "
               "pass on the design, 2 = the run did not start.",
    )  # fmt: skip
    command.add_argument("rtl", type=Path, nargs="+", help="directories or files with RTL")
    command.add_argument("--sva", type=Path, nargs="+", default=[],
                         help="your assertions; default: by 'bind', and in the RTL")  # fmt: skip
    command.add_argument("--top", default="", help="the module to grade; default: found")
    command.add_argument("--out-dir", type=Path, default=Path("lemma-mirror"))
    command.add_argument("--clock", default="", help="one name or a list; default: found")
    command.add_argument("--reset", default="",
                         help="for example rst_n:low, or a list; default: found")  # fmt: skip
    command.add_argument("-D", "--define", action="append", default=[], metavar="NAME[=VALUE]",
                         help="a macro for every file")  # fmt: skip
    command.add_argument("--sva-define", action="append", default=[], metavar="NAME",
                         help="a macro for the assertions only, for example FPV_ON")  # fmt: skip
    command.add_argument("--no-inline", action="store_true",
                         help="do not grade the assertions that stand in the RTL")  # fmt: skip
    command.add_argument("--strict-coverage", metavar="CLASSES", default="",
                         help="grade every fault of these classes and sample none of them, for "
                              "example cwe_1262,cwe_1280,cwe_1271,temporal")  # fmt: skip
    command.add_argument("--target", action="append", default=[], metavar="FILE_OR_MODULE",
                         help="plant faults only here, and use the rest as it is; default: every "
                              "RTL file of the design")  # fmt: skip
    command.add_argument("--max-mutants", type=int, default=0,
                         help=f"faults to draw; default: {onboard.FIRST_RUN}")  # fmt: skip
    command.add_argument("--depth", type=int, default=0, help="cycles of the bounded checks")
    command.add_argument("--max-workers", "--jobs", type=int, default=default_jobs(),
                         help="solvers that run at once; default: %(default)s here")  # fmt: skip


def _mirror(args: argparse.Namespace) -> int:
    def progress(text: str) -> None:
        print(text, flush=True)

    asked = args.strict_coverage.replace(",", " ").split()
    try:
        strict = named_classes(asked) if asked else ()
    except ConfigError as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    choices = onboard.Choices(
        defines={n: v for n, _, v in (d.partition("=") for d in args.define)},
        sva_defines=tuple(args.sva_define),
        set_aside=True,
        inline=not args.no_inline,
        assurance=True,
        strict=strict,
        targets=tuple(args.target),
        max_mutants=args.max_mutants,
        depth=args.depth,
    )
    try:
        found = onboard.discover(args.rtl, args.top, args.sva, args.clock, args.reset, choices)
        if found.starter:
            raise onboard.OnboardError(
                "there are no assertions to grade; name them with --sva, or start with "
                "lemma-gate init"
            )
        result = mirror.run(found, choices, args.out_dir, args.max_workers, progress)
    except mirror.NotReady as error:
        for problem in error.problems:
            progress(f"stops at     {problem}")
        return EXIT_ERROR
    except (onboard.OnboardError, ConfigError, LexError, SaltError, UnsupportedSVA, ToolError,
            ReportError, interop.InteropError) as error:  # fmt: skip
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    attestation = result.attestation
    progress("")
    for line in mirror.summary(attestation):
        progress(line)
    progress(f"\n{attestation['verdict']}  after {result.seconds / 60:.1f} minutes")
    for path in result.files:
        progress(f"  {path}")
    progress(f"attestation sha256 {attestation[DIGEST]}")
    return EXIT_PASS if attestation["verdict"] == "PASS" else EXIT_FAIL


def _add_init(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "init", help="write a lemma.yaml for RTL and assertions that you already have",
        description="Find the top module, clock, reset, assertions and front end, and write a "
                    "lemma.yaml that runs. Without assertions it also writes a starter checker.",
        epilog="Exit codes: 0 = ready to run, 1 = written, but the gate will stop at what is "
               "listed, 2 = nothing was written.",
    )  # fmt: skip
    command.add_argument("rtl", type=Path, nargs="+", help="directories or files with RTL")
    command.add_argument("--top", default="", help="the module to grade; default: found")
    command.add_argument(
        "--sva", type=Path, nargs="+", default=[],
        help="files or directories with assertions; default: found by 'bind'",
    )  # fmt: skip
    command.add_argument("--inline", action="store_true",
                         help="grade the assertions inside the RTL files too")  # fmt: skip
    command.add_argument("--clock", default="", help="default: found")
    command.add_argument("--reset", default="", help="for example rst_n:low; default: found")
    command.add_argument("--out", type=Path, default=Path("lemma.yaml"))
    command.add_argument("--force", action="store_true", help="replace files that exist")


def _init(args: argparse.Namespace) -> int:
    def progress(text: str) -> None:
        print(text, flush=True)

    try:
        choices = onboard.Choices(inline=args.inline)
        found = onboard.discover(args.rtl, args.top, args.sva, args.clock, args.reset, choices)
        config = onboard.write(found, args.out, args.force, progress, choices)
    except (onboard.OnboardError, ConfigError, LexError, ToolError) as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    reset = f"{found.reset.signal}, active {found.reset.active}" if found.reset else "none"
    for name, value in (
        ("top", found.top), ("clock", found.clock), ("reset", reset),
        ("RTL", f"{len(found.rtl)} file(s)"),
        ("assertions", ", ".join(p.name for p in found.sva)),
        ("waived", ", ".join(config.lint.waive) or "nothing"),
    ):  # fmt: skip
        progress(f"{name:<12} {value}")
    for note in found.notes:
        progress(f"note         {note}")
    if found.starter:
        progress("note         there are no assertions yet. The starter checker notices no fault, "
                 "so the first grade is 0 % and lists what to cover")  # fmt: skip
    for problem in found.problems:
        progress(f"stops at     {problem}")
    progress(f"\nwrote {args.out}. Next: lemma-gate check --config {args.out}")
    return EXIT_FAIL if found.problems else EXIT_PASS


# ------------------------------------------------------------------ Sample size


def _add_sample_size(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "sample-size", help="how many mutants a confidence interval needs",
        description="The least number of mutants in one split for a 95 %% Wilson interval of a "
                    "given width, or for a lower bound that meets a threshold.",
    )  # fmt: skip
    command.add_argument("--rate", type=_share, default=0.95,
                         help="the kill rate that you expect; default: 0.95")  # fmt: skip
    command.add_argument("--margin", type=_share, help="half the width, for example 0.05")
    command.add_argument("--threshold", type=_share,
                         help="what the lower bound must meet, as with strict_ci_gate")  # fmt: skip
    command.add_argument("--equivalent", type=_share, default=0.0,
                         help="the share of proven equivalent mutants, which do not count for the "
                              "effective rate; default: 0")  # fmt: skip


def _share(text: str) -> float:
    """0.05, or 5%."""
    try:
        value = float(text.rstrip("%")) / (100 if text.endswith("%") else 1)
    except ValueError:
        value = -1
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"{text} is not a share; write 0.05 or 5%")
    return value


def _sample_size(args: argparse.Namespace) -> int:
    if args.margin is None and args.threshold is None:
        args.margin = 0.05
    if args.equivalent == 1 or (args.margin is not None and not 0 < args.margin < 0.5):
        print("lemma-gate: error: the margin must be between 0 and 0.5, and not every mutant can "
              "be equivalent", file=sys.stderr)  # fmt: skip
        return EXIT_ERROR
    needs = []
    if args.margin is not None:
        found = scaling.mutants_for_margin(args.margin, args.rate)
        needs.append((f"an interval of +/- {args.margin:.1%}", found))
    if args.threshold is not None:
        found = scaling.mutants_to_clear(args.threshold, args.rate)
        if found is None:
            print(f"No sample is enough: a rate of {args.rate:.1%} is not above the threshold of "
                  f"{args.threshold:.1%}.")  # fmt: skip
            return EXIT_FAIL
        needs.append((f"a lower bound of at least {args.threshold:.1%}", found))
    for what, count in needs:
        low, high = scaling.bound(args.rate, count)
        print(f"{count} mutants that can be killed, for {what} at a kill rate of {args.rate:.1%}")
        print(f"  the 95 % interval is then {low:.1%} to {high:.1%}")
    most = max(count for _, count in needs)
    drawn = math.ceil(most / (1 - args.equivalent))
    if args.equivalent:
        print(f"With {args.equivalent:.0%} equivalent mutants, draw {drawn} in each split.")
    print(f"\nmutation:\n  sampling: stratified\n  max_mutants_per_split: {drawn}")
    if args.threshold is not None:
        print("  strict_ci_gate: true")
    return EXIT_PASS


# ----------------------------------------------------------------------- Outputs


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


def _report(args: argparse.Namespace) -> int:
    """0 = the page was written. Its verdict can still be FAIL."""
    kind, name = (
        (executive, "executive_triage.html") if args.executive else (html_report, "report.html")
    )
    out = args.out or Path(name)
    try:
        kind.write(args.attestation, out)
    except (ReportError, SaltError, KeyError) as error:
        what = f"a file has no {error}" if isinstance(error, KeyError) else error
        print(f"lemma-gate: error: {what}", file=sys.stderr)
        return EXIT_ERROR
    print(out)
    return EXIT_PASS
