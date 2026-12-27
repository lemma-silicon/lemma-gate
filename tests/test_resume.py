"""A run that is really interrupted: other processes, a model program that fails, SIGKILL.

test_pinning.py covers the same states inside one process. Here ``lemma-agent run`` is a process
of its own. It starts a program as its model, that program fails or hangs in the middle of round
2, and ``--resume`` must end in the state of a run that was never interrupted.
"""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import AT, GOOD, checker, lasting
from test_agent_loop import BASE, PINNED, PLAN, SECRET, SPEC, WRONG, block

from lemma_agent import checkpoint
from lemma_gate.salt import SALT_VARIABLE

ANSWERS = (
    block(json.dumps(PLAN), "json"),
    block(checker(f"a_ready: assert property ({AT} in_ready == !out_valid);{WRONG}", "proposal")),
    block(checker(GOOD.replace("c_full", "c_again"), "proposal")),
)
OTHER = "claude-haiku-5-5"
# The model. It must not need the Python of this repository, which the sandbox hides. Each call
# leaves its arguments in "calls". The files fault.N say what happens to answer N.
MODEL = """#!/bin/sh
here=${0%/*}
n=$(grep -c '^</assistant>$')
echo "$n $(echo "$*" | tr "\\n" " ")" >> "$here/calls"
env >> "$here/env"
fault=$(cat "$here/fault.$n" 2>/dev/null)
case "$fault" in
  busy) cat "$here/busy"; exit 1 ;;
  hang) touch "$here/hanging"; sleep 600 ;;
  fallback) sed "s/PINNED/OTHER/g" "$here/answer.$n"; exit 0 ;;
esac
cat "$here/answer.$n"
"""
# The command line of lemma-agent, without the minutes between two tries of a busy model.
RUN = "import sys; from lemma_agent import cli, providers; providers.WAITS = (0, 0); " \
      "sys.exit(cli.main(sys.argv[1:]))"  # fmt: skip


class Run:
    def __init__(self, root: Path, config: Path, spec: Path, model: Path):
        self.root, self.model = root, model
        self.words = [sys.executable, "-c", RUN, "run", "--config", str(config), "--spec",
                      str(spec), "--max-workers", "2"]  # fmt: skip
        path = f"{model}{os.pathsep}{os.environ['PATH']}"
        self.env = {**os.environ, "PATH": path, SALT_VARIABLE: SECRET}

    def start(self, out: str, *more: str) -> subprocess.Popen:
        return subprocess.Popen(
            [*self.words, "--out", str(self.root / out), *more], env=self.env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        )  # fmt: skip

    def finish(self, out: str, *more: str) -> tuple[int, str]:
        process = self.start(out, *more)
        _, errors = process.communicate(timeout=300)
        return process.returncode, errors

    def fault(self, number: int, kind: str | None) -> None:
        path = self.model / f"fault.{number}"
        path.write_text(kind) if kind else path.unlink()

    def calls(self) -> list[str]:
        """The calls of the model since the last question about them."""
        path = self.model / "calls"
        lines = path.read_text().splitlines()
        path.unlink()
        assert all(PINNED in line and OTHER not in line for line in lines)
        return [line.split()[0] for line in lines]

    def state(self, out: str) -> dict:
        return json.loads((self.root / out / checkpoint.NAME).read_text())

    def evidence(self, out: str) -> dict:
        return json.loads((self.root / out / "evidence.json").read_text())


