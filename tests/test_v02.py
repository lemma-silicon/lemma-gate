"""New in 0.2: front ends, port-only SVA, salt isolation, exports, equivalence."""

import hashlib
import json
import os
import re
import shutil
from pathlib import Path

import pytest
from conftest import AT, GOOD, RTL, checker

from lemma_gate import export, formal, mutate, pipeline, ports, salt, tools
from lemma_gate.agent_api import SCHEMAS, AgentSession
from lemma_gate.cli import main
from lemma_gate.config import ConfigError, load

SECRET = "5f0c1d7e9a3b4c6d8e2f"
PACKAGED = """\
package slot_pkg;
  typedef struct packed {
    logic       valid;
    logic [3:0] data;
  } beat_t;
endpackage
"""
STRUCT_RTL = (
    RTL.replace("module slot (", "module slot import slot_pkg::*; #(parameter bit Extra = 0) (")
    .replace(
        "  assign in_ready = !out_valid;",
        "  beat_t beat;\n  assign beat = '{valid: in_valid, data: in_data};\n"
        "  if (Extra) begin : gen_extra\n    logic odd;\n"
        "    assign odd = in_data[0] ^ in_data[1];\n"
        "    logic keep;\n    assign keep = odd;\n  end\n"
        "  assign in_ready = !out_valid;",
    )
    .replace("out_data <= in_data;", "out_data <= beat.data;")
)


def gate(config, out, command="check") -> tuple[int, dict]:
    code = main([command, "--config", str(config), "--out", str(out), "--jobs", "2"])
    name = "attestation.json" if command == "check" else "equivalence.json"
    path = out / name
    return code, json.loads(path.read_text()) if path.is_file() else {}


@pytest.fixture
def packaged(project):
    """The slot with a package, a struct and a generate branch that is off."""

    def make(**sections):
        path = project(design=STRUCT_RTL, rtl=["slot_pkg.sv", "slot.sv"], lint={"waive": [
            "UNUSEDSIGNAL"]}, **sections)  # fmt: skip
        return path

    def with_package(tmp, **sections):
        (tmp / "project").mkdir(exist_ok=True)
        (tmp / "project" / "slot_pkg.sv").write_text(PACKAGED)
        return make(**sections)

    return with_package


# ------------------------------------------------------------------ Configuration


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"frontend": "verific"}, "slang, verilog"),
        ({"port_only_sva": "yes"}, "true or false"),
        ({"parameters": {"W": "4; shell"}}, "plain name and value"),
        ({"parameters": ["W"]}, "must be a mapping"),
        ({"mutation": {"targets": ["other.sv"]}}, "not in 'rtl'"),
        ({"mutation": {"salt": SECRET}}, "unknown setting"),
        ({"held_out_salt": SECRET}, "unknown setting"),
    ],
)
def test_bad_new_settings_are_errors(project, change, message):
    with pytest.raises(ConfigError, match=message):
        load(project(**change))


# --------------------------------------------------------------------- Front ends


def test_reader_falls_back_to_the_built_in_command(monkeypatch):
    def fake(answers):
        def run(command, cwd, timeout=None):
            return next(v for k, v in answers.items() if k in command[-1])

        tools.slang_reader.cache_clear()
        monkeypatch.setattr(tools, "run", run)

    try:
        fake({"plugin": (0, "")})
        assert tools.read_slang() == ["plugin", "-i", "slang;", "read_slang", "--formal"]
        fake({"plugin": (1, "ERROR"), "help": (0, "    read_slang [options] [filename]")})
        assert tools.slang_reader() == "built-in"
        assert "--formal" not in tools.read_slang()  # the built-in command rejects it
        fake({"plugin": (1, "ERROR"), "help": (0, "No such command or cell type: read_slang")})
        with pytest.raises(tools.ToolError, match="cannot read SystemVerilog"):
            tools.slang_reader()
    finally:
        tools.slang_reader.cache_clear()


@pytest.mark.eda
def test_built_in_reader_gives_the_same_verdict(project, tmp_path, monkeypatch):
    code, output = tools.run(["yosys", "-p", "help read_slang"], tmp_path)
    if "read_slang [options]" not in output:
        pytest.skip("this Yosys has no built-in read_slang")
    monkeypatch.setattr(formal, "read_slang", lambda: [
        "read_slang", "--no-synthesis-define", "-D", "FORMAL"])  # fmt: skip
    code, result = gate(project(), tmp_path / "out")
    assert (code, result["verdict"]) == (0, "PASS")
    assert "plugin" not in (tmp_path / "out/golden_bmc.sby").read_text()


