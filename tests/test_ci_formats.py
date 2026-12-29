"""What a CI job sees: the exit codes of each mode, and the classes in JUnit XML and SARIF.

docs/CI_FORMATS.md has the same rules as tables, and these tests read them from there.
"""

import json
import re
import xml.etree.ElementTree as ET

import pytest
from conftest import AT, GOOD
from records import (
    ERROR,
    MISSED,
    ROOT,
    TIMEOUT,
    UNDECIDED,
    evidence,
    judged,
    load,
    sealed,
    violated,
    with_faults,
)  # fmt: skip
from test_interop import check
from test_lvef import CASES

from lemma_gate import cli, lvef, modes, pipeline, tools
from lemma_gate.interop import failure
from lemma_gate.interop.sarif import _RULES
from lemma_gate.salt import SALT_VARIABLE

PAGE = (ROOT / "docs/CI_FORMATS.md").read_text()
RECORDS = {name: CASES[name][0]() for name in CASES}


def table(title: str) -> list[list[str]]:
    """The cells of the first table below a heading, without its header."""
    part = PAGE.split(f"\n{title}\n")[1]
    rows = re.search(r"(?:^\|.*\n)+", part, re.MULTILINE)[0].splitlines()[2:]
    return [[cell.strip() for cell in row.strip("|").split(" | ")] for row in rows]


# ------------------------------------------------------------------ Exit codes


@pytest.mark.parametrize("case", CASES)
def test_the_exit_code_of_each_mode_is_that_of_the_table(case):
    record = RECORDS[case]
    codes = {row[0].strip("`"): row[1:] for row in table("## Exit codes")}
    observe, advisory, enforce, _ = codes[record["disposition"]]
    assert modes.exit_code(record, modes.OBSERVE) == int(observe) == 0
    assert modes.exit_code(record, modes.ADVISORY) == int(advisory) == 0
    assert modes.exit_code(record, modes.ENFORCE) == int(enforce[0])


def test_a_policy_can_accept_a_conditional_result():
    record = RECORDS["one timeout, and the rate is met"]
    assert modes.exit_code(record, modes.ENFORCE) == modes.NOT_ACCEPTED
    open_ = judged(record, accept_conditional=True)
    assert open_["disposition"] == lvef.CONDITIONAL
    assert modes.exit_code(open_, modes.ENFORCE) == modes.ACCEPTED


def test_a_limit_of_the_runner_and_a_bad_result_have_two_codes():
    limit = {modes.exit_code(RECORDS[c], modes.ENFORCE) for c in
             ("timeouts that could be kills", "out of memory while grading")}  # fmt: skip
    bad = {modes.exit_code(RECORDS[c], modes.ENFORCE) for c in
           ("faults that nothing notices", "an assertion is false")}  # fmt: skip
    assert (limit, bad) == ({modes.NO_DECISION}, {modes.NOT_ACCEPTED})


@pytest.mark.parametrize("mode", [None, *modes.MODES])
@pytest.mark.parametrize(
    "case", ["met", "faults that nothing notices", "timeouts that could be kills"]
)
def test_check_ends_with_the_code_of_its_mode(project, tmp_path, monkeypatch, capsys, mode, case):
    record, out = RECORDS[case], tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(pipeline, "run_check", lambda *a, **k: record)
    words = ["check", "--config", str(project()), "--out", str(out)]
    code = cli.main([*words, "--mode", mode] if mode else words)
    verdict = 0 if record["verdict"] == "PASS" else 1
    assert code == (modes.exit_code(record, mode) if mode else verdict)
    shown = capsys.readouterr().out
    assert f"disposition        {record['disposition']}" in shown
    summary = out / modes.SUMMARY
    assert summary.is_file() == (mode == modes.ADVISORY)
    if summary.is_file():
        assert summary.read_text() == modes.review_summary(record)
        assert "This is advice. It does not block the change." in shown


@pytest.mark.parametrize("mode", [None, *modes.MODES])
def test_without_a_record_every_mode_ends_with_2(project, tmp_path, monkeypatch, capsys, mode):
    def crash(*args, **kwargs):
        raise tools.ToolError("yosys is gone")

    monkeypatch.setattr(pipeline, "run_check", crash)
    words = ["check", "--config", str(project()), "--out", str(tmp_path / "out")]
    assert cli.main([*words, *(["--mode", mode] if mode else [])]) == modes.NO_RECORD == 2
    assert "yosys is gone" in capsys.readouterr().err


# ------------------------------------------------------------------------ Classes


