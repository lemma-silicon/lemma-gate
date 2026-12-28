"""Writes the reference cases of LVEF 2.0. Run it from the root: python conformance/make_cases.py

Each case is a small run that nobody has to believe: its faults are rows with a class, a statement
and a fault class, and nothing else. ``MUST`` beside each case was worked out by hand from the text
of docs/LVEF_v2_0.md. If the code does not agree with it, nothing is written.
"""

from __future__ import annotations

import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lemma_gate import conformance, lvef
from lemma_gate.config import Policy

FOLDER = Path(__file__).resolve().parent / "cases"
SIM, KILLED, LATE = "KILLED_SIM", "KILLED", "KILLED_LATE"
DESIGN, MASKED, PROTOCOL = "PROVEN_EQUIVALENT_DESIGN", "ASSUMPTION_MASKED", "EQUIVALENT_UNDER_PROTOCOL"  # noqa: E501  # fmt: skip
ESCAPE, EFFORT, UNDECIDED = "CERTIFIED_ESCAPE", "UNDECIDED_EFFORT", "EQUIV_UNDECIDED"
LOCK, TEMPORAL, OPERATOR = "cwe_1262_lock_bypass", "temporal", "operator"
OUTCOME = {SIM: "killed", KILLED: "killed", LATE: "killed", EFFORT: "unresolved"}
HASH = "5f0c" * 16


def faults(split: str, *groups: tuple) -> list[dict]:
    """Rows from (how many, class, fault class). Every third one shares a statement."""
    rows = []
    for count, kind, fault_class in groups:
        for _ in range(count):
            number = len(rows)
            row = {
                "id": f"{split[0]}{number:03d}", "class": kind, "fault_class": fault_class,
                "file": "dut.sv", "line": 10 + number, "statement": 1 + number - (number % 3 == 2),
                "outcome": OUTCOME.get(kind, "survived"),
            }  # fmt: skip
            if kind == EFFORT:
                row["equivalence"] = {"design": "FAIL"}
            if kind == MASKED:
                row["masked_by"] = [{"file": "dut_sva.sv", "line": 7, "name": "m_no_burst"}]
            rows.append(row)
    return rows


def evidence(tuning: list, held_out: list, classes=(OPERATOR,), **mutation) -> dict:
    """A run that got to the grade. Without ``population`` every fault was graded."""
    rows = [*tuning, *held_out]
    sizes = {c: sum(r["fault_class"] == c for r in rows) for c in classes}
    census = {
        "sampling": "equal", "census": True, "strict_coverage_classes": [],
        "gradable_at_most": sizes, "generated": len(rows), "in_scope": len(rows),
        "examined": len(rows), "graded": len(rows),
    }  # fmt: skip
    population = {**census, **mutation.pop("population", {})}
    if not population["census"]:
        whole = sum(population["gradable_at_most"].values())
        population |= {"generated": whole, "in_scope": whole}
    return {
        "top": "dut",
        "source": {"git_commit": "0" * 40, "git_dirty": False},
        "settings": {"mutated_files": ["dut.sv"]},
        "policy_source": {
            name: {"file": "lemma.yaml", "line": 1, "is_default": True} for name in asdict(Policy())
        },
        "stages": {
            "lint": {"status": "PASS", "rtl_strict": {"messages": []},
                     "rtl_with_sva": {"messages": []}},
            "portability": {"status": "PASS"},
            "soundness": {"status": "PASS", "bmc": "PASS", "prove": "PASS", "reasons": [],
                          "assertions": ["a_one", "a_two"], "failures": [], "unproven": []},
            "non_vacuity": {"status": "PASS", "covers": {"lemma_trigger_a_one": True},
                            "reasons": []},
            "mutation": {
                "method": "certified", "seed": 1, "salted": False, "fault_classes": list(classes),
                "generated": population["generated"], "drawn": len(rows), "stillborn": [],
                "inactive": [], "duplicates": [], "population": population,
                "commitments": {"tuning_sha256": HASH[::-1], "held_out_sha256": HASH},
                "tuning": {"mutants": tuning}, "held_out": {"mutants": held_out}, **mutation,
            },
        },
    }  # fmt: skip


