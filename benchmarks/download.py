"""Get the pinned files of a public repository. Each one has to have the recorded SHA-256.

CI runs a dozen jobs at once from addresses that it shares with others, and the file server of
GitHub then refuses some requests (429 or 503). So whatever it does not give is taken through git,
which asks for all files together. If neither answers, both are asked again later. Where a file
came from does not matter, because its hash decides.
"""

import hashlib
import http.client
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

WAITS = (0, 10, 60, 180, 420)  # seconds before each round


class Refused(Exception):
    """This source does not give the files now."""


def _from_the_file_server(repository: str, commit: str, names: list[str]) -> dict[str, bytes]:
    found = {}
    for name in names:
        url = f"https://raw.githubusercontent.com/{repository}/{commit}/{name}"
        try:
            with urllib.request.urlopen(url, timeout=60) as reply:
                found[name] = reply.read()
        except (OSError, http.client.HTTPException) as error:
            code = getattr(error, "code", 500)
            if code < 500 and code != 429:
                raise  # for example 404: asking again does not help
            print(f"the file server refuses: {error}", file=sys.stderr, flush=True)
            break
    return found


def _from_git(repository: str, commit: str, names: list[str]) -> dict[str, bytes]:
    quiet = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    with tempfile.TemporaryDirectory(prefix="fetch-") as folder:
        try:
            for words in (
                ["init", "-q"],
                ["remote", "add", "origin", f"https://github.com/{repository}"],
                ["fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit],
                ["checkout", "-q", commit, "--", *names],
            ):
                subprocess.run(["git", *words], cwd=folder, env=quiet, check=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as error:
            print(f"git does not get the files: {error}", file=sys.stderr, flush=True)
            return {}
        return {name: (Path(folder) / name).read_bytes() for name in names}


def files(repository: str, commit: str, wanted: dict[str, str], target: Path) -> None:
    """Put each file of ``wanted``, which is {name: SHA-256}, below ``target``."""

    def missing() -> list[str]:
        return [n for n, expected in wanted.items() if _digest(target / n) != expected]

    for wait in WAITS:
        for source in (_from_the_file_server, _from_git):
            left = missing()
            if not left:
                return
            time.sleep(wait if source is _from_the_file_server else 0)
            for name, data in source(repository, commit, left).items():
                if hashlib.sha256(data).hexdigest() != wanted[name]:
                    sys.exit(f"{repository}/{name}: the content does not match manifest.json")
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                (target / name).write_bytes(data)
    if left := missing():
        raise Refused(f"{len(left)} files of {repository} are missing, for example {left[0]}")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""
