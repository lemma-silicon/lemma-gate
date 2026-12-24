"""The provider cli_exec: any program that reads a prompt and writes an answer."""

import json
import os
import shutil
import stat
import sys

import pytest
from test_agent_loop import PINNED, SECRET

from lemma_agent import providers
from lemma_gate.config import Agent, ConfigError, load
from lemma_gate.salt import SALT_VARIABLE

# It answers with what it could see. {change} is run last and can change "reply".
PROGRAM = """#!{python}
import json, os, pathlib, sys
text = sys.stdin.read()
seen = {{"argv": sys.argv[1:], "cwd": os.getcwd(), "files": os.listdir("."),
        "env": dict(os.environ), "stdin": text}}
for name in {secrets!r}:
    try:
        seen[name] = pathlib.Path(name).read_text()
    except OSError as error:
        seen[name] = type(error).__name__
reply = {{"model": "{model}", "choices": [{{"message": {{"content": json.dumps(seen)}}}}]}}
{change}
print(json.dumps(reply) if "--json" in sys.argv else json.dumps(seen))
"""
JSON = {"answer": "json", "answer_field": "choices.0.message.content", "model_field": "model"}


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(providers.IsolatedCLI, "sandboxed", False)
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    monkeypatch.setenv("SOME_SETTING", "x")
    monkeypatch.setenv("LOCAL_MODEL_KEY", "k")

    def program(*words, change="", secrets=(), hidden=(), python=sys.executable, model=PINNED,
                **settings) -> providers.CliExec:  # fmt: skip
        path = tmp_path / "bin" / "model"
        path.parent.mkdir(exist_ok=True)
        path.write_text(PROGRAM.format(
            python=python, change=change, secrets=[str(s) for s in secrets], model=model
        ))  # fmt: skip
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        agent = Agent("cli_exec", PINNED, command=(str(path), *words), **settings)
        return providers.create("cli_exec", "THE RULES", PINNED, None, "high", hidden, agent)

    return program


def test_the_program_gets_the_prompt_and_nothing_else(make):
    provider = make("--model", "{model}", "--effort={effort}", "$(id); {other}")
    seen = json.loads(provider.send("the spec {model}"))
    # The words are arguments, not a shell line. The prompt is not a template.
    assert seen["argv"] == ["--model", PINNED, "--effort=high", "$(id); {other}"]
    assert seen["stdin"] == "THE RULES\nthe spec {model}"
    assert seen["files"] == [] and seen["cwd"].startswith(("/tmp/", "/private/tmp/"))
    assert not os.path.exists(seen["cwd"])
    assert set(seen["env"]) <= {*providers.IsolatedCLI.KEPT, "__CF_USER_TEXT_ENCODING", "LC_CTYPE"}
    assert SECRET not in json.dumps(seen)
    # Plain text does not say which model wrote it, and the receipt does not hide that.
    assert provider.receipt == {
        "model": PINNED, "model_confirmed": False, "effort": "high",
        "stdin_sha256": providers.sha(seen["stdin"]), "sandbox": "none",
    }  # fmt: skip
    again = json.loads(provider.send("round 1"))["stdin"]
    assert again.startswith("THE RULES\n") and "the spec {model}" in again
    assert again.rstrip().endswith("round 1\n</user>")


def test_the_rules_can_be_an_argument_and_a_key_can_be_named(make):
    provider = make("{model}", "--system", "{system}", pass_env=("LOCAL_MODEL_KEY", "NOT_SET"))
    seen = json.loads(provider.send("question"))
    assert seen["argv"][2] == "THE RULES" and seen["stdin"] == "question"
    assert seen["env"]["LOCAL_MODEL_KEY"] == "k"
    assert "SOME_SETTING" not in seen["env"] and "NOT_SET" not in seen["env"]


def test_a_json_answer_names_the_model(make):
    provider = make("--json", **JSON)
    assert json.loads(provider.send("question"))["stdin"].endswith("question")
    assert provider.receipt["model"] == PINNED and provider.receipt["model_confirmed"] is True