def stopped_before(stage: str, **changes) -> dict:
    """A run that ended before the grade."""
    found = evidence([], [])
    stages = found["stages"]
    stages["mutation"] = {"status": "NOT_RUN"}
    if stage != "non_vacuity":
        stages["non_vacuity"] = {"status": "NOT_RUN"}
    stages[stage] |= changes
    return found


def policy(**changes) -> dict:
    values = {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(Policy()).items()}
    rules = {
        "min_tuning_effectiveness": 0.9, "min_held_out_effectiveness": 0.9, "basis": "certified",
        "require_lower_bound": True,
    }  # fmt: skip
    return {
        **values, **rules, "profile": None, "name": "reference", "declared_by_customer": True,
        **changes,
    }  # fmt: skip


GOOD = (faults("tuning", (18, SIM, OPERATOR), (2, KILLED, OPERATOR)),
        faults("held_out", (9, SIM, OPERATOR), (1, LATE, OPERATOR)))  # fmt: skip
SEEN = {"register": {"cnt_q": {"status": "observed"}, "state_q": {"status": "observed"}},
        "output": {"cnt_o": {"status": "observed"}}}  # fmt: skip


def with_everything(**changes) -> dict:
    """An open fault of each kind, a register that no assertion sees, and a known cover."""
    seen = {**SEEN, "register": {**SEEN["register"], "dbg_q": {"status": "not_reached"}}}
    found = evidence(
        faults("tuning", (27, SIM, OPERATOR), (1, ESCAPE, OPERATOR)),
        faults("held_out", (19, SIM, OPERATOR), (1, ESCAPE, LOCK)),
        (OPERATOR, LOCK), state_and_output_coverage=seen, **changes,
    )  # fmt: skip
    found["stages"]["non_vacuity"]["known_unreached"] = ["c_rollover"]
    return found


def requirements(**counts: int) -> dict:
    names = [name for name, count in counts.items() for _ in range(count)]
    every = {k: counts.get(k, 0) for k in ("PROVEN", "BOUNDED", "UNKNOWN", "MISSING")}
    return {
        "counts": every, "coverage": {"proven": every["PROVEN"], "of": len(names)},
        "requirements": [{"id": f"REQ-{n + 1}", "status": s} for n, s in enumerate(names)],
        "tags_without_requirement": [], "tags_without_assertion": [],
    }  # fmt: skip


def rate(split: str, name: str = "certified"):
    return lambda out: out["dimensions"]["assertion_effectiveness"][split][name]["rate"]


def result(criterion: str):
    return lambda out: next(c["result"] for c in out["disposition_basis"]["criteria"]
                            if c["id"] == criterion)  # fmt: skip


def held(*path: str):
    def read(out: dict):
        found = out["dimensions"]["assertion_effectiveness"]["held_out"]
        for key in path:
            found = found.get(key) if isinstance(found, dict) else None
        return found

    return read


SAMPLE = {"census": False, "gradable_at_most": {OPERATOR: 104}}


def sample(killed: int, missed: int, **population) -> dict:
    return evidence(
        faults("tuning", (killed, SIM, OPERATOR), (missed, ESCAPE, OPERATOR)),
        faults("held_out", (killed, SIM, OPERATOR), (missed, ESCAPE, OPERATOR)),
        population={**SAMPLE, **population},
    )  # fmt: skip


