"""``lemma-gate report``: one HTML file about one attestation.

The file needs nothing else: no network, no font, no library. Its own content security policy
forbids to load anything. All charts and waveforms are SVG that is written here, so the page is
complete without JavaScript. The script in html_report.js only adds the theme, the values
under the pointer, and the zoom.

The attestation is the source. What lies beside it is shown too, if it belongs to it:

    evidence.json               the rounds of lemma-agent, and what the gate rejected
    PREREGISTRATION.json        what was fixed before the run
    attestation_x64_linux.json  the same result from x64 Linux
    witnesses.json              the ports of each survivor, see report.write_witnesses
    bug_hunt.json               defective designs, and what the sealed suite said about them
    transcript/prompts.tar.gz   the witnesses that the model saw, round by round
    report_notes.txt            one limit of the run in each line, in the words of its author

A file that belongs to another result is an error. The same files give the same bytes.
"""

from __future__ import annotations

import html
import json
import re
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, action_plan, lvef, panel, scaling, verdicts
from .classes import CLASSES, CLASSES_1_0, OPERATOR, TITLES
from .report import (
    BRACKETS,
    DIGEST,
    SCHEMA,
    TELEMETRY,
    WITNESSES,
    copy_rows,
    copy_summary,
    criterion_rows,
    cross_host_digest,
    digest,
    dimension_rows,
    policy_line,
    requirement_rows,
    same_result,
    sampled,
    semantics,
    stage0_rows,
    strict_rows,
    unfinished,
)
from .salt import guard

X64, BUGS = "attestation_x64_linux.json", "bug_hunt.json"
CLASS_NAMES = TITLES
SPLITS = (("tuning", "Tuning"), ("held_out", "Sealed held-out"))
TONE = {
    lvef.CRITERIA_MET: "pass", lvef.CONDITIONAL: "conditional", lvef.REVIEW_REQUIRED: "fail",
}  # fmt: skip
OLDER = (
    "This attestation is from before LVEF 1.0. It holds no LVEF disposition, so the word above is "
    "the verdict of the gate."
)
REJECTED = {
    "unsound": "false on the design", "vacuous": "can never be triggered",
    "unproven": "not proven in time", "not_port_only": "uses more than the ports",
    "unsupported_sva": "outside the supported SVA", "forbidden": "not allowed in a proposal",
    "not_portable": "not portable", "does_not_compile": "does not compile",
    "no_sva": "no SVA in the answer", "not_judged": "not judged",
}  # fmt: skip


PANEL_STYLE = """\
.finding { padding: 14px 18px; margin: 0 0 12px; background: var(--surface); border-radius: 10px; }
.finding summary { cursor: pointer; }
#assurance details:not(.finding) { margin: 14px 0; }
#assurance .tiles .flag dd { color: var(--amber); }
#assurance td:first-child { font-family: var(--mono); font-size: 13px; white-space: nowrap; }
#assurance .finding td:nth-child(2) { overflow-wrap: anywhere; }
"""


class ReportError(RuntimeError):
    """The files do not give one consistent report."""


@dataclass(frozen=True)
class Trace:
    """Two circuits with the same inputs, cycle by cycle, at the ports."""

    id: str
    group: str
    title: str
    note: str
    first: int
    differs: int
    inputs: dict[str, list[str]]
    golden: dict[str, list[str]]
    mutant: dict[str, list[str]]  # the outputs that differ, and no other
    other: str = "mutant"

    @property
    def length(self) -> int:
        return len(next(iter((self.golden or self.inputs).values())))

    @property
    def at(self) -> int:
        """The column of the difference. A trace of several clocks goes on for one step."""
        return self.differs - self.first

    def differing(self) -> list[int]:
        """The columns in which an output differs."""
        return [
            k for k in range(self.length)
            if any(values[k] != self.golden[name][k] for name, values in self.mutant.items())
        ]  # fmt: skip


@dataclass
class Material:
    attestation: dict
    evidence: dict | None = None
    registration: dict | None = None
    x64: dict | None = None
    bugs: dict | None = None
    clock: str = "clk"
    clocks: tuple[str, ...] = ()  # all of them, if there is more than one
    widths: dict[str, int] = field(default_factory=dict)
    traces: list[Trace] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------ Reading


def collect(path: Path) -> Material:
    """The attestation and everything beside it that belongs to it."""
    attestation = _attestation(path)
    found = Material(attestation)
    folder = path.resolve().parent
    if attestation.get("container", {}).get("platform") == "linux-x64":
        found.x64 = attestation
    elif (folder / X64).is_file():
        found.x64 = _attestation(folder / X64)
        if not same_result(found.x64, attestation):
            raise ReportError(f"{X64} is about another result than {path.name}")
    found.registration = _load(folder / "PREREGISTRATION.json")
    found.evidence = _load(folder / "evidence.json")
    if found.evidence:
        _belongs(found.evidence["grade"], attestation, folder)
    shown = _load(folder / WITNESSES)
    if shown:
        found.clock, found.widths = shown["clock"], shown.get("widths", {})
        found.clocks = tuple(shown.get("clocks", ()))
    found.bugs = _load(folder / BUGS)
    if found.bugs:
        if found.evidence and found.bugs["suite_sha256"] != found.evidence["suite_sha256"]:
            raise ReportError(f"{BUGS} is about another suite than evidence.json")
        found.clock = found.bugs.get("clock", found.clock)
        found.traces += [
            _trace(bug["trace"], "Blind bug hunt", bug["title"], _bug_note(bug), bug["id"],
                   "defect")
            for bug in found.bugs["bugs"] if bug.get("trace")
        ]  # fmt: skip
    found.traces += _survivors(shown, attestation) + _seen_by_the_model(folder, attestation)
    notes = folder / "report_notes.txt"
    if notes.is_file():
        found.notes = [line for line in notes.read_text("utf-8").splitlines() if line.strip()]
    return found


