"""lemma-gate portfolio: every module that is planned is on the page, and nothing is averaged."""

import re
import shutil

import pytest
import yaml
from records import MISSED, OLDER, SAMPLE, load, sealed, violated, with_faults, without_version

from lemma_gate import compare, html_report, lvef, portfolio
from lemma_gate.cli import main
from lemma_gate.report import DIGEST
from lemma_gate.report import text as record_text

RECORD = SAMPLE / "axil_regs/attestation.json"


@pytest.fixture
def made(tmp_path):
    """Write a manifest with these modules, and return its title, its modules and the page."""

    def make(*modules: dict, **files: dict) -> tuple[list[portfolio.Module], list[str], str]:
        shutil.copyfile(RECORD, tmp_path / "met.json")
        for name, record in files.items():
            (tmp_path / f"{name}.json").write_text(record_text(record))
        path = tmp_path / "portfolio.yaml"
        path.write_text(yaml.safe_dump({"version": 1, "name": "Chip", "modules": list(modules)}))
        title, found, notes = portfolio.collect(path, tmp_path / "page.html")
        return found, notes, portfolio.render(title, found, notes)

    return make


def bars(page: str, title: str) -> dict[str, int]:
    part = page.split(f"<h2>{title}</h2>")[1].split("</table>")[0]
    rows = re.findall(r'<th scope="row">(.*?)</th>.*?<td class="number">(\d+)</td>', part)
    return {name: int(n) for name, n in rows}


def tiles(page: str) -> dict[str, int]:
    return {name: int(n) for name, n in re.findall(r"<dt>([\w ]+)</dt><dd>(\d+)<small>", page)}


def test_modules_without_a_record_stay_in_the_denominator(made):
    _, _, page = made(
        {"name": "a", "attestation": "met.json"}, {"name": "b", "planned": "2027-03"},
        {"name": "c", "planned": "tape-out 2", "owner": "Team C"},
    )  # fmt: skip
    assert tiles(page) == {"Modules planned": 3, "Assessed": 1, "Not assessed": 2,
                           "Review accepted": 0}  # fmt: skip
    shown = bars(page, "Dispositions")
    assert list(shown) == [d.replace("_", " ") for d in lvef.DISPOSITIONS]
    assert shown["CRITERIA MET"] == 1 and shown["NOT ASSESSED"] == 2 and sum(shown.values()) == 3
    assert sum(bars(page, "Review").values()) == 3
    assert sum(bars(page, "Comparison with the baseline").values()) == 3
    assert "Team C" in page and "tape-out 2" in page and page.count("No record yet.") == 2


def test_each_disposition_is_counted_where_it_belongs(made):
    modules, _, page = made(
        {"name": "met", "attestation": "met.json"}, {"name": "low", "attestation": "low.json"},
        {"name": "false", "attestation": "false.json"}, {"name": "old", "attestation": "old.json"},
        low=with_faults(load(), MISSED, 8), false=violated(load()),
        old=compare.read(next(p for p in OLDER if p.name == "attestation.json")),
    )  # fmt: skip
    assert bars(page, "Dispositions")["REVIEW REQUIRED"] == 2
    old = modules[-1]
    assert not old.assessed and "before LVEF 1.0" in old.state
    assert "The verdict of its gate is" in page


def test_there_is_no_average_and_no_total_score(made):
    _, _, page = made({"name": "a", "attestation": "met.json"}, {"name": "b"})
    assert "There is no average over the modules and no total score" in page
    assert not re.search(r"(?i)average (?:rate|effectiveness)|overall|grade [A-F]\b", page)


def test_a_review_belongs_to_one_record(made):
    digest = load()[DIGEST]
    signed = {"status": "ACCEPTED", "by": "R. Reviewer", "date": "2026-12-26"}
    modules, _, page = made(
        {"name": "a", "attestation": "met.json", "review": {**signed, "record": digest[:12]}},
        {"name": "b", "attestation": "met.json", "review": {**signed, "record": "0" * 12}},
        {"name": "c", "attestation": "met.json", "review": {"status": "IN_REVIEW"}},
        {"name": "d", "review": {**signed, "record": digest}},
    )  # fmt: skip
    assert [m.review for m in modules] == ["ACCEPTED", "OUTDATED", "IN_REVIEW", "NOT_REVIEWED"]
    assert tiles(page)["Review accepted"] == 1