# name: (title, evidence, policy, replay, {what: (how to read it, the value by hand)})
CASES: dict[str, tuple] = {
    "01_census_criteria_met": (
        "Every fault was graded and killed. A census is a count and has no interval",
        evidence(*GOOD, state_and_output_coverage=SEEN), policy(), lvef.NOT_REPLAYED,
        {"label": "Criteria met", "rate": (rate("held_out"), 1.0),
         "no interval": (held("certified", "exact_95"), None),
         "risk": (lambda o: o["dimensions"]["assertion_effectiveness"]["family_wise"]
                  ["false_acceptance"], 0.0)},
    ),
    "02_blocking_and_advisory": (
        "Every criterion is met. One open point blocks, and three are advice",
        with_everything(), policy(), lvef.NOT_REPLAYED,
        {"label": "Conditional (1 blocking, 3 advisory)", "tuning": (rate("tuning"), 0.964286),
         "held out": (rate("held_out"), 0.95)},
    ),
    "03_only_advisory": (
        "The same evidence, and a policy that reviews no class of open faults",
        with_everything(), policy(review_open_faults=[], accept_advisory=True), lvef.NOT_REPLAYED,
        {"label": "Conditional (0 blocking, 3 advisory)"},
    ),
    "04_assumption_masked_stays": (
        "An assume property hides two faults of ten. They stay in the certified denominator",
        evidence(GOOD[0], faults("held_out", (8, SIM, OPERATOR), (2, MASKED, OPERATOR)),
                 state_and_output_coverage=SEEN), policy(), lvef.NOT_REPLAYED,
        {"label": "Review required", "certified": (rate("held_out"), 0.8),
         "effective": (rate("held_out", "effective"), 1.0)},
    ),
    "05_design_equivalent_leaves": (
        "Two faults of twelve change nothing for any environment. Only they leave the denominator",
        evidence(GOOD[0], faults("held_out", (9, SIM, OPERATOR), (1, ESCAPE, OPERATOR),
                                 (2, DESIGN, OPERATOR)), state_and_output_coverage=SEEN),
        policy(), lvef.NOT_REPLAYED,
        {"label": "Conditional (0 blocking, 1 advisory)", "certified": (rate("held_out"), 0.9),
         "raw": (rate("held_out", "raw"), 0.75)},
    ),
    "06_protocol_excuse_counts": (
        "A declared output qualifier excuses a fault. It is listed apart and counts as not noticed",
        evidence(GOOD[0], faults("held_out", (17, SIM, OPERATOR), (3, PROTOCOL, OPERATOR)),
                 state_and_output_coverage=SEEN), policy(), lvef.NOT_REPLAYED,
        {"label": "Review required", "certified": (rate("held_out"), 0.85)},
    ),
    "07_sample_below_its_bound": (
        "38 of 40 is 95 %. The bound for all 104 faults is 88 of 104, which is below 85 %",
        sample(38, 2),
        policy(min_tuning_effectiveness=0.85, min_held_out_effectiveness=0.85), lvef.NOT_REPLAYED,
        {"label": "Review required", "rate": (rate("held_out"), 0.95),
         "bound": (held("certified", "lower_bound", "low"), 0.846153),
         "level": (held("certified", "lower_bound", "confidence"), 0.975)},
    ),
    "08_sample_above_its_bound": (
        "The same sample with a threshold of 80 %",
        sample(38, 2),
        policy(min_tuning_effectiveness=0.8, min_held_out_effectiveness=0.8), lvef.NOT_REPLAYED,
        {"label": "Conditional (0 blocking, 1 advisory)",
         "result": (result("held_out_effectiveness"), "MET")},
    ),
    "09_equal_shares_bound_each_class": (
        "Two classes with equal shares of the draw. Each has a bound of its own, at half the level",
        evidence(faults("tuning", (15, SIM, OPERATOR), (15, SIM, TEMPORAL)),
                 faults("held_out", (15, SIM, OPERATOR), (14, SIM, TEMPORAL),
                        (1, ESCAPE, TEMPORAL)), (OPERATOR, TEMPORAL),
                 population={"census": False,
                             "gradable_at_most": {OPERATOR: 200, TEMPORAL: 30}}),
        policy(min_tuning_effectiveness=0.5, min_held_out_effectiveness=0.5), lvef.NOT_REPLAYED,
        {"rate": (rate("held_out"), 0.966667), "basis": (held("basis"), "SAMPLE")},
    ),
    "10_census_beside_a_sample": (
        "One class was graded in full, the other was sampled. The whole split estimates nothing",
        evidence(faults("tuning", (30, SIM, OPERATOR), (6, SIM, LOCK)),
                 faults("held_out", (30, SIM, OPERATOR), (5, SIM, LOCK), (1, ESCAPE, LOCK)),
                 (OPERATOR, LOCK), strict_coverage={"classes": [LOCK]},
                 population={"census": False, "sampling": "stratified",
                             "strict_coverage_classes": [LOCK],
                             "gradable_at_most": {OPERATOR: 90, LOCK: 12}}),
        policy(min_tuning_effectiveness=0.8, min_held_out_effectiveness=0.8), lvef.NOT_REPLAYED,
        {"basis": (held("basis"), "MIXED"), "no interval": (held("certified", "exact_95"), None),
         "census": (held("parts", "census", "certified", "rate"), 0.833333),
         "sample": (held("parts", "sample", "certified", "rate"), 1.0)},
    ),
    "11_sequential_run": (
        "The run stopped when its confidence sequence was clear. The bound holds at every stop",
        sample(48, 2, sampling="sequential", gradable_at_most={OPERATOR: 400}),
        policy(min_tuning_effectiveness=0.7, min_held_out_effectiveness=0.7), lvef.NOT_REPLAYED,
        {"method": (held("certified", "lower_bound", "method"), "confidence_sequence")},
    ),
    "12_effort_used_up": (
        "Two proofs used up their budget. With the best answer the rate would do: INCOMPLETE",
        evidence(GOOD[0], faults("held_out", (17, SIM, OPERATOR), (1, ESCAPE, OPERATOR),
                                 (2, EFFORT, OPERATOR)), state_and_output_coverage=SEEN),
        policy(), lvef.NOT_REPLAYED,
        {"label": "Incomplete", "rate": (rate("held_out"), 0.85),
         "result": (result("held_out_effectiveness"), "INCOMPLETE")},
    ),
    "13_effort_changes_nothing": (
        "One proof used up its budget, and no answer could lift the rate above the threshold",
        evidence(GOOD[0], faults("held_out", (7, SIM, OPERATOR), (2, ESCAPE, OPERATOR),
                                 (1, EFFORT, OPERATOR)), state_and_output_coverage=SEEN),
        policy(min_completeness=0.5, min_certainty=0.5), lvef.NOT_REPLAYED,
        {"label": "Review required", "result": (result("held_out_effectiveness"), "NOT_MET")},
    ),
    "14_stopped_by_the_clock": (
        "The wall clock ended the run. This says something about the machine, and not the design",
        {**stopped_before("non_vacuity", status="NOT_RUN"),
         "stopped": {"kind": "time_limit", "stage": "non_vacuity", "detail": "600 s are over"}},
        policy(), lvef.NOT_REPLAYED,
        {"label": "Incomplete", "result": (result("assertions_exercised"), "INCOMPLETE"),
         "not graded": (lambda o: o["dimensions"]["assertion_effectiveness"]["held_out"], None)},
    ),
    "15_assertion_is_false": (
        "An assertion has a counterexample on the design. No fault is graded",
        stopped_before("soundness", status="FAIL", bmc="FAIL", prove="NOT_RUN",
                       reasons=["a_two fails in cycle 4"],
                       failures=[{"assertion": "a_two"}]), policy(), lvef.NOT_REPLAYED,
        {"label": "Review required", "result": (result("assertions_hold"), "NOT_MET"),
         "exercised": (result("assertions_exercised"), "NOT_EVALUATED")},
    ),
    "16_statement_not_supported": (
        "The engine cannot read a statement of the suite",
        {**stopped_before("soundness", status="NOT_RUN"),
         "stopped": {"kind": "unsupported", "stage": "lint", "detail": "first_match is not read"}},
        policy(), lvef.NOT_REPLAYED,
        {"label": "Unsupported", "result": (result("static_checks"), "UNSUPPORTED")},
    ),
    "17_no_assertion": (
        "The suite has no assertion",
        stopped_before("soundness", status="FAIL", bmc="NOT_RUN", prove="NOT_RUN", assertions=[],
                       reasons=["the SVA files contain no concurrent assertion"]),
        policy(), lvef.NOT_REPLAYED, {"label": "Not assessed"},
    ),
    "18_predeclared_holdout": (
        "The declared hash is that of the held-out faults, and a secret salt chose them",
        evidence(*GOOD, salted=True, state_and_output_coverage=SEEN),
        policy(require_predeclared_holdout=True, held_out_sha256=HASH), lvef.IDENTICAL,
        {"label": "Criteria met",
         "mode": (lambda o: o["dimensions"]["assessment_mode"], "PREDECLARED_HOLDOUT")},
    ),
    "19_public_split_is_no_holdout": (
        "The hash was declared, and without a salt anybody can compute the split",
        evidence(*GOOD, state_and_output_coverage=SEEN),
        policy(require_predeclared_holdout=True, held_out_sha256=HASH), lvef.NOT_REPLAYED,
        {"label": "Review required", "result": (result("predeclared_holdout"), "NOT_MET")},
    ),
    "20_replay_differs": (
        "A second run gave another record, so the result cannot be trusted, whatever the rate is",
        evidence(*GOOD, state_and_output_coverage=SEEN), policy(), lvef.DIFFERENT,
        {"label": "Inconclusive", "result": (result("replay"), "INCONCLUSIVE")},
    ),
    "21_requirements": (
        "Three requirements of four are proven, and one has no assertion",
        {**evidence(*GOOD, state_and_output_coverage=SEEN),
         "requirement_traceability": requirements(PROVEN=3, MISSING=1)},
        policy(min_requirement_coverage=0.75), lvef.NOT_REPLAYED,
        {"label": "Conditional (1 blocking, 0 advisory)",
         "share": (lambda o: o["dimensions"]["requirement_traceability"]["percent"], 75.0)},
    ),
    "22_minimal_set": (
        "Nine easy faults and a hard one that escapes. The minimal set has two elements, one open",
        evidence(GOOD[0], faults("held_out", (9, SIM, OPERATOR), (1, ESCAPE, OPERATOR)),
                 state_and_output_coverage=SEEN), policy(), lvef.NOT_REPLAYED,
        {"certified": (rate("held_out"), 0.9),
         "elements": (held("minimal_set", "elements"), 2),
         "minimal": (held("minimal_set", "certified_rate"), 0.5)},
    ),
}  # fmt: skip
# Case 22: h000 is shown by test 1 alone, every other easy one by test 1 and more. h009 by test 9.
EASY = {f"h{n:03d}": [1, *range(2, 2 + n)] for n in range(9)}
CASES["22_minimal_set"][1]["stages"]["mutation"]["held_out"]["shown_by"] = {**EASY, "h009": [99]}


def main() -> None:
    made = {}
    for name, (title, given, rules, replay, must) in CASES.items():
        case = {"title": title, "evidence": given, "policy": rules, "replay": replay}
        out = conformance.run(case)
        for what, wanted in must.items():
            read, value = wanted if isinstance(wanted, tuple) else (lambda o: o["label"], wanted)
            if read(out) != value:
                raise SystemExit(f"{name}, {what}: {read(out)!r}, and by hand {value!r}")
        made[name] = {conformance.INPUT: case, conformance.EXPECTED: out}
    for name, files in made.items():
        (FOLDER / name).mkdir(parents=True, exist_ok=True)
        for file, content in files.items():
            (FOLDER / name / file).write_text(conformance.text(content), encoding="utf-8")
    print(f"{len(made)} cases in {FOLDER}")


if __name__ == "__main__":
    main()
