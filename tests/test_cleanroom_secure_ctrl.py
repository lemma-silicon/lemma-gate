"""The committed zero-contamination run on secure_reg_alert_ctrl keeps the rules that it states.

No EDA tool is needed. CI repeats the grade and the bug hunt itself.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tarfile
from pathlib import Path

import pytest

from lemma_agent import engine, prompts, sva
from lemma_gate import html_report, report
from lemma_gate.classes import CLASSES_1_0
from lemma_gate.ports import find_header

REPOSITORY = Path(__file__).parent.parent
BENCHMARK = REPOSITORY / "benchmarks" / "cleanroom_secure_ctrl"
TOP = "secure_reg_alert_ctrl"
RTL = BENCHMARK / "rtl" / f"{TOP}.sv"
WITNESS = {"id", "first_cycle", "differs_in_cycle", "inputs", "golden_outputs", "mutant_outputs"}


def read(name: str) -> dict:
    return json.loads((BENCHMARK / name).read_text())


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def words(text: str) -> set[str]:
    return set(re.findall(r"[A-Za-z_]\w*", text))


@pytest.fixture(scope="module")
def asked() -> list[str]:
    """Every prompt, in order."""
    with tarfile.open(BENCHMARK / "transcript" / "prompts.tar.gz") as archive:
        names = sorted(m.name for m in archive.getmembers())
        return [archive.extractfile(name).read().decode() for name in names]


@pytest.fixture(scope="module")
def answers() -> list[str]:
    return [p.read_text() for p in sorted((BENCHMARK / "transcript").glob("*.response.md"))]


@pytest.fixture(scope="module")
def ports() -> set[str]:
    header = (BENCHMARK / "spec" / "ports.svh").read_text()
    return set(re.findall(r"\b(\w+_n?[io])\b", header))


@pytest.fixture(scope="module")
def private() -> set[str]:
    """The names that stand in the RTL, but in nothing that every reader of a prompt may know:
    the specification, the port list, and the text that lemma-agent sends for any design."""
    code = re.sub(r"//.*|'[bdh][0-9A-Fa-f_]+", " ", RTL.read_text())
    shown = [p.read_text() for p in (BENCHMARK / "spec").iterdir()]
    shown.append(Path(prompts.__file__).read_text())
    language = "always_comb always_ff assign begin case default else end endcase endmodule "
    language += "localparam negedge posedge"
    return words(code) - words(" ".join([*shown, language]))


def feedback(prompt: str) -> dict:
    return json.loads(re.search(r"```json\n(.*?)\n```", prompt, re.DOTALL)[1])


def test_the_published_ports_are_the_header_of_the_rtl_and_nothing_else():
    header = (BENCHMARK / "spec" / "ports.svh").read_text()
    text = RTL.read_text()
    tokens, module, _, last = find_header(text, TOP)
    assert header.split("\n", 1)[1].strip() == text[tokens[module].start : tokens[last].end] + ";"


def test_the_run_is_the_one_that_was_registered():
    registered, evidence = read("PREREGISTRATION.json"), read("evidence.json")
    attestation = read("attestation.json")
    path = BENCHMARK / "PREREGISTRATION.json"
    assert evidence["preregistration"]["sha256"] == sha(path.read_bytes())
    assert registered["config_sha256"] == sha((BENCHMARK / "lemma.yaml").read_bytes())
    assert registered["salt_sha256"] == sha((BENCHMARK / "revealed_salt.txt").read_bytes().strip())
    assert registered["inputs_sha256"] == {f"rtl/{TOP}.sv": sha(RTL.read_bytes())}
    assert attestation["source"]["files_sha256"][f"rtl/{TOP}.sv"] == sha(RTL.read_bytes())
    shown = registered["shown_to_the_model_sha256"]
    assert shown["specification: SPEC.md"] == sha((BENCHMARK / "spec" / "SPEC.md").read_bytes())
    assert shown == evidence["blind_context_sha256"] and len(shown) == 2
    assert registered["base_suite"] == "EMPTY (0 assertions)"
    assert registered["threshold_basis"] == "effective" and registered["port_only_sva"] is True
    assert registered["held_out_threshold"] == registered["tuning_threshold"] == 0.85
    assert registered["witness_mode"] == "port_miter_only"
    assert registered["lemma_gate"]["source_sha256"] == evidence["lemma_gate_source_sha256"]
    assert set(registered["mutants"]["fault_classes"]) == set(CLASSES_1_0)
    found = attestation["stages"]["mutation"]
    for split in ("tuning", "held_out"):
        assert registered["mutants"][split] == found[split]["total"]
        assert registered["mutants"][f"{split}_sha256"] == found["commitments"][f"{split}_sha256"]
        assert registered["mutants"]["by_fault_class"][split] == {
            name: score["total"] for name, score in found[split]["by_fault_class"].items()
        }


def test_the_design_and_the_rules_were_committed_before_the_first_prompt():
    evidence = read("evidence.json")
    commit = evidence["preregistration"]["commit"]
    known = subprocess.run(
        ["git", "cat-file", "-e", commit], cwd=REPOSITORY, capture_output=True, check=False
    )
    if known.returncode:
        pytest.skip("this copy of the repository does not hold the history")
    folder = "benchmarks/cleanroom_secure_ctrl"
    names = [f"rtl/{TOP}.sv", "spec/SPEC.md", "spec/ports.svh", "lemma.yaml"]
    names += ["PREREGISTRATION.json", *(f"bugs/{p.name}" for p in (BENCHMARK / "bugs").iterdir())]
    for name in names:
        then = subprocess.run(
            ["git", "show", f"{commit}:{folder}/{name}"], cwd=REPOSITORY, capture_output=True
        )
        assert then.stdout == (BENCHMARK / name).read_bytes(), name
    files = subprocess.run(
        ["git", "ls-tree", "--name-only", f"{commit}:{folder}"], cwd=REPOSITORY, capture_output=True
    )
    assert b"evidence.json" not in files.stdout and b"lemma_proposal.sv" not in files.stdout


def test_one_model_wrote_everything(asked, answers):
    evidence, agent = read("evidence.json"), read("PREREGISTRATION.json")["agent"]
    assert agent["model"] == "claude-opus-5-6" and agent["effort"] == "xhigh"
    assert agent["allow_model_fallback"] is False and agent["max_rounds"] == 4
    assert {turn["model"] for turn in evidence["turns"]} == {agent["model"]}
    assert {turn["effort"] for turn in evidence["turns"]} == {agent["effort"]}
    assert read("attestation.json")["agent"]["model"] == agent["model"]
    turns = evidence["turns"]
    assert [turn["prompt_sha256"] for turn in turns] == [sha(p.encode()) for p in asked]
    assert [turn["response_sha256"] for turn in turns] == [sha(a.encode()) for a in answers]


def test_no_prompt_holds_anything_of_the_rtl(asked, answers, private):
    """No internal name, no line of code, no line number, in any prompt.

    A name that the model itself wrote in an earlier answer can come back in the feedback about
    that answer, so those names are left out. They cannot have come from the RTL.
    """
    assert len(private) > 40 and {"regwen_q", "fatal_alert_q", "AddrRegwen"} <= private
    code = [line.split("//")[0].strip() for line in RTL.read_text().splitlines()]
    body = code[code.index(");") + 1 :]
    lines = {line for line in body if len(line) > 12}
    own: set[str] = set()
    for number, prompt in enumerate(asked):
        assert not words(prompt) & private - own, number
        assert not [line for line in lines if line in prompt], number
        for word in ("mutated_line", '"line"', '"operator"', '"original"', "fault_class", ".sv:"):
            assert word not in prompt.replace("lemma_proposal.sv:", ""), number
        for name in CLASSES_1_0[1:]:
            assert name not in prompt
        own |= words(answers[number])


def test_feedback_holds_ports_only(asked, answers, ports):
    checkers = {name for a in answers for name in re.findall(rf"\bbind\s+{TOP}\s+\w+\s+(\w+)", a)}
    rounds = [feedback(p) for p in asked if '"surviving_mutants"' in p or '"unsound"' in p]
    for found in rounds:
        for witness in found.get("surviving_mutants", []):
            assert set(witness) == WITNESS
            for group in ("inputs", "golden_outputs", "mutant_outputs"):
                assert set(witness[group]) <= ports
                for values in witness[group].values():
                    assert re.fullmatch(r"[0-9a-fx]+( [0-9a-fx]+)*", values)
        for failure in found.get("unsound", []):
            assert {name.split(".")[0] for name in failure["signals"]} <= ports | checkers


def test_no_secret_and_no_person_is_in_the_transcript(asked, answers):
    salt = (BENCHMARK / "revealed_salt.txt").read_text().strip()
    held_out = read("attestation.json")["stages"]["mutation"]["held_out"]["mutants"]
    for text in (*asked, *answers):
        assert salt not in text and not any(m["id"] in text for m in held_out)
        assert "held_out" not in text and "/Users/" not in text
        assert not re.search(r"[\w.]+@[\w-]+\.[a-z]{2,}", text)
        assert not re.search(r"\bbug_0\d", text)


def test_the_sealed_suite_is_an_answer_of_the_model_without_the_rejected_parts(answers):
    evidence, suite = read("evidence.json"), (BENCHMARK / "lemma_proposal.sv").read_text()
    assert sha(suite.encode()) == evidence["suite_sha256"] == evidence["grade"]["proposal_sha256"]
    rejected: dict[int, set[str]] = {}
    for item in evidence["rejected_by_lemma_gate"]["list"]:
        rejected.setdefault(item["round"], set()).add(item["property"])
    written = [sva.extract(a) for a in answers[-len(evidence["rounds"]) :]]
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


def test_the_bug_hunt_ran_the_sealed_suite_on_the_published_designs(ports):
    hunt = read("bug_hunt.json")
    assert hunt["suite_sha256"] == read("evidence.json")["suite_sha256"]
    suite = (BENCHMARK / "lemma_proposal.sv").read_text()
    designs = sorted(p.stem for p in (BENCHMARK / "bugs").iterdir())
    assert [bug["id"] for bug in hunt["bugs"]] == designs
    for bug in hunt["bugs"]:
        assert bug["rtl_sha256"] == sha((BENCHMARK / "bugs" / f"{bug['id']}.sv").read_bytes())
        assert bug["detected"] == bool(bug["failed_assertions"])
        if not bug["detected"]:
            assert bug["trace"] is None and bug["assertion"] is None
            continue
        assert bug["assertion"] in bug["failed_assertions"]
        assert all(re.search(rf"\b{name}\s*:", suite) for name in bug["failed_assertions"])
        trace = bug["trace"]
        assert trace["differs_in_cycle"] <= bug["cycle"]
        assert set(trace["inputs"]) | set(trace["golden_outputs"]) <= ports
        for name, values in trace["mutant_outputs"].items():
            assert values != trace["golden_outputs"][name]


def test_the_html_report_shows_this_result():
    page = (BENCHMARK / "report.html").read_text()
    assert "://" not in page
    assert read("attestation.json")[report.DIGEST] in page
    assert read("attestation_x64_linux.json")[report.DIGEST] in page
    for bug in read("bug_hunt.json")["bugs"]:
        assert bug["id"] in page
    found = html_report.collect(BENCHMARK / "attestation.json")
    assert all(ok for ok, _ in html_report.clean_room(found))


def test_the_report_states_the_recorded_numbers():
    text, attestation = (BENCHMARK / "REPORT.md").read_text(), read("attestation.json")
    evidence = read("evidence.json")
    assert f"**Verdict of the gate: {attestation['verdict']}.**" in text
    assert report.cross_host_digest(attestation) in text
    assert evidence["preregistration"]["commit"] in text
    for split in ("tuning", "held_out"):
        s = attestation["stages"]["mutation"][split]
        for total in (s["total"], s["total"] - s["proven_equivalent"]):
            assert f"{s['killed']} / {total} ({s['killed'] / total:.1%})".replace("%", " %") in text
    for row in evidence["rounds"]:
        if row["tuning"]:
            assert f"{row['tuning']['killed']} / {row['tuning']['total']}" in text
    for bug in read("bug_hunt.json")["bugs"]:
        row = next(line for line in text.splitlines() if line.startswith(f"| `{bug['id']}` |"))
        assert ("| yes |" if bug["detected"] else "| no |") in row
        assert not bug["detected"] or f"| `{bug['assertion']}` | {bug['cycle']} |" in row


def test_the_prompts_are_those_of_this_release(asked):
    """Only for the release that made the run: no text was added for this design."""
    if read("evidence.json")["lemma_gate_source_sha256"] != engine.preregistration.source_sha256():
        pytest.skip("lemma-agent was changed after the run")
    assert prompts.WRITE.format(top=TOP, clock="clk_i", depth=16, given="") in asked
