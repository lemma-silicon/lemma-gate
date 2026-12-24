"""The committed clean-room run on OpenTitan rv_timer keeps the rules that it states.

Nothing is fetched and no EDA tool is needed. CI repeats the grade itself.
"""

from __future__ import annotations

import hashlib
import json
import re
import tarfile
from pathlib import Path

import pytest

from lemma_agent import engine, prompts, sva
from lemma_gate import report

BENCHMARK = Path(__file__).parent.parent / "benchmarks" / "opentitan_rv_timer"
WITNESS = {"id", "first_cycle", "differs_in_cycle", "inputs", "golden_outputs", "mutant_outputs"}
PORTS = {
    "clk_i", "rst_ni", "tl_i", "tl_o", "alert_rx_i", "alert_tx_o", "racl_policies_i",
    "racl_error_o", "intr_timer_expired_hart0_timer0_o",
}  # fmt: skip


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
        assert pinned["files_sha256"][name.removeprefix("opentitan/")] == digest
        assert attestation["source"]["files_sha256"][name] == digest
    assert registered["base_suite"] == "EMPTY (0 assertions)"
    assert registered["threshold_basis"] == "effective" and registered["port_only_sva"] is True
    assert registered["held_out_threshold"] == registered["tuning_threshold"] == 0.85
    assert registered["lemma_gate"]["source_sha256"] == evidence["lemma_gate_source_sha256"]
    assert registered["shown_to_the_model_sha256"] == evidence["blind_context_sha256"]
    found = attestation["stages"]["mutation"]
    for split in ("tuning", "held_out"):
        assert registered["mutants"][split] == found[split]["total"]
        assert registered["mutants"][f"{split}_sha256"] == found["commitments"][f"{split}_sha256"]


def test_one_model_wrote_everything(asked):
    evidence, agent = read("evidence.json"), read("PREREGISTRATION.json")["agent"]
    assert agent["allow_model_fallback"] is False and agent["max_rounds"] == 4
    assert evidence["provider"]["model"] == agent["model"]
    assert {turn["model"] for turn in evidence["turns"]} == {agent["model"]}
    assert {turn["effort"] for turn in evidence["turns"]} == {agent["effort"]}
    assert read("attestation.json")["agent"]["model"] == agent["model"]
    assert [turn["prompt_sha256"] for turn in evidence["turns"]] == [
        sha(prompt.encode()) for prompt in asked
    ]
    for number, turn in enumerate(evidence["turns"]):
        answer = BENCHMARK / "transcript" / f"{number:02d}.response.md"
        assert sha(answer.read_bytes()) == turn["response_sha256"]


def test_feedback_holds_ports_and_nothing_from_the_rtl(asked):
    """Every signal in every prompt is a port, or inside the checker that the model wrote."""
    checkers = set()
    for path in (BENCHMARK / "transcript").glob("*.response.md"):
        checkers |= set(re.findall(r"\bbind\s+rv_timer\s+\w+\s+(\w+)", path.read_text()))
    rounds = [feedback(p) for p in asked if '"surviving_mutants"' in p or '"unsound"' in p]
    assert rounds
    for found in rounds:
        for witness in found.get("surviving_mutants", []):
            assert set(witness) == WITNESS
            for group in ("inputs", "golden_outputs", "mutant_outputs"):
                for name, values in witness[group].items():
                    assert re.split(r"[.\[]", name)[0] in PORTS
                    assert re.fullmatch(r"[0-9a-fx]+( [0-9a-fx]+)*", values)
        for failure in found.get("unsound", []):
            assert {re.split(r"[.\[]", name)[0] for name in failure["signals"]} <= PORTS | checkers
    for prompt in asked[1:]:
        for word in ("mutated_line", '"line"', '"operator"', "always_ff", "timer_core", "u_reg"):
            assert word not in prompt
        assert not re.search(r"\brv_timer\w*\.sv\b", prompt)


def test_the_first_prompt_holds_the_registered_texts_and_no_other(asked):
    shown = re.split(r"^===== (.+) =====$", asked[0], flags=re.MULTILINE)[1:]
    names = shown[::2]
    assert names == list(read("PREREGISTRATION.json")["shown_to_the_model_sha256"])
    assert sum(name.startswith("specification: ") for name in names) == 7
    packages = [n.split(": ")[1] for n in names if n.startswith("interface package: ")]
    assert packages == [
        "tlul_pkg.sv", "top_pkg.sv", "prim_mubi_pkg.sv", "prim_alert_pkg.sv", "top_racl_pkg.sv"
    ]  # fmt: skip
    assert names[-1] == "port list of rv_timer"
    for word in ("always_ff", "always_comb", "reg2hw", "hw2reg"):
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


def test_the_attestation_and_the_exports_are_intact():
    attestation, evidence = read("attestation.json"), read("evidence.json")
    assert report.digest(attestation) == attestation[report.DIGEST]
    assert evidence["replay"]["identical"]
    assert evidence["replay"]["file_sha256"] == sha((BENCHMARK / "attestation.json").read_bytes())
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
    assert "://" not in page
    for name in ("attestation.json", "attestation_x64_linux.json"):
        assert read(name)[report.DIGEST] in page


def test_the_report_states_the_recorded_numbers():
    text, attestation = (BENCHMARK / "REPORT.md").read_text(), read("attestation.json")
    evidence = read("evidence.json")
    assert f"**Verdict of the gate: {attestation['verdict']}.**" in text
    assert report.cross_host_digest(attestation) in text
    assert evidence["preregistration"]["commit"] in text
    for split in ("tuning", "held_out"):
        s = attestation["stages"]["mutation"][split]
        assert (
            s["killed"] + s["proven_equivalent"] + s["survived_real"] + s["equiv_undecided"]
            == s["total"]
        )
        for total in (s["total"], s["total"] - s["proven_equivalent"]):
            assert f"{s['killed']} / {total} ({s['killed'] / total:.1%})".replace("%", " %") in text
    assert evidence["baseline"]["killed"] == 0
    for row in evidence["rounds"]:
        if row["tuning"]:
            assert f"{row['tuning']['killed']} / {row['tuning']['total']}" in text


def test_the_prompts_are_those_of_this_release(asked):
    """Only for the release that made the run: no text was added for this design."""
    if read("evidence.json")["lemma_gate_source_sha256"] != engine.preregistration.source_sha256():
        pytest.skip("lemma-agent was changed after the run")
    assert prompts.WRITE.format(top="rv_timer", clock="clk_i", depth=12, given="") in asked
