"""The executive report: two pages, no claim beyond the attestation."""

import copy
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from lemma_gate import cli, equivalence, executive, html_report, lvef, report, scaling
from lemma_gate.classes import ACCESS_GUARD, LOCK_BYPASS, RESET_LEAK, TEMPORAL
from lemma_gate.html_report import Material, Trace

ROOT = Path(__file__).parents[1]
XBAR = ROOT / "benchmarks/opentitan_xbar_main/attestation.json"
CHROME = next(
    (p for p in (shutil.which("google-chrome"), shutil.which("chromium"),
                 "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
     if p and Path(p).exists()), None,
)  # fmt: skip
LONG = "tl_cheriot_mem_system_with_a_long_name__cored_o"


def row(number: int, fault_class: str, result: str = equivalence.REAL, **more) -> dict:
    return {
        "id": f"{number:012x}", "file": "rtl/a_module_with_a_long_file_name_in_it.sv",
        "line": 100 + number, "operator": "logical", "original": "a_condition && another_condition",
        "replacement": "a_condition || another_condition", "class": result, "killed_by": [],
        "outcome": "killed" if result == equivalence.KILLED else "survived",
        "fault_class": fault_class, **more,
    }  # fmt: skip


def trace(name: str, valid: str = "1") -> Trace:
    signals = {f"{LONG}.d_error": ["0", "0", "1"], f"{LONG}.d_valid": ["0", "0", valid],
               f"{LONG}.d_user.data_intg": ["00", "2a", "2a"]}  # fmt: skip
    return Trace(
        name, "Survivors of the final suite: Tuning", "t", "n", 0, 2,
        {f"{LONG.replace('_o', '_i')}.a_valid": ["0", "1", "0"], "tl_other_i.a_ready": list("010")},
        signals, {f"{LONG}.d_error": ["0", "0", "0"]},
    )  # fmt: skip


def material(rows: list[dict], traces: list[Trace], reasons: list[str] = []) -> Material:  # noqa: B006
    """An attestation as pipeline.py writes it, with strict coverage and every part filled."""
    split = rows + [row(k + 900, "operator", equivalence.KILLED) for k in range(40)]
    score = equivalence.summarize(split)
    classes = {}
    for name in {r["fault_class"] for r in split}:
        classes[name] = equivalence.count([r for r in split if r["fault_class"] == name])
    apart = scaling.split_by_coverage({"mutants": split, **score}, executive.RANK[:4])
    score |= {"mutants": split, "threshold": 0.9, "by_fault_class": classes, **apart,
              "confidence_intervals": scaling.intervals(apart["sampled"])}  # fmt: skip
    strict = {
        name: {"generated": 1234, "outside_the_cone": 0, "does_not_elaborate": 0, "no_effect": 0,
               "same_circuit_as_another": 0} for name in executive.RANK[:4]
    }  # fmt: skip
    mutation = {
        "status": "FAIL" if reasons else "PASS", "reasons": reasons, "salted": True,
        "generated": 9000, "drawn": 900, "threshold_basis": "effective", "strict_ci_gate": True,
        "fault_classes": list(executive.RANK), "tuning": score, "held_out": copy.deepcopy(score),
        "sampling": {"examined": 90, "population_size": 9000, "sampled_size": 80},
        "strict_coverage": {"classes": list(strict), "by_fault_class": strict},
    }  # fmt: skip
    attestation = {
        "schema": report.SCHEMA, "top": LONG, "verdict": mutation["status"],
        "failed_stages": ["mutation"] if reasons else [], "stages": {"mutation": mutation},
        "tools": {"lemma-gate": "0.8.0"}, "source": {"git_commit": "f" * 40}, "limits": [],
        "design_scale": {"yosys_cell_count": 123456, "dff_count": 98765, "module_count": 1,
                         "instance_count": 1, "memory_bits": 0, "port_bits": 1},
        "telemetry": {"wall_s": 98765, "workers": 16, "peak_rss_mb": 65432.1},
    }  # fmt: skip
    attestation[report.DIGEST] = report.digest(attestation)
    return Material(attestation, clock="clk_main_i", traces=traces)


def test_the_list_puts_security_first_and_proven_faults_before_undecided_ones():
    rows = [
        row(1, "operator"), row(2, TEMPORAL), row(3, ACCESS_GUARD, equivalence.UNDECIDED),
        row(4, ACCESS_GUARD), row(5, LOCK_BYPASS), row(6, RESET_LEAK),
        row(7, "operator", equivalence.EQUIVALENT), row(8, "operator", equivalence.KILLED),
    ]  # fmt: skip
    found = executive.actions(material(rows, []))
    assert [(a.fault_class, a.real) for a in found] == [
        (LOCK_BYPASS, True), (ACCESS_GUARD, True), (ACCESS_GUARD, False), (RESET_LEAK, True),
        (TEMPORAL, True), ("operator", True),
    ]  # fmt: skip


def test_faults_on_one_line_are_one_action():
    rows = [row(1, "operator"), row(2, "operator", line=101)]
    one = executive.actions(material(rows, []))
    assert len(one) == 1 and len(one[0].rows) == 4  # in both splits


def test_a_fault_in_a_transfer_that_is_not_valid_comes_later_and_says_so():
    rows = [row(1, "operator"), row(2, "operator")]
    found = material(rows, [trace(rows[0]["id"], "0"), trace(rows[1]["id"], "1")])
    first, second = executive.actions(found)
    assert (first.rows[0]["line"], second.rows[0]["line"]) == (102, 101)
    page = executive.render(found)
    assert "is low here, so this may not matter" in page
    assert "First seen in cycle 2 of clk_main_i" in page
    assert page.count("<svg") == 2


@pytest.mark.parametrize(
    ("name", "valid"),
    [("x.d_error", "x.d_valid"), ("x.d_user.intg", "x.d_valid"), ("rsp_data_o", "rsp_valid_o"),
     ("irq_o", ""), ("x.a_ready", "")],
)  # fmt: skip
def test_the_valid_signal_of_an_output(name, valid):
    golden = {n: ["0"] for n in ("x.d_valid", "rsp_valid_o", name)}
    shown = Trace("i", "g", "t", "n", 0, 0, {"a": ["0"]}, golden, {name: ["1"]})
    assert executive._valid_of(shown, name) == valid


def test_an_undecided_fault_is_not_called_a_survivor():
    page = executive.render(material([row(1, LOCK_BYPASS, equivalence.UNDECIDED)], []))
    assert ">undecided</span>" in page and "did not decide in time" in page


def test_a_check_that_did_not_finish_is_not_called_a_survivor():
    stopped = {**row(1, LOCK_BYPASS), "outcome": "unresolved"}
    page = executive.render(material([stopped], []))
    assert ">check not finished</span>" in page
    assert "On 2 of them the solver did not finish" in page  # one in each split
    page = executive.render(material([row(1, LOCK_BYPASS)], []))
    assert "not finish" not in page


def test_the_published_crossbar_run_gives_its_own_numbers():
    page = executive.render(html_report.collect(XBAR))
    attestation = json.loads(XBAR.read_text())
    for text in ("50 of 60", "50 of 53", "[84.6%, 98.1%]", "83.3%", "94.3%", "3,245",
                 attestation[report.DIGEST], report.cross_host_digest(attestation)):  # fmt: skip
        assert text in page, text
    places = re.findall(r'<tr class="(?:security|timing|operator)">', page)
    assert len(places) == 3 and "a sample" in page and "100 %:" not in page


@pytest.mark.parametrize("name", ["opentitan_rv_timer", "opentitan_xbar_main"])
def test_a_rate_is_called_a_sample_only_if_faults_were_left_out(name):
    """A small block is graded in full, also if its config allows a sample."""
    path = ROOT / "benchmarks" / name / "strict/attestation.json"
    mutation = json.loads(path.read_text())["stages"]["mutation"]
    page = executive.render(html_report.collect(path))
    rates = page[page.index("<h2>Kill rates") : page.index("<h2>Security")]
    left_out = mutation["sampling"]["examined"] < mutation["sampling"]["population_size"]
    assert ("<small>a sample</small>" in rates) == left_out
    assert ("both parts" in rates) == left_out
    assert ("none was left to a sample" in rates) != left_out
    for split in ("held_out", "tuning"):
        score = mutation[split]["sampled" if left_out else "exhaustive"]
        for total in (score["total"], score["total"] - score["proven_equivalent"]):
            low, high = scaling.wilson(score["killed"], total)
            assert f"[{low:.1%}, {high:.1%}]" in rates


def test_the_page_loads_nothing_and_is_the_same_each_time(tmp_path):
    for name in ("a.html", "b.html"):
        assert cli.main(["report", "--executive", "--attestation", str(XBAR), "--out",
                         str(tmp_path / name)]) == 0  # fmt: skip
    text = (tmp_path / "a.html").read_text()
    assert text == (tmp_path / "b.html").read_text()
    assert "://" not in text and "<script" not in text and "default-src 'none'" in text


def test_what_does_not_fit_is_counted():
    page = executive.render(material([row(k, "operator") for k in range(9)], []))
    assert page.count('<tr class="operator">') == executive.MOST == 4
    assert "5 more places with 10 open faults are in" in page
    page = executive.render(material([row(k, "operator") for k in range(5)], []))
    assert "1 more place with" in page


def test_a_gate_that_stopped_early_says_what_to_fix():
    found = material([], [])
    a = found.attestation
    a["stages"] = {"soundness": {"status": "FAIL", "reasons": ["a_x fails on the design"]},
                   "mutation": {"status": "NOT_RUN"}}  # fmt: skip
    a["failed_stages"], a["verdict"] = ["soundness"], "FAIL"
    page = executive.render(found)
    assert "a_x fails on the design" in page and "First fix what page 1 names" in page


FONTS = {
    "as it is": "",
    "Liberation": 'Arial, "Liberation Sans"',
    "DejaVu, the widest": 'Verdana, "DejaVu Sans"',
}


def printed_pages(page: str, folder: Path, paper: str, font: str = "") -> int:
    """How many pages the content takes. A sheet has a fixed height, and Chrome cuts off what is
    below it without a word. So here each sheet is as high as its content."""
    assert "@page { size: portrait;" in page and page.count("height: 278mm; border") == 1
    page = page.replace("size: portrait", f"size: {paper}")
    page = page.replace("height: 278mm; border", "height: auto; border")
    if font:
        names = f"--head: {font} !important; --body: {font} !important; --mono: {font} !important;"
        page = page.replace("</style>", f":root {{ {names} }}</style>", 1)
    (folder / "r.html").write_text(page)
    subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
         f"--user-data-dir={folder / 'profile'}", f"--print-to-pdf={folder / 'r.pdf'}",
         (folder / "r.html").as_uri()], check=True, capture_output=True, timeout=90,
    )  # fmt: skip
    return len(re.findall(rb"/Type\s*/Page\b", (folder / "r.pdf").read_bytes()))


