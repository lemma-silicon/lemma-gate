"""SARIF 2.1.0, for code scanning in GitHub, GitLab and Jenkins.

Two kinds of findings, and the text of each says which one it is:

- a criterion is not met: an assertion that the design violates, a trigger that cannot be
  reached, a lint message;
- a verification gap: a fault that was put into the design on purpose, that can be seen at the
  ports, and that no assertion noticed. This is not a defect of the RTL.

A check that a limit of the runner ended is neither. It has the rule LG-INCOMPLETE, the kind
``open`` and the level ``none``, and stands in the notifications of the run as well. The property
``assessment_class`` of a result names its class, see failure.py.

GitLab drops a result without a place in a file, so every result has one.
"""

from __future__ import annotations

import json

from .. import lvef, verdicts
from ..classes import (
    ACCESS_GUARD,
    LOCK_BYPASS,
    OPERATOR,
    RESET_LEAK,
    RTL_BUGS,
    TEMPORAL,
    TITLES,
)
from .evidence import Evidence, Place, triggers_of, written_covers
from .failure import LIMIT, NOT_MET, UNDECIDED, UNSUPPORTED, class_of, criteria

SCHEMA_URI = "https://json.schemastore.org/sarif-2.1.0.json"
HOME = "https://github.com/lemma-silicon/lemma-gate"
CWES = {
    "1262": "Improper Access Control for Register Interface",
    "1271": "Uninitialized Value on Reset for Registers Holding Security Settings",
    "1280": "Access Control Check Implemented After Asset is Accessed",
}
_GAPS = {
    OPERATOR: ("a changed operator, condition or constant", ""),
    TEMPORAL: ("a changed timing of one register or condition", ""),
    LOCK_BYPASS: ("a register write that ignores its lock", "1262"),
    ACCESS_GUARD: ("a missing or late access check", "1280"),
    RESET_LEAK: ("a register that keeps its value through reset", "1271"),
    **{name: (text[0].lower() + text[1:], "") for name, (_, text) in TITLES.items()
       if name in RTL_BUGS},
}  # fmt: skip
_RULES = {
    "LG-UNSOUND": ("AssertionViolated", "An assertion that the design violates", "error"),
    "LG-VACUOUS": ("PropertyNotReached", "A cover or a trigger that cannot be reached", "error"),
    "LG-LINT": ("LintMessage", "A message of Verilator with every warning on", "error"),
    "LG-PORTABILITY": ("NotPortable", "A property that commercial tools may not accept", "error"),
    "LG-PORT-ONLY": ("NotPortOnly", "A checker that reads more than the ports", "error"),
    "LG-GATE": ("CriterionNotMet", "A criterion of the assessment is not met", "error"),
    "LG-INCOMPLETE": (
        "CheckNotFinished",
        "A limit of the runner ended a check, so it has no "
        "result. This says nothing about the design",
        "none",
    ),
    "LG-INCONCLUSIVE": (
        "NotDecided",
        "The checks ended, and too much is undecided to judge",
        "none",
    ),
    "LG-UNSUPPORTED": ("NotSupported", "The open-source tools cannot read this", "none"),
}


def render(evidence: Evidence) -> str:
    results = [*_gate(evidence), *_gaps(evidence)]
    used = sorted({r["ruleId"] for r in results})
    rules = [_rule(name) for name in used]
    for result in results:
        result["ruleIndex"] = used.index(result["ruleId"])
    attestation = evidence.attestation
    run = {
        "tool": {
            "driver": {
                "name": "lemma-gate",
                "organization": "Lemma Silicon",
                "version": evidence.version,
                "semanticVersion": evidence.version,
                "informationUri": HOME,
                "rules": rules,
                "supportedTaxonomies": [{"name": "CWE", "index": 0}],
            }
        },
        "automationDetails": {"id": f"lemma-gate/{evidence.top}/"},
        "invocations": [_invocation(evidence, results)],
        "originalUriBaseIds": {
            "SRCROOT": {"description": {"text": "The root of the repository that was checked."}}
        },
        "taxonomies": [
            {
                "name": "CWE",
                "organization": "MITRE",
                "informationUri": "https://cwe.mitre.org/",
                "shortDescription": {"text": "Common Weakness Enumeration"},
                "taxa": [
                    {"id": number, "shortDescription": {"text": title},
                     "helpUri": f"https://cwe.mitre.org/data/definitions/{number}.html"}
                    for number, title in sorted(CWES.items())
                ],
            }
        ],
        "columnKind": "unicodeCodePoints",
        "results": results,
        "properties": {
            "verdict": attestation["verdict"],
            "disposition": attestation.get("disposition"),
            "attestation_sha256": attestation["attestation_sha256"],
            "failed_stages": attestation["failed_stages"],
        },
    }  # fmt: skip
    data = {"$schema": SCHEMA_URI, "version": "2.1.0", "runs": [run]}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _invocation(evidence: Evidence, results: list[dict]) -> dict:
    """``executionSuccessful`` is about the run of the tool, not about what it found."""
    ended = [r for r in results if r["ruleId"] == "LG-INCOMPLETE"]
    found: dict = {"executionSuccessful": "stopped" not in evidence.attestation}
    if ended:
        found["toolExecutionNotifications"] = [
            {"descriptor": {"id": LIMIT}, "level": "warning", "message": r["message"]}
            for r in ended
        ]
    return found


