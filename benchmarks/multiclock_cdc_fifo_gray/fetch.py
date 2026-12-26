#!/usr/bin/env python3
"""Download the pulp-platform files of this benchmark at the pinned commits.

Every file is checked against the SHA-256 in manifest.json before it is used.
The files are Copyright ETH Zurich and University of Bologna, Solderpad Hardware
License 0.51. They are not part of this repository.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import download  # noqa: E402


def fetch(target: Path) -> None:
    """Each source of the manifest goes to a folder of its own below ``target``."""
    for source in json.loads((HERE / "manifest.json").read_text())["sources"]:
        where = source["repository"].removeprefix("https://github.com/")
        wanted = source["files_sha256"]
        download.files(where, source["commit"], wanted, target / source["folder"])
        print(f"{len(wanted)} files of {where} at {source['commit'][:12]} are ready", flush=True)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
