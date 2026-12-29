"""Several machines can share the proofs of one grade, and the record is the same."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import AT

from lemma_gate import answers, metamutant, shares, simulation, tools
from lemma_gate.config import load
from lemma_gate.meter import Meter
from lemma_gate.mutate import Mutant
from lemma_gate.pipeline import run_check
from lemma_gate.prepass import SURVIVORS
from lemma_gate.report import TELEMETRY, cross_host_digest

JOB = "[options]\nmode bmc\n\n[engines]\nsmtbmc\n\n[files]\na.sv src/a.sv\n\n[script]\nprep\n"


@pytest.fixture
def store(tmp_path: Path):
    answers.use(tmp_path / "answers", lambda text: "sby 1")
    yield answers.STORE
    answers.use(None, str)


def finished(root: Path, job: str = "job") -> Path:
    """The folder of a job that SBY has ended."""
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src/a.sv").write_text("module a; endmodule")
    (root / f"{job}.sby").write_text(JOB)
    for name, text in {
        "status": "FAIL 2 0", f"{job}.xml": "<testsuites/>", "engine_0/trace.vcd": "$end",
        "model/design.btor": "large", "model/design_aiger.ywa": "{}", "src/a.sv": "copy",
    }.items():  # fmt: skip
        path = root / job / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def test_an_answer_comes_back_with_the_small_files_of_its_job(store, tmp_path):
    one, two = finished(tmp_path / "one"), finished(tmp_path / "two")
    store.keep("job", one, "what SBY said")
    (two / "job/status").write_text("an older run")
    assert store.recall("job", two) == "what SBY said"
    there = {str(p.relative_to(two / "job")) for p in (two / "job").rglob("*") if p.is_file()}
    assert there == {
        "status", "job.xml", "engine_0/trace.vcd", "model/design_aiger.ywa", answers.OUTPUT
    }  # fmt: skip
    assert (two / "job/status").read_text() == "FAIL 2 0"


def test_another_input_or_tool_is_another_question(store, tmp_path):
    root = finished(tmp_path / "run")
    store.keep("job", root, "said")
    (root / "src/a.sv").write_text("module a; wire b; endmodule")
    assert store.recall("job", root) is None
    root = finished(tmp_path / "run")
    assert store.recall("job", root) == "said"
    answers.use(store.folder, lambda text: "sby 2")
    assert answers.STORE.recall("job", root) is None
    (root / "job.sby").write_text(JOB.replace("prep", "prep -flatten"))
    answers.use(store.folder, lambda text: "sby 1")
    assert answers.STORE.recall("job", root) is None


def test_the_solver_is_not_started_for_a_known_answer(store, tmp_path, monkeypatch):
    root = finished(tmp_path / "run")
    store.keep("job", root, "said")
    monkeypatch.setattr(tools, "Measured", None)  # a start would fail
    assert tools.run_sby("job", root).status == "FAIL"


@pytest.mark.parametrize("how", ["mixed", "cut", "empty"])
def test_a_damaged_answer_is_a_missing_one(store, tmp_path, how):
    """Two downloads that write one file at the same time leave parts of both."""
    root = finished(tmp_path / "run")
    (root / "job/engine_0/trace.vcd").write_text("".join(f"{k * k % 977} " for k in range(9000)))
    store.keep("job", root, "said")
    file = next(store.folder.glob("*.tar.gz"))
    good = file.read_bytes()
    (root / "job/status").write_text("FAIL 2 1234")
    store.keep("job", root, "said, a little later")
    other, half = file.read_bytes(), len(good) // 2
    file.write_bytes({"mixed": good[:half] + other[half:], "cut": good[:half], "empty": b""}[how])
    assert store.recall("job", root) is None and store.found == 0
    assert not (root / "job").exists() and not file.exists()
    store.keep("job", finished(root), "said again")
    assert store.recall("job", root) == "said again"


def test_a_share_is_read_and_covers_each_mutant_once():
    mutants = [Mutant(f"{k:02}", "", 0, 0, "", "", "", 0, 0, "") for k in range(10)]
    parts = [shares.read(f"proofs:{k}/3").mine(reversed(mutants)) for k in (1, 2, 3)]
    assert sorted(m.id for part in parts for m in part) == [m.id for m in mutants]
    assert [len(p) for p in parts] == [4, 3, 3]
    assert shares.read("golden") == shares.Share("golden")
    for wrong in ("proofs", "witnesses:1/3", "proofs:0/3", "proofs:4/3", "golden:1/2", "other:1/2"):
        with pytest.raises(ValueError):
            shares.read(wrong)


def test_the_time_of_all_machines_is_added_up():
    def machine(step: str, wall: float, grading: float) -> dict:
        return {"step": step, "workers": 3, "wall_s": wall, "grading_s": grading, "jobs": [1.0],
                "peak_rss_mb": wall, "won": {"pdr": 2}, "opinions": {}}  # fmt: skip

    meter = Meter()
    meter.graded(60, 60.0)
    assert "machines" not in meter.summary(3)
    meter.absorb(
        [machine("golden", 100, 0), machine("proofs", 500, 100), machine("proofs", 300, 80)]
    )
    found = meter.summary(3)
    assert found["mutants_per_minute"] == 15.0  # 60 in 240 s of all machines, and not 60 in 60 s
    assert found["machines"] == 4 and found["peak_rss_mb"] == 500
    assert 900 <= found["wall_s"] < 902 and 600 <= found["elapsed_s"] < 602
    assert found["solver_jobs"] == 3 and found["settled_by_engine"] == {"pdr": 6}


@pytest.mark.eda
def test_shares_give_the_record_of_a_whole_run(project, tmp_path, monkeypatch):
    """One machine simulates, the workers only prove, and the record is that of one machine."""
    # Without a_done and a_load, some faults are left to the proofs.
    body = f"  a_hold: assert property ({AT} out_valid && !out_ready |=> out_valid);\n"
    config = load(project(body, mutation={"method": "certified", "max_mutants": 0}))
    whole = run_check(config, tmp_path / "whole", 2)
    answers.use(tmp_path / "answers", tools.versions_of_job)

    def run(name: str) -> str:
        said: list[str] = []
        share = shares.read(name)
        with shares.Notes(share, 2):
            folder = tmp_path / name.replace("/", "_").replace(":", "_")
            assert run_check(config, folder, 2, progress=said.append, share=share) == {}
        return "\n".join(said)

    try:
        assert "survivors in sim_survivors.json" in run("golden")
        left = json.loads((tmp_path / "answers" / SURVIVORS).read_text())["survivors"]
        with monkeypatch.context() as patched:
            for name in ("Model", "Simulation"):  # a worker needs none of this
                patched.setattr(simulation, name, forbidden)
            patched.setattr(metamutant, "build", forbidden)
            said = [run("proofs:1/2"), run("proofs:2/2")]
        assert all("was simulated here" not in text for text in said)
        assert sum(int(t.split("share        ")[1].split()[0]) for t in said) == len(left) > 0
        assert answers.STORE.kept > 0
        known = answers.STORE.found
        last = run_check(config, tmp_path / "last", 2)
        assert answers.STORE.found > known
    finally:
        answers.use(None, str)
    assert cross_host_digest(last) == cross_host_digest(whole)
    assert last[TELEMETRY]["machines"] == 4 and "machines" not in whole[TELEMETRY]
    survivors = [m for m in json.loads(json.dumps(whole))["stages"]["mutation"]["tuning"]["mutants"]
                 if m["outcome"] != "killed"]  # fmt: skip
    assert survivors


def forbidden(*_, **__):
    raise AssertionError("a worker must not simulate")


@pytest.mark.eda
def test_the_file_of_another_question_is_not_used(project, tmp_path):
    """The coordinator had another suite. So the worker does its own simulation, and says so."""
    body = f"  a_hold: assert property ({AT} out_valid && !out_ready |=> out_valid);\n"
    settings = {"method": "certified", "max_mutants": 0}
    answers.use(tmp_path / "answers", tools.versions_of_job)
    said: list[str] = []
    try:
        config = load(project(body, mutation=settings))
        run_check(config, tmp_path / "one", 2, share=shares.read("golden"))
        config = load(project(body.replace("|=> out_valid", "|=> 1"), mutation=settings))
        run_check(
            config, tmp_path / "two", 2, progress=said.append, share=shares.read("proofs:1/9")
        )
    finally:
        answers.use(None, str)
    assert any("was simulated here" in line for line in said)