def _load(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ReportError(f"{path.name} is not JSON: {error}") from error
    if not isinstance(data, dict):
        raise ReportError(f"{path.name} does not hold one JSON object")
    return data


def _attestation(path: Path) -> dict:
    data = _load(path)
    if data is None:
        raise ReportError(f"there is no {path}")
    if data.get("schema") != SCHEMA:
        raise ReportError(f"{path.name} is not a {SCHEMA} file")
    if data.get(DIGEST) != digest(data):
        raise ReportError(f"{path.name} was changed: its content does not have its digest")
    return data


def _belongs(grade: dict, attestation: dict, folder: Path) -> None:
    """The evidence names the attestation of the run, which can be from another platform."""
    ran = _load(folder / "attestation.json")
    known = {attestation[DIGEST]}
    if ran and cross_host_digest(ran) == cross_host_digest(attestation):
        known.add(ran[DIGEST])
    if grade["attestation_sha256"] not in known:
        raise ReportError("evidence.json is about another attestation")


def _trace(shown: dict, group: str, title: str, note: str, name: str, other: str) -> Trace:
    length = shown["differs_in_cycle"] - shown["first_cycle"] + 1

    def split(table: dict[str, str]) -> dict[str, list[str]]:
        # "=v" is how a prompt about a large design writes a value that never changes.
        return {
            signal: [values[1:]] * length if values.startswith("=") else values.split()
            for signal, values in table.items()
        }

    tables = [split(shown[k]) for k in ("inputs", "golden_outputs", "mutant_outputs")]
    if len({len(values) for table in tables for values in table.values()}) != 1:
        raise ReportError(f"the signals of the trace {name} do not have the same length")
    if not set(tables[2]) <= set(tables[1]):
        raise ReportError(f"the trace {name} has an output that the design does not have")
    return Trace(name, group, title, note, shown["first_cycle"], shown["differs_in_cycle"],
                 *tables, other)  # fmt: skip


def _bug_note(bug: dict) -> str:
    if not bug["detected"]:
        return "No assertion of the sealed suite fails on this design."
    more = len(bug["failed_assertions"]) - 1
    also = f", with {more} other assertions" if more > 1 else ", with 1 other" if more else ""
    return f"{bug['assertion']} fails in cycle {bug['cycle']}{also}."


def _splits(mutation: dict) -> dict[str, str]:
    """The name of each split. One that anybody can work out is not called sealed."""
    names = dict(SPLITS)
    if mutation.get("salted") is False:
        names["held_out"] = "Held-out"
    return names


def _rows(attestation: dict) -> dict[str, tuple[str, dict]]:
    mutation = attestation["stages"]["mutation"]
    return {row["id"]: (split, row) for split, _ in SPLITS
            for row in mutation.get(split, {}).get("mutants", [])}  # fmt: skip


def _survivors(shown: dict | None, attestation: dict) -> list[Trace]:
    rows, found = _rows(attestation), []
    splits = _splits(attestation["stages"]["mutation"])
    for witness in (shown or {"witnesses": []})["witnesses"]:
        split, row = rows.get(witness["id"], ("", {}))
        if not row or not verdicts.real(row):
            raise ReportError(f"{WITNESSES} shows {witness['id']}, which is not a survivor here")
        name = splits[split]
        note = "No assertion of the final suite notices this mutant."
        if unfinished(row):
            note = ("No assertion of the final suite was seen to fail on this mutant. The solver "
                    "stopped before it had checked them all.")  # fmt: skip
        found.append(_trace(witness, f"Survivors of the final suite: {name}", _change(row), note,
                            witness["id"], "mutant"))  # fmt: skip
    return found


def _seen_by_the_model(folder: Path, attestation: dict) -> list[Trace]:
    """The witnesses in the published prompts: mutants that survived an earlier round."""
    rows, found, seen = _rows(attestation), [], set()
    for number, prompt in reversed(_prompts(folder)):
        start = prompt.find("```json")
        if number < 2 or start < 0:  # 0 asks for the plan, 1 for the first checker
            continue
        try:
            feedback = json.loads(prompt[start + 7 : prompt.index("```", start + 7)])
        except ValueError:
            continue
        for witness in feedback.get("surviving_mutants", []):
            row = rows.get(witness["id"], ("", {}))[1]
            if witness["id"] in seen or not row:
                continue
            seen.add(witness["id"])
            killers = row.get("killed_by") or []
            now = (f"The final suite kills it with {killers[0]}." if killers
                   else "It also survives the final suite.")  # fmt: skip
            found.append(_trace(witness, "Port traces that the model was shown", _change(row),
                                f"It survived round {number - 1}. {now}", witness["id"], "mutant",
                                ))  # fmt: skip
    return found


def _prompts(folder: Path) -> list[tuple[int, str]]:
    archive, found = folder / "transcript" / "prompts.tar.gz", {}
    if archive.is_file():
        with tarfile.open(archive) as files:
            for member in files.getmembers():
                handle = files.extractfile(member)
                if handle and member.name.endswith(".prompt.md"):
                    found[member.name] = handle.read().decode()
    else:
        for path in (folder / "transcript").glob("*.prompt.md"):
            found[path.name] = path.read_text("utf-8")
    return [(int(Path(name).name[:2]), text) for name, text in sorted(found.items())]


def _change(row: dict) -> str:
    place = f"{Path(row['file']).name}:{row['line']}"
    if row["operator"] in ("late", "pulse_lost", "pulse_cut", "not_reset"):
        return f"{place}, {row['replacement']}"
    return f"{place}, {row['original']} \N{RIGHTWARDS ARROW} {row['replacement'] or '(removed)'}"


# ----------------------------------------------------------------------- Waveforms

CYCLE, ROW, TALL, HEAD = 76, 28, 16, 26  # pixels: one cycle, one signal, its swing, the ruler
DIGIT = 6.7  # width of a digit of the font of the values


def waveform(
    trace: Trace, clock: str, widths: dict[str, int], clocks: tuple[str, ...] = ()
) -> tuple[str, list[tuple]]:
    """The SVG of a trace, and its rows as (name, kind, values).

    Lengths along the time axis are in units of one cycle at zoom 1. The script stretches the
    group "stretch" and moves the texts, so a line keeps its width at every zoom.

    With several ``clocks`` a column is a step of the model, and each clock is drawn as it was.
    """
    rows = _wave_rows(trace, clock, clocks)
    wide, high = trace.length * CYCLE, HEAD + len(rows) * ROW
    bad = trace.differing()
    shapes = [
        f'<rect class="w-differs" x="{k * CYCLE}" y="0" width="{CYCLE}" height="{high}"/>'
        for k in bad
    ]
    shapes += [f'<path class="w-grid" d="M{k * CYCLE} {HEAD - 6}V{high}"/>'
               for k in range(trace.length + 1)]  # fmt: skip
    texts = [
        _text((k + 0.5) * CYCLE, 15, str(trace.first + k), f"w-cycle{' w-bad' if k in bad else ''}")
        for k in range(trace.length)
    ]
    for number, (name, kind, values) in enumerate(rows):
        top = HEAD + number * ROW + (ROW - TALL) // 2
        if kind == "clock":
            half = CYCLE / 2
            line = "".join(f"M{k * CYCLE} {top + TALL}V{top}h{half:g}V{top + TALL}h{half:g}"
                           for k in range(trace.length))  # fmt: skip
            shapes.append(f'<path class="w-line w-clock" d="{line}"/>')
            continue
        reference = trace.golden.get(name, []) if kind == "other" else []
        wrong = [bool(reference) and values[k] != reference[k] for k in range(trace.length)]
        if _is_level(name, values, widths):
            shapes += _level(values, wrong, top, kind)
        else:
            found, labels = _bus(values, wrong, top, kind)
            shapes += found
            texts += labels
    svg = (
        f'<svg class="plot" role="img" width="{wide}" height="{high}" viewBox="0 0 {wide} {high}" '
        f'data-cycles="{trace.length}" data-first="{trace.first}" '
        f"{'data-unit="Step" ' * bool(clocks)}"
        f'aria-label="{escape(f"Timing diagram of {trace.title}")}">'
        f'<g class="stretch">{"".join(shapes)}<rect class="w-cursor" x="0" y="0" '
        f'width="{CYCLE}" height="{high}"/></g>{"".join(texts)}</svg>'
    )
    return svg, rows


def _wave_rows(
    trace: Trace, clock: str, clocks: tuple[str, ...] = ()
) -> list[tuple[str, str, list[str]]]:
    """What is drawn: the clock, what moves, and each output that differs, in both versions."""
    rows = [(n, "input", trace.inputs[n]) for n in clocks if n in trace.inputs]
    rows = rows or [(clock, "clock", [])]
    rows += [
        (n, "input", v) for n, v in trace.inputs.items() if len(set(v)) > 1 and n not in clocks
    ]
    for name, values in trace.mutant.items():
        rows += [(name, "golden", trace.golden[name]), (name, "other", values)]
    return rows + [(n, "output", v) for n, v in trace.golden.items()
                   if n not in trace.mutant and len(set(v)) > 1]  # fmt: skip


def _is_level(name: str, values: list[str], widths: dict[str, int]) -> bool:
    if name in widths:
        return widths[name] == 1
    return set(values) <= {"0", "1", "x"}


def _level(values: list[str], wrong: list[bool], top: int, kind: str) -> list[str]:
    heights = {"0": top + TALL, "1": top, "x": top + TALL / 2}

    def line(first: int, last: int) -> str:
        path, now = "", None
        for k in range(first, last + 1):
            y = heights.get(values[k], heights["x"])
            path += f"M{k * CYCLE} {y:g}" if now is None else f"V{y:g}" if y != now else ""
            path += f"H{(k + 1) * CYCLE}"
            now = y
        return path

    shapes = [f'<rect class="w-unknown" x="{k * CYCLE}" y="{top}" width="{CYCLE}" '
              f'height="{TALL}"/>' for k, v in enumerate(values) if v == "x"]  # fmt: skip
    shapes.append(f'<path class="w-line w-{kind}" d="{line(0, len(values) - 1)}"/>')
    for k, bad in enumerate(wrong):
        if bad:
            start = f"M{k * CYCLE} {heights.get(values[k - 1], 0):g}V" if k else ""
            path = start + line(k, k).removeprefix(f"M{k * CYCLE} ") if start else line(k, k)
            shapes.append(f'<path class="w-line w-wrong" d="{path}"/>')
    return shapes


def _bus(values: list[str], wrong: list[bool], top: int, kind: str) -> tuple[list[str], list[str]]:
    shapes, texts, start = [], [], 0
    for k in range(1, len(values) + 1):
        if k < len(values) and values[k] == values[start] and wrong[k] == wrong[start]:
            continue
        left, right, middle = start * CYCLE, k * CYCLE, top + TALL / 2
        name = "w-wrong" if wrong[start] else f"w-{kind}"
        unknown = " w-hatched" if "x" in values[start] else ""
        shapes.append(
            f'<path class="w-line w-bus {name}{unknown}" d="M{left} {middle:g}L{left + 4} {top}'
            f'H{right - 4}L{right} {middle:g}L{right - 4} {top + TALL}H{left + 4}Z"/>'
        )
        room = right - left
        style = "w-value w-bad" if wrong[start] else "w-value"
        shown = _short(values[start], room)
        texts.append(_text((left + right) / 2, top + TALL - 4, shown, style, room, values[start]))
        start = k
    return shapes, texts


def _short(value: str, room: float) -> str:
    most = max(1, int((room - 14) / DIGIT))
    return value if len(value) <= most else value[: most - 1] + "\N{HORIZONTAL ELLIPSIS}"


def _text(x: float, y: float, text: str, name: str, room: float = 0, full: str = "") -> str:
    more = f' data-room="{room:g}" data-full="{escape(full)}"' if full else ""
    return f'<text class="{name}" x="{x:g}" y="{y:g}" data-x="{x:g}"{more}>{escape(text)}</text>'


def _names(rows: list[tuple], other: str) -> str:
    items = []
    for name, kind, _ in rows:
        tag = {"golden": "golden", "other": other}.get(kind, "")
        label = f'<span class="tag tag-{kind}">{tag}</span>' if tag else ""
        items.append(
            f'<li title="{escape(name)}"><span class="signal">{escape(name)}</span>{label}</li>'
        )
    return f'<ol class="names" style="padding-top:{HEAD}px">{"".join(items)}</ol>'


def _viewer(found: Material) -> str:
    unit = "step" if found.clocks else "cycle"
    head = (
        '<section id="waveforms"><h2>Waveforms at the ports</h2>'
        f"<p>Both circuits get the same inputs. The marked {unit} is the first one in which an "
        "output differs. Every signal is a port. Nothing here was read from inside the design.</p>"
    )
    if found.clocks:
        head += (
            "<p>A column is one step of the model, and not one clock cycle. In each step every "
            "clock can rise, fall or stay. An output that differs counts at the next rising edge "
            "of a clock, where a receiver would sample it.</p>"
        )
    if not found.traces:
        return head + '<p class="empty">There is no trace beside this attestation.</p></section>'
    groups: dict[str, list[tuple[int, Trace]]] = {}
    for number, trace in enumerate(found.traces):
        groups.setdefault(trace.group, []).append((number, trace))
    options = "".join(
        f'<optgroup label="{escape(f"{group} ({len(members)})")}">'
        + "".join(
            f'<option value="{n}">{escape(t.title)} [{escape(t.id)}]</option>' for n, t in members
        )
        + "</optgroup>"
        for group, members in groups.items()
    )
    bar = (
        '<div class="controls needs-js"><label for="pick">Trace</label>'
        f'<select id="pick">{options}</select>'
        '<span class="buttons"><button type="button" id="previous">Previous</button>'
        '<button type="button" id="next">Next</button></span>'
        '<span class="buttons" role="group" aria-label="Zoom">'
        '<button type="button" id="zoom-out" aria-label="Zoom out">\N{MINUS SIGN}</button>'
        '<button type="button" id="zoom-in" aria-label="Zoom in">+</button>'
        '<button type="button" id="zoom-fit">Fit</button></span></div>'
    )
    return (
        head
        + bar
        + "".join(_figure(n, t, found) for n, t in enumerate(found.traces))
        + (
            f'<p class="hint needs-js">Point at a {unit} to read all values. Click to hold it. '
            "With the diagram in focus, the arrow keys move and + or \N{MINUS SIGN} zoom.</p>"
            "</section>"
        )
    )


def _figure(number: int, trace: Trace, found: Material) -> str:
    svg, rows = waveform(trace, found.clock, found.widths, found.clocks)
    unit = "step" if found.clocks else "cycle"
    drawn = {name for name, _, _ in rows}
    still = [(n, v[0]) for table in (trace.inputs, trace.golden) for n, v in table.items()
             if n not in drawn]  # fmt: skip
    values = [
        {"name": name, "kind": kind,
         "tag": {"golden": "golden", "other": trace.other}.get(kind, ""), "values": shown}
        for name, kind, shown in rows if kind != "clock"
    ]  # fmt: skip
    outputs = ", ".join(trace.mutant)
    rest = ""
    if still:
        cells = "".join(f"<li><code>{escape(n)}</code> {escape(v)}</li>" for n, v in still)
        rest = (f"<details><summary>{len(still)} signals do not change in this trace</summary>"
                f'<ul class="still">{cells}</ul></details>')  # fmt: skip
    return (
        f'<figure class="trace" id="trace-{number}">'
        f'<figcaption><span class="group">{escape(trace.group)}</span>'
        f"<strong>{escape(trace.title)}</strong> <code>{escape(trace.id)}</code>"
        f'<span class="note">{escape(trace.note)} First difference: {unit} {trace.differs}, at '
        f"{escape(outputs)}.</span></figcaption>"
        f'<div class="wave">{_names(rows, trace.other)}'
        f'<div class="scroll" tabindex="0" role="group" aria-label="Timing diagram, use the arrow '
        f'keys">{svg}</div></div>'
        '<div class="readout needs-js" aria-live="polite"></div>'
        f'<script type="application/json" class="values">{_json(values)}</script>{rest}</figure>'
    )


# -------------------------------------------------------------------------- Rounds


def _convergence(found: Material) -> str:
    head = '<section id="rounds"><h2>Round by round</h2>'
    evidence = found.evidence
    if not evidence and "assertion_assurance_record" in found.attestation:
        return ""  # a suite that somebody has already: nobody expects rounds here
    if not evidence:
        return (f'{head}<p class="empty">There is no evidence.json beside this attestation, so '
                "there are no rounds to show.</p></section>")  # fmt: skip
    points = []
    if evidence.get("baseline"):
        points.append((0, evidence["baseline"], {}, 0, 0))
    for row in evidence["rounds"]:
        points.append((row["round"], row["tuning"], row["rejected"], row["assertions_proven"],
                       row["properties_written"]))  # fmt: skip
    rejected = sum(sum(p[2].values()) for p in points)
    text = (
        f"<p>Kill rate on the tuning mutants after each round, and the drafts that the gate "
        f"rejected in it: {rejected} in total.</p>"
    )
    held = evidence["grade"].get("held_out")
    sealed = ""
    if held:
        sealed = ("<p>The best suite was then sealed and graded once on the held-out mutants: "
                  f"<strong>{percent(_effective(held))}</strong> effective, "
                  f"{percent(_raw(held))} raw.</p>")  # fmt: skip
    return f"{head}{text}{_rounds_chart(points)}{_rounds_table(points)}{sealed}</section>"


def _rounds_chart(points: list[tuple]) -> str:
    """Two panels over one axis of rounds. The counts have a scale of their own below the rates."""
    left, step, high, gap, low = 64, 150, 200, 44, 70
    wide = left + step * len(points) + 96
    top, base = 18, 18 + high
    floor = base + gap + low
    most = max(1, *(sum(p[2].values()) for p in points))

    def x(index: int) -> float:
        return left + step * (index + 0.5)

    right = x(len(points) - 1) + 8  # the end of the lines; the names of the rates follow

    def y(rate: float) -> float:
        return base - high * rate

    parts = []
    for tick in (0, 0.25, 0.5, 0.75, 1):
        parts.append(f'<path class="c-grid" d="M{left} {y(tick):g}H{right:g}"/>'
                     f'<text class="c-tick" x="{left - 10}" y="{y(tick) + 4:g}" '
                     f'text-anchor="end">{tick:.0%}</text>')  # fmt: skip
    graded = [(i, p[1]) for i, p in enumerate(points) if p[1]]
    if graded:
        limit = graded[-1][1]["threshold"]
        parts.append(f'<path class="c-limit" d="M{left} {y(limit):g}H{right:g}"/>'
                     f'<text class="c-note" x="{left + 6}" y="{y(limit) - 6:g}">'
                     f"Threshold {limit:.0%}</text>")  # fmt: skip
    ends = []
    best = _best(graded[-1][1] if graded else {})
    for name in (best, "raw"):
        rate_of = _RATES[name]
        line = " ".join(f"{x(i):g},{y(rate_of(s)):g}" for i, s in graded)
        parts.append(f'<polyline class="c-line {_COLOUR[name]}" points="{line}"/>')
        dot = f"c-dot {_COLOUR[name]}"
        parts += [f'<circle class="{dot}" cx="{x(i):g}" cy="{y(rate_of(s)):g}" r="4.5"/>'
                  for i, s in graded]  # fmt: skip
        if graded:
            ends.append((name, x(graded[-1][0]), rate_of(graded[-1][1])))
    if len(ends) == 2:
        apart = max(0, 16 - high * (ends[0][2] - ends[1][2])) / 2
        for (name, at, rate), shift in zip(ends, (-apart, apart), strict=True):
            parts.append(f'<text class="c-end" x="{at + 14:g}" y="{y(rate) + 4 + shift:g}">'
                         f"{rate:.1%} {name}</text>")  # fmt: skip
    parts.append(f'<path class="c-axis" d="M{left} {floor}H{right:g}"/>'
                 f'<text class="c-tick" x="{left - 10}" y="{floor - low / 2 + 4:g}" '
                 'text-anchor="end">Rejected</text>')  # fmt: skip
    for i, (number, _, kinds, _, _) in enumerate(points):
        count = sum(kinds.values())
        tall = (low - 18) * count / most
        if count:
            parts.append(f'<path class="c-bar" d="{_column(x(i) - 11, floor, 22, tall)}"/>')
        parts += [
            f'<text class="c-count" x="{x(i):g}" y="{floor - tall - 6:g}">{count}</text>',
            f'<text class="c-label" x="{x(i):g}" y="{floor + 20}">Round {number}</text>',
        ]
    for i, (number, score, kinds, proven, _) in enumerate(points):
        lines = [f"Round {number}"]
        if score:
            lines += [f"{_RATES[best](score):.1%} {best}",
                      f"{_raw(score):.1%} raw",
                      f"{score['killed']} of {score['total']} killed"]  # fmt: skip
        lines += [f"{proven} assertions proven"]
        lines += [f"{n} rejected: {REJECTED.get(k, k)}" for k, n in kinds.items()]
        tip = escape("\n".join(lines))
        parts.append(f'<rect class="c-hit" x="{x(i) - step / 2:g}" y="{top}" width="{step}" '
                     f'height="{floor - top}" tabindex="0" data-tip="{tip}" '
                     f'aria-label="{escape("; ".join(lines))}"/>')  # fmt: skip
    return (
        '<ul class="legend"><li><i class="key key-effective"></i>'
        f"{best.capitalize()} kill rate</li>"
        '<li><i class="key key-raw"></i>Raw kill rate</li>'
        '<li><i class="key key-bar"></i>Drafts rejected by the gate</li></ul>'
        f'<div class="chart"><svg id="convergence" role="img" width="{wide}" height="{floor + 30}" '
        f'viewBox="0 0 {wide} {floor + 30}" aria-label="Kill rates and rejected drafts by round">'
        f"{''.join(parts)}</svg></div>"
    )


def _column(x: float, floor: float, wide: float, tall: float) -> str:
    """A bar with a round upper end and a square foot."""
    r = min(4, tall)
    return (f"M{x:g} {floor:g}V{floor - tall + r:g}q0 {-r:g} {r:g} {-r:g}h{wide - 2 * r:g}"
            f"q{r:g} 0 {r:g} {r:g}V{floor:g}Z")  # fmt: skip


def _rounds_table(points: list[tuple]) -> str:
    rows = []
    for number, score, kinds, proven, written in points:
        words = ", ".join(f"{n} {REJECTED.get(k, k)}" for k, n in kinds.items()) or "none"
        rates = ("not graded", "", "")
        if score:
            rates = (f"{score['killed']} / {score['total']}", percent(_raw(score)),
                     percent(_RATES[_best(score)](score)))  # fmt: skip
        rows.append((f"Round {number}", written, proven, words, *rates))
    return _table(("Round", "Properties written", "Assertions proven", "Rejected by the gate",
                   "Killed", "Raw", _best(next((p[1] for p in points if p[1]), {})).capitalize()),
                  rows)  # fmt: skip


# --------------------------------------------------------------------- Fault classes


def _matrix(attestation: dict) -> str:
    mutation = attestation["stages"]["mutation"]
    head = '<section id="faults"><h2>Fault classes</h2>'
    if mutation["status"] == "NOT_RUN":
        return f'{head}<p class="empty">The mutants were not graded.</p></section>'
    made = mutation.get("fault_classes", [OPERATOR])
    certified = verdicts.is_certified(mutation["held_out"])
    names = tuple(n for n, _, _ in _cells_of(mutation["held_out"]))
    body = []
    # The classes of RTL bugs came with LVEF 2.0. An older record could not have made them.
    for name in [c for c in CLASSES if c in CLASSES_1_0 or c in made]:
        label, meaning = CLASS_NAMES[name]
        cells = f'<th scope="row"><strong>{label}</strong><small>{escape(meaning)}</small></th>'
        for split, _ in SPLITS:
            score = mutation[split] if "fault_classes" not in mutation and name == OPERATOR else (
                mutation[split].get("by_fault_class", {}).get(name))  # fmt: skip
            if name not in made or not score:
                why = "none in this split" if name in made else "not made in this run"
                cells += f'<td colspan="{len(names) + 1}" class="none">{why}</td>'
                continue
            cells += _score_cells(score)
        body.append(f"<tr>{cells}</tr>")
    total = '<th scope="row"><strong>All</strong></th>'
    total += "".join(_score_cells(mutation[split]) for split, _ in SPLITS)
    spans = "".join(
        f'<th colspan="{len(names) + 1}" scope="colgroup">{title}</th>'
        for title in _splits(mutation).values()
    )
    columns = "".join(
        f"<th scope='col'>{c}</th>"
        for c in (*names, "Certified" if certified else "Effective") * len(SPLITS)
    )
    meaning = (
        "A proven equivalent mutant cannot be noticed at any output, so the effective rate leaves "
        "it out. Undecided ones count as gaps."
    )
    if certified:
        meaning = (
            "The certified rate leaves out only what is proven equal to the design without any "
            "assume property. What an assumption hides, or a declared qualifier excuses, is "
            "listed apart and counts as not killed."
        )
    return (
        f"{head}<p>Each mutant is one deliberate fault. {meaning}</p>"
        '<ul class="legend"><li><i class="key part-killed"></i>Killed</li>'
        '<li><i class="key part-equal"></i>Proven equivalent</li>'
        f'<li><i class="key part-real"></i>{
            "Not killed" if certified else "Real survivor or undecided"
        }</li></ul>'
        f'<div class="table"><table id="matrix"><thead><tr><th rowspan="2" scope="col">Class</th>'
        f"{spans}</tr><tr>{columns}</tr></thead><tbody>{''.join(body)}</tbody>"
        f"<tfoot><tr>{total}</tr></tfoot></table></div>{_open(attestation)}</section>"
    )


