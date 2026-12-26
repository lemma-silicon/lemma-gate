"""lemma-gate compare: which two records may stand in one trend, and what changed."""

import copy
import json
import re

import pytest
from records import (
    ROOT,
    SAMPLE,
    TIMEOUT,
    judged,
    load,
    sealed,
    stopped,
    violated,
    with_faults,
)  # fmt: skip

from lemma_gate import compare, lvef
from lemma_gate.cli import main
from lemma_gate.report import DIGEST

METHOD = (ROOT / "docs/LVEF_v1_0.md").read_text()
TIMER = "benchmarks/upstream_suite_alert_handler_esc_timer/attestation.json"


def after(change) -> dict:
    """The reference record after ``change``, with a digest that fits."""
    record = copy.deepcopy(load())
    change(record)
    return sealed(record)


def file_changed(role: str):
    def change(record):
        name = next(n for n, r in record["input_roles"].items() if r == role)
        record["source"]["files_sha256"][name] = "0" * 64

    return change


def other_bank(record):
    commitments = record["stages"]["mutation"]["commitments"]
    commitments["held_out_sha256"] = "1" * 64


def both(*changes):
    def change(record):
        for one in changes:
            one(record)

    return change


CASES = {
    "nothing": (lambda r: None, compare.DIRECT, None),
    "assertions": (file_changed("sva"), compare.DIRECT, "assertions"),
    "RTL": (both(file_changed("rtl"), other_bank), compare.CONDITIONAL, "RTL"),
    "parameters": (
        lambda r: r["settings"].update(parameters={"W": 8}), compare.CONDITIONAL, "RTL"),
    "solver": (
        lambda r: r["tools"].update(z3="Z3 version 9.9.9"), compare.CONDITIONAL,
        "EDA tool versions"),
    "release": (
        lambda r: r["tools"].update({"lemma-gate": "0.9.1"}), compare.CONDITIONAL,
        "lemma-gate version"),
    "depth": (
        lambda r: r["catalogue_settings"].update(depth=99), compare.CONDITIONAL,
        "solver settings"),
    "policy": (
        lambda r: r["acceptance_policy"].update(min_held_out_effectiveness=0.5),
        compare.CONDITIONAL, "acceptance policy"),
    "name of the policy": (
        lambda r: r["acceptance_policy"].update(version="2"), compare.DIRECT,
        "name of the policy"),
    "seed": (
        both(lambda r: r["catalogue_settings"].update(seed=1), other_bank), compare.RESET,
        "catalogue settings"),
    "seed, and the same faults": (
        lambda r: r["catalogue_settings"].update(seed=1), compare.DIRECT, "catalogue settings"),
    "faults": (other_bank, compare.RESET, "fault catalogue"),
    "equivalence": (
        lambda r: r["catalogue_settings"].update(equivalence=False), compare.RESET,
        "equivalence check"),
    "mode": (
        lambda r: r["dimensions"].update(assessment_mode=lvef.HOLDOUT), compare.RESET,
        "assessment mode"),
    "module": (lambda r: r.update(top="other"), compare.RESET, "module"),
    "method": (
        lambda r: r.update(schema_version="lvef-2.0"), compare.RESET, "methodology version"),
}  # fmt: skip


@pytest.mark.parametrize("case", CASES)
def test_each_difference_has_its_effect_and_is_named(case):
    change, wanted, aspect = CASES[case]
    found = compare.records(load(), after(change))
    assert found["eligibility"] == wanted, found["changes"]
    named = {c["aspect"]: c for c in found["changes"]}
    assert (aspect in named) if aspect else not named
    for entry in found["changes"]:
        assert entry["why"] and entry["effect"] in compare.EFFECTS
        assert entry["baseline"] != entry["current"]
        assert entry["aspect"] not in found["unchanged"]
    # The rates are shown only if they may stand side by side.
    assert bool(found["rates"]) == (wanted in (compare.DIRECT, compare.CONDITIONAL))


def test_the_strongest_effect_decides_and_every_change_is_listed():
    found = compare.records(load(), after(both(file_changed("sva"), CASES["solver"][0],
                                               other_bank)))  # fmt: skip
    assert found["eligibility"] == compare.RESET
    assert [c["effect"] for c in found["changes"]] == ["RESET", "CONDITIONAL", "NOTED"]


def test_the_build_host_of_yosys_is_no_other_tool():
    record = load()
    line = record["tools"]["yosys"]
    host = re.sub(r"(Release, ).*\)$", r"\1g++ 14.2.0)", line)
    other = after(lambda r: r["tools"].update(yosys=host))
    assert host != line
    names = [c["aspect"] for c in compare.records(record, other)["changes"]]
    assert "EDA tool versions" not in names


def test_an_older_record_has_no_conditions_to_compare():
    old = json.loads((ROOT / TIMER).read_text())
    found = compare.records(old, load("esc_timer"))
    assert found["eligibility"] == compare.INSUFFICIENT and found["rates"] is None
    assert "Grade it again" in found["changes"][0]["why"]


def test_a_record_without_a_grade_gives_no_trend():
    for other in (violated(load()), stopped(load(), "memory_limit", "mutation", "8 GB")):
        found = compare.records(load(), other)
        assert found["eligibility"] == compare.INSUFFICIENT and found["rates"] is None


def test_a_weakness_of_one_record_is_a_condition():
    late = compare.records(load(), with_faults(load(), TIMEOUT, 1))
    assert late["eligibility"] == compare.CONDITIONAL
    assert "completeness of the current" in {c["aspect"] for c in late["changes"]}
    vague = compare.records(judged(load(), replay=lvef.DIFFERENT), load())
    assert "reproducibility of the baseline" in {c["aspect"] for c in vague["changes"]}


def test_the_sample_with_one_more_assertion_is_directly_comparable(capsys, tmp_path):
    folder = SAMPLE / "axil_regs"
    words = ["compare", str(folder / "baseline/attestation.json"),
             str(folder / "attestation.json")]  # fmt: skip
    assert main([*words, "--out", str(tmp_path / "new/comparison.json")]) == 0
    text = capsys.readouterr().out
    assert text.startswith(compare.DIRECT) and "[NOTED] assertions" in text
    assert "It does not say that the design" in text
    assert main([*words, "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data == json.loads((tmp_path / "new/comparison.json").read_text())
    assert data["schema"] == compare.COMPARISON
    tuning = next(r for r in data["rates"] if (r["split"], r["rate"]) == ("tuning", "effective"))
    assert tuning["current"]["killed"] > tuning["baseline"]["killed"]


@pytest.mark.parametrize("kind", ["missing", "not JSON", "another file", "changed"])
def test_a_file_that_is_no_whole_attestation_is_an_error(tmp_path, capsys, kind):
    path = tmp_path / "attestation.json"
    record = load()
    text = {"not JSON": "{", "another file": '{"schema": "x"}',
            "changed": json.dumps({**record, DIGEST: record[DIGEST], "top": "other"})}  # fmt: skip
    if kind != "missing":
        path.write_text(text[kind])
    assert main(["compare", str(path), str(SAMPLE / "axil_regs/attestation.json")]) == 2
    assert "lemma-gate: error:" in capsys.readouterr().err


def test_the_methodology_has_every_answer_and_every_aspect():
    chapter = METHOD.split("\n## 12. ")[1].split("\n## 13. ")[0]
    for name in (*compare.STATES, *compare.EFFECTS):
        assert name in chapter, name
    for aspect in compare._WHY:
        assert aspect.lower() in chapter.lower(), aspect