def test_a_comparison_names_what_changed(made):
    other = load()
    other["tools"]["z3"] = "Z3 version 9.9.9"
    modules, _, page = made(
        {"name": "a", "attestation": "met.json", "baseline": "other.json"},
        {"name": "b", "attestation": "met.json"}, other=sealed(other),
    )  # fmt: skip
    assert [m.eligibility for m in modules] == [compare.CONDITIONAL, portfolio.NO_BASELINE]
    assert "Changes since the baseline" in page and "EDA tool versions" in page


def test_a_link_goes_to_the_report_beside_the_page(made, tmp_path):
    (tmp_path / "my reports").mkdir()
    (tmp_path / "my reports/a.html").write_text("x")
    _, notes, page = made(
        {"name": "a", "attestation": "met.json", "report": "my reports/a.html"},
        {"name": "b", "attestation": "met.json", "report": "gone.html"},
    )  # fmt: skip
    assert 'href="my%20reports/a.html"' in page and "gone.html" in notes[0]
    assert len(notes) == 1 and html_report.escape(notes[0]) in page
    links = re.findall(r'href="([^"]+)"', page)
    assert all(link.startswith("#module-") or link == "my%20reports/a.html" for link in links)
    for link in links:
        assert not link.startswith("#") or f'id="{link[1:]}"' in page


def test_a_name_cannot_put_markup_into_the_page(made):
    _, _, page = made({"name": "<script>alert(1)</script>", "note": "<img src=x>"})
    assert "<script" not in page and "<img" not in page and "&lt;script&gt;" in page


@pytest.mark.parametrize(
    ("raw", "said"),
    [
        ({"modules": [{"name": "a"}]}, "version: 1"),
        ({"version": 1, "modules": []}, "must list every module"),
        ({"version": 1, "modules": [{"owner": "a"}]}, "needs a 'name'"),
        ({"version": 1, "modules": [{"name": "a"}, {"name": "a"}]}, "twice"),
        ({"version": 1, "modules": [{"name": "a", "score": 5}]}, "unknown settings: score"),
        ({"version": 1, "modules": [{"name": "a", "report": "x"}]}, "needs an 'attestation'"),
        ({"version": 1, "modules": [{"name": "a", "review": {"status": "OK"}}]}, "must be one of"),
        ({"version": 1, "modules": [{"name": "a", "review": {"status": "ACCEPTED"}}]},
         "needs 'by', 'date' and 'record'"),
        ({"version": 1, "modules": [{"name": "a", "attestation": "gone.json"}]}, "cannot read"),
    ],
)  # fmt: skip
def test_a_wrong_manifest_is_an_error_and_writes_no_page(tmp_path, capsys, raw, said):
    path, out = tmp_path / "portfolio.yaml", tmp_path / "page.html"
    path.write_text(yaml.safe_dump(raw))
    assert main(["portfolio", "--manifest", str(path), "--out", str(out)]) == 2
    assert said in capsys.readouterr().err and not out.exists()


def test_the_published_sample_is_made_from_its_records(tmp_path, capsys):
    """The page and both reports of each module are those that this release writes. Only the name
    of the release can be another one."""
    out = SAMPLE / "portfolio_report.html"
    title, modules, notes = portfolio.collect(SAMPLE / "portfolio.yaml", out)
    drawn = portfolio.render(title, modules, notes)
    assert without_version(drawn) == without_version(out.read_text()) and not notes
    graded = [m for m in modules if m.record and lvef.is_record(m.record)]
    planned = [m for m in modules if not m.record]
    assert len(graded) >= 3 and planned and len(modules) > len(graded)
    assert {m.eligibility for m in modules} > {compare.DIRECT, compare.INSUFFICIENT}
    for module in graded:
        folder = SAMPLE / module.entry.name
        for words, name in (([], "report.html"), (["--executive"], "executive.html")):
            again = tmp_path / name
            assert main(["report", *words, "--attestation", str(folder / "attestation.json"),
                         "--out", str(again)]) == 0  # fmt: skip
            both = [without_version(p.read_text()) for p in (again, folder / name)]
            assert both[0] == both[1], folder / name
    # What is only planned says so in the manifest too.
    assert all("not a real" in m.entry.note or "sample" in m.entry.note.lower() for m in planned)