def _cells_of(score: dict) -> list[tuple[str, int, bool]]:
    """(title, count, is it a gap?) for the classes of a score."""
    if not verdicts.is_certified(score):
        return [
            ("Killed", score["killed"], False),
            ("Proven equivalent", score["proven_equivalent"], False),
            ("Real survivors", score["survived_real"], True),
            ("Undecided", score["equiv_undecided"], True),
        ]
    shown = verdicts.columns(score)
    return [
        ("Killed", score["killed"], False),
        ("Equal to the design", score["proven_equivalent_design"], False),
        ("Masked by assumptions", score["assumption_masked"], True),
        ("Excused by the protocol", score["protocol_equivalent"], False),
        ("Certified escapes", score["certified_escapes"], True),
        ("Undecided", int(shown["Undecided"]), True),
    ]


def _score_cells(score: dict) -> str:
    basis = _best(score)
    left = verdicts.denominator(score, basis)
    parts = [("killed", score["killed"]), ("equal", score["total"] - left),
             ("real", left - score["killed"])]  # fmt: skip
    bar = "".join(f'<i class="part-{n}" style="flex:{c}"></i>' for n, c in parts if c)
    rate = percent(_RATES[basis](score)) if left else "no mutant left"
    cells = "".join(
        f"""<td{" class='gap'" if gap and count else ""}>{count}</td>"""
        for _, count, gap in _cells_of(score)
    )
    return f'{cells}<td class="rate">{rate}<span class="parts" aria-hidden="true">{bar}</span></td>'


