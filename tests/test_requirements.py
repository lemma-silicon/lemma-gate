"""Requirement tags on assertions, the matrix that they give, and the policy that asks for it."""

import json

import pytest
import yaml

from lemma_gate import lvef, pipeline, report
from lemma_gate.config import ConfigError, load
from lemma_gate.requirements import tags
from tests.test_channel28_invariance import AT, CONFIG, RTL, SVA

TEXT = """\
// @req:A-1
a_one: assert property (@(posedge clk) x);
a_two: assert property (@(posedge clk) x); // @req:A-2, A-3
a_three: assert property (
  @(posedge clk) x  /* @req:A-4 */
);
/* a long comment
   @req:A-5 @req:A-6 */

`ASSERT(FourA, x)
`ASSERT(FiveA, x) // @req:A-7.
string s = "// @req:NO";
// @req:A-8
always_comb y = x;
a_six: assert property (@(posedge clk) x) else begin $error("no"); end // @req:A-9
"""


def test_a_tag_belongs_to_the_assertion_it_stands_at():
    names = ["a_one", "a_two", "a_three", "FourA", "FiveA", "a_six"]
    found = [(t.id, t.assertion, t.line) for t in tags(TEXT, "x.sv", names, {})]
    assert found == [
        ("A-1", "a_one", 1), ("A-2", "a_two", 3), ("A-3", "a_two", 3), ("A-4", "a_three", 5),
        ("A-5", "FourA", 8), ("A-6", "FourA", 8), ("A-7", "FiveA", 11), ("A-8", "", 13),
        ("A-9", "a_six", 15),
    ]  # fmt: skip


def test_assertions_with_one_label_are_told_apart():
    text = "a: assert property (x); // @req:R1\na: assert property (y); // @req:R2\n"
    found = tags(text, "x.sv", ["a", "a_2"], {"a_2": "a"})
    assert [(t.id, t.assertion) for t in found] == [("R1", "a"), ("R2", "a_2")]


WANTED = [
    {"id": "LOCK-1", "text": "The lock is sticky."}, {"id": "LOCK-2", "text": "It can be set."},
    "ERR-1", "NOBODY-1",
]  # fmt: skip
TAGGED = (
    SVA.replace("  a_sticky:", "  // @req:LOCK-1\n  a_sticky:")
    .replace("|=> locked_o);\n  a_frozen", "|=> locked_o); // @req:LOCK-2, STRAY-1\n  a_frozen")
    .replace("  a_error:", "  // @req:ERR-1\n  a_error:")
)


