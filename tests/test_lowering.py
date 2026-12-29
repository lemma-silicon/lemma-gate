import pytest

from lemma_gate.lexer import LexError, tokenize
from lemma_gate.lowering import UnsupportedSVA, distinct, lower, renamed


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
    assert "((lemma_seq_a[1])&&!((z)))" in text and "((lemma_seq_a[2])&&!((z)))" in text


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
        "x[*0:2] |-> y",
        "x[*] |-> y",
        "x[*0] |-> y",
        "x[*17] |-> y",
        "x[->2] |-> y",
        "s_eventually x",
        "not x",
        "x ##1 y[*N]",
        "x |-> ##[*] y",
        "x |-> ##N y",
        "x |-> ##[1:N] y",
        "x |-> ##17 y",
        "x |-> ##16 y ##16 y ##1 y",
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
        ("clocking cb @(posedge c); input x; endclocking", "declarations are not supported"),
        ("a: assert property (@(posedge c) x) else n = 1;", "not a message"),
        ("a: assert property (@(posedge c) x |-> ##[3:1] y);", "empty range"),
        ("a: assert property (@(posedge c) x |-> ##1);", "no expression after"),
        ("a: assert property (@(posedge c) ##1 x |->);", "empty operand"),
        ("a: cover property (@(posedge c) x |-> ##1 y);", "implication in 'cover'"),
        ("a: assert property (@(posedge c) x);" * 2, "duplicate"),
        ("a: assert property (@(posedge c) x |-> (x ##1 y) throughout z);", "and no sequence"),
        ("a: assert property (@(posedge c) x |-> ##[1:$] y);", "can never fail.*s_eventually"),
    ],
)
def test_errors_name_the_problem(source, message):
    with pytest.raises(UnsupportedSVA, match=message):
        lower(source)


def test_a_function_that_the_engine_lacks_is_named_and_can_be_set_aside():
    source = (
        "a: assert property (@(posedge c) !$isunknown(x));\nb: assert property (@(posedge c) y);"
    )
    with pytest.raises(UnsupportedSVA, match=r"<sva>:1: 'a': \$isunknown asks for unknown values"):
        lower(source)
    read = lower(source, set_aside=True)
    assert list(read.assertions) == ["b"]
    assert [(a.name, a.line) for a in read.aside] == [("a", 1)]


def test_sampled_is_what_an_assertion_reads_anyway():
    written = "a: assert property (@(posedge c) $sampled(x) == 1 |=> $sampled(y));"
    plain = "a: assert property (@(posedge c) (x) == 1 |=> (y));"
    assert lower(written).text == lower(plain).text


def test_each_statement_gets_a_name_of_its_own():
    line = "a_full: assert property (@(posedge c) x);"
    texts = {
        "one.sv": f"module m; {line} endmodule\nmodule n; {line} a_full_2: {line[8:]} endmodule\n",
        "two.sv": f"module o; {line} {line[8:]} endmodule\n",
        "three.sv": f"module p;\n{line[8:]} endmodule\n",
    }
    renames = distinct(texts)
    assert [(r.file, r.line, r.label, r.name) for r in renames] == [
        ("one.sv", 2, "a_full", "a_full_3"),
        ("two.sv", 1, "a_full", "a_full_4"),
    ]
    made = {f: renamed(t, [r for r in renames if r.file == f]) for f, t in texts.items()}
    names = [name for f, t in made.items() for name in lower(t, f).assertions]
    assert len(names) == len(set(names)) == 6
    assert not distinct(made) and made["three.sv"] == texts["three.sv"]
    assert made["one.sv"] == texts["one.sv"].replace("n; a_full:", "n; a_full_3:")


def test_a_statement_without_a_label_can_be_renamed():
    source = "assert property (@(posedge c) x);"
    renames = distinct({"rtl/a.sv": source, "sva/a.sv": source})
    text = renamed(source, renames)
    assert [r.file for r in renames] == ["sva/a.sv"] and text == f"{renames[0].name}: {source}"


def test_lexer_accepts_a_byte_order_mark():
    assert [t.text for t in tokenize("\ufeffmodule m;\r\n")] == ["module", "m", ";"]


