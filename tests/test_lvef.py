"""LVEF 1.0: the dimensions, the dispositions, the policy and the schema of a record."""

import copy
import json
import math
import re

import pytest
import yaml
from records import (
    ERROR,
    MISSED,
    OLDER,
    ROOT,
    SAMPLES,
    TIMEOUT,
    UNDECIDED,
    errors,
    judged,
    load,
    result,
    sealed,
    stopped,
    unproven,
    violated,
    with_faults,
    without_assertions,
)  # fmt: skip

from lemma_gate import action_plan, executive, html_report, lvef, modes, report, scaling
from lemma_gate.classes import ACCESS_GUARD, CLASSES_1_0, LOCK_BYPASS, SECURITY, TEMPORAL
from lemma_gate.config import ConfigError, Policy
from lemma_gate.config import load as load_config
from lemma_gate.report import DIGEST, digest

METHOD = (ROOT / "docs/LVEF_v1_0.md").read_text()
NEW = set(lvef._CERTIFIED_ONLY)  # the settings that came with LVEF 2.0
IDS = [str(p.parent.relative_to(ROOT)) + ("/x64" if "x64" in p.name else "") for p in OLDER]


# ------------------------------------------------------------------ Real records


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.parent.name)
def test_a_real_record_is_valid_and_its_assessment_follows_from_its_evidence(path):
    record = json.loads(path.read_text())
    assert record["schema_version"] == "lvef-1.0" and record[DIGEST] == digest(record)
    assert errors(record) == []
    assert judged(record) == record
    assert record["disposition"] in lvef.DISPOSITIONS


@pytest.mark.parametrize("path", [*SAMPLES, *OLDER], ids=[p.parent.name for p in SAMPLES] + IDS)
def test_the_counts_of_every_record_add_up(path):
    """generated = completed + inconclusive + excluded, also for the records of older releases."""
    record = json.loads(path.read_text())
    dimensions = lvef.of(record)["dimensions"]
    scope, mutation = dimensions["catalogue_scope"], record["stages"]["mutation"]
    parts = [scope[k] for k in ("completed", "inconclusive", "excluded")]
    assert sum(parts) == scope["faults"]["generated"] == mutation["generated"]
    assert all(n >= 0 for n in scope["faults"]["excluded"].values())
    graded = mutation["tuning"]["total"] + mutation["held_out"]["total"]
    assert scope["completed"] + scope["inconclusive"] == graded == scope["faults"]["graded"]
    certain = dimensions["classification_certainty"]
    assert certain["undecided"] == scope["inconclusive"]
    done = dimensions["assessment_completeness"]
    assert done["declared"] == done["finished"] + sum(done["not_finished"].values()) == graded
    for split in lvef.SPLITS:
        score, rates = mutation[split], dimensions["assertion_effectiveness"][split]
        assert rates["raw"]["killed"] == rates["effective"]["killed"] == score["killed"]
        assert rates["raw"]["counted"] == score["total"]
        assert rates["effective"]["counted"] == score["total"] - score["proven_equivalent"]
        assert round(rates["effective"]["rate"], 4) == score["effective_kill_rate"]


@pytest.mark.parametrize("path", OLDER, ids=IDS)
def test_the_disposition_and_the_verdict_of_an_older_record_agree(path):
    """Reading one never changes it, and no report shows a disposition that it does not hold."""
    record = json.loads(path.read_text())
    before = copy.deepcopy(record)
    met = lvef.of(record)["disposition"] in (lvef.CRITERIA_MET, lvef.CONDITIONAL)
    assert met == (record["verdict"] == "PASS")
    text = report.render(record)
    assert record == before and "Disposition" not in text and not lvef.is_record(record)


# ------------------------------------------------------------------ Dimensions


