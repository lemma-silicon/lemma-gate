"""JUnit XML, for the test pages of Jenkins, GitLab, Jira Xray and Polarion.

A ``failure`` says that a check ended and its result is not good enough. An ``error`` says that a
limit of the runner, an undecided question or an unsupported construct left no result. The
attribute ``type`` names which one, see failure.py. A test page counts the two apart, so a job
that ran out of memory never looks like a wrong design.

A surviving mutant alone is neither, because the policy has a threshold for that. It is in the
output of its test case.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .. import lvef, verdicts
from ..lowering import TRIGGER_PREFIX
from .evidence import Evidence, clean, triggers_of, written_covers
from .failure import LIMIT, NOT_MET, class_of, criteria

# The criteria that no other test case stands for.
_APART = {
    "completeness": "assessment completeness", "certainty": "classification certainty",
    "assertion_audit": "audit of the assertions", "predeclared_holdout": "predeclared holdout",
    "replay": "second run",
}  # fmt: skip


def render(evidence: Evidence) -> str:
    suites = [_static(evidence), _soundness(evidence), _vacuity(evidence), _mutation(evidence),
              _assessment(evidence)]  # fmt: skip
    root = ET.Element("testsuites", name=f"lemma-gate {evidence.top}")
    total = {"tests": 0, "failures": 0, "errors": 0}
    for suite in suites:
        counts = {
            "tests": len(suite.findall("testcase")),
            "failures": len(suite.findall("testcase/failure")),
            "errors": len(suite.findall("testcase/error")),
        }
        for key, value in counts.items():
            total[key] += value
            suite.set(key, str(value))
        suite.set("skipped", str(len(suite.findall("testcase/skipped"))))
        root.append(suite)
    for key, value in total.items():
        root.set(key, str(value))
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _suite(evidence: Evidence, name: str) -> ET.Element:
    suite = ET.Element("testsuite", name=f"{evidence.top}.{name}")
    if name == "static":
        properties = ET.SubElement(suite, "properties")
        for key, value in (
            ("verdict", evidence.attestation["verdict"]),
            ("disposition", evidence.attestation.get("disposition", "none, before LVEF 1.0")),
            ("attestation_sha256", evidence.attestation["attestation_sha256"]),
            *sorted(evidence.attestation["tools"].items()),
        ):
            ET.SubElement(properties, "property", name=key, value=clean(str(value)))
    return suite


def _case(
    suite: ET.Element, name: str, problem: str = "", out: str = "", skip: str = "",
    kind: str = NOT_MET,
) -> None:  # fmt: skip
    case = ET.SubElement(suite, "testcase", name=clean(name), classname=suite.get("name", ""))
    if skip:
        ET.SubElement(case, "skipped", message=clean(skip))
    elif problem:
        found = ET.SubElement(case, "failure" if kind == NOT_MET else "error",
                              message=clean(problem.splitlines()[0]), type=kind)  # fmt: skip
        found.text = clean(problem)
    if out:
        ET.SubElement(case, "system-out").text = clean(out)


def _static(evidence: Evidence) -> ET.Element:
    suite, stages = _suite(evidence, "static"), evidence.stages
    messages = [
        f"{m['file']}:{m['line']}: {m['severity']} {m['rule']}: {m['message']}"
        for run in ("rtl_strict", "rtl_with_sva")
        for m in stages["lint"][run]["messages"]
    ]
    findings = [
        f"{f['file']}:{f['line']}: {f['severity']} {f['rule']}: {f['message']}"
        for f in stages["portability"]["findings"]
    ]
    problems = stages.get("port_only", {}).get("problems", [])
    kind = class_of(criteria(evidence)["static_checks"])
    if evidence.attestation.get("stopped", {}).get("kind") == "unsupported":
        _case(suite, "supported SVA", evidence.attestation["stopped"]["detail"], kind=kind)
        return suite
    for key, name, lines in (
        ("lint", "lint and elaboration", messages),
        ("portability", "SVA portability", findings),
        ("port_only", "port-only SVA", problems),
    ):
        if key in stages:
            text = "\n".join(lines) or stages[key]["status"]
            failed = stages[key]["status"] != "PASS"
            _case(suite, name, text if failed else "", "" if failed else "\n".join(lines),
                  kind=kind if key == "lint" else NOT_MET)  # fmt: skip
    return suite


def _soundness(evidence: Evidence) -> ET.Element:
    suite, stage = _suite(evidence, "assertions"), evidence.stages["soundness"]
    if stage["status"] == "NOT_RUN":
        _not_run(evidence, suite, "golden design", "soundness")
        return suite
    failures = {f["assertion"]: f for f in stage["failures"]}
    unproven = set(stage["unproven"])
    for name in sorted({*stage["assertions"], *failures, *unproven}):
        problem, kind = "", NOT_MET
        if name in failures:
            problem = f"the design violates it at step {failures[name]['step']}"
        elif name in unproven:
            problem, kind = "no unbounded proof in the time limit", LIMIT
        _case(suite, name, problem, kind=kind)
    explained = failures or unproven
    if stage["status"] != "PASS" and not explained:
        _case(suite, "golden design", "\n".join(stage["reasons"]) or stage["status"],
              kind=class_of(criteria(evidence)["assertions_hold"]))  # fmt: skip
    return suite


def _vacuity(evidence: Evidence) -> ET.Element:
    suite, stage = _suite(evidence, "non_vacuity"), evidence.stages["non_vacuity"]
    if stage["status"] == "NOT_RUN":
        _not_run(evidence, suite, "covers and triggers", "non_vacuity")
        return suite
    dead, known = False, set(stage.get("known_unreached", []))
    kind = class_of(criteria(evidence)["assertions_exercised"])
    ended = "it cannot be reached"
    if kind != NOT_MET:
        ended = "not reached before the search was cut off"
    for what, start, items in (
        ("cover", "", written_covers(stage["covers"])),
        ("trigger of", TRIGGER_PREFIX, triggers_of(stage["covers"])),
    ):
        for name, reached in sorted(items.items()):
            if not reached and f"{start}{name}" in known:
                _case(suite, f"{what} {name}", skip="not reached, as known_unreached says")
                continue
            dead |= not reached
            _case(suite, f"{what} {name}", "" if reached else ended, kind=kind)
    if stage["status"] != "PASS" and not dead:
        _case(suite, "covers and triggers", "\n".join(stage["reasons"]) or stage["status"],
              kind=kind)  # fmt: skip
    return suite


def _mutation(evidence: Evidence) -> ET.Element:
    suite, stage = _suite(evidence, "mutation"), evidence.stages["mutation"]
    if not evidence.graded:
        _not_run(evidence, suite, "kill rates", "mutation")
        return suite
    basis = stage["threshold_basis"]
    for split, score in evidence.splits():
        # The reasons name the split, as in "held_out raw kill rate 50.00% is below 85.00%".
        reasons = [r for r in stage["reasons"] if split in r]
        _case(suite, f"{split} threshold", "\n".join(reasons), _numbers(score, basis),
              kind=class_of(criteria(evidence)[f"{split}_effectiveness"]))  # fmt: skip
        for fault, part in sorted(score.get("by_fault_class", {"operator": score}).items()):
            open_ = [
                f"{m['class']} {m['id']} {m['file']}:{m['line']}:{m['column']} "
                f"{m['original']} -> {m['replacement'] or '(removed)'}"
                for m in score["mutants"]
                if m["class"] in verdicts.OPEN and m.get("fault_class", "operator") == fault
            ]
            _case(suite, f"{split} {fault}", out="\n".join([_numbers(part, basis), *open_]))
    return suite


def _assessment(evidence: Evidence) -> ET.Element:
    """The criteria about the run as a whole, which stand in no other test case."""
    suite, found = _suite(evidence, "assessment"), criteria(evidence)
    for key, name in _APART.items():
        if not (criterion := found.get(key)):
            continue
        text = f"{criterion['requirement']}: {criterion['measured']}"
        if criterion["result"] == lvef.NOT_EVALUATED:
            _case(suite, name, skip=text)
        elif criterion["result"] == lvef.MET:
            _case(suite, name, out=text)
        else:
            _case(suite, name, text, kind=class_of(criterion))
    return suite


def _not_run(evidence: Evidence, suite: ET.Element, name: str, stage: str) -> None:
    """An error if a limit of the runner ended the run in this stage, or else skipped."""
    stopped = evidence.attestation.get("stopped", {})
    if stopped.get("stage") == stage:
        _case(suite, name, stopped["detail"], kind=LIMIT)
    else:
        _case(suite, name, skip="not run, because an earlier stage did not pass")


def _numbers(score: dict, basis: str) -> str:
    text = (
        f"killed {score['killed']} of {score['total']}, proven equivalent "
        f"{score['proven_equivalent']}, raw {score['raw_kill_rate']:.2%}, effective "
        f"{score['effective_kill_rate']:.2%}"
    )
    if verdicts.is_certified(score):
        text = (
            f"killed {score['killed']} of {score['total']} ({score['killed_late']} after the "
            f"depth), raw {score['raw_kill_rate']:.2%}, certified "
            f"{score['certified_kill_rate']:.2%}, equivalent to the design "
            f"{score['proven_equivalent_design']}, masked by assumptions "
            f"{score['assumption_masked']}, excused by the protocol {score['protocol_equivalent']}"
        )
    if "threshold" in score:
        text += f", threshold {score['threshold']:.2%} on {basis}"
    if ci := score.get("confidence_intervals"):
        of = " of the sampled classes" if "sampled" in score else ""
        for name, v in sorted(ci.items()):
            low, high = v["wilson_ci_95_low"], v["wilson_ci_95_high"]
            text += f", 95 % interval {name}{of} [{low:.2%}, {high:.2%}]"
    return text
