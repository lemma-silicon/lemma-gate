"""Real records of LVEF 1.0, and the same after a change of their evidence.

The records are those of examples/portfolio, which lemma-gate 0.9.0 wrote. A test changes the
evidence, for example one fault whose check timed out, and lets lemma-gate judge it again. So no
test has to run a solver, and none has a record that is written by hand.
"""

import copy
import json
import re
from pathlib import Path

import jsonschema

from lemma_gate import __version__, equivalence, lvef, thresholds
from lemma_gate.classes import OPERATOR
from lemma_gate.config import Mutation
from lemma_gate.interop import Evidence
from lemma_gate.report import DIGEST, NOT_ISSUED, digest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/portfolio"
SAMPLES = sorted(SAMPLE.glob("**/attestation.json"))
OLDER = sorted(
    p for p in (ROOT / "benchmarks").glob("**/attestation*.json") if p.parent.name != "certified"
)  # fmt: skip
SCHEMA = jsonschema.Draft202012Validator(
    json.loads((ROOT / "schemas/lvef_1_0.schema.json").read_text())
)
TIMEOUT = {"outcome": "unresolved", "engine_status": "TIMEOUT", "class": equivalence.REAL}
ERROR = {**TIMEOUT, "engine_status": "ERROR"}
UNDECIDED = {"outcome": "survived", "engine_status": "PASS", "class": equivalence.UNDECIDED}
MISSED = {"outcome": "survived", "engine_status": "PASS", "class": equivalence.REAL}
# A release candidate has no tag and no image. So whatever names a tag or describes an image, such
# as the CI templates and the SBOM, still names the last release.
LAST_RELEASE = "0.9.0"
PUBLISHED = LAST_RELEASE if "rc" in __version__ else __version__


def without_version(page: str) -> str:
    """A page without the release of lemma-gate that drew it."""
    text, found = re.subn(r"lemma-gate \d+\.\d+\.\d+(rc\d+)?(?=\">|, lvef-)", "lemma-gate", page)
    assert found
    return text


def load(name: str = "axil_regs") -> dict:
    return json.loads((SAMPLE / name / "attestation.json").read_text())


def judged(record: dict, replay: str = "", **policy) -> dict:
    """The record with a new assessment of its evidence, under a policy with these changes."""
    rules = {**record["acceptance_policy"], **policy}
    replay = replay or record["dimensions"]["reproducibility_status"]
    dimensions = lvef.measure(record, rules["held_out_sha256"], replay)
    disposition, basis = lvef.decide(record, dimensions, rules)
    body = {**record, "acceptance_policy": rules, "dimensions": dimensions,
            "disposition": disposition, "disposition_basis": basis}  # fmt: skip
    return sealed(body)


def sealed(record: dict) -> dict:
    return {**record, DIGEST: digest(record)}


def with_faults(record: dict, change: dict, count: int, split: str = "held_out", **policy) -> dict:
    """The first ``count`` killed faults of a split get another result, and all is counted again."""
    record = copy.deepcopy(record)
    mutation = record["stages"]["mutation"]
    rows = mutation[split]["mutants"]
    killed = [row for row in rows if row["class"] == equivalence.KILLED]
    assert len(killed) >= count
    for row in killed[:count]:
        row |= {**change, "killed_by": []}
    if "fault_class" in change:  # a record without classes has none in any row
        for row in mutation["tuning"]["mutants"] + mutation["held_out"]["mutants"]:
            row.setdefault("fault_class", OPERATOR)
    mutation[split] |= equivalence.summarize(rows)
    rules = {**record["acceptance_policy"], **policy}
    reasons = []
    for name in ("tuning", "held_out"):
        least = rules[f"min_{name}_effectiveness"]
        mutation[name]["threshold"] = least
        settings = Mutation(method="bounded", threshold_basis=rules["basis"], strict_ci_gate=False)
        reasons += thresholds.shortfalls(name, mutation[name], settings, least, True)
    mutation |= {"reasons": reasons, "status": "FAIL" if reasons else "PASS"}
    record |= {"verdict": mutation["status"], "failed_stages": ["mutation"] * bool(reasons)}
    return judged(record, **policy)


def stopped(record: dict, kind: str, stage: str, detail: str) -> dict:
    """A run that a limit ended in ``stage``, with the stages before it as they were."""
    record = copy.deepcopy(record)
    names = ("lint", "portability", "soundness", "non_vacuity", "mutation")
    first = 0 if stage == "suite" else names.index(stage)
    for name in names[first:]:
        kept = {k: record["stages"][name][k] for k in ("waived", "findings")
                if k in record["stages"][name]}  # fmt: skip
        record["stages"][name] = {"status": "NOT_RUN", **kept}
    if stage == "suite":
        quiet = {"command": "", "exit_code": None, "messages": []}
        record["stages"]["lint"] |= {"rtl_strict": quiet, "rtl_with_sva": quiet}
    record |= {"verdict": NOT_ISSUED, "failed_stages": [*names[first:]],
               "stopped": {"kind": kind, "stage": stage, "detail": detail}}  # fmt: skip
    return judged(record)


def unproven(record: dict) -> dict:
    """One assertion whose proof reached its time limit. No fault is graded then."""
    record = copy.deepcopy(record)
    stages = record["stages"]
    name = stages["soundness"]["assertions"][0]
    stages["soundness"] |= {"status": "FAIL", "prove": "TIMEOUT", "unproven": [name],
                            "reasons": [f"no unbounded proof: {name}"]}  # fmt: skip
    stages["mutation"] = {"status": "NOT_RUN"}
    record |= {"verdict": "FAIL", "failed_stages": ["soundness", "mutation"]}
    return judged(record)


def violated(record: dict) -> dict:
    """One assertion that the design violates."""
    record = copy.deepcopy(record)
    stages = record["stages"]
    name = stages["soundness"]["assertions"][0]
    stages["soundness"] |= {
        "status": "FAIL", "bmc": "FAIL", "reasons": [f"bmc: FAIL {name} at step 4"],
        "failures": [{"mode": "bmc", "assertion": name, "location": "", "step": 4}],
    }  # fmt: skip
    stages["non_vacuity"], stages["mutation"] = {"status": "NOT_RUN"}, {"status": "NOT_RUN"}
    record |= {"verdict": "FAIL", "failed_stages": ["soundness", "non_vacuity", "mutation"]}
    return judged(record)


def without_assertions(record: dict) -> dict:
    record = copy.deepcopy(record)
    record["stages"]["soundness"] |= {
        "status": "FAIL", "assertions": [], "reasons": [lvef.NO_ASSERTION],
    }  # fmt: skip
    record["stages"]["mutation"] = {"status": "NOT_RUN"}
    record |= {"verdict": "FAIL", "failed_stages": ["soundness", "mutation"]}
    return judged(record)


def evidence(record: dict) -> Evidence:
    return Evidence(record, SAMPLE / "axil_regs")


def errors(record: dict) -> list[str]:
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}"[:300]
            for e in SCHEMA.iter_errors(record)]  # fmt: skip


def result(record: dict, name: str) -> str:
    return lvef.result_of(record, name)
