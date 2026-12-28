"""No mutant of a strict class is left out, and an interval must clear the threshold itself."""

import dataclasses
import json
import re
from pathlib import Path

import pytest
import yaml
from conftest import RTL

from lemma_gate import cli, equivalence, pipeline, scaling
from lemma_gate.classes import (
    ACCESS_GUARD,
    CLASSES_1_0,
    LOCK_BYPASS,
    OPERATOR,
    RESET_LEAK,
    TEMPORAL,
    in_full,
)
from lemma_gate.config import ConfigError, Mutation, load, with_strict_coverage

STRICT = (TEMPORAL, LOCK_BYPASS, ACCESS_GUARD, RESET_LEAK)
BENCHMARKS = Path(__file__).parents[1] / "benchmarks"
SCALED = {"sampling": "stratified", "max_mutants_per_split": 4, "cone_slicing": True}


# ---------------------------------------------------------------------- Sample size


@pytest.mark.parametrize("rate", [0.5, 0.8, 0.95, 1.0])
@pytest.mark.parametrize("margin", [0.01, 0.05, 0.1])
def test_the_number_for_a_margin_is_the_least_one(rate, margin):
    def half(total: int) -> float:
        low, high = scaling.bound(rate, total)
        return (high - low) / 2

    count = scaling.mutants_for_margin(margin, rate)
    assert half(count) <= margin and (count == 1 or half(count - 1) > margin)


@pytest.mark.parametrize(("threshold", "rate"), [(0.85, 0.95), (0.9, 1.0), (0.5, 0.51)])
def test_the_number_for_a_threshold_is_the_least_one(threshold, rate):
    count = scaling.mutants_to_clear(threshold, rate)
    assert scaling.bound(rate, count)[0] >= threshold > scaling.bound(rate, count - 1)[0]


def test_no_sample_helps_a_rate_that_is_not_above_the_threshold(capsys):
    assert scaling.mutants_to_clear(0.9, 0.9) is None
    assert cli.main(["sample-size", "--threshold", "0.9", "--rate", "85%"]) == 1
    assert "No sample is enough" in capsys.readouterr().out


def test_the_calculator_prints_the_settings_of_the_strict_benchmarks(capsys):
    words = ["sample-size", "--threshold", "0.85", "--rate", "0.95", "--equivalent", "0.1"]
    assert cli.main(words) == 0
    printed = capsys.readouterr().out
    advice = yaml.safe_load(printed[printed.index("\nmutation:") :])["mutation"]
    for name in ("opentitan_rv_timer", "opentitan_xbar_main"):
        settings = yaml.safe_load((BENCHMARKS / name / "strict/lemma.yaml").read_text())
        assert advice.items() <= settings["mutation"].items(), name


@pytest.mark.parametrize("words", [["--margin", "0.6"], ["--margin", "0"], ["--equivalent", "1"]])
def test_impossible_sample_sizes_are_errors(words, capsys):
    assert cli.main(["sample-size", *words]) == 2
    assert "error" in capsys.readouterr().err


# ------------------------------------------------------------------------- Settings


def test_short_names_and_the_command_line_give_the_same_settings(project):
    names = ["cwe_1262", "cwe_1280", "cwe_1271", "temporal"]
    from_file = load(project(mutation={**SCALED, "strict_coverage_classes": names}))
    from_words = with_strict_coverage(load(project(mutation=SCALED)), names)
    for config in (from_file, from_words):
        assert set(config.mutation.strict_coverage_classes) == set(STRICT)
        assert set(config.mutation.fault_classes) == set(CLASSES_1_0)  # they are made too
    assert from_words.options[0] == "--strict-coverage" and not from_file.options
    more = with_strict_coverage(from_file, ["operator"])
    assert set(more.mutation.strict_coverage_classes) == set(CLASSES_1_0)  # it never removes one


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({"strict_coverage_classes": ["cwe_9999"]}, "strict_coverage_classes"),
        ({"strict_coverage_classes": ["cwe_1262", LOCK_BYPASS]}, "twice"),
        ({"strict_ci_gate": True, "method": "bounded"}, "stratified"),
        ({"security_coi": True, "coi_targets": ["in_ready"]}, "only one"),
        ({"security_coi": True}, "no output of slot"),
    ],
)
def test_settings_that_make_no_sense_are_refused(project, settings, message):
    with pytest.raises(ConfigError, match=message):
        load(project(mutation=settings))


def test_security_outputs_are_found_by_name(project):
    design = RTL.replace("    output logic [3:0] out_data", (
        "    output logic [3:0] out_data,\n    output logic fatal_alert_o,\n"
        "    output logic parity_err_o,\n    output logic cfg_locked_o"))  # fmt: skip
    found = load(project(design=design, mutation={"security_coi": True})).mutation.coi_targets
    assert found == ("fatal_alert_o", "parity_err_o", "cfg_locked_o")


# ----------------------------------------------------------------------- The verdict


