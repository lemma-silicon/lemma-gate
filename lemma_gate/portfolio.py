"""``lemma-gate portfolio``: one offline page about all modules of a project.

A manifest names every module, also those that nobody has assessed yet. So the page always shows
the whole denominator: a project with three good records and forty modules without one does not
look good. Every number comes from the attestations. The manifest adds what a person knows: the
owner, the plan and the review.

There is no average over the modules and no total score, because the modules have different
faults. The page loads nothing, and its links go to the report files beside it.
"""

from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass, fields
from datetime import date
from pathlib import Path
from urllib.parse import quote

import yaml

from . import __version__, action_plan, compare, lvef, report
from .html_report import escape
from .report import DIGEST
from .salt import guard

VERSION = 1
NOT_REVIEWED, IN_REVIEW, ACCEPTED, REJECTED = "NOT_REVIEWED", "IN_REVIEW", "ACCEPTED", "REJECTED"
OUTDATED = "OUTDATED"  # the review was about another record than the one that the manifest names
REVIEWS = (ACCEPTED, REJECTED, IN_REVIEW, OUTDATED, NOT_REVIEWED)
NO_BASELINE = "NO_BASELINE"
TONE = {
    lvef.CRITERIA_MET: "met", lvef.CONDITIONAL: "conditional", lvef.REVIEW_REQUIRED: "review",
    lvef.INCOMPLETE: "open", lvef.INCONCLUSIVE: "open", lvef.UNSUPPORTED: "open",
    lvef.NOT_ASSESSED: "none",
}  # fmt: skip
STEPS = 5  # of the action plan of one module


class PortfolioError(ValueError):
    """The manifest cannot be used."""


@dataclass(frozen=True)
class Review:
    """What a person decided about one record. ``record`` is the start of its SHA-256."""

    status: str = NOT_REVIEWED
    by: str = ""
    date: str = ""
    record: str = ""


@dataclass(frozen=True)
class Entry:
    """One module, as the manifest names it."""

    name: str
    owner: str = ""
    attestation: str = ""
    report: str = ""
    baseline: str = ""
    planned: str = ""  # a date or a milestone, for a module without a record
    note: str = ""
    review: Review = Review()


@dataclass(frozen=True)
class Module:
    """An entry with what its files say."""

    entry: Entry
    record: dict | None = None
    comparison: dict | None = None
    link: str = ""

    @property
    def disposition(self) -> str:
        return (self.record or {}).get("disposition", lvef.NOT_ASSESSED)

    @property
    def assessed(self) -> bool:
        """Is there a record with a disposition that says something about the module?"""
        return self.disposition != lvef.NOT_ASSESSED

    @property
    def review(self) -> str:
        review = self.entry.review
        if review.status == NOT_REVIEWED or not self.record:
            return NOT_REVIEWED
        fits = review.record and self.record[DIGEST].startswith(review.record)
        if review.status in (ACCEPTED, REJECTED) and not fits:
            return OUTDATED
        return review.status

    @property
    def eligibility(self) -> str:
        return self.comparison["eligibility"] if self.comparison else NO_BASELINE

    @property
    def state(self) -> str:
        """Why there is no disposition, or its meaning."""
        if self.assessed:
            return lvef.MEANING[self.disposition]
        if self.record is None:
            return "No record yet."
        if lvef.is_record(self.record):
            return lvef.MEANING[self.disposition]
        return (f"The record is from before LVEF 1.0 and holds no LVEF disposition. The verdict of "
                f"its gate is {self.record['verdict']}.")  # fmt: skip


# ----------------------------------------------------------------------------- Manifest


def load(path: Path) -> tuple[str, list[Entry]]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise PortfolioError(f"cannot read {path}: {error}") from error
    if not isinstance(raw, dict) or raw.get("version") != VERSION:
        raise PortfolioError(f"{path} must start with 'version: {VERSION}'")
    _known(raw, {"version", "name", "modules"}, "the manifest")
    modules = raw.get("modules")
    if not isinstance(modules, list) or not modules:
        raise PortfolioError("'modules' must list every module of the project")
    entries = [_entry(module) for module in modules]
    twice = [name for name, n in Counter(e.name for e in entries).items() if n > 1]
    if twice:
        raise PortfolioError(f"these modules stand twice in the manifest: {', '.join(twice)}")
    return _text(raw, "name", "the manifest") or "Project", entries


