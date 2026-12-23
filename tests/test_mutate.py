import random

import pytest
from conftest import RTL

from lemma_gate import mutate

# Sizes of the two splits of conftest.RTL, and the commitment to the held-out bank.
PINNED = (8, 5, "7412770c7a3f13708adc131cf1c09f7fc1bf1fd975f593bdbe3cbf16427f2c62")


def edits(statement: str) -> set[tuple[str, str]]:
    """(category, mutated statement) for a statement in a module body."""
    source = f"module m (input logic a);\n{statement}\nendmodule\n"
    return {(m.category, m.apply(source).split("\n")[1]) for m in mutate.generate(source, "m.sv")}


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        ("assign x = a == b;", {("relational", "assign x = a != b;")}),
        ("assign x = a < b;", {("relational", "assign x = a <= b;")}),
        ("assign x = a <= b;", {("relational", "assign x = a < b;")}),
        ("assign x = a + b;", {("arithmetic", "assign x = a - b;")}),
        ("assign x = a ^ b;", {("bitwise", "assign x = a | b;")}),
        ("assign x = ~a;", {("bitwise", "assign x = a;")}),
        ("assign x = 8'h3C;", {("constant", "assign x = 8'h3D;")}),
        ("assign x = 4'b0110;", {("constant", "assign x = 4'b0111;")}),
        ("assign x = '0;", {("constant", "assign x = '1;")}),
        (
            "assign x = valid && ready;",
            {
                ("guard", "assign x = valid || ready;"),
                ("guard", "assign x = 1'b1 && ready;"),
                ("guard", "assign x = valid && 1'b1;"),
            },
        ),
        ("always_comb if (valid) x = a;", {("guard", "always_comb if (1'b1) x = a;")}),
    ],
)
def test_operators(statement, expected):
    assert edits(statement) == expected


def test_nonblocking_assignment_is_not_a_comparison():
    assert edits("always_ff @(posedge c) q <= d;") == set()
    assert edits("always_ff @(posedge c) q <= a <= b;") == {
        ("relational", "always_ff @(posedge c) q <= a < b;")
    }


@pytest.mark.parametrize(
    "statement",
    [
        "logic [7:0] mem [4];",
        "localparam int N = 4 + 1;",
        "assign x = y[7:4];",
        "// a == b",
        '(* note = "a + b" *) logic q;',
        "assign x = &y;",
        "`define SUM(a, b) \\\n  a + b",
        "assign x = 4'bxx01;",
        "always @(*) x = y;",
        "assert property (@(posedge c) a == b);",
    ],
)
def test_text_that_is_never_mutated(statement):
    assert edits(statement) == set()


def test_each_mutant_is_one_edit_at_the_reported_position():
    for mutant in mutate.generate(RTL, "slot.sv"):
        assert mutant.apply(RTL) != RTL
        line = RTL.split("\n")[mutant.line - 1]
        assert line[mutant.column - 1 :].startswith(mutant.original)
        assert mutant.category in mutate.CATEGORIES


def many(count: int = 200) -> list[mutate.Mutant]:
    body = "\n".join(f"assign x{i} = (a{i} == b{i}) && c{i} + 4'd{i % 9};" for i in range(count))
    return mutate.generate(f"module m;\n{body}\nendmodule\n", "m.sv")


def test_partition_is_reproducible_and_ignores_input_order():
    mutants = many()
    shuffled = mutants[:]
    random.Random(3).shuffle(shuffled)
    assert mutate.partition(mutants, 1, 0.4) == mutate.partition(shuffled, 1, 0.4)
    assert mutate.select(mutants, 1, 50) == mutate.select(shuffled, 1, 50)


def test_partition_is_known_for_a_fixed_seed():
    """A change here changes every published split. It needs a new major version."""
    tuning, held_out = mutate.partition(mutate.generate(RTL, "slot.sv"), 7, 0.4)
    assert (len(tuning), len(held_out)) == PINNED[:2]
    assert mutate.bank_sha256(held_out) == PINNED[2]


def test_partition_is_disjoint_complete_and_stratified():
    mutants = many()
    tuning, held_out = mutate.partition(mutants, 1, 0.4)
    assert not {m.id for m in tuning} & {m.id for m in held_out}
    assert {m.id for m in tuning} | {m.id for m in held_out} == {m.id for m in mutants}
    assert len(held_out) == int(len(mutants) * 0.4)
    for category in {m.category for m in mutants}:
        total = sum(m.category == category for m in mutants)
        held = sum(m.category == category for m in held_out)
        assert abs(held - 0.4 * total) <= 1


def test_seed_and_salt_change_the_split_and_the_commitment():
    mutants = many()
    banks = [
        mutate.bank_sha256(mutate.partition(mutants, seed, 0.4, salt)[1])
        for seed, salt in ((1, ""), (2, ""), (1, "secret"))
    ]
    assert len(set(banks)) == 3


def test_commitment_covers_every_field():
    mutants = many(5)
    assert mutate.bank_sha256(mutants) == mutate.bank_sha256(mutants[::-1])
    assert mutate.bank_sha256(mutants) != mutate.bank_sha256(mutants[1:])