def fullest(with_lvef: bool) -> str:
    """More reasons, longer names, more faults and more steps than page 1 and 2 show."""
    kinds = [*executive.RANK, *executive.RANK]
    rows = [row(k, name) for k, name in enumerate(kinds)]
    reasons = [f"reason {k}: {'a long explanation of what was measured ' * 9}" for k in range(5)]
    found = material(rows, [trace(r["id"], "0") for r in rows], reasons)
    if with_lvef:
        sample = json.loads((ROOT / "examples/portfolio/esc_timer/attestation.json").read_text())
        keys = (*lvef.KEYS, "assertion_assurance_record")
        found.attestation |= {k: sample[k] for k in keys if k in sample}
        for criterion in sample["disposition_basis"]["criteria"]:
            if criterion["set_by"] == "policy":  # these have the longest steps
                criterion["result"] = lvef.INCOMPLETE
                criterion["measured"] = "1234 of 5678, and the other 4444 did not end in time " * 2
    return executive.render(found)


@pytest.mark.skipif(CHROME is None, reason="needs Chrome to print")
@pytest.mark.parametrize("paper", ["Letter", "A4"])
@pytest.mark.parametrize("font", FONTS)
@pytest.mark.parametrize("with_lvef", [True, False], ids=["LVEF", "before LVEF"])
def test_the_fullest_report_fits_on_two_pages(tmp_path, paper, font, with_lvef):
    page = fullest(with_lvef)
    assert ("Assessment dimensions" in page and "The assertions that pass" in page) is with_lvef
    steps = executive.MOST_STEPS if with_lvef else 0
    faults = min(executive.MOST, executive.MOST_ROWS - steps)
    assert (page.count('<tr class="step">'), page.count("<svg")) == (steps, faults)
    places = 2 * len(executive.RANK) - faults  # each place has two faults
    assert f"{places} more places with {2 * places} open faults are in REPORT.md" in page
    assert printed_pages(page, tmp_path, paper, FONTS[font]) == 2


@pytest.mark.skipif(CHROME is None, reason="needs Chrome to print")
def test_a_sheet_that_is_too_full_is_noticed(tmp_path):
    page = fullest(True).replace('<dl class="facts">', "<p>one more line</p>" * 30 + "<dl>", 1)
    assert printed_pages(page, tmp_path, "Letter") > 2


PUBLISHED = sorted(
    p.relative_to(ROOT).as_posix()
    for p in (*ROOT.glob("examples/portfolio/*/executive.html"),
              *ROOT.glob("benchmarks/**/executive_triage.html"))
)  # fmt: skip


@pytest.mark.skipif(CHROME is None, reason="needs Chrome to print")
@pytest.mark.parametrize("path", PUBLISHED)
def test_each_published_report_fits_on_two_pages(tmp_path, path):
    page = (ROOT / path).read_text()
    for font in ("", FONTS["DejaVu, the widest"]):
        assert printed_pages(page, tmp_path, "Letter", font) == 2
