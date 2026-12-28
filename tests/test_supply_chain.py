"""The SBOM, the licence list, the offline lifecycle test and its record."""

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from records import PUBLISHED
from referencing import Registry, Resource

from lemma_gate import __version__

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "appliance"
SCHEMAS = ROOT / "tests/schemas"
MANIFEST = json.loads((FOLDER / "APPLIANCE_MANIFEST.json").read_text())
SCRIPT = FOLDER / "test_offline_lifecycle.sh"
PAGES = sorted(p for name in ("benchmarks", "examples") for p in (ROOT / name).rglob("*.html"))


def _module(name: str):
    sys.path.insert(0, str(FOLDER))
    try:
        spec = importlib.util.spec_from_file_location(name, FOLDER / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(FOLDER))
    return module


sbom, lifecycle = _module("sbom"), _module("lifecycle")


@pytest.fixture(scope="module")
def bom() -> dict:
    return json.loads((FOLDER / "sbom.cdx.json").read_text())


def validator() -> jsonschema.Draft7Validator:
    """The official schema of CycloneDX 1.6, with the two files that it refers to."""
    named = {n: json.loads((SCHEMAS / f"{n}.schema.json").read_text())
             for n in ("bom-1.6", "jsf-0.82", "spdx")}  # fmt: skip
    registry = Registry().with_resources(
        (data["$id"], Resource.from_contents(data)) for data in named.values()
    )
    return jsonschema.Draft7Validator(named["bom-1.6"], registry=registry)


def parts(bom: dict) -> dict[str, dict]:
    return {c["bom-ref"]: c for c in bom["components"]}


def named(bom: dict, name: str) -> dict:
    """The program of the suite with this name."""
    return next(c for r, c in parts(bom).items() if r.startswith(f"suite:{name}@"))


# ------------------------------------------------------------------------- The SBOM


def test_the_sbom_is_valid_for_cyclonedx_and_has_no_duplicate(bom):
    problems = [e.message[:200] for e in validator().iter_errors(bom)]
    assert not problems and bom["specVersion"] == "1.6"
    refs = [c["bom-ref"] for c in bom["components"]]
    assert len(refs) == len(set(refs)) > 100
    listed = next(d for d in bom["dependencies"] if d["ref"] == "appliance")
    assert set(listed["dependsOn"]) == set(refs)


def test_the_schema_check_can_fail(bom):
    assert list(validator().iter_errors({**bom, "specVersion": 1.6}))
    assert list(validator().iter_errors({**bom, "components": [{"name": "x"}]}))


def test_the_sbom_is_that_of_this_release_and_of_the_pinned_image(bom):
    image = bom["metadata"]["component"]
    facts = {p["name"].removeprefix("lemma-gate:"): p["value"] for p in image["properties"]}
    assert image["version"] == PUBLISHED and facts["platform"] == "linux-x64"
    assert facts["base_image"] == MANIFEST["base_image"]
    assert facts["oss_cad_suite"] == MANIFEST["oss_cad_suite"]["release"]
    pinned = {k.removeprefix("sha256:"): v for k, v in facts.items() if k.startswith("sha256:")}
    listed = MANIFEST["binaries"]["linux-x64"]
    if __version__ != PUBLISHED:  # the candidate uses more of the same archive
        listed = {name: digest for name, digest in listed.items() if name in pinned}
    assert pinned == listed


def test_lemma_gate_is_mit_and_each_tool_has_its_own_licence(bom):
    product = bom["components"][0]
    assert product["name"] == "lemma-gate" and sbom.shown(product) == "MIT"
    assert "MIT License" in (ROOT / "LICENSE").read_text()
    wanted = {"yosys": "ISC", "verilator": "LGPL-3.0-only OR Artistic-2.0", "bitwuzla": "MIT",
              "z3": "MIT", "sby": "ISC"}  # fmt: skip
    for name, licence in wanted.items():
        assert sbom.shown(named(bom, name)) == licence, name
    slang = json.dumps(named(bom, "yosys-slang-plugin"))
    assert re.search(r'"name": "[^"]*slang[^"]*"', slang) and '"id": "MIT"' in slang
    called = next(d for d in bom["dependencies"] if d["ref"] == product["bom-ref"])["dependsOn"]
    for name in wanted:
        assert named(bom, name)["bom-ref"] in called


