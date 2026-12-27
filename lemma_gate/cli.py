"""Command line: ``mirror``, ``init``, ``check``, ``report``, ``badge``, ``export``, ``compare``,
``portfolio``, ``conformance``, ``defects``, ``declare-holdout``, ``commit-hash`` and
``sample-size``."""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import replace
from pathlib import Path

from . import (
    __version__,
    badge,
    commitment,
    compare,
    conformance,
    executive,
    html_report,
    interop,
    lvef,
    mirror,
    modes,
    onboard,
    pipeline,
    portfolio,
    real_defects,
    scaling,
)
from .config import METHODS, Config, ConfigError, load, named_classes, with_strict_coverage
from .html_report import ReportError
from .lexer import LexError
from .lowering import UnsupportedSVA
from .report import DIGEST, cross_host_digest
from .salt import SALT_VARIABLE, SaltError, for_publication, guard
from .salt import read as read_salt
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
  lemma-gate compare old.json new.json          may these two results be compared?
  lemma-gate portfolio --manifest portfolio.yaml    all modules on one page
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
    command.add_argument("--replay", action="store_true",
                         help="run everything twice, and record whether both agree")  # fmt: skip
    command.add_argument(
        "--publish", action="store_true",
        help="refuse to run unless the held-out faults were declared before, with commit-hash or "
             "declare-holdout, and a secret salt chose them",
    )  # fmt: skip
    _add_method(command)
    _add_mode(command)
    page = commands.add_parser("report", help="write one HTML file about an attestation")
    page.add_argument("--attestation", type=Path, default=Path("attestation.json"),
                      help="the files beside it, such as evidence.json, are read too")  # fmt: skip
    page.add_argument("--executive", action="store_true",
                      help="two printed pages: the verdict, and what to fix first")  # fmt: skip
    page.add_argument("--out", type=Path,
                      help="default: report.html, or executive_triage.html")  # fmt: skip
    bridge = commands.add_parser("export", help="write an attestation in the format of other tools")
    bridge.add_argument("--attestation", type=Path, default=Path("attestation.json"))
    formats = ",".join(interop.USUAL)
    bridge.add_argument(
        "--format", default=formats, help="a list; default: %(default)s. There is also in-toto"
    )
    bridge.add_argument("--out-dir", type=Path, default=Path("dist"))
    bridge.add_argument("--config", type=Path, help="lemma.yaml, if it is not near the attestation")
    bridge.add_argument(
        "--source-root",
        help="path from the root of the repository to the inputs; default: found from here",
    )
    _add_badge(commands)
    _add_compare(commands)
    _add_portfolio(commands)
    _add_conformance(commands)
    _add_defects(commands)
    _add_declare_holdout(commands)
    _add_commit_hash(commands)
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
    if args.command == "badge":
        return _badge(args)
    if args.command == "sample-size":
        return _sample_size(args)
    if args.command == "compare":
        return _compare(args)
    if args.command == "portfolio":
        return _portfolio(args)
    if args.command == "conformance":
        return _conformance(args)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.command == "defects":
        return _defects(args)
    if args.command == "declare-holdout":
        return _declare_holdout(args)
    if args.command == "commit-hash":
        return _commit_hash(args)

    try:
        config = load(args.config, args.method)
        if args.strict_coverage:
            names = args.strict_coverage.replace(",", " ").split()
            config = with_strict_coverage(config, names)
        if args.method:
            config = replace(config, options=(*config.options, "--method", args.method))
        if args.publish:
            config = _for_publication(config)
        out = args.out or config.path.parent / "lemma-out"

        def progress(text: str) -> None:
            print(text, flush=True)

        attestation = pipeline.run_check(
            config, out, args.jobs, progress=progress, keep_stopped=bool(args.mode)
        )
        if args.replay:
            attestation = pipeline.replayed(config, out, args.jobs, attestation, progress)
    except (ConfigError, LexError, SaltError, UnsupportedSVA, ToolError) as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR

    print(f"\n{attestation['verdict']}  {out / 'REPORT.md'}")
    print(f"attestation sha256 {attestation[DIGEST]}")
    print(f"cross-host sha256  {cross_host_digest(attestation)}")
    if attestation["failed_stages"]:
        print(f"failed: {', '.join(attestation['failed_stages'])}")
    return _finish(attestation, args.mode, out)


def _add_method(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--method", choices=METHODS,
        help="in place of mutation.method in the config. bounded is the method of the releases "
             "before 1.0, and repeats their records. Default: that of the config, or certified",
    )  # fmt: skip


def _add_mode(command: argparse.ArgumentParser) -> None:
    command.add_argument(
        "--mode", choices=modes.MODES,
        help=f"what the exit code says. {modes.EXIT_CODES} Default: the exit code follows the "
             "verdict of the gate, as in earlier releases",
    )  # fmt: skip


