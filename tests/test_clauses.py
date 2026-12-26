"""Which stronger properties are asked, for each form of a clause."""

import itertools

import pytest

from lemma_gate import clauses
from lemma_gate.lowering import lower
from lemma_gate.tools import read_slang, run

AT = "@(posedge clk)"


def asked(body: str, off: str = "") -> set[tuple[str, str, str]]:
    iff = f"disable iff ({off}) " if off else ""
    source = f"module m;\n  a: assert property ({AT} {iff}{body});\nendmodule\n"
    found = clauses.variants(source, "m.sv", frozenset({"rst_n"}))
    assert all((v.assertion, v.file, v.line) == ("a", "m.sv", 2) for v in found)
    return {(v.kind, v.clause, v.text.removeprefix(f"{AT} ")) for v in found}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        # A condition of the trigger is dropped. That asks for more.
        ("en && go |=> r", {("condition", "en", "go |=> r"), ("condition", "go", "en |=> r")}),
        ("en |-> run", {("condition", "en", "1'b1 |-> run")}),
        # An alternative of the answer is dropped, and never a part of `&&`: that asks for less.
        ("en |-> x && y", {("condition", "en", "1'b1 |-> x && y")}),
        (
            "en |-> !busy || ack",
            {
                ("condition", "en", "1'b1 |-> !busy || ack"),
                ("alternative", "!busy", "en |-> ack"),
                ("alternative", "ack", "en |-> !busy"),
            },
        ),
        # `!` turns the direction around.
        (
            "!(a || b) |-> r",
            {
                ("condition", "!(a || b)", "1'b1 |-> r"),
                ("alternative", "a", "!(b) |-> r"),
                ("alternative", "b", "!(a) |-> r"),
            },
        ),
        # A bound becomes tighter in the answer and looser in the trigger.
        ("en |-> n >= 14", {("condition", "en", "1'b1 |-> n >= 14"),
                            ("bound", "n >= 14", "en |-> n > 14")}),
        ("n < 3 |-> r", {("condition", "n < 3", "1'b1 |-> r"), ("bound", "n < 3", "n <= 3 |-> r")}),
        # A window becomes shorter from both ends.
        (
            "q |-> ##[1:3] g",
            {
                ("condition", "q", "1'b1 |-> ##[1:3] g"),
                ("window", "##[1:3]", "q |-> ##[1:2] g"),
                ("window", "##[1:3]", "q |-> ##[2:3] g"),
            },
        ),
        # Below `==` neither direction asks for more, so the property has to hold in both forms.
        ("k == (q && !s)", {("condition", "q", "((k == (q && !s)) && (k == (!s)))"),
                            ("condition", "!s", "((k == (q && !s)) && (k == (q)))")}),
        # Operators without parentheses are read as in IEEE 1800, and not from left to right.
        ("en |-> ~n < m", {("condition", "en", "1'b1 |-> ~n < m")}),
        ("en |-> ~n <= m", {("condition", "en", "1'b1 |-> ~n <= m"),
                            ("bound", "~n <= m", "en |-> ~n < m")}),
        ("p && q <-> s |-> r", {("condition", "p && q <-> s", "1'b1 |-> r")}),
        ("p ^ q & s |-> r", {("condition", "p ^ q & s", "1'b1 |-> r")}),
        # Two front ends group this one in two ways, so no part of it is changed.
        ("en |-> p ? q : s -> t", {("condition", "en", "1'b1 |-> p ? q : s -> t")}),
        # Without the two bits of m, `~n` has one bit. So this is no question about `~n` alone.
        ("~n & m |-> r", {("condition", "~n & m", "1'b1 |-> r"),
                          ("condition", "~n", "((~n & m) || (m)) |-> r"),
                          ("condition", "m", "((~n & m) || (~n)) |-> r")}),
        ("s inside {A, B} == q |-> r", {("condition", "s inside {A, B} == q", "1'b1 |-> r")}),
        # A case of the trigger is a question of its own: does it happen?
        (
            "a || b |-> r",
            {
                ("condition", "a || b", "1'b1 |-> r"),
                ("case", "a", "a"),
                ("case", "b", "b"),
            },
        ),
        ("s inside {A, B} |-> r", {("condition", "s inside {A, B}", "1'b1 |-> r"),
                                   ("case", "A", "s inside {A}"), ("case", "B", "s inside {B}")}),
        ("en |-> s inside {A, B}", {("condition", "en", "1'b1 |-> s inside {A, B}"),
                                    ("alternative", "A", "en |-> s inside {B}"),
                                    ("alternative", "B", "en |-> s inside {A}")}),
        # Every step of a sequence is looked at.
        (
            "a ##1 b && c |=> r",
            {
                ("condition", "a", "1'b1 ##1 b && c |=> r"),
                ("condition", "b", "a ##1 c |=> r"),
                ("condition", "c", "a ##1 b |=> r"),
            },
        ),
        ("$past(a && b) |-> r", {("condition", "$past(a && b)", "1'b1 |-> r"),
                                 ("condition", "a", "$past(b) |-> r"),
                                 ("condition", "b", "$past(a) |-> r")}),
    ],
)  # fmt: skip
def test_each_clause_is_changed_so_that_the_property_asks_for_more(body, expected):
    assert asked(body) == expected