def _open(attestation: dict) -> str:
    """The mutants that count as gaps, by name."""
    splits = _splits(attestation["stages"]["mutation"])
    rows = [
        (splits[split], row["id"], CLASS_NAMES[row.get("fault_class", OPERATOR)][0],
         _change(row),
         verdicts.because(row)
         or ("real difference, assertions not all checked" if unfinished(row)
             else "real survivor" if verdicts.real(row) else "undecided"))
        for split, row in _rows(attestation).values()
        if row["class"] in verdicts.OPEN
    ]  # fmt: skip
    hidden = [
        (splits[split], row["id"], CLASS_NAMES[row.get("fault_class", OPERATOR)][0],
         _change(row), verdicts.because(row))
        for split, row in _rows(attestation).values()
        if row["class"] in (verdicts.MASKED, verdicts.PROTOCOL, verdicts.KILLED_LATE)
    ]  # fmt: skip
    header = ("Split", "Id", "Class", "Change", "Result")
    found = "<p>No mutant is left that an assertion could still kill.</p>"
    if rows:
        found = (f"<details><summary>{len(rows)} mutants count as gaps</summary>"
                 f"{_table(header, rows)}</details>")  # fmt: skip
    if hidden:
        what = "mutants that an assumption hides, a qualifier excuses or a deeper search killed"
        found += (f"<details><summary>{len(hidden)} {what}</summary>"
                  f"{_table(header, hidden)}</details>")  # fmt: skip
    return found


