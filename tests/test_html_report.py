"""lemma-gate report: one file that shows one attestation, and loads nothing."""

import json
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import pytest

from lemma_gate import html_report
from lemma_gate.classes import CLASSES, CLASSES_1_0, OPERATOR, TEMPORAL
from lemma_gate.cli import main
from lemma_gate.html_report import CYCLE, HEAD, ROW, TALL, ReportError, Trace, waveform
from lemma_gate.report import DIGEST, digest

RV_TIMER = Path(__file__).resolve().parent.parent / "benchmarks" / "opentitan_rv_timer"
WITNESS = {
    "first_cycle": 0,
    "differs_in_cycle": 2,
    "inputs": {"rst_n": "0 1 1 1", "valid": "0 1 0 0", "data": "00 a5 a5 00", "tied": "0 0 0 0"},
    "golden_outputs": {"alert": "0 0 1 0", "q": "00 00 a5 a5", "idle": "1 1 1 1"},
    "mutant_outputs": {"alert": "0 0 0 1", "q": "00 00 5a xx"},
}


def attestation(**mutation) -> dict:
    """A small one with every fault class, and a survivor."""

    def row(name, kind, outcome, **more):
        return {"id": name, "file": "rtl/dut.sv", "line": 7, "column": 1, "operator": "guard",
                "original": "a < b", "replacement": "</script><b>", "fault_class": kind,
                "class": outcome, "killed_by": [],
                "outcome": "killed" if outcome == "KILLED" else "survived", **more}  # fmt: skip

    def score(*rows):
        def count(rows):
            classes = [r["class"] for r in rows]
            return {
                "total": len(rows), "killed": classes.count("KILLED"),
                "proven_equivalent": classes.count("PROVEN_EQUIVALENT"),
                "survived_real": classes.count("SURVIVED_REAL"),
                "equiv_undecided": classes.count("EQUIV_UNDECIDED"),
            }  # fmt: skip

        kinds = {r["fault_class"] for r in rows}
        parts = {k: count([r for r in rows if r["fault_class"] == k]) for k in kinds}
        return {**count(rows), "threshold": 0.85, "mutants": rows, "by_fault_class": parts}

    tuning = [row(f"t{i}", kind, "KILLED") for i, kind in enumerate(CLASSES)]
    tuning.append(row("equal", TEMPORAL, "PROVEN_EQUIVALENT"))
    held_out = [row("h0", OPERATOR, "KILLED"), row("real", TEMPORAL, "SURVIVED_REAL")]
    data = {
        "schema": "lemma-gate/attestation/v2", "verdict": "FAIL", "top": "dut",
        "failed_stages": ["mutation"], "limits": ["One limit."],
        "tools": {"lemma-gate": "0.5.0", "yosys": "Yosys 1"},
        "source": {"git_commit": "c" * 40, "git_dirty": False, "files_sha256": {}},
        "stages": {
            "soundness": {"status": "PASS", "assertions": {"a_one": "PASS"}, "reasons": []},
            "mutation": {"status": "FAIL", "reasons": ["held-out is low"],
                         "fault_classes": list(CLASSES), "tuning": score(*tuning),
                         "held_out": score(*held_out), **mutation},
        },
    }  # fmt: skip
    return {**data, DIGEST: digest(data)}


@pytest.fixture
def folder(tmp_path):
    def make(data=None, **files) -> Path:
        (tmp_path / "attestation.json").write_text(json.dumps(data or attestation()))
        for name, value in files.items():
            (tmp_path / f"{name}.json").write_text(json.dumps(value))
        return tmp_path / "attestation.json"

    return make


def survivor(name="real") -> dict:
    return {"clock": "ck", "widths": {"alert": 1, "valid": 1, "rst_n": 1, "data": 8, "q": 8},
            "witnesses": [{"id": name, "split": "held_out", **WITNESS}]}  # fmt: skip


def bugs(**change) -> dict:
    found = {"id": "bug_01", "title": "Late <alert>", "detected": True, "assertion": "a_alert",
             "failed_assertions": ["a_alert", "a_other"], "cycle": 2, "trace": WITNESS}  # fmt: skip
    missed = {"id": "bug_02", "title": "Silent", "detected": False, "assertion": None,
              "failed_assertions": [], "cycle": None, "trace": None}  # fmt: skip
    return {"suite_sha256": "s", "clock": "ck", "bugs": [found, missed], **change}


