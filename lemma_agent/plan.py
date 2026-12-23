"""verif_plan.json: which requirement of the specification becomes which property."""

from __future__ import annotations

import json
import re
from typing import Any

CATEGORIES = ("reset", "handshake", "error_integrity", "data", "liveness_cover")
REQUIRED = {"reset", "handshake", "error_integrity", "liveness_cover"}
_ITEM = {"id": str, "category": str, "requirement": str, "source": str, "properties": list}


class PlanError(ValueError):
    """The plan does not have the agreed form."""


def parse(text: str) -> dict[str, Any]:
    """Read the plan from the first JSON block of an answer and check it."""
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
    missing = REQUIRED - {item["category"] for item in plan["obligations"]}
    if missing:
        raise PlanError(f"the plan has no obligation for: {', '.join(sorted(missing))}")
    return plan


def trace(plan: dict, labels: set[str]) -> dict:
    """Compare the plan with the properties that were sealed."""
    planned = {p for item in plan["obligations"] for p in item["properties"]}
    return {
        "obligations": len(plan["obligations"]),
        "covered": [i["id"] for i in plan["obligations"] if set(i["properties"]) & labels],
        "open": [i["id"] for i in plan["obligations"] if not set(i["properties"]) & labels],
        "unplanned_properties": sorted(labels - planned),
    }
