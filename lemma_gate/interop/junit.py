"""JUnit XML, for the test pages of Jenkins, GitLab, Jira Xray and Polarion.

There is a failure in this file if and only if the gate failed. A surviving mutant alone is
no failure, because the gate has a threshold for that. It is in the output of its test case.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .evidence import Evidence, clean, triggers_of, written_covers


def render(evidence: Evidence) -> str:
    suites = [_static(evidence), _soundness(evidence), _vacuity(evidence), _mutation(evidence)]
    root = ET.Element("testsuites", name=f"lemma-gate {evidence.top}")
    total = {"tests": 0, "failures": 0, "errors": 0}
    for suite in suites:
        counts = {
            "tests": len(suite.findall("testcase")),
            "failures": len(suite.findall("testcase/failure")),
            "errors": 0,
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
            ("attestation_sha256", evidence.attestation["attestation_sha256"]),
            *sorted(evidence.attestation["tools"].items()),
        ):
            ET.SubElement(properties, "property", name=key, value=clean(str(value)))
    return suite


def _case(suite: ET.Element, name: str, problem: str = "", out: str = "", skip: str = "") -> None:
    case = ET.SubElement(suite, "testcase", name=clean(name), classname=suite.get("name", ""))
    if skip:
        ET.SubElement(case, "skipped", message=clean(skip))
    elif problem:
        failure = ET.SubElement(case, "failure", message=clean(problem.splitlines()[0]))
        failure.set("type", "lemma-gate")
        failure.text = clean(problem)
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
    for key, name, lines in (
        ("lint", "lint and elaboration", messages),
        ("portability", "SVA portability", findings),
        ("port_only", "port-only SVA", problems),
    ):
        if key in stages:
            text = "\n".join(lines) or stages[key]["status"]
            failed = stages[key]["status"] != "PASS"
            _case(suite, name, text if failed else "", "" if failed else "\n".join(lines))
    return suite


def _soundness(evidence: Evidence) -> ET.Element:
    suite, stage = _suite(evidence, "assertions"), evidence.stages["soundness"]
    if stage["status"] == "NOT_RUN":
        _case(suite, "golden design", skip="not run, because an earlier stage failed")
        return suite
    failures = {f["assertion"]: f for f in stage["failures"]}
    unproven = set(stage["unproven"])
    for name in sorted({*stage["assertions"], *failures, *unproven}):
        problem = ""
        if name in failures:
            problem = f"the design violates it at step {failures[name]['step']}"
        elif name in unproven:
            problem = "no unbounded proof in the time limit"
        _case(suite, name, problem)
    explained = failures or unproven
    if stage["status"] != "PASS" and not explained:
        _case(suite, "golden design", "\n".join(stage["reasons"]) or stage["status"])
    return suite


def _vacuity(evidence: Evidence) -> ET.Element:
    suite, stage = _suite(evidence, "non_vacuity"), evidence.stages["non_vacuity"]
    if stage["status"] == "NOT_RUN":
        _case(suite, "covers and triggers", skip="not run, because an earlier stage failed")
        return suite
    dead = False
    for kind, items in (
        ("cover", written_covers(stage["covers"])),
        ("trigger of", triggers_of(stage["covers"])),
    ):
        for name, reached in sorted(items.items()):
            dead |= not reached
            _case(suite, f"{kind} {name}", "" if reached else "it cannot be reached")
    if stage["status"] != "PASS" and not dead:
        _case(suite, "covers and triggers", "\n".join(stage["reasons"]) or stage["status"])
    return suite


def _mutation(evidence: Evidence) -> ET.Element:
    suite, stage = _suite(evidence, "mutation"), evidence.stages["mutation"]
    if not evidence.graded:
        _case(suite, "kill rates", skip="not run, because an earlier stage failed")
        return suite
    basis = stage["threshold_basis"]
    for split, score in evidence.splits():
        # The reasons name the split, as in "held_out raw kill rate 50.00% is below 85.00%".
        reasons = [r for r in stage["reasons"] if split in r]
        _case(suite, f"{split} threshold", "\n".join(reasons), _numbers(score, basis))
        for fault, part in sorted(score.get("by_fault_class", {"operator": score}).items()):
            open_ = [
                f"{m['class']} {m['id']} {m['file']}:{m['line']}:{m['column']} "
                f"{m['original']} -> {m['replacement'] or '(removed)'}"
                for m in score["mutants"]
                if m["class"] in ("SURVIVED_REAL", "EQUIV_UNDECIDED")
                and m.get("fault_class", "operator") == fault
            ]
            _case(suite, f"{split} {fault}", out="\n".join([_numbers(part, basis), *open_]))
    return suite


def _numbers(score: dict, basis: str) -> str:
    text = (
        f"killed {score['killed']} of {score['total']}, proven equivalent "
        f"{score['proven_equivalent']}, raw {score['raw_kill_rate']:.2%}, effective "
        f"{score['effective_kill_rate']:.2%}"
    )
    if "threshold" in score:
        text += f", threshold {score['threshold']:.2%} on {basis}"
    if ci := score.get("confidence_intervals"):
        of = " of the sampled classes" if "sampled" in score else ""
        for name, v in sorted(ci.items()):
            low, high = v["wilson_ci_95_low"], v["wilson_ci_95_high"]
            text += f", 95 % interval {name}{of} [{low:.2%}, {high:.2%}]"
    return text