class Page(HTMLParser):
    """The elements of a page with their attributes. It fails if an element is left open."""

    VOID = ("meta", "br", "rect", "path", "circle", "polyline")

    def __init__(self, text: str):
        super().__init__()
        self.found, self.open = [], []
        self.feed(text)
        assert self.open == []

    def handle_starttag(self, tag, attrs):
        self.found.append((tag, dict(attrs)))
        if tag not in self.VOID:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.found.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        assert self.open.pop() == tag

    def all(self, tag, **attrs):
        return [a for t, a in self.found if t == tag and attrs.items() <= a.items()]


def loads_nothing(text: str) -> None:
    """No element, style or script of the page can ask for another file."""
    page = Page(text)
    for tag, attrs in page.found:
        assert tag not in ("link", "img", "iframe", "object", "embed", "image", "use", "base")
        assert not {"src", "href", "xlink:href", "srcset", "data", "poster", "action"} & set(attrs)
        assert not any(name.startswith("on") for name in attrs)
    for word in ("://", "@import", "url(", "fetch(", "XMLHttpRequest", "WebSocket", "import("):
        assert word not in text, word
    (policy,) = page.all("meta", **{"http-equiv": "Content-Security-Policy"})
    assert policy["content"].startswith("default-src 'none'")


def drawings(text: str) -> list[ET.Element]:
    return [ET.fromstring(svg) for svg in re.findall(r"<svg.*?</svg>", text, re.S)]


# ----------------------------------------------------------------------- Waveforms


def trace(**change) -> Trace:
    return html_report._trace({**WITNESS, **change}, "group", "title", "note", "id", "mutant")


def test_a_witness_becomes_a_timing_diagram():
    svg, rows = waveform(trace(), "ck", {})
    names = [(name, kind) for name, kind, _ in rows]
    assert names == [("ck", "clock"), ("rst_n", "input"), ("valid", "input"), ("data", "input"),
                     ("alert", "golden"), ("alert", "other"), ("q", "golden"),
                     ("q", "other")]  # fmt: skip
    drawn = ET.fromstring(svg)
    assert drawn.get("viewBox") == f"0 0 {4 * CYCLE} {HEAD + 8 * ROW}"
    # The two cycles in which an output differs, and no other, are marked.
    marked = [r.get("x") for r in drawn.iter("rect") if r.get("class") == "w-differs"]
    assert marked == [str(2 * CYCLE), str(3 * CYCLE)]
    assert [t.text for t in drawn.iter("text") if t.get("class") == "w-cycle w-bad"] == ["2", "3"]
    # "valid" is low, high, low: a step up and a step down at the edges of cycle 1.
    lines = [p.get("d") for p in drawn.iter("path") if p.get("class") == "w-line w-input"]
    top = HEAD + 2 * ROW + (ROW - TALL) // 2
    low, high = top + TALL, top
    assert lines[1] == (f"M0 {low}H{CYCLE}V{high}H{2 * CYCLE}V{low}H{3 * CYCLE}H{4 * CYCLE}")
    # One rising edge for each cycle.
    (clock,) = [p.get("d") for p in drawn.iter("path") if p.get("class") == "w-line w-clock"]
    assert clock.count("M") == 4


def test_only_the_wrong_values_are_marked_as_wrong():
    drawn = ET.fromstring(waveform(trace(), "ck", {})[0])
    wrong = [p.get("d") for p in drawn.iter("path") if "w-wrong" in p.get("class")]
    assert len(wrong) == 4  # alert and q, in cycles 2 and 3
    top = HEAD + 5 * ROW + (ROW - TALL) // 2
    assert wrong[0] == f"M{2 * CYCLE} {top + TALL}V{top + TALL}H{3 * CYCLE}"
    assert wrong[1] == f"M{3 * CYCLE} {top + TALL}V{top}H{4 * CYCLE}"  # with its edge
    values = [t.text for t in drawn.iter("text") if t.get("class") == "w-value w-bad"]
    assert values == ["5a", "xx"]
    # Equal neighbours are one shape: 00, a5 (two cycles), 00.
    buses = [t for t in drawn.iter("text") if t.get("class") == "w-value"]
    assert [t.text for t in buses[:3]] == ["00", "a5", "00"]
    assert buses[1].get("data-room") == str(2 * CYCLE)


def test_the_width_says_what_is_a_level_and_long_values_are_cut():
    wide = {**WITNESS["inputs"], "valid": "0 1 0 0", "data": " ".join(["0" * 20] * 3 + ["1" * 20])}
    drawn = ET.fromstring(waveform(trace(inputs=wide), "ck", {"valid": 2})[0])
    texts = [t for t in drawn.iter("text") if t.get("class") == "w-value"]
    assert [t.text for t in texts[:3]] == ["0", "1", "0"]  # two bits: a bus
    assert texts[4].text.endswith("\N{HORIZONTAL ELLIPSIS}")
    assert texts[4].get("data-full") == "1" * 20