# --------------------------------------------------------------------------- Verdict


def clean_room(found: Material) -> list[tuple[bool, str]]:
    """What makes a run a clean-room run, each with whether the files show it."""
    evidence, plan = found.evidence or {}, found.registration or {}
    turns = evidence.get("turns", [])
    model = found.attestation.get("agent", {}).get("model")
    stages = found.attestation["stages"]
    registered = evidence.get("preregistration") or {}
    commit = str(registered.get("commit", ""))[:12]
    return [
        (bool(commit), f"The run was registered in commit {commit} before round 1" if commit
         else "The run was not registered before round 1"),
        (str(plan.get("base_suite", "")).startswith("EMPTY"), "It started from 0 assertions"),
        (stages.get("port_only", {}).get("status") == "PASS",
         "The assertions use the ports only"),
        (found.attestation.get("agent", {}).get("witness_mode") == "port_miter_only",
         "Faults were shown to the model as port traces only"),
        (bool(turns) and all(t.get("model") == model for t in turns),
         f"All {len(turns)} answers are from the pinned model"),
        (bool(evidence.get("replay", {}).get("identical")),
         "A replay of the sealed files gave the same bytes"),
    ]  # fmt: skip


def _banner(found: Material) -> str:
    a = found.attestation
    passed = a["verdict"] == "PASS"
    mutation, agent = a["stages"]["mutation"], a.get("agent", {})
    checks = clean_room(found) if found.evidence else []
    clean = bool(checks) and all(ok for ok, _ in checks)
    badges = '<span class="badge badge-clean">Clean-room run</span>' if clean else ""
    if found.evidence and not clean:
        badges = '<span class="badge">Agent run, not clean-room</span>'
    tiles = []
    if "held_out" in mutation:
        held, tuned = mutation["held_out"], mutation["tuning"]
        title = _splits(mutation)["held_out"]
        best = _best(held)
        tiles += [
            (f"{title}, {best}", percent(_RATES[best](held)),
             f"{held['killed']} of {verdicts.denominator(held, best)}"
             + _low(held.get("lower_bounds", {}).get(best))),
            (f"{title}, raw", percent(_raw(held)),
             f"{held['killed']} of {held['total']}"),
            (f"Tuning, {best}", percent(_RATES[best](tuned)),
             f"raw {percent(_raw(tuned))}"),
        ]  # fmt: skip
    proven = len(a["stages"].get("soundness", {}).get("assertions", {}))
    if read := a.get("suite"):
        checked, written = read["assertions_checked"], read["assertions_written"]
        tiles.append(("Assertions checked", str(checked), f"of {written} in the suite"))
    else:
        tiles.append(("Assertions proven", str(proven), "for unbounded time") if passed
                     else ("Assertions", str(proven), "in the suite"))  # fmt: skip
    if found.bugs:
        bugs = found.bugs["bugs"]
        tiles.append(("Planted bugs found", f"{sum(b['detected'] for b in bugs)} of {len(bugs)}",
                      "by the sealed suite"))  # fmt: skip
    cells = "".join(f"<div><dt>{escape(n)}</dt><dd>{escape(v)}<small>{escape(s)}</small></dd></div>"
                    for n, v, s in tiles)  # fmt: skip
    facts = [("Design", _plain(found.registration) or a["top"])]
    commit = a["source"]["git_commit"] or ((found.evidence or {}).get("preregistration") or {}).get(
        "commit")  # fmt: skip
    if commit:
        facts.append(
            (
                "Commit of the inputs" if a["source"]["git_commit"] else "Registered in commit",
                commit,
            )
        )
    if found.x64:
        facts.append(("Attestation SHA-256, x64 Linux", found.x64[DIGEST]))
    if a is not found.x64:
        facts.append(("Attestation SHA-256, this run", a[DIGEST]))
    if agent:
        facts.append(("Pinned model", f"{agent['model']}, effort {agent['effort']}, no fallback"))
    facts.append(("Gate", f"lemma-gate {a['tools']['lemma-gate']}"))
    if a["failed_stages"]:
        facts.append(("Failed", ", ".join(a["failed_stages"])))
    listed = "".join(f"<div><dt>{escape(k)}</dt><dd>{escape(v)}</dd></div>" for k, v in facts)
    ticks = "".join(
        f'<li class="{"yes" if ok else "no"}"><span aria-hidden="true">{"✓" if ok else "✕"}</span>'
        f'<span class="hidden">{"Yes: " if ok else "No: "}</span>{escape(text)}</li>'
        for ok, text in checks
    )
    room = f'<ul class="checks">{ticks}</ul>' if ticks else ""
    word, tone = f'<span aria-hidden="true">{"✓" if passed else "✕"}</span> {a["verdict"]}', "fail"
    said = OLDER
    if passed:
        tone = "pass"
    if lvef.is_record(a):
        word, tone = lvef.label(a).replace("_", " "), TONE.get(a["disposition"], "open")
        said = a["disposition_basis"]["meaning"]
    return (
        f'<section id="verdict" class="{tone}"><p class="verdict">{word}</p>'
        f"<h1>{escape(a['top'])}</h1>{badges}<p>{escape(said)}</p>"
        f'<dl class="tiles">{cells}</dl><dl class="facts">{listed}</dl>{room}</section>'
    )