def _finish(attestation: dict, mode: str | None, out: Path) -> int:
    """Print the disposition, and turn it into the exit code of the mode."""
    print(f"disposition        {lvef.label(attestation)}: "
          f"{attestation['disposition_basis']['meaning']}")  # fmt: skip
    if not mode:
        return EXIT_PASS if attestation["verdict"] == "PASS" else EXIT_FAIL
    if mode == modes.ADVISORY:
        text = guard(modes.review_summary(attestation), modes.SUMMARY)
        (out / modes.SUMMARY).write_text(text, encoding="utf-8")
        print(f"review summary     {out / modes.SUMMARY}\n\n{text}")
    code = modes.exit_code(attestation, mode)
    print(f"mode {mode}: exit code {code}")
    return code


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
    _add_method(command)
    command.add_argument("--max-workers", "--jobs", type=int, default=default_jobs(),
                         help="solvers that run at once; default: %(default)s here")  # fmt: skip
    _add_mode(command)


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
        method=args.method,
    )
    try:
        found = onboard.discover(args.rtl, args.top, args.sva, args.clock, args.reset, choices)
        if found.starter:
            raise onboard.OnboardError(
                "there are no assertions to grade; name them with --sva, or start with "
                "lemma-gate init"
            )
        result = mirror.run(
            found, choices, args.out_dir, args.max_workers, progress, bool(args.mode)
        )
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
    return _finish(attestation, args.mode, args.out_dir)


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


# ------------------------------------------------------- Comparison, portfolio, holdout


def _add_compare(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "compare", help="may two results be compared, and what changed between them?",
        description="Compare the conditions of two LVEF records: method, tools, RTL, "
                    "assertions, faults, sampling and policy. The answer is one of "
                    f"{', '.join(compare.STATES)}.",
        epilog="Exit codes: 0 = there is an answer, whichever it is, 2 = a file cannot be read.",
    )  # fmt: skip
    command.add_argument("baseline", type=Path, help="the older attestation.json")
    command.add_argument("current", type=Path, help="the newer attestation.json")
    command.add_argument("--format", choices=("text", "json"), default="text")
    command.add_argument("--out", type=Path, help="write it to a file too, as JSON")