def test_a_licence_that_nobody_names_is_not_guessed(bom):
    silent = [c for r, c in parts(bom).items() if r.startswith("suite:lib/")]
    for part in silent:
        assert "licenses" not in part and len(part["hashes"][0]["content"]) == 64
        assert any("no licence file" in p["value"] for p in part["properties"])
    assert sbom.licence_of("All rights reserved.") == "" and sbom.licences("") == []


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Permission is hereby granted, free of charge, to any person obtaining a copy", "MIT"),
        ("Permission to use, copy, modify, and/or distribute this software for any purpose\n"
         "with or without fee is hereby granted", "ISC"),
        ("GNU LESSER GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n"
         "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007", "LGPL-3.0"),
        ("EUROPEAN UNION PUBLIC LICENCE v. 1.2\nEUPL (c) the European Union", "EUPL-1.2"),
    ],
)  # fmt: skip
def test_a_licence_is_known_by_its_words(text, found):
    assert sbom.licence_of(text) == found


def test_a_sentence_in_a_copyright_file_is_no_licence_name(tmp_path):
    machine = "Format: https://www.debian.org/doc/\n\nLicense: GPL-2+\n text\n\nLicense: Expat\n"
    prose = "This package was put together by\n\nLicense: By obtaining, using, and/or copying\n"
    for name, text in (("one", machine), ("two", prose)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "copyright").write_text(text)
    names = {n: [e["license"]["name"] for e in sbom._debian(n, tmp_path)] for n in ("one", "two")}
    assert names["one"] == ["Expat", "GPL-2+"]
    assert len(names["two"]) == 1 and names["two"][0].startswith("see /")
    assert sbom._debian("three", tmp_path) == []


def test_the_licence_list_is_the_same_content_for_a_person(bom):
    text = (FOLDER / "THIRD_PARTY_LICENSES.md").read_text()
    assert text == sbom.inventory(bom)
    ours, theirs = text.split("## 2. Programs that lemma-gate starts")
    assert "**MIT licence**" in ours and "separate programs" in ours
    for name in ("yosys", "verilator", "bitwuzla", "z3", "sby"):
        assert f"| {name} |" in theirs and f"| {name} |" not in ours


def test_a_comparison_names_a_pinned_change_and_tolerates_an_unpinned_one(bom):
    assert sbom.differences(bom, bom) == ([], [])
    other = json.loads(json.dumps(bom))
    changed = named(other, "yosys")
    changed["version"] = "0" * 40
    package = next(c for c in other["components"] if sbom._role(c) == sbom.SYSTEM)
    package["version"] = "9999"
    hard, soft = sbom.differences(bom, other)
    assert len(hard) == 1 and hard[0].startswith("yosys: ")
    assert len(soft) == 1 and soft[0].endswith("-> 9999")


# ------------------------------------------------------------------- Pages without a network