def test_a_trace_that_does_not_fit_together_is_refused():
    with pytest.raises(ReportError, match="same length"):
        trace(inputs={"valid": "0 1"})
    with pytest.raises(ReportError, match="does not have"):
        trace(mutant_outputs={"other": "0 0 0 1"})


# ---------------------------------------------------------------------------- Page


def test_the_page_is_complete_and_loads_nothing(folder):
    text = html_report.render(html_report.collect(folder(witnesses=survivor(), bug_hunt=bugs())))
    loads_nothing(text)
    page = Page(text)
    assert [a["id"] for a in page.all("section")] == [
        "verdict", "bugs", "waveforms", "rounds", "faults", "limits"
    ]  # fmt: skip
    assert len(page.all("figure")) == 2 and len(drawings(text)) == 2
    assert "Survivors of the final suite: Sealed held-out" in text
    assert "a_alert fails in cycle 2, with 1 other." in text and "missed" in text
    assert "1 of 2" in text and 'class="fail"' in text and "c" * 40 in text
    # Text from the files is text on the page.
    assert "Late &lt;alert&gt;" in text and "Late <alert>" not in text
    assert "&lt;/script&gt;&lt;b&gt;" in text and "</script><b>" not in text
    blocks = re.findall(r'<script type="application/json" class="values">(.*?)</script>', text)
    values = {(r["name"], r["tag"]): r["values"] for r in json.loads(blocks[0])}
    assert values["q", "golden"] == ["00", "00", "a5", "a5"]
    assert values["q", "defect"] == ["00", "00", "5a", "xx"]
    assert "Clean-room run" not in text


def test_the_matrix_shows_each_class_in_both_splits(folder):
    text = html_report.render(html_report.collect(folder()))
    body = text[text.index('id="matrix"') : text.index("</table>", text.index('id="matrix"'))]
    rows = re.findall(r"<tr>(<th scope=\"row\">.*?)</tr>", body)
    cells = [re.findall(r"<td[^>]*>([^<]*)", row) for row in rows]
    assert len(rows) == len(CLASSES) + 1
    assert cells[0] == ["1", "0", "0", "0", "100.0%", "1", "0", "0", "0", "100.0%"]
    assert cells[1] == ["1", "1", "0", "0", "100.0%", "0", "0", "1", "0", "0.0%"]
    assert cells[2][5:] == ["none in this split"]
    assert cells[-1] == ["12", "1", "0", "0", "100.0%", "1", "0", "1", "0", "50.0%"]
    assert "1 mutants count as gaps" in text


def test_files_of_another_result_are_refused(folder, tmp_path, capsys):
    changed = {**attestation(), "verdict": "PASS"}
    assert main(["report", "--attestation", str(folder(changed)), "--out", "x.html"]) == 2
    assert "does not have its digest" in capsys.readouterr().err
    with pytest.raises(ReportError, match="not a survivor"):
        html_report.collect(folder(witnesses=survivor("t0")))
    (tmp_path / "witnesses.json").unlink()
    grade = {"grade": {"attestation_sha256": "0" * 64}}
    with pytest.raises(ReportError, match="another attestation"):
        html_report.collect(folder(evidence=grade))
    (tmp_path / "evidence.json").unlink()
    other = attestation(status="PASS")
    with pytest.raises(ReportError, match="another result"):
        html_report.collect(folder(attestation_x64_linux=other))
    assert main(["report", "--attestation", str(tmp_path / "none.json")]) == 2


# ------------------------------------------------- A published benchmark, as it is


def test_the_report_of_rv_timer(tmp_path):
    out = tmp_path / "report.html"
    command = ["report", "--attestation", str(RV_TIMER / "attestation.json"), "--out", str(out)]
    assert main(command) == 0
    text = out.read_text(encoding="utf-8")
    loads_nothing(text)
    svgs = drawings(text)
    evidence = json.loads((RV_TIMER / "evidence.json").read_text())
    # 16 mutants survived round 1. Round 2 noticed them all, but lost 13 others with the
    # assertions that were false.
    traces = [s for s in svgs if s.get("class") == "plot"]
    assert len(traces) == 16 + 13
    assert all(any(r.get("class") == "w-differs" for r in s.iter("rect")) for s in traces)
    for words in ("✓</span> PASS", "Clean-room run", "claude-opus-5-6, effort xhigh, no fallback",
                  "cdb8a911a5b8535ed117a976dc0082cd5f70e8033c320696bc66697d08903148",
                  evidence["preregistration"]["commit"], "97.5%", "88.6%", "78 of 80",
                  "22 not proven in time", "6 false on the design"):  # fmt: skip
        assert words in text, words
    assert "78.9%" in text and "79.0%" not in text  # 105 / 133, rounded once
    assert text.count("not made in this run") == 2 * (len(CLASSES_1_0) - 1)
    (chart,) = [s for s in svgs if s.get("id") == "convergence"]
    counts = [t.text for t in chart.iter("text") if t.get("class") == "c-count"]
    assert counts == ["0", "22", "6", "0"]
    assert len([p for p in chart.iter("path") if p.get("class") == "c-bar"]) == 2
    line = next(p for p in chart.iter("polyline") if "c-effective" in p.get("class"))
    heights = [float(point.split(",")[1]) for point in line.get("points").split()]
    assert heights == sorted(heights, reverse=True) and len(heights) == 4  # it only rises
    main([*command[:-1], str(tmp_path / "again.html")])
    assert (tmp_path / "again.html").read_bytes() == out.read_bytes()


