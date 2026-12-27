"""lemma-agent with recorded answers: no network and no model."""

import dataclasses
import hashlib
import http.client
import io
import json
import threading
import time
import urllib.error
from types import SimpleNamespace

import pytest
from conftest import AT, GOOD, RTL, checker, lasting

from lemma_agent import cli, context, engine, plan, prompts, providers, sva
from lemma_gate.agent_api import AgentSession
from lemma_gate.config import load
from lemma_gate.salt import SALT_VARIABLE, SaltError

SECRET = "0123456789abcdef-secret"
PINNED = "claude-opus-5-6"
SPEC = "# Slot\nA one-entry buffer. in_ready is high exactly when the slot is empty.\n"
BASE = f"c_base: cover property ({AT} out_valid);"
PLAN = {
    "obligations": [
        {"id": f"R{i}", "category": category, "requirement": "r", "source": "Slot",
         "properties": names}
        for i, (category, names) in enumerate({
            "reset": ["a_reset"],
            "handshake": ["a_ready", "a_hold", "a_done"],
            "error_integrity": ["a_load"],
            "liveness_cover": ["c_full", "c_never_written"],
        }.items())
    ]
}  # fmt: skip
WRONG = f"""
  a_false: assert property ({AT} in_valid |=> !out_valid);
  a_dead: assert property ({AT} out_valid && in_ready |-> 1'b0);
  c_dead: cover property ({AT} out_valid && in_ready);
"""


def block(text: str, language: str = "systemverilog") -> str:
    return f"Here it is.\n```{language}\n{text}\n```\n"


def record(directory, *answers: str):
    directory.mkdir()
    for i, answer in enumerate(answers):
        (directory / f"{i:02d}.response.md").write_text(answer)
    return directory


@pytest.fixture
def spec(tmp_path):
    path = tmp_path / "spec.md"
    path.write_text(SPEC)
    return path


# ------------------------------------------------------------------------- Parts


def test_plan_is_checked():
    assert plan.parse(block(json.dumps(PLAN), "json")) == PLAN
    traced = plan.trace(PLAN, {"a_reset", "a_ready", "a_load", "a_new"})
    assert traced["open"] == ["R3"] and traced["unplanned_properties"] == ["a_new"]
    for change, message in (
        ({"category": "magic"}, "unknown category"),
        ({"properties": ["ready"]}, "are named"),
        ({"requirement": ""}, "empty"),
        ({"id": "R1"}, "twice"),
    ):
        bad = {"obligations": [{**PLAN["obligations"][0], **change}, *PLAN["obligations"][1:]]}
        with pytest.raises(plan.PlanError, match=message):
            plan.parse(json.dumps(bad))
    with pytest.raises(plan.PlanError, match="no obligation for: reset"):
        plan.parse(json.dumps({"obligations": PLAN["obligations"][1:]}))
    with pytest.raises(plan.PlanError, match="not JSON"):
        plan.parse("no plan")


def test_properties_are_removed_by_label():
    text = checker(GOOD + WRONG)
    assert {"a_hold", "c_full", "c_dead"} <= sva.labels(text)
    less = sva.remove(text, {"a_false", "c_dead"})
    assert sva.labels(text) - sva.labels(less) == {"a_false", "c_dead"}
    assert less.count("\n") == text.count("\n")
    assert sva.extract("no code") == "" and sva.extract(block("module k;")) == "module k;\n"


def test_each_file_that_is_shown_has_its_own_name(project, tmp_path):
    config = load(project(BASE, port_only_sva=True))
    files = []
    for name in ("timer/README.md", "bus/README.md", "bus/doc/registers.md"):
        files.append(tmp_path / name)
        files[-1].parent.mkdir(parents=True, exist_ok=True)
        files[-1].write_text(f"The text of {name}.")
    shown = context.build(config, files, []).sources
    names = ["timer/README.md", "bus/README.md", "registers.md"]
    assert [n for n in shown if n.startswith("spec")] == [f"specification: {n}" for n in names]
    assert context.short_names([files[0], files[0].parent / "../timer/README.md"])  # the same file


def test_context_is_blind_to_the_body(project, spec, tmp_path):
    config = load(project(BASE))
    shown = context.build(config, [spec], [])
    assert "output logic [3:0] out_data" in shown.text and SPEC.strip() in shown.text
    assert "always_ff" not in shown.text and "assign" not in shown.text
    spec.write_text(SPEC + "\nelse if (in_valid && in_ready) out_valid <= 1'b1;\n")
    with pytest.raises(context.BlindnessError, match="RTL body"):
        context.build(config, [spec], [])
    spec.write_text(SPEC + "\nlogic [LongWidth-1:0] a_declaration;\n")
    config.rtl[0].write_text(
        RTL.replace("  assign", "logic [LongWidth-1:0] a_declaration;\nassign")
    )
    assert "a_declaration" in context.build(config, [spec], []).text  # says nothing about logic
    with pytest.raises(context.BlindnessError, match="not a package"):
        context.build(config, [], [config.rtl[0]])


