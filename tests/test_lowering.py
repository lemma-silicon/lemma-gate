import pytest

from lemma_gate.lexer import LexError, tokenize
from lemma_gate.lowering import UnsupportedSVA, lower


def squash(text: str) -> str:
    return "".join(text.split())


def test_overlapped_implication():
    result = lower("a: assert property (@(posedge c) disable iff (!r) x && y |-> z);")
    assert squash(result.text) == squash(
        "a: assert property (@(posedge c) disable iff (!r) (!(x && y) || (z)));"
        "lemma_trigger_a: cover property (@(posedge c) disable iff (!r) (x && y));"
    )
    assert result.assertions == ("a",)
    assert result.triggers == ("lemma_trigger_a",)


def test_next_cycle_implication_is_guarded_by_reset_and_first_cycle():
    text = squash(lower("a: assert property (@(posedge c) disable iff (!r) x |=> z);").text)
    assert "logiclemma_valid_a=1'b0;always@(posedgec)lemma_valid_a<=1'b1;" in text
    assert "!(lemma_valid_a&&$past(!(!r)&&(x)))||(z)" in text


def test_line_numbers_are_kept():
    source = "\n\na: assert property (@(posedge c)\n  x // why\n  |->\n  y);\nlogic marker;\n"
    lowered = lower(source).text
    assert lowered.count("\n") == source.count("\n")
    assert lowered.split("\n")[6] == "logic marker;"
    assert "why" not in lowered


def test_plain_text_and_boolean_properties_pass_through():
    source = "module m; // a |-> b\nendmodule\n"
    assert lower(source).text == source
    assert lower("a: assert property (@(posedge c) x == y);").triggers == ()


def test_unlabelled_assertion_gets_a_name_from_its_line():
    assert lower("\nassert property (@(posedge c) x |-> y);").assertions == ("assert_line_2",)


@pytest.mark.parametrize(
    "body",
    [
        "x ##1 y",
        "x |-> ##1 y",
        "x |-> y |-> z",
        "(x |-> y)",
        "x[*2] |-> y",
        "s_eventually x",
        "not x",
    ],
)
def test_other_temporal_operators_are_errors(body):
    with pytest.raises(UnsupportedSVA, match="open-source engine"):
        lower(f"a: assert property (@(posedge c) {body});")


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("a: assert property (x |-> y);", "no explicit clock"),
        ("a: cover property (@(posedge c) x |-> y);", "implication in 'cover'"),
        ("property p; @(posedge c) x; endproperty", "declarations are not supported"),
        ("a: assert property (@(posedge c) x) else n = 1;", "not a message"),
        ("a: assert property (@(posedge c) x);" * 2, "duplicate"),
    ],
)
def test_errors_name_the_problem(source, message):
    with pytest.raises(UnsupportedSVA, match=message):
        lower(source)


def test_lexer_ignores_comments_and_strings_and_rejects_garbage():
    assert [t.text for t in tokenize('a /* == */ "x == y" // ==\n|=> 8\'h F0')] == [
        "a", '"x == y"', "|=>", "8'h F0",
    ]  # fmt: skip
    with pytest.raises(LexError, match="line 2"):
        tokenize("a\n\x01")
