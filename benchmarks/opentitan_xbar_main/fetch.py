#!/usr/bin/env python3
"""Download the OpenTitan files of this benchmark at the pinned commit.

Every file is checked against the SHA-256 in manifest.json before it is used.
The files are Copyright lowRISC contributors, Apache-2.0. They are not part of
this repository.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import download  # noqa: E402


def fetch(target: Path) -> None:
    manifest = json.loads((HERE / "manifest.json").read_text())
    download.files("lowRISC/opentitan", manifest["commit"], manifest["files_sha256"], target)
    print(f"{len(manifest['files_sha256'])} files of commit {manifest['commit'][:12]} are ready")


if __name__ == "__main__":
    fetch(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "opentitan")
