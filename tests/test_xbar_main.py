"""The committed clean-room run on the OpenTitan crossbar keeps the rules that it states.

Nothing is fetched and no EDA tool is needed. CI repeats the grade itself.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import re
import sys
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from lemma_agent import engine, prompts, sva
from lemma_gate import equivalence, formal, report, scaling
from lemma_gate.interop import kit

BENCHMARK = Path(__file__).parent.parent / "benchmarks" / "opentitan_xbar_main"
if not (BENCHMARK / "attestation.json").is_file():
    pytest.skip("the run has not been made yet", allow_module_level=True)

WITNESS = {"id", "first_cycle", "differs_in_cycle", "inputs", "golden_outputs", "mutant_outputs"}
PORT = re.compile(r"(tl_\w+_[io]|(clk|rst)_(main|fixed|usb|io)_n?i)")
SPLITS = ("tuning", "held_out")


def read(name: str) -> dict:
    return json.loads((BENCHMARK / name).read_text())


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(scope="module")
def asked() -> list[str]:
    """Every prompt, in order."""
    with tarfile.open(BENCHMARK / "transcript" / "prompts.tar.gz") as archive:
        names = sorted(m.name for m in archive.getmembers())
        return [archive.extractfile(name).read().decode() for name in names]


def feedback(prompt: str) -> dict:
    return json.loads(re.search(r"```json\n(.*?)\n```", prompt, re.DOTALL)[1])


def test_the_run_is_the_one_that_was_registered():
    registered, evidence = read("PREREGISTRATION.json"), read("evidence.json")
    attestation = read("attestation.json")
    assert evidence["preregistration"]["sha256"] == sha(
        (BENCHMARK / "PREREGISTRATION.json").read_bytes()
    )
    assert registered["config_sha256"] == sha((BENCHMARK / "lemma.yaml").read_bytes())
    assert registered["salt_sha256"] == sha((BENCHMARK / "revealed_salt.txt").read_bytes().strip())
    pinned = read("manifest.json")
    assert pinned["commit"] in registered["design"]
    for name, digest in registered["inputs_sha256"].items():
        if name == "xbar_main_env.sv":
            assert digest == sha((BENCHMARK / name).read_bytes())
        else:
            assert pinned["files_sha256"][name.removeprefix("opentitan/")] == digest
        assert attestation["source"]["files_sha256"][name] == digest
    assert registered["base_suite"] == "EMPTY (0 assertions)"
    assert registered["threshold_basis"] == "effective" and registered["port_only_sva"] is True
    assert registered["held_out_threshold"] == registered["tuning_threshold"] == 0.85
    assert registered["lemma_gate"]["source_sha256"] == evidence["lemma_gate_source_sha256"]
    assert registered["shown_to_the_model_sha256"] == evidence["blind_context_sha256"]
    found = attestation["stages"]["mutation"]
    for split in SPLITS:
        assert registered["mutants"][split] == found[split]["total"]
        assert registered["mutants"][f"{split}_sha256"] == found["commitments"][f"{split}_sha256"]
    assert registered["design_scale"] == attestation["design_scale"]


def test_the_environment_has_one_assumption_and_no_assertion():
    text = re.sub(r"//.*", "", (BENCHMARK / "xbar_main_env.sv").read_text())
    assert len(re.findall(r"\bassume\b", text)) == 1
    assert not re.search(r"\b(assert|cover)\b", text)


def test_one_model_wrote_everything(asked):
    evidence, agent = read("evidence.json"), read("PREREGISTRATION.json")["agent"]
    assert agent["model"] == "claude-opus-5-6" and agent["effort"] == "xhigh"
    assert agent["allow_model_fallback"] is False and agent["max_rounds"] == 4
    assert evidence["provider"]["model"] == agent["model"]
    assert {turn["model"] for turn in evidence["turns"]} == {agent["model"]}
    assert {turn["effort"] for turn in evidence["turns"]} == {agent["effort"]}
    assert [turn["prompt_sha256"] for turn in evidence["turns"]] == [
        sha(prompt.encode()) for prompt in asked
    ]
    for number, turn in enumerate(evidence["turns"]):
        answer = BENCHMARK / "transcript" / f"{number:02d}.response.md"
        assert sha(answer.read_bytes()) == turn["response_sha256"]


def test_feedback_holds_ports_and_nothing_from_the_rtl(asked):
    """Every signal in a prompt is a port, or inside the model's checker or the assumption."""
    checkers = set()
    for path in (BENCHMARK / "transcript").glob("*.response.md"):
        checkers |= set(re.findall(r"\bbind\s+xbar_main\s+(?:\w+\s+)?(\w+)\s*\(", path.read_text()))
    # The instance of the assumption. The model got the text of that file in its first prompt.
    assert (BENCHMARK / "xbar_main_env.sv").read_text().strip() in asked[0]
    checkers.add("u_xbar_main_env")
    rounds = [feedback(p) for p in asked if '"surviving_mutants"' in p or '"unsound"' in p]
    assert rounds
    for found in rounds:
        for witness in found.get("surviving_mutants", []):
            assert set(witness) == WITNESS
            for group in ("inputs", "golden_outputs", "mutant_outputs"):
                for name, values in witness[group].items():
                    assert PORT.fullmatch(re.split(r"[.\[]", name)[0])
                    assert re.fullmatch(r"=?[0-9a-fx]+( [0-9a-fx]+)*", values)
        for failure in found.get("unsound", []):
            for name in failure["signals"]:
                first = re.split(r"[.\[]", name)[0]
                assert PORT.fullmatch(first) or first in checkers
    for prompt in asked[1:]:
        for word in ("mutated_line", '"line"', '"operator"', "always_ff", "u_s1n_", "u_sm1_"):
            assert word not in prompt
        assert not re.search(r"\b(xbar_main|tlul_\w+|prim_\w+)\.sv\b", prompt)


