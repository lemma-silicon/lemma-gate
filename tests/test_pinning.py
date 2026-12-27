"""One pinned model, an isolated command line provider, checkpoints and pre-registration."""

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest
from conftest import AT, GOOD, checker
from test_agent_loop import BASE, PINNED, PLAN, SECRET, SPEC, WRONG, block

from lemma_agent import checkpoint, cli, engine, preregistration, prompts, providers
from lemma_gate import tools
from lemma_gate.agent_api import AgentSession
from lemma_gate.config import ConfigError, load
from lemma_gate.salt import SALT_VARIABLE, SaltError

AGENT = {"provider": "claude-cli", "model": PINNED}
HTTP = ("overloaded", 529)


# ------------------------------------------------------------------ Pinned model


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"allow_model_fallback": True}, "must be false"),
        ({"provider": "gemini-list"}, "'agent.provider'"),
        ({"model": ""}, "invalid value"),
        ({"effort": "low"}, "'agent.effort'"),
        ({"max_rounds": 5}, "from 1 to 4"),
        ({"fallback_models": "x"}, "unknown setting"),
    ],
)
def test_a_config_names_one_model_and_no_fallback(project, change, message):
    assert load(project(agent=AGENT)).agent.allow_model_fallback is False
    with pytest.raises(ConfigError, match=message):
        load(project(agent={**AGENT, **change}))


def test_the_command_line_cannot_overrule_the_config(project):
    config = load(project(agent={**AGENT, "max_rounds": 3}))
    assert cli.settings(config, "", "", None) == ("claude-cli", PINNED, "high", 3)
    assert cli.settings(config, "replay", "", None)[0] == "replay"
    for asked in (("openai", "", None), ("", "claude-haiku-5-5", None), ("", "", 4)):
        with pytest.raises(ConfigError, match="the config fixes"):
            cli.settings(config, *asked)


def test_an_answer_of_another_model_is_an_error():
    assert providers.require_model(PINNED, PINNED) == PINNED
    assert providers.require_model("gpt-x", "gpt-x-2026-11-02") == "gpt-x-2026-11-02"
    for other in ("claude-haiku-5-5", f"{PINNED}-mini", "", None):
        with pytest.raises(providers.ModelFallbackError, match=PINNED):
            providers.require_model(PINNED, other)


class Busy(Exception):
    status_code = 529


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [
        (SimpleNamespace(model="claude-haiku-5-5", stop_reason="end_turn", content=[]),
         providers.ModelFallbackError),
        (SimpleNamespace(stop_reason="end_turn", content=[]), providers.ModelFallbackError),
        (SimpleNamespace(model=PINNED, stop_reason="refusal", content=[]),
         providers.ProviderError),
        (Busy(), providers.ProviderUnavailable),
    ],
)  # fmt: skip
def test_the_anthropic_provider_fails_closed(outcome, expected):
    class Stream:
        def __init__(self, **request):
            assert request["model"] == PINNED and "fallbacks" not in request

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def get_final_message(self):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    client = SimpleNamespace(messages=SimpleNamespace(stream=Stream))
    provider = providers.Anthropic("system", PINNED, client)
    with pytest.raises(expected) as caught:
        provider.send("one")
    assert type(caught.value) is expected and provider._messages == []


# ------------------------------------------------- The isolated command line model

# It answers like "claude -p --output-format json", and reports what it could see.
PROGRAM = """#!{python}
import json, os, pathlib, sys
text = sys.stdin.read()
seen = {{"argv": sys.argv[1:], "cwd": os.getcwd(), "files": os.listdir("."),
        "env": sorted(os.environ), "stdin": text}}
for name in {secrets!r}:
    try:
        seen[name] = pathlib.Path(name).read_text()
    except OSError as error:
        seen[name] = type(error).__name__
reply = {{"is_error": False, "num_turns": 1, "stop_reason": "end_turn", "permission_denials": [],
         "modelUsage": {{{model!r}: {{}}}}, "result": json.dumps(seen)}}
reply |= {change!r}
print(json.dumps(reply))
"""


@pytest.fixture
def program(tmp_path):
    def make(secrets=(), model=PINNED, **change) -> str:
        path = tmp_path / "bin" / "claude"
        path.parent.mkdir(exist_ok=True)
        path.write_text(PROGRAM.format(
            python=sys.executable, secrets=[str(s) for s in secrets], model=model, change=change
        ))  # fmt: skip
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    return make