def test_rejections_have_a_kind():
    for problem, kind in {
        "p.sv:3: use of undeclared identifier 'h' (seen from the ports only)": "not_port_only",
        "p.sv:3: 'a' uses '##', which the open-source engine cannot check": "unsupported_sva",
        "p.sv:3: 'assume' is not allowed in a proposal": "forbidden",
        "p.sv:3: $anyconst exists only in Yosys; use": "not_portable",
        "p.sv:3: syntax error, unexpected ')'": "does_not_compile",
    }.items():
        assert engine.classify(problem) == kind


# --------------------------------------------------------------------- Providers


def test_anthropic_keeps_whole_answers_and_refuses_partial_ones():
    calls = []

    class Stream:
        def __init__(self, **request):
            calls.append({**request, "messages": list(request["messages"])})

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def get_final_message(self):
            content = [SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text="hi")]
            reason = "end_turn" if len(calls) < 3 else "max_tokens"
            return SimpleNamespace(content=content, stop_reason=reason, model=PINNED)

    client = SimpleNamespace(messages=SimpleNamespace(stream=Stream))
    provider = providers.Anthropic("system", client=client)
    assert provider.send("one") == "hi" and provider.send("two") == "hi"
    assert [m["role"] for m in calls[1]["messages"]] == ["user", "assistant", "user"]
    assert [b.type for b in calls[1]["messages"][1]["content"]] == ["thinking", "text"]
    assert "fallbacks" not in calls[0] and calls[0]["model"] == PINNED
    with pytest.raises(providers.ProviderError, match="max_tokens"):
        provider.send("three")


def test_openai_compatible_request_and_errors(monkeypatch):
    sent = []
    choice = {"message": {"content": "ok"}, "finish_reason": "stop"}
    reply = {"model": "local", "choices": [choice]}

    def urlopen(request, timeout):
        sent.append((request.full_url, request.headers, json.loads(request.data)))
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(providers.urllib.request, "urlopen", urlopen)
    provider = providers.OpenAICompatible("rules", "local", "http://localhost:8000/v1/", "key")
    assert provider.send("one") == "ok" and provider.send("two") == "ok"
    url, headers, body = sent[1]
    assert url == "http://localhost:8000/v1/chat/completions"
    assert headers["Authorization"] == "Bearer key"
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "user"]
    reply["choices"][0]["finish_reason"] = "length"
    with pytest.raises(providers.ProviderError, match="length"):
        provider.send("three")

    codes, waits = [], []

    def refuse(request, timeout):
        if not codes:
            return urlopen(request, timeout)
        code = codes.pop(0)
        if code == "lost":
            raise http.client.RemoteDisconnected("no response")
        raise urllib.error.HTTPError(request.full_url, code, "no", {}, None)

    monkeypatch.setattr(providers.urllib.request, "urlopen", refuse)
    monkeypatch.setattr(providers.time, "sleep", waits.append)
    reply["choices"][0]["finish_reason"] = "stop"
    codes += [503, 429]
    assert provider.send("four") == "ok" and waits == list(providers.WAITS[:2])
    codes += [429] * (len(providers.WAITS) + 1)
    with pytest.raises(providers.ProviderError, match="429"):
        provider.send("five")
    codes += [401]
    with pytest.raises(providers.ProviderError, match="401"):
        provider.send("six")
    assert not codes and len(waits) == 2 + len(providers.WAITS)
    codes += ["lost"]
    assert provider.send("seven") == "ok" and waits[-1] == providers.WAITS[0]
    codes += ["lost"] * (len(providers.WAITS) + 1)
    with pytest.raises(providers.ProviderError, match="no response"):
        provider.send("eight")
    with pytest.raises(providers.ProviderError, match="LEMMA_AGENT_MODEL"):
        providers.OpenAICompatible("rules", "", "http://localhost")


