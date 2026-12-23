"""The gate from the command line, with the real tools."""

import hashlib
import json

import pytest
from conftest import AT, GOOD, RTL

from lemma_gate import report
from lemma_gate.cli import main

pytestmark = pytest.mark.eda


def gate(config, out) -> tuple[int, dict]:
    code = main(["check", "--config", str(config), "--out", str(out), "--jobs", "2"])
    path = out / "attestation.json"
    return code, json.loads(path.read_text()) if path.is_file() else {}


def test_good_design_passes_and_the_attestation_is_reproducible(project, tmp_path):
    config = project()
    code, first = gate(config, tmp_path / "one")
    assert (code, first["verdict"], first["failed_stages"]) == (0, "PASS", [])
    mutation = first["stages"]["mutation"]
    assert mutation["held_out"]["killed"] > 0
    assert mutation["tuning"]["total"] + mutation["held_out"]["total"] > 10

    # The digest and the file hashes can be checked without lemma-gate.
    body = {k: v for k, v in first.items() if k != "attestation_sha256"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert hashlib.sha256(canonical.encode()).hexdigest() == first["attestation_sha256"]
    for name, digest in first["source"]["files_sha256"].items():
        assert hashlib.sha256((config.parent / name).read_bytes()).hexdigest() == digest

    gate(config, tmp_path / "two")
    for name in ("attestation.json", "REPORT.md"):
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes()
    assert str(tmp_path) not in (tmp_path / "one" / "attestation.json").read_text()
    assert report.render(first) == (tmp_path / "one" / "REPORT.md").read_text()


def test_false_assertion_fails_and_mutants_are_not_graded(project, tmp_path):
    body = GOOD + f"a_wrong: assert property ({AT} in_valid |=> out_valid && !out_ready);"
    code, result = gate(project(body), tmp_path / "out")
    assert code == 1
    assert result["failed_stages"] == ["soundness", "mutation"]
    assert {f["assertion"] for f in result["stages"]["soundness"]["failures"]} == {"a_wrong"}
    assert result["stages"]["mutation"] == {"status": "NOT_RUN"}


@pytest.mark.parametrize(
    ("extra", "name"),
    [
        ("a_dead: assert property ({at} out_valid && in_ready |-> 1'b0);", "lemma_trigger_a_dead"),
        ("a_dead: assert property ({at} out_valid && in_ready |=> 1'b0);", "lemma_trigger_a_dead"),
        ("c_dead: cover property ({at} out_valid && in_ready);", "c_dead"),
    ],
)
def test_vacuous_assertion_or_dead_cover_fails(project, tmp_path, extra, name):
    code, result = gate(project(GOOD + extra.format(at=AT)), tmp_path / "out")
    assert code == 1
    assert result["stages"]["soundness"]["status"] == "PASS"  # it holds, but only vacuously
    assert result["stages"]["non_vacuity"]["reasons"] == [f"unreachable: {name}"]


def test_contradictory_assumptions_are_vacuous(project, tmp_path):
    body = GOOD + "m_never: assume property (@(posedge clk) !in_valid);"
    code, result = gate(project(body), tmp_path / "out")
    assert code == 1
    assert result["stages"]["non_vacuity"]["status"] == "FAIL"


def test_unbound_checker_fails(project, tmp_path):
    code, result = gate(project(bind=False), tmp_path / "out")
    assert code == 1
    assert "is the checker bound?" in " ".join(result["stages"]["soundness"]["reasons"])


def test_missing_required_cover_fails(project, tmp_path):
    config = project(formal={"depth": 6, "required_covers": ["c_deleted"]})
    code, result = gate(config, tmp_path / "out")
    assert code == 1
    assert "c_deleted" in result["stages"]["non_vacuity"]["reasons"][0]


def test_weak_assertions_fail_the_held_out_grade(project, tmp_path):
    body = f"a_ready: assert property ({AT} in_ready == !out_valid);"
    body += f"c_full: cover property ({AT} out_valid);"
    code, result = gate(project(body), tmp_path / "out")
    assert code == 1
    assert result["failed_stages"] == ["mutation"]
    held_out = result["stages"]["mutation"]["held_out"]
    assert held_out["killed"] < held_out["total"]
    text = (tmp_path / "out" / "REPORT.md").read_text()
    assert all(m["id"] in text for m in held_out["mutants"] if m["outcome"] != "killed")


def test_lint_warning_fails_unless_waived(project, tmp_path):
    design = RTL.replace("  assign in_ready", "  logic stray;\n  assign in_ready")
    code, result = gate(project(design=design), tmp_path / "strict")
    assert code == 1
    assert result["failed_stages"] == ["lint"]
    message = result["stages"]["lint"]["rtl_strict"]["messages"][0]
    assert (message["file"], message["line"]) == ("slot.sv", 11)
    waived = project(design=design, lint={"waive": [message["rule"]]})
    assert gate(waived, tmp_path / "waived")[0] == 0


def test_portability_error_fails(project, tmp_path):
    body = GOOD + "\n(* anyconst *) logic k;\na_k: assert property (@(posedge clk) k || !k);"
    code, result = gate(project(body), tmp_path / "out")
    assert code == 1
    assert "portability" in result["failed_stages"]


def test_syntax_error_is_a_failed_gate_with_a_location(project, tmp_path):
    code, result = gate(project(design=RTL.replace("endmodule", "")), tmp_path / "out")
    assert code == 1
    assert result["stages"]["soundness"] == {"status": "NOT_RUN"}


def test_unsupported_property_and_foreign_output_directory_do_not_run(project, tmp_path, capsys):
    config = project(GOOD + f"a_seq: assert property ({AT} in_valid ##1 in_valid);")
    assert gate(config, tmp_path / "out") == (2, {})
    assert "a_seq" in capsys.readouterr().err
    foreign = tmp_path / "mine"
    foreign.mkdir()
    (foreign / "notes.txt").write_text("keep")
    assert gate(project(), foreign)[0] == 2
    assert (foreign / "notes.txt").read_text() == "keep"
