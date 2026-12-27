"""When the proof of the whole suite does not end, the open assertions are proven apart."""

import json

import pytest
from conftest import AT, GOOD, RTL

from lemma_gate import engines, formal
from lemma_gate.config import load
from lemma_gate.tools import proven_outputs, run_sby

pytestmark = pytest.mark.eda
# False after more cycles than BMC looks at, so BMC passes and there is no proof.
DEEP = """
  logic [4:0] n;
  always_ff @(posedge clk or negedge rst_n) if (!rst_n) n <= '0; else n <= n + 5'd1;
  a_deep: assert property (@(posedge clk) n != 5'd30);
"""
INSIDE = RTL.replace("endmodule", f"own: assert property ({AT} %s);\nendmodule")


@pytest.mark.parametrize(
    ("body", "design", "unproven"),
    [
        (GOOD, RTL, []),
        (GOOD + DEEP, RTL, ["a_deep"]),
        (GOOD, INSIDE % "in_ready != out_valid", []),
        (GOOD, INSIDE.replace("endmodule", f"{DEEP}endmodule") % "in_ready != out_valid",
         ["a_deep"]),
    ],
)  # fmt: skip
@pytest.mark.parametrize("log", ["kept", "lost", "alone_fails"])
def test_split_proof(project, tmp_path, monkeypatch, body, design, unproven, log):
    def joint_proof_ends_without_result(job, cwd):
        found = run_sby(job, cwd)
        alone = log == "alone_fails" and job.startswith("golden_prove_alone")
        if job != "golden_prove" and not alone:
            return found
        if log != "kept":
            (cwd / job / "engine_0" / "logfile.txt").unlink()
        return formal.replace(found, status="TIMEOUT", failures=())

    monkeypatch.setattr(formal, "run_sby", joint_proof_ends_without_result)
    path = project(body, design, mutation={"method": "bounded"})
    workspace = formal.Workspace(load(path), tmp_path / "work")
    found = formal.check_golden(workspace, 3)["soundness"]
    assert found["bmc"] == "PASS" and found["unproven"] == unproven
    assert found["status"] == ("FAIL" if unproven else "PASS")
    assert found["prove"] == ("TIMEOUT" if unproven else "PASS")


@pytest.mark.parametrize("stopped", ["UNKNOWN", "TIMEOUT"])
def test_every_engine_is_asked_about_an_assertion_that_is_open(
    project, tmp_path, monkeypatch, stopped
):
    """With the method certified: the joint proof ends without a result, and so does PDR on the
    deep assertion. A budget that is used up is a result of the run. A clock that ran out is not."""
    real = engines.run

    def run(job, cwd, stop=None):
        if job == "golden_prove" or job.endswith(("_pdr", "_ric3")):
            return formal.replace(real(job, cwd, stop), status=stopped, failures=())
        return real(job, cwd, stop)

    monkeypatch.setattr(engines, "run", run)
    config = load(project(GOOD + DEEP, effort={"induction_depth": 4}))
    workspace = formal.Workspace(config, tmp_path / "work")
    found = formal.check_golden(workspace, 3)["soundness"]
    assert found["status"] == "FAIL" and found["prove"] == stopped
    assert found["unproven"] == ["a_deep"]  # k-induction proves all the others
    assert found.get("stopped_by_wall_clock", []) == ["a_deep"] * (stopped == "TIMEOUT")


def test_an_assertion_that_fails_late_is_refuted(project, tmp_path):
    workspace = formal.Workspace(load(project(GOOD + DEEP)), tmp_path / "work")
    found = formal.check_golden(workspace, 3)["soundness"]
    assert found["bmc"] == "PASS" and found["prove"] == found["status"] == "FAIL"
    assert [(f["mode"], f["assertion"]) for f in found["failures"]] == [("prove", "a_deep")]


def test_a_name_is_proven_only_if_every_copy_is(tmp_path):
    (tmp_path / "engine_0").mkdir()
    (tmp_path / "model").mkdir()
    log = "Proved output 0 in frame 3.\nProved output  1 in frame 0 (trivial).\nOutput 2 open\n"
    (tmp_path / "engine_0/logfile.txt").write_text(log)
    asserts = [["\\u_a.a_two"], ["\\u_a.a_one"], ["\\u_b.a_two"]]
    (tmp_path / "model/design_aiger.ywa").write_text(json.dumps({"asserts": asserts}))
    assert proven_outputs(tmp_path) == {"a_one"}