def test_the_command_line_model_gets_only_the_prompt(tmp_path, monkeypatch, program):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    monkeypatch.setenv("SOME_SETTING", "x")
    provider = providers.ClaudeCLI("rules", PINNED, "high", (tmp_path,), program())
    monkeypatch.setattr(providers.ClaudeCLI, "sandboxed", False)
    seen = json.loads(provider.send("the spec and the ports"))
    assert seen["stdin"] == "the spec and the ports"
    assert seen["files"] == [] and seen["cwd"].startswith(("/tmp/", "/private/tmp/"))
    assert not os.path.exists(seen["cwd"])
    assert SALT_VARIABLE not in seen["env"] and "SOME_SETTING" not in seen["env"]
    argv = seen["argv"]
    assert argv[:3] == ["-p", "--model", PINNED]
    assert argv[argv.index("--tools") + 1] == "" and "--no-session-persistence" in argv
    assert argv[argv.index("--setting-sources") + 1] == "" and "--strict-mcp-config" in argv
    assert provider.receipt == {
        "model": PINNED,
        "effort": "high",
        "stdin_sha256": hashlib.sha256(b"the spec and the ports").hexdigest(),
        "sandbox": "none",
    }
    # There is no session, so the second call holds the first one.
    again = json.loads(provider.send("round 1"))["stdin"]
    assert "the spec and the ports" in again and again.rstrip().endswith("round 1\n</user>")


@pytest.mark.skipif(not shutil.which("sandbox-exec"), reason="only macOS has sandbox-exec")
def test_the_sandbox_hides_the_repository(tmp_path, program):
    hidden, public = tmp_path / "repo", tmp_path / "public.txt"
    hidden.mkdir()
    (hidden / "slot.sv").write_text("module slot; endmodule")
    public.write_text("public")
    repository = preregistration.Path(__file__).resolve().parent.parent
    names = [hidden / "slot.sv", repository / "README.md", public]
    provider = providers.ClaudeCLI("rules", PINNED, "high", (hidden, repository), program(names))
    command = provider.command()
    assert command[0] == "sandbox-exec"
    # The interpreter of the test program is in the repository, so another one runs it here.
    script = preregistration.Path(provider._program)
    script.write_text(script.read_text().replace(sys.executable, "/usr/bin/python3", 1))
    if not os.path.exists("/usr/bin/python3"):
        pytest.skip("no other Python")
    seen = json.loads(provider.send("question"))
    assert seen[str(hidden / "slot.sv")] == seen[str(repository / "README.md")] == "PermissionError"
    assert seen[str(public)] == "public" and provider.receipt["sandbox"] == "sandbox-exec"


@pytest.mark.parametrize(
    ("change", "error", "message"),
    [
        ({"model": "claude-haiku-5-5"}, providers.ModelFallbackError, "claude-haiku-5-5"),
        ({"modelUsage": {PINNED: {}, "claude-haiku-5-5": {}}}, providers.ModelFallbackError, "not"),
        ({"modelUsage": {}}, providers.ModelFallbackError, "unnamed"),
        ({"num_turns": 2}, providers.ProviderError, "without tools"),
        ({"permission_denials": [{"tool_name": "Read"}]}, providers.ProviderError, "tools"),
        ({"stop_reason": "max_tokens"}, providers.ProviderError, "max_tokens"),
        ({"result": ""}, providers.ProviderError, "empty"),
        ({"is_error": True, "result": "bad request", "api_error_status": 400},
         providers.ProviderError, "bad request"),
        ({"is_error": True, "result": HTTP[0], "api_error_status": HTTP[1]},
         providers.ProviderUnavailable, "529"),
        ({"is_error": True, "result": "You've hit your limit"},
         providers.ProviderUnavailable, "limit"),
    ],
)  # fmt: skip
def test_the_command_line_model_fails_closed(monkeypatch, program, change, error, message):
    monkeypatch.setattr(providers.ClaudeCLI, "sandboxed", False)
    waits = []
    monkeypatch.setattr(providers.time, "sleep", waits.append)
    provider = providers.ClaudeCLI("rules", PINNED, program=program(**change))
    with pytest.raises(error, match=message) as caught:
        provider.send("question")
    assert type(caught.value) is error and provider.receipt == {}
    # Only a model that is busy is asked again, and it is the same one.
    # (subprocess also sleeps, for milliseconds.)
    expected = list(providers.WAITS) if error is providers.ProviderUnavailable else []
    assert [w for w in waits if w >= 1] == expected


# -------------------------------------------------------------------- Checkpoint


