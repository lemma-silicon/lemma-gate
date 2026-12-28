"""verif_plan.json: which requirement of the specification becomes which property."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from lemma_gate.config import REQUIREMENT_ID

CATEGORIES = ("reset", "handshake", "error_integrity", "data", "liveness_cover")
REQUIRED = {"reset", "handshake", "error_integrity", "liveness_cover"}
_ITEM = {"id": str, "category": str, "requirement": str, "source": str, "properties": list}


class PlanError(ValueError):
    """The plan does not have the agreed form."""


def parse(text: str, wanted: Iterable[str] = (), tagged: bool = False) -> dict[str, Any]:
    """Read the plan from the first JSON block of an answer and check it. ``wanted`` are the ids of
    the requirements in lemma.yaml, and with ``tagged`` each id has to fit into a tag."""
    block = re.search(r"```json\s*\n(.*?)```", text, re.DOTALL)
    try:
        plan = json.loads(block[1] if block else text)
    except json.JSONDecodeError as error:
        raise PlanError(f"the plan is not JSON: {error}") from error
    if not isinstance(plan, dict) or not isinstance(plan.get("obligations"), list):
        raise PlanError("the plan must be an object with a list 'obligations'")
    seen: set[str] = set()
    for item in plan["obligations"]:
        if not isinstance(item, dict) or set(item) != set(_ITEM):
            raise PlanError(f"an obligation must have exactly these keys: {sorted(_ITEM)}")
        for key, kind in _ITEM.items():
            if not isinstance(item[key], kind) or not item[key]:
                raise PlanError(f"obligation {item.get('id')!r}: '{key}' is empty or has no {kind}")
        if item["category"] not in CATEGORIES:
            raise PlanError(f"obligation {item['id']}: unknown category {item['category']!r}")
        if not all(isinstance(p, str) and re.fullmatch(r"[ac]_\w+", p) for p in item["properties"]):
            raise PlanError(f"obligation {item['id']}: properties are named a_... or c_...")
        if item["id"] in seen:
            raise PlanError(f"obligation {item['id']} appears twice")
        seen.add(item["id"])
    if left := [name for name in wanted if name not in seen]:
        raise PlanError(f"the plan has no obligation with the id {left[0]!r}")
    if tagged and (odd := [i for i in seen if not re.fullmatch(REQUIREMENT_ID, i)]):
        raise PlanError(f"{odd[0]!r} is no id: use letters, digits, '-', '_' and '.'")
    missing = REQUIRED - {item["category"] for item in plan["obligations"]}
    if missing:
        raise PlanError(f"the plan has no obligation for: {', '.join(sorted(missing))}")
    return plan


def trace(plan: dict, labels: set[str], tagged: dict[str, set[str]] | None = None) -> dict:
    """Compare the plan with the properties that were sealed. ``tagged`` is {id: the assertions
    that name it in a tag}, which counts as much as a label that the plan announced."""
    tagged = tagged or {}
    planned = {p for item in plan["obligations"] for p in item["properties"]}
    planned = planned.union(*tagged.values())

    def covered(item: dict) -> bool:
        return bool({*item["properties"], *tagged.get(item["id"], ())} & labels)

    return {
        "obligations": len(plan["obligations"]),
        "covered": [i["id"] for i in plan["obligations"] if covered(i)],
        "open": [i["id"] for i in plan["obligations"] if not covered(i)],
        "unplanned_properties": sorted(labels - planned),
    }
