"""The numbers of a flat netlist: what a fixed bit changes, against a truth table."""

import itertools
import random

import pytest

from lemma_gate.numbering import Loop, Numbering


def cell(kind, out, **pins):
    return {
        "type": kind, "parameters": {"A_SIGNED": "0", "B_SIGNED": "0"}, "attributes": {},
        "port_directions": {**dict.fromkeys(pins, "input"), "Y": "output"},
        "connections": {**pins, "Y": out},
    }  # fmt: skip


def module(cells, inputs, outputs):
    ports = {n: {"direction": "input", "bits": b} for n, b in inputs.items()}
    ports |= {n: {"direction": "output", "bits": b} for n, b in outputs.items()}
    return {"cells": cells, "ports": ports, "netnames": {}}


def test_an_edit_that_changes_nothing_has_no_ends():
    # y = s ? (a & b) : (a & b): the select is in the logic, and it does not matter.
    made = module(
        {"p": cell("$and", [10], A=[2], B=[3]), "q": cell("$and", [11], A=[3], B=[2]),
         "m": cell("$mux", [12], A=[10], B=[11], S=[4])},
        {"a": [2], "b": [3], "s": [4]}, {"y": [12]},
    )  # fmt: skip
    numbers = Numbering(made, {4: "0"})
    assert numbers.ends(numbers.change({4: "1"})) == {}


def test_two_edits_with_one_effect_have_equal_ends():
    made = module(
        {"n": cell("$not", [10], A=[2]), "x": cell("$xor", [11], A=[2], B=["1"]),
         "m": cell("$mux", [12], A=[2], B=[10], S=[4]),
         "k": cell("$mux", [13], A=[12], B=[11], S=[5])},
        {"a": [2], "s": [4], "t": [5]}, {"y": [13]},
    )  # fmt: skip
    numbers = Numbering(made, {4: "0", 5: "0"})
    one, two = (numbers.ends(numbers.change({s: "1"})) for s in (4, 5))
    assert one == two != {}
    assert numbers.digest(numbers.change({4: "1"})) == numbers.digest(numbers.change({5: "1"}))


def test_a_digest_does_not_depend_on_what_was_asked_before():
    made = module(
        {"a": cell("$and", [10], A=[2], B=[3]), "m": cell("$mux", [11], A=[2], B=[10], S=[4]),
         "n": cell("$mux", [12], A=[11], B=[3], S=[5]), "x": cell("$xor", [13], A=[12], B=[6])},
        {"a": [2], "b": [3], "s": [4], "t": [5], "c": [6]}, {"y": [13]},
    )  # fmt: skip
    first, second = (Numbering(made, {4: "0", 5: "0"}) for _ in range(2))
    alone = first.digest(first.change({5: "1"}))
    other = second.digest(second.change({4: "1"}))
    second.forget()
    assert second.digest(second.change({5: "1"})) == alone != other
    second.forget()
    assert second.digest(second.change({4: "0"})) == ""


GATES = {"$and": lambda a, b: a & b, "$or": lambda a, b: a | b, "$xor": lambda a, b: a ^ b}


def value(cells, given):
    """The bits of a small circuit, whose cells are in order."""
    seen = {**given, "0": 0, "1": 1}
    for one in cells.values():
        pins = {p: [seen[b] for b in w] for p, w in one["connections"].items() if p != "Y"}
        kind = one["type"]
        if kind == "$mux":
            out = pins["B"] if pins["S"][0] else pins["A"]
        elif kind == "$not":
            out = [1 - a for a in pins["A"]]
        elif kind in ("$eq", "$reduce_or"):
            out = [int(pins["A"] == pins["B"]) if kind == "$eq" else int(any(pins["A"]))]
        else:
            out = [GATES[kind](a, b) for a, b in zip(pins["A"], pins["B"], strict=True)]
        seen |= dict(zip(one["connections"]["Y"], out, strict=True))
    return seen


@pytest.mark.parametrize("seed", range(60))
def test_equal_numbers_mean_equal_values(seed):
    """Random circuits. What has the same number after a change has the same value for all inputs,
    and the numbers that ``change`` works out are those of a fresh start."""
    rng = random.Random(seed)
    inputs, cells, next_bit = [2, 3, 4, 5, 6], {}, 7
    known = [*inputs, "0", "1"]
    for k in range(14):
        kind = rng.choice([*GATES, "$mux", "$not", "$eq", "$reduce_or"])
        size = 1 if kind in ("$eq", "$reduce_or") else 2
        pins = {"A": [rng.choice(known) for _ in range(2)]}
        if kind not in ("$not", "$reduce_or"):
            pins["B"] = [rng.choice(known) for _ in range(2)]
        if kind == "$mux":
            pins["S"] = [rng.choice(known)]
        out = list(range(next_bit, next_bit + size))
        next_bit += size
        cells[f"c{k:02d}"] = cell(kind, out, **pins)
        known += out
    made = module(cells, {"i": inputs}, {"y": known[-4:]})
    off, on = Numbering(made, {6: "0"}), {6: "1"}
    changed = off.change(on)
    after = [{b: v for b, v in zip([2, 3, 4, 5], w, strict=True)}
             for w in itertools.product((0, 1), repeat=4)]  # fmt: skip
    table = {b: tuple(value(cells, {**w, 6: 1})[b] for w in after) for b in range(2, next_bit)}
    before = {b: tuple(value(cells, {**w, 6: 0})[b] for w in after) for b in range(2, next_bit)}
    groups = {}
    for bit in range(2, next_bit):
        if bit != 6:
            both = (off.get(bit, changed), table[bit]), (off.get(bit), before[bit])
            for number, values in both:
                fixed = {"0": (0,) * 16, "1": (1,) * 16}.get(number)
                assert groups.setdefault(number, fixed or values) == values
    # A digest is empty only if every output keeps its values.
    if not off.digest(changed):
        assert all(table[b] == before[b] for b in known[-4:] if isinstance(b, int))


def test_a_loop_is_found_only_if_its_select_is_on():
    # w = s ? (w & a) : a is a loop with s = 1, and none with s = 0.
    made = module(
        {"g": cell("$and", [10], A=[11], B=[2]), "m": cell("$mux", [11], A=[2], B=[10], S=[4]),
         "n": cell("$not", [12], A=[11])},
        {"a": [2], "s": [4]}, {"y": [12]},
    )  # fmt: skip
    numbers = Numbering(made, {4: "0"})
    assert numbers.knots == {10, 11}
    assert not numbers.has_loop({})
    with pytest.raises(Loop):
        if numbers.has_loop(numbers.change({4: "1"})):
            raise Loop