def test_the_first_prompt_holds_the_registered_texts_and_no_other(asked):
    shown = re.split(r"^===== (.+) =====$", asked[0], flags=re.MULTILINE)[1:]
    names = shown[::2]
    assert names == list(read("PREREGISTRATION.json")["shown_to_the_model_sha256"])
    assert sum(name.startswith("specification: ") for name in names) == 4
    packages = [n.split(": ")[1] for n in names if n.startswith("interface package: ")]
    assert packages == ["tlul_pkg.sv", "tl_main_pkg.sv", "top_pkg.sv", "prim_mubi_pkg.sv"]
    assert names[-2:] == ["port list of xbar_main", "given environment: xbar_main_env.sv"]
    for word in ("always_ff", "always_comb", "u_s1n_", "u_sm1_", "tl_s1n_", "tl_sm1_"):
        assert word not in asked[0]


def test_no_secret_and_no_person_is_in_the_transcript(asked):
    salt = (BENCHMARK / "revealed_salt.txt").read_text().strip()
    held_out = read("attestation.json")["stages"]["mutation"]["held_out"]["mutants"]
    answers = [p.read_text() for p in (BENCHMARK / "transcript").glob("*.response.md")]
    for text in (*asked, *answers):
        assert salt not in text and not any(m["id"] in text for m in held_out)
        assert "held_out" not in text and "/Users/" not in text
        assert not re.search(r"[\w.]+@[\w-]+\.[a-z]{2,}", text)


def test_the_sealed_suite_is_an_answer_of_the_model_without_the_rejected_parts():
    evidence, suite = read("evidence.json"), (BENCHMARK / "lemma_proposal.sv").read_text()
    assert sha(suite.encode()) == evidence["suite_sha256"] == evidence["grade"]["proposal_sha256"]
    rejected: dict[int, set[str]] = {}
    for item in evidence["rejected_by_lemma_gate"]["list"]:
        rejected.setdefault(item["round"], set()).add(item["property"])
    answers = sorted((BENCHMARK / "transcript").glob("*.response.md"))
    written = [sva.extract(p.read_text()) for p in answers[-len(evidence["rounds"]) :]]
    assert any(
        sva.remove(text, rejected.get(number, set())) == suite
        for number, text in enumerate(written, 1)
    )


def test_the_intervals_and_the_sample_follow_from_the_counts():
    found = read("attestation.json")["stages"]["mutation"]
    assert found["sampling"]["sampled_size"] == sum(found[s]["total"] for s in SPLITS)
    assert found["sampling"]["population_size"] >= found["sampling"]["sampled_size"]
    for split in SPLITS:
        score = found[split]
        for name, total in (
            ("raw", score["total"]),
            ("effective", score["total"] - score["proven_equivalent"]),
        ):
            low, high = scaling.wilson(score["killed"], total)
            interval = score["confidence_intervals"][name]
            assert interval["wilson_ci_95_low"] == pytest.approx(low, abs=1e-6)
            assert interval["wilson_ci_95_high"] == pytest.approx(high, abs=1e-6)


