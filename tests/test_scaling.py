"""The settings for large designs: cones, stratified samples, intervals and telemetry."""

import json
import sys
from fractions import Fraction

import pytest
from conftest import GOOD, RTL
from test_equivalence import ONE_GAP, REDUNDANT, change

from lemma_gate import equivalence, formal, merge, meter, mutate, pipeline, report, scaling
from lemma_gate.cli import main
from lemma_gate.config import ConfigError, load
from lemma_gate.tools import run

SCALED = {"sampling": "stratified", "max_mutants_per_split": 8, "cone_slicing": True}
FAULTS = ["operator", "temporal", "cwe_1271_reset_leak"]

# ------------------------------------------------------------- Wilson score interval


@pytest.mark.parametrize(
    ("killed", "total", "low", "high"),
    [
        # Newcombe, Statistics in Medicine 17 (1998), table I, method 3: published values.
        (81, 263, 0.2553, 0.3662),
        (15, 148, 0.0624, 0.1605),
        (0, 20, 0.0000, 0.1611),
        (1, 29, 0.0061, 0.1718),
    ],
)
def test_wilson_gives_the_published_values(killed, total, low, high):
    found = scaling.wilson(killed, total)
    assert [round(v, 4) for v in found] == [low, high]


@pytest.mark.parametrize(("killed", "total"), [(0, 1), (3, 7), (17, 20), (60, 60), (999, 1000)])
def test_wilson_bounds_solve_the_equation_that_defines_them(killed, total):
    """Each bound p is where the score test just rejects: (k/n - p)^2 = z^2 p (1 - p) / n."""
    z = 1.959963984540054
    for bound in scaling.wilson(killed, total):
        left, right = (killed / total - bound) ** 2, z * z * bound * (1 - bound) / total
        assert left == pytest.approx(right, abs=1e-12)


def test_wilson_is_symmetric_and_holds_the_rate():
    for total in (1, 5, 60):
        for killed in range(total + 1):
            low, high = scaling.wilson(killed, total)
            other = scaling.wilson(total - killed, total)
            assert 0 <= low <= killed / total <= high <= 1
            assert (low, high) == pytest.approx((1 - other[1], 1 - other[0]), abs=1e-12)


def test_the_effective_interval_leaves_out_proven_equivalents():
    score = {"killed": 17, "total": 25, "proven_equivalent": 5}
    found = scaling.intervals(score)
    assert found["raw"]["wilson_ci_95_low"] == round(scaling.wilson(17, 25)[0], 6)
    assert found["effective"]["wilson_ci_95_low"] == round(scaling.wilson(17, 20)[0], 6)


# ------------------------------------------------------------------- Stratified order


def mutants(design: str = RTL) -> list[mutate.Mutant]:
    return mutate.generate(design, "slot.sv", tuple(FAULTS))


def test_every_prefix_of_the_order_is_proportional():
    everything = mutants()
    ordered = scaling.stratified_order(everything, 7, "")
    assert sorted(m.id for m in ordered) == sorted(m.id for m in everything)
    size = {c: sum(m.fault_class == c for m in everything) for c in FAULTS}
    for length in range(1, len(ordered) + 1):
        for name, count in size.items():
            fair = Fraction(length * count, len(everything))
            assert abs(sum(m.fault_class == name for m in ordered[:length]) - fair) < 2


def test_the_order_depends_on_the_seed_only():
    everything = mutants()
    one = [m.id for m in scaling.stratified_order(everything, 7, "")]
    assert one == [m.id for m in scaling.stratified_order(everything[::-1], 7, "")]
    assert one != [m.id for m in scaling.stratified_order(everything, 8, "")]


# ------------------------------------------------------------------------- Settings


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({"sampling": "stratified"}, "needs 'mutation.max_mutants_per_split'"),
        ({"max_mutants_per_split": 9}, "stratified"),
        ({"sampling": "random"}, "must be one of"),
        ({"coi_targets": ["out_data", "out_data"]}, "twice"),
    ],
)
def test_wrong_settings_are_refused(project, settings, message):
    with pytest.raises(ConfigError, match=message):
        load(project(mutation=settings))


