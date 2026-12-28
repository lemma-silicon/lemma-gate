"""The certified method: dual equivalence, the three stages of a kill, and effort budgets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import AT, GOOD, RTL

from lemma_gate import (
    engines,
    equivalence,
    executive,
    formal,
    html_report,
    mutate,
    report,
    verdicts,
)
from lemma_gate.config import ConfigError, Effort, load
from lemma_gate.pipeline import run_check

eda = pytest.mark.eda

# Raises ``done`` 30 cycles after ``start``. A wrong length shows only then.
TIMER = """\
module timer (
    input  logic clk,
    input  logic rst_n,
    input  logic start,
    output logic done
);
  logic [5:0] count;
  logic       running;
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      count   <= 6'd0;
      running <= 1'b0;
      done    <= 1'b0;
    end else begin
      done <= 1'b0;
      if (!running) begin
        running <= start;
        count   <= 6'd0;
      end else if (count == 6'd29) begin
        running <= 1'b0;
        done    <= 1'b1;
      end else count <= count + 6'd1;
    end
  end
endmodule
"""
TIMER_SVA = """\
module timer_sva (input logic clk, input logic rst_n, input logic start, input logic done);
  logic [5:0] age;
  always_ff @(posedge clk)
    if (!rst_n) age <= 6'd0;
    else if (age == 6'd0 || age == 6'd31) age <= start ? 6'd1 : 6'd0;
    else age <= age + 6'd1;
  a_done: assert property (@(posedge clk) disable iff (!rst_n) done == (age == 6'd31));
  a_idle: assert property (@(posedge clk) !rst_n |=> !done);
endmodule
bind timer timer_sva u_timer_sva (.*);
"""
# rdata means something only while rvalid is 1.
READER = """\
module reader (
    input  logic       clk,
    input  logic       rst_n,
    input  logic       req,
    input  logic [3:0] key,
    output logic       rvalid,
    output logic [3:0] rdata
);
  logic [3:0] held;
  always_ff @(posedge clk) begin
    if (!rst_n) rvalid <= 1'b0;
    else rvalid <= req;
    if (req) held <= key;
  end
  assign rdata = rvalid ? held : 4'd0;
endmodule
"""
READER_SVA = """\
module reader_sva (
    input logic clk, input logic rst_n, input logic req, input logic [3:0] key,
    input logic rvalid, input logic [3:0] rdata);
  a_valid: assert property (@(posedge clk) disable iff (!rst_n) req |=> rvalid);
  a_quiet: assert property (@(posedge clk) disable iff (!rst_n) !req |=> !rvalid);
  a_data: assert property (@(posedge clk) disable iff (!rst_n)
      req |=> rdata == $past(key));
endmodule
bind reader reader_sva u_reader_sva (.*);
"""


def design(project, name: str, rtl: str, sva: str, **sections) -> Path:
    files = {f"{name}.sv": rtl, f"{name}_sva.sv": sva}
    return project(files=files, top=name, rtl=[f"{name}.sv"], sva=[f"{name}_sva.sv"], **sections)


def graded(path: Path, out: Path, pick, jobs: int = 2) -> dict:
    """The row of the one mutant for which ``pick`` is true, graded and classified."""
    config = load(path)
    workspace = formal.Workspace(config, out)
    assert formal.check_golden(workspace, jobs)["soundness"]["status"] == "PASS"
    source = config.rtl[0].read_text()
    found = [m for m in mutate.generate(source, config.name(config.rtl[0])) if pick(m)]
    assert len(found) == 1, [(m.line, m.original, m.replacement) for m in found]
    rows = formal.grade(workspace, found, jobs)
    return equivalence.prover(workspace).classify(rows, found, jobs)


# --------------------------------------------------------------------- M1: two equivalences


@eda
def test_an_assumption_cannot_shrink_the_certified_denominator(project, tmp_path):
    """An environment that is too narrow hides faults. The old rate goes up by that, and the
    certified rate cannot."""
    tight = GOOD + f"\n  m_quiet: assume property ({AT} in_data == 4'd3);\n"
    tight += f"  m_harmless: assume property ({AT} !out_ready || 1'b1);\n"
    free = run_check(load(project()), tmp_path / "free", 4)["stages"]["mutation"]
    masked = run_check(load(project(tight)), tmp_path / "tight", 4)["stages"]["mutation"]

    def counts(mutation: dict, basis: str) -> int:
        return sum(verdicts.denominator(mutation[s], basis) for s in ("tuning", "held_out"))

    assert counts(masked, "certified") == counts(free, "certified")
    assert counts(masked, "effective") < counts(free, "effective")
    rows = [r for s in ("tuning", "held_out") for r in masked[s]["mutants"]]
    hidden = [r for r in rows if r["class"] == verdicts.MASKED]
    assert hidden
    line = next(k for k, text in enumerate((tmp_path / "project/slot_sva.sv").read_text()
                .splitlines(), 1) if "m_quiet" in text)  # fmt: skip
    for row in hidden:
        assert row["masked_by"] == [{
            "name": "m_quiet", "file": "slot_sva.sv", "line": line,
            "ast_kind": "ConcurrentAssertion", "rule_id": "assume",
        }]  # fmt: skip
        assert not row["masked_jointly"]
        assert row["equivalence"]["design"] == "FAIL" and row["equivalence"]["assumed"] == "PASS"


@eda
def test_an_assumption_in_the_rtl_masks_too(project, tmp_path):
    """It is as much a wish of its author as one in the SVA files."""
    inside = RTL.replace(
        "endmodule", "  m_rtl: assume property (@(posedge clk) in_data == 4'd3);\nendmodule"
    )
    row = graded(
        project(design=inside), tmp_path / "out",
        lambda m: m.line == 17 and m.original == "in_ready",
    )["mutants"][0]  # fmt: skip
    assert row["class"] == verdicts.MASKED
    assert [(m["name"], m["file"], m["line"]) for m in row["masked_by"]] == [
        ("m_rtl", "slot.sv", 18)
    ]


@eda
def test_assumptions_that_hide_a_fault_only_together_are_all_named(project, tmp_path):
    """Each of the two alone is enough, so taking away one shows nothing."""
    twice = GOOD + "".join(f"\n  {n}: assume property ({AT} in_data == 4'd3);" for n in "xy")
    row = graded(
        project(twice), tmp_path / "out", lambda m: m.line == 17 and m.original == "in_ready"
    )["mutants"][0]
    assert row["class"] == verdicts.MASKED and row["masked_jointly"]
    assert [m["name"] for m in row["masked_by"]] == ["y"]


@eda
@pytest.mark.parametrize(
    ("value", "original", "by"),
    [
        ("in_data + 4'd0", "+", "structure"),  # opt makes the same netlist of both
        ("in_ready ? in_data : 4'd0", "4'd0", "induction_step"),  # no state ever uses the constant
    ],
)
def test_an_equivalent_edit_is_found_without_a_proof_over_time(
    project, tmp_path, value, original, by
):
    same = RTL.replace("out_data <= in_data", f"out_data <= {value}")
    score = graded(
        project(design=same), tmp_path / "out", lambda m: m.line == 17 and m.original == original
    )
    row = score["mutants"][0]
    assert row["class"] == verdicts.DESIGN and row["equivalence"]["by"] == by
    assert score["proven_equivalent_design"] == 1 and score["certified_kill_rate"] == 0.0
    assert not list((tmp_path / "out" / "equivalence").glob(f"design_{row['id']}*"))


@eda
def test_the_first_question_of_a_run_is_about_the_mutant(project, tmp_path):
    """The netlist of the design is made at the first question. The mutant has to be compared with
    it, also when no control ran before."""
    path = project()
    workspace = formal.Workspace(load(path), tmp_path / "out")
    formal.check_golden(workspace, 2)
    mutant = next(m for m in mutate.generate(RTL, "slot.sv") if m.line == 14)
    prover = equivalence.prover(workspace)
    assert prover._trivially_equal(mutant) == ""
    assert prover._design_facts(mutant)["design"] == "FAIL"


@eda
def test_a_circuit_with_an_x_is_not_simplified_away(project, tmp_path):
    """With an x in ``a``, ``a + 0`` is not ``a``. So this shortcut is for circuits without one."""
    rtl = RTL.replace("out_data <= in_data", "out_data <= (in_ready ? in_data : 4'bx) + 4'd0")
    score = graded(
        project(design=rtl), tmp_path / "out", lambda m: m.line == 17 and m.original == "+"
    )
    assert score["mutants"][0]["equivalence"]["by"] != "structure"


@eda
def test_a_property_that_hashing_proves_uses_up_no_budget(tmp_path):
    """ABC calls it undecided if it has a budget, and has nothing left to do."""
    (tmp_path / "same.sv").write_text(
        "module same(input [3:0] a); always_comb assert (a + 4'd0 == a - 4'd0); endmodule\n"
    )
    line = engines.budgeted("abc pdr", Effort())
    (tmp_path / "same.sby").write_text(
        f"[options]\nmode prove\n[engines]\n{line}\n[script]\nread -formal same.sv\n"
        "prep -top same\n[files]\nsame.sv\n"
    )
    assert engines.run_sby("same", tmp_path).status == "UNKNOWN"
    assert engines.run("same", tmp_path).status == "PASS"


@eda
def test_a_declared_qualifier_excuses_a_fault_and_is_named(project, tmp_path):
    def pick(m):
        return m.original == "4'd0" and m.line == 15

    bare = design(project, "reader", READER, READER_SVA)
    row = graded(bare, tmp_path / "bare", pick)["mutants"][0]
    assert row["class"] == verdicts.ESCAPE and row["proof"] == "PASS"
    ruled = design(project, "reader", READER, READER_SVA, output_qualifiers={"rdata": "rvalid"})
    score = graded(ruled, tmp_path / "ruled", pick)
    row = score["mutants"][0]
    assert row["class"] == verdicts.PROTOCOL
    line = next(
        k for k, text in enumerate(ruled.read_text().splitlines(), 1) if "rdata: rvalid" in text
    )
    assert row["excused_by"] == [{
        "output": "rdata", "qualifier": "rvalid", "file": "lemma.yaml", "line": line,
        "rule_id": "output_qualifiers", "ast_kind": "YamlMapping",
    }]  # fmt: skip
    # It is listed apart, and it still counts.
    assert score["protocol_equivalent"] == 1
    assert verdicts.denominator(score, "certified") == 1


@eda
def test_a_qualifier_excuses_no_fault_that_shows_while_it_is_on(project, tmp_path):
    weak = READER_SVA.replace("a_data: assert property (@(posedge clk) disable iff (!rst_n)\n"
                              "      req |=> rdata == $past(key));\n", "")  # fmt: skip
    rtl = READER.replace("held <= key", "held <= key + 4'd0")
    path = design(project, "reader", rtl, weak, output_qualifiers={"rdata": "rvalid"})
    row = graded(path, tmp_path / "out", lambda m: m.line == 13 and m.original == "4'd0")
    assert row["mutants"][0]["class"] == verdicts.ESCAPE


@pytest.mark.parametrize(
    "given", [{"rdata": 3}, {"rdata": "a b"}, {"rdata": "!"}, ["rdata"], {"r-data": "rvalid"}]
)
def test_a_qualifier_that_cannot_be_read_is_refused(project, given):
    with pytest.raises(ConfigError, match="output_qualifiers"):
        load(design(project, "reader", READER, READER_SVA, output_qualifiers=given))


@eda
def test_a_qualifier_must_be_about_an_output(project, tmp_path):
    path = design(project, "reader", READER, READER_SVA, output_qualifiers={"key": "rvalid"})
    with pytest.raises(ConfigError, match="key is no output"):
        graded(path, tmp_path / "out", lambda m: m.original == "4'd0" and m.line == 15)


# --------------------------------------------------------------- M2: the three stages of a kill


@eda
def test_a_fault_that_shows_after_30_cycles_is_killed(project, tmp_path):
    """The depth is 6. The releases before 1.0 called this fault a survivor."""
    path = design(project, "timer", TIMER, TIMER_SVA)
    score = graded(path, tmp_path / "out", lambda m: m.original == "6'd29")
    row = score["mutants"][0]
    assert row["class"] == verdicts.KILLED_LATE and row["stage"] == 2
    assert row["killed_by"] == ["a_done"]
    assert row["equivalence"]["witness_length"] > 30
    assert score["killed"] == score["killed_late"] == 1 and score["certified_kill_rate"] == 1.0
    # The depth is exact: one cycle less shows nothing.
    workspace = formal.Workspace(load(path), tmp_path / "again")
    mutant = next(m for m in mutate.generate(TIMER, "timer.sv") if m.id == row["id"])
    workspace.stage_mutant(mutant)
    assert formal.search_deeper(workspace, mutant, 0, row["kill_depth"] - 1).status == "PASS"
    assert formal.search_deeper(workspace, mutant, 0, row["kill_depth"]).status == "FAIL"


@eda
def test_the_witness_is_replayed_against_the_assertions(project, tmp_path):
    path = design(project, "timer", TIMER, TIMER_SVA)
    row = graded(path, tmp_path / "out", lambda m: m.original == "6'd29")["mutants"][0]
    job = tmp_path / "out" / "mutants" / f"{row['id']}_replay"
    assert (job / "status").read_text().split()[0] == "FAIL"
    constraints = (job.parent / f"{job.name}.smtc").read_text()
    assert "assume (= [start] true)" in constraints and "state 30" in constraints


@eda
def test_a_kill_that_no_witness_leads_to_is_found_by_the_proof(project, tmp_path):
    """The outputs differ at once, and the assertion looks 24 cycles later. So stage 2 ends too
    early, and the unbounded proof has to find it."""
    late = f"""
  logic [4:0] since;
  logic       wrong, asked;
  always_ff @(posedge clk)
    if (!rst_n) begin since <= 5'd0; wrong <= 1'b0; asked <= 1'b0; end
    else begin
      if (in_valid) asked <= 1'b1;
      if (out_valid && !asked) wrong <= 1'b1;
      if (wrong && since != 5'd24) since <= since + 5'd1;
    end
  a_slow: assert property ({AT} since != 5'd24);
  c_any: cover property ({AT} out_valid);
"""
    row = graded(
        project(late), tmp_path / "out", lambda m: m.line == 14 and m.original == "in_valid"
    )["mutants"][0]  # fmt: skip
    assert row["class"] == verdicts.KILLED_LATE and row["stage"] == 3
    assert row["killed_by"] == ["a_slow"] and row["kill_depth"] > 24


@eda
def test_a_certified_escape_has_a_proof(project, tmp_path):
    row = graded(
        project(), tmp_path / "out", lambda m: m.line == 17 and m.original == "in_valid"
    )["mutants"][0]  # fmt: skip
    assert row["class"] == verdicts.ESCAPE and row["proof"] == "PASS"
    assert row["outcome"] == "survived" and row["kill_depth"] is None
    won = [p for p in (tmp_path / "out/mutants").glob(f"{row['id']}_prove_*/status")
           if p.read_text().startswith("PASS")]  # fmt: skip
    assert won


# ------------------------------------------------------------------- M4: budgets and engines

# The state of the timer is in the assertion, so a short induction proves it on the design. On
# a mutant that ends one cycle early it fails after 31 cycles, and no small budget comes so far.
INDUCTIVE_SVA = TIMER_SVA.replace(
    "module timer_sva (", "module timer_sva (input logic running, input logic [5:0] count, "
).replace(
    "done == (age == 6'd31));",
    "done == (age == 6'd31)\n"
    "      && (running ? age == count + 6'd1 && count < 6'd30 : age == 6'd0 || age == 6'd31));",
)
TINY = {"pdr_frames": 1, "pdr_conflicts": 1, "induction_depth": 3, "search_conflicts": 1,
        "ric3": "off"}  # fmt: skip


@eda
def test_a_budget_that_is_used_up_is_neither_a_gap_nor_a_kill(project, tmp_path):
    path = design(project, "timer", TIMER, INDUCTIVE_SVA, effort=TINY)
    config = load(path)
    workspace = formal.Workspace(config, tmp_path / "out")
    assert formal.check_golden(workspace, 2)["soundness"]["status"] == "PASS"
    mutant = next(m for m in mutate.generate(TIMER, "timer.sv") if m.original == "6'd29")
    rows = formal.grade(workspace, [mutant], 2)
    score = equivalence.prover(workspace).classify(rows, [mutant], 2)
    row = score["mutants"][0]
    assert row["class"] == verdicts.EFFORT and row["outcome"] == "unresolved"
    assert row["engine_status"] == "UNKNOWN" and "stopped_by" not in row
    assert score["undecided_effort"] == 1 and score["killed"] == score["certified_escapes"] == 0


def test_the_budget_ends_pdr_and_sby_cannot_make_it_go_on():
    line = engines.budgeted("abc pdr", Effort(pdr_frames=7, pdr_conflicts=9))
    assert line == "abc pdr -l -F 7 -C 9"
    assert engines.budgeted("abc pdr -F 3", Effort()) == "abc pdr -F 3"  # the user has set one
    assert engines.budgeted("smtbmc z3", Effort()) == "smtbmc z3"
    # The -F of another command before it is no budget of PDR.
    chain = engines.budgeted("abc scorr -F 2; pdr", Effort(pdr_frames=7, pdr_conflicts=9))
    assert chain == "abc scorr -F 2; pdr -l -F 7 -C 9"
    assert engines._BUDGET.sub(r"\1", chain) == "abc scorr -F 2; pdr"


def answer(status: str) -> engines.Answer:
    return engines.Answer(status, status.lower())


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (["UNKNOWN", "UNKNOWN"], "UNKNOWN"),
        (["UNKNOWN", "TIMEOUT"], "TIMEOUT"),  # a faster machine could have an answer
        (["TIMEOUT", "UNKNOWN"], "TIMEOUT"),
        (["ERROR", "UNKNOWN"], "UNKNOWN"),
        (["ERROR", "TIMEOUT"], "TIMEOUT"),
        (["ERROR", "ERROR"], "ERROR"),
    ],
)
def test_the_end_of_a_portfolio_without_an_answer(found, expected):
    assert engines.worst([answer(s) for s in found]).status == expected


def test_the_first_answer_stops_the_other_engines(monkeypatch, tmp_path):
    stopped = []

    def run_sby(job, cwd, stop):
        if job.endswith("_kind"):
            return engines.SbyResult("PASS", (), (), {}, "")
        assert stop.wait(10)
        stopped.append(job)
        return engines.SbyResult("STOPPED", (), (), {}, "")

    monkeypatch.setattr(engines, "run_sby", run_sby)
    monkeypatch.setattr(engines, "HEAD_START", 0.01)
    found = engines.prove("job", tmp_path, Effort(ric3="off"), lambda *_: None)
    assert (found.status, found.engine, stopped) == ("PASS", "kind", ["job_pdr"])


def test_ric3_is_a_plugin(monkeypatch):
    monkeypatch.setattr(engines.shutil, "which", lambda name: None)
    assert list(engines.engines(Effort())) == ["pdr", "kind"]
    assert engines.describe(Effort())["second_opinion"] == {}
    with pytest.raises(engines.ToolError, match="rIC3"):
        engines.describe(Effort(ric3="on"))
    monkeypatch.setattr(engines.shutil, "which", lambda name: f"/bin/{name}")
    # It is asked too, but it is never one of the engines that decide.
    assert list(engines.engines(Effort(ric3="on"))) == ["pdr", "kind"]
    assert engines.describe(Effort(ric3="off"))["second_opinion"] == {}
    assert list(engines.describe(Effort())["second_opinion"]) == ["ric3"]


@pytest.mark.parametrize(
    ("opinion", "status"), [("PASS", "PASS"), ("UNKNOWN", "PASS"), ("FAIL", "ERROR")]
)
def test_a_second_opinion_never_decides_but_can_object(monkeypatch, tmp_path, opinion, status):
    """rIC3 is first here. Its answer alone settles nothing, and a contradiction is an error."""
    asked = []

    def run_sby(job, cwd, stop):
        asked.append(job)
        if job.endswith("_ric3"):
            return engines.SbyResult(opinion, (), (), {}, "")
        while "job_ric3" not in asked:  # PDR has its answer only after rIC3
            engines.time.sleep(0.01)
        engines.time.sleep(0.2)
        return engines.SbyResult("PASS", (), (), {}, "")

    monkeypatch.setattr(engines.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(engines, "run_sby", run_sby)
    monkeypatch.setattr(engines, "HEAD_START", 0.01)
    monkeypatch.setattr(engines, "OPINION_START", 0.02)
    found = engines.prove("job", tmp_path, Effort(), lambda *_: None)
    assert found.status == status
    assert found.engine in ("pdr", "kind", "")


def test_only_the_opinion_of_ric3_is_no_answer(monkeypatch, tmp_path):
    """A slow machine and a fast one: rIC3 has an answer or not, and the class is the same."""

    def run_sby(job, cwd, stop):
        return engines.SbyResult("FAIL" if job.endswith("_ric3") else "UNKNOWN", (), (), {}, "")

    monkeypatch.setattr(engines.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(engines, "run_sby", run_sby)
    monkeypatch.setattr(engines, "HEAD_START", 0.01)
    monkeypatch.setattr(engines, "OPINION_START", 0.0)
    assert engines.prove("job", tmp_path, Effort(), lambda *_: None).status == "UNKNOWN"


@eda
def test_a_run_that_uses_up_its_budget_is_incomplete(project, tmp_path):
    """Without the simulation, which kills these faults before any budget counts."""
    path = design(project, "timer", TIMER, INDUCTIVE_SVA, effort=TINY, simulation={"mode": "off"},
                  mutation={"tuning_threshold": 0.95, "held_out_threshold": 0.95})  # fmt: skip
    record = run_check(load(path), tmp_path / "out", 4)
    assert record["disposition"] == "INCOMPLETE" and "stopped" not in record
    assert record["verdict"] == "FAIL"
    points = {p["kind"]: p["count"] for p in record["disposition_basis"]["open_points"]}
    assert points["effort_used_up"] > 0
    left = record["dimensions"]["assessment_completeness"]["not_finished"]
    mutation = record["stages"]["mutation"]
    rows = mutation["tuning"]["mutants"] + mutation["held_out"]["mutants"]
    assert points["effort_used_up"] == sum(r["class"] == verdicts.EFFORT for r in rows)
    assert left["effort_limit"] == sum(r["outcome"] == "unresolved" for r in rows)
    assert not left["time_limit"] and not left["tool_error"]
    assert record["dimensions"]["classification_certainty"]["percent"] < 100
    effort = record["stages"]["mutation"]["effort"]
    assert (effort["pdr_frames"], effort["induction_depth"]) == (1, 3)


@eda
def test_the_wall_clock_gives_no_verdict_on_a_fault(project, tmp_path, monkeypatch):
    """The same run on a faster machine could end in another way, so this one ends in none."""

    def slow(job, cwd, effort, write, first="abc pdr"):
        return engines.Answer("TIMEOUT", job)

    path = design(project, "timer", TIMER, TIMER_SVA)
    workspace = formal.Workspace(load(path), tmp_path / "work")
    assert formal.check_golden(workspace, 2)["soundness"]["status"] == "PASS"
    monkeypatch.setattr(formal.engines, "prove", slow)
    record = run_check(load(path), tmp_path / "out", 4)
    assert record["disposition"] == "INCOMPLETE"
    assert record["verdict"] == report.NOT_ISSUED
    assert record["stopped"]["kind"] == "time_limit"
    assert record["stopped"]["stage"] == "mutation"
    mutation = record["stages"]["mutation"]
    rows = mutation["tuning"]["mutants"] + mutation["held_out"]["mutants"]
    stopped = [r for r in rows if "stopped_by" in r]
    assert stopped and all(r["class"] not in verdicts.KILLS | {verdicts.ESCAPE} for r in stopped)
    json.dumps(record)


# ----------------------------------------------------- Stage 3 with history registers


@eda
@pytest.mark.parametrize("history_registers", [False, True])
def test_stage_3_proves_the_mutant_and_not_the_design(project, tmp_path, history_registers):
    """The job of a mutant has a folder in its name, and its netlist is the one of the mutant. If
    it were the one of the design, every survivor would be a certified escape."""
    config = load(project(
        design=TIMER, top="timer", sva=["timer.sva.sv"], files={"timer.sva.sv": TIMER_SVA},
        formal={"depth": 6, "timeout": 60, "history_registers": history_registers},
    ))  # fmt: skip
    workspace = formal.Workspace(config, tmp_path / "work")
    wrong = "count == 6'd29"
    start = TIMER.index(wrong)

    def fault(name: str, text: str) -> mutate.Mutant:
        made = mutate.Mutant(
            name, config.name(config.rtl[0]), 1, 1, "constant", wrong, text, start,
            start + len(wrong), "",
        )  # fmt: skip
        workspace.stage_mutant(made)
        return made

    seen = formal.prove_mutant(workspace, fault("early", "count == 6'd28"))
    assert seen.status == "FAIL"
    same = formal.prove_mutant(workspace, fault("same", "6'd29 == count"))
    assert same.status == "PASS"
    assert not list((workspace.path / "history").rglob("*.sv"))


@eda
def test_a_catalogue_without_a_fault_is_no_pass(project, tmp_path):
    """The design has no shift. A rate over nothing says nothing, and the reports can say so."""
    path = project(mutation={"fault_classes": ["shift_op"]})
    record = run_check(load(path), tmp_path / "out", 2)
    assert record["verdict"] == "FAIL" and record["failed_stages"] == ["mutation"]
    assert record["disposition"] not in ("CRITERIA_MET", "CONDITIONAL")
    assert record["dimensions"]["assessment_completeness"]["declared"] == 0
    assert "the catalogue has none that can be graded" in (tmp_path / "out/REPORT.md").read_text()
    for kind in (html_report, executive):
        kind.write(tmp_path / "out/attestation.json", tmp_path / "page.html")
