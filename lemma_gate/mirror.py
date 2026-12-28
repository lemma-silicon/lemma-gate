"""``lemma-gate mirror``: one command that grades the assertions that you already have.

It is for an engineer whose assertions all pass, and who wants to know what they would miss. It
does in one step what ``init``, ``check``, ``report`` and ``export`` do, with these choices:

- the assertions are the ones that are there, in the files of ``--sva`` and in the RTL. None is
  written, none is changed, and no model and no network is used.
- a statement that the engine cannot check, for example liveness, is set aside by name. A trigger
  that is not reached within the depth is named too. Both are in the config, with the reason, and
  in every report, so the score never hides what it does not cover.
- the assertions that pass are audited, see assurance.py.

Everything is written below ``--out-dir``, together with the lemma.yaml that repeats the run.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from . import executive, formal, html_report, interop, lowering, onboard, panel, pipeline, report
from .config import Config, load
from .tools import run_sby

RUN = "run"  # the folder with the staged sources and every solver job
FORMATS = ("sarif", "junit")
COPIED = ("attestation.json", "REPORT.md", report.WITNESSES)


@dataclass(frozen=True)
class Result:
    attestation: dict
    files: list[Path]
    seconds: float


class NotReady(ValueError):
    """The design or the assertions do not elaborate. ``problems`` says what is in the way."""

    def __init__(self, problems: list[str]):
        super().__init__(problems[0] if problems else "")
        self.problems = problems


def run(
    found: onboard.Found,
    choices: onboard.Choices,
    out: Path,
    jobs: int,
    progress: Callable[[str], None] = lambda _: None,
    keep_stopped: bool = False,
) -> Result:
    began = time.monotonic()
    prepare(out)
    config = onboard.write(found, out / "lemma.yaml", True, progress, choices)
    for note in found.notes:
        progress(f"note         {note}")
    if found.problems:
        raise NotReady(found.problems)
    for name, aside in found.aside.items():
        progress(f"set aside    {name}: {aside.reason}")
    unreached = triggers_out_of_reach(config)
    if unreached:
        for name in unreached:
            shown = name.removeprefix(lowering.TRIGGER_PREFIX)
            progress(f"no trigger   {shown}: not reached in {config.formal.depth} steps")
        config = replace(config, formal=replace(config.formal, known_unreached=unreached))
        text = onboard.render(config, onboard.cells_of(config), found.aside)
        config.path.write_text(text, encoding="utf-8")
        config = load(config.path, choices.method)
    attestation = pipeline.run_check(
        config, out / RUN, jobs, progress=progress, keep_stopped=keep_stopped
    )
    files = publish(out, config)
    tidy(out / RUN)
    return Result(attestation, files, time.monotonic() - began)


def prepare(out: Path) -> None:
    """Make the folder, or take one that an earlier run of ``mirror`` made."""
    marker = out / onboard.MIRROR_MARKER
    if out.exists() and any(out.iterdir()) and not marker.is_file():
        raise onboard.OnboardError(
            f"{out} is not empty and was not made by lemma-gate mirror; choose another --out-dir"
        )
    out.mkdir(parents=True, exist_ok=True)
    marker.write_text("", encoding="utf-8")


def triggers_out_of_reach(config: Config) -> tuple[str, ...]:
    """The covers and triggers that the depth does not reach. Another result is left to the gate."""
    with tempfile.TemporaryDirectory(prefix="lemma-mirror-") as scratch:
        workspace = formal.Workspace(config, Path(scratch) / "work")
        engine = config.formal.cover_engine
        workspace.write_job("reach", "cover", engine, traces=False)
        result = run_sby("reach", workspace.path)
    if result.status != "FAIL":
        return ()
    return tuple(name for name, reached in result.covers.items() if not reached)


def publish(out: Path, config: Config) -> list[Path]:
    """The results at the top of the folder, and the pages that are made from them."""
    for name in COPIED:
        shutil.copyfile(out / RUN / name, out / name)
    attestation = out / COPIED[0]
    html_report.write(attestation, out / "report.html")
    executive.write(attestation, out / "executive_triage.html")
    evidence = interop.Evidence.read(attestation, config.path)
    written = interop.export(evidence, FORMATS, out)
    names = ("executive_triage.html", "report.html", *COPIED)
    return [*(out / name for name in names), *written, config.path]


def tidy(run: Path) -> None:
    """Remove the solver models of finished jobs, which are most of the size of the folder.

    The logs and the traces stay, and so does each .sby file, which makes its job again.
    """
    for job in run.glob("**/config.sby"):
        shutil.rmtree(job.parent / "model", ignore_errors=True)
        shutil.rmtree(job.parent / "src", ignore_errors=True)  # copies of what the .sby names


def summary(attestation: dict) -> list[str]:
    """The answer in a few lines: what passes, what is idle, and what escaped."""
    stages = attestation["stages"]
    sound, mutation = stages["soundness"], stages["mutation"]
    if sound["status"] != "PASS":
        reasons = "; ".join(sound.get("reasons", [])) or "the assertions were not checked"
        return [f"The assertions do not all pass on the design, so nothing was graded: {reasons}"]
    checked = attestation.get("suite", {}).get("assertions_checked", len(sound["assertions"]))
    lines = [
        f"{checked} assertions pass, each with an unbounded proof." if checked != 1
        else "1 assertion passes, with an unbounded proof."
    ]  # fmt: skip
    if record := panel.record_of(attestation):
        lines += [f"{t.label}: {t.value} ({t.detail})." for t in panel.tiles(record)]
    if mutation["status"] == "NOT_RUN":
        return [*lines, "No fault was graded: " + "; ".join(stages["non_vacuity"]["reasons"])]
    splits = [mutation["tuning"], mutation["held_out"]]
    killed, equal, real, open_ = (
        sum(s[k] for s in splits)
        for k in ("killed", "proven_equivalent", "survived_real", "equiv_undecided")
    )
    lines.append(
        f"{real} fault{'s' * (real != 1)} escaped with every assertion still passing, "
        f"and {killed} {'was' if killed == 1 else 'were'} noticed. "
        f"Proven to change nothing that a port can show: {equal}."
        + f" Undecided: {open_}." * bool(open_)
    )  # fmt: skip
    return lines