@pytest.mark.parametrize("case", CASES)
def test_both_formats_are_valid_and_agree_on_the_class_of_every_problem(case):
    record = RECORDS[case]
    log, cases, _, _ = check(evidence(record))
    results = [r for r in log["runs"][0]["results"] if not r["ruleId"].startswith("LG-GAP-")]
    in_sarif = {r["properties"]["assessment_class"] for r in results}
    in_junit = {e.get("type") for tag in ("failure", "error") for e in cases.iter(tag)}
    wanted = {failure.CLASSES[c["result"]] for c in record["disposition_basis"]["criteria"]
              if c["result"] in failure.CLASSES}  # fmt: skip
    assert in_sarif == in_junit == wanted
    # A failure is only what a check has found. Everything without a result is an error.
    assert all(e.get("type") == failure.NOT_MET for e in cases.iter("failure"))
    assert all(e.get("type") != failure.NOT_MET for e in cases.iter("error"))
    for result in results:
        if result["properties"]["assessment_class"] == failure.NOT_MET:
            assert result["level"] == "error" and "kind" not in result
        else:
            assert (result["level"], result["kind"]) == ("none", "open")
    assert log["runs"][0]["properties"]["disposition"] == record["disposition"]
    assert log["runs"][0]["invocations"][0]["executionSuccessful"] == ("stopped" not in record)


@pytest.mark.parametrize(
    "case",
    ["timeouts that could be kills", "solver errors that could be kills", "no unbounded proof",
     "out of memory while grading", "out of memory in the proof"],
)  # fmt: skip
def test_time_and_memory_are_never_a_failed_check_of_the_rtl(case):
    log, cases, _, _ = check(evidence(RECORDS[case]))
    run = log["runs"][0]
    assert not list(cases.iter("failure")) and cases.get("failures") == "0"
    # A fault without a result has no conclusive class either, so the certainty can be short too.
    named = {e.get("type") for e in cases.iter("error")}
    assert failure.LIMIT in named <= {failure.LIMIT, failure.UNDECIDED}
    ended = [r for r in run["results"] if r["ruleId"] == "LG-INCOMPLETE"]
    assert ended and not [r for r in run["results"] if r["level"] == "error"]
    notes = run["invocations"][0]["toolExecutionNotifications"]
    assert [n["message"] for n in notes] == [r["message"] for r in ended]
    assert {n["descriptor"]["id"] for n in notes} == {failure.LIMIT}


def test_a_failure_and_a_limit_in_one_record_stay_apart():
    record = with_faults(with_faults(load(), MISSED, 12), TIMEOUT, 1, min_completeness=1.0)
    _, cases, _, _ = check(evidence(record))
    failed = {c.get("name") for c in cases.iter("testcase") if c.find("failure") is not None}
    ended = {c.get("name") for c in cases.iter("testcase") if c.find("error") is not None}
    assert failed == {"held_out threshold"} and ended == {"assessment completeness"}


@pytest.mark.parametrize(
    ("change", "kind", "level", "name"),
    [(MISSED, None, None, "VERIFICATION_GAP"), (TIMEOUT, "open", "none", failure.LIMIT),
     (ERROR, "open", "none", failure.LIMIT), (UNDECIDED, "review", "none", failure.UNDECIDED)],
)  # fmt: skip
def test_a_fault_that_survived_and_one_without_a_result_look_different(change, kind, level, name):
    record = with_faults(load(), change, 1)
    row = next(m for m in record["stages"]["mutation"]["held_out"]["mutants"]
               if m["class"] != "KILLED")  # fmt: skip
    log = check(evidence(record))[0]
    gap = next(r for r in log["runs"][0]["results"]
               if r["properties"].get("mutant") == row["id"])  # fmt: skip
    assert gap["properties"]["assessment_class"] == name and gap.get("kind") == kind
    assert gap["level"] == (level or "note")
    assert f"`{name}`" in PAGE


def test_a_lint_message_and_an_unsupported_construct_are_two_things():
    def linted(rule: str) -> dict:
        record = load()
        message = {"file": "rtl/axil_regs.sv", "line": 7, "column": 1, "severity": "error",
                   "rule": rule, "message": "a problem"}  # fmt: skip
        stages = record["stages"]
        stages["lint"] |= {"status": "FAIL"}
        stages["lint"]["rtl_strict"]["messages"] = [message]
        for name in ("soundness", "non_vacuity", "mutation"):
            stages[name] = {"status": "NOT_RUN"}
        record |= {"verdict": "FAIL", "failed_stages": ["lint", "soundness", "non_vacuity",
                                                        "mutation"]}  # fmt: skip
        return judged(record)

    for rule, sarif_rule, name, tag, found in (
        ("WIDTHEXPAND", "LG-LINT", failure.NOT_MET, "failure", lvef.REVIEW_REQUIRED),
        ("UNSUPPORTED", "LG-UNSUPPORTED", failure.UNSUPPORTED, "error", lvef.UNSUPPORTED),
    ):
        record = linted(rule)
        assert record["disposition"] == found
        log, cases, _, _ = check(evidence(record))
        (result,) = log["runs"][0]["results"]
        assert result["ruleId"] == sarif_rule and "a problem" in result["message"]["text"]
        assert result["properties"]["assessment_class"] == name
        place = result["locations"][0]["physicalLocation"]
        assert place["region"]["startLine"] == 7
        (problem,) = cases.iter(tag)
        assert problem.get("type") == name


def test_an_older_record_is_exported_with_the_same_classes():
    """The class comes from the counts, so a record of an older release has one too."""
    record = violated(load())
    older = sealed({k: v for k, v in record.items() if k not in lvef.KEYS})
    log, cases, _, _ = check(evidence(older))
    assert log["runs"][0]["properties"]["disposition"] is None
    assert {e.get("type") for e in cases.iter("failure")} == {failure.NOT_MET}
    properties = {p.get("name"): p.get("value") for p in cases.iter("property")}
    assert properties["disposition"] == "none, before LVEF 1.0"