def test_the_attestation_and_the_exports_are_intact():
    attestation, evidence = read("attestation.json"), read("evidence.json")
    assert report.digest(attestation) == attestation[report.DIGEST]
    assert evidence["replay"]["identical"]
    for name, digest in attestation["exports_sha256"].items():
        assert sha((BENCHMARK / name).read_bytes()) == digest
    linux = BENCHMARK / "attestation_x64_linux.json"
    if linux.is_file():
        other = json.loads(linux.read_text())
        assert report.digest(other) == other[report.DIGEST]
        assert other["container"]["platform"] == "linux-x64"
        assert report.cross_host_digest(other) == report.cross_host_digest(attestation)


def test_the_html_report_shows_this_result():
    page = (BENCHMARK / "report.html").read_text()
    assert "://" not in page and 'id="scale"' in page
    names = ["attestation.json"]
    names += ["attestation_x64_linux.json"] * (BENCHMARK / "attestation_x64_linux.json").is_file()
    for name in names:
        assert read(name)[report.DIGEST] in page


def test_the_report_states_the_recorded_numbers():
    text, attestation = (BENCHMARK / "REPORT.md").read_text(), read("attestation.json")
    evidence, cost = read("evidence.json"), read("attestation.json")[report.TELEMETRY]
    assert f"**Verdict of the gate: {attestation['verdict']}.**" in text
    assert report.cross_host_digest(attestation) in text
    assert evidence["preregistration"]["commit"] in text
    for split in SPLITS:
        s = attestation["stages"]["mutation"][split]
        for name, total in (
            ("raw", s["total"]),
            ("effective", s["total"] - s["proven_equivalent"]),
        ):
            assert f"{s['killed']} / {total} ({s['killed'] / total:.1%})".replace("%", " %") in text
            interval = s["confidence_intervals"][name]
            low, high = interval["wilson_ci_95_low"], interval["wilson_ci_95_high"]
            assert f"{low:.1%} to {high:.1%}".replace("%", " %") in text
    for key in ("module_count", "yosys_cell_count", "dff_count"):
        assert f"{attestation['design_scale'][key]:,}" in text
    assert f"{cost['peak_rss_mb']:,.0f} MB" in text
    assert evidence["baseline"]["killed"] == 0
    for row in evidence["rounds"]:
        if row["tuning"]:
            assert f"{row['tuning']['killed']} / {row['tuning']['total']}" in text


def test_a_slower_machine_gets_more_time_and_nothing_else(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(BENCHMARK))
    for name in ("fetch", "replay"):  # the other benchmarks have files with these names too
        monkeypatch.delitem(sys.modules, name, raising=False)
    replay = importlib.import_module("replay")
    seen = []

    def run_sby(job, cwd):
        seen.append((cwd / f"{job}.sby").read_text())
        return SimpleNamespace(status="PASS")

    monkeypatch.setattr(formal, "run_sby", run_sby)
    monkeypatch.setattr(equivalence, "run_sby", run_sby)
    replay.watch_jobs(3, progress=True)
    job = "[options]\nmode bmc\ndepth 10\ntimeout {}\n[engines]\nsmtbmc bitwuzla\n"
    for module, name in ((formal, "a"), (equivalence, "b")):
        (tmp_path / f"{name}.sby").write_text(job.format(150))
        assert module.run_sby(name, tmp_path).status == "PASS"
    assert seen == [job.format(450)] * 2
    assert "job       a: PASS, 0 of 450 s" in capsys.readouterr().out
    for name in ("fetch", "replay"):
        monkeypatch.delitem(sys.modules, name, raising=False)


def test_the_committed_exports_are_those_of_the_attestation():
    folder, attestation = BENCHMARK / "dist", read("attestation.json")
    assert folder.is_dir()
    for name in ("lemma-gate.sarif", "junit.xml", "ucis_bridge.xml", "ucis_bridge.json"):
        assert (folder / name).is_file()
    results = json.loads((folder / "lemma-gate.sarif").read_text())["runs"][0]["results"]
    found = attestation["stages"]["mutation"]
    gaps = sum(found[s]["survived_real"] for s in SPLITS)
    assert sum(r["ruleId"].startswith("LG-GAP-") for r in results) >= gaps
    assert kit.LABEL in (folder / "commercial_kit" / "README_VERIFY_60S.md").read_text()


def test_the_prompts_are_those_of_this_release(asked):
    """Only for the release that made the run: no text was added for this design."""
    if read("evidence.json")["lemma_gate_source_sha256"] != engine.preregistration.source_sha256():
        pytest.skip("lemma-agent was changed after the run")
    given = prompts.WRITE_GIVEN
    assert prompts.WRITE.format(top="xbar_main", clock="clk_main_i", depth=10, given=given) in asked