def test_mailbox_waits_for_the_answer(tmp_path):
    box = providers.Mailbox(tmp_path / "box", timeout=5, poll=0.01)

    def answer():
        while not (tmp_path / "box/00.prompt.md").is_file():
            time.sleep(0.01)
        (tmp_path / "box/tmp").write_text("answer")
        (tmp_path / "box/tmp").rename(tmp_path / "box/00.response.md")

    thread = threading.Thread(target=answer)
    thread.start()
    assert box.send("question") == "answer"
    thread.join()
    box = providers.Mailbox(tmp_path / "empty", timeout=0.02, poll=0.01)
    with pytest.raises(providers.ProviderError, match="within"):
        box.send("question")


# ---------------------------------------------------------------------- The loop


def agent(config, spec, transcript, out, *more) -> int:
    """Without the scratchpad, which has a file of its own: test_scratchpad.py."""
    more = more if "--candidates" in more else (*more, "--candidates", "0")
    return cli.main([
        "run", "--config", str(config), "--spec", str(spec), "--provider", "replay",
        "--transcript", str(transcript), "--out", str(out), "--jobs", "2", *more,
    ])  # fmt: skip


@pytest.mark.eda
def test_loop_catches_wrong_answers_and_seals_once(project, spec, tmp_path, monkeypatch):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    design = RTL.replace(
        "  assign in_ready", "  logic h;\n  assign h = in_valid;\n  assign in_ready"
    )
    leak = checker(GOOD, "proposal").replace(".in_valid(in_valid)", ".in_valid(h)")
    weak = f"a_ready: assert property ({AT} in_ready == !out_valid);"
    good = checker(GOOD.replace("c_full", "c_again"), "proposal")
    answers = [
        block(json.dumps(PLAN), "json"),
        block(leak),
        block(checker(weak + WRONG, "proposal")),
        block(good),
    ]
    config = project(BASE, design, port_only_sva=True, lint={"waive": ["UNUSEDSIGNAL"]})
    seals = []
    original = AgentSession.seal_held_out_grade
    monkeypatch.setattr(
        AgentSession, "seal_held_out_grade", lambda self: seals.append(1) or original(self)
    )
    out = tmp_path / "out"
    assert agent(config, spec, record(tmp_path / "t", *answers), out, "--rounds", "3") == 0

    evidence = json.loads((out / "evidence.json").read_text())
    assert seals == [1]
    counts = evidence["rejected_by_lemma_gate"]["counts"]
    assert counts == {"not_port_only": 1, "unsound": 1, "vacuous": 2}
    named = {r["property"]: r["kind"] for r in evidence["rejected_by_lemma_gate"]["list"]}
    assert (named["a_false"], named["a_dead"], named["c_dead"]) == ("unsound", "vacuous", "vacuous")
    assert evidence["rounds"][0]["tuning"] is None
    assert evidence["rounds"][1]["tuning"]["killed"] < evidence["rounds"][2]["tuning"]["killed"]
    assert evidence["grade"]["verdict"] == "PASS" and evidence["replay"]["identical"]
    digest = hashlib.sha256(lasting(out / "attestation.json").encode()).hexdigest()
    assert evidence["replay"]["file_sha256"] == digest
    assert evidence["plan_trace"]["open"] == ["R3"]  # both of its covers have other names
    assert json.loads((out / "verif_plan.json").read_text()) == PLAN

    # The prompts hold tuning survivors, and neither the salt nor a held-out mutant.
    prompts = "".join(p.read_text() for p in (out / "transcript").glob("*.prompt.md"))
    held_out = json.loads((out / "attestation.json").read_text())["stages"]["mutation"]["held_out"]
    assert "surviving_mutants" in prompts
    assert not any(m["id"] in prompts for m in held_out["mutants"])
    assert "held_out" not in prompts
    assert not any(SECRET in p.read_text() for p in out.rglob("*") if p.is_file())

    # The published bundle is enough to get the same record again.
    again = tmp_path / "again"
    assert cli.main(["replay", "--bundle", str(out / "bundle"), "--out", str(again)]) == 0
    assert lasting(again / "attestation.json") == lasting(out / "attestation.json")


