#!/usr/bin/env python3
"""Download the pulp-platform files of this benchmark at the pinned commits.

Every file is checked against the SHA-256 in manifest.json before it is used.
The files are Copyright ETH Zurich and University of Bologna, Solderpad Hardware
License 0.51. They are not part of this repository.
"""

import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


def download(url: str) -> bytes:
    """The file. A server that is busy is asked again, for up to 20 minutes."""
    for wait in (5, 20, 60, 120, 300, 600, 0):
        try:
            with urllib.request.urlopen(url, timeout=60) as reply:
                return reply.read()
        except (urllib.error.URLError, TimeoutError) as error:
            code = getattr(error, "code", 500)
            if not wait or (code < 500 and code != 429):
                raise
            time.sleep(wait)
    raise AssertionError("not reached")


def fetch(target: Path) -> None:
    """Each source of the manifest goes to a folder of its own below ``target``."""
    for source in json.loads((HERE / "manifest.json").read_text())["sources"]:
        where = source["repository"].removeprefix("https://github.com/")
        base = f"https://raw.githubusercontent.com/{where}/{source['commit']}/"
        for name, expected in source["files_sha256"].items():
            path = target / source["folder"] / name
            data = path.read_bytes() if path.is_file() else b""
            if hashlib.sha256(data).hexdigest() != expected:
                data = download(base + name)
                if hashlib.sha256(data).hexdigest() != expected:
                    sys.exit(f"{where}/{name}: the content does not match manifest.json")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        count = len(source["files_sha256"])
        print(f"{count} files of {where} at {source['commit'][:12]} are ready", flush=True)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