@pytest.mark.eda
@pytest.mark.parametrize("frontend", ["slang", "verilog"])
def test_package_struct_and_parameter_with_both_front_ends(packaged, tmp_path, frontend):
    if frontend == "verilog" and not shutil.which("sv2v"):
        pytest.skip("sv2v is not on PATH")
    config = packaged(tmp_path, frontend=frontend, mutation={"targets": ["slot.sv"]})
    code, result = gate(config, tmp_path / "out")
    assert (code, result["failed_stages"]) == (0, [])
    assert result["settings"]["frontend"] == frontend
    assert ("sv2v" in result["tools"]) == (frontend == "verilog")
    mutation = result["stages"]["mutation"]
    # What is in the branch that is switched off cannot be graded.
    off = STRUCT_RTL.splitlines().index("    assign odd = in_data[0] ^ in_data[1];") + 1
    everything = mutate.generate(STRUCT_RTL, "slot.sv")
    assert set(mutation["inactive"]) == {m.id for m in everything if m.line == off}
    graded = mutation["tuning"]["mutants"] + mutation["held_out"]["mutants"]
    assert {m["file"] for m in graded} == {"slot.sv"}
    assert {m["outcome"] for m in graded} <= {"killed", "survived"}
    assert mutation["held_out"]["killed"] > 0

    on = packaged(tmp_path, frontend=frontend, parameters={"Extra": 1})
    workspace = formal.Workspace(load(on), tmp_path / "bank")
    assert pipeline.build_bank(workspace, 2).generated > 0
    assert "-G Extra=1" in " ".join(workspace._script())


@pytest.mark.eda
def test_an_assertion_in_the_rtl_does_not_count_as_a_kill(project, tmp_path):
    inside = "  own: assert property (@(posedge clk) in_ready == !out_valid);\nendmodule"
    weak = "a_reset: assert property (@(posedge clk) !rst_n |-> !out_valid);\n"
    weak += f"c_full: cover property ({AT} out_valid);"
    _, result = gate(project(weak, RTL.replace("endmodule", inside)), tmp_path / "out")
    mutation = result["stages"]["mutation"]
    graded = mutation["tuning"]["mutants"] + mutation["held_out"]["mutants"]
    assert "own" in result["stages"]["soundness"]["assertions"]
    assert {k for m in graded for k in m["killed_by"]} <= {"a_reset"}
    ready = next(m for m in graded if (m["line"], m["original"]) == (11, "!"))
    assert ready["outcome"] == "unresolved"


# ---------------------------------------------------------------------- Port-only


def test_stub_has_the_ports_and_no_body():
    text = ports.stub(STRUCT_RTL, "slot")
    assert "in_ready" in text and "beat" not in text and "always_ff" not in text
    assert "input wire  logic       clk" in text
    assert ports.interface(STRUCT_RTL, "slot").startswith("module slot import slot_pkg::*;")
    with pytest.raises(ConfigError, match="no RTL file declares"):
        ports.stub(RTL, "other")
    with pytest.raises(ConfigError, match="no ANSI port list"):
        ports.stub("module old (a, b); input a; output b; endmodule", "old")


def test_port_and_checker_names():
    header = (
        "module m #(parameter int W = 2) (input clk, input p::t_t [W-1:0] a, b, output logic "
        "[3:0] o [W], input logic [1:0] d = f(1, x)); endmodule"
    )
    assert ports.port_names(header, "m") == {"clk", "a", "b", "o", "d"}
    text = "bind m chk #(.W(2)) u_one (.*); bind m chk u_two (.*);"
    assert ports.bound_instances({"k.sv": text}) == {"u_one", "u_two"}


