"""``lemma-gate mirror``: one command from a directory to the reports."""

import json
import re
import time

import pytest
import yaml
from conftest import RTL
from test_suite import BINDER, CHECKER, INLINE, MACROS

from lemma_gate import assurance, onboard
from lemma_gate.cli import main
from lemma_gate.config import load
from lemma_gate.report import digest

# The checker of another block in the same directory, as a repository has it.
OTHER = """\
module other_fpv (input logic clk, rst_n);
  Other_A: assert property (@(posedge clk) rst_n);
endmodule
module other_bind_fpv;
  bind other other_fpv u_fpv (.*);
endmodule
"""


@pytest.fixture
def block(tmp_path):
    rtl, fpv = tmp_path / "hw" / "rtl", tmp_path / "hw" / "fpv"
    rtl.mkdir(parents=True)
    fpv.mkdir()
    (rtl / "asserts.svh").write_text(MACROS)
    (rtl / "slot.sv").write_text(INLINE)
    (fpv / "slot_fpv.sv").write_text(CHECKER)
    (fpv / "slot_bind_fpv.sv").write_text(BINDER)
    (fpv / "other_fpv.sv").write_text(OTHER)
    return tmp_path


def mirror(block, *more, out="grade", sva=True):
    words = ["mirror", str(block / "hw" / "rtl"), "--out-dir", str(block / out)]
    if sva:
        words += ["--sva", str(block / "hw" / "fpv")]
    return main([*words, "--max-workers", "2", *more])


def test_nothing_to_grade_is_an_error_and_no_checker_is_written(tmp_path, capsys):
    (tmp_path / "slot.sv").write_text(RTL)
    code = main(["mirror", str(tmp_path / "slot.sv"), "--out-dir", str(tmp_path / "grade")])
    assert code == 2 and "no assertions to grade" in capsys.readouterr().err
    assert not (tmp_path / "grade").exists()


def test_a_folder_that_holds_something_else_is_left_alone(block, capsys):
    (block / "grade").mkdir()
    (block / "grade" / "notes.txt").write_text("mine")
    assert mirror(block) == 2
    assert "not empty" in capsys.readouterr().err
    assert (block / "grade" / "notes.txt").read_text() == "mine"


def test_a_wrong_fault_class_is_an_error_before_anything_runs(block, capsys):
    began = time.monotonic()
    assert mirror(block, "--strict-coverage", "cwe_1262,cwe_9999") == 2
    assert "--strict-coverage" in capsys.readouterr().err
    assert time.monotonic() - began < 2 and not (block / "grade").exists()


def test_a_target_must_be_one_file_of_the_design(block, capsys):
    assert mirror(block, "--target", "nothing_here") == 2
    assert "--target" in capsys.readouterr().err


@pytest.mark.eda
def test_one_command_grades_an_unmodified_suite(block, capsys, monkeypatch):
    """No model is called, no source is changed, and what is left out is said."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-be-used")
    before = {p: p.read_bytes() for p in (block / "hw").rglob("*") if p.is_file()}
    code = mirror(block, "--sva-define", "FPV_ON", "--strict-coverage", "temporal")
    printed = capsys.readouterr().out
    assert code in (0, 1), printed
    assert before == {p: p.read_bytes() for p in (block / "hw").rglob("*") if p.is_file()}

    out = block / "grade"
    result = json.loads((out / "attestation.json").read_text())
    assert result["attestation_sha256"] == digest(result)
    names = set(result["stages"]["soundness"]["assertions"])
    assert names == {"Hold_A", "Load_A", "Done_A", "Ready_A", "Idle_A"}
    assert [a["name"] for a in result["suite"]["set_aside"]] == ["Drains_A"]
    assert "set aside    Drains_A" in printed and "other_fpv.sv" in printed
    assert "5 assertions pass" in printed
    record = result[assurance.RECORD]
    assert {r["name"] for r in record["assertions"]} == names
    classes = result["settings"]["strict_coverage_classes"]
    assert classes == ["temporal"]

    for name in ("report.html", "executive_triage.html", "REPORT.md", "witnesses.json",
                 "lemma-gate.sarif", "junit.xml", "lemma.yaml"):  # fmt: skip
        assert (out / name).stat().st_size, name
    short = (out / "executive_triage.html").read_text()
    assert short.count('class="sheet"') == 2 and "The assertions that pass" in short
    assert 'id="assurance"' in (out / "report.html").read_text()
    assert not list((out / "run").rglob("model")), "the solver models are left on the disk"

    # The config repeats the run without mirror, and gives the same grade.
    again = block / "again"
    assert main(["check", "--config", str(out / "lemma.yaml"), "--out", str(again), "--jobs",
                 "2"]) == code  # fmt: skip
    assert (again / "attestation.json").read_bytes() == (out / "attestation.json").read_bytes()
    # A second run may replace what the first one made.
    assert mirror(block, "--sva-define", "FPV_ON", "--strict-coverage", "temporal") == code


@pytest.mark.eda
def test_a_suite_that_stands_only_in_the_rtl(block):
    assert mirror(block, sva=False) in (0, 1)
    result = json.loads((block / "grade" / "attestation.json").read_text())
    assert set(result["stages"]["soundness"]["assertions"]) == {"Ready_A", "Idle_A"}
    assert mirror(block, "--no-inline", sva=False, out="none") == 2


@pytest.mark.eda
def test_an_assertion_that_fails_is_no_grade(block, capsys):
    path = block / "hw" / "rtl" / "slot.sv"
    path.write_text(path.read_text().replace("in_ready == !out_valid)", "in_ready == out_valid)"))
    assert mirror(block) == 1
    printed = capsys.readouterr().out
    assert "do not all pass" in printed and "Ready_A" in printed


@pytest.mark.eda
def test_two_clocks_are_found_and_graded_without_a_setting(tmp_path):
    from test_multiclock import BODY, CROSS, PORTS

    links = ", ".join(f".{p.strip()}({p.strip()})" for p in PORTS.split(","))
    (tmp_path / "sync_level.sv").write_text(CROSS)
    (tmp_path / "sva.sv").write_text(
        f"module sync_level_sva (input logic {PORTS});\n{BODY}\nendmodule\n"
        f"bind sync_level sync_level_sva u_sva ({links});\n"
    )
    out = tmp_path / "grade"
    main(["mirror", str(tmp_path / "sync_level.sv"), "--sva", str(tmp_path / "sva.sv"),
          "--out-dir", str(out), "--max-workers", "2"])  # fmt: skip
    config = load(out / "lemma.yaml")
    assert config.multiclock and set(config.clocks) == {"clk_a", "clk_b"}
    result = json.loads((out / "attestation.json").read_text())
    assert result["stages"]["soundness"]["status"] == "PASS"
    assert result[assurance.RECORD]["status"] in ("PASS", "REVIEW")


@pytest.mark.eda
def test_init_can_grade_the_assertions_in_the_rtl_too(block):
    config = block / "lemma.yaml"
    words = ["init", str(block / "hw" / "rtl"), "--out", str(config)]
    main([*words, "--inline"])
    written = yaml.safe_load(config.read_text())
    assert written["suite"]["inline"] is True
    assert not re.search("starter", config.read_text())


def test_the_choices_do_not_change_what_init_does_by_default():
    assert onboard.Choices() == onboard.Choices(
        defines={}, sva_defines=(), set_aside=False, inline=False, assurance=False, strict=(),
        targets=(), max_mutants=0, depth=0,
    )  # fmt: skip
