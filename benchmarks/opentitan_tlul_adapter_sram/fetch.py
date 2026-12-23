#!/usr/bin/env python3
"""Download the OpenTitan files of this benchmark at the pinned commit.

Every file is checked against the SHA-256 in manifest.json before it is used.
The files are Copyright lowRISC contributors, Apache-2.0. They are not part of
this repository.
"""

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fetch(target: Path) -> None:
    manifest = json.loads((HERE / "manifest.json").read_text())
    base = f"https://raw.githubusercontent.com/lowRISC/opentitan/{manifest['commit']}/"
    for name, expected in manifest["files_sha256"].items():
        path = target / name
        data = path.read_bytes() if path.is_file() else b""
        if hashlib.sha256(data).hexdigest() != expected:
            with urllib.request.urlopen(base + name, timeout=60) as reply:
                data = reply.read()
            if hashlib.sha256(data).hexdigest() != expected:
                sys.exit(f"{name}: the content does not match manifest.json")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print(f"{len(manifest['files_sha256'])} files of commit {manifest['commit'][:12]} are ready")


if __name__ == "__main__":
    fetch(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "opentitan")