@pytest.mark.eda
def test_a_trace_shows_no_internal_signal(project, tmp_path):
    design = RTL.replace(
        "  assign in_ready = !out_valid;",
        "  logic secret;\n  assign secret = out_valid;\n  assign in_ready = !secret;",
    )
    false = checker(f"a_false: assert property ({AT} in_valid |=> !out_valid);", "proposal")
    seen = {}
    for flag in (False, True):
        config = project(port_only_sva=flag, design=design)
        session = AgentSession(config, tmp_path / str(flag), jobs=2)
        assert session.propose_sva(false)["accepted"]
        session.evaluate_tuning()
        seen[flag] = set(session.counterexample_feedback()["failed_assertions"][0]["signals"])
    assert "secret" in seen[False] and "secret" not in seen[True]
    assert {"in_valid", "out_valid", "u_proposal.in_valid"} <= seen[True]
    assert all("." in name or name in ports.port_names(RTL, "slot") for name in seen[True])


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("bind u_inner k u ();", "does not attach"),
        ("module k; x: assert property (@(posedge c) $root.a); endmodule", r"\$root"),
        ("module k; x: assert property (@(posedge c) slot.a); endmodule", "reaches into"),
        ('`include "secrets.svh"', "hides text"),
        ("module k; `HIDDEN endmodule", "not defined"),
        ("module k; slot copy (.*); endmodule", "instantiates"),
        ("module k; slot #(.W(1)) copy (.*); endmodule", "instantiates"),
    ],
)
def test_screen_rejects(text, problem):
    found = ports.screen({"k.sv": text}, "slot", {"slot"})
    assert len(found) == 1 and re.search(problem, found[0])


def test_screen_accepts_a_port_checker():
    assert ports.screen({"k.sv": checker(GOOD)}, "slot", {"slot"}) == []


LEAK = (
    "module leak (input logic clk, input logic hidden);\n%s\nendmodule\nbind slot leak u_l (%s);\n"
)
HOLD = "a_h: assert property (@(posedge clk) hidden || !hidden);"


@pytest.mark.eda
@pytest.mark.parametrize(
    "text",
    [
        LEAK % (HOLD, ".clk(clk), .hidden(hidden)"),
        LEAK % (HOLD, ".*"),
        LEAK % (HOLD, ".clk, .hidden"),
        LEAK % (HOLD, ".clk(clk), .hidden(in_valid && hidden)"),
        LEAK % (HOLD.replace("hidden ||", "gen_x.deep ||"), ".clk(clk), .hidden(in_valid)"),
    ],
)
def test_internal_signal_fails_only_the_port_only_check(project, tmp_path, text):
    design = RTL.replace(
        "  assign in_ready = !out_valid;",
        "  logic hidden;\n  assign hidden = out_valid;\n  assign in_ready = !hidden;\n"
        "  if (1) begin : gen_x\n    logic deep;\n    assign deep = hidden;\n  end",
    )
    config = load(project(design=design))
    workspace = formal.Workspace(config, tmp_path / "work")
    workspace.add_proposal("leak.sv", text)
    script = "; ".join(workspace._script())
    assert tools.run(["yosys", "-q", "-p", script], tmp_path / "work/src")[0] == 0
    sva = {"slot_sva.sv": checker(GOOD), "leak.sv": text}
    result = ports.check(config, sva, workspace.path)
    assert result["status"] == "FAIL"
    assert any(name in " ".join(result["problems"]) for name in ("'hidden'", "'gen_x'"))


@pytest.mark.eda
def test_port_only_gate_passes_and_blocks_a_leak(project, tmp_path):
    code, result = gate(project(port_only_sva=True), tmp_path / "good")
    assert (code, result["stages"]["port_only"]) == (0, {"status": "PASS", "problems": []})

    design = RTL.replace(
        "  assign in_ready", "  logic h;\n  assign h = in_valid;\n  assign in_ready"
    )
    leak = (
        "module leak (input logic clk, input logic h);\nc_h: cover property (@(posedge clk) h);\n"
    )
    leak += "endmodule\nbind slot leak u_l (.*);\n"
    config = project(design=design, port_only_sva=True, lint={"waive": ["UNUSEDSIGNAL"]})
    with (config.parent / "slot_sva.sv").open("a") as file:
        file.write(leak)
    code, result = gate(config, tmp_path / "bad")
    assert code == 1
    assert result["failed_stages"] == ["port_only", "mutation"]
    assert "'h'" in result["stages"]["port_only"]["problems"][0]

    session = AgentSession(project(port_only_sva=True, design=design), tmp_path / "s", jobs=2)
    answer = session.propose_sva(leak.replace("c_h: cover", "a_h: assert"))
    assert not answer["accepted"] and "'h'" in answer["problems"][0]


def test_docker_build_context_holds_everything_the_image_copies():
    root = Path(__file__).parent.parent
    allowed = {
        line[1:].removesuffix("/**")
        for line in (root / ".dockerignore").read_text().splitlines()
        if line.startswith("!")
    }
    copies = [
        line.split()[1:-1]
        for line in (root / "Dockerfile").read_text().splitlines()
        if line.startswith("COPY ")
    ]
    assert copies and {name for names in copies for name in names} <= allowed


