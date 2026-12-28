"""The three named policies, the severity of open points, and the standard catalogue."""

import copy
import json
from pathlib import Path

import pytest
import yaml

from lemma_gate import compare, conformance, lvef, modes, profiles
from lemma_gate.classes import CLASSES, CLASSES_1_0
from lemma_gate.config import ConfigError, load

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "conformance/cases"


def write(path: Path, **sections) -> Path:
    raw = yaml.safe_load(path.read_text())
    for name in ("mutation", "policy"):
        raw.pop(name, None)
    path.write_text(yaml.safe_dump({**raw, **sections}))
    return path


@pytest.mark.parametrize("name", profiles.PROFILES)
def test_a_profile_fills_in_what_the_file_leaves_out(project, name):
    config = load(write(project(), policy={"profile": name}))
    profile = profiles.PROFILES[name]
    rules = lvef.policy_record(config.policy, True, config.mutation)
    assert rules["profile"] == {"name": name, "version": "1", "changed": []}
    for key, value in profile.policy.items():
        assert rules[key] == value, key
    assert config.mutation.fault_classes == CLASSES and config.mutation.certified
    assert config.mutation.max_mutants == profile.mutation["max_mutants"]


def test_what_the_file_says_wins_and_is_named(project):
    path = write(project(), policy={"profile": "milestone", "min_completeness": 1.0},
                 mutation={"held_out_threshold": 0.8, "max_mutants": 50})  # fmt: skip
    config = load(path)
    assert config.policy.min_held_out_effectiveness == 0.8 and config.mutation.max_mutants == 50
    rules = lvef.policy_record(config.policy, True, config.mutation)
    assert rules["profile"]["changed"] == [
        "mutation.max_mutants", "policy.min_completeness", "policy.min_held_out_effectiveness",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("sections", "said"),
    [
        ({"policy": {"profile": "tapeout"}}, "policy.profile"),
        ({"policy": {"blocking": ["everything"]}}, "policy.blocking"),
        ({"policy": {"profile": "milestone"}, "mutation": {"method": "bounded"}}, "certified"),
        ({"mutation": {"method": "bounded", "max_mutants": 0}}, "max_mutants"),
        ({"mutation": {"method": "bounded", "fault_classes": ["operator", "case_drop"]}},
         "certified"),
    ],
)  # fmt: skip
def test_a_wrong_setting_is_an_error(project, sections, said):
    with pytest.raises(ConfigError, match=said):
        load(write(project(), **sections))


def test_the_defaults_are_the_rules_of_a_milestone(project):
    rules = lvef.policy_record(load(write(project())).policy, False)
    milestone = profiles.PROFILES["milestone"].policy
    others = {"accept_advisory", "blocking"}  # a record of LVEF 1.0 has none of them
    assert {k: rules[k] for k in milestone.keys() - others} == {
        k: v for k, v in milestone.items() if k not in others
    }
    assert profiles.PROFILES["milestone"].policy["blocking"] == list(profiles.BLOCKING)


def record(name: str, **changes) -> dict:
    given = json.loads((CASES / name / conformance.INPUT).read_text())
    given["policy"] |= changes
    out = conformance.run(given)
    return {**given["evidence"], **out, "acceptance_policy": given["policy"]}


def test_enforce_accepts_advice_only_if_the_policy_says_so():
    blocked, advice = record("02_blocking_and_advisory"), record("03_only_advisory")
    assert lvef.label(blocked) == "Conditional (1 blocking, 3 advisory)"
    assert modes.exit_code(advice, modes.ENFORCE) == modes.ACCEPTED
    assert modes.exit_code(blocked, modes.ENFORCE) == modes.NOT_ACCEPTED
    still = record("02_blocking_and_advisory", accept_advisory=True)
    assert modes.exit_code(still, modes.ENFORCE) == modes.NOT_ACCEPTED
    strict = record("03_only_advisory", accept_advisory=False)
    assert modes.exit_code(strict, modes.ENFORCE) == modes.NOT_ACCEPTED


STANDARD = {
    "method": "certified", "fault_classes": list(CLASSES), "held_out_fraction": 0.4,
    "equivalence": True, "coi_targets": [], "holdout_families": [], "holdout_families_drawn": 0,
}  # fmt: skip


@pytest.mark.parametrize(
    ("change", "engine", "standard"),
    [
        ({}, "slang-ast", True), ({}, "tokens", False),
        ({"fault_classes": list(CLASSES_1_0)}, "slang-ast", False),
        ({"coi_targets": ["q_o"]}, "slang-ast", False), ({"seed": 9}, "slang-ast", True),
    ],
)  # fmt: skip
def test_the_standard_catalogue_is_that_of_nobodys_choice(change, engine, standard):
    found = profiles.catalogue({**STANDARD, **change}, engine)
    assert found == (profiles.STANDARD if standard else None)


def two_designs(certified_record: dict) -> tuple[dict, dict]:
    old, new = copy.deepcopy(certified_record), copy.deepcopy(certified_record)
    new["top"] = "another_block"
    return old, new


def test_two_designs_with_the_standard_catalogue_are_profile_comparable(certified_record):
    old, new = two_designs(certified_record)
    assert compare.records(old, new)["eligibility"] == compare.RESET
    for one in (old, new):
        one["catalogue_settings"]["profile"] = profiles.STANDARD
    found = compare.records(old, new)
    assert found["eligibility"] == compare.PROFILE and found["rates"]
    text = compare.text(found)
    assert "WARNING: These are two designs." in text and compare.PROFILE in text
    new["catalogue_settings"]["profile"] = None
    found = compare.records(old, new)
    assert found["eligibility"] == compare.RESET and "warning" not in found
