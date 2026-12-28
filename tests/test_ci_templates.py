"""The CI templates: they have the form that their platform asks for, and their scripts run.

No GitLab and no Jenkins runs here. CI also gives the Jenkinsfile to the linter of a Jenkins
server, and runs the air-gapped script with Docker.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml
from records import PUBLISHED
from test_equivalence import ONE_GAP

from lemma_gate import __version__

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEMPLATES = HERE.parent / "templates" / "ci"
GITLAB = TEMPLATES / ".gitlab-ci.lemma-gate.yml"
JENKINS = TEMPLATES / "Jenkinsfile.lemma-gate"
AIRGAPPED = TEMPLATES / "run_airgapped.sh"
EXPORTS = ("report.html", "lemma-gate.sarif", "junit.xml", "ucis_bridge.xml", "ucis_bridge.json")


def gitlab_scripts() -> list[str]:
    jobs = yaml.safe_load(GITLAB.read_text())
    return ["\n".join(jobs[name]["script"]) for name in ("lemma-gate", "lemma-gate-verdict")]


def jenkins_scripts() -> list[str]:
    return re.findall(r"sh '''(.*?)'''", JENKINS.read_text(), re.DOTALL)


# ---------------------------------------------------------------------------- Form


def test_the_gitlab_template_fits_the_schema_of_gitlab():
    jobs = yaml.safe_load(GITLAB.read_text())
    schema = json.loads((HERE / "schemas" / "gitlab-ci.json").read_text())
    jsonschema.Draft7Validator(schema).validate(jobs)
    reports = jobs["lemma-gate"]["artifacts"]["reports"]
    assert set(reports) == {"junit", "sarif"}
    assert jobs["lemma-gate-verdict"]["needs"] == ["lemma-gate"]


def test_the_jenkinsfile_is_balanced_and_reads_its_parameters_from_the_shell():
    text = JENKINS.read_text()
    code = re.sub(r"'''.*?'''|'[^'\n]*'|\"[^\"\n]*\"|//[^\n]*", "", text, flags=re.DOTALL)
    for left, right in ("{}", "()", "[]"):
        assert code.count(left) == code.count(right)
    assert len(jenkins_scripts()) == 2
    # A parameter inside a Groovy string would be pasted into the shell, whatever is in it.
    assert "params." not in text


@pytest.mark.parametrize("path", sorted(TEMPLATES.iterdir()), ids=lambda p: p.name)
def test_the_templates_name_the_current_release(path):
    version = re.search(r'^version = "(.+)"', (HERE.parent / "pyproject.toml").read_text(), re.M)[1]
    assert version == __version__
    assert set(re.findall(r"lemma-gate[:-]v?(\d+\.\d+\.\d+)", path.read_text())) == {PUBLISHED}


# ------------------------------------------------------------------- Air-gapped script


@pytest.fixture
def docker(tmp_path):
    """A stand-in for docker that writes down how it was called."""
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "docker").write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{tmp_path}/calls"\n'
        'case "$1" in save) echo image > "$3";; run) exit "${DOCKER_STATUS:-0}";; esac\n'
    )
    (folder / "docker").chmod(0o755)
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "lemma.yaml").write_text("version: 1\n")

    def call(*words, status=0):
        env = {"PATH": f"{folder}:{os.environ['PATH']}", "DOCKER_STATUS": str(status)}
        done = subprocess.run(["sh", AIRGAPPED, *words], cwd=tmp_path / "work", env=env,
                              capture_output=True, text=True)  # fmt: skip
        calls = tmp_path / "calls"
        return done, calls.read_text() if calls.is_file() else ""

    return call


@pytest.mark.parametrize("status", [0, 1, 2])
def test_the_airgapped_script_has_no_network_and_keeps_the_exit_code(docker, status):
    assert docker("pack", "image.tar.gz")[0].returncode == 0
    done, calls = docker("run", "image.tar.gz", "lemma.yaml", "out", status=status)
    assert done.returncode == status, done.stderr
    for word in ("--network none", "--read-only", "--cap-drop ALL", ":/project:ro"):
        assert word in calls
    assert "docker pull" not in AIRGAPPED.read_text()


def test_the_airgapped_script_checks_the_archive(docker, tmp_path):
    docker("pack", "image.tar.gz")
    with (tmp_path / "work" / "image.tar.gz").open("ab") as archive:
        archive.write(b"x")
    done, calls = docker("run", "image.tar.gz", "lemma.yaml", "out")
    assert done.returncode == 2 and "does not have the hash" in done.stderr
    assert "load" not in calls


@pytest.mark.parametrize(
    "words",
    [(), ("run", "image.tar.gz"), ("run", "none.tar.gz", "lemma.yaml", "out"),
     ("run", "image.tar.gz", "/etc/hosts", "out"), ("run", "image.tar.gz", "lemma.yaml", "."),
     ("other",)],
)  # fmt: skip
def test_wrong_calls_of_the_airgapped_script_are_errors(docker, words):
    docker("pack", "image.tar.gz")
    assert docker(*words)[0].returncode == 2


# ------------------------------------------------------------------------- The modes


@pytest.fixture
def stand_in(tmp_path):
    """A stand-in for lemma-gate that writes down its arguments and ends with a given code."""
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "lemma-gate").write_text(
        '#!/bin/sh\necho "$*" >> "$CALLS"\nmkdir -p lemma-out lemma-dist\n'
        '[ "$1" = check ] || exit 0\n'
        'if [ "$CODE" != 2 ]; then cp "$RECORD" lemma-out/attestation.json; '
        "echo report > lemma-out/REPORT.md; fi\n"
        'case "$*" in *advisory*) echo summary > lemma-out/PR_REVIEW_SUMMARY.md;; esac\n'
        'exit "$CODE"\n'
    )
    (folder / "lemma-gate").chmod(0o755)
    (folder / "python3.12").symlink_to(sys.executable)
    record = ROOT / "examples/portfolio/axil_regs/attestation.json"

    def run(script: list[str], code: int, **more: str) -> tuple[int, str]:
        env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}", "CODE": str(code),
               "CALLS": str(tmp_path / "calls"), "RECORD": str(record), **more}  # fmt: skip
        done = subprocess.run(script, cwd=tmp_path, env=env, capture_output=True, text=True)
        return done.returncode, (tmp_path / "calls").read_text()

    return run


@pytest.mark.parametrize("platform", ["gitlab", "jenkins"])
@pytest.mark.parametrize("mode", ["", "observe", "advisory", "enforce"])
@pytest.mark.parametrize("code", [0, 1, 2, 3])
def test_a_template_passes_the_mode_on_and_keeps_every_code(
    stand_in, tmp_path, platform, mode, code
):  # fmt: skip
    first, second = gitlab_scripts() if platform == "gitlab" else jenkins_scripts()
    given = {"LEMMA_GATE_CONFIG": "lemma.yaml", "LEMMA_GATE_WORKERS": "2", "HOME": str(tmp_path),
             "CI_PROJECT_DIR": str(tmp_path), "WORKSPACE": str(tmp_path),
             "LEMMA_GATE_MODE": mode}  # fmt: skip
    status, calls = stand_in(["sh", "-e", "-c", first], code, **given)
    assert (f"--mode {mode}" in calls) if mode else ("--mode" not in calls)
    # Without a record there is nothing to publish, so the first job fails at once.
    assert status == (2 if code == 2 else 0)
    if code != 2:
        assert stand_in(["sh", "-e", "-c", second], code, **given)[0] == code


@pytest.mark.parametrize(("mode", "code"), [("", 1), ("advisory", 0), ("enforce", 3), ("", 2)])
def test_the_action_gives_the_mode_the_summary_and_the_outputs(stand_in, tmp_path, mode, code):
    summary, output = tmp_path / "summary", tmp_path / "output"
    status, calls = stand_in(["sh", str(ROOT / "entrypoint.sh"), "lemma.yaml", "lemma-out", mode],
                             code, GITHUB_STEP_SUMMARY=str(summary),
                             GITHUB_OUTPUT=str(output))  # fmt: skip
    assert status == code and (f"--mode {mode}" in calls if mode else "--mode" not in calls)
    if code == 2:
        assert not summary.exists() and not output.exists()
        return
    record = json.loads((ROOT / "examples/portfolio/axil_regs/attestation.json").read_text())
    assert summary.read_text() == ("summary\n" if mode == "advisory" else "") + "report\n"
    assert output.read_text().splitlines() == [
        f"verdict={record['verdict']}", f"disposition={record['disposition']}",
        f"attestation-sha256={record['attestation_sha256']}",
    ]  # fmt: skip


# ------------------------------------------------------------------- The scripts run


@pytest.mark.eda
@pytest.mark.parametrize("platform", ["gitlab", "jenkins"])
@pytest.mark.parametrize("threshold", [0.1, 1.0])
def test_the_scripts_of_a_template_run_and_give_the_verdict(project, tmp_path, platform, threshold):
    limits = {"tuning_threshold": threshold, "held_out_threshold": threshold}
    path = project(ONE_GAP, mutation=limits)
    root = tmp_path / "repo"
    shutil.copytree(path.parent, root / "ip")
    subprocess.run(["git", "init", "-q", root], check=True)
    tools = Path(sys.executable).parent
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "HOME": str(tmp_path),
           "CI_PROJECT_DIR": str(root), "WORKSPACE": str(root),
           "LEMMA_GATE_CONFIG": "ip/lemma.yaml", "LEMMA_GATE_WORKERS": "2"}  # fmt: skip
    first, second = gitlab_scripts() if platform == "gitlab" else jenkins_scripts()
    done = subprocess.run(["sh", "-e", "-c", first], cwd=root, env=env,
                          capture_output=True, text=True)  # fmt: skip
    assert done.returncode == 0, done.stderr
    for name in EXPORTS:
        assert (root / "lemma-dist" / name).stat().st_size > 0
    log = json.loads((root / "lemma-dist" / "lemma-gate.sarif").read_text())
    for result in log["runs"][0]["results"]:
        place = result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
        assert (root / place).is_file(), "the path starts at the root of the repository"
    verdict = json.loads((root / "lemma-out" / "attestation.json").read_text())["verdict"]
    assert verdict == ("FAIL" if threshold == 1.0 else "PASS")
    done = subprocess.run(["sh", "-e", "-c", second], cwd=root, env=env,
                          capture_output=True, text=True)  # fmt: skip
    assert done.returncode == (verdict == "FAIL") and verdict in done.stdout
