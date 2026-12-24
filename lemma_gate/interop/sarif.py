"""SARIF 2.1.0, for code scanning in GitHub, GitLab and Jenkins.

Two kinds of findings, and the text of each says which one it is:

- the gate failed: an assertion that the design violates, one without a proof, a lint message;
- a verification gap: a fault that was put into the design on purpose, that can be seen at the
  ports, and that no assertion noticed. This is not a defect of the RTL.

GitLab drops a result without a place in a file, so every result has one.
"""

from __future__ import annotations

import json

from ..classes import ACCESS_GUARD, LOCK_BYPASS, OPERATOR, RESET_LEAK, TEMPORAL
from .evidence import Evidence, Place, triggers_of, written_covers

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
}
_RULES = {
    "LG-UNSOUND": ("AssertionViolated", "An assertion that the design violates", "error"),
    "LG-UNPROVEN": ("AssertionNotProven", "An assertion without an unbounded proof", "error"),
    "LG-VACUOUS": ("PropertyNotReached", "A cover or a trigger that cannot be reached", "error"),
    "LG-LINT": ("LintMessage", "A message of Verilator with every warning on", "error"),
    "LG-PORTABILITY": ("NotPortable", "A property that commercial tools may not accept", "error"),
    "LG-PORT-ONLY": ("NotPortOnly", "A checker that reads more than the ports", "error"),
    "LG-GATE": ("GateFailed", "A stage of the gate failed", "error"),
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
        "invocations": [{"executionSuccessful": True}],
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
            "attestation_sha256": attestation["attestation_sha256"],
            "failed_stages": attestation["failed_stages"],
        },
    }  # fmt: skip
    data = {"$schema": SCHEMA_URI, "version": "2.1.0", "runs": [run]}
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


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
    }  # fmt: skip


def _gate(evidence: Evidence) -> list[dict]:
    """The findings that make the gate fail."""
    stages, found = evidence.stages, []

    def add(rule: str, text: str, place: Place, key: str) -> None:
        found.append(_result(evidence, rule, "error", text, place, key))

    seen = set()
    for run in ("rtl_strict", "rtl_with_sva"):
        for m in stages["lint"][run]["messages"]:
            # With the assertions attached, a warning about the RTL does not fail the gate.
            key = f"lint:{m['rule']}:{m['file']}:{m['line']}:{m['message']}"
            if key in seen or (run == "rtl_with_sva" and m["severity"] != "error"):
                continue
            seen.add(key)
            place = Place(m["file"], m["line"]) if m["file"] else evidence.fallback
            add("LG-LINT", f"Verilator {m['severity']} {m['rule']}: {m['message']}", place, key)
    for f in stages["portability"]["findings"]:
        if f["severity"] == "error":
            add("LG-PORTABILITY", f"{f['rule']}: {f['message']}", Place(f["file"], f["line"]),
                f"portability:{f['rule']}:{f['file']}:{f['line']}")  # fmt: skip
    for problem in stages.get("port_only", {}).get("problems", []):
        add("LG-PORT-ONLY", problem, evidence.fallback, f"port-only:{problem}")
    for failure in stages["soundness"].get("failures", []):
        name = failure["assertion"]
        if f"unsound:{name}" not in seen:
            seen.add(f"unsound:{name}")
            add("LG-UNSOUND", f"The design violates '{name}' at step {failure['step']}.",
                evidence.place(name, failure["location"]), f"unsound:{name}")  # fmt: skip
    for name in stages["soundness"].get("unproven", []):
        add("LG-UNPROVEN", f"'{name}' has no counterexample and no unbounded proof.",
            evidence.place(name), f"unproven:{name}")  # fmt: skip
    covers = stages["non_vacuity"].get("covers", {})
    for name, reached in {**written_covers(covers), **triggers_of(covers)}.items():
        if not reached:
            add("LG-VACUOUS", f"'{name}' cannot be reached, so it shows nothing.",
                evidence.place(name), f"vacuous:{name}")  # fmt: skip
    for reason in stages["mutation"].get("reasons", []):
        add("LG-GATE", f"Mutation grading: {reason}.", evidence.fallback, f"mutation:{reason}")
    if evidence.attestation["verdict"] != "PASS" and not found:
        for stage in evidence.attestation["failed_stages"]:
            reasons = "; ".join(stages[stage].get("reasons", [])) or stages[stage]["status"]
            add("LG-GATE", f"{stage}: {reasons}", evidence.fallback, f"stage:{stage}")
    return found


def _gaps(evidence: Evidence) -> list[dict]:
    """The mutants that survived. An undecided one asks for a review and is no finding."""
    found = []
    for split, score in evidence.splits():
        for mutant in score["mutants"]:
            if mutant["class"] not in ("SURVIVED_REAL", "EQUIV_UNDECIDED"):
                continue
            fault = mutant.get("fault_class", OPERATOR)
            real = mutant["class"] == "SURVIVED_REAL"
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
            result["properties"] = {
                "mutant": mutant["id"], "split": split, "class": mutant["class"],
                "operator": mutant["operator"],
            }  # fmt: skip
            found.append(result)
    return found