def test_the_interval_is_the_formula_of_the_methodology():
    z = 1.959964
    for k, m in ((23, 23), (31, 36), (0, 7), (1, 2)):
        p = k / m
        half = z * math.sqrt(p * (1 - p) / m + z * z / (4 * m * m))
        low = (p + z * z / (2 * m) - half) / (1 + z * z / m)
        assert scaling.wilson(k, m)[0] == pytest.approx(max(low, 0), abs=1e-6)
    assert "23 of 23 is a rate of 100 % with the interval from 85.7 % to 100 %" in METHOD
    assert f"{scaling.wilson(23, 23)[0]:.1%}" == "85.7%"


def test_a_percentage_is_100_only_if_nothing_is_missing():
    assert lvef._percent(5, 5) == 100.0
    assert lvef._percent(999_999, 1_000_000) == 99.99
    assert lvef._percent(0, 5) == 0.0 and lvef._percent(0, 0) is None


def test_a_timeout_lowers_completeness_and_an_undecided_fault_lowers_certainty():
    late, vague = with_faults(load(), TIMEOUT, 1), with_faults(load(), UNDECIDED, 1)
    done = late["dimensions"]["assessment_completeness"]
    assert done["not_finished"] == {"time_limit": 1, "tool_error": 0, "no_result": 0}
    assert done["finished"] == done["declared"] - 1 and done["percent"] < 100
    assert late["dimensions"]["classification_certainty"]["undecided_check_not_finished"] == 1
    assert vague["dimensions"]["assessment_completeness"]["percent"] == 100
    certain = vague["dimensions"]["classification_certainty"]
    assert certain["undecided"] == certain["undecided_equivalence"] == 1
    failed = with_faults(load(), ERROR, 2)["dimensions"]["assessment_completeness"]
    assert failed["not_finished"]["tool_error"] == 2


def test_an_open_question_never_raises_a_rate():
    before = load()["dimensions"]["assertion_effectiveness"]["held_out"]
    for change in (TIMEOUT, ERROR, UNDECIDED, MISSED):
        after = with_faults(load(), change, 2)["dimensions"]["assertion_effectiveness"]["held_out"]
        for kind in ("raw", "effective"):
            assert after[kind]["counted"] == before[kind]["counted"]
            assert after[kind]["rate"] < before[kind]["rate"]


def test_a_mixed_split_has_intervals_for_its_parts_only():
    path = ROOT / "benchmarks/opentitan_xbar_main/strict/attestation.json"
    found = lvef.of(json.loads(path.read_text()))["dimensions"]["assertion_effectiveness"]
    for split in lvef.SPLITS:
        assert found[split]["basis"] == lvef.MIXED
        assert found[split]["raw"]["wilson_95"] is None
        for part in ("census", "sample"):
            assert found[split]["parts"][part]["raw"]["wilson_95"]["low"] > 0


@pytest.mark.parametrize(
    ("declared", "salted", "mode", "said"),
    [
        ("", True, lvef.DEVELOPMENT, "declares no hash"),
        ("0" * 64, True, lvef.DEVELOPMENT, "not the one that the policy declares"),
        ("right", False, lvef.DEVELOPMENT, "the split is public"),
        ("right", True, lvef.HOLDOUT, "a secret salt chose it"),
    ],
)
def test_a_holdout_needs_the_right_hash_and_a_secret_split(declared, salted, mode, said):
    record = load()
    mutation = record["stages"]["mutation"]
    mutation["salted"] = record["catalogue_settings"]["salted"] = salted
    if declared == "right":
        declared = mutation["commitments"]["held_out_sha256"]
    found = judged(record, held_out_sha256=declared)
    assert found["dimensions"]["assessment_mode"] == mode
    assert said in found["dimensions"]["assessment_mode_basis"]
    assert errors(found) == []
    if declared:
        met = result(found, "predeclared_holdout") == lvef.MET
        assert met == (mode == lvef.HOLDOUT)
        assert met or found["disposition"] == lvef.REVIEW_REQUIRED


# ---------------------------------------------------------------- Dispositions


