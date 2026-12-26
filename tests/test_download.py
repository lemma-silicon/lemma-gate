"""The pinned files of the benchmarks: a busy server is waited for, and a wrong file is refused."""

import hashlib
import importlib.util
import urllib.error
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "benchmarks" / "download.py"
FILES = {"rtl/a.sv": b"module a; endmodule\n", "rtl/b.sv": b"module b; endmodule\n"}
WANTED = {name: hashlib.sha256(data).hexdigest() for name, data in FILES.items()}


class Server:
    """Stands in for the file server. ``refuses`` are the numbers of the requests that fail."""

    def __init__(self, refuses=(), code=503, files=FILES):
        self.refuses, self.code, self.files, self.asked = refuses, code, files, 0

    def __call__(self, url, timeout):
        self.asked += 1
        if self.asked in self.refuses:
            raise urllib.error.HTTPError(url, self.code, "refused", None, None)
        data = next(data for name, data in self.files.items() if url.endswith(name))
        return Reply(data)


class Reply:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return self.data


@pytest.fixture
def download(monkeypatch):
    spec = importlib.util.spec_from_file_location("benchmark_download", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.waited = []
    monkeypatch.setattr(module.time, "sleep", module.waited.append)
    monkeypatch.setattr(module, "_from_git", lambda *_: {})
    return module


def test_what_the_server_refuses_is_taken_through_git(download, monkeypatch, tmp_path):
    asked = []

    def git(repository, commit, names):
        asked.append((repository, commit, names))
        return {name: FILES[name] for name in names}

    monkeypatch.setattr(download.urllib.request, "urlopen", Server(refuses={2}))
    monkeypatch.setattr(download, "_from_git", git)
    download.files("owner/repo", "c0ffee", WANTED, tmp_path)
    assert {name: (tmp_path / name).read_bytes() for name in FILES} == FILES
    assert asked == [("owner/repo", "c0ffee", ["rtl/b.sv"])]
    assert not any(download.waited)


def test_a_busy_server_is_asked_again_and_only_for_what_is_missing(download, monkeypatch, tmp_path):
    server = Server(refuses={2, 3}, code=429)
    monkeypatch.setattr(download.urllib.request, "urlopen", server)
    download.files("owner/repo", "c0ffee", WANTED, tmp_path)
    assert server.asked == 4  # a, b refused, b refused, b
    assert [w for w in download.waited if w] == list(download.WAITS[1:3])
    download.files("owner/repo", "c0ffee", WANTED, tmp_path)
    assert server.asked == 4  # the files are there


def test_a_server_that_never_answers_ends_with_a_reason(download, monkeypatch, tmp_path):
    monkeypatch.setattr(download.urllib.request, "urlopen", Server(refuses=range(100)))
    with pytest.raises(download.Refused, match="2 files of owner/repo are missing"):
        download.files("owner/repo", "c0ffee", WANTED, tmp_path)


def test_a_file_that_does_not_exist_is_not_asked_for_again(download, monkeypatch, tmp_path):
    server = Server(refuses={1}, code=404)
    monkeypatch.setattr(download.urllib.request, "urlopen", server)
    with pytest.raises(urllib.error.HTTPError):
        download.files("owner/repo", "c0ffee", WANTED, tmp_path)
    assert server.asked == 1


def test_a_file_with_other_content_is_refused_and_not_kept(download, monkeypatch, tmp_path):
    other = {**FILES, "rtl/a.sv": b"module changed; endmodule\n"}
    monkeypatch.setattr(download.urllib.request, "urlopen", Server(files=other))
    with pytest.raises(SystemExit, match=r"rtl/a\.sv: the content does not match"):
        download.files("owner/repo", "c0ffee", WANTED, tmp_path)
    assert not (tmp_path / "rtl/a.sv").exists()
