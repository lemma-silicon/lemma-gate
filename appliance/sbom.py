"""What is in this appliance, and under which licences?

    python sbom.py --out-dir DIRECTORY     write sbom.cdx.json and THIRD_PARTY_LICENSES.md
    python sbom.py --compare FILE          compare the appliance with an sbom.cdx.json

It reads the image that it runs in, and no list that somebody wrote by hand:

- lemma-gate and its Python packages, from their installed metadata;
- each program of OSS CAD Suite, from the licence file that the suite has for it. That file names
  the repository, the commit and the text of the licence;
- the Python packages and shared libraries that the suite brings along;
- each Ubuntu package, from dpkg and its copyright file.

The result is CycloneDX 1.6. It has no time stamp, so the same image gives the same bytes. The
Ubuntu packages are not pinned by the Dockerfile. So an image that is built later can have newer
ones, and ``--compare`` names them without failing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
import uuid
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = Path("/opt/oss-cad-suite")
DOCS = Path("/usr/share/doc")
# What the default configuration of lemma-gate starts, or what is part of such a program.
CALLED = {"yosys", "yosys-slang-plugin", "sby", "verilator", "bitwuzla", "z3", "ric3", "python3"}
ROLE = "lemma-gate:role"
OURS, STARTED, PRESENT, SYSTEM = (
    "product", "started by lemma-gate", "in the image, not started by lemma-gate",
    "operating system",
)  # fmt: skip
# The licence file of the suite does not say everything here. This is what the project itself says.
KNOWN = {
    "verilator": ("LGPL-3.0-only OR Artistic-2.0", "Upstream offers both. The suite has the text "
                  "of the first."),
    "libftdi": ("LGPL-2.0-only AND GPL-2.0-only", "The library is under the first. Its C++ wrapper "
                "is under the second, with an exception for templates."),
    "imctk": ("Apache-2.0 OR MIT", "The user can choose."),
    "aiger": ("MIT AND BSD-3-Clause", "The second is for bliftoaig only."),
}  # fmt: skip
# The text of a GNU licence does not say whether a later version counts too. The name for it here
# is then no name of SPDX.
UNCLEAR = ("GPL-3.0", "LGPL-3.0", "LGPL-2.1", "GPL-2.0")
# (name, words that only this licence has). A file can hold several.
TEXTS = (
    ("LGPL-3.0", "gnu lesser general public license version 3, 29 june 2007"),
    ("GPL-3.0", "gnu general public license version 3, 29 june 2007"),
    ("LGPL-2.1", "gnu lesser general public license version 2.1"),
    ("GPL-2.0", "gnu general public license version 2, june 1991"),
    ("GPL-2.0-or-later", "either version 2 of the license, or (at your option) any later"),
    ("GPL-2.0-or-later", "spdx-license-identifier: gpl-2.0-or-later"),
    ("EPL-1.0", "eclipse public license - v 1.0"),
    ("EUPL-1.2", "european union public licence v. 1.2"),
    ("Apache-2.0", "apache license version 2.0"),
    ("PSF-2.0", "python software foundation license"),
    ("BSL-1.0", "boost software license, version 1.0"),
    ("BSD-3-Clause", "redistributions of source code must retain the above copyright notice, this "
     "list of conditions and the following disclaimer. 2. redistributions in binary form must "
     "reproduce the above copyright notice, this list of conditions and the following disclaimer "
     "in the documentation and/or other materials provided with the distribution. 3. neither"),
    ("BSD-2-Clause", "redistributions in binary form must reproduce the above copyright notice"),
    ("MIT", "permission is hereby granted, free of charge, to any person obtaining a copy"),
    ("ISC", "permission to use, copy, modify, and/or distribute this software for any purpose "
     "with or without fee is hereby granted"),
    ("MIT-Modern-Variant", "permission is hereby granted, without written agreement and without "
     "license or royalty fees, to use, copy, modify, and distribute"),
)  # fmt: skip


# ----------------------------------------------------------------------------- Licences


def licence_of(text: str) -> str:
    """The names of the licence texts in it, joined with AND, or "" if it has no known one."""
    words = " ".join(re.sub(r"[#*]", " ", text).lower().split())
    found = list(dict.fromkeys(name for name, sign in TEXTS if sign in words))
    if "BSD-3-Clause" in found and "BSD-2-Clause" in found:
        found.remove("BSD-2-Clause")  # its words are part of the longer one
    if set(found) & set(UNCLEAR):
        return found[0]  # LGPL 3 refers to the GPL, so its file has both texts
    return " AND ".join(found)


def licences(name: str) -> list[dict]:
    """In the form of CycloneDX: a name of SPDX, an expression, or a text in plain words."""
    if not name:
        return []
    if re.search(r" (AND|OR|WITH) ", name):
        return [{"expression": name}]
    if name not in UNCLEAR and any(name == known for known, _ in TEXTS):
        return [{"license": {"id": name}}]
    return [{"license": {"name": name}}]


def shown(component: dict) -> str:
    names = [e.get("expression") or e["license"].get("id") or e["license"]["name"]
             for e in component.get("licenses", [])]  # fmt: skip
    return ", ".join(names) or "not named"


# ----------------------------------------------------------------------------- The parts


def _component(kind: str, name: str, version: str, role: str, purl: str, licence: list[dict],
               note: str = "", **more: object) -> dict:  # fmt: skip
    properties = [{"name": ROLE, "value": role}]
    if note:
        properties.append({"name": "lemma-gate:note", "value": note})
    found = {"type": kind, "bom-ref": purl or f"{kind}:{name}@{version}", "name": name,
             "version": version}  # fmt: skip
    if licence:
        found["licenses"] = licence
    if purl:
        found["purl"] = purl
    return {**found, **more, "properties": properties}


def product(manifest: dict) -> dict:
    return _component(
        "application", "lemma-gate", manifest["release"], OURS,
        f"pkg:github/lemma-silicon/lemma-gate@v{manifest['release']}", licences("MIT"),
    )  # fmt: skip


def python_packages() -> list[dict]:
    """The packages beside lemma-gate in its own environment."""
    found = sorted(metadata.distributions(), key=lambda d: d.metadata["Name"].lower())
    return [
        _python_package(d, STARTED if d.metadata["Name"].lower() == "pyyaml" else PRESENT)
        for d in found
        if d.metadata["Name"] not in ("lemma-gate", "lemma_gate")
    ]


def _python_package(found: metadata.Distribution, role: str) -> dict:
    data, name = found.metadata, found.metadata["Name"]
    declared = data.get("License-Expression") or ""
    if not declared:
        kinds = [c.rpartition(" :: ")[2] for c in data.get_all("Classifier") or []
                 if c.startswith("License ::")]  # fmt: skip
        declared = ", ".join(kinds) or (data.get("License") or "").splitlines()[0:1]
        declared = declared if isinstance(declared, str) else "".join(declared)
    declared = "MIT" if declared == "MIT License" else declared
    purl = f"pkg:pypi/{re.sub(r'[-_.]+', '-', name).lower()}@{found.version}"
    return _component("library", name, found.version, role, purl, licences(declared))


_SOURCE = re.compile(r"^git (\S+) checkout revision ([0-9a-f]{7,40})", re.MULTILINE)
_PART = re.compile(r"^YosysHQ uses '([^']+)' to build '[^']+'\.", re.MULTILINE)
_RULE = re.compile(r"^={80}$", re.MULTILINE)


def suite_programs(suite: Path, manifest: dict) -> list[dict]:
    """One component for each licence file, with the sources that were built into it."""
    found = []
    release = manifest["oss_cad_suite"]["release"]
    for path in sorted((suite / "license").glob("LICENSE.*")):
        name, text = path.name.removeprefix("LICENSE."), path.read_text("utf-8", "replace")
        head, *parts = re.split(r"(?m)^(?=YosysHQ uses '[^']+' to build '[^']+'\.)", text)
        source = _SOURCE.search(head)
        url, revision = source.groups() if source else ("", release)
        licence, note = KNOWN.get(name) or (licence_of(_body(head)), "")
        role = STARTED if name in CALLED else PRESENT
        inside = []
        for part in parts:
            piece = _PART.match(part)[1]
            kind = licence_of(_body(part))
            if "public domain" in part.lower() and not kind:
                kind = "public domain"
            inside.append(_component("library", piece, "as built into " + name, role, "",
                                     licences(kind)))  # fmt: skip
            inside[-1]["bom-ref"] = f"library:{name}/{piece}"
        entry = _component(
            "application", name, revision, role, _purl(url, revision), licences(licence), note,
        )  # fmt: skip
        entry["bom-ref"] = f"suite:{name}@{revision}"
        if url:
            entry["externalReferences"] = [{"type": "vcs", "url": url}]
        if inside:
            entry["components"] = inside
        found.append(entry)
    return found


def _body(text: str) -> str:
    """The licence itself: what stands after the words 'following license'."""
    return _RULE.sub(" ", text.partition("following license")[2])


def _purl(url: str, revision: str) -> str:
    if match := re.fullmatch(r"https://github\.com/([^/]+)/(.+?)(?:\.git)?/?", url):
        return f"pkg:github/{match[1].lower()}/{match[2].lower()}@{revision}"
    name = url.rstrip("/").rpartition("/")[2]
    return f"pkg:generic/{name}@{revision}" if url else ""


def suite_python(suite: Path) -> list[dict]:
    """The Python packages that the suite brings along for its own programs."""
    folders = [str(p) for p in sorted(suite.glob("lib/python3*/site-packages"))]
    seen, found = set(), []
    for item in sorted(metadata.distributions(path=folders),
                       key=lambda d: (d.metadata["Name"] or "", d.version or "")):  # fmt: skip
        if not item.metadata["Name"] or (key := (item.metadata["Name"], item.version)) in seen:
            continue
        seen.add(key)
        entry = _python_package(item, PRESENT)
        entry["bom-ref"] = f"suite:{entry['bom-ref']}"
        found.append(entry)
    return found


def suite_libraries(suite: Path) -> list[dict]:
    """Shared libraries of the suite. It has no licence file for them, and this says so."""
    note = "OSS CAD Suite ships this library and has no licence file for it."
    found = []
    for path in sorted((suite / "lib").glob("*")):
        if not re.search(r"\.(so(\.[\d.]+)?|dylib)$", path.name) or path.is_symlink():
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        found.append(_component(
            "library", path.name, digest[:12], PRESENT, "", [], note,
            hashes=[{"alg": "SHA-256", "content": digest}],
        ))  # fmt: skip
        found[-1]["bom-ref"] = f"suite:lib/{path.name}"
    return found


def system_packages() -> list[dict]:
    try:
        rows = subprocess.run(
            ["dpkg-query", "-W", "-f", "${Package}\t${Version}\t${Architecture}\n"],
            capture_output=True, text=True, check=True,
        ).stdout.splitlines()  # fmt: skip
    except FileNotFoundError:
        return []
    found = []
    for name, version, arch in (row.split("\t") for row in sorted(rows)):
        purl = (
            f"pkg:deb/ubuntu/{name}@{version.replace(':', '%3A').replace('+', '%2B')}?arch={arch}"
        )
        found.append(_component("library", name, version, SYSTEM, purl, _debian(name)))
    return found


def _debian(package: str, docs: Path = DOCS) -> list[dict]:
    """The licence names in the copyright file of a package, if it is in the format for machines.

    In another file a line can begin with "License:" too, and then a sentence follows.
    """
    path = docs / package / "copyright"
    if not path.is_file():
        return []
    text = path.read_text("utf-8", "replace")
    names = sorted({n.strip() for n in re.findall(r"^License:[ \t]*(\S.*)$", text, re.MULTILINE)})
    if not names or not re.search(r"^Format(-Specification)?:", text, re.MULTILINE):
        names = [f"see {path}"]
    return [{"license": {"name": name[:120]}} for name in names]


# -------------------------------------------------------------------------- The document


def build(manifest: dict, suite: Path = SUITE) -> dict:
    parts = [*python_packages(), *suite_programs(suite, manifest), *suite_python(suite),
             *suite_libraries(suite), *system_packages()]  # fmt: skip
    machine = {"x86_64": "linux-x64", "aarch64": "linux-arm64"}.get(platform.machine(), "")
    pinned = manifest["binaries"].get(machine, {}) if sys.platform == "linux" else {}
    main = product(manifest)
    container = {
        "type": "container", "bom-ref": "appliance", "name": "lemma-gate-appliance",
        "version": manifest["release"],
        "properties": [
            {"name": "lemma-gate:base_image", "value": manifest["base_image"]},
            {"name": "lemma-gate:platform", "value": machine or platform.machine()},
            {"name": "lemma-gate:oss_cad_suite", "value": manifest["oss_cad_suite"]["release"]},
            *({"name": f"lemma-gate:sha256:{n}", "value": v} for n, v in sorted(pinned.items())),
        ],
    }  # fmt: skip
    needed = [p["bom-ref"] for p in parts if _role(p) == STARTED]
    body = {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {
            "component": container,
            "tools": {"components": [{"type": "application", "name": "appliance/sbom.py",
                                      "version": manifest["release"]}]},
        },
        "components": [main, *parts],
        "dependencies": [
            {"ref": "appliance", "dependsOn": [main["bom-ref"], *(p["bom-ref"] for p in parts)]},
            {"ref": main["bom-ref"], "dependsOn": needed},
        ],
    }  # fmt: skip
    # The number of the document comes from its content, so the same image gives the same file.
    number = uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(body, sort_keys=True))
    return {"$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
            "serialNumber": f"urn:uuid:{number}", **body}  # fmt: skip


def platform_of(bom: dict) -> str:
    """The platform of the image that a bill is about, or ""."""
    parts = bom.get("metadata", {}).get("component", {}).get("properties", [])
    return next((p["value"] for p in parts if p["name"] == "lemma-gate:platform"), "")


def _role(component: dict) -> str:
    return next(p["value"] for p in component["properties"] if p["name"] == ROLE)


def inventory(bom: dict) -> str:
    """The same content for a person who reviews licences."""
    parts = bom["components"]
    facts = {p["name"]: p["value"] for p in bom["metadata"]["component"]["properties"]}
    lines = [
        "# Third-party licences",
        "",
        f"This is the inventory of the lemma-gate appliance {parts[0]['version']}, on "
        f"{facts['lemma-gate:platform']}. `appliance/sbom.py` made it from the image itself, "
        "together with `sbom.cdx.json`, which has every commit, version and hash. It is an "
        "inventory and no legal advice.",
        "",
        "## 1. lemma-gate itself",
        "",
        "The command `lemma-gate` and all code in this repository except the marked third-party "
        "files under `benchmarks/` are under the **MIT licence**, see `LICENSE`. If you install "
        "it with pip, you get this code and PyYAML, and nothing else from the lists below.",
        "",
        "lemma-gate starts the tools below as separate programs and reads their output. It "
        "changes none of them. One of them ends up in a program of its own: Verilator turns the "
        "design into C++, and the simulation that the compiler builds from it on your machine "
        "holds the runtime library of Verilator and that of the compiler.",
        "",
        "## 2. Programs that lemma-gate starts",
        "",
        *_table(parts, STARTED),
        "",
        "Built into them:",
        "",
        *(f"- {p['name']}: " + ", ".join(f"{c['name']} ({shown(c)})" for c in p["components"])
          for p in parts if _role(p) == STARTED and p.get("components")),
        "",
        "## 3. In the image, not started by lemma-gate",
        "",
        "OSS CAD Suite is one archive with many programs. The image leaves out what belongs to "
        "place and route, VHDL and waveform viewers. The rest below is there and is not used by "
        "the default configuration. Some of it is under the GPL. Who passes the image on passes "
        "these programs on too.",
        "",
        *_table(parts, PRESENT),
        "",
    ]  # fmt: skip
    silent = [p for p in parts if p["bom-ref"].startswith("suite:lib/")]
    lines += [
        f"The suite also has {len(silent)} shared libraries without a licence file. "
        "`sbom.cdx.json` lists each with its SHA-256 and says that its licence is not named.",
        "",
        "## 4. Ubuntu packages",
        "",
        f"The base image is `{facts['lemma-gate:base_image']}`. The names are those of the "
        "copyright file that each package has in `/usr/share/doc`. Their versions are not pinned "
        "by the Dockerfile, so an image that you build yourself can have newer ones.",
        "",
        "| Package | Version | Licences in its copyright file |",
        "| --- | --- | --- |",
        *(f"| {p['name']} | {p['version']} | {_cell(shown(p))} |"
          for p in parts if _role(p) == SYSTEM),
        "",
        "## Check it",
        "",
        "```sh",
        "docker run --rm --network none --entrypoint /opt/lemma-gate/bin/python lemma-gate \\",
        "  /opt/lemma-gate/appliance/sbom.py --compare /opt/lemma-gate/appliance/sbom.cdx.json",
        "```",
        "",
    ]  # fmt: skip
    return "\n".join(lines)


def _table(parts: list[dict], role: str) -> list[str]:
    rows = ["| Component | Version or commit | Licence | Source |", "| --- | --- | --- | --- |"]
    for p in parts:
        if _role(p) != role or p["bom-ref"].startswith("suite:lib/"):
            continue
        source = next((r["url"] for r in p.get("externalReferences", [])), p.get("purl", ""))
        note = next((" " + x["value"] for x in p["properties"] if x["name"].endswith(":note")), "")
        rows.append(
            f"| {p['name']} | `{p['version'][:12]}` | {_cell(shown(p))}.{note} | {source} |"
        )
    return rows


def _cell(text: str) -> str:
    text = text.replace("|", "\\|")
    return text if len(text) <= 160 else text[:159] + "\N{HORIZONTAL ELLIPSIS}"


# ------------------------------------------------------------------------------ Compare


def differences(recorded: dict, actual: dict) -> tuple[list[str], list[str]]:
    """(what must not differ, what can differ because nothing pins it)"""
    hard, soft = [], []
    old, new = ({(_role(c), c["name"]): c for c in bom["components"]} for bom in (recorded, actual))
    for key in sorted(old.keys() | new.keys()):
        was, now = (one[key]["version"] if key in one else "absent" for one in (old, new))
        if was != now:
            free = key[0] == SYSTEM or (key[1] in ("PyYAML", "pip"))
            (soft if free else hard).append(f"{key[1]}: {was} -> {now}")
        elif shown(old[key]) != shown(new[key]):
            hard.append(f"{key[1]}: the licence was {shown(old[key])}, now {shown(new[key])}")
    return hard, soft


def main() -> int:
    parser = argparse.ArgumentParser(description="The software and licences of this appliance.")
    parser.add_argument("--manifest", type=Path, default=HERE / "APPLIANCE_MANIFEST.json")
    parser.add_argument("--suite", type=Path, default=SUITE, help="where OSS CAD Suite is")
    parser.add_argument("--out-dir", type=Path, help="write both files there")
    parser.add_argument("--compare", type=Path, metavar="FILE", help="an sbom.cdx.json")
    args = parser.parse_args()
    if not (args.suite / "license").is_dir():
        print(f"sbom.py: error: there is no OSS CAD Suite in {args.suite}", file=sys.stderr)
        return 2
    bom = build(json.loads(args.manifest.read_text(encoding="utf-8")), args.suite)
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        text = json.dumps(bom, indent=1, ensure_ascii=False) + "\n"
        (args.out_dir / "sbom.cdx.json").write_text(text, encoding="utf-8")
        (args.out_dir / "THIRD_PARTY_LICENSES.md").write_text(inventory(bom), encoding="utf-8")
    print(f"{len(bom['components'])} components, {bom['serialNumber']}")
    if not args.compare:
        return 0
    recorded = json.loads(args.compare.read_text(encoding="utf-8"))
    if platform_of(recorded) != platform_of(bom):
        print(f"sbom.py: error: {args.compare} is about {platform_of(recorded)}, and this is "
              f"{platform_of(bom)}", file=sys.stderr)  # fmt: skip
        return 2
    hard, soft = differences(recorded, bom)
    for line in soft:
        print(f"newer or older, and not pinned: {line}")
    for line in hard:
        print(f"DIFFERENT: {line}")
    print("sbom: different" if hard else "sbom: the pinned components are the recorded ones")
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
