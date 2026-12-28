"""The Engineering Action Plan: who does what next, and what shows that it is done.

Each step has the same five parts in every report: priority, observation, recommended action,
owner role, closure evidence. The plan comes from the attestation alone. It proposes work, and it
decides nothing: closing every step does not make a design ready for release.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import lvef, panel, verdicts
from .classes import (
    ACCESS_GUARD,
    LOCK_BYPASS,
    OPERATOR,
    RESET_LEAK,
    RTL_BUGS,
    SECURITY,
    TEMPORAL,
    TITLES,
)

TITLE = "Engineering Action Plan"
COLUMNS = ("Priority", "Observation", "Recommended Action", "Owner Role", "Closure Evidence")
RANK = (LOCK_BYPASS, ACCESS_GUARD, RESET_LEAK, TEMPORAL, *RTL_BUGS, OPERATOR)
RISK = {
    LOCK_BYPASS: "Software could change a register that should be locked or write-protected.",
    ACCESS_GUARD: "An error, privilege or address check could be weaker, or act too late.",
    RESET_LEAK: "A register could leave reset with a wrong value.",
    TEMPORAL: "A neighbour block could sample this output in the wrong cycle.",
    OPERATOR: "A wrong operator, guard or constant here would pass your regression.",
    **{name: f"{TITLES[name][1]} would pass your regression." for name in RTL_BUGS},
}
SHORT = {name: short for name, (short, _) in TITLES.items()}
DESIGNER, VERIFIER = "RTL designer", "Verification engineer"
SECURITY_VERIFIER, FORMAL = "Security verification engineer", "Formal verification engineer"
RUNNER, LEAD = "CAD or compute owner", "Verification lead"
NOTED = {  # operators whose "replacement" is a sentence
    "late", "pulse_lost", "pulse_cut", "not_reset",
}  # fmt: skip


@dataclass(frozen=True)
class Step:
    priority: int  # 1: before any decision. 2: before the next milestone. 3: as time allows
    observation: str
    action: str
    owner: str
    evidence: str
    fault: bool = False

    def cells(self) -> tuple[str, str, str, str, str]:
        return f"P{self.priority}", self.observation, self.action, self.owner, self.evidence


MORE_EFFORT = "Raise the budgets in the section effort of lemma.yaml"


def priority_of(fault_class: str, real: bool) -> int:
    """Security first, then timing, then the rest. An undecided fault comes one level later."""
    level = 1 if fault_class in SECURITY else 2 if fault_class == TEMPORAL else 3
    return min(3, level + (not real))


def owner_of(fault_class: str, real: bool = True) -> str:
    if not real:
        return RUNNER
    return SECURITY_VERIFIER if fault_class in SECURITY else VERIFIER


def evidence_of(ids: list[str], real: bool = True) -> str:
    """What closes an open fault. One id stands for all faults at the place."""
    more = f" and {len(ids) - 1} more here" if len(ids) > 1 else ""
    if not real:
        return f"Fault {ids[0]}{more} has a conclusive class in a new record."
    return f"Fault {ids[0]}{more} is KILLED in a new record, or its acceptance is signed."


# The steps of a criterion that is not met: (observation, action, owner). ``{}`` is what was
# measured. What closes it is always the same: the criterion is MET in a new record.
_CRITERIA = {
    ("static_checks", lvef.NOT_MET): (
        "A static check does not pass: {}.",
        "Fix the findings that REPORT.md lists, or waive a lint rule by its name in lemma.yaml.",
        DESIGNER),
    ("static_checks", lvef.UNSUPPORTED): (
        "The open-source tools cannot read this: {}.",
        "Rewrite the statement in the supported SVA, name it in suite.set_aside, or check it in "
        "another formal tool.", FORMAL),
    ("assertions_hold", lvef.NOT_MET): (
        "An assertion does not hold on the design: {}.",
        "Decide from the counterexample whether the RTL or the assertion is wrong, and fix that "
        "one.", f"{DESIGNER}, with the {VERIFIER.lower()}"),
    ("assertions_hold", lvef.UNSUPPORTED): (
        "The engine cannot read the design with its assertions: {}.",
        "Send the construct to the maintainers, or assess the block with another tool.", FORMAL),
    ("assertions_hold", lvef.INCOMPLETE): (
        "The proof reached a limit of the runner: {}. This is no finding about the design.",
        "Raise formal.timeout, use fewer workers or a machine with more memory, and run again.",
        RUNNER),
    ("assertions_exercised", lvef.NOT_MET): (
        "Something is never exercised: {}.",
        "Correct the trigger, or the assumption that blocks it, or raise formal.depth.", VERIFIER),
    ("assertions_exercised", lvef.INCOMPLETE): (
        "The search for the covers reached a limit of the runner: {}.",
        "Raise formal.timeout or lower formal.depth, and run again.", RUNNER),
    ("completeness", lvef.INCOMPLETE): (
        "Too few fault checks ended: {}. This is no finding about the design.",
        "Raise mutation.timeout, use fewer workers or a machine with more memory, and run again.",
        RUNNER),
    ("certainty", lvef.INCONCLUSIVE): (
        "Too many faults are undecided: {}.",
        "Raise mutation.equivalence_timeout, and run again.", RUNNER),
    ("assertion_audit", lvef.NOT_MET): (
        "The audit has a finding that the policy forbids: {}.",
        "Strengthen or remove the assertions that the audit names.", VERIFIER),
    ("predeclared_holdout", lvef.NOT_MET): (
        "The held-out set was not declared and hidden before the run: {}",
        "Declare the hash with lemma-gate declare-holdout, commit it, and grade once with a "
        "secret salt.", LEAD),
    ("replay", lvef.INCOMPLETE): (
        "The policy asks for a second run, and none was made: {}.",
        "Run lemma-gate check --replay.", RUNNER),
    ("replay", lvef.INCONCLUSIVE): (
        "A second run gave another result: {}.",
        "Look for a check that ends close to its time limit, raise that limit, and run again.",
        RUNNER),
}  # fmt: skip
_EFFECTIVENESS = {
    lvef.NOT_MET: (
        "Too few faults are noticed: {}.",
        "Close the open faults below, first those of security and timing. Then grade with a new "
        "seed or salt.", VERIFIER),
    lvef.INCOMPLETE: (
        "The rate is below the policy, and checks that did not end could change that: {}.",
        "Raise mutation.timeout, use fewer workers or a machine with more memory, and run again.",
        RUNNER),
    lvef.INCONCLUSIVE: (
        "The rate cannot be judged: {}.",
        "Decide the open faults with more time, or draw more faults with mutation.max_mutants.",
        RUNNER),
}  # fmt: skip


def steps(attestation: dict) -> list[Step]:
    """All steps, the most urgent first. Open faults at one line of the RTL are one step."""
    general = [*_criteria(attestation), *_points(attestation)]
    return sorted([*general, *_faults(attestation)], key=lambda s: (s.priority, s.fault))


def general_steps(attestation: dict) -> list[Step]:
    """The steps that are not about one open fault."""
    return sorted([*_criteria(attestation), *_points(attestation)], key=lambda s: s.priority)


def _criteria(attestation: dict) -> list[Step]:
    found = []
    for criterion in lvef.of(attestation)["disposition_basis"]["criteria"]:
        name, result = criterion["id"], criterion["result"]
        words = _CRITERIA.get((name, result))
        if name.endswith("_effectiveness"):
            words = _EFFECTIVENESS.get(result)
        if not words:
            continue
        text, action, owner = words
        found.append(Step(1, text.format(criterion["measured"].rstrip(".")), action, owner,
                          f"The criterion {name} is MET in a new record."))  # fmt: skip
    return found


def _points(attestation: dict) -> list[Step]:
    """The open points that no fault in the list stands for."""
    found = []
    aside = panel.named(panel.set_aside(attestation), 3)
    signed = "The finding is gone in a new record, or its acceptance is signed."
    words = {
        "check_not_finished": (
            2, "", "Raise mutation.timeout or use fewer workers, and run again.", RUNNER,
            "assessment_completeness is 100 % in a new record."),
        "statement_set_aside": (
            2, f" They are: {aside}.", "Check them in a formal tool that supports them.", FORMAL,
            "The report of that tool for each statement."),
        "not_triggered": (
            3, "", "Raise formal.depth, or show with another method that each one can happen.",
            VERIFIER, "known_unreached is empty in a new record."),
        "effort_used_up": (
            2, "", f"{MORE_EFFORT}, and run again.", RUNNER,
            "UNDECIDED_EFFORT is the class of no fault in a new record."),
        "assumption_masked": (
            2, f" They are: {_masks(attestation)}." * bool(_masks(attestation)),
            "Show that the surrounding design keeps each assumption, or relax it.", VERIFIER,
            "Each named assumption has a proof on the driving side, or a signature."),
        "rate_without_lower_bound": (
            2, "", "Set mutation.strict_ci_gate, or grade every fault.", LEAD,
            "The policy asks for the lower bound in a new record."),
        "audit_finding": (
            3, "", "Take the stronger property that the report proposes, or note why the "
            "assertion stays as it is.", VERIFIER, signed),
        "not_influenced": (
            3, "", "Assert something about each one, or note why no assertion has to see it.",
            VERIFIER, "state_and_output_coverage counts it as observed in a new record."),
        "rtl_copy_suspect": (
            2, "", "Write the assertion from the specification, or sign for it in "
            "policy.accepted_rtl_copies.", VERIFIER, signed),
        "requirement_not_proven": (
            2, "", "Write or strengthen the assertions with these tags.", VERIFIER,
            "requirement_traceability shows each one as PROVEN in a new record."),
        "requirement_tag_astray": (
            3, "", "Correct the tag, or add the requirement to lemma.yaml.", VERIFIER,
            "No tag is listed as astray in a new record."),
    }  # fmt: skip
    for point in lvef.of(attestation)["disposition_basis"]["open_points"]:
        if point["kind"] in words:
            priority, more, *rest = words[point["kind"]]
            if point.get("severity") == lvef.BLOCKING:
                priority = 1  # LVEF 2.0: somebody has to close it before anything is decided
            found.append(Step(priority, f"{point['count']} {point['text']}.{more}", *rest))
    return found


def _masks(attestation: dict) -> str:
    """The assume properties that hide faults, with their places."""
    mutation, found = attestation["stages"]["mutation"], {}
    for split in lvef.SPLITS:
        for row in mutation.get(split, {}).get("mutants", []):
            for mask in row.get("masked_by", []):
                found[mask["file"], mask["line"], mask["name"]] = mask["name"]
    return ", ".join(f"{name} at {file}:{line}" for file, line, name in sorted(found))


def _faults(attestation: dict) -> list[Step]:
    places: dict[tuple, list[dict]] = {}
    mutation = attestation["stages"]["mutation"]
    for split in lvef.SPLITS:
        for row in mutation.get(split, {}).get("mutants", []):
            if row["class"] in verdicts.OPEN:
                key = (row.get("fault_class", OPERATOR), row["file"], row["line"])
                places.setdefault(key, []).append(row)
    found = []
    order = sorted(places.items(), key=lambda p: (RANK.index(p[0][0]), -len(p[1]), p[0][1:]))
    for (kind, file, line), rows in order:
        rows = sorted(rows, key=lambda r: not verdicts.real(r))
        real = verdicts.real(rows[0])
        what = "goes unnoticed" if real else "is undecided"
        action = "Write a property on the outputs that depend on this line, then grade again."
        if "method" in mutation and (not real or lvef.unfinished(rows[0])):
            action = f"{MORE_EFFORT} before anybody works on it."
        elif not real:
            action = "Raise mutation.equivalence_timeout before anybody works on it."
        elif lvef.unfinished(rows[0]):
            action = "Raise mutation.timeout first: the solver had not checked every assertion."
        found.append(Step(
            priority_of(kind, real),
            f"{SHORT[kind]} fault at {file}:{line} {what}: {change(rows[0])}. {RISK[kind]}",
            action, owner_of(kind, real), evidence_of([r["id"] for r in rows], real), True,
        ))  # fmt: skip
    return found


def change(row: dict) -> str:
    """The fault in a few words, without its place."""
    if row["operator"] in NOTED:
        return str(row["replacement"])
    return f"{row['original']} \N{RIGHTWARDS ARROW} {row['replacement'] or '(removed)'}"


def file_name(row: dict) -> str:
    return Path(row["file"]).name


WALKTHROUGH = (
    "Want an engineer to review these surviving faults with your team? Schedule a 30-minute "
    "walkthrough at lemmasilicon.dev/engagements.html."
)


def walkthrough(attestation: dict) -> str:
    """The last line of both HTML pages, only if a fault survived. It is text and no link: the
    pages load nothing and lead nowhere."""
    mutation = attestation["stages"]["mutation"]
    rows = [r for name in ("tuning", "held_out") for r in mutation.get(name, {}).get("mutants", ())]
    gone = verdicts.KILLS | {verdicts.DESIGN, verdicts.EQUIVALENT}
    if all(r["class"] in gone for r in rows):
        return ""
    return f'<p class="note walkthrough">{WALKTHROUGH}</p>'
