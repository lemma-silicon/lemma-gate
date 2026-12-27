"""Assertions that repeat the RTL: found, left out of the grading, and counted if signed off."""

import random

import pytest
import yaml

from lemma_gate import aig, distance, formal, lvef, pipeline
from lemma_gate.classes import CLASSES
from lemma_gate.config import Config, ConfigError, load
from tests.test_channel28_invariance import AT, CONFIG, RTL, SVA

PORTS = """\
    input logic clk_i, rst_ni, we_i, set_lock_i, locked_o, err_o,
    input logic [1:0] addr_i, err_cnt_o,
    input logic [3:0] wdata_i, data_o
"""


def checker(body: str) -> str:
    bind = "bind guarded_reg more_sva u_more (.*);"
    return f"module more_sva (\n{PORTS});\n{body}\nendmodule\n{bind}\n"


# The lines that compute err_q in the design, with other names and without the comments.
COPY = checker(f"""\
  logic open, known, bad, seen;
  assign open  = !locked_o || !1'b1;
  assign known = addr_i == 2'd1 || (addr_i == 2'd3 && set_lock_i);
  assign bad   = we_i && (!open || !known);
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) seen <= 1'b0;
    else seen <= bad;
  end
  a_copy: assert property ({AT} err_o == seen);
  c_seen: cover property ({AT} seen);""")
# The same function, written from the text of a specification and not from the RTL.
REWRITTEN = checker(f"""\
  logic fine;
  assign fine = locked_o ? !we_i : !(we_i && !(addr_i inside {{2'd1}} || (set_lock_i && &addr_i)));
  a_own: assert property ({AT} fine |=> !err_o);
  a_own_too: assert property ({AT} !fine |=> err_o);""")


@pytest.fixture
def made(tmp_path):
    def build(more: str = "", suite: str = SVA, **changes) -> Config:
        (tmp_path / "design.sv").write_text(RTL)
        (tmp_path / "design_sva.sv").write_text(suite)
        (tmp_path / "more_sva.sv").write_text(more or "// none\n")
        config = {**CONFIG, "sva": ["design_sva.sv", *(["more_sva.sv"] if more else [])], **changes}
        (tmp_path / "lemma.yaml").write_text(yaml.safe_dump(config))
        return load(tmp_path / "lemma.yaml")

    return build


def suspects(config, path) -> tuple[list[str], dict]:
    workspace = formal.Workspace(config, path)
    record = distance.check(workspace)
    assert record["checked"], record["reason"]
    assert set(record["not_graded"]) == workspace.unrated
    return record["not_graded"], {r["name"]: r for r in record["assertions"]}


# ------------------------------------------------------------------- What is a copy


@pytest.mark.eda
def test_a_copied_internal_expression_is_flagged(made, tmp_path):
    names, rows = suspects(made(COPY), tmp_path / "out")
    assert names == ["a_copy"]
    row = rows["a_copy"]
    assert (row["status"], row["rule_id"]) == ("RTL_COPY_SUSPECT", "distance.structure")
    assert row["ast_kind"] == "ConcurrentAssertion" and row["line"] and row["file"] == "more_sva.sv"
    found = row["copied"][0]
    assert found["cells"] >= 8 and found["file"] == "more_sva.sv"
    # Both places are shown, so a person can put the two texts next to each other.
    text = RTL.splitlines()[found["rtl"]["line"] - 1]
    assert found["rtl"]["file"] == "design.sv" and ("err_d" in text or "always_ff" in text)


@pytest.mark.eda
def test_an_independent_assertion_is_none(made, tmp_path):
    """It computes the same as the design, because the specification asks for that."""
    names, rows = suspects(made(REWRITTEN), tmp_path / "out")
    assert names == []
    assert {r["status"] for r in rows.values()} == {"INDEPENDENT"}
    assert rows["a_own"]["cells"] > 5 and rows["a_own"]["cone_share"] > 0


@pytest.mark.eda
def test_the_rule_meaning_finds_it_however_it_is_written(made, tmp_path):
    rule = {"rule": "meaning", "min_copied_cells": 5}
    names, rows = suspects(made(REWRITTEN, copy_check=rule), tmp_path / "out")
    assert {"a_own", "a_own_too"} <= set(names)
    assert rows["a_own"]["rule_id"] == "distance.meaning"
    assert rows["a_own"]["copied"][0]["rtl"]["file"] == "design.sv"


@pytest.mark.eda
def test_the_rule_meaning_flags_a_monitor_as_large_as_the_design(made, tmp_path):
    rule = {"rule": "meaning", "min_copied_cells": 99, "min_cells": 5, "max_cone_share": 0.4}
    names, rows = suspects(made(REWRITTEN, copy_check=rule), tmp_path / "out")
    assert "a_own" in names and rows["a_own"]["copied"][0]["kind"] == "cone_share"


@pytest.mark.eda
def test_equal_text_with_another_value_after_reset_is_no_copy(made, tmp_path):
    """The proof decides, and not the look: this register starts with the other value."""
    other = COPY.replace("seen <= 1'b0", "seen <= 1'b1").replace("err_o == seen", "err_o || 1'b1")
    names, rows = suspects(made(other), tmp_path / "out")
    assert not any(f["cells"] > 10 for r in rows.values() for f in r["copied"]), names