def _entry(raw: object) -> Entry:
    if not isinstance(raw, dict) or not raw.get("name"):
        raise PortfolioError("each module needs a 'name'")
    where = f"module {raw['name']}"
    _known(raw, {f.name for f in fields(Entry)}, where)
    values = {f.name: _text(raw, f.name, where) for f in fields(Entry) if f.name != "review"}
    entry = Entry(**values, review=_review(raw.get("review"), where))
    if (entry.baseline or entry.report) and not entry.attestation:
        raise PortfolioError(f"{where}: a 'report' or 'baseline' needs an 'attestation'")
    return entry


def _review(raw: object, where: str) -> Review:
    if raw is None:
        return Review()
    if not isinstance(raw, dict):
        raise PortfolioError(f"{where}: 'review' must be a mapping")
    _known(raw, {f.name for f in fields(Review)}, f"{where}, review")
    review = Review(**{f.name: _text(raw, f.name, where) for f in fields(Review) if f.name in raw})
    allowed = (NOT_REVIEWED, IN_REVIEW, ACCEPTED, REJECTED)
    if review.status not in allowed:
        raise PortfolioError(f"{where}: 'review.status' must be one of {', '.join(allowed)}")
    signed = review.by and review.date and len(review.record) >= 12
    if review.status in (ACCEPTED, REJECTED) and not signed:
        raise PortfolioError(
            f"{where}: a review that is {review.status} needs 'by', 'date' and 'record', the first "
            "12 or more digits of the attestation_sha256 that was reviewed"
        )
    return review


def _known(raw: dict, names: set[str], where: str) -> None:
    if unknown := {str(k) for k in raw} - names:
        raise PortfolioError(f"{where}: unknown settings: {', '.join(sorted(unknown))}")


def _text(raw: dict, name: str, where: str) -> str:
    value = raw.get(name)
    if value is None:
        return ""
    if isinstance(value, date) or (isinstance(value, int) and not isinstance(value, bool)):
        return str(value)  # YAML reads 2027-03-01 as a date, and digits as a number
    if not isinstance(value, str):
        raise PortfolioError(f"{where}: '{name}' must be a text")
    return value


# ------------------------------------------------------------------------------ Reading


def collect(manifest: Path, out: Path) -> tuple[str, list[Module], list[str]]:
    """The name of the project, its modules, and what a reader of the page has to know."""
    title, entries = load(manifest)
    folder, notes, found = manifest.resolve().parent, [], []
    for entry in entries:
        if not entry.attestation:
            found.append(Module(entry))
            continue
        record = compare.read(folder / entry.attestation)
        baseline = compare.read(folder / entry.baseline) if entry.baseline else None
        link = ""
        if entry.report:
            target = folder / entry.report
            if target.is_file():
                link = quote(Path(os.path.relpath(target, out.resolve().parent)).as_posix())
            else:
                notes.append(f"{entry.name}: the report {entry.report} is not there, so the page "
                             "has no link to it")  # fmt: skip
        found.append(
            Module(entry, record, compare.records(baseline, record) if baseline else None, link)
        )
    return title, found, notes


# --------------------------------------------------------------------------------- Page


def write(manifest: Path, out: Path) -> list[str]:
    title, modules, notes = collect(manifest, out)
    text = render(title, modules, notes)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return notes


