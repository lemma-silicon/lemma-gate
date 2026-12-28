"""Glass box: whatever the attestation decides, it names the file, the line and the rule."""

import json
from pathlib import Path

import pytest
from conftest import AT, GOOD

from lemma_gate import verdicts
from lemma_gate.config import load
from lemma_gate.pipeline import run_check

SUITE = (
    """
  // @req:RESET
"""
    + GOOD.replace("a_reset", "a_after_reset").strip("\n")
    + f"""
  m_quiet: assume property ({AT} in_data == 4'd3);
  // @req:ORDER
  a_order: assert property ({AT} out_valid && !out_ready |=> out_valid);
"""
)


@pytest.mark.eda
def test_every_decision_points_to_its_source(project, tmp_path):
    path = project(
        SUITE,
        requirements=[{"id": "ORDER", "text": "Data waits."}, {"id": "NEVER"}],
        output_qualifiers={"out_data": "out_valid"},
        policy={"name": "traced", "min_requirement_coverage": 0.5},
    )
    record = run_check(load(path), tmp_path / "out", 4)
    record = json.loads(json.dumps(record))  # as it stands in attestation.json
    folder = path.parent
    files = {p.name: p.read_text().splitlines() for p in folder.iterdir()}

    def line(pointer: dict) -> str:
        """The text at a pointer, which has to name a kind or a rule as well."""
        assert pointer.get("ast_kind") or pointer.get("rule_id"), pointer
        assert pointer["file"] in files and 1 <= pointer["line"] <= len(files[pointer["file"]])
        return files[pointer["file"]][pointer["line"] - 1]

    # Every mutant, killed or not.
    mutation = record["stages"]["mutation"]
    rows = [r for split in ("tuning", "held_out") for r in mutation[split]["mutants"]]
    assert rows
    for row in rows:
        assert row["ast_kind"] and row["rule_id"]
        assert row["original"].split("\n")[0].strip()[:12] in line(row)

    # Every assumption that hides one, and every qualifier that excuses one.
    masked = [r for r in rows if r["class"] == verdicts.MASKED]
    excused = [r for r in rows if r["class"] == verdicts.PROTOCOL]
    assert masked and excused
    for row in masked:
        for mask in row["masked_by"]:
            assert mask["ast_kind"] and mask["rule_id"] and mask["name"] in line(mask)
    for row in excused:
        for rule in row["excused_by"]:
            assert rule["ast_kind"] and rule["rule_id"] and rule["output"] in line(rule)

    # Every requirement, and every link to an assertion.
    matrix = record["requirement_traceability"]
    assert {r["id"]: r["status"] for r in matrix["requirements"]} == {
        "ORDER": "PROVEN", "NEVER": "MISSING",
    }  # fmt: skip
    for one in matrix["requirements"]:
        assert one["ast_kind"] and one["rule_id"] and one["id"] in line(one)
        for link in one["assertions"]:
            assert link["ast_kind"] and link["rule_id"] and link["name"] in line(link)
            assert one["id"] in line(link["tag"])
    assert [t["id"] for t in matrix["tags_without_requirement"]] == ["RESET"]

    # Every assertion that was compared with the RTL.
    for one in record["copy_check"]["assertions"]:
        assert one["ast_kind"] and one["rule_id"] and one["name"] in line(one)

    # Every criterion of the policy, and those that decided.
    basis = record["disposition_basis"]
    assert basis["decided_by"]
    for one in [c["source"] for c in basis["criteria"]] + basis["decided_by"]:
        assert one["ast_kind"] == "YamlMapping" and one["rule_id"].startswith("lvef.")
        assert Path(one["file"]).name == "lemma.yaml" and one["line"] >= 1
    coverage = next(c for c in basis["criteria"] if c["id"] == "requirement_coverage")
    assert "min_requirement_coverage" in line(coverage["source"])
