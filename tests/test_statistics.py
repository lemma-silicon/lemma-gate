"""The exact bounds for a finite bank of faults, and the gate that uses them by default."""

import random
from fractions import Fraction
from itertools import pairwise
from math import comb

import pytest
from conftest import GOOD, RTL

from lemma_gate import lvef, mutate, pipeline, scaling, thresholds, verdicts
from lemma_gate.classes import LOCK_BYPASS, OPERATOR
from lemma_gate.config import ConfigError, Mutation, load

ALPHA = Fraction(1, 20)


def tail(least: int, sampled: int, some: int, population: int) -> Fraction:
    """P(at least ``least`` kills in the sample), straight from the definition."""
    ways = sum(
        comb(some, k) * comb(population - some, sampled - k)
        for k in range(least, min(some, sampled) + 1)
    )
    return Fraction(ways, comb(population, sampled))


# ------------------------------------------------------------------------- The bounds


@pytest.mark.parametrize("population", [1, 2, 9, 24])
def test_the_hypergeometric_bound_is_the_definition(population):
    for sampled in range(population + 1):
        for killed in range(sampled + 1):
            low = scaling.hypergeometric_low(killed, sampled, population)
            assert tail(killed, sampled, low, population) > ALPHA
            assert low == 0 or tail(killed, sampled, low - 1, population) <= ALPHA


def test_the_bound_covers_the_truth_in_95_percent_of_all_samples():
    """Summed over every sample there is, and not simulated."""
    population, sampled = 60, 20
    for truth in range(0, population + 1, 3):
        covered = sum(
            Fraction(comb(truth, k) * comb(population - truth, sampled - k),
                     comb(population, sampled))
            for k in range(sampled + 1)
            if scaling.hypergeometric_low(k, sampled, population) <= truth
        )  # fmt: skip
        assert covered >= 1 - ALPHA, truth


def test_a_census_has_no_sampling_error():
    for killed in range(12):
        assert scaling.hypergeometric_low(killed, 11, 11) == killed


def test_a_finite_bank_says_more_than_an_infinite_one():
    """The nearer the sample is to a census, the nearer the bound is to the rate."""
    lows = [Fraction(scaling.hypergeometric_low(95, 100, n), n) for n in (101, 150, 400, 5000)]
    assert all(a > b for a, b in pairwise(lows))


def test_the_confidence_sequence_holds_at_all_times_together():
    """One run looks after every mutant. The truth is ever outside in at most 5 % of the runs."""
    draw, population, truth, runs = random.Random(5), 60, 51, 400
    bank = [True] * truth + [False] * (population - truth)
    bounds = {
        (k, n): scaling.sequence_bounds(k, n, population)
        for n in range(population + 1) for k in range(max(0, n - population + truth),
                                                       min(n, truth) + 1)
    }  # fmt: skip
    missed = 0
    for _ in range(runs):
        draw.shuffle(bank)
        killed, inside = 0, True
        for n, one in enumerate(bank, 1):
            killed += one
            low, high = bounds[killed, n]
            inside = inside and low <= truth <= high
        missed += not inside
    assert missed <= runs * 0.05


def test_a_sequence_that_ends_knows_the_answer():
    assert scaling.sequence_bounds(7, 9, 9) == (7, 7)
    assert scaling.sequence_bounds(0, 0, 9) == (0, 9)


@pytest.mark.parametrize("bad", [(3, 2, 9), (-1, 2, 9), (1, 10, 9)])
def test_a_sample_that_cannot_be_is_refused(bad):
    for bound in (scaling.hypergeometric_low, scaling.sequence_bounds):
        with pytest.raises(ValueError, match="no sample"):
            bound(*bad)