def render(title: str, modules: list[Module], notes: list[str]) -> str:
    style = Path(__file__).with_name("portfolio.css").read_text(encoding="utf-8")
    said = "".join(f"<li>{escape(note)}</li>" for note in notes)
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src \
'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="lemma-gate {__version__}">
<title>{escape(title)}: Verification Quality Portfolio</title>
<style>
{style}</style>
</head>
<body>
<header><span class="brand">Lemma Silicon</span><span>Verification Quality Portfolio</span>
<span>lemma-gate {__version__}, {_methodology(modules)}</span></header>
<main>
<h1>{escape(title)}</h1>
{_counts(modules)}
{_overview(modules)}
{_list(modules)}
<h2>Each module</h2>
{"".join(_detail(m) for m in modules)}
<h2>How to read this page</h2>
<ul class="notes">
<li>{lvef.DECISION_SUPPORT.replace("This record", "This page")}</li>
<li>Every module of the manifest is counted, also those without a record. A module that the \
manifest leaves out cannot be seen here.</li>
<li>There is no average over the modules and no total score. Each module has its own faults, so \
their rates are not one measure.</li>
<li>Dispositions follow the policy of each module. The policies can differ, and each module names \
its own.</li>
<li>Owner, plan and review come from the manifest. Everything else comes from the attestations, \
whose digests were checked.</li>
{said}</ul>
</main>
</body>
</html>
"""
    return guard(page, "the portfolio")


def _counts(modules: list[Module]) -> str:
    assessed = sum(m.assessed for m in modules)
    accepted = sum(m.review == ACCEPTED for m in modules)
    tiles = [
        ("Modules planned", len(modules), "all that the manifest names"),
        ("Assessed", assessed, f"of {len(modules)} planned"),
        ("Not assessed", len(modules) - assessed, f"of {len(modules)} planned"),
        ("Review accepted", accepted, f"of {len(modules)} planned"),
    ]
    cells = "".join(f"<div><dt>{name}</dt><dd>{value}<small>{note}</small></dd></div>"
                    for name, value, note in tiles)  # fmt: skip
    return f'<dl class="tiles">{cells}</dl>'


def _overview(modules: list[Module]) -> str:
    groups = (
        ("Dispositions", lvef.DISPOSITIONS, [m.disposition for m in modules], TONE),
        ("Review", REVIEWS, [m.review for m in modules],
         {ACCEPTED: "met", REJECTED: "review", OUTDATED: "conditional", IN_REVIEW: "open"}),
        ("Comparison with the baseline", (*compare.STATES, NO_BASELINE),
         [m.eligibility for m in modules],
         {compare.DIRECT: "met", compare.CONDITIONAL: "conditional", compare.RESET: "review",
          compare.INSUFFICIENT: "open"}),
    )  # fmt: skip
    return f'<div class="groups">{"".join(_bars(*group) for group in groups)}</div>'


def _bars(title: str, names: tuple[str, ...], values: list[str], tone: dict[str, str]) -> str:
    """One bar for each state, also for those that no module has. All have the same scale."""
    counts, whole = Counter(values), len(values)
    rows = "".join(
        f'<tr><th scope="row">{_words(name)}</th><td class="track">'
        f'<i class="{tone.get(name, "none")}" style="width:{counts[name] / whole:.2%}"></i></td>'
        f'<td class="number">{counts[name]}</td></tr>'
        for name in names
    )
    return (f"<section><h2>{title}</h2><table class=\"bars\"><caption>Modules, of {whole} "
            f"planned</caption><tbody>{rows}</tbody></table></section>")  # fmt: skip


def _methodology(modules: list[Module]) -> str:
    """The versions of LVEF that the records on the page follow."""
    found = {m.record["schema_version"] for m in modules if m.record and lvef.is_record(m.record)}
    return " and ".join(sorted(found)) or lvef.SCHEMA_VERSION


def _list(modules: list[Module]) -> str:
    head = ("Module", "Owner", "Disposition", "Held-out effectiveness", "Completeness",
            "Certainty", "Mode", "Review", "Comparison", "Report")  # fmt: skip
    rows = "".join(_row(m) for m in modules)
    cells = "".join(f'<th scope="col">{name}</th>' for name in head)
    return (f'<h2>Modules</h2><div class="wide"><table class="modules"><thead><tr>{cells}</tr>'
            f"</thead><tbody>{rows}</tbody></table></div>")  # fmt: skip


def _row(module: Module) -> str:
    entry, record = module.entry, module.record
    shown = ["\N{EN DASH}"] * 4
    if record and lvef.is_record(record):
        d = record["dimensions"]
        score = d["assertion_effectiveness"]["held_out"]
        best = score and score.get("certified", score["effective"])
        shown = [
            report.with_interval(best) if best else "not graded",
            _percent(d["assessment_completeness"]["percent"]),
            _percent(d["classification_certainty"]["percent"]),
            _words(d["assessment_mode"]),
        ]
    anchor = f"#{_anchor(module)}"
    link = f'<a href="{escape(module.link)}">Open</a>' if module.link else "\N{EN DASH}"
    cells = "".join(f"<td>{escape(text)}</td>" for text in shown)
    return (
        f'<tr><th scope="row"><a href="{anchor}">{escape(entry.name)}</a></th>'
        f"<td>{escape(entry.owner or 'not named')}</td>"
        f"<td>{_tag(module.disposition)}{_severity(module)}</td>{cells}"
        f"<td>{_words(module.review)}</td><td>{_words(module.eligibility)}</td><td>{link}</td></tr>"
    )


def _severity(module: Module) -> str:
    """How many open points block, and how many are advice. Since LVEF 2.0."""
    if not module.record or not lvef.is_record(module.record):
        return ""
    counts = module.record["disposition_basis"].get("open_point_counts")
    if not counts or not any(counts.values()):
        return ""
    return f"<br><small>{', '.join(f'{n} {kind}' for kind, n in counts.items())}</small>"


def _detail(module: Module) -> str:
    entry, record = module.entry, module.record
    facts = [("Owner", entry.owner or "not named"), ("Planned", entry.planned),
             ("Note", entry.note)]  # fmt: skip
    body = ""
    if record:
        facts += [("Design", record["top"]), ("Attestation SHA-256", record[DIGEST]),
                  ("Commit of the inputs", record["source"]["git_commit"] or "not recorded"),
                  ("Gate", f"lemma-gate {record['tools']['lemma-gate']}")]  # fmt: skip
        review = entry.review
        if review.status != NOT_REVIEWED:
            about = f" of record {review.record[:12]}" if review.record else ""
            who = ", ".join(filter(None, (review.by, review.date)))
            facts.append(("Review", f"{_words(module.review)}{about}" + (f": {who}" * bool(who))))
        if module.comparison:
            facts.append(("Comparison", module.comparison["meaning"]))
        if lvef.is_record(record):
            facts.append(("Policy", report.policy_line(record)))
            body = _measured(record)
    listed = "".join(f"<div><dt>{name}</dt><dd>{escape(value)}</dd></div>"
                     for name, value in facts if value)  # fmt: skip
    changes = ""
    if module.comparison and module.comparison["changes"]:
        changes = "<h3>Changes since the baseline</h3>" + _table(
            ("Aspect", "Effect", "Why it matters"),
            [(c["aspect"], c["effect"], c["why"]) for c in module.comparison["changes"]],
        )
    link = f'<p><a href="{escape(module.link)}">Open the report of this module</a></p>' * bool(
        module.link
    )
    return (
        f'<details id="{_anchor(module)}"><summary>{escape(entry.name)} {_tag(module.disposition)}'
        f'</summary><p>{escape(module.state)}</p>{link}<dl class="facts">{listed}</dl>'
        f"{body}{changes}</details>"
    )


def _measured(record: dict) -> str:
    text = "<h3>Assessment dimensions</h3>"
    text += _table(("Dimension", "Value", "Detail"), report.dimension_rows(record))
    text += "<h3>Acceptance criteria</h3>"
    text += _table(("Criterion", "Set by", "Result", "Measured"), report.criterion_rows(record))
    if steps := action_plan.steps(record):
        text += f"<h3>{action_plan.TITLE}</h3>"
        text += _table(action_plan.COLUMNS, [step.cells() for step in steps[:STEPS]])
        if (more := len(steps) - STEPS) > 0:
            text += f"<p>{more} more in the REPORT.md of the module.</p>"
    return text


def _table(header: tuple[str, ...], rows: list[tuple]) -> str:
    head = "".join(f'<th scope="col">{escape(h)}</th>' for h in header)
    body = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in row) + "</tr>" for row in rows)
    return (f'<div class="wide"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody>'
            "</table></div>")  # fmt: skip


def _tag(disposition: str) -> str:
    return f'<span class="tag {TONE[disposition]}">{_words(disposition)}</span>'


def _anchor(module: Module) -> str:
    """A name that is allowed in a link, and different for each module."""
    return "module-" + "".join(c if c.isalnum() and c.isascii() else f"-{ord(c):x}-"
                               for c in module.entry.name)  # fmt: skip


def _percent(value: float | None) -> str:
    return "not started" if value is None else f"{value:g} %"


def _words(state: str) -> str:
    return state.replace("_", " ")
