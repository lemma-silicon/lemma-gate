"""The assurance record in words, for every report. It only reads the attestation."""

from __future__ import annotations

from dataclasses import dataclass

from .assurance import RECORD
from .config import DEAD_CLAUSE, OVER_CONSTRAINT, ZERO_KILL

TITLES = {
    "never_triggered": "Never triggered",
    "reset_only": "True in reset only",
    ZERO_KILL: "Zero kills",
    DEAD_CLAUSE: "Dead clause",
    OVER_CONSTRAINT: "Over-constrained",
}
EXPLAINED = {
    ZERO_KILL: "Proven, and broken by none of the faults that the suite kills.",
    DEAD_CLAUSE: "Still proven without this clause. The stronger property can replace it.",
    OVER_CONSTRAINT: "An assumption that keeps the design from states or inputs.",
    "never_triggered": "The trigger of the implication is not reached within the depth.",
    "reset_only": "The trigger is never true outside of reset.",
}


@dataclass(frozen=True)
class Tile:
    """One number of the summary."""

    label: str
    value: str
    detail: str
    bad: bool


def record_of(attestation: dict) -> dict | None:
    """The record, or None if the audit is off or did not run."""
    record = attestation.get(RECORD)
    return record if record and "findings" in record else None


def tiles(record: dict) -> list[Tile]:
    rows = [row for row in record["assertions"] if not row.get("library")]
    checked = record["clauses"]
    graded = [row for row in rows if "zero_kill" in row]
    idle = sum(row["zero_kill"] for row in graded)
    weak = {(row["file"], row["assertion"]) for row in checked["dead"]}
    made = len(record["assumptions"])
    limiting = sum(bool(a["hides"] or a["fixes_inputs"]) for a in record["assumptions"])
    noticed = record["kill_matrix"]["faults"]
    left = f", {checked['not_checked']} not checked" if checked["not_checked"] else ""
    if checked["undecided"]:
        left += f", {len(checked['undecided'])} undecided"
    return [
        Tile("Assertions without a kill", f"{idle} of {len(graded)}" if graded else "not graded",
             f"{noticed} killed fault{'s' * (noticed != 1)}, each run against all assertions",
             idle > 0),
        Tile("Assertions with a dead clause", f"{len(weak)} of {len(rows)}",
             f"{len(checked['dead'])} of {checked['checked']} clauses{left}", bool(weak)),
        Tile("Assumptions that hide something", f"{limiting} of {made}" if made else "none made",
             "each one taken out once" if made else "the suite has none", limiting > 0),
    ]  # fmt: skip


def grouped(record: dict) -> list[tuple[str, str, str, list[dict]]]:
    """(kind, title, explanation, findings) for each kind that was found."""
    found = []
    for kind, title in TITLES.items():
        rows = [f for f in record["findings"] if f["kind"] == kind]
        if rows:
            found.append((kind, title, EXPLAINED[kind], rows))
    return found


def named(findings: list[dict], most: int) -> str:
    """The names of the assertions, each once, and how many more there are."""
    names = list(dict.fromkeys(f["name"] for f in findings))
    more = len(names) - most
    return ", ".join(names[:most]) + (f" and {more} more" if more > 0 else "")


def place(finding: dict) -> str:
    return f"{finding['file']}:{finding['line']}" if finding["file"] else ""


def counted(items: list, one: str, many: str = "") -> str:
    return f"{len(items)} {one if len(items) == 1 else many or one + 's'}"


def kills_of(row: dict) -> str:
    """The number of faults that an assertion notices, as a cell of a table."""
    if "kills" not in row:
        return "not graded"
    total = sum(map(len, row["kills"].values()))
    alone = len(row["only_killer_of"])
    return f"{total}" + (f" ({alone} by it alone)" if alone else "")


def resting_on(assumption: dict) -> str:
    needed = assumption["needed_by"]
    if needed is None:
        return "not decided"
    return ", ".join(needed) or "none within the depth"


def set_aside(attestation: dict) -> list[dict]:
    """The statements of the suite that were taken out by name, with the reason."""
    return attestation.get("suite", {}).get("set_aside", [])
