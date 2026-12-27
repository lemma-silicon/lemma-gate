"""The reference cases of LVEF 2.0, byte for byte."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

from lemma_gate import conformance, lvef, profiles
from lemma_gate.classes import CLASSES
from lemma_gate.cli import main
from lemma_gate.config import Policy

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "conformance/cases"
NAMES = sorted(p.name for p in CASES.iterdir())
SCHEMA = json.loads((ROOT / "schemas/lvef_2_0.schema.json").read_text())
METHOD = (ROOT / "docs/LVEF_v2_0.md").read_text()


def read(name: str, file: str) -> dict:
    return json.loads((CASES / name / file).read_text())


@pytest.mark.parametrize("name", NAMES)
def test_each_case_comes_out_byte_for_byte(name):
    made = conformance.text(conformance.run(read(name, conformance.INPUT)))
    assert made.encode() == (CASES / name / conformance.EXPECTED).read_bytes()


@pytest.mark.parametrize("name", NAMES)
def test_the_assessment_of_each_case_is_valid_for_the_schema(name):
    """The evidence is made up and short, so only the blocks of LVEF are looked at."""
    out, given = read(name, conformance.EXPECTED), read(name, conformance.INPUT)
    blocks = {k: SCHEMA["properties"][k] for k in
              ("dimensions", "disposition", "disposition_basis", "acceptance_policy")}  # fmt: skip
    schema = {
        "$schema": SCHEMA["$schema"], "$defs": SCHEMA["$defs"], "type": "object",
        "properties": blocks, "required": [*blocks], "allOf": SCHEMA["allOf"][:4],
    }  # fmt: skip
    record = {k: out[k] for k in blocks if k in out} | {"acceptance_policy": given["policy"]}
    problems = jsonschema.Draft202012Validator(schema).iter_errors(record)
    assert [f"{list(p.absolute_path)}: {p.message[:200]}" for p in problems] == []


def test_the_cases_are_those_of_the_script(tmp_path):
    """Whoever changes a case has to change the values that were worked out by hand too."""
    shutil.copytree(ROOT / "conformance", tmp_path / "conformance")
    shutil.copytree(ROOT / "lemma_gate", tmp_path / "lemma_gate",
                    ignore=shutil.ignore_patterns("__pycache__"))  # fmt: skip
    shutil.rmtree(tmp_path / "conformance/cases")
    subprocess.run([sys.executable, "conformance/make_cases.py"], cwd=tmp_path, check=True)
    for path in CASES.glob("*/*.json"):
        assert (tmp_path / "conformance/cases" / path.relative_to(CASES)).read_bytes() == (
            path.read_bytes()
        ), path


def test_every_disposition_and_severity_has_a_case():
    found = [read(name, conformance.EXPECTED) for name in NAMES]
    assert {out["disposition"] for out in found} == set(lvef.DISPOSITIONS)
    points = [p for out in found for p in out["disposition_basis"]["open_points"]]
    assert {p["severity"] for p in points} == {lvef.BLOCKING, lvef.ADVISORY}
    assert (
        f"These are {len(NAMES)} reference inputs" in (ROOT / "conformance/README.md").read_text()
    )


def test_the_command_says_which_case_differs(tmp_path, capsys):
    assert main(["conformance", str(CASES)]) == 0
    assert f"{len(NAMES)} of {len(NAMES)} cases conform to lvef-2.0" in capsys.readouterr().out
    shutil.copytree(CASES, tmp_path / "cases")
    path = tmp_path / "cases" / NAMES[1] / conformance.EXPECTED
    path.write_text(path.read_text().replace('"count": 1', '"count": 2', 1))
    assert main(["conformance", str(tmp_path / "cases")]) == 1
    assert f"DIFFERS   {NAMES[1]}" in capsys.readouterr().out
    assert main(["conformance", str(tmp_path / "nowhere")]) == 2


def test_the_schema_and_the_text_know_the_words_of_the_code():
    policy = SCHEMA["$defs"]["policy"]["properties"]
    assert set(policy) == {*Policy.__dataclass_fields__, "declared_by_customer"}
    assert SCHEMA["$defs"]["fault_class"]["enum"] == list(CLASSES)
    assert SCHEMA["$defs"]["open_point"]["properties"]["kind"]["enum"] == list(profiles.POINTS)
    assert SCHEMA["properties"]["disposition"]["enum"] == list(lvef.DISPOSITIONS)
    chapter = METHOD.split("\n**Open points** turn")[1].split("\n## 14. ")[0]
    for kind in profiles.POINTS:
        severity = lvef.BLOCKING if kind in profiles.BLOCKING else lvef.ADVISORY
        (line,) = [row for row in chapter.splitlines() if row.startswith(f"| `{kind}` |")]
        assert line.endswith(f"| `{severity}` |"), kind
    for name in (*CLASSES, *lvef.DISPOSITIONS, *profiles.PROFILES, profiles.STANDARD):
        assert f"`{name}`" in METHOD, name


def test_the_mapping_to_standards_claims_no_certification():
    chapter = METHOD.split("\n## 17. ")[1].split("\n## 18. ")[0]
    for name in ("IEEE 1800-2023", "CWE-1262", "CWE-1280", "CWE-1271", "ISO 26262", "safe fault",
                 "detected fault", "residual", "diagnostic coverage"):  # fmt: skip
        assert name in chapter, name
    assert "It is no claim of compliance" in chapter
    assert "no functional safety certification" in chapter
    assert "does not give or support an ASIL" in chapter