def test_a_smaller_bank_never_makes_the_bound_too_high():
    """How many of the mutants that were not drawn could be graded is not known. The bound is for
    the largest number, and has to hold for every smaller one."""
    for method in (scaling.HYPERGEOMETRIC, scaling.SEQUENCE):
        for killed, sampled in ((3, 3), (17, 20), (38, 40), (20, 40)):
            exact = {
                n: scaling.hypergeometric_low(killed, sampled, n)
                if method == scaling.HYPERGEOMETRIC
                else scaling.sequence_bounds(killed, sampled, n)[0]
                for n in range(sampled, 150)
            }
            for largest in range(sampled + 1, 150, 7):
                claimed = Fraction(scaling._least(killed, sampled, largest, ALPHA, method), largest)
                assert all(claimed <= Fraction(exact[n], n) for n in range(sampled, largest))


# --------------------------------------------------------------------------- The gate


def graded(rows: list[tuple[str, int, int]], away: int = 0) -> dict:
    """(class of the fault, killed, survived), and ``away`` mutants that equal the design."""
    mutants = []
    for kind, killed, survived in rows:
        for number in range(killed + survived):
            result = verdicts.KILLED if number < killed else verdicts.ESCAPE
            mutants.append({"class": result, "fault_class": kind, "outcome": "x"})
    mutants += [{"class": verdicts.DESIGN, "fault_class": OPERATOR, "outcome": "x"}] * away
    return {**verdicts.count(mutants, certified=True), "mutants": mutants}


def population(sampling: str = "stratified", census: bool = False, strict=(), **sizes) -> dict:
    sizes = {LOCK_BYPASS if name == "lock" else name: size for name, size in sizes.items()}
    return {"sampling": sampling, "census": census, "strict_coverage_classes": list(strict),
            "gradable_at_most": sizes}  # fmt: skip


def reasons(score: dict, bank: dict, threshold: float = 0.85, **settings) -> list[str]:
    score["lower_bounds"] = scaling.bounds(bank, score)
    return thresholds.shortfalls("held_out", score, Mutation(**settings), threshold, False)


def test_a_sample_whose_lower_bound_is_84_6_percent_is_refused():
    """The rate is 95 %, and no flag asks for the bound. 84.6 % is not 85 %."""
    score, bank = graded([(OPERATOR, 38, 2)]), population(operator=104)
    found = reasons(score, bank)
    low = score["lower_bounds"]["certified"]
    assert score["certified_kill_rate"] == 0.95 and low["method"] == scaling.HYPERGEOMETRIC
    assert low["low"] == pytest.approx(88 / 104, abs=1e-6)  # 84.6 %
    assert len(found) == 1 and "95 % lower bound for all 104 faults, 84.62%" in found[0]
    assert "is below 85.00%" in found[0]
    # The advice is the least size that would do, at the same rate.
    enough = int(found[0].split("about ")[1].split(" ")[0])
    assert 40 < enough <= 104
    # The same rate over every fault passes, and so does the sample if the user opts out.
    assert not reasons(graded([(OPERATOR, 19, 1)]), population(census=True, operator=20))
    assert not reasons(score, bank, strict_ci_gate=False)


def test_the_measured_rate_must_meet_the_threshold_too():
    found = reasons(graded([(OPERATOR, 33, 6)]), population(census=True, operator=39))
    assert found == ["held_out certified kill rate 84.62% is below 85.00%"]


def test_equivalent_mutants_leave_the_bank_and_masked_ones_do_not():
    score = graded([(OPERATOR, 30, 0)], away=5)
    score["mutants"] += [{"class": verdicts.MASKED, "fault_class": OPERATOR, "outcome": "x"}] * 2
    found = scaling.bounds(population(operator=100), score)
    assert (found["certified"]["counted"], found["certified"]["population"]) == (32, 95)
    assert (found["effective"]["counted"], found["effective"]["population"]) == (30, 93)
    assert (found["raw"]["counted"], found["raw"]["population"]) == (37, 100)


def test_what_the_other_split_showed_to_be_equivalent_leaves_the_bank_as_well():
    score, other = graded([(OPERATOR, 30, 0)]), graded([(OPERATOR, 1, 0)], away=9)
    assert scaling.bounds(population(operator=100), score, [other])["raw"]["population"] == 100
    found = scaling.bounds(population(operator=100), score, [other])["certified"]
    assert found["population"] == 91