# ----------------------------------------------------------------------- The page


def test_the_page_has_every_rule_class_and_code():
    named = {row[0].split("`")[1] for row in table("## SARIF 2.1.0")}
    listed = set(re.findall(r"`(LG-[A-Z-]+[A-Z])`", PAGE))
    assert set(_RULES) <= listed and "LG-GAP-…" in named
    classes = {row[0].strip("`"): row[1].strip("`") for row in table("## The classes of a problem")}
    assert classes == {name: result for result, name in failure.CLASSES.items()}
    rows = [row[0].strip("`") for row in table("## Exit codes")]
    assert rows[:7] == list(lvef.DISPOSITIONS)
    for row in table("## SARIF 2.1.0"):
        level, kind = row[1].split("`")[1], row[2].strip("`")
        assert (kind == "fail") == (level != "none")  # SARIF 2.1.0, 3.27.10
    suites = [row[0].strip("`") for row in table("## JUnit XML")]
    assert suites  # the first table is that of the elements
    for name in ("static", "assertions", "non_vacuity", "mutation", "assessment"):
        assert f"| `{name}` |" in PAGE


def test_the_help_has_the_exit_codes(capsys):
    with pytest.raises(SystemExit):
        cli.main(["check", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert " ".join(modes.EXIT_CODES.split()) in text


# -------------------------------------------------------------- With the real tools


@pytest.mark.eda
def test_observe_keeps_a_record_of_a_property_that_the_engine_cannot_read(project, tmp_path):
    body = GOOD + f"  a_live: assert property ({AT} in_valid |-> in_valid s_until out_valid);\n"
    words = ["check", "--config", str(project(body)), "--out", str(tmp_path / "out")]
    assert cli.main(words) == modes.NO_RECORD
    assert not (tmp_path / "out/attestation.json").exists()
    for mode, code in ((modes.OBSERVE, 0), (modes.ENFORCE, modes.NO_DECISION)):
        assert cli.main([*words, "--mode", mode]) == code
        record = json.loads((tmp_path / "out/attestation.json").read_text())
        assert (record["disposition"], record["verdict"]) == (lvef.UNSUPPORTED, "NOT_ISSUED")
        assert record["stopped"]["kind"] == "unsupported"


@pytest.mark.eda
def test_a_solver_without_memory_is_incomplete_and_no_failed_design(
    project, tmp_path, monkeypatch
):  # fmt: skip
    def full(*args, **kwargs):
        raise tools.OutOfMemory("z3 needs more memory than there is")

    monkeypatch.setattr(pipeline, "_grade", full)
    out = tmp_path / "out"
    words = ["check", "--config", str(project()), "--out", str(out), "--jobs", "2"]
    assert cli.main([*words, "--mode", "enforce"]) == modes.NO_DECISION
    record = json.loads((out / "attestation.json").read_text())
    assert record["disposition"] == lvef.INCOMPLETE and record["verdict"] == "NOT_ISSUED"
    assert record["stopped"] == {"kind": "memory_limit", "stage": "mutation",
                                 "detail": "z3 needs more memory than there is"}  # fmt: skip
    assert record["stages"]["soundness"]["status"] == "PASS"
    cases = ET.parse(out / "junit.xml").getroot() if (out / "junit.xml").is_file() else None
    assert cases is None or not list(cases.iter("failure"))
    assert cli.main(words) == modes.NO_RECORD  # without a mode, as before


@pytest.mark.eda
def test_a_replay_and_a_declared_holdout_reach_the_record(project, tmp_path, monkeypatch, capsys):
    path = project()
    monkeypatch.delenv(SALT_VARIABLE, raising=False)
    assert cli.main(["declare-holdout", "--config", str(path)]) == modes.NO_RECORD
    assert "anybody who has the RTL can compute the split" in capsys.readouterr().err
    monkeypatch.setenv(SALT_VARIABLE, "a-secret-of-this-test-0123456789")
    assert cli.main(["declare-holdout", "--config", str(path)]) == 0
    declared = re.search(r"held_out_sha256: ([0-9a-f]{64})", capsys.readouterr().out)[1]
    path = project(policy={"held_out_sha256": declared, "require_replay": True,
                           "require_predeclared_holdout": True})  # fmt: skip
    out = tmp_path / "out"
    assert cli.main(["check", "--config", str(path), "--out", str(out), "--jobs", "2",
                     "--replay", "--mode", "observe"]) == 0  # fmt: skip
    record = json.loads((out / "attestation.json").read_text())
    assert record["dimensions"]["assessment_mode"] == lvef.HOLDOUT
    assert record["dimensions"]["reproducibility_status"] == lvef.IDENTICAL
    for name in ("predeclared_holdout", "replay"):
        assert lvef.result_of(record, name) == lvef.MET
    shown = json.loads((out / "witnesses.json").read_text())
    assert record["attestation_sha256"] in json.dumps(shown)