def set_aside(record: dict) -> dict:
    """One statement of the suite was taken out by name, as ``suite.set_aside`` says."""
    count = len(record["stages"]["soundness"]["assertions"])
    record["suite"] = {
        "assertions_checked": count, "assertions_written": count + 1, "assumptions": 0,
        "covers": 0, "defines": [], "free_signals": [], "macros_expanded": False,
        "inline": {"assertions": {}, "not_in_this_configuration": []},
        "set_aside": [{"directive": "assert", "file": "sva/axil_regs_sva.sv", "line": 1,
                       "name": "a_live", "reason": "it asks for something in the end"}],
    }  # fmt: skip
    return judged(record)


CASES = {
    "met": (load, lvef.CRITERIA_MET),
    "a statement is set aside": (lambda: set_aside(load()), lvef.CONDITIONAL),
    "one timeout, and the rate is met": (
        lambda: with_faults(load(), TIMEOUT, 1), lvef.CONDITIONAL),
    "one undecided, and the rate is met": (
        lambda: with_faults(load(), UNDECIDED, 1), lvef.CONDITIONAL),
    "an open fault of a security class": (
        lambda: with_faults(load(), {**MISSED, "fault_class": LOCK_BYPASS}, 1), lvef.CONDITIONAL),
    "faults that nothing notices": (
        lambda: with_faults(load(), MISSED, 8), lvef.REVIEW_REQUIRED),
    "an assertion is false": (lambda: violated(load()), lvef.REVIEW_REQUIRED),
    "timeouts that could be kills": (lambda: with_faults(load(), TIMEOUT, 8), lvef.INCOMPLETE),
    "solver errors that could be kills": (lambda: with_faults(load(), ERROR, 8), lvef.INCOMPLETE),
    "no unbounded proof": (lambda: unproven(load()), lvef.INCOMPLETE),
    "out of memory while grading": (
        lambda: stopped(load(), "memory_limit", "mutation", "8 GB are not enough"),
        lvef.INCOMPLETE),
    "out of memory in the proof": (
        lambda: stopped(load(), "memory_limit", "soundness", "8 GB are not enough"),
        lvef.INCOMPLETE),
    "undecided faults that could be equivalent": (
        lambda: with_faults(load(), UNDECIDED, 8), lvef.INCONCLUSIVE),
    "a replay that differs": (
        lambda: judged(load(), replay=lvef.DIFFERENT), lvef.INCONCLUSIVE),
    "a property that the engine cannot read": (
        lambda: stopped(load(), "unsupported", "suite", "a_x: liveness"), lvef.UNSUPPORTED),
    "no assertion": (lambda: without_assertions(load()), lvef.NOT_ASSESSED),
}  # fmt: skip


@pytest.mark.parametrize("case", CASES)
def test_each_situation_has_its_disposition(case):
    make, wanted = CASES[case]
    record = make()
    assert record["disposition"] == wanted
    assert record["disposition_basis"]["meaning"] == lvef.MEANING[wanted]
    assert errors(record) == []


def test_every_disposition_is_reached_by_a_case_and_explained_in_the_methodology():
    assert {wanted for _, wanted in CASES.values()} == set(lvef.DISPOSITIONS)
    for name in (*lvef.DISPOSITIONS, lvef.MET, lvef.NOT_MET, lvef.NOT_EVALUATED, lvef.DEVELOPMENT,
                 lvef.HOLDOUT, lvef.IDENTICAL, lvef.DIFFERENT, lvef.NOT_REPLAYED, lvef.SAMPLE,
                 lvef.CENSUS, lvef.MIXED, *lvef.KEYS):  # fmt: skip
        assert f"`{name}`" in METHOD, name


def test_what_is_certainly_not_met_is_said_before_what_is_unfinished():
    """With 12 more misses, one timeout cannot save the rate."""
    record = with_faults(with_faults(load(), MISSED, 12), TIMEOUT, 1, min_completeness=1.0)
    assert result(record, "completeness") == lvef.INCOMPLETE
    assert result(record, "held_out_effectiveness") == lvef.NOT_MET
    assert record["disposition"] == lvef.REVIEW_REQUIRED


