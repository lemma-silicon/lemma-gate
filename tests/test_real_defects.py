"""Suites against bugs that really happened."""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from lemma_gate import real_defects
from lemma_gate.config import ConfigError, load

ROOT = Path(__file__).resolve().parents[1] / "benchmarks/real_defects"
ENTRIES = real_defects.read(ROOT / "defects.yaml")


@pytest.mark.parametrize("entry", ENTRIES, ids=[e["id"] for e in ENTRIES])
def test_each_defect_names_its_source_and_has_a_licence(entry):
    assert entry["upstream"].startswith("https://github.com/")
    texts = [(ROOT / entry[s]["file"]).read_text() for s in ("fixed", "defective")]
    assert texts[0] != texts[1]
    project = entry["upstream"].rsplit("/", 1)[1]
    assert (ROOT / "licenses").is_dir() and list((ROOT / "licenses").glob(f"{project}.*"))
    head = " ".join(texts[0].split()[:260])
    assert ("Solderpad" if entry["license"].startswith("SHL") else "Permission is hereby") in head
    fault = real_defects.as_fault(load(ROOT / entry["config"]), entry, ROOT)
    assert fault.apply(texts[0]) == texts[1]


def test_a_file_that_somebody_changed_stops_the_run(tmp_path):
    copy = tmp_path / "real_defects"
    shutil.copytree(ROOT, copy)
    path = copy / ENTRIES[0]["defective"]["file"]
    path.write_text(path.read_text() + "\n")
    with pytest.raises(ConfigError, match="is not the defective file of"):
        real_defects.read(copy / "defects.yaml")


@pytest.mark.parametrize(
    ("change", "said"),
    [({"commit": "7f38705"}, "full commit id"), ({"note": "x"}, "needs exactly")],
)
def test_an_entry_has_to_be_complete(tmp_path, change, said):
    raw = yaml.safe_load((ROOT / "defects.yaml").read_text())
    raw["defects"][0] |= change
    path = tmp_path / "defects.yaml"
    path.write_text(yaml.safe_dump(raw))
    with pytest.raises(ConfigError, match=said):
        real_defects.read(path)


def test_the_recall_counts_only_what_an_assertion_found():
    kinds = ["KILLED", "KILLED_LATE", "CERTIFIED_ESCAPE", "ASSUMPTION_MASKED", "UNDECIDED_EFFORT",
             "PROVEN_EQUIVALENT_DESIGN", real_defects.REFUSED]  # fmt: skip
    found = real_defects.recall([{"historical_defect": {"class": k}} for k in kinds])
    assert (found["found"], found["of"], found["undecided"]) == (2, 5, 1)
    assert (found["not_visible"], found["refused_by_front_end"]) == (1, 1)
    assert "not a sample" in found["basis"]


@pytest.mark.eda
def test_a_suite_finds_a_defect_and_a_weaker_one_does_not(tmp_path):
    entry = next(e for e in ENTRIES if e["id"] == "fifo_v3")
    copy = tmp_path / "real_defects"
    shutil.copytree(ROOT, copy)
    config = load(copy / entry["config"])
    found = real_defects.meet(config, entry, copy, tmp_path / "full")
    assert found["found"] and found["assertions"] == ["a_falls_through"]
    sva = config.sva[0]
    text = sva.read_text()
    first = text.index("  a_falls_through:")
    sva.write_text(text[:first] + text[text.index("  // ---", first) :])
    missed = real_defects.meet(config, entry, copy, tmp_path / "weak")
    assert (missed["class"], missed["found"]) == ("CERTIFIED_ESCAPE", False)


@pytest.mark.eda
def test_a_file_that_the_front_end_refuses_is_counted_apart(tmp_path):
    done = real_defects.run(ROOT / "defects.yaml", tmp_path / "out", 1, "delta_counter", False)
    found = done["defects"][0]["historical_defect"]
    assert found["class"] == real_defects.REFUSED and "polarity" in found["front_end"]
    assert done["recall"]["of"] == 0 and done["recall"]["refused_by_front_end"] == 1
    assert json.dumps(done)


def row(name: str, digest: str, killed: int = 3, stopped: int = 0) -> dict:
    planted = {"held_out": {"killed": killed, "of": 5}, "cross_host_sha256": digest}
    if stopped:
        planted[real_defects.CLOCK] = stopped
    return {"id": name, "planted_faults": planted, "historical_defect": {"found": True}}


def test_a_digest_counts_unless_the_clock_stopped_a_check():
    """The clock excuses the digest of its own grade, and nothing else."""

    def same(found: list, recorded: list) -> tuple:
        return real_defects.same({"defects": found}, {"defects": recorded})

    assert same([row("a", "1")], [row("a", "1")]) == (True, [])
    assert same([row("a", "1")], [row("a", "2")]) == (False, [])
    assert same([row("a", "1", stopped=2)], [row("a", "2")]) == (True, ["a"])
    assert same([row("a", "1")], [row("a", "2", stopped=2)]) == (True, ["a"])
    assert same([row("a", "1", 4, stopped=2)], [row("a", "2")]) == (False, ["a"])
    both = [row("a", "1", stopped=2), row("b", "1")], [row("a", "2"), row("b", "2")]
    assert same(*both) == (False, ["a"])