def test_equal_sampling_gets_a_bound_for_each_class():
    """A small class is drawn more often than its share, so the pooled rate estimates nothing."""
    score = graded([(OPERATOR, 10, 10), (LOCK_BYPASS, 20, 0)])
    bank = population("equal", operator=1000, lock=20)
    low = scaling.bounds(bank, score)["raw"]
    assert score["raw_kill_rate"] == 0.75
    each = scaling.hypergeometric_low(10, 20, 1000, scaling.EACH / 2) - 1 + 20
    assert low["low"] == pytest.approx(each / 1020, abs=1e-6) and low["low"] < 0.35


def test_the_bounds_of_both_splits_hold_together():
    """Two criteria rest on a sample. By Bonferroni each gets half of the risk."""
    assert scaling.CRITERIA * scaling.EACH == ALPHA
    found = scaling.bounds(population(operator=1000), graded([(OPERATOR, 90, 10)]))["raw"]
    assert found["confidence"] == 0.975
    alone = scaling.hypergeometric_low(90, 100, 1000, ALPHA)
    assert found["low"] < (alone - 1) / 1000


def test_the_exact_interval_has_two_sides_and_a_census_has_none():
    score = graded([(OPERATOR, 90, 10)])
    found = scaling.bounds(population(operator=1000), score)["raw"]["interval_95"]
    assert 0.8 < found["low"] < 0.9 < found["high"] < 0.96
    whole = scaling.bounds(population(census=True, operator=100), score)["raw"]
    assert "interval_95" not in whole and whole["low"] == 0.9


def placed(rows: list[tuple[int, str]]) -> list[dict]:
    return [{"file": "a.sv", "statement": place, "class": kind} for place, kind in rows]


def test_faults_of_one_statement_are_drawn_together():
    """Twenty faults in two statements say less than twenty in twenty."""
    few = placed([(k % 2, verdicts.KILLED if k % 2 else verdicts.ESCAPE) for k in range(20)])
    many = placed([(k, verdicts.KILLED if k % 2 else verdicts.ESCAPE) for k in range(20)])
    wide, narrow = (scaling.cluster_bootstrap(rows, "certified", 1) for rows in (few, many))
    assert (wide["low"], wide["high"], wide["clusters"]) == (0.0, 1.0, 2)
    assert 0.2 < narrow["low"] < 0.5 < narrow["high"] < 0.8 and narrow["clusters"] == 20
    assert scaling.cluster_bootstrap(many, "certified", 1) == narrow
    assert scaling.cluster_bootstrap(placed([(1, verdicts.KILLED)]), "certified", 1) is None
    # What is equal to the design is in no denominator, so its statement is no cluster.
    more = [*many, *placed([(99, verdicts.DESIGN)])]
    assert scaling.cluster_bootstrap(more, "certified", 1) == narrow


def test_a_class_that_was_never_drawn_counts_as_missed():
    bank = population("equal", operator=30, lock=10)
    low = scaling.bounds(bank, graded([(OPERATOR, 30, 0)]))["raw"]
    assert low["low"] == pytest.approx(30 / 40)


def test_a_bound_is_rounded_down():
    low = scaling.bounds(population(census=True, operator=3), graded([(OPERATOR, 2, 1)]))
    assert low["raw"]["low"] == 0.666666


# -------------------------------------------------------------------------- Whole runs


def test_the_lower_bound_is_the_default(project):
    config = load(project())
    assert config.mutation.strict_ci_gate and config.mutation.threshold_basis == "certified"
    assert config.policy.require_lower_bound and config.policy.basis == "certified"


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ({"sampling": "sequential", "method": "bounded"}, "certified"),
        ({"sampling": "sequential", "sequential_batch": 0}, "at least 1"),
        ({"sampling": "sequential", "strict_coverage_classes": ["temporal"]}, "sequential"),
    ],
)
def test_sequential_settings_are_checked(project, settings, message):
    with pytest.raises(ConfigError, match=message):
        load(project(mutation=settings))