def test_a_runner_limit_is_never_a_criterion_that_is_not_met():
    for case in ("timeouts that could be kills", "solver errors that could be kills",
                 "no unbounded proof", "out of memory while grading"):  # fmt: skip
        criteria = CASES[case][0]()["disposition_basis"]["criteria"]
        assert lvef.NOT_MET not in {c["result"] for c in criteria}, case


def test_the_policy_moves_the_disposition_and_not_the_measurement():
    record = with_faults(load(), MISSED, 2)
    strict = judged(record, min_held_out_effectiveness=1.0)
    loose = judged(record, min_held_out_effectiveness=0.1)
    assert strict["dimensions"] == loose["dimensions"]
    assert (strict["disposition"], loose["disposition"]) == (
        lvef.REVIEW_REQUIRED, lvef.CRITERIA_MET,
    )  # fmt: skip
    timeouts = with_faults(load(), TIMEOUT, 1)
    assert judged(timeouts, min_completeness=1.0)["disposition"] == lvef.INCOMPLETE
    vague = with_faults(load(), UNDECIDED, 1)
    assert judged(vague, min_certainty=1.0)["disposition"] == lvef.INCONCLUSIVE
    missing = judged(load(), replay=lvef.NOT_REPLAYED, require_replay=True)
    assert missing["disposition"] == lvef.INCOMPLETE


def test_one_open_point_is_not_a_plural():
    for case, one in (("one timeout, and the rate is met", "1 fault check ended"),
                      ("one undecided, and the rate is met", "1 fault may or may not"),
                      ("an open fault of a security class", "1 open fault of a class"),
                      ("a statement is set aside", "1 statement of the suite was")):  # fmt: skip
        (point,) = CASES[case][0]()["disposition_basis"]["open_points"]
        assert f"{point['count']} {point['text']}".startswith(one)
    (point,) = with_faults(load(), TIMEOUT, 2)["disposition_basis"]["open_points"]
    assert point["count"] == 2 and point["text"].startswith("fault checks")


def test_each_criterion_says_who_set_it():
    criteria = load()["disposition_basis"]["criteria"]
    assert [c["id"] for c in criteria if c["set_by"] == "method"] == [
        "static_checks", "assertions_hold", "assertions_exercised",
    ]  # fmt: skip
    assert {c["set_by"] for c in criteria} == {"method", "policy"}


# ----------------------------------------------------------------------- Schema


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.update(disposition="PASS"),
        lambda r: r.update(schema_version="lvef-1.1"),
        lambda r: r["dimensions"].update(score=97),
        lambda r: r["dimensions"].update(grade="A"),
        lambda r: r["dimensions"]["assessment_completeness"].update(percent=101),
        lambda r: r["dimensions"].pop("catalogue_scope"),
        lambda r: r["disposition_basis"]["criteria"][0].update(result="NOT_MET"),
        lambda r: r["disposition_basis"]["open_points"].append(
            {"kind": "audit_finding", "count": 1, "text": "x"}),
        lambda r: r["dimensions"].update(assessment_mode="PREDECLARED_HOLDOUT"),
        lambda r: r.update(verdict="NOT_ISSUED"),
        lambda r: r.pop("acceptance_policy"),
        lambda r: r["acceptance_policy"].pop("declared_by_customer"),
    ],
)  # fmt: skip
def test_the_schema_refuses_a_record_that_contradicts_itself(change):
    record = load()
    assert errors(record) == []
    change(record)
    assert errors(record)


def test_the_schema_knows_the_words_of_the_code():
    schema = json.loads((ROOT / "schemas/lvef_1_0.schema.json").read_text())
    assert schema["properties"]["disposition"]["enum"] == list(lvef.DISPOSITIONS)
    assert set(lvef.KEYS) - {"stopped"} <= set(schema["required"])
    policy = schema["$defs"]["policy"]["properties"]
    assert set(policy) == {*Policy.__dataclass_fields__, "declared_by_customer"} - NEW
    assert schema["$defs"]["policy"]["properties"]["review_open_faults"]["items"]["enum"] == list(
        CLASSES_1_0
    )


