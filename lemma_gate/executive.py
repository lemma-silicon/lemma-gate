"""``lemma-gate report --executive``: two printed pages about one attestation.

Page 1 is for the person who decides: the disposition and the dimensions of LVEF, both kill
rates with their intervals, the security and timing classes, the size of the design, what the run
took, and the digest. An attestation from before LVEF 1.0 has a verdict and no disposition.
Page 2 is the Engineering Action Plan: what to do, who does it, and what shows that it is done.
A fault that nothing notices stands there with its risk, the cycle in which it shows, and a small
waveform. The worst class comes first.

It says no more than the attestation. A fault that the solver could not decide is marked as such.
Each rate has its interval, except one that mixes a sample with classes that were graded in full.
The waveforms come from witnesses.json beside the attestation, see html_report.py, which reads it.

Each page fits A4 and US Letter, with the fonts of macOS, Windows and Linux. What does not fit is
counted, and REPORT.md has it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, action_plan, lvef, panel, report, scaling, verdicts
from .action_plan import NOTED, RANK, RISK, Step
from .classes import ACCESS_GUARD, LOCK_BYPASS, OPERATOR, RESET_LEAK, SECURITY, TEMPORAL
from .config import OVER_CONSTRAINT
from .html_report import CLASS_NAMES, OLDER, TONE, Material, Trace, collect, escape, percent
from .report import DIGEST, TELEMETRY, cross_host_digest, unfinished
from .salt import guard

MOST = 4  # places with an open fault on page 2
MOST_STEPS = 3  # other steps on page 2
MOST_ROWS = 6  # of both kinds together
MOST_NAMES = 3  # of a finding about the assertions that pass
PANEL_STYLE = """\
.pass-side { display: flex; flex-wrap: wrap; gap: 0 26px; }
.pass-side div { display: flex; gap: 7px; align-items: baseline; }
.pass-side dt { font-size: 10px; color: var(--label); }
.pass-side dd { font: 700 13px/1.4 var(--head); }
.pass-side .flag dd { color: var(--amber); }
.found { list-style: none; margin: 2px 0 0; padding: 0; font-size: 10px; line-height: 1.36; }
.found li { padding: 1px 0; color: var(--text-2); }
.found b { color: var(--text); }
"""
# The names of the dimensions under the heading "Assessment dimensions".
SHORT = {
    "Assessment completeness": "Completeness", "Classification certainty": "Certainty",
    "Reproducibility status": "Reproducibility", "Assessment mode": "Mode",
}  # fmt: skip
CYCLES, SIGNALS = 6, 2  # of a small waveform: its last cycles, and the inputs beside the outputs
SPLIT = {"tuning": "tuning", "held_out": "held-out"}


@dataclass
class Action:
    """One place in the RTL where a fault goes unnoticed, with all faults at that place."""

    fault_class: str
    rows: list[dict] = field(default_factory=list)
    trace: Trace | None = None

    @property
    def real(self) -> bool:
        return any(verdicts.real(row) for row in self.rows)

    @property
    def unfinished(self) -> bool:
        """No fault here is a survivor for certain: the solver stopped on each of them."""
        return self.real and all(unfinished(row) for row in self.rows if verdicts.real(row))


# ----------------------------------------------------------------------- Page 2: ranking


def actions(found: Material) -> list[Action]:
    """The open faults by place: security, then timing, then the rest. Proven ones come before
    undecided ones, and those that show while an output is valid before those that do not."""
    mutation = found.attestation["stages"]["mutation"]
    traces = {t.id: t for t in found.traces if t.group.startswith("Survivors")}
    places: dict[tuple, Action] = {}
    for split in ("held_out", "tuning"):
        for row in mutation.get(split, {}).get("mutants", []):
            if row["class"] not in verdicts.OPEN:
                continue
            kind = row.get("fault_class", OPERATOR)
            action = places.setdefault((kind, row["file"], row["line"]), Action(kind))
            action.rows.append(row)
            action.trace = action.trace or traces.get(row["id"])
    for action in places.values():
        # The fault that is shown first is one with a trace, if there is one.
        shown = action.trace.id if action.trace else ""
        action.rows.sort(key=lambda r: (r["id"] != shown, not verdicts.real(r)))
    return sorted(
        places.values(),
        key=lambda a: (RANK.index(a.fault_class), not a.real, _quiet(a.trace), -len(a.rows),
                       a.rows[0]["file"], a.rows[0]["line"]),
    )  # fmt: skip


def _valid_of(trace: Trace, name: str) -> str:
    """The valid signal of the transfer that an output belongs to, or "".

    ``x.d_valid`` for ``x.d_error`` and ``x.d_user.intg``, and ``rsp_valid_o`` for ``rsp_data_o``.
    """
    fields, wanted = name.split("."), []
    for k in range(len(fields) - 1, 0, -1):
        base, stem = ".".join(fields[:k]), fields[k].split("_")[0]
        wanted += [f"{base}.{stem}_valid", f"{base}.valid"]
    if len(fields) == 1:
        words = name.split("_")
        for k in range(len(words) - 1, 0, -1):
            wanted += [f"{'_'.join(words[:k])}_valid{end}" for end in ("", "_o")]
    return next((w for w in wanted if w in trace.golden and w != name), "")


def _quiet(trace: Trace | None) -> bool:
    """True if every output that differs belongs to a transfer that is not valid."""
    if trace is None:
        return False
    for name in trace.mutant:
        valid = _valid_of(trace, name)
        if not valid or trace.golden[valid][trace.at] != "0" or valid in trace.mutant:
            return False
    return True


def _where(action: Action, clock: str, steps: bool = False) -> str:
    trace = action.trace
    if trace is None:
        if action.real:
            return "The proof of equivalence fails. This attestation has no trace beside it."
        return ("The solver did not decide in time whether this fault can be seen at an output. "
                "It counts as a gap.")  # fmt: skip
    name = _loudest(trace)
    more = len(trace.mutant) - 1
    also = f" and {more} more output{'s' * (more > 1)}" if more else ""
    when = f"step {trace.differs}" if steps else f"cycle {trace.differs} of {escape(clock)}"
    wrong, right = trace.mutant[name][trace.at], trace.golden[name][trace.at]
    return (f"First seen in {when}: {_code(name)} is {_code(wrong)} and should be {_code(right)}"
            f"{also}.")  # fmt: skip


def _loudest(trace: Trace) -> str:
    """The output to name: one that differs in the last cycle, a one-bit one before a bus."""
    bad = [n for n, v in trace.mutant.items() if v[trace.at] != trace.golden[n][trace.at]]
    return min(bad or trace.mutant, key=lambda n: (len(trace.golden[n][trace.at]) > 1, len(n), n))


def _fix(action: Action, clocks: tuple[str, ...]) -> str:
    """What to write. A property is only spelled out if the trace is enough to suggest it."""
    trace = action.trace
    if trace is None:
        if action.real:
            return "Write a property on the outputs that depend on this line, then grade again."
        if any("equivalence" in row for row in action.rows):
            return f"{action_plan.MORE_EFFORT} before anybody works on it."
        return "Raise mutation.equivalence_timeout before anybody works on it."
    name = _loudest(trace)
    should = trace.golden[name][trace.at]
    valid = _valid_of(trace, name) if _quiet(trace) else ""
    if valid and set(should) == {"0"}:
        return (
            f"{_field(valid)} is low here, so this may not matter. If the value must be 0 then, "
            f"assert {_code(f'!{valid} |-> {name} == 0')}. If not, record it as accepted."
        )
    if valid:
        return (
            f"{_field(valid)} is low here, so this may not matter. Decide if {_field(name)} has a "
            "meaning then, and assert it or record it as accepted."
        )
    cause = [n for n in _moving(trace, clocks) if trace.at
             and trace.inputs[n][trace.at] != trace.inputs[n][trace.at - 1]]  # fmt: skip
    after = f", when {_code(cause[0])} changes" if cause else ""
    if action.fault_class == TEMPORAL:
        return (f"Assert the exact cycle of {_code(name)}{after}: use {_code('|->')} or "
                f"{_code('|=>')} with a fixed delay, not a range.")  # fmt: skip
    if action.fault_class == RESET_LEAK:
        return (f"Assert the value of {_code(name)} in the first cycle after reset, before any "
                f"write: {_code(should)} in this trace.")  # fmt: skip
    if action.fault_class in SECURITY:
        return (f"Assert that the check decides {_code(name)}{after}, and cover the refused "
                f"access: {_code(should)} is right in this trace.")  # fmt: skip
    return (f"Assert the value of {_code(name)}{after}, not only that it is stable or known: "
            f"{_code(should)} is right in this trace.")  # fmt: skip


# ---------------------------------------------------------------- Page 2: the small waveform

CYCLE, ROW, TALL, HEAD, NAMES = 38, 16, 9, 13, 132


def _moving(trace: Trace, clocks: tuple[str, ...] = ()) -> list[str]:
    """The inputs that change in the last cycles, controls first."""
    last = {n: v[-CYCLES:] for n, v in trace.inputs.items() if n not in clocks}
    moving = [n for n, v in last.items() if len(set(v)) > 1]
    control = re.compile(r"(valid|ready|req|gnt|ack|we|en|wr|rd|rst|reset)(_n?i)?$")
    return sorted(moving, key=lambda n: (not control.search(n), len(last[n][-1]), len(n), n))


def small_waveform(trace: Trace, clock: str, clocks: tuple[str, ...] = ()) -> str:
    """The last cycles before the difference: clock, two inputs, and the output in both circuits.

    With several ``clocks`` these are steps, and each clock is drawn in place of an input.
    """
    name = _loudest(trace)
    count = min(CYCLES, trace.length)
    first = trace.first + trace.length - count
    valid = _valid_of(trace, name)
    rows = [(n, "clock-level", trace.inputs[n][-count:]) for n in clocks if n in trace.inputs]
    others = max(1, SIGNALS + 1 - len(rows)) if rows else SIGNALS
    rows = rows or [(clock, "clock", ["0"] * count)]
    rows += [
        (n, "input", trace.inputs[n][-count:])
        for n in _moving(trace, clocks)[: others - bool(valid)]
    ]
    if valid:
        rows.append((valid, "input", trace.golden[valid][-count:]))
    good, bad = trace.golden[name][-count:], trace.mutant[name][-count:]
    rows += [(f"{name}, design", "good", good), (f"{name}, faulty", "bad", bad)]
    wide, high = NAMES + CYCLES * CYCLE, HEAD + len(rows) * ROW + 2
    parts = [f'<rect class="s-hit" x="{NAMES + k * CYCLE}" y="0" width="{CYCLE}" height="{high}"/>'
             for k in range(count) if good[k] != bad[k]]  # fmt: skip
    for k in range(count):
        parts.append(f'<text class="s-cycle" x="{NAMES + (k + 0.5) * CYCLE:g}" y="9">{first + k}'
                     "</text>")  # fmt: skip
    for number, (label, kind, values) in enumerate(rows):
        top = HEAD + number * ROW + (ROW - TALL) // 2
        parts.append(f'<text class="s-name" x="0" y="{top + 8}">{escape(_label(label))}</text>')
        parts.append(_line(values, kind, top))
    return (
        f'<svg class="wave" role="img" viewBox="0 0 {wide} {high}" width="{wide}" height="{high}" '
        f'aria-label="{escape(f"{name} in the design and in the faulty version")}">'
        f"{''.join(parts)}</svg>"
    )


def _label(name: str) -> str:
    """The end of a name says more than its start. The full names stand in the text."""
    most = 24
    return name if len(name) <= most else "\N{HORIZONTAL ELLIPSIS}" + name[1 - most :]


def _line(values: list[str], kind: str, top: int) -> str:
    def x(k: float) -> str:
        return f"{NAMES + k * CYCLE:g}"

    low = top + TALL
    if kind == "clock":
        path = "".join(f"M{x(k)} {low}V{top}H{x(k + 0.5)}V{low}H{x(k + 1)}"
                       for k in range(len(values)))  # fmt: skip
        return f'<path class="s-line s-clock" d="{path}"/>'
    if set(values) <= {"0", "1"}:
        path = f"M{x(0)} {low if values[0] == '0' else top}"
        for k, value in enumerate(values):
            path += f"V{low if value == '0' else top}H{x(k + 1)}"
        return f'<path class="s-line s-{kind}" d="{path}"/>'
    parts, start = [], 0
    for k in range(1, len(values) + 1):
        if k < len(values) and values[k] == values[start]:
            continue
        room = max(1, ((k - start) * CYCLE - 8) // 5)
        text = values[start] if len(values[start]) <= room else (
            values[start][: room - 1] + "\N{HORIZONTAL ELLIPSIS}")  # fmt: skip
        parts.append(
            f'<rect class="s-line s-bus s-{kind}" x="{NAMES + start * CYCLE + 1}" y="{top}" '
            f'width="{(k - start) * CYCLE - 2}" height="{TALL}" rx="2"/>'
            f'<text class="s-value" x="{x((start + k) / 2)}" y="{top + 7.5}">{escape(text)}</text>'
        )
        start = k
    return "".join(parts)


# --------------------------------------------------------------------------------- Page 1


def _headline(attestation: dict, open_: list[Action]) -> str:
    mutation = attestation["stages"]["mutation"]
    if "held_out" not in mutation:
        return "The faults were not graded, because an earlier check did not pass."
    scores = [mutation[s] for s in ("tuning", "held_out")]
    killed = sum(s["killed"] for s in scores)
    best = verdicts.bases(scores[1])[0]
    left = sum(verdicts.denominator(s, best) for s in scores)
    text = f"The assertions notice {killed} of the {left} faults that count."
    if not open_:
        also = "" if attestation["verdict"] == "PASS" else " The gate still fails, because:"
        return f"{text}{_aside(scores)} None is open.{also}"
    places = f"{len(open_)} place{'s' * (len(open_) != 1)}"
    aside = sum(s.get("assumption_masked", 0) + s.get("protocol_equivalent", 0) for s in scores)
    other = left - killed - aside
    rest = "The other one is" if other == 1 else f"The other {other} are"
    text += f" {rest} at {places} in the RTL, see page 2."
    if stopped := sum(unfinished(row) for action in open_ for row in action.rows):
        which = "it" if other == 1 else f"{stopped} of them"
        text += f" On {which} the solver did not finish, so an assertion may still fail."
    return text + _aside(scores)


def _aside(scores: list[dict]) -> str:
    """The faults that count and that no property can catch as things are."""
    masked = sum(s.get("assumption_masked", 0) for s in scores)
    excused = sum(s.get("protocol_equivalent", 0) for s in scores)
    text = f" An assume property hides {masked} of them." if masked else ""
    return text + (f" A declared output qualifier excuses {excused} of them." if excused else "")


def _rates(mutation: dict) -> str:
    """Raw and effective side by side, for each split and each way in which it was graded."""
    rows = []
    for split, title in (("held_out", "Held-out faults"), ("tuning", "Tuning faults")):
        score = mutation.get(split)
        if not score or not score["total"]:
            continue
        # A rate over a sample and over classes that were graded in full is no estimate of anything.
        mixed = _is_sample(mutation) and "sampled" in score
        parts = [(title, "", score, "both parts" if mixed else "")]
        if "sampled" in score:
            how = "a sample" if mixed else "all graded"
            full = "not sampled" if mixed else ""
            parts += [
                ("Operator faults", how, score["sampled"], ""),
                ("Strict classes", "all graded", score["exhaustive"], full),
            ]
        known = scaling.shown_intervals(score) if "population" in mutation else None
        if known == {}:  # a census, and since LVEF 2.0 it has no interval
            parts = [(*rest, without or "all graded") for *rest, without in parts]
        for number, (name, note, part, without) in enumerate(parts):
            if not part["total"]:
                continue
            label = f"<small>{note}</small>" if note else ""
            cells = "".join(_rate_cell(part, b, without, known) for b in ("raw", _best(mutation)))
            rows.append(f'<tr class="{"part" if number else "whole"}"><th scope="row">{name}'
                        f"{label}</th>{cells}</tr>")  # fmt: skip
    basis = mutation["threshold_basis"]
    limit = mutation["held_out"]["threshold"]
    rule = f"The gate asks for {percent(limit)} ({basis})"
    strict = mutation.get("strict_ci_gate") and _is_sample(mutation)
    rule += ", also of the lower end of the interval." if strict else "."
    if strict and (low := mutation["held_out"].get("lower_bounds")):
        found = low[basis]
        rule = (f"The gate asks for {percent(limit)} ({basis}), also of the exact lower bound for "
                f"all {found['population']} faults, which is {percent(found['low'])}.")  # fmt: skip
    exact = "population" in mutation
    brackets = f"Brackets: {'exact 95 %' if exact else '95 % Wilson'} interval of a sample."
    if not _is_sample(mutation) and exact:
        brackets = "Every fault was graded, so the rates are counts and have no interval."
    elif not _is_sample(mutation):
        brackets = (
            "Every fault was graded, none was left to a sample. Brackets: 95 % Wilson interval for "
            "faults like them."
        )
    return (
        '<table class="rates"><thead><tr><th></th>'
        '<th scope="col">Raw kill rate<small>all graded faults</small></th>'
        f'<th scope="col">{_best(mutation).capitalize()} kill rate<small>without faults that are '
        f"proven to change nothing</small></th></tr></thead><tbody>{''.join(rows)}</tbody></table>"
        f'<p class="note">{brackets} {rule}</p>'
    )


def _rate_cell(
    score: dict, basis: str, without: str, known: dict[str, tuple[float, float]] | None
) -> str:
    """One rate with its interval, or with the words ``without`` in place of an interval."""
    total = verdicts.denominator(score, basis)
    if not total:
        return "<td>none</td>"
    value = score["killed"] / total
    interval = without
    bar = f'<i style="width:{value:.2%}"></i>'
    if not without:
        low, high = known[basis] if known else scaling.wilson(score["killed"], total)
        interval = f"[{percent(low)}, {percent(high)}]"
        bar += f'<b style="left:{low:.2%};width:{high - low:.2%}"></b>'
    return (f'<td><strong>{percent(value)}</strong> <span class="ci">{interval}</span>'
            f'<span class="count">{score["killed"]} of {total}</span>'
            f'<span class="bar" aria-hidden="true">{bar}</span></td>')  # fmt: skip


def _best(mutation: dict) -> str:
    return verdicts.bases(mutation["held_out"])[0]


def _is_sample(mutation: dict) -> bool:
    if "population" in mutation:
        return not mutation["population"]["census"]
    if sampling := mutation.get("sampling"):
        return sampling["examined"] < sampling["population_size"]
    return mutation["drawn"] < mutation["generated"]


def _audit(mutation: dict) -> str:
    """One row for each security and timing class."""
    strict = {row[0]: row for row in report.strict_rows(mutation)}
    made = mutation.get("fault_classes", [OPERATOR])
    rows = []
    for name in (LOCK_BYPASS, ACCESS_GUARD, RESET_LEAK, TEMPORAL):
        label, meaning = CLASS_NAMES[name]
        head = f'<th scope="row">{label}<small>{escape(meaning)}</small></th>'
        both = [mutation[split].get("by_fault_class", {}).get(name) for split in SPLIT]
        scores = [score for score in both if score]
        if name not in made:
            rows.append(f'<tr>{head}<td colspan="6" class="none">not tried in this run</td></tr>')
            continue
        graded, killed = (sum(s[k] for s in scores) for k in ("total", "killed"))
        equal = graded - sum(verdicts.denominator(s, verdicts.bases(s)[0]) for s in scores)
        gaps = graded - killed - equal
        cover = "a sample" if _is_sample(mutation) else "all made"
        generated: object = "\N{EN DASH}"
        if name in strict:
            generated = strict[name][1]
            cover = "all made" if generated else "none to make"
        rows.append(
            f"<tr>{head}<td>{generated}</td><td>{graded}</td><td>{killed}</td><td>{equal}</td>"
            f'<td class="{"gap" if gaps else "good"}">{gaps}</td><td>{cover}</td></tr>'
        )
    every = set(strict) >= {LOCK_BYPASS, ACCESS_GUARD, RESET_LEAK, TEMPORAL} & set(made)
    note = (
        "All made: every fault that can be graded was graded. They are examples of a weakness, "
        "not a full test for it."
        if every and strict
        else "The faults are examples of each weakness, not a full test for it. Use "
        "--strict-coverage to grade all of them."
    )
    return (
        '<table class="audit"><thead><tr><th scope="col">Weakness</th><th scope="col">Made</th>'
        '<th scope="col">Graded</th><th scope="col">Noticed</th><th scope="col">No effect'
        '</th><th scope="col">Open</th><th scope="col">Coverage</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table><p class="note">{note}</p>'
    )


def _pass_side(attestation: dict) -> str:
    """The audit of the assertions that pass: three numbers, and one line for each kind."""
    record = panel.record_of(attestation)
    if record is None:
        return ""
    tiles = "".join(
        f'<div class="{"flag" if t.bad else ""}"><dt>{escape(t.label)}</dt>'
        f"<dd>{escape(t.value)}</dd></div>" for t in panel.tiles(record)
    )  # fmt: skip
    lines = []
    for kind, title, meaning, rows in panel.grouped(record):
        words = panel.named(rows, MOST_NAMES)
        if kind == OVER_CONSTRAINT:
            words = "; ".join(f"{f['name']}: {f['text']}" for f in rows[:2])
        lines.append(
            f"<li><b>{escape(title)}</b> {_code(words)} {escape(meaning)}</li>"
            if kind != OVER_CONSTRAINT
            else f"<li><b>{escape(title)}</b> {escape(_clip(words, 150))}</li>"
        )
    if aside := panel.set_aside(attestation):
        lines.append(
            f"<li><b>Not checked</b> {_code(panel.named(aside, MOST_NAMES))} Outside what the "
            "open-source engine reads, and taken out by name.</li>"
        )
    found = f'<ul class="found">{"".join(lines)}</ul>' if lines else ""
    return f'<h2>The assertions that pass</h2><dl class="pass-side">{tiles}</dl>{found}'


def _cost(attestation: dict) -> str:
    """The size of the design and what the run took, in one line."""
    scale, cost = attestation.get("design_scale"), attestation.get(TELEMETRY)
    mutation = attestation["stages"]["mutation"]
    parts = []
    if scale:
        parts += [f"{scale['yosys_cell_count']:,} word-level cells",
                  f"{scale['dff_count']:,} flip-flop bits"]  # fmt: skip
    if "held_out" in mutation:
        parts.append(f"{sum(mutation[s]['total'] for s in SPLIT):,} faults graded")
    if cost:
        minutes = cost["wall_s"] / 60
        took = f"{minutes:,.0f} min" if minutes >= 1 else f"{cost['wall_s']:g} s"
        parts.append(f"{took} and {cost['peak_rss_mb']:,.0f} MB with {cost['workers']} "
                     f"worker{'s' * (cost['workers'] != 1)}")  # fmt: skip
    return ", ".join(parts)


def _reasons(attestation: dict) -> list[str]:
    stages = attestation["stages"]
    found = []
    for name in attestation["failed_stages"]:
        reasons = stages.get(name, {}).get("reasons") or stages.get(name, {}).get("problems") or []
        found += [str(r) for r in reasons] or [f"the check {name.replace('_', ' ')} failed"]
    return found


# ------------------------------------------------------------------------------ The page


def _page_one(found: Material, open_: list[Action]) -> str:
    a = found.attestation
    mutation = a["stages"]["mutation"]
    record = lvef.is_record(a)
    word = lvef.label(a) if record else a["verdict"]
    tone = "pass" if a["verdict"] == "PASS" else "fail"
    if record:
        tone = TONE.get(a["disposition"], "open")
    reasons = _not_met(a) if record else _reasons(a)
    why = "".join(f"<li>{escape(_clip(r, 200))}</li>" for r in reasons[:3])
    if len(reasons) > 3:
        why += f"<li>and {len(reasons) - 3} more, see REPORT.md</li>"
    graded = "held_out" in mutation
    commit = a["source"].get("git_commit")
    if commit and a["source"].get("git_dirty"):
        commit += " (not every input is in it)"
    words = [("Design and run", _cost(a))] if _cost(a) else []
    if record:
        words.append(("Acceptance policy", _clip(report.policy_line(a), 110)))
    facts = [
        ("Attestation SHA-256", a[DIGEST]),
        ("The same on any host", cross_host_digest(a)),
        ("Commit of the inputs", commit or "not recorded"),
    ]
    listed = "".join(
        f"<div><dt>{escape(name)}</dt><dd{style}>{escape(value)}</dd></div>"
        for style, pairs in ((' class="words"', words), ("", facts))
        for name, value in pairs
    )
    sealed = "secret salt" if mutation.get("salted") else "public split, no salt"
    body = (
        f"<h2>Kill rates</h2>{_rates(mutation)}<h2>Security and timing audit</h2>{_audit(mutation)}"
        if graded
        else ""
    )
    return f"""<section class="sheet" id="verdict">
{_top(found, 1)}
<div class="verdict {tone}"><p class="word{" long" * record}">{word.replace("_", " ")}</p>
<div><h1>{escape(a["top"])}</h1><p>{escape(_headline(a, open_))}</p></div></div>
{f'<ul class="why">{why}</ul>' if why else ""}
{_dimensions(a)}{body}{_pass_side(a)}
<dl class="facts">{listed}</dl>
<p class="note">{f"Split: {sealed}. " * graded}Time and memory are in no digest. The \
digest shows that the content is unchanged; it is not a signature. \
{lvef.DECISION_SUPPORT}</p>
</section>"""


def _not_met(attestation: dict) -> list[str]:
    """The meaning of the disposition, and each criterion that keeps it from a better one."""
    basis = attestation["disposition_basis"]
    found = [basis["meaning"]]
    found += [
        f"{c['result'].replace('_', ' ')}: {c['requirement']}. Measured: {c['measured']}"
        for c in basis["criteria"] if c["result"] not in (lvef.MET, lvef.NOT_EVALUATED)
    ]  # fmt: skip
    return found + [f"Open: {report.point(p)}" for p in basis["open_points"]]


def _dimensions(attestation: dict) -> str:
    """The dimensions beside the kill rates, which have their own table."""
    if not lvef.is_record(attestation):
        return f'<p class="note">{OLDER}</p>'
    cells = ""
    for name, value, detail in report.dimension_rows(attestation):
        if name.startswith("Assertion effectiveness"):
            continue
        if name == "Catalogue scope":  # the first count is the value, and the others explain it
            value, _, detail = value.partition(", ")
            detail = detail.replace(" unsupported", " statements unsupported")
        elif name in SHORT:
            detail = detail.partition(". ")[0].rstrip(".")  # REPORT.md has the rest
        cells += (
            f"<div><dt>{escape(SHORT.get(name, name))}</dt>"
            f"<dd>{escape(value.replace('_', ' '))}</dd>"
            f'<dd class="more">{escape(_clip(detail, 105))}</dd></div>'
        )
    return f'<h2>Assessment dimensions</h2><dl class="dims">{cells}</dl>'


def _page_two(found: Material, open_: list[Action]) -> str:
    a = found.attestation
    steps = action_plan.general_steps(a) if lvef.is_record(a) else []
    rows = [(s.priority, 0, _step(s)) for s in steps[:MOST_STEPS]]
    most = min(MOST, MOST_ROWS - len(rows))
    rows += [(action_plan.priority_of(x.fault_class, x.real), 1, _item(x, found))
             for x in open_[:most]]  # fmt: skip
    items = "".join(text for *_, text in sorted(rows, key=lambda r: r[:2]))
    notes = []
    if left := open_[most:]:
        faults = sum(len(x.rows) for x in left)
        places = "1 more place" if len(left) == 1 else f"{len(left)} more places"
        what = "1 open fault" if faults == 1 else f"{faults} open faults"
        notes.append(f"{places} with {what} {'is' if len(left) == 1 else 'are'} in REPORT.md.")
    if more := len(steps[MOST_STEPS:]):
        notes.append(f"{more} more step{'s are' if more > 1 else ' is'} in REPORT.md.")
    if open_:
        notes.append("A proposed property comes from one trace. Prove it on the design before you "
                     "keep it.")  # fmt: skip
    if not items:
        graded = "held_out" in a["stages"]["mutation"]
        text = (
            "No graded fault is open, so no step follows from this record. Next: raise "
            "max_mutants, or grade the next block."
            if graded
            else "First fix what page 1 names. The faults are graded after that."
        )
        items = f'<tr class="empty"><td colspan="{len(action_plan.COLUMNS)}">{text}</td></tr>'
    head = "".join(f'<th scope="col">{name}</th>' for name in action_plan.COLUMNS)
    return f"""<section class="sheet" id="actions">
{_top(found, 2)}
<h1 class="list">{action_plan.TITLE}</h1>
<p class="lead">A fault below changes an output, and no assertion was seen to fail. P1 comes \
before any decision, P2 before the next milestone, P3 as time allows.</p>
<div class="wide"><table class="plan"><thead><tr>{head}</tr></thead>
<tbody>{items}</tbody></table></div>
<p class="note end">{" ".join(notes)}</p>
<p class="note">{lvef.DECISION_SUPPORT}</p>
{action_plan.walkthrough(a)}
</section>"""


def _step(step: Step) -> str:
    """A step that is not about one open fault."""
    rank, *cells = step.cells()
    texts = "".join(f"<td>{escape(_clip(cell, 260))}</td>" for cell in cells)
    return f'<tr class="step"><th scope="row">{rank}</th>{texts}</tr>'


def _item(action: Action, found: Material) -> str:
    row, kind = action.rows[0], action.fault_class
    level = "security" if kind in SECURITY else "timing" if kind == TEMPORAL else "operator"
    more = len(action.rows) - 1
    also = f' <span class="also">and {more} more here</span>' if more else ""
    state = "" if action.real else ' <span class="tag undecided">undecided</span>'
    if action.unfinished:
        state = ' <span class="tag undecided">check not finished</span>'
    # The waveform stands under the three short columns, beside the text of the observation.
    two, drawn, none = ' rowspan="2"', "", ""
    if action.trace:
        wave = small_waveform(action.trace, found.clock, found.clocks)
        drawn = f'<tr class="drawn"><td colspan="3">{wave}</td></tr>'
    else:
        two, none = "", '<p class="none">No trace</p>'
    rank = action_plan.priority_of(kind, action.real)
    owner = action_plan.owner_of(kind, action.real)
    evidence = action_plan.evidence_of([r["id"] for r in action.rows], action.real)
    return (
        f'<tr class="{level}"><th scope="row"{two}>P{rank}</th><td{two}>'
        f'<h2><span class="tag {level}">{CLASS_NAMES[kind][0]}</span>{state} '
        f"{_change(row)}{also}</h2><p>{escape(_risk(row, kind))} "
        f"{_where(action, found.clock, bool(found.clocks))}</p>{none}</td>"
        f"<td>{_fix(action, found.clocks)}</td><td>{escape(owner)}</td>"
        f"<td>{escape(evidence)}</td></tr>{drawn}"
    )


def _risk(row: dict, kind: str) -> str:
    if row["operator"] in NOTED:
        return f"{_clip(row['replacement'], 70)}. {RISK[kind]}"
    return RISK[kind]


def _change(row: dict) -> str:
    place = _code(f"{Path(row['file']).name}:{row['line']}")
    if row["operator"] in NOTED:
        return place
    old, new = _clip(row["original"], 24), _clip(row["replacement"], 24) or "(removed)"
    return f"{place} {_code(old)} \N{RIGHTWARDS ARROW} {_code(new)}"


def _top(found: Material, page: int) -> str:
    tool = f"lemma-gate {found.attestation['tools']['lemma-gate']}"
    return (f'<header><span class="brand">Lemma Silicon</span><span>Assertion trust report</span>'
            f"<span>{escape(tool)}</span><span>Page {page} of 2</span></header>")  # fmt: skip


def _field(name: str) -> str:
    """The last part of a name that stands in full beside it."""
    return _code(name.rpartition(".")[2])


def _clip(text: str, most: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[: most - 1] + "\N{HORIZONTAL ELLIPSIS}"


def _code(text: str) -> str:
    return f"<code>{escape(_clip(text, 90))}</code>"


def render(found: Material) -> str:
    style = Path(__file__).with_name("executive.css").read_text(encoding="utf-8")
    a, open_ = found.attestation, actions(found)
    title = f"{a['top']}: {a.get('disposition', a['verdict'])}, executive triage report"
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src \
'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="lemma-gate {__version__}">
<title>{escape(title)}</title>
<style>
{style}{PANEL_STYLE if panel.record_of(a) else ""}</style>
</head>
<body>
<main>
{_page_one(found, open_)}
{_page_two(found, open_)}
</main>
</body>
</html>
"""
    return guard(page, "the executive report")


def write(attestation: Path, out: Path) -> None:
    text = render(collect(attestation))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
