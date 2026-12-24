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
    def stages(outcome, killer):
        mutant = {"id": "m1", "outcome": outcome, "killed_by": [killer]}
        return {"mutation": {"tuning": {"mutants": [mutant]}}}

    base = {
        "tools": {"yosys": OSX, "z3": "4.15"},
        "verdict": "PASS",
        "stages": stages("killed", "a_one"),
    }
    same = report.cross_host_digest(base)
    host = {"container": {"platform": "linux-x64"}, "tools": {**base["tools"], "yosys": LINUX}}
    assert report.cross_host_digest({**base, **host}) == same
    assert report.cross_host_digest({**base, "stages": stages("killed", "a_two")}) == same
    assert base["stages"] == stages("killed", "a_one")  # the input is not changed
    newer = OSX.replace("0717fcbab", "0717fcbac")
    for change in (
        {"tools": {**base["tools"], "yosys": newer}},
        {"tools": {**base["tools"], "z3": "4.16"}},
        {"verdict": "FAIL"},
        {"stages": stages("survived", "a_one")},
    ):
        assert report.cross_host_digest({**base, **change}) != same


@pytest.mark.parametrize("name", ["attestation.json", "baseline_attestation.json"])
def test_attestation_is_intact_and_its_inputs_are_pinned(name):
    data = read(name)
    assert report.digest(data) == data[report.DIGEST]
    pinned = read("manifest.json")["files_sha256"]
    own = {sha(p.read_bytes()) for p in BENCHMARK.rglob("*") if p.is_file()}
    # The baseline names another checker in lemma.yaml. replay.py --baseline does the same.
    line = "  - base_suite.sv "
    config = (BENCHMARK / "lemma.yaml").read_text()
    assert config.count(line) == 1
    own.add(sha(config.replace(line, "  - baseline.sv ").encode()))
    for path, digest in data["source"]["files_sha256"].items():
        if path.startswith("opentitan/"):
            assert pinned[path.removeprefix("opentitan/")] == digest
        else:
            assert digest in own


def test_x64_linux_attestation_holds_the_sealed_result():
    sealed, linux = read("attestation.json"), read("attestation_x64_linux.json")
    assert report.digest(linux) == linux[report.DIGEST]
    assert report.cross_host_digest(linux) == report.cross_host_digest(sealed)
    assert linux["container"]["platform"] == "linux-x64"
    base = linux["container"]["base_image"]
    dockerfile = (BENCHMARK.parent.parent / "Dockerfile").read_text()
    assert base in dockerfile and linux["container"]["oss_cad_suite_sha256"] in dockerfile
    changed = {k for k in sealed | linux if sealed.get(k) != linux.get(k)}
    assert {"tools", "container", report.DIGEST} <= changed
    assert changed <= {"tools", "container", "stages", report.DIGEST}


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
    assert len(prompts) == len(read("evidence.json")["turns"]) and not any(
        salt in prompt for prompt in prompts
    )


def test_report_states_the_recorded_numbers():
    text = (BENCHMARK / "REPORT.md").read_text()
    attestation, baseline = read("attestation.json"), read("baseline_attestation.json")
    assert f"**Verdict of the gate: {attestation['verdict']}.**" in text
    assert report.cross_host_digest(attestation) in text
    assert report.cross_host_digest(baseline) in text
    assert read("attestation_x64_linux.json")[report.DIGEST] in text
    for data in (attestation, baseline):
        for split in ("tuning", "held_out"):
            s = data["stages"]["mutation"][split]
            assert s["killed"] + s["proven_equivalent"] + s["survived_real"] == s["total"]
            for total in (s["total"], s["total"] - s["proven_equivalent"]):
                rate = f"{s['killed']} / {total} ({s['killed'] / total:.1%})"
                assert rate.replace("%", " %") in text
    covers = attestation["stages"]["non_vacuity"]["covers"]
    assert f"{sum(covers.values())} / {len(covers)}" in text


def test_every_equivalence_verdict_was_controlled():
    for name in ("attestation.json", "baseline_attestation.json"):
        for split in ("tuning", "held_out"):
            controls = read(name)["stages"]["mutation"][split]["equivalence_controls"]
            assert set(controls) == {"design_against_itself", "killed_mutant"}
            assert all(c["found"] == c["expected"] for c in controls.values())