@pytest.fixture
def check(tmp_path):
    def run(suite: str = TAGGED, name: str = "out", **changes) -> dict:
        (tmp_path / "design.sv").write_text(RTL)
        (tmp_path / "design_sva.sv").write_text(suite)
        mutation = {**CONFIG["mutation"], "fault_classes": ["operator"], "max_mutants": 10,
                    "tuning_threshold": 0, "held_out_threshold": 0}  # fmt: skip
        config = {**CONFIG, "mutation": mutation, "requirements": WANTED, **changes}
        (tmp_path / "lemma.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
        return pipeline.run_check(load(tmp_path / "lemma.yaml"), tmp_path / name, 4)

    return run


def criterion(record: dict, name: str = "requirement_coverage") -> dict | None:
    return next((c for c in record["disposition_basis"]["criteria"] if c["id"] == name), None)


@pytest.mark.eda
def test_the_matrix_names_every_requirement(check, tmp_path):
    record = check(policy={"min_requirement_coverage": 0.75})
    matrix = record["requirement_traceability"]
    rows = {r["id"]: r for r in matrix["requirements"]}
    assert {i: r["status"] for i, r in rows.items()} == {
        "LOCK-1": "PROVEN", "LOCK-2": "PROVEN", "ERR-1": "PROVEN", "NOBODY-1": "MISSING",
    }  # fmt: skip
    assert matrix["coverage"] == {"proven": 3, "of": 4} and matrix["declared"]
    assert [t["id"] for t in matrix["tags_without_requirement"]] == ["STRAY-1"]
    assert "a_frozen" in matrix["untagged_assertions"]

    # Every link says where both of its ends stand.
    text = (tmp_path / "lemma.yaml").read_text().splitlines()
    assert "LOCK-1" in text[rows["LOCK-1"]["line"] - 1]
    (link,) = rows["LOCK-1"]["assertions"]
    lines = TAGGED.splitlines()
    assert "a_sticky" in lines[link["line"] - 1] and "@req" in lines[link["tag"]["line"] - 1]
    assert link["rule_id"] == "@req:LOCK-1" and link["ast_kind"] == "ConcurrentAssertion"

    found = criterion(record)
    assert found["result"] == lvef.MET and "3 of 4; NOBODY-1 MISSING" in found["measured"]
    assert found["source"]["rule_id"] == "lvef.policy.requirement_coverage"
    assert "min_requirement_coverage" in text[found["source"]["line"] - 1]
    kinds = {p["kind"] for p in record["disposition_basis"]["open_points"]}
    assert {"requirement_not_proven", "requirement_tag_astray"} <= kinds
    assert record["disposition"] == lvef.CONDITIONAL, record["disposition_basis"]["decided_by"]
    shown = report.text(record) and (tmp_path / "out" / "REPORT.md").read_text()
    assert "## Requirements" in shown and "| NOBODY-1 | MISSING |" in shown


@pytest.mark.eda
def test_too_little_coverage_fails_the_policy(check):
    record = check(policy={"min_requirement_coverage": 0.8})
    assert criterion(record)["result"] == lvef.NOT_MET
    assert record["disposition"] == lvef.REVIEW_REQUIRED
    assert "requirement_coverage" in [
        d["criterion"] for d in record["disposition_basis"]["decided_by"]
    ]


@pytest.mark.eda
def test_what_fails_or_never_happens_is_unknown(check):
    suite = TAGGED.replace("we_i && locked_o |=> err_o", "we_i && locked_o |=> !err_o").replace(
        "set_lock_i |=> locked_o", "set_lock_i && !set_lock_i |=> locked_o"
    )
    record = check(suite, policy={"min_requirement_coverage": 0.5})
    rows = {r["id"]: r for r in record["requirement_traceability"]["requirements"]}
    assert rows["ERR-1"]["status"] == "UNKNOWN" and "a_error: it fails" in rows["ERR-1"]["because"]
    assert rows["LOCK-2"]["status"] == "UNKNOWN"
    assert record["disposition"] == lvef.REVIEW_REQUIRED


def test_the_status_of_an_assertion_is_what_the_engines_know():
    from lemma_gate.requirements import _status

    golden = {
        "soundness": {"status": "FAIL", "bmc": "PASS", "prove": "TIMEOUT", "failures": [],
                      "assertions": ["a", "b", "c"], "unproven": ["b"]},
        "non_vacuity": {"covers": {"lemma_trigger_c": False}},
    }  # fmt: skip
    assert [_status(n, golden)[0] for n in "abcd"] == ["BOUNDED", "BOUNDED", "UNKNOWN", "UNKNOWN"]
    golden["soundness"] |= {"status": "PASS", "prove": "PASS", "unproven": []}
    assert [_status(n, golden)[0] for n in "ab"] == ["PROVEN", "PROVEN"]
    golden["soundness"]["status"] = "NOT_RUN"
    assert _status("a", golden)[0] == "UNKNOWN"


@pytest.mark.eda
def test_a_requirement_that_only_a_copy_checks_is_unknown(check):
    from tests.test_distance import COPY

    only = COPY.replace("  a_copy:", "  // @req:ERR-1\n  a_copy:")
    suite = TAGGED.replace("  // @req:ERR-1\n", "") + only
    rows = {r["id"]: r for r in check(suite)["requirement_traceability"]["requirements"]}
    assert rows["ERR-1"]["status"] == "UNKNOWN" and "a_copy" in rows["ERR-1"]["because"]
    assert rows["ERR-1"]["assertions"][0]["rtl_copy_suspect"] is True


@pytest.mark.eda
def test_tags_alone_give_a_matrix_too(check):
    matrix = check(requirements=[])["requirement_traceability"]
    assert not matrix["declared"]
    assert [r["id"] for r in matrix["requirements"]] == ["ERR-1", "LOCK-1", "LOCK-2", "STRAY-1"]
    assert "requirement_traceability" not in check(SVA, "plain", requirements=[])


def test_the_policy_needs_a_list(tmp_path):
    (tmp_path / "design.sv").write_text(RTL)
    (tmp_path / "design_sva.sv").write_text(SVA)
    path = tmp_path / "lemma.yaml"
    path.write_text(yaml.safe_dump({**CONFIG, "policy": {"min_requirement_coverage": 0.5}}))
    with pytest.raises(ConfigError, match="needs a list of 'requirements'"):
        load(path)
    path.write_text(yaml.safe_dump({**CONFIG, "requirements": ["A", {"id": "A"}]}))
    with pytest.raises(ConfigError, match="twice"):
        load(path)
    assert json.dumps(AT)