@pytest.fixture(params=["claude-cli", "cli_exec"])
def run(request, project, tmp_path):
    model = tmp_path / "model"
    model.mkdir()
    program = model / "claude"
    program.write_text(MODEL.replace("PINNED", PINNED).replace("OTHER", OTHER))
    program.chmod(0o755)
    whole = {"is_error": False, "num_turns": 1, "stop_reason": "end_turn"}
    for number, answer in enumerate(ANSWERS):
        reply = {**whole, "modelUsage": {PINNED: {}}, "model": PINNED, "result": answer}
        (model / f"answer.{number}").write_text(json.dumps(reply))
    busy = {"is_error": True, "api_error_status": 529, "result": "overloaded"}
    (model / "busy").write_text(json.dumps(busy))
    agent = {
        "provider": request.param,
        "model": PINNED,
        "max_rounds": 2,
        "candidates": 0,
    }  # the scratchpad has its own test, see test_scratchpad.py
    if request.param == "cli_exec":
        agent |= {"command": ["claude", "-m", "{model}"], "answer": "json", "model_field": "model"}
    spec = tmp_path / "spec.md"
    spec.write_text(SPEC)
    return Run(tmp_path, project(BASE, port_only_sva=True, agent=agent), spec, model)


SAME = ("provider", "commitments", "turns", "baseline", "rounds", "rejected_by_lemma_gate",
        "plan_trace", "suite_sha256", "grade", "replay")  # fmt: skip


@pytest.mark.eda
def test_a_run_that_is_cut_off_ends_like_one_that_is_not(run):
    code, errors = run.finish("whole")
    assert code == 0, errors
    assert run.calls() == ["0", "1", "2"]
    whole = run.evidence("whole")
    assert whole["interruptions"] == [] and len(whole["rounds"]) == 2

    # 1. The provider fails in round 2, also when it is asked again.
    run.fault(2, "busy")
    code, errors = run.finish("parts")
    assert code == 3 and "run again with --resume" in errors
    assert run.calls() == ["0", "1", "2", "2", "2"]
    state = run.state("parts")
    assert (len(state["turns"]), len(state["rounds"]), state["final"]) == (2, 1, None)
    assert not (run.root / "parts" / "evidence.json").exists()

    # 2. Another model answers after the resume. Its answer is refused and not stored.
    run.fault(2, "fallback")
    code, errors = run.finish("parts", "--resume")
    assert code == 2 and OTHER in errors and run.calls() == ["2"]
    assert run.state("parts")["turns"] == state["turns"]

    # 3. The machine dies while the model thinks: SIGKILL for the run and all its children.
    run.fault(2, "hang")
    process = run.start("parts", "--resume")
    deadline = time.monotonic() + 120
    while not (run.model / "hanging").exists():
        assert time.monotonic() < deadline and process.poll() is None
        time.sleep(0.05)
    os.killpg(process.pid, signal.SIGKILL)
    assert process.wait(30) == -signal.SIGKILL
    process.communicate()
    assert run.calls() == ["2"]
    assert run.state("parts")["rounds"] == state["rounds"]

    # 4. The model is back. It is asked only for the answer that is missing.
    run.fault(2, None)
    code, errors = run.finish("parts", "--resume")
    assert code == 0, errors
    assert run.calls() == ["2"]
    parts = run.evidence("parts")
    for key in SAME:
        assert parts[key] == whole[key], key
    assert {t["model"] for t in parts["turns"]} == {PINNED}
    assert parts["provider"]["allow_model_fallback"] is False
    for name in ("attestation.json", "round_1.json", "round_2.json", "verif_plan.json"):
        left, right = (run.root / out / name for out in ("whole", "parts"))
        same = lasting(left) == lasting(right) if name == "attestation.json" else (
            left.read_bytes() == right.read_bytes())  # fmt: skip
        assert same, name
    reasons = [i["reason"] for i in parts["interruptions"]]
    assert reasons[0].startswith("ProviderUnavailable") and "529" in reasons[0]
    assert reasons[1].startswith("ModelFallbackError") and OTHER in reasons[1]
    assert reasons[2:] == ["the process was killed or crashed"]

    # The model never saw the salt, and a config with another model is another run.
    assert SECRET not in (run.model / "env").read_text()
    config = Path(run.words[run.words.index("--config") + 1])
    config.write_text(config.read_text().replace(PINNED, OTHER))
    code, errors = run.finish("parts", "--resume")
    assert code == 2 and "another run" in errors and "model" in errors