@pytest.mark.eda
def test_an_unknown_target_stops_the_run_before_any_work(project, tmp_path, capsys):
    path = project(mutation={"coi_targets": ["full"]})
    assert main(["check", "--config", str(path), "--out", str(tmp_path / "out")]) == 2
    printed = capsys.readouterr()
    assert "full is not a port of slot" in printed.err and "portability" not in printed.out


# ------------------------------------------------------------------------ Telemetry


def test_percentiles_are_measured_values():
    values = [5.0, 1.0, 4.0, 2.0, 3.0]
    assert [meter.percentile(sorted(values), q) for q in (50, 95, 100)] == [3.0, 5.0, 5.0]


def test_the_memory_is_that_of_the_largest_process_below_the_command(tmp_path):
    """SBY needs little memory itself. Its children, Yosys and the solvers, need the most."""
    meter.METER.start()
    child = f"{sys.executable} -c 'x = bytearray(150 << 20); x[::4096] = x[::4096]'"
    assert run(["sh", "-c", f"{child}; exit 0"], tmp_path, timeout=60)[0] == 0
    assert 150 < meter.METER.summary(1)["peak_rss_mb"] < 400


def test_telemetry_is_in_no_digest():
    record = {"schema": report.SCHEMA, "tools": {"yosys": "Yosys 1"}, "stages": {}}
    measured = {**record, report.TELEMETRY: {"wall_s": 12.5}}
    assert report.digest(record) == report.digest(measured)


# -------------------------------------------------------------------- Cone of influence

TWO_PARTS = """\
module pair (
    input  logic       clk,
    input  logic       rst_n,
    input  logic [3:0] a,
    input  logic [3:0] b,
    output logic [3:0] x,
    output logic [3:0] y
);
  logic [3:0] left, right;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) left <= '0;
    else left <= left + a;
  end
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) right <= '0;
    else right <= right ^ b;
  end
  assign x = left;
  assign y = right & b;
endmodule
"""


@pytest.fixture
def pair(tmp_path):
    def make(**mutation):
        (tmp_path / "pair.sv").write_text(TWO_PARTS)
        path = tmp_path / "lemma.yaml"
        path.write_text(json.dumps({
            "version": 1, "top": "pair", "clock": "clk", "sva": [], "rtl": ["pair.sv"],
            "reset": {"signal": "rst_n", "active": "low"}, "mutation": mutation,
        }))  # fmt: skip
        return load(path)

    return make


@pytest.mark.eda
def test_the_cone_holds_the_logic_of_the_targets_only(pair, tmp_path):
    config = pair(coi_targets=["y"])
    workspace = formal.Workspace(config, tmp_path / "work")
    everything = mutate.generate(TWO_PARTS, "pair.sv", ("operator",))
    found = scaling.cone(config, workspace.path / "src")
    kept = scaling.prune(everything, found, {"pair.sv": TWO_PARTS})
    texts = {TWO_PARTS.splitlines()[m.line - 1].strip() for m in everything}
    lines = {TWO_PARTS.splitlines()[m.line - 1].strip() for m in kept}
    # Yosys gives no place for a reset value, so edits of it are kept: doubt costs time only.
    assert texts - lines == {"else left <= left + a;"}
    record = found.record(len(everything), len(kept))
    assert record["yosys_cells_in_cone"] < record["yosys_cells_total"]
    assert record["mutants_in_cone"] == len(kept) < record["mutants_before"] == len(everything)


@pytest.mark.eda
def test_two_targets_give_the_union_of_their_cones(pair, tmp_path):
    cells = {}
    for targets in (["x"], ["y"], ["x", "y"]):
        config = pair(coi_targets=targets)
        workspace = formal.Workspace(config, tmp_path / "-".join(targets))
        cells["".join(targets)] = scaling.cone(config, workspace.path / "src").record(1, 1)
    count = {k: v["yosys_cells_in_cone"] for k, v in cells.items()}
    assert count["xy"] == cells["xy"]["yosys_cells_total"]
    assert max(count["x"], count["y"]) < count["xy"] <= count["x"] + count["y"]