@pytest.mark.parametrize("path", PAGES, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_published_page_loads_anything(path):
    text = path.read_text()
    page = lifecycle.Page(text)
    assert page.outside == [] and not lifecycle.CALLS.findall(text)
    assert "default-src 'none'" in page.policy
    assert not [t for t in page.links if t.startswith("//") or re.match(r"(?!#)[a-z]+:", t)]
    for link in page.links:
        inside = link.startswith("#") and link[1:] in page.ids
        assert inside or (path.parent / link.partition("#")[0]).is_file(), link


@pytest.mark.parametrize(
    "bad",
    ['<img src="https://example.com/a.png">', '<link rel="stylesheet" href="a.css">',
     '<style>@import "a.css";</style>', "<style>@font-face { src: url(a.woff) }</style>",
     '<p style="background: url(//example.com/x)">', '<iframe srcdoc="x"></iframe>',
     '<script src="a.js"></script>'],
)  # fmt: skip
def test_the_check_of_a_page_can_fail(bad):
    assert lifecycle.Page(bad).outside


@pytest.mark.parametrize("bad", ['fetch("/x")', "new WebSocket(a)", "new XMLHttpRequest()"])
def test_a_script_that_calls_out_is_noticed(bad):
    assert lifecycle.CALLS.search(bad)


# ----------------------------------------------------------------------- The lifecycle


def test_the_container_of_the_lifecycle_test_has_no_network():
    text = SCRIPT.read_text()
    for word in ("--network none", "--read-only", "--cap-drop ALL", "--pull never",
                 "no-new-privileges"):  # fmt: skip
        assert word in text
    assert os.access(SCRIPT, os.X_OK)
    assert subprocess.run(["sh", "-n", str(SCRIPT)], check=False).returncode == 0


@pytest.mark.parametrize("words", [[], ["--local"], ["--image", "a", "b"]])
def test_a_wrong_call_of_the_lifecycle_test_is_an_error(words):
    done = subprocess.run([str(SCRIPT), *words], capture_output=True, text=True, check=False)
    assert done.returncode == 2 and "usage" in done.stderr


def test_the_lifecycle_test_never_writes_into_a_folder_that_is_there(tmp_path):
    done = subprocess.run([str(SCRIPT), "--local", str(tmp_path)], capture_output=True, text=True,
                          check=False)  # fmt: skip
    assert done.returncode == 2 and "exists" in done.stderr and not list(tmp_path.iterdir())


@pytest.mark.parametrize("failing", [False, True])
def test_a_record_says_what_failed_and_what_was_not_checked(tmp_path, failing):
    checks = [
        {"phase": "Install", "check": "no network", "ok": True, "seen": "none"},
        {"phase": "Install", "check": "the SBOM", "ok": None, "seen": "another | place"},
        {"phase": "Upgrade", "check": "same result", "ok": not failing, "seen": "x"},
    ]
    (tmp_path / "results.json").write_text(
        json.dumps({"release": "1.2.3", "tools": {"z3": "4"}, "checks": checks})
    )
    done = subprocess.run(
        [sys.executable, str(FOLDER / "lifecycle.py"), "record", "--out", str(tmp_path),
         "--record", str(tmp_path / "R.md"), "--date", "2026-12-26", "--host", "h",
         "--image", "i"], capture_output=True, text=True, check=False,
    )  # fmt: skip
    text = (tmp_path / "R.md").read_text()
    assert done.returncode == int(failing), done.stderr
    assert ("**FAIL**" in text) == ("**FAILS**" in text) == failing
    # The browser is the second check that was not made here.
    assert f"{1 if failing else 2} checks hold, {int(failing)} fail, 2 not made" in text
    assert "another \\| place" in text and "2026-12-26" in text


def test_the_published_record_is_a_dated_pass_of_this_release_in_a_container():
    text = (FOLDER / "OFFLINE_VALIDATION_RECORD.md").read_text()
    head = re.search(r"^\*\*PASS\*\*, lemma-gate (\S+), (\d{4}-\d{2}-\d{2})$", text, re.M)
    assert head and head[1] == PUBLISHED
    assert "--network none" in text and "**FAILS**" not in text
    if __version__ == PUBLISHED:
        digests = [MANIFEST["self_check"], *MANIFEST["differs_on"].values()]
        assert sum(d["cross_host_sha256"] in text for d in digests) == 1
    for phase in (lifecycle.INSTALL, lifecycle.FIRST, lifecycle.VIEW, lifecycle.UPGRADE,
                  lifecycle.ROLLBACK):  # fmt: skip
        assert f"## {phase}\n" in text
    assert str(Path.home().name) not in text