def test_lexer_ignores_comments_and_strings_and_rejects_garbage():
    assert [t.text for t in tokenize('a /* == */ "x == y" // ==\n|=> 8\'h F0')] == [
        "a", '"x == y"', "|=>", "8'h F0",
    ]  # fmt: skip
    with pytest.raises(LexError, match="line 2"):
        tokenize("a\n\x01")


# ------------------------------------------------ Named properties and module defaults

STYLE = """\
module chk (input logic clk, rst_n, req, ack);
  default clocking @(posedge clk); endclocking
  default disable iff (!rst_n);
  property p_ack(r, a);
    r |-> a;
  endproperty : p_ack
  a_named: assert property (p_ack(req || ack, ack));
  a_bare: assert property (req |-> ack);
  a_own: assert property (@(negedge clk) disable iff (ack) req);
endmodule
module other (input logic clk, req);
  a_other: assert property (@(posedge clk) req);
endmodule
"""


def test_names_and_defaults_are_written_into_each_assertion():
    result = lower(STYLE)
    text = squash(result.text)
    assert result.assertions == ("a_named", "a_bare", "a_own", "a_other")
    assert "a_named:assertproperty(@(posedgeclk)disableiff(!rst_n)(!((req||ack))||(ack)));" in text
    assert "a_bare:assertproperty(@(posedgeclk)disableiff(!rst_n)(!(req)||(ack)));" in text
    assert "a_own:assertproperty(@(negedgeclk)disableiff(ack)(req));" in text
    assert "a_other:assertproperty(@(posedgeclk)(req));" in text  # another module, no default
    lines = [s.split("\n") for s in (STYLE, result.text)]
    assert len(lines[0]) == len(lines[1]) and "a_named" in lines[1][6]


@pytest.mark.parametrize(
    ("declared", "body", "message"),
    [
        ("property p; logic v; (x, v = d) |-> v; endproperty", "p", "local variable"),
        ("property p(a = 1); a; endproperty", "p()", "default value"),
        ("property p(a); a; endproperty", "p", r"takes 1 argument"),
        ("property p(a); a; endproperty", "p(.a(x))", r"by position"),
        ("property p; @(posedge d) x; endproperty", "@(posedge c) p", "second clock"),
        ("property p; p; endproperty", "p", "contains itself"),
        ("property p; x |-> y; endproperty", "@(posedge c) x |-> p", "one top-level"),
        ("sequence s; x ##1 y; endsequence", "s.triggered |-> x", "method of a sequence"),
        ("default clocking cb;", "x", "endclocking"),
        ("default clocking cb @(posedge c); input x; endclocking", "x", "signals or skews"),
        ("property p; x; endproperty property p; y; endproperty", "p", "declared twice"),
    ],
)
def test_what_cannot_be_written_out_exactly_is_refused(declared, body, message):
    with pytest.raises(UnsupportedSVA, match=message):
        lower(f"module m; {declared}\n a: assert property ({body}); endmodule", "m.sv")


def test_the_result_of_a_suite_without_names_is_as_before():
    from lemma_gate.inline import inline

    source = "module m;\n a: assert property (@(posedge c)  x  |-> y); // kept\nendmodule\n"
    assert inline(source, lambda token, what: ValueError(what)) is source


def test_what_a_sealed_record_holds_keeps_its_words_and_its_size():
    """Records of 1.0 have the reason of a refusal, and the count of the cells of each assertion."""
    text = "module m;\n  a_x: assert property (@(posedge clk) a {} c);\nendmodule\n"
    with pytest.raises(UnsupportedSVA) as error:
        lower(text.format("|-> strong(##1 b) ##1"))
    assert str(error.value).endswith(
        "'a_x' uses 'strong', which the open-source engine cannot check here; use one top-level "
        "|-> or |=>, bounded ## delays and boolean expressions"
    )
    found = lower(text.format("##1 b |=>")).text
    assert "((lemma_seq_a_x[1]) && !((c)))" in found  # and not !(lemma_seq_a_x[1] && (c))
