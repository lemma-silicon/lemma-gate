"""Assertions and mutants in the hierarchy of UCIS, the coverage standard of Accellera.

``ucis_bridge.xml`` follows the XML interchange format of UCIS 1.0:

- each assertion is an ``assertion`` with a pass, a fail and a cover bin;
- each fault class of a split is a ``coverpoint``, and each mutant is one bin of it. The bin is
  hit if an assertion killed the mutant. A mutant that is proven equivalent is an ``ignore`` bin,
  so the coverage of the coverpoint is the effective kill rate.

``ucis_bridge.json`` holds the same hierarchy for scripts. No vendor tool has read either file,
see docs/COMMERCIAL_BRIDGE.md.
"""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from datetime import UTC, datetime

from .. import verdicts
from .evidence import Evidence, clean, triggers_of, written_covers

NOTICE = (
    "UCIS-aligned export of lemma-gate. It follows the XML interchange format of UCIS 1.0. It "
    "was not read by a commercial tool. A mutation bin is a fault that lemma-gate made, not a "
    "covergroup of the design."
)
SCHEMA = "lemma-gate/ucis-bridge/v1"


def render(evidence: Evidence) -> dict[str, str]:
    tree = hierarchy(evidence)
    text = json.dumps(tree, indent=2, ensure_ascii=False) + "\n"
    return {"ucis_bridge.xml": _xml(evidence, tree), "ucis_bridge.json": text}


def hierarchy(evidence: Evidence) -> dict:
    stages = evidence.stages
    sound, covers = stages["soundness"], stages["non_vacuity"].get("covers", {})
    failed = {f["assertion"] for f in sound.get("failures", [])}
    unproven, triggers = set(sound.get("unproven", [])), triggers_of(covers)
    assertions = []
    for name in sorted({*sound.get("assertions", []), *failed}):
        place = evidence.place(name)
        assertions.append(
            {
                "name": name, "kind": "assert", "file": evidence.shown(place.file),
                "line": place.line, "failed": name in failed,
                "proven": sound["status"] != "NOT_RUN" and name not in failed | unproven,
                "trigger_reached": triggers.get(name),
            }
        )  # fmt: skip
    for name, reached in sorted(written_covers(covers).items()):
        place = evidence.place(name)
        assertions.append(
            {"name": name, "kind": "cover", "file": evidence.shown(place.file), "line": place.line,
             "reached": reached}
        )  # fmt: skip
    groups = []
    for split, score in evidence.splits():
        points: dict[str, list[dict]] = {}
        for m in score["mutants"]:
            points.setdefault(m.get("fault_class", "operator"), []).append(
                {
                    "name": m["id"], "file": evidence.shown(m["file"]), "line": m["line"],
                    "hit": m["class"] in verdicts.KILLS,
                    "ignored": m["class"] in (verdicts.EQUIVALENT, verdicts.DESIGN),
                    "class": m["class"], "change": f"{m['original']} -> {m['replacement']}",
                }
            )  # fmt: skip
        groups.append(
            {
                "name": f"mutation_{split}",
                "raw_kill_rate": score["raw_kill_rate"],
                "effective_kill_rate": score["effective_kill_rate"],
                **(
                    {"certified_kill_rate": score["certified_kill_rate"]}
                    if verdicts.is_certified(score)
                    else {}
                ),
                "confidence_intervals": score.get("confidence_intervals", {}),
                **({"intervals_are_of": "the sampled classes"} if "sampled" in score else {}),
                "coverpoints": [
                    {"name": name, "bins": bins, "coverage": _coverage(bins)}
                    for name, bins in sorted(points.items())
                ],
            }
        )
    return {
        "schema": SCHEMA,
        "notice": NOTICE,
        "ucis_version": "1.0",
        "design": evidence.top,
        "verdict": evidence.attestation["verdict"],
        "attestation_sha256": evidence.attestation["attestation_sha256"],
        "tool": {"name": "lemma-gate", "version": evidence.version},
        "assertions": assertions,
        "covergroups": groups,
    }


def _coverage(bins: list[dict]) -> float | None:
    """Hit bins over the bins that count, or None if all are ignored."""
    counted = [b for b in bins if not b["ignored"]]
    return round(sum(b["hit"] for b in counted) / len(counted), 4) if counted else None


# ------------------------------------------------------------------------------ XML