@pytest.mark.eda
def test_a_change_outside_the_targets_is_equivalent_there(pair, tmp_path):
    """The comparison looks at the targets only, and the attestation says so."""
    edit = change(TWO_PARTS, "left + a", "left - a")
    edit = mutate.Mutant(**{**vars(edit), "file": "pair.sv"})
    for targets, expected in (["y"], equivalence.EQUIVALENT), (["x"], equivalence.REAL):
        config = pair(coi_targets=targets, cone_slicing=True)
        workspace = formal.Workspace(config, tmp_path / targets[0])
        rows = {"mutants": [{"id": edit.id, "outcome": "survived"}]}
        graded = equivalence.Prover(workspace).classify(rows, [edit], 1)
        assert graded["mutants"][0]["class"] == expected
        assert "coi_targets" in pipeline.describe_equivalence(config)["method"]


# ------------------------------------------------- The induction step for large designs


@pytest.mark.eda
@pytest.mark.parametrize(
    ("design", "original", "replacement", "expected"),
    [
        (REDUNDANT, "out_valid && out_ready", "out_ready", equivalence.EQUIVALENT),
        (RTL, "else if (out_ready)", "else if (!out_ready)", equivalence.REAL),
        (RTL, "in_valid && in_ready) out_data", "in_valid || in_ready) out_data", equivalence.REAL),
        (RTL, "if (!rst_n) out_valid <= 1'b0", "if (!rst_n) out_valid <= 1'b1", equivalence.REAL),
    ],
)
def test_the_step_and_the_miter_agree(project, tmp_path, design, original, replacement, expected):
    mutant = change(design, original, replacement)
    for sliced in (False, True):
        config = load(project(GOOD, design, mutation={"cone_slicing": sliced}))
        workspace = formal.Workspace(config, tmp_path / f"sliced_{sliced}")
        rows = {"mutants": [{"id": mutant.id, "outcome": "survived"}]}
        graded = equivalence.Prover(workspace).classify(rows, [mutant], 1)
        assert graded["mutants"][0]["class"] == expected, sliced


@pytest.mark.eda
@pytest.mark.parametrize("method", ["bounded", "certified"])
def test_every_verdict_is_the_same_with_and_without_slicing(project, tmp_path, method):
    classes = {}
    for sliced in (False, True):
        settings = {"fault_classes": FAULTS, "cone_slicing": sliced, "method": method}
        path = project(ONE_GAP, mutation=settings)
        out = tmp_path / f"sliced_{sliced}"
        main(["check", "--config", str(path), "--out", str(out), "--jobs", "2"])
        found = json.loads((out / "attestation.json").read_text())["stages"]["mutation"]
        classes[sliced] = {
            m["id"]: m["class"] for split in ("tuning", "held_out") for m in found[split]["mutants"]
        }
        controls = found["tuning"]["equivalence_controls"]
        assert all(c["found"] == c["expected"] for c in controls.values())
        assert len(controls) == (3 if sliced or method == "certified" else 2)
    assert classes[False] == classes[True]
    gap = {"bounded": equivalence.REAL, "certified": equivalence.ESCAPE}[method]
    assert set(classes[True].values()) >= {equivalence.KILLED, gap}


@pytest.mark.eda
@pytest.mark.parametrize(
    ("method", "control"),
    [("bounded", "killed_mutant"), ("certified", "killed_mutant_by_step")],
)
def test_a_step_that_calls_everything_equal_is_caught(
    project, tmp_path, monkeypatch, method, control
):
    monkeypatch.setattr(merge.Step, "open_pairs", lambda self: [])
    path = project(ONE_GAP, mutation={"cone_slicing": True, "method": method})
    main(["check", "--config", str(path), "--out", str(tmp_path / "out"), "--jobs", "2"])
    found = json.loads((tmp_path / "out" / "attestation.json").read_text())["stages"]["mutation"]
    for split in ("tuning", "held_out"):
        if found[split]["equivalence_controls"]:
            assert found[split]["equivalence_controls"][control]["found"] == "PASS"
        assert found[split]["proven_equivalent"] == 0


