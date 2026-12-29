"""The blind benchmark: the sealed files are unchanged, and only the rule took anything out."""

import hashlib
import json
import re
import subprocess
from itertools import pairwise
from pathlib import Path

import pytest
import yaml

from lemma_gate import real_defects

HERE = Path(__file__).resolve().parents[1] / "benchmarks/blind_defects"
SEALED = json.loads((HERE / "sealed.json").read_text())["files"]
TAKEN = json.loads((HERE / "candidates.json").read_text())["taken"]
KNOWN = {e["id"] for e in real_defects.read(HERE.parent / "real_defects/defects.yaml")}


def test_no_suite_was_edited_after_the_seal():
    for name, wanted in SEALED.items():
        if not name.endswith(".py"):  # a script may be corrected, and the history shows it
            assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == wanted, name
    suites = {str(p.relative_to(HERE)) for p in HERE.glob("*/*_sva.sv")}
    assert suites == {n for n in SEALED if n.endswith("_sva.sv")}


def test_every_chosen_defect_is_in_the_benchmark():
    entries = real_defects.read(HERE / "defects.yaml")
    assert [e["id"] for e in entries] == [t["module"] for t in TAKEN]
    assert [e["commit"] for e in entries] == [t["fix"] for t in TAKEN]
    assert not KNOWN & {t["module"] for t in TAKEN}


@pytest.mark.parametrize("name", [t["module"] for t in TAKEN])
def test_the_specification_is_the_start_of_the_old_file(name):
    """The author saw the file before the fix, up to the end of the port list, and no more."""
    (old,) = (HERE / name / "defective").iterdir()
    spec = (HERE / name / "SPEC.txt").read_text().rstrip()
    assert old.read_text().startswith(spec) and spec.endswith(");")
    assert "always" not in re.sub(r"//.*|/\*.*?\*/", "", spec, flags=re.S)


@pytest.mark.parametrize("name", [t["module"] for t in TAKEN])
def test_the_rule_took_out_what_is_listed_and_no_assumption(name):
    gone = json.loads((HERE / name / "adjusted.json").read_text())["taken_out"]
    config = yaml.safe_load((HERE / name / "lemma.yaml").read_text())
    assert config.get("suite", {}).get("set_aside", []) == sorted(gone)
    suite = (HERE / name / f"{name}_sva.sv").read_text()
    assert not set(gone) & set(re.findall(r"^\s*(\w+)\s*:\s*assume\b", suite, re.M))


def test_the_history_has_the_steps_in_order():
    """The protocol, then the choice, then the seal, then the first file of a module."""

    def first(path: str) -> str:
        words = ["git", "log", "--diff-filter=A", "--format=%H", "--", str(HERE / path)]
        done = subprocess.run(words, cwd=HERE, capture_output=True, text=True, check=False)
        return done.stdout.split()[-1] if done.stdout.split() else ""

    steps = [first(p) for p in ("PROTOCOL.md", "candidates.json", "sealed.json", "defects.yaml")]
    if not all(steps):
        pytest.skip("this checkout does not have the history")
    assert len(set(steps)) == 4
    for before, after in pairwise(steps):
        words = ["git", "merge-base", "--is-ancestor", before, after]
        assert subprocess.run(words, cwd=HERE, check=False).returncode == 0