def _xml(evidence: Evidence, tree: dict) -> str:
    items = [*tree["assertions"], *(b for g in tree["covergroups"] for p in g["coverpoints"]
                                    for b in p["bins"])]  # fmt: skip
    top = evidence.shown(evidence.fallback.file)
    files = {name: str(k) for k, name in enumerate(sorted({top, *(i["file"] for i in items)}), 1)}
    when = _time()
    root = ET.Element("UCIS", ucisVersion="1.0", writtenBy="lemma-gate", writtenTime=when)
    for name, number in files.items():
        ET.SubElement(root, "sourceFiles", fileName=clean(name), id=number)
    ET.SubElement(
        root, "historyNodes", historyNodeId="0", logicalName=f"lemma-gate {evidence.top}",
        kind="FORMAL", testStatus=_flag(tree["verdict"] == "PASS"), date=when,
        toolCategory="UCIS:Formal", ucisVersion="1.0", vendorId="LEMMA",
        vendorTool="lemma-gate", vendorToolVersion=evidence.version,
        comment=f"{NOTICE} attestation_sha256={tree['attestation_sha256']}",
    )  # fmt: skip
    instance = ET.SubElement(root, "instanceCoverages", name=evidence.top, key="0",
                             moduleName=evidence.top)  # fmt: skip
    _id(instance, "id", files[top], 1)
    if tree["assertions"]:
        coverage = ET.SubElement(instance, "assertionCoverage")
        for item in tree["assertions"]:
            _assertion(coverage, item)
    for group in tree["covergroups"]:
        _covergroup(instance, group, files, files[top], evidence.top)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _assertion(coverage: ET.Element, item: dict) -> None:
    node = ET.SubElement(coverage, "assertion", name=item["name"], assertionKind=item["kind"])
    if item["kind"] == "cover":
        _bin(node, "coverBin", item["reached"])
    else:
        if item["trigger_reached"] is not None:
            _bin(node, "coverBin", item["trigger_reached"])
        _bin(node, "passBin", item["proven"])
        _bin(node, "failBin", item["failed"])
    _attribute(node, "file", item["file"])
    _attribute(node, "line", item["line"])


def _covergroup(instance: ET.Element, group: dict, files: dict, top: str, module: str) -> None:
    coverage = ET.SubElement(instance, "covergroupCoverage")
    node = ET.SubElement(coverage, "cgInstance", name=group["name"], key="0")
    ET.SubElement(node, "options", per_instance="true")
    identity = ET.SubElement(node, "cgId", cgName=group["name"], moduleName=module)
    _id(identity, "cginstSourceId", top, 1)
    _id(identity, "cgSourceId", top, 1)
    for point in group["coverpoints"]:
        cross = ET.SubElement(node, "coverpoint", name=point["name"], key="0")
        ET.SubElement(cross, "options")
        for k, b in enumerate(point["bins"]):
            kind = "ignore" if b["ignored"] else "bins"
            item = ET.SubElement(cross, "coverpointBin", name=b["name"], key="0", type=kind)
            value = ET.SubElement(item, "range", {"from": str(k), "to": str(k)})
            ET.SubElement(value, "contents", coverageCount=str(int(b["hit"])))
            for key in ("class", "file", "line", "change"):
                _attribute(item, key, b[key])
        if point["coverage"] is not None:
            # A bin is ignored if the rate leaves it out, so this is the rate of the method.
            name = "certified" if "certified_kill_rate" in group else "effective"
            _attribute(cross, f"{name}_kill_rate", point["coverage"])
    _attribute(node, "raw_kill_rate", group["raw_kill_rate"])
    _attribute(node, "effective_kill_rate", group["effective_kill_rate"])
    if "certified_kill_rate" in group:
        _attribute(node, "certified_kill_rate", group["certified_kill_rate"])
    for name, interval in sorted(group["confidence_intervals"].items()):
        for key, value in interval.items():
            _attribute(node, f"{name}_{key}", value)


def _bin(parent: ET.Element, name: str, hit: bool) -> None:
    ET.SubElement(ET.SubElement(parent, name), "contents", coverageCount=str(int(hit)))


def _id(parent: ET.Element, name: str, file: str, line: int) -> None:
    ET.SubElement(parent, name, file=file, line=str(line), inlineCount="1")


def _attribute(parent: ET.Element, key: str, value: str | int | float) -> None:
    kind = {int: "int", float: "double"}.get(type(value), "str")
    ET.SubElement(parent, "userAttr", key=key, type=kind).text = clean(str(value))


def _flag(value: bool) -> str:
    return "true" if value else "false"


def _time() -> str:
    """UCIS asks for a time, and an attestation has none: SOURCE_DATE_EPOCH, or its zero.

    It is in UTC and has no time zone, because PyUCIS does not read one."""
    seconds = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%dT%H:%M:%S")