@pytest.mark.parametrize("active", ["low", "high"])
def test_the_short_search_lets_the_logic_see_one_reset(project, active):
    config = load(project(reset={"signal": "rst_n", "active": active}))
    flop = {"type": "$_DFF_P_", "parameters": {}, "attributes": {},
            "port_directions": {"C": "input", "D": "input", "Q": "output"},
            "connections": {"C": [2], "D": [3], "Q": [4]}}  # fmt: skip
    module = {
        "ports": {"clk": {"direction": "input", "bits": [2]},
                  "rst_n": {"direction": "input", "bits": [3]}},
        "cells": {"ff": flop}, "netnames": {"q": {"bits": [4], "attributes": {}}},
    }  # fmt: skip
    equivalence.reset_once({"modules": {"slot": module}}, config)
    seen = module["cells"]["ff"]["connections"]["D"][0]
    once = module["cells"]["lemma_reset_once_ff"]["connections"]
    first, later = ("0", "1") if active == "low" else ("1", "0")
    assert module["netnames"]["lemma_reset_once"]["attributes"]["init"] == first
    assert once["D"] == [later] and once["Q"] == [seen] and seen not in (2, 3, 4)
    # The port itself is still there, and an assumption makes it the same.
    assert module["ports"]["rst_n"]["bits"] == [3]
    same = module["cells"]["lemma_reset_same"]
    assert same["type"] == "$_XNOR_"
    assert {same["connections"]["A"][0], same["connections"]["B"][0]} == {3, seen}
    assume = module["cells"]["lemma_reset_assume"]
    assert assume["type"] == "$assume"
    assert assume["connections"]["A"] == same["connections"]["Y"]


HIGH = RTL.replace("negedge rst_n", "posedge rst_n").replace("if (!rst_n)", "if (rst_n)")


@pytest.mark.eda
@pytest.mark.parametrize("active", ["low", "high"])
def test_the_short_search_finds_what_the_full_one_finds(project, tmp_path, monkeypatch, active):
    design = RTL if active == "low" else HIGH
    body = GOOD if active == "low" else GOOD.replace("!rst_n", "rst_n")
    mutant = change(design, "else if (out_ready)", "else if (!out_ready)")
    calls, run = [], equivalence.Prover._search_replayed

    def recorded(self, mutant, options, engine, one_reset):
        status = run(self, mutant, options, engine, one_reset)
        calls.append((one_reset, status))
        # As if a second reset were needed: the full search has to follow.
        return "PASS" if one_reset and len(classes) == 1 else status

    monkeypatch.setattr(equivalence.Prover, "_search_replayed", recorded)
    settings = {"reset": {"signal": "rst_n", "active": active}, "mutation": {"cone_slicing": True}}
    classes: list[str] = []
    for name in ("short", "full"):
        workspace = formal.Workspace(load(project(body, design, **settings)), tmp_path / name)
        rows = {"mutants": [{"id": mutant.id, "outcome": "survived"}]}
        graded = equivalence.Prover(workspace).classify(rows, [mutant], 1)
        classes.append(graded["mutants"][0]["class"])
    assert classes == [equivalence.REAL] * 2
    assert calls == [(True, "FAIL"), (True, "FAIL"), (False, "FAIL")]


# ------------------------------------------------------------------------- A full run


@pytest.mark.eda
def test_a_scaled_run_does_not_depend_on_the_workers(project, tmp_path):
    path = project(mutation={**SCALED, "fault_classes": FAULTS, "coi_targets": ["out_valid"]})
    found = []
    for jobs in ("1", "2"):
        out = tmp_path / f"jobs_{jobs}"
        assert main(["check", "--config", str(path), "--out", str(out), "--jobs", jobs]) == 0
        found.append(json.loads((out / "attestation.json").read_text()))
    one, two = found
    assert one[report.DIGEST] == two[report.DIGEST]
    assert report.without_telemetry(one) == report.without_telemetry(two)
    mutation = one["stages"]["mutation"]
    assert mutation["sampling"]["sampled_size"] == sum(
        mutation[s]["sampled_size"] for s in ("tuning", "held_out")
    )
    assert mutation["sampling"]["population_size"] == mutation["coi"]["mutants_in_cone"]
    scale, cost = one["design_scale"], one[report.TELEMETRY]
    assert scale["module_count"] == 1 and scale["dff_count"] == 5
    assert cost["peak_rss_mb"] > 5 and cost["solver_jobs"] > 0
    assert cost["solver_p50_p95_max_s"] == sorted(cost["solver_p50_p95_max_s"])
    text = (tmp_path / "jobs_1" / "REPORT.md").read_text()
    assert "## Design scale and telemetry" in text
