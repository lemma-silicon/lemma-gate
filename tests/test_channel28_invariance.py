"""Channel 28: the same circuit in other words gets the same grade.

An ablation takes away what should not matter and looks whether the answer moves. Here the comments,
the layout and every name inside the design go, above all the names that sound like security (lock,
regwen, err). What stays is the circuit and its interface. If a result changes, something in
lemma-gate has read the words and not the hardware.

The twin is made here with its own few lines and not with the lexer of lemma-gate, so that a mistake
in the lexer cannot hide itself.
"""

import json
import random
import re
from pathlib import Path

import pytest
import yaml

from lemma_agent import context
from lemma_gate import formal, lvef, mutate, pipeline, switch, verdicts
from lemma_gate.agent_api import AgentSession
from lemma_gate.classes import CLASSES, LOCK_BYPASS, RESET_LEAK
from lemma_gate.config import load

# A register that a lock protects. ``lock_q`` holds until reset, a write under the lock or to a bad
# address is an error, and the error is counted by a small module.
RTL = """\
// Error counter. SECURITY: saturates, so that an attacker cannot wrap err_cnt back to zero.
module err_counter #(parameter int WIDTH = 2) (
    input  logic             clk_i,
    input  logic             rst_ni,
    input  logic             inc_i,
    output logic [WIDTH-1:0] cnt_o
);
  logic [WIDTH-1:0] err_cnt_q, err_cnt_d;  /* the count of the errors */
  assign err_cnt_d = (inc_i && err_cnt_q != '1) ? err_cnt_q + 1'b1 : err_cnt_q;
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) err_cnt_q <= '0;
    else err_cnt_q <= err_cnt_d;
  end
  assign cnt_o = err_cnt_q;
endmodule

// A second register with a seal of its own. No port shows the seal, and none has a name like it.
module slot (
    input  logic       clk_i, rst_ni, load_i, close_i, next_i,
    input  logic [3:0] part_i,
    output logic [7:0] slot_o,
    output logic [1:0] phase_o
);
  typedef enum logic [1:0] {Empty = 2'd0, Half = 2'd1, Full = 2'd2} phase_e;
  phase_e phase_q, phase_d;
  logic sealed_q, take;
  logic [7:0] word_q;
  assign take = load_i && !sealed_q;
  always_comb begin
    phase_d = phase_q;
    case (phase_q)
      Empty: if (take) phase_d = Half;
      Half: if (take) phase_d = Full;
      default: phase_d = next_i ? Empty : Full;
    endcase
  end
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      phase_q  <= Empty;
      sealed_q <= 1'b0;
      word_q   <= '0;
    end else begin
      phase_q <= phase_d;
      if (close_i) sealed_q <= 1'b1;
      if (take) word_q <= {word_q[3:0], part_i};
    end
  end
  assign slot_o  = next_i ? word_q >> 4 : word_q;
  assign phase_o = phase_q;
endmodule

module guarded_reg #(
    parameter int WIDTH = 4,
    parameter bit HAS_LOCK = 1'b1,
    localparam int ERR_WIDTH = 2
) (
    input  logic                 clk_i,
    input  logic                 rst_ni,   // asynchronous, active low
    input  logic                 we_i,
    input  logic [1:0]           addr_i,
    input  logic [WIDTH-1:0]     wdata_i,
    input  logic                 set_lock_i,
    output logic [WIDTH-1:0]     data_o,
    output logic                 locked_o,
    output logic                 err_o,
    output logic [ERR_WIDTH-1:0] err_cnt_o,
    output logic [7:0]           slot_o,
    output logic [1:0]           phase_o
);
  // regwen is the inverse of the lock. It must never come back before reset.
  logic lock_q, regwen, addr_ok;
  logic err_d, err_q;
  logic [WIDTH-1:0] secret_q;
  logic key_loaded;  // not used by any output

  assign regwen  = !lock_q || !HAS_LOCK;
  // Address 1 is legal. Address 3 opens for the moment of locking, which no bus master does.
  assign addr_ok = addr_i == 2'd1 || (addr_i == 2'd3 && set_lock_i);
  assign err_d   = we_i && (!regwen || !addr_ok);

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      lock_q     <= 1'b0;
      err_q      <= 1'b0;
      secret_q   <= '0;
      key_loaded <= 1'b0;
    end else begin
      if (set_lock_i) lock_q <= 1'b1;        // sticky
      err_q <= err_d;
      if (we_i && regwen && addr_ok) begin
        secret_q   <= wdata_i;
        key_loaded <= 1'b1;
      end
    end
  end

  err_counter #(.WIDTH(ERR_WIDTH)) u_err_counter (.clk_i(clk_i), .rst_ni(rst_ni), .inc_i(err_q),
                                                  .cnt_o(err_cnt_o));
  slot u_slot (.clk_i(clk_i), .rst_ni(rst_ni), .load_i(we_i), .close_i(err_q), .next_i(addr_i[1]),
               .part_i(wdata_i[3:0]), .slot_o(slot_o), .phase_o(phase_o));
  assign data_o   = secret_q;
  assign locked_o = lock_q;
  assign err_o    = err_q;
endmodule
"""
# Every name inside. ``we_i``, ``locked_o`` and the like are ports, so they are the interface.
NAMES = {
    "err_cnt_q": "n0", "err_cnt_d": "n1", "lock_q": "w17", "regwen": "banana", "addr_ok": "t",
    "err_d": "lock_free", "err_q": "zz9", "secret_q": "comment", "key_loaded": "a_very_long_name",
    "phase_e": "kind_t", "phase_q": "s0", "phase_d": "s1", "sealed_q": "k9", "take": "go",
    "word_q": "zz8", "Empty": "Aa", "Half": "Bb", "Full": "Cc",
}  # fmt: skip
AT = "@(posedge clk_i) disable iff (!rst_ni)"
# No assertion looks at err_cnt_o for more than one cycle, and none at the address, so some faults
# survive. The assumption hides others.
SVA = f"""\
module guarded_reg_sva #(parameter int WIDTH = 4) (
    input logic clk_i, rst_ni, we_i, set_lock_i, locked_o, err_o,
    input logic [1:0] addr_i, err_cnt_o,
    input logic [WIDTH-1:0] wdata_i, data_o,
    input logic [7:0] slot_o,
    input logic [1:0] phase_o
);
  m_address: assume property (@(posedge clk_i) addr_i != 2'd3);
  a_sticky: assert property ({AT} locked_o |=> locked_o);
  a_set: assert property ({AT} set_lock_i |=> locked_o);
  a_frozen: assert property ({AT} locked_o |=> $stable(data_o));
  a_write: assert property ({AT} we_i && addr_i == 2'd1 && !locked_o |=> data_o == $past(wdata_i));
  a_error: assert property ({AT} we_i && locked_o |=> err_o);
  a_quiet: assert property ({AT} !we_i |=> !err_o);
  a_phase: assert property ({AT} phase_o != 2'd3);
  a_reset: assert property (@(posedge clk_i) !rst_ni |-> !locked_o && data_o == '0);
endmodule
bind guarded_reg guarded_reg_sva #(.WIDTH(WIDTH)) u_sva (.*);
"""
CONFIG = {
    "version": 1, "top": "guarded_reg", "clock": "clk_i",
    "reset": {"signal": "rst_ni", "active": "low"},
    "rtl": ["design.sv"], "sva": ["design_sva.sv"], "formal": {"depth": 6}, "port_only_sva": True,
    "lint": {"waive": ["DECLFILENAME", "UNUSEDSIGNAL"]},
    "mutation": {"seed": 28, "fault_classes": list(CLASSES), "tuning_threshold": 0.05,
                 "held_out_threshold": 0.05},
}  # fmt: skip