def _point(point: dict) -> str:
    """An open point, with a tag for its severity since LVEF 2.0."""
    text = f"{point['count']} {escape(point['text'])}"
    if severity := point.get("severity"):
        return f'<span class="severity {severity}">{severity}</span> {text}'
    return text


def _assessment(attestation: dict) -> str:
    """The dimensions, what the policy asks for, and the next steps. Only for records with LVEF."""
    if not lvef.is_record(attestation):
        return ""
    basis = attestation["disposition_basis"]
    points = "".join(f"<li>{_point(p)}</li>" for p in basis["open_points"])
    open_ = f"<p>A person has to accept or close these points:</p><ul>{points}</ul>" * bool(points)
    rows = [step.cells() for step in action_plan.steps(attestation)]
    plan = _table(action_plan.COLUMNS, rows) if rows else "<p>No step follows from this record.</p>"
    scope = attestation["dimensions"]["catalogue_scope"]["statement"]
    return (
        '<section id="assessment"><h2>Assessment dimensions</h2>'
        f"{_table(('Dimension', 'Value', 'Detail'), dimension_rows(attestation))}"
        f'<p class="hint">{BRACKETS[attestation["schema_version"]]} {escape(scope)}'
        f"</p><h2>Acceptance criteria</h2><p>{escape(policy_line(attestation))}</p>"
        f"{_table(('Criterion', 'Set by', 'Result', 'Measured'), criterion_rows(attestation))}"
        f'{open_}<h2 id="plan">{action_plan.TITLE}</h2>{plan}'
        f"<p>{escape(lvef.DECISION_SUPPORT)}</p></section>"
    )


def _plain(registration: dict | None) -> str:
    """The design of a registered run. An address is text here, so it needs no scheme."""
    return str((registration or {}).get("design", "")).replace("https://", "")


def _hunt(found: Material) -> str:
    if not found.bugs:
        return ""
    rows = [
        (b["title"], "found" if b["detected"] else "missed", b.get("assertion") or "none",
         b["cycle"] if b.get("cycle") is not None else "", len(b["failed_assertions"]))
        for b in found.bugs["bugs"]
    ]  # fmt: skip
    return (
        '<section id="bugs"><h2>Blind bug hunt</h2><p>The sealed suite ran, unchanged, on designs '
        "with one planted bug each. The waveforms below show each counterexample.</p>"
        + _table(("Defective design", "Result", "First failing assertion", "Cycle",
                  "Failing assertions"), rows) + "</section>"
    )  # fmt: skip


# ---------------------------------------------------------------- Scale and telemetry


