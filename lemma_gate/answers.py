"""Answers of the solvers that another machine, or an earlier run, has found.

The proofs for a large design take longer than one job of a CI service may run. So several machines
can share them, see shares.py. Each writes what its solvers said into a folder. The last run is a
complete one: it makes every question itself, from the sources, and looks up the answer. If an
answer is not there, the solver is started. So a missing answer costs time and changes nothing.

An answer belongs to the exact question. Its name is the SHA-256 of the SBY job, of the content of
every file that the job reads, and of the versions of the tools. What is kept is what SBY printed
and the small files of its folder, and they are read again as if SBY had just ended. An answer that
no machine can repeat is not kept: a solver that was stopped from outside, or without memory.

Whoever can write to the folder can write answers. So it has to come from a place that is trusted
as much as the solvers are, for example an earlier job of the same CI run.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import shutil
import tarfile
import tempfile
import threading
import zlib
from collections.abc import Callable
from pathlib import Path

MACHINES = "machines"  # what each machine measured, see meter.py
OUTPUT = "sby_output.txt"  # in an answer: what SBY printed


class Store:
    def __init__(self, folder: Path, versions: Callable[[str], str]):
        """``versions`` gives the versions of the tools that a job uses, from its text."""
        self.folder = folder.resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self._versions = versions
        self._lock = threading.Lock()
        self.found, self.kept = 0, 0

    def _file(self, job: str, cwd: Path) -> Path:
        text = (cwd / f"{job}.sby").read_text(encoding="utf-8")
        whole = hashlib.sha256(json.dumps([text, self._versions(text)]).encode())
        for path in inputs(text):
            whole.update(hashlib.sha256((cwd / path).read_bytes()).digest())
        return self.folder / f"{whole.hexdigest()}.tar.gz"

    def recall(self, job: str, cwd: Path) -> str | None:
        """What SBY printed for this question, with its folder in place, or None."""
        file = self._file(job, cwd)
        if not file.is_file():
            return None
        folder = cwd / job
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        if not _unpack(file, folder):
            shutil.rmtree(folder)
            file.unlink(missing_ok=True)
            return None
        (folder / f"{Path(job).name}.xml").unlink(missing_ok=True)
        if (report := folder / "report.xml").is_file():  # SBY names it like the job
            report.rename(folder / f"{folder.name}.xml")
        with self._lock:
            self.found += 1
        return (folder / OUTPUT).read_text(encoding="utf-8")

    def keep(self, job: str, cwd: Path, output: str) -> None:
        file, folder = self._file(job, cwd), cwd / job
        handle, name = tempfile.mkstemp(dir=self.folder, suffix=".part")
        with os.fdopen(handle, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as packed:
            for path in sorted(p for p in folder.rglob("*") if p.is_file()):
                inside = path.relative_to(folder)
                if _is_read_later(inside):
                    own = "report.xml" if inside.name == f"{folder.name}.xml" else str(inside)
                    packed.add(path, own)
            text = output.encode()
            entry = tarfile.TarInfo(OUTPUT)
            entry.size = len(text)
            packed.addfile(entry, io.BytesIO(text))
        Path(name).replace(file)
        with self._lock:
            self.kept += 1

    # ------------------------------------------------------------------ What each machine measured

    def write_machine(self, name: str, measured: dict) -> None:
        folder = self.folder / MACHINES
        folder.mkdir(exist_ok=True)
        part = folder / f"{name}.part"
        part.write_text(json.dumps(measured) + "\n", encoding="utf-8")
        part.replace(folder / f"{name}.json")

    def machines(self) -> list[dict]:
        files = sorted((self.folder / MACHINES).glob("*.json"))
        return [json.loads(p.read_text(encoding="utf-8")) for p in files]


def _unpack(file: Path, folder: Path) -> bool:
    """False if the file is damaged, for example because two downloads wrote it at the same time.
    The solver then has to answer again. What SBY printed is the last entry, and the checksum of
    the whole file comes after it."""
    try:
        whole = gzip.decompress(file.read_bytes())
    except (gzip.BadGzipFile, EOFError, zlib.error):
        return False
    try:
        with tarfile.open(fileobj=io.BytesIO(whole)) as packed:
            packed.extractall(folder, filter="data")
    except tarfile.TarError:
        return False
    return (folder / OUTPUT).is_file()


def inputs(text: str) -> list[str]:
    """The files that an SBY job reads, in the order of its section ``files``."""
    _, _, rest = text.partition("[files]\n")
    lines = rest.partition("\n[")[0].splitlines()
    return [line.split()[-1] for line in lines if line.strip()]


def _is_read_later(inside: Path) -> bool:
    """Not the copies of the sources and the netlists: they are large, and a job makes them again.
    The names of the outputs of a model (.ywa) are needed to read the log of a proof."""
    if inside.parts[0] == "src":
        return False
    return inside.parts[0] != "model" or inside.suffix == ".ywa"


STORE: Store | None = None


def use(folder: Path | None, versions: Callable[[str], str]) -> None:
    global STORE
    STORE = Store(folder, versions) if folder else None
