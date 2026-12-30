"""The content of an in-toto statement about one attestation: a predicate for LVEF 2.0.

An in-toto statement has a subject, here the hash of ``attestation.json``, and a predicate that says
something about it. The predicate is short, so that a person who verifies a signature sees at once
what was measured. The whole record is the signed file itself.

lemma-gate signs nothing. In GitHub Actions ``actions/attest`` puts the predicate into a statement
and signs it with the identity of the workflow, see .github/workflows/ci.yml. What such a signature
shows is who ran the grade, where and on which commit. It does not make a result better.
"""

import json

from .. import lvef
from ..report import DIGEST, SEMANTIC_MODEL, TELEMETRY, cross_host_digest
from .evidence import Evidence, InteropError

TYPE = "https://github.com/lemma-silicon/lemma-gate/blob/main/docs/LVEF_v2_0.md"
NAME = "lvef_predicate.json"
RATES = (
    "killed", "total", "raw_kill_rate", "certified_kill_rate", "effective_kill_rate",
    "proven_equivalent_design", "assumption_masked", "certified_escapes", "undecided_effort",
    "equiv_undecided", "killed_sim",
)  # fmt: skip


def predicate(evidence: Evidence) -> dict:
    a = evidence.attestation
    if not lvef.is_record(a):
        raise InteropError("the attestation is no LVEF record, so there is no predicate for it")
    mutation = a["stages"]["mutation"]
    splits = {name: mutation[name] for name in ("tuning", "held_out") if name in mutation}
    points = a["disposition_basis"]["open_points"]
    return {
        "schema_version": a["schema_version"],
        "design": a["top"],
        "disposition": a["disposition"],
        "disposition_shown": lvef.label(a),
        "verdict": a["verdict"],
        "policy": {k: a["acceptance_policy"].get(k) for k in ("name", "version", "profile")},
        "assessment_mode": a["dimensions"]["assessment_mode"],
        "kill_rates": {
            name: {k: score[k] for k in RATES if k in score} for name, score in splits.items()
        },
        "commitments": mutation.get("commitments", {}),
        "open_points": [{k: p[k] for k in ("kind", "severity", "count") if k in p} for p in points],
        "tools": a["tools"],
        "digests": {
            "record": a[DIGEST],
            "cross_host": cross_host_digest(a),
        },
        "measured": a.get(TELEMETRY),
        "decision_support": a["decision_support"],
        **{k: a[k] for k in (SEMANTIC_MODEL,) if k in a},  # since 1.1.1
    }


def render(evidence: Evidence) -> str:
    return json.dumps(predicate(evidence), indent=2, sort_keys=True) + "\n"