def _scale(attestation: dict) -> str:
    """How large the design is, what was sampled and what the run took. Empty without them."""
    scale = attestation.get("design_scale")
    if not scale:
        return ""
    mutation = attestation["stages"]["mutation"]
    tiles = [
        ("Modules", f"{scale['module_count']:,}", f"{scale['instance_count']:,} instances"),
        ("Yosys cells", f"{scale['yosys_cell_count']:,}", "word-level, not gates"),
        ("Flip-flop bits", f"{scale['dff_count']:,}", f"and {scale['memory_bits']:,} memory bits"),
        ("Port bits", f"{scale['port_bits']:,}", "inputs and outputs"),
    ]
    if coi := mutation.get("coi"):
        tiles.append(
            ("Cone of influence", f"\N{MINUS SIGN}{coi['cell_reduction']:.1%} cells",
             f"{coi['mutants_in_cone']:,} of {coi['mutants_before']:,} mutants left")
        )  # fmt: skip
    if sample := mutation.get("sampling"):
        tiles.append(
            ("Mutants graded", f"{sample['sampled_size']:,}",
             f"stratified sample of {sample['population_size']:,}")
        )  # fmt: skip
    cost = attestation.get(TELEMETRY)
    if cost:
        median, high, most = cost["solver_p50_p95_max_s"]
        tiles += [
            ("Peak memory", f"{cost['peak_rss_mb']:,.0f} MB", "largest single tool process"),
            ("Solver job, p50 / p95", f"{median:g} / {high:g} s",
             f"longest {most:g} s, {cost['solver_jobs']:,} jobs"),
            ("Mutants per minute", f"{cost['mutants_per_minute']:g}",
             f"{cost['workers']} workers, {cost['wall_s'] / 60:.0f} min in total"
             + (f" on {cost['machines']} machines" if "machines" in cost else "")),
        ]  # fmt: skip
    cells = "".join(
        f"<div><dt>{escape(name)}</dt><dd>{escape(value)}<small>{escape(note)}</small></dd></div>"
        for name, value, note in tiles
    )
    host = (
        " Memory and times are from the host that wrote this attestation. They are in no digest."
        if cost
        else ""
    )
    return (
        '<section id="scale"><h2>Design scale and telemetry</h2>'
        f"<p>The size of the design after elaboration, without the assertions.{host}</p>"
        f'<dl class="tiles">{cells}</dl>{_intervals(mutation)}{_strict(mutation)}</section>'
    )


def _strict(mutation: dict) -> str:
    """The classes of which no mutant was left out. Empty without them."""
    rows = [(CLASS_NAMES[name][0], *counts) for name, *counts in strict_rows(mutation)]
    if not rows:
        return ""
    return (
        "<h3>Strict coverage</h3><p>Every mutant that was made for these classes was examined, and "
        "every one that can be graded was graded. None was sampled, so these rates have no "
        "interval.</p>"
        + _table(("Class", "Made", "Outside the cone", "Not gradable", "Graded", "Killed",
                  "Proven equivalent", "Gaps"), rows)
    )  # fmt: skip


def _intervals(mutation: dict) -> str:
    """The kill rates with their confidence intervals, one line for each."""
    rows = [
        (f"{title}, {name}", name, _RATES[name](part),
         shown[name], score["threshold"])
        for split, title in reversed(_splits(mutation).items())
        for score in [mutation.get(split, {})]
        for shown in [scaling.shown_intervals(score)] if shown
        for part in [sampled(score)]
        for name in verdicts.bases(score)
    ]  # fmt: skip
    if not rows:
        return ""
    left, plot, wide, high = 210, 480, 900, 34
    floor = len(rows) * high + 8

    def x(rate: float) -> float:
        return left + rate * plot

    parts = [
        f'<path class="c-grid" d="M{x(k / 4):g} 4V{floor}"/>'
        f'<text class="c-label" x="{x(k / 4):g}" y="{floor + 18}">{k * 25}%</text>'
        for k in range(5)
    ]
    basis = mutation["threshold_basis"]
    for number, (label, name, rate, ci, threshold) in enumerate(rows):
        y, (low, top) = number * high + 22, ci
        colour = _COLOUR[name]
        if name == basis:
            parts.append(f'<path class="c-limit" d="M{x(threshold):g} {y - 13}V{y + 13}"/>')
        parts.append(
            f'<text x="0" y="{y + 4}">{escape(label)}</text>'
            f'<path class="c-line {colour}" d="M{x(low):g} {y}H{x(top):g}M{x(low):g} {y - 6}v12'
            f'M{x(top):g} {y - 6}v12"/><circle class="c-dot {colour}" cx="{x(rate):g}" cy="{y}" '
            f'r="6"/><text class="c-end" x="{left + plot + 24}" y="{y + 4}">{percent(rate)} '
            f"[{percent(low)}, {percent(top)}]</text>"
        )
    strict = mutation.get("strict_coverage")
    kind = "exact" if "population" in mutation else "Wilson"
    what = "The operator mutants are a sample." if strict else "The mutants are a sample."
    rule = "the measured rate"
    if mutation.get("strict_ci_gate"):
        rule += " and with the lower end of the interval"
        if "population" in mutation:
            rule = "the measured rate and with the exact lower bound for all faults, which is " + (
                " and ".join(f"{percent(mutation[s]['lower_bounds'][basis]['low'])} "
                             f"({title.lower()})" for s, title in _splits(mutation).items())
            )  # fmt: skip
    return (
        f"<h3>Kill rates with {kind} 95% intervals</h3><p>{what} The line shows "
        "where the rate of all gradable mutants plausibly lies. The dashed mark is the threshold, "
        f"which is compared with {rule}.</p>"
        f'<div class="chart"><svg id="intervals" role="img" width="{wide}" height="{floor + 26}" '
        f'viewBox="0 0 {wide} {floor + 26}" aria-label="Kill rates with confidence intervals">'
        f"{''.join(parts)}</svg></div>"
    )


# ------------------------------------------------------------ The assertions that pass


def _assurance(attestation: dict) -> str:
    """The audit of the passing assertions, and how the suite was read."""
    record = panel.record_of(attestation)
    parts = [_assurance_record(record)] if record else []
    parts += _traceability(attestation)
    if stage0 := attestation.get("stage0"):
        parts.append(_stage0(attestation, stage0))
    if read := attestation.get("suite"):
        parts.append(_suite(read))
    return "\n".join(parts)


def _assurance_record(record: dict) -> str:
    tiles = "".join(
        f'<div class="{"flag" if t.bad else ""}"><dt>{escape(t.label)}</dt>'
        f"<dd>{escape(t.value)}<small>{escape(t.detail)}</small></dd></div>"
        for t in panel.tiles(record)
    )
    parts = [
        '<section id="assurance"><h2>The assertions that pass</h2>'
        "<p>A kill rate says what the suite misses. This says which of its assertions are worth "
        "their place. Each answer comes from a solver, not from a reading of the text.</p>"
        f'<dl class="tiles">{tiles}</dl>'
    ]
    for kind, title, meaning, rows in panel.grouped(record):
        count = panel.counted(rows, "finding")
        table = _table(
            ("Name", "Location", "What was seen"), [(f["name"], panel.place(f), f["text"])
                                                    for f in rows], code=True
        )  # fmt: skip
        parts.append(
            f'<details class="finding" id="found-{kind}"{" open" * (len(rows) <= 12)}>'
            f"<summary><strong>{escape(title)}</strong> {count}</summary>"
            f"<p>{escape(meaning)}</p>{table}</details>"
        )
    if stronger := [d for d in record["clauses"]["dead"] if d["stronger"]]:
        rows = [(d["assertion"], d["stronger"], ", ".join(d["would_catch"]) or "none")
                for d in stronger]  # fmt: skip
        count = panel.counted(stronger, "stronger property", "stronger properties")
        parts.append(
            f"<details><summary>{count}, each proven for the design as it is</summary>"
            f"{_table(('Assertion', 'Stronger property', 'Survivors that it would catch'), rows)}"
            "</details>"
        )
    rows = [(r["name"], r["trigger"], panel.kills_of(r), r["clauses_checked"], r["clauses_dead"],
             "library cell" if r.get("library") else "") for r in record["assertions"]]  # fmt: skip
    parts.append(
        f"<details><summary>All {len(rows)} assertions, with their kills</summary>"
        f"{_table(('Assertion', 'Trigger', 'Kills', 'Clauses checked', 'Dead', 'Note'), rows)}"
        "</details>"
    )
    if record["assumptions"]:
        rows = [(a["name"], panel.place(a), panel.resting_on(a)) for a in record["assumptions"]]
        table = _table(("Assumption", "Location", "Assertions that fail without it"), rows)
        count = panel.counted(rows, "assumption")
        parts.append(
            f"<details><summary>{count}, and what rests on each</summary>{table}</details>"
        )
    limits = "".join(f"<li>{escape(line)}</li>" for line in record["limits"])
    return "".join([*parts, f'<ul class="hint">{limits}</ul></section>'])


