"""The manifest of the appliance names what the Dockerfile installs, and the check can fail."""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from lemma_gate import __version__, tools
from lemma_gate.report import cross_host_digest

ROOT = Path(__file__).parents[1]
MANIFEST = json.loads((ROOT / "appliance/APPLIANCE_MANIFEST.json").read_text())
DOCKERFILE = (ROOT / "Dockerfile").read_text()


@pytest.fixture
def selfcheck():
    spec = importlib.util.spec_from_file_location("selfcheck", ROOT / "appliance/selfcheck.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def argument(name: str) -> str:
    return re.search(rf"^ARG {name}=(\S+)$", DOCKERFILE, re.M)[1]


def test_the_manifest_is_that_of_this_release_and_of_the_dockerfile():
    assert MANIFEST["release"] == MANIFEST["tools"]["lemma-gate"] == __version__
    assert MANIFEST["base_image"] == argument("BASE_IMAGE")
    suite = MANIFEST["oss_cad_suite"]
    assert suite["release"] == argument("SUITE_RELEASE")
    assert suite["sha256"] == {
        "linux-x64": argument("SUITE_SHA256_AMD64"), "linux-arm64": argument("SUITE_SHA256_ARM64"),
    }  # fmt: skip
    assert f"python{MANIFEST['python']['version']}" in DOCKERFILE


def test_the_tool_versions_are_those_of_the_recorded_x64_runs():
    recorded = json.loads(
        (ROOT / "benchmarks/opentitan_xbar_main/attestation_x64_linux.json").read_text()
    )["tools"]
    for name, line in recorded.items():
        if name != "lemma-gate":
            assert MANIFEST["tools"][name] == tools.without_build_host(line)


def test_each_binary_has_a_full_digest_for_both_platforms():
    listed = MANIFEST["binaries"]
    assert set(listed) == set(MANIFEST["oss_cad_suite"]["sha256"])
    for files in listed.values():
        assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in files.values())
        words = " ".join(files)
        assert all(t in words for t in ("verilator", "yosys", "sby", "bitwuzla", "z3"))


@pytest.mark.parametrize(
    ("system", "machine", "revision"),
    [("linux", "x86_64", "582-g3b026d650"), ("linux", "aarch64", "583-g482cec57a"),
     ("darwin", "arm64", "582-g3b026d650")],
)  # fmt: skip
def test_the_manifest_says_what_differs_on_a_platform(
    selfcheck, monkeypatch, system, machine, revision
):
    monkeypatch.setattr(selfcheck.sys, "platform", system)
    monkeypatch.setattr(selfcheck.platform, "machine", lambda: machine)
    here = selfcheck.for_this_platform(MANIFEST)
    assert revision in here["tools"]["verilator"]
    assert set(here["tools"]) == set(MANIFEST["tools"])
    same = here["self_check"] == MANIFEST["self_check"]
    assert same is (machine != "aarch64") and here["self_check"]["verdict"] == "PASS"


def test_only_the_version_makes_the_other_digest():
    record = json.loads((ROOT / "examples/portfolio/axil_regs/attestation.json").read_text())
    other = MANIFEST["differs_on"]["linux-arm64"]
    digest = cross_host_digest(record)
    record["tools"].update(other["tools"])
    assert digest != cross_host_digest(record), "the digest has to cover the version"
    record["tools"]["verilator"] = MANIFEST["tools"]["verilator"]
    assert digest == cross_host_digest(record)
    assert other["cross_host_sha256"] != MANIFEST["self_check"]["cross_host_sha256"]


def test_the_image_holds_what_the_check_needs():
    ignored = (ROOT / ".dockerignore").read_text()
    for name in ("appliance", "examples/axi_lite_handshake"):
        assert f"COPY {name} /opt/lemma-gate/appliance" in DOCKERFILE and f"!{name}/**" in ignored
    script = (ROOT / "appliance/verify_appliance.sh").read_text()
    for option in ("--network none", "--read-only", "--cap-drop ALL", "no-new-privileges"):
        assert option in script


def run(selfcheck, monkeypatch, capsys, manifest: dict, tmp_path, **found) -> tuple[int, str]:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    monkeypatch.setattr(sys, "argv", ["selfcheck.py", "--manifest", str(path)])
    monkeypatch.setattr(selfcheck, "network_is_off", lambda: found.get("network", (True, "off")))
    monkeypatch.setattr(
        selfcheck, "version_of", lambda t: found.get(t, MANIFEST["tools"][t])
    )  # fmt: skip
    monkeypatch.setattr(selfcheck, "grade", lambda *_: found.get("grade", (True, "PASS")))
    monkeypatch.setattr(selfcheck.platform, "python_version_tuple", lambda: ("3", "12", "1"))
    return selfcheck.main(), capsys.readouterr().out


@pytest.mark.parametrize(
    ("found", "line"),
    [
        ({}, "appliance: PASS"),
        ({"network": (False, "eth0")}, "FAIL  network"),
        ({"yosys": "Yosys 0.72 (git sha1 abc)"}, "FAIL  yosys"),
        ({"grade": (False, "another digest")}, "FAIL  example"),
    ],
)
def test_each_check_can_fail(selfcheck, monkeypatch, capsys, tmp_path, found, line):
    code, text = run(selfcheck, monkeypatch, capsys, MANIFEST, tmp_path, **found)
    assert line in text and code == (0 if not found else 1)


def test_a_changed_binary_is_noticed(selfcheck, monkeypatch, tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/yosys").write_bytes(b"other")
    monkeypatch.setattr(selfcheck, "SUITE", tmp_path)
    monkeypatch.setattr(selfcheck.sys, "platform", "linux")
    monkeypatch.setattr(selfcheck.platform, "machine", lambda: "x86_64")
    listed = {"binaries": {"linux-x64": {"bin/yosys": "0" * 64, "bin/sby": "1" * 64}}}
    assert [good for good, _ in selfcheck.binaries(listed)] == [False, False]


@pytest.mark.skipif(not shutil.which("sandbox-exec"), reason="the macOS sandbox")
def test_the_macos_sandbox_has_no_network():
    code = "import socket; socket.create_connection(('127.0.0.1', 9), 1)"
    words = ["sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]
    done = subprocess.run([*words, sys.executable, "-c", code], capture_output=True, text=True)
    assert "Operation not permitted" in done.stderr


@pytest.mark.eda
def test_the_reference_example_gives_the_digest_of_the_manifest(selfcheck):
    here = selfcheck.for_this_platform(MANIFEST)
    good, text = selfcheck.grade(here, ROOT / "examples/axi_lite_handshake")
    assert good, text