def _rule(name: str) -> dict:
    if name in _RULES:
        title, text, level = _RULES[name]
        return {
            "id": name,
            "name": title,
            "shortDescription": {"text": text},
            "defaultConfiguration": {"level": level},
            "helpUri": f"{HOME}#readme",
        }
    fault = name.removeprefix("LG-GAP-").lower().replace("-", "_")
    text, cwe = _GAPS[fault]
    rule = {
        "id": name,
        "name": "SurvivingMutant",
        "shortDescription": {"text": f"Verification gap: no assertion notices {text}"},
        "fullDescription": {
            "text": "lemma-gate put this fault into a copy of the design. It changes an output "
            "for some input, and every assertion still holds. The RTL has no defect here; the "
            "assertions have a gap."
        },
        "defaultConfiguration": {"level": _level(fault)},
        "helpUri": f"{HOME}#readme",
        "properties": {"tags": ["verification-gap", *([f"cwe-{cwe}"] if cwe else [])]},
    }
    if cwe:
        rule["relationships"] = [
            {"target": {"id": cwe, "index": sorted(CWES).index(cwe),
                        "toolComponent": {"name": "CWE", "index": 0}},
             "kinds": ["relevant"]}
        ]  # fmt: skip
    return rule


_CLASS_OF_RULE = {
    "LG-INCOMPLETE": LIMIT, "LG-INCONCLUSIVE": UNDECIDED, "LG-UNSUPPORTED": UNSUPPORTED,
}  # fmt: skip
_RULE_OF_CLASS = {name: rule for rule, name in _CLASS_OF_RULE.items()}


def _level(fault: str) -> str:
    return "note" if fault == OPERATOR else "warning"


def _result(evidence: Evidence, rule: str, level: str, text: str, place: Place, key: str) -> dict:
    region = {"startLine": max(1, place.line), "startColumn": max(1, place.column)}
    return {
        "ruleId": rule,
        "level": level,
        "message": {"text": text},
        "locations": [
            {
                "physicalLocation": {
                    "artifactLocation": {
                        "uri": evidence.shown(place.file), "uriBaseId": "SRCROOT",
                    },
                    "region": region,
                }
            }
        ],
        "partialFingerprints": {"lemmaGate/v1": key},
        "properties": {"assessment_class": _CLASS_OF_RULE.get(rule, NOT_MET)},
    }  # fmt: skip