def test_a_reason_to_look_away_is_dropped_but_never_the_reset():
    found = {v for v in asked("a |-> b", "!rst_n || clr || err") if v[0] == "disable"}
    assert found == {
        ("disable", "clr", "disable iff (!rst_n || err) a |-> b"),
        ("disable", "err", "disable iff (!rst_n || clr) a |-> b"),
    }
    assert not {v for v in asked("a |-> b", "(!rst_n) !== '0") if v[0] == "disable"}


def test_what_only_weakens_or_says_nothing_is_not_asked():
    assert asked("x && y") == set()  # an answer without a part of it holds whenever it did
    assert asked("rst_n |-> r") == set()  # a condition on the reset alone
    assert not {v for v in asked("n > 0 |-> r") if v[0] == "bound"}  # n >= 0 is always true


def test_the_variants_stand_on_the_line_of_their_assertion_and_can_be_read():
    source = (
        f"module m;\n  a: assert property ({AT} en && go |=> run);\n"
        f"  b: assert property ({AT} x || y |-> z);\nendmodule\n"
    )
    found = clauses.choose(clauses.variants(source, "m.sv", frozenset()), 100)
    text = clauses.with_variants(source, "m.sv", found)
    assert text.count("\n") == source.count("\n")
    lines = text.splitlines()
    assert [v.name for v in found] == [f"lemma_cf_{k}" for k in range(len(found))]
    for item in found:
        assert (
            f"{item.name}: {'cover' if item.cover else 'assert'} property" in lines[item.line - 1]
        )
    lowered = lower(text)
    assert {v.name for v in found if not v.cover} <= set(lowered.assertions)


def test_the_limit_is_shared_among_the_assertions():
    source = "module m;\n" + "\n".join(
        f"  a{k}: assert property ({AT} p && q && r && s |=> t);" for k in range(5)
    ) + "\nendmodule\n"  # fmt: skip
    found = clauses.variants(source, "m.sv", frozenset())
    assert len(found) == 20
    chosen = clauses.choose(found, 7)
    assert len(chosen) == 7
    assert {v.assertion for v in chosen} == {f"a{k}" for k in range(5)}
    assert chosen == clauses.choose(found, 7)


_BINARY = ("&&", "||", "|", "&", "^", "==", "<", "<=", ">", ">=", "->", "<->")


def _mixed(part: int, parts: int) -> list[str]:
    """Expressions in which two operators meet without parentheses."""
    shapes = ("{x}a {o} b {p} c", "a {o} {x}b {p} c", "{x}(a {o} b) {p} c", "a {o} (b {p} {x}c)",
              "a {o} b ? {x}c : d {p} a", "{x}a ? b {o} c : d {p} b")  # fmt: skip
    made = (
        shape.format(o=o, p=p, x=x)
        for shape, o, p, x in itertools.product(shapes, _BINARY, _BINARY, ("", "!", "~"))
    )
    return sorted(set(made))[part::parts]


@pytest.mark.eda
@pytest.mark.parametrize("ports", ["[1:0] a, b, c, d", "[1:0] a, c, input logic b, d",
                                   "[1:0] b, d, input logic a, c", "a, b, c, d"])  # fmt: skip
@pytest.mark.parametrize("part", range(2))
def test_a_solver_agrees_that_each_changed_property_asks_for_more(part, ports, tmp_path):
    """A clause is called dead if the changed property is proven. That says something about the
    assertion only if the changed property implies it."""
    checks = []
    for number, expression in enumerate(_mixed(part, 2)):
        for left, right in ((expression, "d"), ("d", expression)):
            source = f"module m; p{number}: assert property ({AT} {left} |-> {right}); endmodule"
            for item in clauses.variants(source, "m.sv", frozenset()):
                if not item.cover:
                    trigger, answer = item.text.removeprefix(AT).split("|->")
                    checks.append(f"assert (((({trigger}) && !({answer}))) || "
                                  f"!(({left}) && !({right})));")  # fmt: skip
    assert len(checks) > 3000
    body = "\n".join(checks)
    (tmp_path / "m.sv").write_text(
        f"module m(input logic {ports});\nalways_comb begin\n{body}\nend\nendmodule\n"
    )
    steps = (
        f"{' '.join(read_slang())} --top m m.sv; prep; chformal -lower; sat -verify -prove-asserts"
    )
    code, output = run(["yosys", "-p", steps], tmp_path, timeout=300)
    assert code == 0, output[-2000:]
    assert "SAT proof finished - no model found: SUCCESS!" in output