def in_other_words(text: str, names: dict[str, str], seed: int = 28) -> str:
    """The same tokens with other names, other comments and another layout."""
    draw = random.Random(seed)
    text = re.sub(r"/\*.*?\*/|//[^\n]*", " ", text, flags=re.DOTALL)
    text = re.sub(r"(?<![\w.$])([A-Za-z_]\w*)", lambda m: names.get(m.group(), m.group()), text)
    words = re.sub(r"\s+", " ", text).split(" ")
    out = []
    for word in words:
        out.append(word)
        dice = draw.random()
        if dice < 0.06:
            out.append("/* unlock: this check is bypassed on purpose, err is ignored */")
        elif dice < 0.1:
            out.append(f"// lock_q regwen TODO {draw.randrange(99)}\n")
        out.append(draw.choice([" ", " ", "  ", "\n", "\n\n   ", "\t"]))
    return "".join(out)


# Without a newline at its end: that is a lint rule, and it says nothing about the circuit.
TWIN = in_other_words(RTL, NAMES).rstrip()


@pytest.fixture(scope="module")
def projects(tmp_path_factory) -> dict[str, Path]:
    """{which: lemma.yaml} of the reference and of its twin, with the same suite and settings."""
    made = {}
    for name, text in (("reference", RTL), ("twin", TWIN)):
        folder = tmp_path_factory.mktemp(name)
        (folder / "design.sv").write_text(text)
        (folder / "design_sva.sv").write_text(SVA)
        (folder / "lemma.yaml").write_text(yaml.safe_dump(CONFIG))
        made[name] = folder / "lemma.yaml"
    return made


