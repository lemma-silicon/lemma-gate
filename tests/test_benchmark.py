"""The committed OpenTitan evidence agrees with itself, and the report with the evidence.

Nothing is fetched and no EDA tool is needed. CI repeats the runs themselves.
"""

from __future__ import annotations

import hashlib
import json
import tarfile
from pathlib import Path

import pytest

from lemma_gate import report, tools

BENCHMARK = Path(__file__).parent.parent / "benchmarks" / "opentitan_tlul_adapter_sram"
OSX = "Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/bin/clang++ 21.1.8)"
LINUX = "Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/bin/clang++ 21.1.8)"


def read(name: str) -> dict:
    return json.loads((BENCHMARK / name).read_text())


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_only_the_build_host_is_left_out_of_a_version_line():
    assert tools.without_build_host(OSX) == "Yosys 0.71+220 (git sha1 0717fcbab)"
    assert tools.without_build_host(OSX) == tools.without_build_host(LINUX)
    for line in ("Yosys 0.71", "Z3 version 4.15.5 - 64 bit", "Verilator 5.055 devel rev x (mod)"):
        assert tools.without_build_host(line) == line


def test_cross_host_digest_ignores_the_host_and_nothing_else():
    base = {"tools": {"yosys": OSX, "z3": "4.15"}, "verdict": "PASS"}
    same = report.cross_host_digest(base)
    host = {"container": {"platform": "linux-x64"}, "tools": {**base["tools"], "yosys": LINUX}}
    assert report.cross_host_digest({**base, **host}) == same
    newer = OSX.replace("0717fcbab", "0717fcbac")
    for change in (
        {"tools": {**base["tools"], "yosys": newer}},
        {"tools": {**base["tools"], "z3": "4.16"}},
        {"verdict": "FAIL"},
    ):
        assert report.cross_host_digest({**base, **change}) != same


@pytest.mark.parametrize("name", ["attestation.json", "baseline_attestation.json"])
def test_attestation_is_intact_and_its_inputs_are_pinned(name):
    data = read(name)
    assert report.digest(data) == data[report.DIGEST]
    pinned = read("manifest.json")["files_sha256"]
    own = {sha(p.read_bytes()) for p in BENCHMARK.rglob("*") if p.is_file()}
    # The baseline ran with one line more in lemma.yaml. replay.py --baseline adds it.
    line = "  - env/sram_env.sv\n"
    config = (BENCHMARK / "lemma.yaml").read_text()
    assert config.count(line) == 1
    own.add(sha(config.replace(line, f"{line}  - baseline.sv\n").encode()))
    for path, digest in data["source"]["files_sha256"].items():
        if path.startswith("opentitan/"):
            assert pinned[path.removeprefix("opentitan/")] == digest
        else:
            assert digest in own


def test_published_files_are_the_sealed_ones():
    attestation, evidence = read("attestation.json"), read("evidence.json")
    for name, digest in attestation["exports_sha256"].items():
        assert sha((BENCHMARK / name).read_bytes()) == digest
    assert evidence["replay"]["file_sha256"] == sha((BENCHMARK / "attestation.json").read_bytes())
    with tarfile.open(BENCHMARK / "transcript" / "prompts.tar.gz") as archive:
        for number, turn in enumerate(evidence["turns"]):
            answer = BENCHMARK / "transcript" / f"{number:02d}.response.md"
            assert sha(answer.read_bytes()) == turn["response_sha256"]
            prompt = archive.extractfile(f"{number:02d}.prompt.md").read()
            assert sha(prompt) == turn["prompt_sha256"]


def test_salt_was_in_no_prompt():
    salt = (BENCHMARK / "revealed_salt.txt").read_bytes().strip()
    with tarfile.open(BENCHMARK / "transcript" / "prompts.tar.gz") as archive:
        prompts = [archive.extractfile(member).read() for member in archive.getmembers()]
    assert len(prompts) == 5 and not any(salt in prompt for prompt in prompts)


def test_report_states_the_recorded_numbers():
    text = (BENCHMARK / "REPORT.md").read_text()
    attestation, equivalence = read("attestation.json"), read("equivalence.json")
    mutation = attestation["stages"]["mutation"]
    assert attestation["verdict"] == "FAIL" and "**Verdict of the gate: FAIL.**" in text
    assert equivalence["attestation_sha256"] == attestation[report.DIGEST]
    assert report.cross_host_digest(attestation) in text
    for split in ("tuning", "held_out"):
        killed, total = mutation[split]["killed"], mutation[split]["total"]
        assert f"{killed} / {total} ({killed / total:.1%}".replace("%", " %") in text
        verdicts = [s["verdict"] for s in equivalence["survivors"] if s["split"] == split]
        assert len(verdicts) == total - killed
        possible = total - verdicts.count("equivalent")
        assert f"{killed} / {possible} ({killed / possible:.1%}".replace("%", " %") in text
    covers = attestation["stages"]["non_vacuity"]["covers"]
    assert f"{sum(covers.values())} / {len(covers)}" in text
