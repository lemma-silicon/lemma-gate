"""Whole fault classes that no tuning score shows, and the commitment to a secret salt."""

import json
from pathlib import Path

import pytest
import yaml

from lemma_gate import cli, commitment, formal, mutate, pipeline, salt
from lemma_gate.classes import CLASSES, OPERATOR, RESET_LEAK, SHIFT_OP
from lemma_gate.config import ConfigError, load

RTL = """\
module block (input logic clk, rst_n, en, input logic [3:0] a, output logic [3:0] q,
              output logic v);
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) q <= '0;
    else if (en) q <= (a << 1) + 4'd3;
  assign v = q > 4'd7 && en;
endmodule
"""
SVA = """\
module block_sva (input logic clk, rst_n, v, input logic [3:0] q);
  a_reset: assert property (@(posedge clk) !rst_n |-> q == '0);
endmodule
bind block block_sva u_sva (.*);
"""
SECRET = "a-long-secret-for-the-tests-0123456789"


@pytest.fixture
def project(tmp_path: Path):
    def write(**mutation) -> Path:
        (tmp_path / "block.sv").write_text(RTL)
        (tmp_path / "block_sva.sv").write_text(SVA)
        settings = {
            "version": 1, "top": "block", "clock": "clk",
            "reset": {"signal": "rst_n", "active": "low"}, "rtl": ["block.sv"],
            "sva": ["block_sva.sv"], "mutation": {"fault_classes": list(CLASSES), **mutation},
        }  # fmt: skip
        (tmp_path / "lemma.yaml").write_text(yaml.safe_dump(settings))
        return tmp_path / "lemma.yaml"

    return write


def test_a_named_family_is_held_out_as_a_whole_and_graded_in_full(project):
    config = load(project(holdout_families=["cwe_1271", "shift_op"]))
    assert config.mutation.holdout_families == (RESET_LEAK, SHIFT_OP)
    assert config.mutation.strict_coverage_classes == (RESET_LEAK, SHIFT_OP)
    mutants = mutate.generate(RTL, "block.sv", CLASSES, certified=True)
    tuning, held_out = mutate.partition(mutants, 1, 0.4, "", config.mutation.holdout_families)
    assert not {RESET_LEAK, SHIFT_OP} & {m.fault_class for m in tuning}
    assert {RESET_LEAK, OPERATOR} <= {m.fault_class for m in held_out}
    assert sorted([*tuning, *held_out], key=lambda m: m.id) == sorted(mutants, key=lambda m: m.id)


def test_without_families_the_split_is_the_one_of_the_earlier_releases():
    mutants = mutate.generate(RTL, "block.sv", CLASSES, certified=True)
    assert mutate.partition(mutants, 7, 0.4) == mutate.partition(mutants, 7, 0.4, "", ())


def test_the_salt_draws_other_families_than_another_one():
    mutants = mutate.generate(RTL, "block.sv", CLASSES, certified=True)
    drawn = {tuple(mutate.draw_families(mutants, 1, f"salt {k}", 1, ())) for k in range(20)}
    assert len(drawn) > 1 and all(len(d) == 1 for d in drawn)
    # One class is always left for the tuning split.
    kinds = {m.fault_class for m in mutants}
    assert len(mutate.draw_families(mutants, 1, "salt", 99, ())) == len(kinds) - 1


@pytest.mark.parametrize(
    ("setting", "said"),
    [
        ({"holdout_families": ["nothing"]}, "must name some"),
        ({"holdout_families": list(CLASSES)}, "must leave a fault class"),
        ({"holdout_families_drawn": len(CLASSES)}, "must leave a fault class"),
        ({"holdout_families_drawn": -1}, "at least 0"),
        ({"holdout_families": ["shift_op"], "method": "bounded"}, "certified"),
        ({"holdout_families": ["shift_op"], "sampling": "sequential"}, "sequential"),
    ],
)
def test_a_setting_that_makes_no_sense_is_refused(project, setting, said):
    with pytest.raises(ConfigError, match=said):
        load(project(**setting))


# ------------------------------------------------------------------- Commit and reveal


def test_the_commitment_of_a_salt_is_no_plain_hash_of_it(monkeypatch):
    monkeypatch.setenv(salt.SALT_VARIABLE, SECRET)
    assert salt.for_publication() == SECRET
    assert salt.commitment(SECRET) != salt.commitment(SECRET + "x")
    monkeypatch.setenv(salt.SALT_VARIABLE, "long enough to split")
    with pytest.raises(salt.SaltError, match="32 characters"):
        salt.for_publication()
    monkeypatch.delenv(salt.SALT_VARIABLE)
    with pytest.raises(salt.SaltError, match="openssl rand"):
        salt.for_publication()


def test_publish_does_not_start_without_a_declared_hold_out(project, monkeypatch, capsys):
    path = project()
    monkeypatch.delenv(salt.SALT_VARIABLE, raising=False)
    assert cli.main(["check", "--config", str(path), "--publish"]) == cli.EXIT_ERROR
    assert salt.SALT_VARIABLE in capsys.readouterr().err
    monkeypatch.setenv(salt.SALT_VARIABLE, SECRET)
    assert cli.main(["check", "--config", str(path), "--publish"]) == cli.EXIT_ERROR
    assert "policy.held_out_sha256" in capsys.readouterr().err
    assert not (path.parent / "lemma-out").exists()


def test_rekor_is_only_asked_through_cosign_and_never_without_it(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(RuntimeError, match="nothing was sent"):
        commitment.log_in_rekor(tmp_path / "file.json")


@pytest.mark.eda
def test_the_revealed_salt_gives_the_commitment_again(project, monkeypatch, capsys):
    path = project(holdout_families_drawn=1)
    out = path.parent / "holdout_commitment.json"
    monkeypatch.setenv(salt.SALT_VARIABLE, SECRET)
    command = ["commit-hash", "--config", str(path)]
    assert cli.main([*command, "--out", str(out)]) == cli.EXIT_PASS
    text = out.read_text()
    assert SECRET not in text and "held_out_sha256" in capsys.readouterr().out
    assert cli.main([*command, "--check", str(out)]) == cli.EXIT_PASS
    monkeypatch.setenv(salt.SALT_VARIABLE, SECRET + "!")
    assert cli.main([*command, "--check", str(out)]) == cli.EXIT_FAIL
    said = capsys.readouterr().out
    assert "salt_sha256" in said and SECRET not in said
    # What the file says about the drawn family is that there is one.
    found = json.loads(text)
    assert found["settings"]["holdout_families_drawn_by_the_salt"] == 1


@pytest.mark.eda
def test_the_bank_holds_out_what_the_salt_has_drawn(project, monkeypatch, tmp_path):
    monkeypatch.setenv(salt.SALT_VARIABLE, SECRET)
    work = formal.Workspace(load(project(holdout_families_drawn=1)), tmp_path / "work")
    bank = pipeline.build_bank(work, 2)
    (drawn,) = work.config.mutation.holdout_families
    assert drawn not in {m.fault_class for m in bank.tuning}
    assert drawn in {m.fault_class for m in bank.held_out}