@pytest.mark.eda
def test_a_sample_is_judged_by_its_lower_bound(project, tmp_path):
    settings = {"max_mutants": 6, "tuning_threshold": 0.5, "held_out_threshold": 0.5}
    record = pipeline.run_check(load(project(mutation=settings)), tmp_path / "out", 4)
    mutation = record["stages"]["mutation"]
    assert not mutation["population"]["census"]
    for split in ("tuning", "held_out"):
        low = mutation[split]["lower_bounds"]["certified"]
        assert low["method"] == scaling.HYPERGEOMETRIC and low["counted"] < low["population"]
        rates = record["dimensions"]["assertion_effectiveness"][split]
        bound = {k: v for k, v in low.items() if k != "interval_95"}
        assert rates["certified"]["lower_bound"] == bound and rates["basis"] == lvef.SAMPLE
        assert rates["certified"]["exact_95"] == low["interval_95"]
        assert rates["certified"]["exact_95"]["low"] <= rates["certified"]["rate"]
        said = any(split in r and "lower bound" in r for r in mutation["reasons"])
        assert said == (low["low"] < 0.5)
    assert record["verdict"] == "FAIL"


@pytest.mark.eda
@pytest.mark.parametrize("jobs", [1, 4])
def test_a_sequential_run_stops_when_its_result_is_clear(project, tmp_path, jobs):
    """A suite that notices almost nothing is refused early, at the same mutant on any machine."""
    weak = "a_reset: assert property (@(posedge clk) !rst_n |=> !out_valid);"
    spare = "".join(
        f"  logic [3:0] spare_{k};\n  assign spare_{k} = in_data + 4'd{k + 1};\n" for k in range(9)
    )
    wide = RTL.replace("  assign in_ready", f"{spare}  assign in_ready").replace(
        "out_data <= in_data", "out_data <= in_data" + "".join(f" ^ spare_{k}" for k in range(9))
    )
    settings = {"sampling": "sequential", "sequential_batch": 4, "tuning_threshold": 0.95,
                "held_out_threshold": 0.95}  # fmt: skip
    path = project(weak, wide, mutation=settings)
    record = pipeline.run_check(load(path), tmp_path / f"out_{jobs}", jobs)
    mutation = record["stages"]["mutation"]
    found = mutation["population"]["sequential"]
    for split in ("tuning", "held_out"):
        end = found[split]
        assert end["graded"] == mutation[split]["total"] <= end["examined"] <= end["queued"]
        assert "upper bound" in end["stopped_because"] and end["graded"] < end["queued"]
        assert mutation[split]["lower_bounds"]["certified"]["method"] == scaling.SEQUENCE
    assert record["verdict"] == "FAIL"
    # The mutants are the first of the queue, whatever ends first.
    assert [m["id"] for m in mutation["held_out"]["mutants"]] == FIRST.setdefault(
        "held_out", [m["id"] for m in mutation["held_out"]["mutants"]]
    )
    everything = mutate.generate(wide, "slot.sv")
    assert mutation["generated"] == len(everything)


FIRST: dict[str, list[str]] = {}


@pytest.mark.eda
def test_a_sequential_run_to_the_end_is_a_census(project, tmp_path):
    settings = {"sampling": "sequential", "sequential_batch": 5}
    record = pipeline.run_check(load(project(GOOD, mutation=settings)), tmp_path / "all", 4)
    plain = pipeline.run_check(load(project(GOOD)), tmp_path / "plain", 4)
    mutation, other = (r["stages"]["mutation"] for r in (record, plain))
    assert mutation["population"]["census"] and other["population"]["census"]
    ids = [{m["id"]: m["class"] for s in ("tuning", "held_out") for m in one[s]["mutants"]}
           for one in (mutation, other)]  # fmt: skip
    assert ids[0] == ids[1]
    low = mutation["held_out"]["lower_bounds"]["certified"]
    assert low["method"] == scaling.NO_ERROR
