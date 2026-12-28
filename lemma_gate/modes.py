"""``--mode``: what a CI job does with the disposition. The mode is in no record.

- ``observe`` never stops a pipeline because of a result. It is for the first weeks.
- ``advisory`` does not stop it either, and writes a summary for the review of a change.
- ``enforce`` applies the policy of the customer, and tells a criterion that is not met from a run
  that could not decide.

In every mode the exit code 2 says that the gate did not run at all, so there is no record.
"""

from __future__ import annotations

from . import action_plan, lvef, report

OBSERVE, ADVISORY, ENFORCE = "observe", "advisory", "enforce"
MODES = (OBSERVE, ADVISORY, ENFORCE)
ACCEPTED, NOT_ACCEPTED, NO_RECORD, NO_DECISION = 0, 1, 2, 3
SUMMARY = "PR_REVIEW_SUMMARY.md"
MOST = 5  # steps of the action plan in a summary
EXIT_CODES = (
    "observe and advisory: 0 = there is a record, whatever it says. enforce: 0 = the policy "
    "accepts it, 1 = it does not, 3 = the run could not decide (INCOMPLETE, INCONCLUSIVE, "
    "UNSUPPORTED or NOT_ASSESSED). All modes: 2 = the gate did not run, and there is no record."
)


def exit_code(attestation: dict, mode: str) -> int:
    if mode != ENFORCE:
        return ACCEPTED
    disposition = attestation["disposition"]
    if disposition == lvef.CONDITIONAL:
        policy = attestation["acceptance_policy"]
        counts = attestation["disposition_basis"].get("open_point_counts")
        advice = policy.get("accept_advisory") and counts and not counts[lvef.BLOCKING]
        return ACCEPTED if policy["accept_conditional"] or advice else NOT_ACCEPTED
    return {lvef.CRITERIA_MET: ACCEPTED, lvef.REVIEW_REQUIRED: NOT_ACCEPTED}.get(
        disposition, NO_DECISION
    )


def review_summary(attestation: dict) -> str:
    """Markdown for the review of a change: the disposition, each criterion, and the first steps."""
    basis = attestation["disposition_basis"]
    lines = [f"### lemma-gate: `{attestation['top']}` is {lvef.label(attestation)}", "",
             basis["meaning"], "", report.policy_line(attestation), ""]  # fmt: skip
    lines += report.table(
        ("Criterion", "Set by", "Result", "Measured"), report.criterion_rows(attestation)
    )
    if points := basis["open_points"]:
        lines += ["", "Open points:", "", *(f"- {report.point(p)}" for p in points)]
    if steps := action_plan.steps(attestation):
        lines += ["", f"#### {action_plan.TITLE}", ""]
        lines += report.table(action_plan.COLUMNS, [step.cells() for step in steps[:MOST]])
        if more := len(steps) - MOST:
            lines += ["", f"{more} more in REPORT.md."] * (more > 0)
    lines += ["", "This is advice. It does not block the change.", "",
              f"_{attestation['decision_support']}_", "",
              f"Record `{attestation[report.DIGEST]}`", ""]  # fmt: skip
    return "\n".join(lines)
