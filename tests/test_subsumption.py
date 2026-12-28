"""The minimal set of mutants, see lemma_gate/subsumption.py."""

import itertools
import random

import pytest

from lemma_gate import subsumption, verdicts


def row(name: str, kind: str = verdicts.KILLED) -> dict:
    return {"id": name, "class": kind}


def test_what_a_smaller_set_of_tests_shows_makes_the_larger_ones_redundant():
    found = subsumption.order("abcd", {"a": {1}, "b": {1, 2}, "c": {2, 3}, "d": {1, 2, 3}})
    assert found.groups == (("a",), ("c",)) and found.alone == () and found.tests == 3
    assert found.subsumed == {"b": "a", "d": "a"}


def test_equal_mutants_are_one_element_and_count_as_killed_only_together():
    tests = {"a": {1}, "b": {1}, "c": {2}}
    rows = [row("a"), row("b", verdicts.ESCAPE), row("c")]
    found = subsumption.score(rows, tests)
    assert (found["mutants"], found["elements"], found["killed"]) == (3, 2, 1)
    assert found["open"] == ["b"] and found["certified_rate"] == 0.5


def test_a_mutant_without_a_test_stays_and_an_equivalent_one_goes():
    rows = [row("a"), row("masked", verdicts.MASKED), row("same", verdicts.DESIGN)]
    found = subsumption.score(rows, {"a": {1}})
    assert (found["mutants"], found["elements"], found["without_a_test"]) == (2, 2, 1)
    assert found["open"] == ["masked"]


def test_easy_faults_do_not_hide_a_hard_one():
    """Ninety-nine kills and one escape: 99 %. But whoever sees the hard one sees all others."""
    tests = {f"m{k}": {0, *range(1, k + 2)} for k in range(99)} | {"hard": {0}}
    rows = [row(name, verdicts.ESCAPE if name == "hard" else verdicts.KILLED) for name in tests]
    assert verdicts.count(rows, True)["certified_kill_rate"] == 0.99
    found = subsumption.score(rows, tests)
    assert found["elements"] == 1 and found["certified_rate"] == 0.0 and found["open"] == ["hard"]


def test_nothing_to_order():
    found = subsumption.score([], {})
    assert found["elements"] == 0 and found["certified_rate"] is None


@pytest.mark.parametrize("seed", range(20))
def test_the_set_is_the_one_of_the_definition(seed):
    draw = random.Random(seed)
    tests = {f"m{k}": {t for t in range(6) if draw.random() < 0.4} for k in range(25)}
    found = subsumption.order(tests, tests)
    some = {name: t for name, t in tests.items() if t}
    for name, shown in some.items():
        smaller = [o for o, t in some.items() if t < shown]
        minimal = any(name in group for group in found.groups)
        assert minimal == (not smaller) and (name in found.subsumed) == bool(smaller)
        if smaller:
            assert tests[found.subsumed[name]] < shown
    assert set(found.alone) == set(tests) - set(some)
    # Any set of tests that shows every minimal element shows every mutant that has a test.
    for size in range(1, 7):
        for chosen in map(set, itertools.combinations(range(6), size)):
            if all(tests[group[0]] & chosen for group in found.groups):
                assert all(t & chosen for t in some.values())