# ----------------------------------------------------------------------- Policy


def test_the_policy_and_the_gate_share_their_thresholds(project):
    config = load_config(project(policy={"name": "p"}))
    assert config.policy_declared
    assert config.policy.min_held_out_effectiveness == config.mutation.held_out_threshold == 0.5
    path = project()
    raw = yaml.safe_load(path.read_text())
    assert not load_config(path).policy_declared
    raw["mutation"] = {"seed": 7}
    raw["policy"] = {"min_held_out_effectiveness": 0.7, "min_tuning_effectiveness": 0.6,
                     "basis": "raw", "review_open_faults": ["cwe_1280", "temporal"]}  # fmt: skip
    path.write_text(yaml.safe_dump(raw))
    config = load_config(path)
    assert (config.mutation.tuning_threshold, config.mutation.held_out_threshold) == (0.6, 0.7)
    assert config.mutation.threshold_basis == "raw"
    assert config.policy.review_open_faults == (ACCESS_GUARD, TEMPORAL)
    assert Policy().review_open_faults == SECURITY


@pytest.mark.parametrize(
    ("policy", "said"),
    [
        ({"min_held_out_effectiveness": 0.9}, "are one setting; keep one"),
        ({"min_completeness": 1.2}, "must be from 0 to 1"),
        ({"min_certainty": "high"}, "min_certainty"),
        ({"grade": "A"}, "unknown setting"),
        ({"held_out_sha256": "abc"}, "64 digits of declare-holdout"),
        ({"review_open_faults": ["cwe_1"]}, "must name some of"),
        ({"accept_conditional": "yes"}, "accept_conditional"),
    ],
)
def test_a_wrong_policy_is_an_error(project, policy, said):
    with pytest.raises(ConfigError, match=re.escape(said)):
        load_config(project(policy=policy))


# ---------------------------------------------------------------------- Reports


def pages(record: dict) -> dict[str, str]:
    found = html_report.Material(record, clock="aclk")
    return {"REPORT.md": report.render(record), "report.html": html_report.render(found),
            "executive.html": executive.render(found),
            "summary": modes.review_summary(record)}  # fmt: skip


@pytest.mark.parametrize("case", CASES)
def test_every_report_has_the_disposition_the_plan_and_the_statement(case):
    record = CASES[case][0]()
    for name, text in pages(record).items():
        shown = record["disposition"].replace("_", " ")
        assert shown in text or record["disposition"] in text, name
        assert "It does not say that the design" in text and "ready for release" in text, name
        steps = action_plan.steps(record)
        if steps or name == "executive.html":
            assert action_plan.TITLE in text, name
            for column in action_plan.COLUMNS:
                assert column in text, (name, column)


def test_the_columns_of_the_plan_are_those_of_the_methodology():
    assert action_plan.COLUMNS == ("Priority", "Observation", "Recommended Action", "Owner Role",
                                   "Closure Evidence")  # fmt: skip
    assert "Priority, Observation, Recommended Action, Owner Role, Closure Evidence" in METHOD


@pytest.mark.parametrize("case", CASES)
def test_each_criterion_that_needs_work_has_a_step_with_an_owner_and_evidence(case):
    record = CASES[case][0]()
    steps = action_plan.steps(record)
    evidence = " ".join(step.evidence for step in steps)
    for criterion in record["disposition_basis"]["criteria"]:
        if criterion["result"] not in (lvef.MET, lvef.NOT_EVALUATED):
            wanted = f"The criterion {criterion['id']} is MET"
            assert wanted in evidence or "no assertion" in case, criterion["id"]
    assert all(all(step.cells()) for step in steps)
    assert [s.priority for s in steps] == sorted(s.priority for s in steps)


def test_a_limit_of_the_runner_goes_to_the_owner_of_the_runner():
    record = CASES["out of memory while grading"][0]()
    owners = {s.owner for s in action_plan.general_steps(record)}
    assert owners == {action_plan.RUNNER}


