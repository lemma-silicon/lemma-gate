"""The badge, the in-toto predicate and the last line of the reports: none says more than the
record."""

import hashlib
import json
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

from lemma_gate import action_plan, badge, executive, html_report
from lemma_gate.cli import main
from lemma_gate.interop import Evidence, InteropError, intoto

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "tests/data/lvef_2_0/axil_regs.json"
OLD = ROOT / "benchmarks/opentitan_rv_timer/attestation.json"
LINE = (
    "Want an engineer to review these surviving faults with your team? Schedule a 30-minute "
    "walkthrough at lemmasilicon.dev/engagements.html."
)


def test_the_badge_shows_the_disposition_with_its_open_points(certified_record):
    text = badge.svg(json.dumps(certified_record).encode())
    root = ElementTree.fromstring(text)
    shown = [e.text for e in root.iter("{http://www.w3.org/2000/svg}text")]
    assert shown == ["LVEF 2.0", "Conditional (0 blocking, 1 advisory) · 100 % certified, held-out"]
    assert badge.COLORS["CONDITIONAL"] in text
    assert "http" not in text.replace("http://www.w3.org/2000/svg", "")


@pytest.mark.parametrize(
    ("rate", "shown"), [(1.0, "100 %"), (0.99996, "99.9 %"), (0.9688, "96.8 %"), (0.0, "0 %")]
)
def test_a_rate_is_never_rounded_up(certified_record, rate, shown):
    certified_record["stages"]["mutation"]["held_out"]["certified_kill_rate"] = rate
    assert f"· {shown} certified" in badge.words(certified_record)


@pytest.mark.parametrize("word", ["INCOMPLETE", "INCONCLUSIVE", "NOT_ASSESSED", "UNSUPPORTED"])
def test_a_run_without_a_judgement_is_grey(certified_record, word):
    certified_record["disposition"] = word
    text = badge.svg(json.dumps(certified_record).encode())
    assert badge.OTHER in text and not any(c in text for c in badge.COLORS.values())


def test_the_command_writes_the_badge_with_its_link(tmp_path, capsys):
    out, link = tmp_path / "badge.svg", "https://github.com/acme/chip/attestations/7"
    assert main(["badge", "--attestation", str(RECORD), "--out", str(out), "--link", link]) == 0
    assert f"[![What this suite catches]({out.as_posix()})]({link})" in capsys.readouterr().out
    text = out.read_text()
    assert f'<a href="{link}">' in text
    assert hashlib.sha256(RECORD.read_bytes()).hexdigest() in text


@pytest.mark.parametrize("link", ["javascript:alert(1)", "http://x.dev", 'https://x.dev/"onload='])
def test_a_link_that_is_no_https_address_is_refused(tmp_path, capsys, link):
    out = tmp_path / "badge.svg"
    assert main(["badge", "--attestation", str(RECORD), "--out", str(out), "--link", link]) == 2
    assert "https://" in capsys.readouterr().err and not out.exists()


def test_an_older_attestation_has_no_badge(tmp_path, capsys):
    out = tmp_path / "badge.svg"
    assert main(["badge", "--attestation", str(OLD), "--out", str(out)]) == 2
    assert "no LVEF record" in capsys.readouterr().err


# ------------------------------------------------------------------------ in-toto


def test_the_predicate_says_what_the_record_says(certified_record):
    found = intoto.predicate(Evidence.read(RECORD))
    held_out = certified_record["stages"]["mutation"]["held_out"]
    assert found["disposition"] == certified_record["disposition"]
    assert found["kill_rates"]["held_out"]["certified_kill_rate"] == held_out["certified_kill_rate"]
    assert found["digests"]["record"] == certified_record["attestation_sha256"]
    assert found["open_points"] and all(p["severity"] for p in found["open_points"])
    assert found["decision_support"] == certified_record["decision_support"]
    assert intoto.TYPE in (ROOT / ".github/workflows/ci.yml").read_text()


def test_a_record_that_somebody_changed_gets_no_predicate(tmp_path, certified_record):
    certified_record["disposition"] = "CRITERIA_MET"
    path = tmp_path / "attestation.json"
    path.write_text(json.dumps(certified_record))
    with pytest.raises(InteropError, match="was changed"):
        Evidence.read(path)


# --------------------------------------------------------------------- The last line


@pytest.mark.parametrize("kind", [html_report, executive])
def test_each_page_ends_with_one_offer_if_a_fault_survived(kind, tmp_path):
    out = tmp_path / "page.html"
    kind.write(RECORD, out)
    page = out.read_text()
    assert page.count("30-minute") == 1
    assert LINE in page and "href" not in page


def test_there_is_no_offer_if_no_fault_survived(certified_record):
    for split in ("tuning", "held_out"):
        for row in certified_record["stages"]["mutation"][split]["mutants"]:
            row["class"] = "KILLED"
    assert action_plan.walkthrough(certified_record) == ""