# --------------------------------------------------------------------- Large designs


def scaled(**top) -> dict:
    """The small attestation with everything that a scaled run adds."""
    data = attestation(
        threshold_basis="effective",
        coi={"targets": ["o"], "cell_reduction": 0.125, "mutants_before": 1285,
             "mutants_in_cone": 1000},
        sampling={"population_size": 1000, "sampled_size": 80},
    )  # fmt: skip
    for split, killed in (("tuning", 0.9), ("held_out", 0.5)):
        data["stages"]["mutation"][split]["confidence_intervals"] = {
            name: {"wilson_ci_95_low": killed - 0.25, "wilson_ci_95_high": killed + 0.0625}
            for name in ("raw", "effective")
        }
    data["design_scale"] = {
        "module_count": 17, "instance_count": 1433, "yosys_cell_count": 6078,
        "wire_count": 9000, "dff_count": 4553, "memory_bits": 1026, "port_bits": 6137,
    }  # fmt: skip
    del data[DIGEST]
    return {**data, DIGEST: digest(data), **top}


COST = {"peak_rss_mb": 851.2, "solver_p50_p95_max_s": [4.5, 21.25, 60.0], "solver_jobs": 1234,
        "mutants_per_minute": 3.5, "wall_s": 1830.0, "workers": 2}  # fmt: skip


def test_the_scale_panel_states_the_measured_numbers(folder):
    text = html_report.render(html_report.collect(folder(scaled(telemetry=COST))))
    loads_nothing(text)
    page = Page(text)
    assert "scale" in [a["id"] for a in page.all("section")]
    panel = text[text.index('<section id="scale">') :]
    panel = panel[: panel.index("</section>")]
    for words in ("6,078", "word-level, not gates", "4,553", "1,026 memory bits", "1,433 instances",
                  "\N{MINUS SIGN}12.5% cells", "1,000 of 1,285 mutants left",
                  "stratified sample of 1,000", "851 MB", "4.5 / 21.25 s",
                  "longest 60 s, 1,234 jobs", "2 workers, 30 min in total",
                  "in no digest"):  # fmt: skip
        assert words in panel, words


def test_the_intervals_are_drawn_where_their_numbers_are(folder):
    text = html_report.render(html_report.collect(folder(scaled(telemetry=COST))))
    (chart,) = [s for s in drawings(text) if s.get("id") == "intervals"]
    scale = {t.text: float(t.get("x")) for t in chart.iter("text") if t.get("class") == "c-label"}
    zero, one = scale["0%"], scale["100%"]
    shown = [t.text for t in chart.iter("text") if t.get("class") == "c-end"]
    lines = [p.get("d") for p in chart.iter("path") if "c-line" in p.get("class")]
    dots = [float(c.get("cx")) for c in chart.iter("circle")]
    assert len(shown) == len(lines) == len(dots) == 4
    for words, line, dot in zip(shown, lines, dots, strict=True):
        rate, low, high = (float(v) / 100 for v in re.findall(r"([\d.]+)%", words))
        start, end = re.match(r"M([\d.]+) [\d.]+H([\d.]+)", line).groups()
        for value, place in ((low, start), (high, end), (rate, dot)):
            assert abs(zero + value * (one - zero) - float(place)) < 0.3
    # One threshold mark for each split, on the row of the rate that it is compared with.
    assert len([p for p in chart.iter("path") if p.get("class") == "c-limit"]) == 2


def test_the_panel_is_there_only_for_scaled_runs(folder):
    assert 'id="scale"' not in html_report.render(html_report.collect(folder()))
    text = html_report.render(html_report.collect(folder(scaled())))
    assert 'id="scale"' in text and "Peak memory" not in text and "in no digest" not in text
