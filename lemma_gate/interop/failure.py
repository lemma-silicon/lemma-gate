"""The class of a finding in the exports: did a check fail, or did it only not end?

A test page has room for two words, failure and error. docs/CI_FORMATS.md has the whole mapping.
"""

from __future__ import annotations

from .. import lvef
from .evidence import Evidence

NOT_MET = "ASSESSMENT_CRITERIA_NOT_MET"  # a check ended, and its result is not good enough
LIMIT = "ASSESSMENT_INCOMPLETE_RUNNER_LIMIT"  # time, memory or a tool ended it before a result
UNDECIDED = "ASSESSMENT_INCONCLUSIVE"  # it ended, and too much is undecided to judge
UNSUPPORTED = "ASSESSMENT_UNSUPPORTED_CONSTRUCT"  # the open-source tools cannot read it
CLASSES = {
    lvef.NOT_MET: NOT_MET, lvef.INCOMPLETE: LIMIT, lvef.INCONCLUSIVE: UNDECIDED,
    lvef.UNSUPPORTED: UNSUPPORTED,
}  # fmt: skip


def criteria(evidence: Evidence) -> dict[str, dict]:
    """{name: criterion}, from the attestation or, before LVEF 1.0, worked out from its counts."""
    found = lvef.of(evidence.attestation)["disposition_basis"]["criteria"]
    return {criterion["id"]: criterion for criterion in found}


def class_of(criterion: dict | None) -> str:
    """The class of a criterion, or that of a failed check if there is no better word."""
    return CLASSES.get((criterion or {}).get("result", ""), NOT_MET)
