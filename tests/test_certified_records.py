"""The sealed records of LVEF 2.0: each one is whole, follows from its own evidence, and has the
hidden half that was promised before the run. README.md shows what they say."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from lemma_gate import salt, verdicts
from lemma_gate.lvef import SCHEMA_VERSION
from lemma_gate.report import DIGEST, cross_host_digest, digest

ROOT = Path(__file__).parents[1]
SEALED = sorted(p.parent for p in ROOT.glob("benchmarks/*/certified/attestation.json"))
SPLITS = ("tuning", "held_out")


def read(folder: Path, name: str = "attestation.json") -> dict:
    return json.loads((folder / name).read_text(encoding="utf-8"))


@pytest.fixture(params=SEALED, ids=lambda p: p.parent.name)
def sealed(request) -> Path:
    return request.param


def test_the_record_is_whole(sealed):
    record = read(sealed)
    assert record["schema_version"] == SCHEMA_VERSION
    assert record[DIGEST] == digest(record)


def test_the_hidden_half_was_promised_before_the_run(sealed):
    record, promise = read(sealed), read(sealed, "holdout_commitment.json")
    secret = (sealed / "revealed_salt.txt").read_text(encoding="utf-8").strip()
    kept = record["stages"]["mutation"]["commitments"]
    assert record["acceptance_policy"]["held_out_sha256"] == promise["held_out_sha256"]
    assert kept["held_out_sha256"] == promise["held_out_sha256"]
    assert kept["salt_sha256"] == promise["salt_sha256"] == salt.commitment(secret)
    assert record["dimensions"]["assessment_mode"] == "PREDECLARED_HOLDOUT"


def test_every_fault_that_can_be_graded_was_graded(sealed):
    record = read(sealed)
    for split in SPLITS:
        effectiveness = record["dimensions"]["assertion_effectiveness"][split]
        assert effectiveness["basis"] == "CENSUS"
        assert "exact_95" not in effectiveness["certified"]


def test_the_counts_follow_from_the_rows(sealed):
    for split in SPLITS:
        score = read(sealed)["stages"]["mutation"][split]
        classes = [row["class"] for row in score["mutants"]]
        killed = sum(c in verdicts.KILLS for c in classes)
        equivalent = classes.count("PROVEN_EQUIVALENT_DESIGN")
        assert (score["killed"], score["total"]) == (killed, len(classes))
        assert score["certified_escapes"] == classes.count("CERTIFIED_ESCAPE")
        assert score["certified_kill_rate"] == round(killed / (len(classes) - equivalent), 4)


def test_the_suite_is_the_one_of_the_older_record(sealed):
    """Nobody has changed an assertion for the certified run."""
    record, older = read(sealed), read(sealed.parent)
    names = [n for n in record["source"]["files_sha256"] if record["input_roles"][n] == "sva"]
    assert names
    for name in names:
        assert record["source"]["files_sha256"][name] == older["source"]["files_sha256"][name]


def test_its_own_files_are_the_graded_ones(sealed):
    for name, value in read(sealed)["source"]["files_sha256"].items():
        path = sealed / name if name == "lemma.yaml" else sealed.parent / name
        if path.is_file():  # the files of upstream are fetched, and not in the repository
            assert hashlib.sha256(path.read_bytes()).hexdigest() == value, name


def test_x64_linux_has_the_same_result(sealed):
    if not (sealed / "attestation_x64_linux.json").is_file():
        pytest.skip("the first CI run makes it")
    other = read(sealed, "attestation_x64_linux.json")
    assert other["container"]["platform"] == "linux-x64"
    assert cross_host_digest(other) == cross_host_digest(read(sealed))


def test_no_path_of_a_machine_is_in_a_record(sealed):
    for path in sealed.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "/Users/" not in text and "/private/" not in text, path.name


def test_the_readme_shows_the_records():
    script = ROOT / "benchmarks" / "certified_table.py"
    spec = importlib.util.spec_from_file_location("certified_table", script)
    tables = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tables)
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert tables.written(text) == text
