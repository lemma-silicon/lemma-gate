from pathlib import Path

import pytest
from conftest import GOOD, checker

from lemma_gate.portability import check

EXAMPLE = Path(__file__).parents[1] / "examples/axi_lite_handshake/sva/axil_regs_sva.sv"


def rules(body: str, bind: bool = True) -> dict[str, str]:
    return {f.rule: f.severity for f in check({"c.sv": checker(body, bind=bind)})}


@pytest.mark.parametrize(
    ("body", "rule", "severity"),
    [
        ("wire x = $anyseq;", "yosys-function", "error"),
        ("always @(posedge clk) if ($initstate) assume (!rst_n);", "yosys-function", "error"),
        ("(* anyconst *) logic [3:0] k;", "yosys-attribute", "error"),
        ("rand const reg [3:0] k;", "yosys-rand", "error"),
        ("always @(posedge clk) restrict (rst_n);", "immediate-restrict", "error"),
        ("a: assert property (in_ready == !out_valid);", "unclocked-property", "error"),
        ("`ifdef FORMAL\n`endif", "yosys-macro", "warning"),
        ("logic seen = 1'b0;", "initial-state", "warning"),
        ("initial assume (!rst_n);", "initial-state", "warning"),
    ],
)
def test_non_portable_constructs(body, rule, severity):
    assert rules(body) == {rule: severity}


def test_standard_sva_is_clean():
    assert rules(GOOD) == {}
    assert rules("localparam logic K = 1'b1; // $anyconst\n") == {}
    assert check({"axil_regs_sva.sv": EXAMPLE.read_text()}) == []


def test_missing_bind_is_reported_once_for_the_file_set():
    assert rules(GOOD, bind=False) == {"no-bind": "warning"}
    sources = {"a.sv": checker(GOOD, bind=False), "b.sv": "bind slot slot_sva u (.*);"}
    assert check(sources) == []


def test_finding_has_the_line():
    finding = check({"c.sv": "module c;\n\nwire x = $anyseq;\nendmodule\nbind a c u ();"})[0]
    assert (finding.file, finding.line) == ("c.sv", 3)
