"""Does an implementation of LVEF 2.0 come to the assessment that the reference records ask for?

A case is a folder with two files:

    input.json      the evidence of a run, the policy of a customer, and the result of a replay
    expected.json   the counts, the bounds, the minimal set, the dimensions, the criteria, the open
                    points and the disposition that follow from it

``run`` works out the second from the first. It reads no RTL and starts no tool, so the suite runs
anywhere in a second. It tests the arithmetic and the decisions of docs/LVEF_v2_0.md, chapters 7 to
13, and not how the evidence was found. Another implementation passes if it writes the same bytes.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from . import lvef, scaling, subsumption, verdicts

INPUT, EXPECTED = "input.json", "expected.json"
SPLITS = (("tuning", "held_out"), ("held_out", "tuning"))


class ConformanceError(Exception):
    """The folder holds no case."""


def run(case: dict) -> dict:
    """The assessment of one case. The rows of the faults are its only numbers."""
    evidence, scores = copy.deepcopy(case["evidence"]), {}
    mutation = evidence["stages"]["mutation"]
    if "held_out" in mutation:
        shown = {name: mutation[name].pop("shown_by", {}) for name, _ in SPLITS}
        for name, _ in SPLITS:
            rows = mutation[name]["mutants"]
            mutation[name] = {**verdicts.summarize(rows, True), "mutants": rows}
        for name, other in SPLITS:
            score = mutation[name]
            score["lower_bounds"] = scaling.bounds(mutation["population"], score, [mutation[other]])
            score["minimal_set"] = subsumption.score(score["mutants"], shown[name])
            scores[name] = {k: v for k, v in score.items() if k != "mutants"}
    found = lvef.assess(evidence, case["policy"], case["replay"])
    record = {**evidence, "schema_version": lvef.SCHEMA_VERSION, **found}
    return {"schema_version": lvef.SCHEMA_VERSION, "label": lvef.label(record), "scores": scores,
            **found}  # fmt: skip


def text(content: dict) -> str:
    """The bytes that count: sorted keys, an indent of two, UTF-8, one line feed at the end."""
    return json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def cases(folder: Path) -> list[Path]:
    found = sorted(p.parent for p in folder.glob(f"*/{INPUT}"))
    if not found:
        raise ConformanceError(f"{folder} has no folder with an {INPUT}")
    return found


def check(folder: Path) -> list[tuple[str, bool, str]]:
    """(name, does it conform, title) of each case."""
    rows = []
    for case in cases(folder):
        try:
            given = json.loads((case / INPUT).read_text(encoding="utf-8"))
            expected = (case / EXPECTED).read_bytes()
        except (OSError, ValueError) as error:
            raise ConformanceError(f"cannot read the case {case.name}: {error}") from error
        rows.append((case.name, text(run(given)).encode() == expected, given["title"]))
    return rows