def _suite(read: dict) -> str:
    checked, written = read["assertions_checked"], read["assertions_written"]
    text = (f"{checked} of {written} assertions were checked, with {read['assumptions']} "
            f"assumptions and {read['covers']} covers.")  # fmt: skip
    if inline := read.get("inline"):
        inner = sum(inline["assertions"].values())
        text += f" {inner} of them stand in the RTL files."
        if left := inline["not_in_this_configuration"]:
            text += (f" {len(left)} more are in generate blocks that these parameters leave out, "
                     "so they are not in the design and not counted.")  # fmt: skip
    aside = ""
    if read["set_aside"]:
        rows = [(a["name"], panel.place(a), a["reason"]) for a in read["set_aside"]]
        aside = "<p>These were taken out by name, and are not counted as checked:</p>" + _table(
            ("Statement", "Location", "Reason"), rows
        )
    head = '<section id="suite"><h2>The suite as it was read</h2>'
    return f"{head}<p>{escape(text)}</p>{aside}</section>"


def _traceability(attestation: dict) -> list[str]:
    """The matrix of the requirements, and the assertions that may repeat the RTL."""
    parts = []
    if found := attestation.get("requirement_traceability"):
        seen = found["coverage"]
        said = f"{seen['proven']} of {seen['of']} requirements are proven."
        if not found["declared"]:
            said += " lemma.yaml lists none, so one without an assertion cannot be seen here."
        head = ("Requirement", "Status", "Text", "Assertions", "Because")
        parts.append(
            f'<section id="requirements"><h2>Requirements</h2><p>{escape(said)}</p>'
            f"{_table(head, requirement_rows(attestation))}</section>"
        )
    if found := attestation.get("copy_check"):
        rows = copy_rows(attestation)
        shown = _table(("Assertion", "At", "Status", "In the design too"), rows) if rows else ""
        parts.append(
            '<section id="copies"><h2>Assertions that may repeat the RTL</h2>'
            f"<p>{escape(copy_summary(found))}</p>{shown}</section>"
        )
    return parts


def _stage0(attestation: dict, found: dict) -> str:
    """What the design is after elaboration, and what follows from it."""
    head = '<section id="stage0"><h2>Stage 0: the design after elaboration</h2>'
    if "ports" not in found:
        return (
            f"{head}<p>slang did not elaborate the design: {escape(found['reason'])}</p></section>"
        )
    text = (
        f"{len(found['ports'])} ports and {len(found['parameters'])} parameters, read from slang."
    )
    rows = _table(("Rule", "Subject", "Decision", "From"), stage0_rows(attestation))
    return f"{head}<p>{escape(text)}</p>{rows}</section>"


def _limits(found: Material) -> str:
    stages = [(name.replace("_", " "), stage["status"], "; ".join(stage.get("reasons", [])))
              for name, stage in found.attestation["stages"].items()]  # fmt: skip
    model, meaning = semantics(found.attestation)
    said = f"<li>Semantic model <code>{escape(model)}</code>. {escape(meaning)}</li>" * bool(model)
    lines = said + "".join(
        f"<li>{escape(line)}</li>" for line in [*found.notes, *found.attestation["limits"]]
    )
    tools = "".join(
        f"<li>{escape(k)}: {escape(v)}</li>" for k, v in found.attestation["tools"].items()
    )
    return (
        f'<section id="limits"><h2>What this does not show</h2><ul>{lines}</ul>'
        f"<h2>Checks and tools</h2>{_table(('Stage', 'Result', 'Reasons'), stages)}"
        f"<details><summary>Tool versions</summary><ul>{tools}</ul></details></section>"
    )


# ------------------------------------------------------------------------------ Page


def render(found: Material) -> str:
    here = Path(__file__)
    style = here.with_name("html_report.css").read_text(encoding="utf-8")
    script = here.with_name("html_report.js").read_text(encoding="utf-8")
    a = found.attestation
    title = f"{a['top']}: {a.get('disposition', a['verdict'])}"
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src \
'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0C1017">
<meta name="generator" content="lemma-gate {__version__}">
<title>{escape(title)}, lemma-gate report</title>
<style>
{style}{PANEL_STYLE if panel.record_of(found.attestation) else ""}</style>
</head>
<body>
<header><span class="brand">Lemma Silicon <small>lemma-gate report</small></span>
<button type="button" id="theme" class="needs-js">Theme</button></header>
<main>
{_banner(found)}
{_assessment(found.attestation)}
{_scale(found.attestation)}
{_hunt(found)}
{_viewer(found)}
{_assurance(found.attestation)}
{_convergence(found)}
{_matrix(found.attestation)}
{_limits(found)}
{action_plan.walkthrough(found.attestation)}
</main>
<div id="tip" role="status" hidden></div>
<script>
{script}</script>
</body>
</html>
"""
    return guard(page, "the HTML report")


def write(attestation: Path, out: Path) -> None:
    text = render(collect(attestation))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")


def _table(header: tuple, rows: list[tuple], code: bool = False) -> str:
    """With ``code``, what stands between backticks is shown as code."""
    head = "".join(f'<th scope="col">{escape(h)}</th>' for h in header)
    body = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in row) + "</tr>" for row in rows)
    if code:
        body = re.sub(r"`([^`<]+)`", r"<code>\1</code>", body)
    return (f'<div class="table"><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")  # fmt: skip


def _raw(score: dict) -> float:
    """From the counts, because the rates in the files are rounded already."""
    return score["killed"] / score["total"] if score["total"] else 0.0


def _effective(score: dict) -> float:
    left = score["total"] - score["proven_equivalent"]
    return score["killed"] / left if left else 0.0


def _certified(score: dict) -> float:
    left = verdicts.denominator(score, "certified")
    return score["killed"] / left if left else 0.0


_RATES = {"certified": _certified, "effective": _effective, "raw": _raw}
# The style sheet is in every page, also in those of earlier records, so it stays as it was.
_COLOUR = {"certified": "c-effective", "effective": "c-effective", "raw": "c-raw"}


def _best(score: dict) -> str:
    """The kill rate that says the most in this record."""
    return verdicts.bases(score)[0]


def _low(bound: dict | None) -> str:
    if not bound or bound["method"] == scaling.NO_ERROR:
        return ""
    return f", at least {percent(bound['low'])} of all"


def percent(value: float) -> str:
    return f"{value:.1%}"


def escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _json(value: object) -> str:
    """JSON that cannot end the script element that it is in."""
    return json.dumps(value, separators=(",", ":")).replace("<", "\\u003c")