@pytest.mark.eda
def test_the_search_can_be_switched_off(made, tmp_path):
    record = distance.check(
        formal.Workspace(made(COPY, copy_check={"enabled": False}), tmp_path / "out")
    )
    assert not record["checked"] and record["reason"] == "copy_check.enabled is false"


# ------------------------------------------------------------------- What it changes

WEAK = SVA.replace("  a_error:", "  // a_error:").replace("  a_quiet:", "  // a_quiet:")


@pytest.mark.eda
def test_the_kills_of_a_copy_do_not_count(made, tmp_path):
    """The suite says nothing about err_o but for the copy. So the faults behind err_o survive,
    unless a person signs the copy off."""
    rates, found = {}, {}
    policy = {"accepted_rtl_copies": ["a_copy"]}
    for name, more, changes in (
        ("without", "", {}),
        ("suspect", COPY, {}),
        ("accepted", COPY, {"policy": policy}),
    ):
        config = made(more, WEAK, **changes)
        found[name] = record = pipeline.run_check(config, tmp_path / f"out_{name}", 4)
        score = record["stages"]["mutation"]
        rates[name] = [score[s]["certified_kill_rate"] for s in ("tuning", "held_out")]
        assert record["stages"]["soundness"]["status"] == "PASS"
    assert rates["without"] == rates["suspect"]
    assert sum(rates["accepted"]) > sum(rates["suspect"])

    rows = [r for s in ("tuning", "held_out")
            for r in found["suspect"]["stages"]["mutation"][s]["mutants"]]  # fmt: skip
    assert not any("a_copy" in r["killed_by"] for r in rows)
    points = {name: {p["kind"]: p for p in r["disposition_basis"]["open_points"]}
              for name, r in found.items()}  # fmt: skip
    assert "a_copy" in points["suspect"]["rtl_copy_suspect"]["text"]
    assert "a_copy" in points["accepted"]["rtl_copy_accepted"]["text"]
    assert not {"rtl_copy_suspect", "rtl_copy_accepted"} & set(points["without"])
    report = (tmp_path / "out_suspect" / "REPORT.md").read_text()
    assert "Assertions that may repeat the RTL" in report and "RTL_COPY_SUSPECT" in report


@pytest.mark.eda
def test_a_suite_of_copies_only_kills_nothing(made, tmp_path):
    config = made(suite=COPY, mutation={**CONFIG["mutation"], "max_mutants": 12})
    record = pipeline.run_check(config, tmp_path / "out", 4)
    assert record["stages"]["mutation"]["tuning"]["killed"] == 0
    assert record["disposition"] == lvef.REVIEW_REQUIRED and record["verdict"] == "FAIL"


@pytest.mark.eda
def test_an_accepted_copy_must_exist(made, tmp_path):
    config = made(policy={"accepted_rtl_copies": ["a_nobody"]})
    with pytest.raises(ConfigError, match="no assertion is named a_nobody"):
        distance.check(formal.Workspace(config, tmp_path / "out"))


def test_the_settings_are_checked(made):
    for wrong in ({"rule": "looks"}, {"min_copied_cells": 0}, {"max_cone_share": 1.5}):
        with pytest.raises(ConfigError, match="copy_check"):
            made(copy_check=wrong)
    bounded = {**CONFIG["mutation"], "method": "bounded"}
    with pytest.raises(ConfigError, match="accepted_rtl_copies"):
        made(mutation=bounded, policy={"accepted_rtl_copies": ["a_set"]})
    assert set(CLASSES) == set(CONFIG["mutation"]["fault_classes"])


# ------------------------------------------------------------------------- The graph


def toggle(next_of_second: int) -> aig.Graph:
    """Two registers. The first one toggles while the input is 1, and so may the second."""
    # Variables: 1 the input, 2 and 3 the registers, 4 to 6 the gates of input ^ first.
    gates = ((4, 2), (5, 3), (11, 9))
    return aig.Graph(1, ((12, 4), (next_of_second, 6)), gates, (4, 6), {"on": 2})


def test_a_graph_survives_its_file(tmp_path):
    draw = random.Random(1)
    gates, many = [], 400
    for k in range(many):
        first = 2 * (3 + k)
        gates.append(tuple(sorted((draw.randrange(first), draw.randrange(first)), reverse=True)))
    graph = aig.Graph(1, ((7, 0), (9, 1)), tuple(gates), (800, 3), {})
    aig.write(graph, tmp_path / "g.aig")
    assert aig.read(tmp_path / "g.aig") == graph


@pytest.mark.eda
def test_equality_is_proven_and_not_guessed(tmp_path):
    """The second register follows the first, but nobody gives them the same start value."""
    for reset_first, expected in ((False, False), (True, True)):
        graph = toggle(12)
        if reset_first:  # both start with 0
            graph = aig.Graph(1, ((12, 0), (12, 0)), graph.ands, graph.outputs, graph.names)
        moved, started = aig.after_reset(graph, {})
        left, right = moved.outputs
        found = aig.equal(moved, started, [(left, right), (left, left)], tmp_path, 1000, 60)
        # After one step both hold the same next value, so they are equal from cycle 1 on.
        assert found == [True, True] or not expected
        assert aig.equal(moved, started, [(left, right ^ 1)], tmp_path, 1000, 60) == [False]
    different, started = aig.after_reset(toggle(6), {})
    left, right = different.outputs
    assert aig.equal(different, started, [(left, right)], tmp_path, 1000, 60) == [False]
    seen = aig.simulate(different, [left, right])
    assert seen[left] != seen[right]
