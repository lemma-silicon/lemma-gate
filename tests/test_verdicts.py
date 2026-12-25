"""The verdict rules, on recorded tool results. No tool runs here."""

import pytest

from lemma_gate import lint, pipeline
from lemma_gate.formal import judge_soundness, judge_vacuity
from lemma_gate.tools import Failure, SbyResult, read_sby


def result(status="PASS", failures=(), assertions=("a",), covers=None, message=""):
    return SbyResult(status, tuple(failures), tuple(assertions), covers or {}, message)


def test_sound_only_if_both_runs_pass():
    assert judge_soundness(result(), result(), {"a"})["status"] == "PASS"
    for status in ("FAIL", "UNKNOWN", "TIMEOUT", "ERROR"):
        assert judge_soundness(result(status), result(), {"a"})["status"] == "FAIL"
        assert judge_soundness(result(), result(status), {"a"})["status"] == "FAIL"


def test_unbound_or_absent_assertions_are_not_sound():
    judged = judge_soundness(result(assertions=()), result(), {"a"})
    assert judged["status"] == "FAIL"
    assert "is the checker bound?" in judged["reasons"][0]
    assert judge_soundness(result(), result(), set())["status"] == "FAIL"


def test_failure_names_the_assertion_and_the_step():
    judged = judge_soundness(result("FAIL", [Failure("a", "x.sv:3", 4)]), result(), {"a"})
    assert judged["reasons"] == ["bmc: FAIL a at step 4"]


def test_vacuity_rules():
    reached = result(covers={"c": True, "t": True})
    assert judge_vacuity(reached, {"t"}, {"c"})["status"] == "PASS"
    unreached = judge_vacuity(result("FAIL", covers={"c": True, "t": False}), {"t"}, set())
    assert unreached["reasons"] == ["unreachable: t"]
    missing = judge_vacuity(reached, {"t"}, {"gone"})
    assert missing["reasons"] == ["required but not found: gone"]
    assert judge_vacuity(result(), set(), set())["status"] == "FAIL"
    assert judge_vacuity(result("TIMEOUT", covers={"c": True}), set(), set())["status"] == "FAIL"


def test_threshold_uses_the_exact_rate():
    assert pipeline.meets(9, 10, 0.9)
    assert not pipeline.meets(89999, 100000, 0.9)  # 0.89999 rounds to 0.9
    assert not pipeline.meets(0, 0, 0.0)


def test_missing_sby_output_is_an_error(tmp_path):
    parsed = read_sby(tmp_path / "job", "SBY [job] base: slot.sv:3: ERROR: bad token")
    assert (parsed.status, parsed.message) == ("ERROR", "ERROR: bad token")


def test_verilator_messages():
    text = (
        "%Warning-WIDTHEXPAND: rtl/a.sv:12:7: Operator ADD expects 8 bits\n"
        "                    : ... note: In instance 'a'\n"
        "%Error: rtl/b.sv:3:1: syntax error\n"
        "%Error: Cannot find file containing module: 'zz'\n"
        "%Error: Exiting due to 2 error(s)\n"
    )
    assert [(m["severity"], m["rule"], m["file"], m["line"]) for m in lint.parse(text)] == [
        ("warning", "WIDTHEXPAND", "rtl/a.sv", 12),
        ("error", "", "rtl/b.sv", 3),
        ("error", "", "", 0),
    ]


@pytest.mark.parametrize(("engine", "seen"), [("bitwuzla", 5), ("--keep-going bitwuzla", 7)])
def test_the_complete_list_is_only_for_a_job_that_keeps_going(tmp_path, engine, seen):
    """The summary of SBY ends after 5 assertions, and its file FAIL does not. The recorded
    attestations hold what the summary shows, so a plain job must not read more than that.
    """
    line = "  failed assertion top.u_sva.a_{} at sva.sv:{}.1-{}.9 step 3"
    rows = [line.format(k, k, k) for k in range(7)]
    log = [f"SBY 12:00:00 [job] summary: {row}" for row in rows[:5]]
    log.append("SBY 12:00:00 [job] summary:   and 2 further failed assertions")
    (tmp_path / "config.sby").write_text(f"[options]\nmode bmc\n\n[engines]\nsmtbmc {engine}\n")
    (tmp_path / "status").write_text("FAIL 2 0\n")
    (tmp_path / "FAIL").write_text("\n".join(rows) + "\n")
    result = read_sby(tmp_path, "\n".join(log))
    assert result.status == "FAIL"
    assert [f.assertion for f in result.failures] == [f"a_{k}" for k in range(seen)]
