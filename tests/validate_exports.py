"""Check a directory that ``lemma-gate export`` wrote against the schemas of its formats.

    python tests/validate_exports.py dist

CI runs this on the results of the air-gapped script and of the benchmarks.
"""

import hashlib
import json
import sys
from pathlib import Path

import jsonschema
import xmlschema

SCHEMAS = Path(__file__).resolve().parent / "schemas"
KIT = ("vcs_check.sh", "xcelium_check.sh", "questa_formal.do", "jasper_check.tcl")


def validate(folder: Path) -> str:
    """One line about the content, or an exception."""
    log = json.loads((folder / "lemma-gate.sarif").read_text(encoding="utf-8"))
    schema = json.loads((SCHEMAS / "sarif-2.1.0.json").read_text(encoding="utf-8"))
    jsonschema.Draft7Validator(schema).validate(log)
    for name, xsd in (("junit.xml", "junit-10.xsd"), ("ucis_bridge.xml", "ucis.xsd")):
        xmlschema.XMLSchema(str(SCHEMAS / xsd)).validate(str(folder / name))
    tree = json.loads((folder / "ucis_bridge.json").read_text(encoding="utf-8"))
    manifest = json.loads((folder / "commercial_kit" / "MANIFEST.json").read_text(encoding="utf-8"))
    for name, expected in manifest["files_sha256"].items():
        data = (folder / "commercial_kit" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == expected, name
    assert set(KIT) < set(manifest["files_sha256"])
    results = log["runs"][0]["results"]
    verdict = log["runs"][0]["properties"]["verdict"]
    assert tree["verdict"] == verdict
    parsers = ", ".join(f"{n} {p['status']}" for n, p in manifest["parsers"].items())
    return (
        f"{folder}: verdict {verdict}, {len(results)} SARIF results, "
        f"{len(tree['assertions'])} properties in UCIS, kit: {parsers}"
    )


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(validate(Path(name)))
