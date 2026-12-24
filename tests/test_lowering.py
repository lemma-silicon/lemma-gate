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


def test_a_sequence_becomes_one_register_for_each_open_cycle():
    result = lower("a: assert property (@(posedge c) disable iff (r) x |-> ##1 y ##[1:2] z);")
    text = squash(result.text)
    assert "logic[2:0]lemma_seq_a='0;always@(posedgec)lemma_seq_a<=(r)?'0:{" in text
    assert "a:assertproperty(@(posedgec)disableiff(r)(!(" in text
    assert result.triggers == ("lemma_trigger_a",)
    # The left side is remembered once, and an attempt that has succeeded is not kept open.
    assert "lemma_seq_a[1]&&!(z)" in text and "lemma_seq_a[2]&&!((z))" in text


def test_a_long_past_becomes_a_shift_register_of_the_same_type():
    text = squash(lower("a: assert property (@(posedge c) $past(x, 3) == $past(y));").text)
    assert "vartype(x)lemma_past_a_0_0_1,lemma_past_a_0_0_2,lemma_past_a_0_0_3;" in text
    assert "(lemma_past_a_0_0_3==$past(y))" in text


def test_a_sequence_that_spans_lines_keeps_the_line_numbers():
    source = "a: assert property (@(posedge c)\n x\n |-> ##1\n y);\nlogic marker;\n"
    assert lower(source).text.split("\n")[4] == "logic marker;"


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
        "x |-> y |-> z",
        "(x |-> y)",
        "x[*2] |-> y",
        "s_eventually x",
        "not x",
        "x ##1 y[*2]",
        "x |-> ##[1:$] y",
        "x |-> ##[*] y",
        "x |-> ##N y",
        "x |-> ##[1:N] y",
        "x |-> ##17 y",
        "x |-> ##16 y ##16 y ##1 y",
        "x ##[1:2] y |-> z",
        "x |-> ##[1:2] y ##1 z",
        "x && (y ##1 z)",
        "disable iff ($past(r)) x |-> ##1 y",
        "$past(x, 9)",
        "$past(x, 0)",
        "$past(x, N)",
        "$past(x, 2, en)",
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
        ("a: assert property (@(posedge c) x |-> ##[3:1] y);", "empty range"),
        ("a: assert property (@(posedge c) x |-> ##1);", "no expression after"),
        ("a: assert property (@(posedge c) ##1 x |->);", "empty operand"),
        ("a: cover property (@(posedge c) x |-> ##1 y);", "implication in 'cover'"),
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