def _compare(args: argparse.Namespace) -> int:
    try:
        found = compare.files(args.baseline, args.current)
    except compare.CompareError as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    data = json.dumps(found, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(data, encoding="utf-8")
    print(data if args.format == "json" else compare.text(found), end="")
    return EXIT_PASS


def _add_portfolio(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "portfolio", help="one offline page about all modules, also those without a result",
        description="Read the attestations that a manifest names, and write one HTML file: how "
                    "many modules are planned and assessed, their dispositions, the review and "
                    "what can be compared, with a link to the report of each module.",
        epilog="Exit codes: 0 = the page was written, 2 = it was not.",
    )  # fmt: skip
    command.add_argument("--manifest", type=Path, default=Path("portfolio.yaml"))
    command.add_argument("--out", type=Path, default=Path("portfolio_report.html"))


def _portfolio(args: argparse.Namespace) -> int:
    try:
        notes = portfolio.write(args.manifest, args.out)
    except (portfolio.PortfolioError, compare.CompareError, SaltError) as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    for note in notes:
        print(f"note: {note}")
    print(args.out)
    return EXIT_PASS


def _add_badge(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "badge", help="write a small SVG picture of an attestation, for a README",
        description="The picture shows the disposition with its open points and the certified "
                    "kill rate of the hidden faults, as they stand in the attestation.",
    )  # fmt: skip
    command.add_argument("--attestation", type=Path, default=Path("lemma-out/attestation.json"))
    command.add_argument("--out", type=Path, default=Path("badge.svg"))
    command.add_argument("--link", default="", metavar="URL",
                         help="where the signed record is, https:// only")  # fmt: skip


def _badge(args: argparse.Namespace) -> int:
    try:
        picture = badge.svg(args.attestation.read_bytes(), args.link)
        args.out.write_text(guard(picture, "the badge"), encoding="utf-8")
    except (badge.BadgeError, SaltError, OSError) as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    print(args.out)
    print(f"for a README: {badge.markdown(args.out.as_posix(), args.link)}")
    return EXIT_PASS


def _add_conformance(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "conformance", help="check the rules of LVEF 2.0 against the reference cases",
        description="Work out the assessment of each reference case and compare it with the "
                    "published one, byte for byte. No EDA tool is needed.",
        epilog="Exit codes: 0 = every case conforms, 1 = one does not, 2 = there is no case.",
    )  # fmt: skip
    command.add_argument("cases", type=Path, nargs="?", default=Path("conformance/cases"),
                         help="the folder with the cases (default: conformance/cases)")  # fmt: skip


def _conformance(args: argparse.Namespace) -> int:
    try:
        rows = conformance.check(args.cases)
    except conformance.ConformanceError as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    for name, conforms, title in rows:
        print(f"{'conforms' if conforms else 'DIFFERS ':<10}{name}: {title}")
    wrong = sum(not conforms for _, conforms, _ in rows)
    print(f"\n{len(rows) - wrong} of {len(rows)} cases conform to {lvef.SCHEMA_VERSION}")
    return EXIT_FAIL if wrong else EXIT_PASS


def _add_defects(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "defects", help="would the suites have found bugs that really happened?",
        description="For each entry of the manifest: grade the suite on the corrected design with "
                    "planted faults, then put the historical file from before the correction in "
                    "its place and see whether an assertion fails.",
        epilog="Exit codes: 0 = every check ended, whatever was found, 2 = an error.",
    )  # fmt: skip
    command.add_argument("manifest", type=Path, nargs="?",
                         default=Path("benchmarks/real_defects/defects.yaml"))  # fmt: skip
    command.add_argument("--out", type=Path, default=Path("defects-out"))
    command.add_argument("--jobs", "--max-workers", type=int, default=default_jobs())
    command.add_argument("--only", default="", help="the id of one defect")
    command.add_argument("--no-planted", action="store_true",
                         help="only the historical defects, no certified kill rates")  # fmt: skip


def _defects(args: argparse.Namespace) -> int:
    try:
        record = real_defects.run(
            args.manifest, args.out, args.jobs, args.only, not args.no_planted,
            lambda line: print(line, flush=True),
        )  # fmt: skip
    except (ConfigError, ToolError, OSError) as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    shown = real_defects.text(record)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "real_defects.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (args.out / "REAL_DEFECTS.md").write_text(shown, encoding="utf-8")
    print("\n" + shown.split("\n", 1)[0])
    return EXIT_PASS


def _add_declare_holdout(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "declare-holdout", help="the hash of the held-out faults, to commit before the run",
        description="Make the faults, split them with the secret salt, and print the hash of the "
                    "held-out half. No assertion is graded. Write the hash into the section "
                    "policy of lemma.yaml and commit it before the run.",
    )  # fmt: skip
    command.add_argument("--config", type=Path, default=Path("lemma.yaml"))
    command.add_argument("--jobs", "--max-workers", type=int, default=default_jobs())


def _declare_holdout(args: argparse.Namespace) -> int:
    try:
        if not read_salt():
            raise SaltError(f"set {SALT_VARIABLE} to a random value first. Without it, anybody "
                            "who has the RTL can compute the split")  # fmt: skip
        found = pipeline.held_out_commitment(load(args.config), args.jobs)
    except (ConfigError, LexError, SaltError, UnsupportedSVA, ToolError) as error:
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
    print(f"# {found['faults']} held-out faults\npolicy:\n"
          f"  held_out_sha256: {found['held_out_sha256']}")  # fmt: skip
    return EXIT_PASS


def _for_publication(config: Config) -> Config:
    """A result that is published has to show that its hidden half was fixed before."""
    for_publication()
    if not config.policy.held_out_sha256:
        raise ConfigError(
            "'--publish' needs 'policy.held_out_sha256'. Run lemma-gate commit-hash, write the "
            "hash into lemma.yaml, and commit both before this run"
        )
    policy = replace(config.policy, require_predeclared_holdout=True)
    return replace(config, policy=policy, options=(*config.options, "--publish"))


def _add_commit_hash(commands: argparse._SubParsersAction) -> None:
    command = commands.add_parser(
        "commit-hash", help="commit to the held-out faults and to the salt, in one small file",
        description="Write holdout_commitment.json with the hash of the held-out faults and the "
                    "hash of the secret salt. Publish it before the run, and the salt after it. "
                    "No assertion is graded.",
    )  # fmt: skip
    command.add_argument("--config", type=Path, default=Path("lemma.yaml"))
    command.add_argument("--jobs", "--max-workers", type=int, default=default_jobs())
    command.add_argument("--out", type=Path, default=Path(commitment.NAME))
    either = command.add_mutually_exclusive_group()
    either.add_argument(
        "--rekor", action="store_true",
        help="also sign the file with cosign, which writes its hash and the identity that signs "
             "into the public log Rekor. This uses the network",
    )  # fmt: skip
    either.add_argument("--check", type=Path, metavar="FILE",
                        help="does the revealed salt give this commitment?")  # fmt: skip


def _commit_hash(args: argparse.Namespace) -> int:
    try:
        config = load(args.config)
        if args.check:
            published = json.loads(args.check.read_text(encoding="utf-8"))
            wrong = commitment.differences(published, config, args.jobs)
            print("\n".join(wrong) or "the salt gives the published commitment")
            return EXIT_FAIL if wrong else EXIT_PASS
        made = commitment.make(config, args.jobs)
        args.out.write_text(commitment.render(made), encoding="utf-8")
        print(f"{args.out}: {made['held_out_faults']} held-out faults\npolicy:\n"
              f"  held_out_sha256: {made['held_out_sha256']}")  # fmt: skip
        if args.rekor:
            print(f"{commitment.log_in_rekor(args.out)}: the proof of the entry in Rekor")
    except (ConfigError, LexError, SaltError, UnsupportedSVA, ToolError, OSError,
            json.JSONDecodeError) as error:  # fmt: skip
        print(f"lemma-gate: error: {error}", file=sys.stderr)
        return EXIT_ERROR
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