def test_a_checkpoint_is_replaced_in_one_step(tmp_path, monkeypatch):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    path = tmp_path / checkpoint.NAME
    saved = checkpoint.Checkpoint(path, {"model": PINNED})
    saved.data["turns"].append({"prompt": "p", "answer": "a", "receipt": {}})
    saved.save()
    before = path.read_bytes()

    def crash(*_):
        raise OSError("no space")

    with monkeypatch.context() as patch:
        patch.setattr(checkpoint.os, "replace", crash)
        saved.data["turns"].append({"prompt": "q", "answer": "b", "receipt": {}})
        with pytest.raises(OSError, match="no space"):
            saved.save()
    assert path.read_bytes() == before and [p.name for p in tmp_path.iterdir()] == [path.name]
    saved.data["turns"][1]["answer"] = SECRET
    with pytest.raises(SaltError):
        saved.save()

    assert checkpoint.Checkpoint.resume(path, {"model": PINNED}).data["turns"][0]["answer"] == "a"
    with pytest.raises(checkpoint.CheckpointError, match=r"another run .*\['model'\]"):
        checkpoint.Checkpoint.resume(path, {"model": "claude-haiku-5-5"})
    with pytest.raises(checkpoint.CheckpointError, match=r"no .* to resume"):
        checkpoint.Checkpoint.resume(tmp_path / "none.json", {})


ANSWERS = (
    block(json.dumps(PLAN), "json"),
    block(checker(f"a_ready: assert property ({AT} in_ready == !out_valid);{WRONG}", "proposal")),
    block(checker(GOOD.replace("c_full", "c_again"), "proposal")),
)


class Scripted:
    """The pinned model with fixed answers. An exception in the list is raised once."""

    name, model = "claude-cli", PINNED

    def __init__(self, *answers):
        self.answers, self.history = list(answers), []
        self.receipt = {"model": PINNED}

    def restore(self, turns):
        self.history = list(turns)

    def send(self, prompt):
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        self.history.append((prompt, answer))
        return answer


@pytest.fixture
def setup(project, tmp_path, monkeypatch):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    spec = tmp_path / "spec.md"
    spec.write_text(SPEC)
    config = load(project(BASE, port_only_sva=True))

    def run(provider, out, resume=False):
        return engine.run(config, [spec], [], provider, tmp_path / out, 2, 2, resume=resume)

    return run


@pytest.mark.eda
def test_an_interrupted_run_goes_on_with_the_same_model(setup, tmp_path, monkeypatch):
    whole = setup(Scripted(*ANSWERS), "whole")
    busy = providers.ProviderUnavailable("HTTP 429")
    first = Scripted(*ANSWERS[:2], busy)
    with pytest.raises(engine.Interrupted, match="--resume"):
        setup(first, "parts")
    state = json.loads((tmp_path / "parts" / checkpoint.NAME).read_text())
    assert (len(state["turns"]), len(state["rounds"])) == (2, 1)
    assert state["interruptions"][0]["reason"] == "ProviderUnavailable: HTTP 429"
    with pytest.raises(engine.AgentError, match="not empty"):
        setup(Scripted(), "parts")

    # Out of memory in round 2, after the model has answered: the answer is not lost.
    def no_memory(*_):
        raise tools.OutOfMemory("not enough memory")

    second = Scripted(ANSWERS[2])
    with monkeypatch.context() as patch:
        patch.setattr(AgentSession, "evaluate_tuning", no_memory)
        with pytest.raises(engine.Interrupted, match="OutOfMemory"):
            setup(second, "parts", resume=True)
    assert [answer for _, answer in second.history] == list(ANSWERS)

    resumed = setup(Scripted(), "parts", resume=True)  # asks the model nothing
    assert len(resumed["interruptions"]) == 2 and not whole["interruptions"]
    for key in ("turns", "rounds", "rejected_by_lemma_gate", "suite_sha256", "grade", "replay"):
        assert resumed[key] == whole[key], key
    with pytest.raises(checkpoint.CheckpointError, match="model"):
        other = Scripted()
        other.model = "claude-haiku-5-5"
        setup(other, "parts", resume=True)


@pytest.mark.eda
def test_no_prompt_holds_a_line_of_the_rtl_and_the_plan_can_be_corrected(setup, tmp_path):
    provider = Scripted("no plan", *ANSWERS)
    evidence = setup(provider, "out")
    asked = [prompt for prompt, _ in provider.history]
    assert asked[1] == prompts.PLAN_AGAIN.format(
        problem="the plan is not JSON: Expecting value: line 1 column 1 (char 0)"
    )
    revise = asked[3]
    assert '"mutant_outputs"' in revise and '"differs_in_cycle"' in revise
    for hidden in ("mutated_line", "always_ff", "slot.sv", '"line"', '"operator"'):
        assert hidden not in revise
    assert evidence["provider"]["allow_model_fallback"] is False
    assert {t["model"] for t in evidence["turns"]} == {PINNED}
    assert [t["prompt_sha256"] for t in evidence["turns"]] == [providers.sha(p) for p in asked]
    row = evidence["rounds"][0]
    assert (row["properties_written"], row["assertions_proven"]) == (4, 1)
    assert row["rejected"] == {"unsound": 1, "vacuous": 2}


