"""The records of the upstream suite and of the several-clock benchmark: whole and unedited.

They run no tool and need no download. CI repeats the grades themselves on x64 Linux.
"""

import hashlib
import json
from pathlib import Path

import pytest
import yaml
from records import without_version

from lemma_gate import config, executive, html_report, onboard, report

BENCHMARKS = Path(__file__).resolve().parent.parent / "benchmarks"
UPSTREAM = BENCHMARKS / "upstream_suite_alert_handler_esc_timer"
CLOCKS = BENCHMARKS / "multiclock_cdc_fifo_gray"
SPLITS = ("tuning", "held_out")


@pytest.fixture(params=(UPSTREAM, CLOCKS), ids=lambda folder: folder.name)
def record(request) -> tuple[Path, dict]:
    return request.param, load(request.param)


def load(folder: Path, name: str = "attestation.json") -> dict:
    return json.loads((folder / name).read_text())


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(attestation: dict) -> list[dict]:
    return [m for s in SPLITS for m in attestation["stages"]["mutation"][s]["mutants"]]


def pinned(folder: Path) -> dict[str, str]:
    """Each upstream file of the benchmark, with its SHA-256."""
    return {
        f"{source['folder']}/{name}": sha256
        for source in load(folder, "manifest.json")["sources"]
        for name, sha256 in source["files_sha256"].items()
    }


def test_both_attestations_are_whole_and_agree(record):
    folder, attestation = record
    linux = load(folder, "attestation_x64_linux.json")
    assert linux["container"]["platform"] == "linux-x64"
    for one in (attestation, linux):
        assert report.digest(one) == one[report.DIGEST]
    assert report.cross_host_digest(linux) == report.cross_host_digest(attestation)


def test_every_input_is_pinned_or_in_the_folder(record):
    folder, attestation = record
    known = pinned(folder)
    ours = set()
    for name, sha256 in attestation["source"]["files_sha256"].items():
        if name in known:
            assert known[name] == sha256, name
        else:
            ours.add(name)
            assert sha256_of(folder / name) == sha256, name
    expected = {"lemma.yaml"}
    if folder == CLOCKS:
        expected.add("sva/cc_cdc_fifo_gray_sva.sv")
    # No assertion of our own is in the grade of the upstream suite.
    assert ours == expected


def test_the_grade_is_a_census(record):
    _, attestation = record
    mutation = attestation["stages"]["mutation"]
    assert mutation["generated"] == mutation["drawn"]
    left_out = len(mutation["stillborn"]) + len(mutation["inactive"]) + len(mutation["duplicates"])
    assert mutation["generated"] == left_out + len(rows(attestation))


def test_every_open_survivor_has_a_trace(record):
    folder, attestation = record
    traces = {w["id"] for w in load(folder, "witnesses.json")["witnesses"]}
    survivors = {m["id"] for m in rows(attestation) if m.get("class") == "SURVIVED_REAL"}
    assert survivors
    assert survivors <= traces


def test_every_assertion_has_an_unbounded_proof(record):
    _, attestation = record
    soundness = attestation["stages"]["soundness"]
    assert soundness["status"] == soundness["prove"] == "PASS"
    assert not soundness["failures"]


def test_the_zero_kill_flags_follow_from_the_grade(record):
    _, attestation = record
    audit = attestation["assertion_assurance_record"]
    kills = {m["id"] for m in rows(attestation) if m["outcome"] == "killed"}
    for assertion in audit["assertions"]:
        noticed = {i for split in SPLITS for i in assertion["kills"][split]}
        assert noticed <= kills
        # An assertion of a library cell is not judged: the faults are not planted in that cell.
        assert assertion.get("zero_kill", not noticed) == (not noticed)


def test_the_pages_are_made_from_this_attestation(record, tmp_path):
    folder, attestation = record
    assert (folder / "REPORT.md").read_text() == report.render(attestation)
    for write, name in (
        (executive.write, "executive_triage.html"),
        (html_report.write, "report.html"),
    ):
        write(folder / "attestation.json", tmp_path / name)
        page = (folder / name).read_text()
        drawn = (tmp_path / name).read_text()
        assert without_version(drawn) == without_version(page)
        assert attestation[report.DIGEST] in page
        assert "://" not in page.replace("https://lemmasilicon.dev", "")


def test_the_two_that_are_set_aside_are_named_everywhere():
    aside = yaml.safe_load((UPSTREAM / "lemma.yaml").read_text())["suite"]["set_aside"]
    assert sorted(aside) == ["CrashdumpTrigger_A", "TerminalState_A"]
    for name in ("REPORT.md", "METHODOLOGY.md", "report.html", "executive_triage.html"):
        text = (UPSTREAM / name).read_text()
        assert all(label in text for label in aside), name


def test_the_older_method_writes_the_config_as_it_did():
    """The record holds the hash of lemma.yaml, which mirror writes. So not even a comment in it
    can change, or the replay gives another file."""
    recorded = (UPSTREAM / "lemma.yaml").read_text()
    example = BENCHMARKS.parent / "examples/axi_lite_handshake/lemma.yaml"
    older, now = (onboard.render(config.load(example, m)) for m in ("bounded", "certified"))
    assert onboard.FIRST_ANSWER_BOUNDED in recorded and onboard.FIRST_ANSWER_BOUNDED in older
    assert onboard.FIRST_ANSWER in now and onboard.FIRST_ANSWER_BOUNDED not in now
    comments = {"#" + x.partition("#")[2] for x in older.splitlines() if "#" in x}
    settings = {x for x in comments if "_classes: [" in x}  # one that the example does not make
    assert len(comments) > 4 and [x for x in comments - settings if x not in recorded] == []


def test_the_methodology_gives_the_numbers_of_the_record():
    attestation = load(UPSTREAM)
    mutation = attestation["stages"]["mutation"]
    text = (UPSTREAM / "METHODOLOGY.md").read_text()
    survivors = sum(m.get("class") == "SURVIVED_REAL" for m in rows(attestation))
    for line in (
        f"| Made | {mutation['generated']} |",
        f"| In a branch that this configuration does not build | {len(mutation['inactive'])} |",
        f"| Not legal SystemVerilog after the change | {len(mutation['stillborn'])} |",
        f"| Graded | {len(rows(attestation))} |",
        f"1 of the {survivors} surviving faults",
    ):
        assert line in " ".join(text.split("\n")), line
