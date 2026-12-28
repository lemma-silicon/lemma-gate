"""lemma-gate export: SARIF, JUnit, UCIS and the kit for commercial tools."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import jsonschema
import pytest
import xmlschema
from conftest import AT, GOOD
from test_equivalence import ONE_GAP

from lemma_gate.classes import CLASSES
from lemma_gate.cli import main
from lemma_gate.interop import FORMATS, Evidence, InteropError, junit, kit, sarif, ucis
from lemma_gate.report import DIGEST, digest

HERE = Path(__file__).resolve().parent
SCHEMAS = HERE / "schemas"
RECORDED = sorted((HERE.parent / "benchmarks").glob("*/attestation.json"))
NAMES = [p.parent.name for p in RECORDED]
SARIF = jsonschema.Draft7Validator(json.loads((SCHEMAS / "sarif-2.1.0.json").read_text()))
JUNIT = xmlschema.XMLSchema(str(SCHEMAS / "junit-10.xsd"))
UCIS = xmlschema.XMLSchema(str(SCHEMAS / "ucis.xsd"))


def check(evidence: Evidence) -> tuple[dict, ET.Element, ET.Element, dict]:
    """Every format of one attestation, each valid for its schema."""
    log = json.loads(sarif.render(evidence))
    SARIF.validate(log)
    cases = junit.render(evidence)
    JUNIT.validate(ET.ElementTree(ET.fromstring(cases)))
    files = ucis.render(evidence)
    UCIS.validate(ET.ElementTree(ET.fromstring(files["ucis_bridge.xml"])))
    tree = json.loads(files["ucis_bridge.json"])
    return log, ET.fromstring(cases), ET.fromstring(files["ucis_bridge.xml"]), tree


def altered(evidence: Evidence, change) -> Evidence:
    """The same evidence after ``change``, with a digest that fits."""
    data = json.loads(json.dumps(evidence.attestation))
    change(data)
    data[DIGEST] = digest(data)
    return Evidence(data, evidence.directory, evidence.given_config, evidence.prefix)


@pytest.fixture
def rv_timer() -> Evidence:
    return Evidence.read(HERE.parent / "benchmarks" / "opentitan_rv_timer" / "attestation.json")


@pytest.fixture
def secure_ctrl() -> Evidence:
    """The kit names the RTL, so its tests need a benchmark whose RTL is in the repository."""
    path = HERE.parent / "benchmarks" / "cleanroom_secure_ctrl" / "attestation.json"
    return Evidence.read(path)


# ------------------------------------------------------------ The recorded benchmarks


def test_there_is_something_to_export():
    assert len(RECORDED) >= 3


@pytest.mark.parametrize("path", RECORDED, ids=NAMES)
def test_every_recorded_result_is_valid_in_every_format(path):
    evidence = Evidence.read(path)
    log, cases, _, tree = check(evidence)
    mutation = evidence.stages["mutation"]
    open_ = {
        m["id"]
        for split in ("tuning", "held_out") for m in mutation[split]["mutants"]
        if m["class"] in ("SURVIVED_REAL", "EQUIV_UNDECIDED")
    }  # fmt: skip
    results = log["runs"][0]["results"]
    gaps = [r for r in results if r["ruleId"].startswith("LG-GAP-")]
    assert len(gaps) == len(open_)
    assert (evidence.attestation["verdict"] == "PASS") == (not cases.findall(".//failure"))
    names = {c.get("name") for c in cases.findall(".//testcase")}
    assert set(evidence.stages["soundness"]["assertions"]) <= names
    for split, group in zip(("tuning", "held_out"), tree["covergroups"], strict=True):
        bins = [b for point in group["coverpoints"] for b in point["bins"]]
        assert len(bins) == mutation[split]["total"]
        assert sum(b["hit"] for b in bins) == mutation[split]["killed"]
        counted = sum(not b["ignored"] for b in bins)
        assert round(sum(b["hit"] for b in bins) / counted, 4) == group["effective_kill_rate"]


@pytest.mark.parametrize("path", RECORDED, ids=NAMES)
def test_every_finding_has_a_place_and_a_rule(path):
    """GitLab drops a result without a place, and GitHub one whose rule is not defined."""
    run = check(Evidence.read(path, prefix="ip/dut"))[0]["runs"][0]
    rules = [r["id"] for r in run["tool"]["driver"]["rules"]]
    for result in run["results"]:
        assert rules[result["ruleIndex"]] == result["ruleId"]
        place = result["locations"][0]["physicalLocation"]
        assert place["artifactLocation"]["uri"].startswith("ip/dut/")
        assert place["region"]["startLine"] >= 1
        assert result["message"]["text"]


def test_only_the_kit_needs_the_rtl(rv_timer, tmp_path):
    """A later CI job often has the results, but not the RTL that a script downloaded."""
    there = tmp_path / "copy"
    there.mkdir()
    for name in ("attestation.json", "lemma.yaml", "lemma_proposal.sv"):
        shutil.copy(rv_timer.directory / name, there)
    evidence = Evidence.read(there / "attestation.json")
    check(evidence)
    assert evidence.sva
    with pytest.raises(InteropError, match="no such file: opentitan/"):
        kit.write(evidence, tmp_path / "kit")


def test_the_same_attestation_gives_the_same_bytes(rv_timer):
    assert [sarif.render(rv_timer), junit.render(rv_timer), ucis.render(rv_timer)] == [
        sarif.render(rv_timer), junit.render(rv_timer), ucis.render(rv_timer),
    ]  # fmt: skip


# ------------------------------------------------------------------ Failures of a gate


def test_a_failed_assertion_is_an_error_at_its_line(rv_timer):
    name = rv_timer.stages["soundness"]["assertions"][0]

    def fail(data):
        data["verdict"], data["failed_stages"] = "FAIL", ["soundness", "mutation"]
        data["stages"]["soundness"] |= {
            "status": "FAIL", "reasons": [f"bmc: FAIL {name} at step 4"],
            "failures": [{"mode": "bmc", "assertion": name, "location": "", "step": 4}],
        }  # fmt: skip
        data["stages"]["non_vacuity"] = {"status": "NOT_RUN"}
        data["stages"]["mutation"] = {"status": "NOT_RUN"}

    log, cases, tree, _ = check(altered(rv_timer, fail))
    results = log["runs"][0]["results"]
    assert [(r["ruleId"], r["level"]) for r in results] == [("LG-UNSOUND", "error")]
    place = results[0]["locations"][0]["physicalLocation"]
    text = (rv_timer.directory / "lemma_proposal.sv").read_text().splitlines()
    assert name in text[place["region"]["startLine"] - 1]
    failed = cases.findall(".//testcase[failure]")
    assert [c.get("name") for c in failed] == [name]
    assert "step 4" in failed[0].find("failure").get("message")
    counts = {
        a.get("name"): a.find("failBin/contents").get("coverageCount")
        for a in tree.iter("assertion")
        if a.find("failBin") is not None
    }
    assert counts.pop(name) == "1" and set(counts.values()) == {"0"}


@pytest.mark.parametrize("fault", CLASSES)
def test_each_fault_class_has_a_rule_with_its_weakness(rv_timer, fault):
    def survive(data):
        row = data["stages"]["mutation"]["held_out"]["mutants"][0]
        row |= {"class": "SURVIVED_REAL", "fault_class": fault, "killed_by": []}
        row["replacement"] = "a < b && c \x01 ]]>"

    log = check(altered(rv_timer, survive))[0]
    rule = "LG-GAP-" + fault.upper().replace("_", "-")
    found = next(r for r in log["runs"][0]["tool"]["driver"]["rules"] if r["id"] == rule)
    cwe = re.match(r"cwe_(\d+)", fault)
    assert [t for t in found["properties"]["tags"] if t.startswith("cwe-")] == (
        [f"cwe-{cwe[1]}"] if cwe else []
    )
    result = next(r for r in log["runs"][0]["results"] if r["ruleId"] == rule)
    assert "not a defect of the RTL" in result["message"]["text"]


def test_a_changed_attestation_is_refused(rv_timer, tmp_path):
    data = dict(rv_timer.attestation, verdict="FAIL")
    (tmp_path / "attestation.json").write_text(json.dumps(data))
    with pytest.raises(InteropError, match="digest"):
        Evidence.read(tmp_path / "attestation.json")


def test_an_unknown_format_is_an_error(rv_timer, tmp_path, capsys):
    path = str(rv_timer.directory / "attestation.json")
    assert main(["export", "--attestation", path, "--format", "xlsx",
                 "--out-dir", str(tmp_path)]) == 2  # fmt: skip
    assert (
        "'xlsx' is not one of: sarif, junit, ucis, commercial-kit, in-toto"
        in capsys.readouterr().err
    )


def test_the_time_in_the_ucis_file_is_fixed_and_without_a_zone(rv_timer, monkeypatch):
    """PyUCIS 0.2.3 cannot read a file that has a time zone in it."""
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    root = ET.fromstring(ucis.render(rv_timer)["ucis_bridge.xml"])
    assert root.get("writtenTime") == "1970-01-01T00:00:00"
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1766534400")
    root = ET.fromstring(ucis.render(rv_timer)["ucis_bridge.xml"])
    assert root.find("historyNodes").get("date") == "2025-12-24T00:00:00"


def test_no_export_claims_that_a_vendor_tool_ran(rv_timer):
    assert "was not read by a commercial tool" in ucis.render(rv_timer)["ucis_bridge.json"]


# --------------------------------------------------------------- Kit, without the tools


@pytest.fixture
def made(secure_ctrl, tmp_path, monkeypatch):
    """The kit of a benchmark, with both parsers replaced by the given exit codes."""

    def make(slang: int = 0, verilator: int = 0) -> Path:
        codes = {"slang": slang, "verilator": verilator}

        def run(command, cwd, timeout):
            if command[-1] == "--version":
                return 0, f"{command[0]} 1.0"
            return codes[command[0]], "x.sv:1: error: no" if codes[command[0]] else ""

        monkeypatch.setattr(kit, "run", run)
        kit.write(secure_ctrl, tmp_path / "commercial_kit")
        return tmp_path / "commercial_kit"

    return make


def test_the_label_needs_both_parsers(made):
    for codes, both in (((0, 0), True), ((1, 0), False), ((0, 1), False)):
        folder = made(*codes)
        manifest = json.loads((folder / "MANIFEST.json").read_text())
        assert (manifest["status"] == kit.LABEL) is both
        assert manifest["commercial_tools_run_by_lemma_gate"] == []
        for name in ("vcs_check.sh", "jasper_check.tcl", "README_VERIFY_60S.md"):
            assert (kit.LABEL in (folder / name).read_text()) is both


def test_a_parser_that_is_not_there_gives_no_label(secure_ctrl, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    kit.write(secure_ctrl, tmp_path / "commercial_kit")
    manifest = json.loads((tmp_path / "commercial_kit" / "MANIFEST.json").read_text())
    assert {p["status"] for p in manifest["parsers"].values()} == {"NOT_RUN"}
    assert manifest["status"] == kit.NOT_CHECKED


def test_the_manifest_has_the_hash_of_every_file(made):
    folder = made()
    listed = json.loads((folder / "MANIFEST.json").read_text())["files_sha256"]
    there = {p.name for p in folder.iterdir()} - {"MANIFEST.json"}
    asked = {"vcs_check.sh", "xcelium_check.sh", "questa_formal.do", "jasper_check.tcl"}
    assert set(listed) == there and asked | {"README_VERIFY_60S.md"} < there
    for name, expected in listed.items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected


@pytest.mark.parametrize("script,tool", [("vcs_check.sh", "vcs"), ("xcelium_check.sh", "xrun")])
@pytest.mark.parametrize("status", [0, 3])
def test_a_shell_script_passes_on_the_result_of_the_tool(
    made, secure_ctrl, tmp_path, script, tool, status
):
    """A stand-in for the commercial tool: this checks the script, and not the tool."""
    folder, tools = made(), tmp_path / "bin"
    tools.mkdir()
    (tools / tool).write_text(
        '#!/bin/sh\ncase "$1" in -ID|-version) echo; echo "TOOL \\"1.2\\""; exit 0;; esac\n'
        f'for f; do printf "%s\\n" "$f"; done > "{tmp_path}/words"\nexit {status}\n'
    )
    (tools / tool).chmod(0o755)
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "LEMMA_WORK": str(tmp_path / "w"),
           "LEMMA_RTL_ROOT": str(secure_ctrl.config.root)}  # fmt: skip
    done = subprocess.run(["sh", folder / script], env=env, capture_output=True, text=True)
    assert done.returncode == status, done.stderr
    receipt = json.loads((tmp_path / "w" / f"lemma_receipt_{tool}.json").read_text())
    assert receipt["result"] == ("FAIL" if status else "PASS")
    assert receipt["exit_code"] == status and receipt["tool_version"] == "TOOL 1.2"
    text = (folder / "bind_sva.sv").read_bytes()
    assert receipt["bind_sva_sha256"] == hashlib.sha256(text).hexdigest()
    files = [w for w in (tmp_path / "words").read_text().splitlines() if w.endswith((".sv", ".v"))]
    assert files and all(Path(f).is_file() for f in files)


def test_a_shell_script_refuses_a_changed_checker(made, tmp_path):
    folder = made()
    (folder / "bind_sva.sv").write_text("module other; endmodule\n")
    (tmp_path / "vcs").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "vcs").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "LEMMA_RTL_ROOT": "."}
    done = subprocess.run(["sh", folder / "vcs_check.sh"], env=env, capture_output=True, text=True)
    assert done.returncode == 2 and "not the file that lemma-gate wrote" in done.stderr


def test_no_script_names_the_home_of_the_user(made):
    for path in made().iterdir():
        assert Path.home().name not in path.read_text(), path.name


def test_a_shell_script_without_the_tool_says_so(made):
    env = {"PATH": "/usr/bin:/bin", "LEMMA_RTL_ROOT": "/"}
    done = subprocess.run(["sh", made() / "vcs_check.sh"], env=env, capture_output=True, text=True)
    assert done.returncode == 2 and "vcs is not on PATH" in done.stderr


@pytest.mark.skipif(not shutil.which("tclsh"), reason="no tclsh")
@pytest.mark.parametrize("script", ["questa_formal.do", "jasper_check.tcl"])
def test_a_tcl_script_runs_to_its_receipt(made, tmp_path, script):
    """Every command of the vendor is a stand-in that accepts anything."""
    folder = made()
    work = tmp_path / "w"
    work.mkdir()
    (work / "run.tcl").write_text(
        # JasperGold has its own "clock", so a script must not count on that of Tcl.
        "proc unknown args {}\nproc clock args {if {[llength $args] != 1} {error clock}}\n"
        f"set argv0 {{{folder / script}}}\nsource {{{folder / script}}}\n"
    )
    done = subprocess.run(["tclsh", "run.tcl"], cwd=work, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    receipts = list(work.glob("lemma_receipt_*.json"))
    assert len(receipts) == 1
    assert json.loads(receipts[0].read_text())["step"] == "script completed"


# ------------------------------------------------------------------------- Whole runs


@pytest.mark.eda
def test_a_gate_run_is_exported_in_every_format(project, tmp_path, capsys):
    path, out = project(ONE_GAP), tmp_path / "out"
    main(["check", "--config", str(path), "--out", str(out), "--jobs", "2"])
    dist = tmp_path / "dist"
    code = main(["export", "--attestation", str(out / "attestation.json"),
                 "--config", str(path), "--out-dir", str(dist)])  # fmt: skip
    assert code == 0, capsys.readouterr().err
    assert kit.LABEL in capsys.readouterr().out
    names = {p.name for p in dist.iterdir()}
    assert names == {"lemma-gate.sarif", "junit.xml", "ucis_bridge.xml", "ucis_bridge.json",
                     "commercial_kit"}  # fmt: skip
    log = check(Evidence.read(out / "attestation.json", path))[0]
    assert log["runs"][0]["results"], "the missing assertion leaves a gap"


@pytest.mark.eda
def test_an_unsound_assertion_reaches_every_format(project, tmp_path):
    body = GOOD + f"\n  a_wrong: assert property ({AT} in_valid |-> out_valid);"
    path, out = project(body), tmp_path / "out"
    assert main(["check", "--config", str(path), "--out", str(out), "--jobs", "2"]) == 1
    log, cases, _, tree = check(Evidence.read(out / "attestation.json", path))
    result = log["runs"][0]["results"][0]
    assert result["ruleId"] == "LG-UNSOUND"
    line = result["locations"][0]["physicalLocation"]["region"]["startLine"]
    assert "a_wrong" in (path.parent / "slot_sva.sv").read_text().splitlines()[line - 1]
    assert cases.find(".//testcase[@name='a_wrong']/failure") is not None
    assert next(a for a in tree["assertions"] if a["name"] == "a_wrong")["failed"] is True


@pytest.mark.eda
@pytest.mark.parametrize("path", RECORDED, ids=NAMES)
def test_both_parsers_accept_every_recorded_checker(path, tmp_path):
    fetched = any((path.parent / folder).is_dir() for folder in ("opentitan", "pulp"))
    if (path.parent / "fetch.py").is_file() and not fetched:
        pytest.skip("run fetch.py of this benchmark first")
    evidence = Evidence.read(path)
    kit.write(evidence, tmp_path / "kit")
    manifest = json.loads((tmp_path / "kit" / "MANIFEST.json").read_text())
    parsers = manifest["parsers"]
    assert parsers["slang"]["status"] == "PASS"
    if "$global_clock" not in (path.parent / "bind_sva.sv").read_text():
        assert parsers["verilator"]["status"] == "PASS"
        return
    # Verilator does not know $global_clock. The kit has to say so, and must not get the label.
    assert parsers["verilator"]["status"] == "FAIL"
    assert all("$global_clock" in line for line in parsers["verilator"]["errors"])
    assert manifest["status"] == kit.NOT_CHECKED


def test_the_formats_of_the_help_are_the_formats(capsys):
    with pytest.raises(SystemExit):
        main(["export", "--help"])
    printed = capsys.readouterr().out
    assert all(name in re.sub(r"\s", "", printed) for name in FORMATS)