@pytest.mark.parametrize(
    ("change", "error", "message"),
    [
        ("reply['model'] = 'claude-haiku-5-5'", providers.ModelFallbackError, "claude-haiku-5-5"),
        ("del reply['model']", providers.ModelFallbackError, "unnamed"),
        ("reply['model'] = ['x']", providers.ModelFallbackError, "unnamed"),
        ("reply['choices'] = []", providers.ProviderError, "empty answer"),
        ("print('loading ...')", providers.ProviderError, "one JSON object"),
        ("sys.exit('bad flag')", providers.ProviderError, "ended with 1: bad flag"),
        ("sys.exit('HTTP 429: rate limit')", providers.ProviderUnavailable, "429"),
        ("sys.exit('connection refused')", providers.ProviderUnavailable, "refused"),
    ],
)
def test_it_fails_closed(make, monkeypatch, change, error, message):
    waits = []
    monkeypatch.setattr(providers.time, "sleep", waits.append)
    provider = make("--json", change=change, **JSON)
    with pytest.raises(error, match=message) as caught:
        provider.send("question")
    assert type(caught.value) is error and provider.receipt == {} and provider._turns == []
    busy = error is providers.ProviderUnavailable
    assert [w for w in waits if w >= 1] == (list(providers.WAITS) if busy else [])


def test_a_program_that_hangs_or_is_missing(make, monkeypatch):
    monkeypatch.setattr(providers, "WAITS", ())
    monkeypatch.setattr(providers, "ANSWER_TIMEOUT", 0.5)
    with pytest.raises(providers.ProviderUnavailable, match=r"no answer in 0\.5 s"):
        make("{model}", change="import time; time.sleep(30)").send("question")
    missing = Agent("cli_exec", PINNED, command=("no-such-program", "{model}"))
    with pytest.raises(providers.ProviderError, match="'no-such-program' is not on PATH"):
        providers.create("cli_exec", "", PINNED, None, agent=missing).send("question")
    with pytest.raises(providers.ProviderError, match=r"agent\.command"):
        providers.create("cli_exec", "", PINNED, None)


@pytest.mark.skipif(not shutil.which("sandbox-exec"), reason="only macOS has sandbox-exec")
def test_the_sandbox_hides_the_design(make, tmp_path, monkeypatch):
    if not os.path.exists("/usr/bin/python3"):
        pytest.skip("no other Python")
    monkeypatch.undo()  # the sandbox is on again
    design = tmp_path / "design"
    design.mkdir()
    (design / "slot.sv").write_text("module slot; endmodule")
    provider = make("{model}", secrets=[design / "slot.sv"], hidden=(design,),
                    python="/usr/bin/python3")  # fmt: skip
    seen = json.loads(provider.send("question"))
    assert seen[str(design / "slot.sv")] == "PermissionError"
    assert provider.receipt["sandbox"] == "sandbox-exec"


BASIC = {"provider": "cli_exec", "model": PINNED, "command": ["m", "--model", "{model}", "-"]}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"command": []}, r"agent\.command"),
        ({"command": ["m"]}, "must name the model"),
        ({"command": ["m", "a\nb"]}, "invalid value"),
        ({"answer": "xml"}, "text or json"),
        ({"model_field": "model"}, "needs 'agent.answer: json'"),
        ({"pass_env": [SALT_VARIABLE]}, "must not hold"),
        ({"allow_model_fallback": True}, "must be false"),
        ({"provider": "openai"}, r"'agent\.command' is for the provider cli_exec only"),
    ],
)
def test_the_settings_are_checked(project, change, message):
    assert load(project(agent=BASIC)).agent.command == tuple(BASIC["command"])
    with pytest.raises(ConfigError, match=message):
        load(project(agent={**BASIC, **change}))


def test_only_a_cli_exec_run_records_its_command(project):
    record = load(project(agent=BASIC)).agent.record()
    assert record["command"] == BASIC["command"] and record["answer"] == "text"
    assert "command" not in Agent("claude-cli", PINNED).record()