def graded(sampled: tuple[int, int], strict: tuple[int, int]) -> dict:
    """(killed, survived) of the operator sample, and of a class that is covered in full."""
    rows = []
    for kind, (killed, survived) in ((OPERATOR, sampled), (LOCK_BYPASS, strict)):
        for number in range(killed + survived):
            result = equivalence.KILLED if number < killed else equivalence.REAL
            rows.append({"id": f"{kind}{number}", "class": result, "fault_class": kind})
    return {**equivalence.count(rows), "mutants": rows}


# How the releases before 1.0 judged a sample. That of 1.0 is in test_statistics.py.
GATE = Mutation(
    method="bounded", threshold_basis="effective", sampling="stratified", max_mutants_per_split=9,
    strict_ci_gate=True, strict_coverage_classes=(LOCK_BYPASS,),
)  # fmt: skip


def reasons(score: dict, gate: Mutation = GATE, threshold: float = 0.85, census: bool = False):
    return pipeline.shortfalls("held_out", score, gate, threshold, census)


def test_a_rate_above_the_threshold_is_not_enough_for_the_strict_gate():
    score = graded((18, 1), (9, 0))
    assert scaling.wilson(18, 19)[0] < 0.85 < 18 / 19
    found = reasons(score)
    assert len(found) == 1 and "lower bound" in found[0]
    # The message names the size that would do, with the same rate.
    enough = int(re.search(r"it takes (\d+) mutants", found[0])[1])
    assert scaling.bound(18 / 19, enough)[0] >= 0.85 > scaling.bound(18 / 19, enough - 1)[0]
    loose = dataclasses.replace(GATE, strict_ci_gate=False)
    assert not reasons(score, loose)


def test_a_larger_sample_with_the_same_rate_passes():
    assert not reasons(graded((90, 5), (9, 0)))
    assert scaling.wilson(90, 95)[0] >= 0.85


def test_a_weak_strict_class_cannot_hide_behind_a_good_sample():
    found = reasons(graded((200, 0), (3, 2)))
    assert len(found) == 1 and "strict coverage" in found[0] and "60.00%" in found[0]


def test_a_sample_that_is_everything_has_no_interval_to_clear():
    assert not reasons(graded((18, 1), (9, 0)), census=True)


def test_the_interval_is_about_the_sample_only():
    apart = scaling.split_by_coverage(graded((18, 1), (9, 3)), GATE.strict_coverage_classes)
    assert (apart["sampled"]["total"], apart["exhaustive"]["total"]) == (19, 12)


# ------------------------------------------------------------------------ Whole runs


@pytest.mark.eda
def test_every_strict_mutant_is_graded_while_operators_are_sampled(project, tmp_path):
    path = project(mutation={**SCALED, "max_mutants_per_split": 2})
    out = tmp_path / "out"
    words = ["check", "--config", str(path), "--out", str(out), "--jobs", "2"]
    cli.main([*words, "--strict-coverage", "cwe_1262,cwe_1280,cwe_1271,temporal"])
    attestation = json.loads((out / "attestation.json").read_text())
    mutation = attestation["stages"]["mutation"]
    rows = [m for s in ("tuning", "held_out") for m in mutation[s]["mutants"]]
    made = mutation["strict_coverage"]["by_fault_class"]
    assert set(made) == set(STRICT)
    for name, counts in made.items():
        assert counts["graded"] == sum(m["fault_class"] == name for m in rows)
        parts = sum(v for k, v in counts.items() if k != "generated")
        assert parts == counts["generated"], name
    assert made[TEMPORAL]["graded"] > 4  # more than the sample size would allow
    sampled = [m for m in rows if m["fault_class"] == OPERATOR]
    size = scaling.sample_size(2, load(path).mutation.held_out_fraction)
    assert len(sampled) == mutation["sampling"]["sampled_size"] == size
    assert all(mutation[s]["sampled"]["total"] <= 2 for s in ("tuning", "held_out"))
    assert mutation["sampling"]["population_size"] > size
    assert "--strict-coverage" in str(attestation["replay"])
    assert "Strict coverage" in (out / "REPORT.md").read_text()


# ---------------------------------------------------------- The published strict grades


@pytest.mark.parametrize("name", ["opentitan_rv_timer", "opentitan_xbar_main"])
def test_the_strict_benchmark_grades_the_sealed_suite_as_it_is(name):
    """Read as YAML: the OpenTitan files are downloaded, so a checkout does not have them."""
    sealed = yaml.safe_load((BENCHMARKS / name / "lemma.yaml").read_text())
    config = yaml.safe_load((BENCHMARKS / name / "strict/lemma.yaml").read_text())
    for key in ("top", "clock", "reset", "frontend", "defines", "port_only_sva"):
        assert config.get(key) == sealed.get(key), key
    for key in ("rtl", "headers"):
        assert config.get(key, []) == [f"../{path}" for path in sealed.get(key, [])], key
    assert "../lemma_proposal.sv" in config["sva"] and "agent" not in config
    mutation = config["mutation"]
    assert set(in_full(tuple(mutation["strict_coverage_classes"]))) == set(STRICT)
    assert mutation["strict_ci_gate"] is True and mutation["seed"] == sealed["mutation"]["seed"]