def test_no_report_and_no_document_claims_too_much():
    """No total score, no grade, no complete catalogue, no readiness."""
    forbidden = re.compile(
        r"100 ?% exhaustive|fully exhaustive|exhaustively|tape-?out ready|silicon[- ]ready|"
        r"release[- ]ready|ready for (?:tape|silicon)|bug[- ]free|overall score|"
        r"Grade: ?[A-F]\b|Monday", re.IGNORECASE,
    )  # fmt: skip
    texts = {f"{case}: {name}": text for case in CASES for name, text in
             pages(CASES[case][0]()).items()}  # fmt: skip
    files = [ROOT / "README.md", *(ROOT / "docs").glob("*.md"), *(ROOT / "appliance").glob("*.md")]
    files += (ROOT / "lemma_gate").rglob("*.py")
    for folder in ("benchmarks", "examples"):
        files += (ROOT / folder).rglob("*.html")
    texts |= {str(p.relative_to(ROOT)): p.read_text() for p in files}
    for name, text in texts.items():
        assert not forbidden.search(text), (name, forbidden.search(text))


@pytest.mark.parametrize(
    ("version", "last", "method", "missing"),
    [("v1_0", 16, "bounded", NEW), ("v2_0", 18, "certified", set())],
)
def test_the_chapters_of_the_methodology_and_its_policy(project, version, last, method, missing):
    text = (ROOT / f"docs/LVEF_{version}.md").read_text()
    chapters = re.findall(r"^## (\d+)\. ", text, re.MULTILINE)
    assert chapters == [str(n) for n in range(1, last + 1)]
    for title, anchor in re.findall(r"\[(\d+) [^\]]+\]\(#([^)]+)\)", text):
        heading = next(h for h in re.findall(r"^## (.*)$", text, re.MULTILINE)
                       if h.startswith(f"{title}. "))  # fmt: skip
        assert re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-") == anchor
    block = re.search(r"```yaml\n(policy:.*?)```", text, re.DOTALL)[1]
    policy = yaml.safe_load(block)["policy"]
    assert set(policy) == set(Policy.__dataclass_fields__) - missing
    path = project()
    raw = yaml.safe_load(path.read_text())
    raw["mutation"], raw["policy"] = {"seed": 7, "method": method}, policy
    path.write_text(yaml.safe_dump(raw))
    found = load_config(path)
    raw["policy"] = {}
    path.write_text(yaml.safe_dump(raw))
    usual = load_config(path)
    assert found.mutation == usual.mutation
    for name in set(policy) - {"name", "version"}:  # what it shows are the defaults
        assert getattr(found.policy, name) == getattr(usual.policy, name), name


def test_the_policy_in_the_readme_is_the_default():
    block = re.search(r"^policy: .*?\n(.*?)^```", (ROOT / "README.md").read_text(), re.M | re.S)[1]
    shown = yaml.safe_load(block)
    assert {k: v for k, v in shown.items() if k != "review_open_faults"} == {
        k: list(v) if isinstance(v, tuple) else v
        for k, v in vars(Policy()).items()
        if v is not None and k != "review_open_faults"
    }
    assert {f"cwe_{re.search('[0-9]+', name)[0]}" for name in SECURITY} == set(
        shown["review_open_faults"]
    )


# ------------------------------------------------------------ Older releases


def test_a_comparison_with_an_older_release_leaves_the_new_fields_out():
    record = load()
    older = report.as_version(record, "0.8.0")
    assert not set(lvef.KEYS) & set(older) and older["tools"]["lemma-gate"] == "0.8.0"
    assert older["stages"] == record["stages"] and older[DIGEST] == digest(older)
    assert set(lvef.KEYS) - {"stopped"} <= set(report.as_version(record, "0.9.1"))
    assert report.same_result(older, record)
    other = sealed({**older, "verdict": "FAIL"})
    assert not report.same_result(other, record)