# --------------------------------------------------------------- Preregistration


@pytest.mark.eda
def test_a_run_must_be_the_one_that_was_registered(project, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    spec = tmp_path / "spec.md"
    spec.write_text(SPEC)
    # The recorded answers begin with round 1, so there are no drafts before it.
    pinned = {**AGENT, "max_rounds": 2, "candidates": 0}
    path = project(BASE, port_only_sva=True, sva=[], agent=pinned)
    folder, file = path.parent, path.parent / "PREREGISTRATION.json"
    command = ["--config", str(path), "--spec", str(spec), "--max-workers", "2"]
    assert cli.main(["preregister", *command, "--design", "slot@1", "--out", str(file)]) == 0
    data = json.loads(file.read_text())
    assert data["agent"]["model"] == PINNED and data["agent"]["allow_model_fallback"] is False
    assert data["agent"]["candidates"] == 0
    assert data["base_suite"] == "EMPTY (0 assertions)" and data["design"] == "slot@1"
    assert data["witness_mode"] == "port_miter_only" and data["mutants"]["held_out"] > 0
    assert SECRET not in file.read_text()

    transcript = tmp_path / "t"
    transcript.mkdir()
    for number, answer in enumerate(ANSWERS):
        (transcript / f"{number:02d}.response.md").write_text(answer)

    def run(out) -> int:
        more = ["--transcript", str(transcript), "--preregistration", str(file)]
        out = str(tmp_path / out)
        return cli.main(["run", *command, "--out", out, "--provider", "replay", *more])

    def git(*words):
        who = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *who, *words], cwd=folder, check=True, capture_output=True)

    git("init", "-q")
    assert run("a") == 2 and "not committed" in capsys.readouterr().err
    git("add", file.name)
    git("commit", "-q", "-m", "register")
    file.write_text(json.dumps({**data, "held_out_threshold": 0.1}))
    assert run("b") == 2 and "held_out_threshold" in capsys.readouterr().err
    file.write_text(json.dumps(data, indent=2) + "\n")
    code = run("c")
    assert code == 0, capsys.readouterr().err
    evidence = json.loads((tmp_path / "c/evidence.json").read_text())
    assert evidence["preregistration"]["sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
    assert evidence["blind_context_sha256"] == data["shown_to_the_model_sha256"]
    assert len(evidence["preregistration"]["commit"]) == 40
    assert evidence["baseline"]["killed"] == 0 and evidence["baseline"]["raw_kill_rate"] == 0
    attestation = json.loads((tmp_path / "c/attestation.json").read_text())
    assert attestation["agent"]["model"] == PINNED
    monkeypatch.setenv(SALT_VARIABLE, SECRET + "2")
    assert run("d") == 2 and "mutants" in capsys.readouterr().err


# ------------------------------------------------------------- Memory and time


def test_workers_follow_the_memory(monkeypatch):
    sizes = {"SC_PAGE_SIZE": 4096}
    monkeypatch.setattr(tools.os, "sysconf", lambda name: sizes[name])
    monkeypatch.setattr(tools.os, "cpu_count", lambda: 8)
    for gigabytes, jobs in ((2, 1), (8, 2), (16, 4), (64, 8)):
        sizes["SC_PHYS_PAGES"] = gigabytes * 2**30 // 4096
        assert tools.default_jobs() == jobs


def test_a_solver_that_does_not_end_is_stopped(tmp_path, monkeypatch):
    fake = tmp_path / "sby"
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setattr(tools, "GRACE", 0)
    (tmp_path / "job.sby").write_text("[options]\nmode bmc\ntimeout 1\n")
    for script, check in (
        ("exec sleep 60", lambda: tools.run_sby("job", tmp_path).status == "TIMEOUT"),
        ("echo 'engine_0: finished (returncode=-9)'", None),
    ):
        fake.write_text(f"#!/bin/sh\n{script}\n")
        fake.chmod(0o755)
        if check:
            assert check()
        else:
            with pytest.raises(MemoryError, match="fewer workers"):
                tools.run_sby("job", tmp_path)