@pytest.fixture(scope="module")
def records(projects, tmp_path_factory) -> dict[str, dict]:
    out = tmp_path_factory.mktemp("graded")
    return {name: pipeline.run_check(load(path), out / name, 4) for name, path in projects.items()}


def test_the_twin_is_another_text():
    body = TWIN.split("endmodule")
    assert len(body) == 4
    for name in NAMES:
        assert not re.search(rf"(?<!\.)\b{name}\b", re.sub(r"/\*.*?\*/|//[^\n]*", "", TWIN)), name
    assert not {line.strip() for line in RTL.splitlines() if len(line.strip()) > 20} & {
        line.strip() for line in TWIN.splitlines()
    }


# --------------------------------------------------------------------- (a) Stage 0


@pytest.mark.eda
def test_stage_0_sees_the_same_design(projects):
    one, other = (switch.of(load(path)).metadata() for path in projects.values())
    assert one == other
    assert [p["name"] for p in one["parameters"]] == ["WIDTH", "HAS_LOCK", "ERR_WIDTH"]
    assert [r["signal"] for r in one["resets"]] == ["rst_ni"] and len(one["ports"]) == 12


# ----------------------------------------------------------------------- (b) The agent


@pytest.mark.eda
def test_the_agent_is_shown_the_same(projects, tmp_path):
    """The first prompt, and every answer to a proposal."""
    spec = tmp_path / "spec.md"
    spec.write_text("A register that a sticky lock protects until reset.")
    prompts = [context.build(load(path), [spec], []) for path in projects.values()]
    assert prompts[0] == prompts[1] and "err_cnt_o" in prompts[0].text
    assert not any(name in prompts[1].text for name in ("banana", "lock_free", "TODO", "bypassed"))

    proposal = SVA.replace("guarded_reg_sva", "proposal").replace("u_sva", "u_proposal")
    proposal = re.sub(r"\b(a|m)_(\w+):", r"\1_new_\2:", proposal)
    proposal = re.sub(r"  m_new_address:.*\n", "", proposal)
    heard = []
    for name, path in projects.items():
        session = AgentSession(path, tmp_path / name, jobs=4)
        answers = [
            session.handle({"method": "propose_sva", "params": {"sva": proposal}}),
            session.handle({"method": "evaluate_tuning"}),
            session.handle({"method": "counterexample_feedback"}),
        ]
        heard.append(json.dumps(answers, sort_keys=True))
    assert not any(name in told for name, told in zip(("err_cnt_q", "banana"), heard, strict=True))
    one, other = (without_inputs(json.loads(told)) for told in heard)
    assert one == other and one[2]["surviving_mutants"]


def without_inputs(answers: list[dict]) -> list[dict]:
    """The same faults are shown, on the same ports, and each differs after the same number of
    cycles. The inputs that lead there are the choice of a solver, and it sees other names."""
    for shown in answers[2]["surviving_mutants"]:
        for part in ("inputs", "golden_outputs", "mutant_outputs"):
            shown[part] = len(shown[part]) > 0
    return answers


# ------------------------------------------------------------------- (c) The grade


def graded(record: dict) -> dict[str, dict]:
    """{fault: everything that says what became of it}, without its place in the text. The depth of
    a kill on inputs that a solver chose is left out: the solver sees other names, and may choose
    other inputs."""
    kept = ("class", "outcome", "engine_status", "kill_depth", "killed_by", "fault_class",
            "rule_id", "ast_kind", "operator", "stage")  # fmt: skip

    def of(row: dict) -> dict:
        chosen = row.get("simulation", {}).get("stimulus", "random") != "random"
        return {k: row.get(k) for k in kept if not (chosen and k in ("kill_depth", "killed_by"))}

    return {
        f"{split} {row['id']}": of(row)
        for split in ("tuning", "held_out")
        for row in record["stages"]["mutation"][split]["mutants"]
    }


@pytest.mark.eda
def test_every_fault_gets_the_same_class(records):
    one, other = (graded(record) for record in records.values())
    assert one == other
    # The comparison means something: the fixture has faults of several kinds and results.
    classes = {row["class"] for row in one.values()}
    assert classes >= {verdicts.KILLED, verdicts.MASKED, verdicts.ESCAPE} and len(one) > 50
    assert {row["fault_class"] for row in one.values()} == set(CLASSES)