@pytest.mark.eda
def test_nothing_is_sealed_without_a_sound_suite(project, spec, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    answers = [block(json.dumps(PLAN), "json"), "I cannot do this."]
    config = project(BASE, port_only_sva=True)
    out = tmp_path / "out"
    transcript = record(tmp_path / "t", *answers)
    assert agent(config, spec, transcript, out, "--rounds", "1") == 2
    assert "nothing was sealed" in capsys.readouterr().err
    assert not (out / "attestation.json").exists()


def test_unsafe_settings_do_not_start(project, spec, tmp_path, monkeypatch, capsys):
    transcript = record(tmp_path / "t")
    monkeypatch.delenv(SALT_VARIABLE, raising=False)
    config = project(BASE, port_only_sva=True)
    assert agent(config, spec, transcript, tmp_path / "a") == 2
    assert "random secret" in capsys.readouterr().err
    monkeypatch.setenv(SALT_VARIABLE, SECRET)
    assert agent(project(BASE), spec, transcript, tmp_path / "b") == 2
    assert "port_only_sva" in capsys.readouterr().err
    config = project(BASE, port_only_sva=True)
    assert agent(config, spec, transcript, tmp_path / "c", "--rounds", "5") == 2
    assert "from 1 to 4" in capsys.readouterr().err

    spec.write_text(f"The salt is {SECRET}.")
    assert agent(config, spec, transcript, tmp_path / "d") == 2
    assert "refusing" in capsys.readouterr().err
    assert issubclass(SaltError, RuntimeError)


# ------------------------------------------------------------ Feedback of a large design


def large_feedback(count: int) -> dict:
    witness = {
        "first_cycle": 0, "differs_in_cycle": 2,
        "inputs": {"rst_n": "0 1 1", "a_valid": "0 0 1", "a_addr": "00 00 00", "tied": "7f 7f 7f"},
        "golden_outputs": {"d_valid": "0 0 0", "d_data": "00 00 5a", "quiet": "0 0 0"},
        "mutant_outputs": {"d_valid": "0 0 1"},
    }  # fmt: skip
    failure = {"assertion": "a_x", "location": "", "step": 1, "first_cycle": 0,
               "signals": {"rst_n": ["0", "1"], "zero": ["0", "0"], "one": ["1", "1"]}}  # fmt: skip
    return {
        "unsound": [failure], "vacuous": [], "mutants_without_witness": 1,
        "surviving_mutants": [{"id": f"m{k}", **witness} for k in range(count)],
    }  # fmt: skip


def test_short_feedback_leaves_out_only_what_the_prompt_says():
    found = engine.for_prompt(large_feedback(2), 10_000)
    assert found["unsound"][0]["signals"] == {"rst_n": "0 1", "one": "=1"}
    witness = found["surviving_mutants"][0]
    assert witness["inputs"] == {"rst_n": "0 1 1", "a_valid": "0 0 1", "tied": "=7f"}
    # The golden value of an output that differs is always there, also if it is 0.
    assert witness["golden_outputs"] == {"d_valid": "=0", "d_data": "00 00 5a"}
    assert witness["mutant_outputs"] == {"d_valid": "0 0 1"}
    assert found["mutants_without_witness"] == 1 and "vacuous" not in found


def test_feedback_that_is_too_long_is_counted():
    whole = engine.for_prompt(large_feedback(9), 100_000)
    size = len(json.dumps(whole["surviving_mutants"][0]))
    found = engine.for_prompt(large_feedback(9), 3 * size)
    assert [w["id"] for w in found["surviving_mutants"]] == ["m0", "m1", "m2"]
    assert found["mutants_without_witness"] == 1 + 6
    assert "unsound_without_trace" not in found
    tiny = engine.for_prompt(large_feedback(1), 1)
    assert tiny["unsound_without_trace"] == ["a_x"] and "surviving_mutants" not in tiny


def test_the_feedback_of_other_designs_is_as_it_was():
    found = engine.for_prompt(large_feedback(1))
    assert found["surviving_mutants"][0]["inputs"]["a_addr"] == "00 00 00"
    assert found["unsound"][0]["signals"]["zero"] == "0 0"
    text = prompts.REVISE.format(round=1, rounds=4, feedback="{}", large="")
    assert "An empty list is left out. Decide from" in text


def test_the_html_report_reads_short_traces(tmp_path):
    from lemma_gate import html_report

    shown = engine.for_prompt(large_feedback(1), 10_000)["surviving_mutants"][0]
    trace = html_report._trace(shown, "g", "t", "n", "m0", "mutant")
    assert trace.inputs["tied"] == ["7f"] * 3 and trace.golden["d_valid"] == ["0"] * 3
    assert trace.differing() == [2]


def test_a_file_with_assumptions_only_is_no_base_suite(project):
    env = "module e(input logic clk, r); m_r: assume property (@(posedge clk) r); endmodule\n"
    path = project(files={"env.sv": env})
    config = load(path)
    given = dataclasses.replace(config, sva=(path.parent / "env.sv",))
    assert context.base_suite(given) == {} and context.base_suite(config) == {"slot_sva.sv": 6}
    assert prompts.PLAN_ENVIRONMENT in engine._given(given)
    assert engine._given(config) == prompts.PLAN_GIVEN
