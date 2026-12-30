"""The two-state boundary: every record names it, and nothing about X or Z passes by accident."""

import json
from pathlib import Path

import pytest
from conftest import AT, GOOD

from lemma_gate import html_report, report
from lemma_gate.cli import main
from lemma_gate.interop import Evidence, intoto
from lemma_gate.lowering import UnsupportedSVA, lower

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/lvef_2_0.schema.json").read_text())
MODEL = "two_state_formal_only"


def gate(config: Path, out: Path) -> tuple[int, dict]:
    code = main(["check", "--config", str(config), "--out", str(out), "--jobs", "2"])
    return code, json.loads((out / "attestation.json").read_text())


@pytest.fixture
def named(certified_record) -> dict:
    body = {k: v for k, v in certified_record.items() if k != report.DIGEST}
    body[report.SEMANTIC_MODEL] = MODEL
    body["tools"] = {**body["tools"], "lemma-gate": "1.1.1"}
    return {**body, report.DIGEST: report.digest(body)}


def test_the_name_is_the_same_in_the_code_the_schema_and_the_method():
    assert SCHEMA["properties"]["semantic_model"]["const"] == MODEL == report.TWO_STATE
    assert "semantic_model" not in SCHEMA["required"], "the records of 1.0 and 1.1 are valid"
    for name in ("docs/LVEF_v2_0.md", "README.md"):
        assert MODEL in (ROOT / name).read_text()


def test_the_reports_and_the_predicate_say_it(named):
    assert f"- Semantic model: `{MODEL}`" in report.render(named)
    assert report.SEMANTICS[MODEL] in report.render(named).split("## Limits")[1]
    page = html_report.render(html_report.Material(named))
    assert MODEL in page.split('id="limits"')[1]
    assert intoto.predicate(Evidence(named, ROOT))["semantic_model"] == MODEL


def test_an_older_record_is_drawn_as_before(certified_record):
    assert report.SEMANTIC_MODEL not in certified_record
    assert MODEL not in report.render(certified_record)
    assert MODEL not in html_report.render(html_report.Material(certified_record))
    assert "semantic_model" not in intoto.predicate(Evidence(certified_record, ROOT))


def test_the_digest_covers_it_and_the_replay_of_an_older_record_leaves_it_out(named):
    other = {**named, report.SEMANTIC_MODEL: "four_state"}
    assert report.digest(other) != named[report.DIGEST]
    older = report.as_version(named, "1.1.0")
    assert report.SEMANTIC_MODEL not in older
    assert report.as_version(named, "1.1.1")[report.SEMANTIC_MODEL] == MODEL
    assert report.same_result(older, named)


@pytest.mark.parametrize("call", ["!$isunknown(q)", "$countbits(q, 'x) == 0"])
def test_a_question_about_unknown_values_is_refused(call):
    with pytest.raises(UnsupportedSVA, match="'a': "):
        lower(f"a: assert property (@(posedge c) {call});")


@pytest.mark.eda
@pytest.mark.parametrize("method", ["certified", "bounded"])
def test_a_run_writes_it_only_into_a_record_of_lvef_2(project, tmp_path, method):
    path = project(GOOD, mutation={"method": method})
    _, found = gate(path, tmp_path / "out")
    assert found.get("semantic_model") == (MODEL if method == "certified" else None)


@pytest.mark.eda
@pytest.mark.parametrize(
    ("body", "ends"),
    [
        ("out_valid !== 1'bx", "fails"),
        ("out_valid === 1'bx", "fails"),
        ("(^{out_valid, in_ready}) !== 1'bx", "fails"),
        ("out_valid !== 1'bz", "unsupported"),
    ],
)
def test_an_assertion_about_x_or_z_never_passes(project, tmp_path, body, ends):
    code, found = gate(project(GOOD + f"a_known: assert property ({AT} {body});"), tmp_path / "out")
    soundness = found["stages"]["soundness"]
    assert code == 1 and found["verdict"] == "FAIL"
    if ends == "fails":
        assert {f["assertion"] for f in soundness["failures"]} == {"a_known"}
    else:
        assert found["disposition"] == "UNSUPPORTED" and soundness["status"] == "NOT_RUN"