# --------------------------------------------------------------------------- Salt


def test_salt_is_read_from_the_environment_and_hidden_from_tools(monkeypatch, tmp_path):
    monkeypatch.delenv(salt.SALT_VARIABLE, raising=False)
    assert salt.read() == ""
    monkeypatch.setenv(salt.SALT_VARIABLE, "short")
    with pytest.raises(salt.SaltError, match="at least 16"):
        salt.read()
    monkeypatch.setenv(salt.SALT_VARIABLE, SECRET)
    assert salt.read() == SECRET
    code, output = tools.run(["env"], tmp_path)
    assert code == 0 and "PATH=" in output
    assert SECRET not in output and salt.SALT_VARIABLE not in output
    with pytest.raises(salt.SaltError) as error:
        salt.guard(f"x{SECRET}x", "a file")
    assert SECRET not in str(error.value)


@pytest.mark.eda
def test_salt_is_in_no_response_and_no_file(project, tmp_path, monkeypatch):
    monkeypatch.setenv(salt.SALT_VARIABLE, SECRET)
    base = f"c_full: cover property ({AT} out_valid && !out_ready);"
    session = AgentSession(project(base), tmp_path / "session", jobs=2)
    proposal = checker(GOOD.replace("c_full", "c_again"), name="proposal")
    responses = []
    for method in SCHEMAS:
        params = {"sva": proposal} if method == "propose_sva" else {}
        responses.append(session.handle({"method": method, "params": params}))
    assert responses[-1]["held_out"]["total"] > 0
    assert SECRET not in json.dumps(responses) + repr(vars(session))
    sealed = json.loads((tmp_path / "session/sealed/attestation.json").read_text())
    assert sealed["stages"]["mutation"]["salted"] is True
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files and not any(SECRET.encode() in p.read_bytes() for p in files)
    assert os.environ[salt.SALT_VARIABLE] == SECRET

    monkeypatch.setattr(AgentSession, "evaluate_tuning", lambda self: {"leak": SECRET})
    with pytest.raises(salt.SaltError, match="the agent"):
        AgentSession(project(base), tmp_path / "leaky", jobs=2).handle(
            {"method": "evaluate_tuning"}
        )


# ------------------------------------------------------------ Exports, equivalence


def test_export_names_every_input_and_says_that_it_was_not_run(project):
    config = load(project(parameters={"Extra": 1}, defines={"SYNTHESIS": ""}))
    files = export.render(config, {"slot_sva.sv": checker(GOOD)})
    assert tuple(files) == export.FILES
    assert checker(GOOD).strip() in files["bind_sva.sv"]
    for text in files.values():
        assert "NOT run in a commercial tool" in text
    for name in export.FILES[1:]:
        assert "$root/slot.sv" in files[name] and "+define+SYNTHESIS" in files[name]
    assert "elaborate -top slot -parameter Extra {1}" in files["jasper_import.tcl"]
    assert "reset -expression {!rst_n}" in files["jasper_import.tcl"]
    assert "netlist reset rst_n -active_low" in files["questa_formal_import.tcl"]


@pytest.mark.eda
def test_exports_are_attested_and_survivors_are_classified(project, tmp_path):
    # Without a_idle one real gap is open. The redundant guard gives an equivalent mutant.
    body = "\n".join(line for line in GOOD.splitlines() if "a_done" not in line)
    design = RTL.replace("else if (out_ready)", "else if (out_valid && out_ready)")
    out = tmp_path / "out"
    _, result = gate(project(body, design), out)
    for name, digest in result["exports_sha256"].items():
        assert hashlib.sha256((out / "export" / name).read_bytes()).hexdigest() == digest

    before = (out / "attestation.json").read_bytes()
    code, answer = gate(project(body, design), out, "equiv")
    assert code == 0
    assert (out / "attestation.json").read_bytes() == before
    assert answer["controls"] == {"design_against_itself": "PASS", "killed_mutant": "FAIL"}
    verdicts = {(m["original"], m["replacement"]): m["verdict"] for m in answer["survivors"]}
    assert verdicts[("out_valid", "1'b1")] == "equivalent"
    assert "distinguishable" in verdicts.values()


def test_equivalence_needs_a_gate_run(project, tmp_path, capsys):
    assert main(["equiv", "--config", str(project()), "--out", str(tmp_path / "none")]) == 2
    assert "run the gate first" in capsys.readouterr().err