def _gate(evidence: Evidence) -> list[dict]:
    """The criteria that are not met, and the checks that have no result."""
    stages, found, rules = evidence.stages, [], criteria(evidence)
    told = set()  # the criteria that a finding stands for

    def add(rule: str, text: str, place: Place, key: str, criterion: str) -> None:
        told.add(criterion)
        result = _result(evidence, rule, "error", text, place, key)
        if rule in _CLASS_OF_RULE:
            result |= {"level": "none", "kind": "open"}
        found.append(result)

    def rule_of(criterion: str, usual: str) -> str:
        return _RULE_OF_CLASS.get(class_of(rules.get(criterion)), usual)

    seen = set()
    for run in ("rtl_strict", "rtl_with_sva"):
        for m in stages["lint"][run]["messages"]:
            # With the assertions attached, a warning about the RTL does not fail the gate.
            key = f"lint:{m['rule']}:{m['file']}:{m['line']}:{m['message']}"
            if key in seen or (run == "rtl_with_sva" and m["severity"] != "error"):
                continue
            seen.add(key)
            place = Place(m["file"], m["line"]) if m["file"] else evidence.fallback
            unread = m["rule"] == "UNSUPPORTED" and m["severity"] == "error"
            rule = "LG-UNSUPPORTED" if unread else "LG-LINT"
            text = f"Verilator {m['severity']} {m['rule']}: {m['message']}"
            add(rule, text, place, key, "static_checks")
    for f in stages["portability"]["findings"]:
        if f["severity"] == "error":
            add("LG-PORTABILITY", f"{f['rule']}: {f['message']}", Place(f["file"], f["line"]),
                f"portability:{f['rule']}:{f['file']}:{f['line']}", "static_checks")  # fmt: skip
    for problem in stages.get("port_only", {}).get("problems", []):
        add("LG-PORT-ONLY", problem, evidence.fallback, f"port-only:{problem}", "static_checks")
    for failure in stages["soundness"].get("failures", []):
        name = failure["assertion"]
        if f"unsound:{name}" not in seen:
            seen.add(f"unsound:{name}")
            place = evidence.place(name, failure["location"])
            text = f"The design violates '{name}' at step {failure['step']}."
            add("LG-UNSOUND", text, place, f"unsound:{name}", "assertions_hold")
    for name in stages["soundness"].get("unproven", []):
        add("LG-INCOMPLETE", f"The proof of '{name}' did not end in the time limit. There is no "
            "counterexample and no unbounded proof.",
            evidence.place(name), f"unproven:{name}", "assertions_hold")  # fmt: skip
    vacuity = stages["non_vacuity"]
    if (rule := rule_of("assertions_exercised", "LG-VACUOUS")) == "LG-VACUOUS":
        covers = {n: r for n, r in vacuity.get("covers", {}).items()
                  if n not in vacuity.get("known_unreached", [])}  # fmt: skip
        for name, reached in {**written_covers(covers), **triggers_of(covers)}.items():
            if not reached:
                add(rule, f"'{name}' cannot be reached, so it shows nothing.",
                    evidence.place(name), f"vacuous:{name}", "assertions_exercised")  # fmt: skip
    for reason in stages["mutation"].get("reasons", []):
        split = "held_out" if "held_out" in reason else "tuning"
        add(rule_of(f"{split}_effectiveness", "LG-GATE"), f"Mutation grading: {reason}.",
            evidence.fallback, f"mutation:{reason}", f"{split}_effectiveness")  # fmt: skip
    # What is left: a stage that ended early, and the rules of the policy.
    for name, criterion in rules.items():
        if name in told or criterion["result"] in (lvef.MET, lvef.NOT_EVALUATED):
            continue
        add(rule_of(name, "LG-GATE"), f"{criterion['requirement']}: {criterion['measured']}",
            evidence.fallback, f"criterion:{name}", name)  # fmt: skip
    return found


def _gaps(evidence: Evidence) -> list[dict]:
    """The mutants that survived. An undecided one asks for a review and is no finding."""
    found = []
    for split, score in evidence.splits():
        for mutant in score["mutants"]:
            if mutant["class"] not in verdicts.OPEN:
                continue
            fault = mutant.get("fault_class", OPERATOR)
            real = verdicts.real(mutant)
            change = f"`{mutant['original']}` -> `{mutant['replacement'] or '(removed)'}`"
            text = (
                f"Verification gap, not a defect of the RTL: no assertion notices the change "
                f"{change}, which can be seen at the ports."
                if real
                else f"Undecided: no assertion notices the change {change}, and it is not known "
                "whether it can be seen at the ports."
            )
            result = _result(
                evidence, f"LG-GAP-{fault.upper().replace('_', '-')}",
                _level(fault) if real else "none", text,
                Place(mutant["file"], mutant["line"], mutant["column"]), f"mutant:{mutant['id']}",
            )  # fmt: skip
            if not real:
                result["kind"] = "review"
                result["properties"]["assessment_class"] = UNDECIDED
            elif lvef.unfinished(mutant):
                result |= {"kind": "open", "level": "none"}
                result["message"] = {
                    "text": "Not finished: the solver ended before it had checked "
                    f"every assertion against the change {change}."
                }
                result["properties"]["assessment_class"] = LIMIT
            else:
                result["properties"]["assessment_class"] = "VERIFICATION_GAP"
            result["properties"] |= {
                "mutant": mutant["id"], "split": split, "class": mutant["class"],
                "operator": mutant["operator"],
                **{k: mutant[k] for k in ("ast_kind", "rule_id") if k in mutant},
            }  # fmt: skip
            found.append(result)
    return found