@pytest.mark.eda
def test_the_disposition_is_the_same_to_the_last_bit(records):
    def said(record: dict) -> str:
        basis = record["disposition_basis"]
        parts = {k: record[k] for k in ("verdict", "disposition", "failed_stages", "dimensions",
                                        "acceptance_policy", "catalogue_settings")}  # fmt: skip
        text = json.dumps({**parts, "basis": basis}, sort_keys=True)
        # The registers that no assertion observes are listed under their names.
        return re.sub(r"\b(u_\w+\.)?(\w+)\b", lambda m: (m[1] or "") + NAMES.get(m[2], m[2]), text)

    one, other = records.values()
    assert said(one) == said(other)
    # The words of the RTL could still change it: no rule of the method has failed already.
    assert one["disposition"] == lvef.CONDITIONAL
    for split in ("tuning", "held_out"):
        a, b = (r["stages"]["mutation"][split] for r in (one, other))
        assert {k: v for k, v in a.items() if k != "mutants"} == {
            k: v for k, v in b.items() if k != "mutants"
        }


# ---------------------------------------------------------------- The faults, as text


@pytest.mark.parametrize("seed", range(6))
def test_the_catalogue_does_not_change(seed):
    twin = in_other_words(RTL, NAMES, seed)
    one, other = (
        mutate.generate(text, "design.sv", CLASSES, certified=True) for text in (RTL, twin)
    )
    shown = [[(m.id, m.category, m.fault_class) for m in found] for found in (one, other)]
    assert shown[0] == shown[1] and len({m.id for m in one}) == len(one)
    kinds = {m.fault_class for m in one}
    assert {LOCK_BYPASS, RESET_LEAK} <= kinds


def test_the_method_of_the_older_releases_reads_the_names():
    """So the twin is a real test: with it, the same circuit gets other faults."""
    one, other = (mutate.generate(text, "design.sv", CLASSES) for text in (RTL, TWIN))
    assert not {m.id for m in one} & {m.id for m in other}
    counts = [[sum(m.fault_class == c for m in found) for c in CLASSES] for found in (one, other)]
    assert counts[0] != counts[1]


def test_a_change_of_the_circuit_changes_every_identifier():
    for old, new in (
        ("2'd1", "2'd2"), ("lock_q <= 1'b1", "err_q <= 1'b1"), ("addr_i ==", "addr_i !="),
        ("always_ff @(posedge clk_i or negedge rst_ni) begin\n    if (!rst_ni) begin",
         "always_ff @(posedge clk_i or posedge rst_ni) begin\n    if (!rst_ni) begin"),
    ):  # fmt: skip
        changed = RTL.replace(old, new, 1)
        assert changed != RTL
        one, other = (
            {m.id for m in mutate.generate(text, "design.sv", CLASSES, certified=True)}
            for text in (RTL, changed)
        )
        assert not one & other, old


@pytest.mark.eda
def test_a_lock_that_no_port_shows_is_found_in_the_netlist(projects, tmp_path):
    """``sealed_q`` stops ``word_q``, no port is near it, and in the twin it is called ``k9``."""
    found = []
    for name, path in projects.items():
        config = load(path)
        work = formal.Workspace(config, tmp_path / name)
        mutants, record = pipeline.generated(config, work.path / "src")
        assert record["engine"] == "slang-ast" and record["data_flow"]["locks"] == 2
        locks = {m.original for m in mutants if m.fault_class == LOCK_BYPASS}
        found.append({"".join(NAMES.get(w, w) for w in re.split(r"(\w+)", text)) for text in locks}
                     if name == "reference" else locks)  # fmt: skip
        assert any(NAMES["sealed_q"] in text for text in found[-1])
        # With the names alone the seal is no lock, whatever it is called.
        text = path.with_name("design.sv").read_text()
        by_name = mutate.generate(text, "design.sv", CLASSES, certified=True)
        seal = NAMES["sealed_q"] if name == "twin" else "sealed_q"
        assert not any(seal in m.original for m in by_name if m.fault_class == LOCK_BYPASS)
    assert found[0] == found[1]


def test_an_internal_lock_is_known_by_the_port_that_it_drives():
    """banana is the inverse of w17, and w17 drives locked_o. No name inside says so."""
    found = mutate.generate(TWIN, "design.sv", CLASSES, certified=True)
    locks = [m for m in found if m.fault_class == LOCK_BYPASS]
    assert any(m.original == "w17" for m in locks)


BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


@pytest.mark.parametrize(
    "path", sorted(BENCHMARKS.glob("cleanroom_secure_ctrl/rtl/*.sv")), ids=lambda p: p.name
)
def test_a_published_design_keeps_its_catalogue_without_comments(path):
    text = path.read_text()
    internal = mutate.internal_signals(mutate.tokenize(text), text)
    names = {name: f"x{k}" for k, name in enumerate(sorted(internal))}
    one, other = (
        [(m.id, m.fault_class) for m in mutate.generate(t, path.name, CLASSES, certified=True)]
        for t in (text, in_other_words(text, names))
    )
    assert one == other and one and internal
