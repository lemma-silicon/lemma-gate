"""The offline life of an appliance: install, first report, viewing, upgrade, rollback.

    python lifecycle.py run --previous DIRECTORY --out DIRECTORY
    python lifecycle.py record --out DIRECTORY --date DATE --host TEXT --image TEXT [--archive SHA]

``run`` does the checks in a place without a network and writes results.json. ``record`` makes the
dated OFFLINE_VALIDATION_RECORD.md from it. test_offline_lifecycle.sh starts both.

``--previous`` holds the package lemma_gate of the release before this one, taken from its git
tag. It runs with the tools of this image, so both releases really read each other's files.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

import sbom
import selfcheck

HERE = Path(__file__).resolve().parent
INSTALL, FIRST, VIEW, UPGRADE, ROLLBACK, BROWSER = (
    "Install", "First report", "Offline viewing", "Upgrade", "Rollback", "Browser",
)  # fmt: skip
CALLS = re.compile(
    r"\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|import)\s*\("
)  # of a script, to another place
PAGES = ("report.html", "executive.html", "portfolio_report.html")
# Settings that the previous release does not know, in place of a line of the example.
NEWER = ("mutation:\n", "mutation:\n  method: certified\n")
# The same for a previous release that grades with the method of this one.
NEWER_SIMULATION = "simulation:\n  meta_chunk_size: 64\n"


class Checks:
    """Each check has a phase, a name, what was seen, and whether it holds."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, phase: str, name: str, ok: bool, seen: str) -> bool:
        self.rows.append({"phase": phase, "check": name, "ok": bool(ok), "seen": seen})
        print(f"{'ok  ' if ok else 'FAIL'}  {phase:<16} {name}: {seen}", flush=True)
        return bool(ok)


def gate(*words: object, code: Path | None = None) -> subprocess.CompletedProcess:
    """Run ``lemma-gate`` of this release, or of the one whose package is in ``code``."""
    environment = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    if code:
        environment["PYTHONPATH"] = str(code)
    return subprocess.run(
        [sys.executable, "-P", "-m", "lemma_gate", *map(str, words)],
        capture_output=True, text=True, env=environment, check=False,
    )  # fmt: skip


def last(done: subprocess.CompletedProcess) -> str:
    lines = (done.stderr.strip() or done.stdout.strip()).splitlines()
    return f"exit code {done.returncode}" + (f", {lines[-1][:140]}" if lines else "")


# ------------------------------------------------------------------------------- Phases


def install(checks: Checks, manifest: dict, any_network: bool) -> dict:
    """The checks before the first run. It returns the version that each tool reports."""
    off, text = selfcheck.network_is_off()
    checks.add(INSTALL, "no network", off or any_network, text)
    versions = {tool: selfcheck.version_of(tool) for tool in manifest["tools"]}
    wrong = [f"{t} is {v}" for t, v in versions.items() if v != manifest["tools"][t]]
    checks.add(INSTALL, "tool versions are those of the manifest", not wrong,
               "; ".join(wrong) or f"{len(versions)} tools")  # fmt: skip
    found = selfcheck.binaries(manifest)
    bad = [text for good, text in found if not good]
    seen = found[0][1] if len(found) == 1 else f"{len(found)} binaries"
    checks.add(INSTALL, "tool binaries have the SHA-256 of the manifest", not bad,
               "; ".join(bad) or seen)  # fmt: skip
    return versions


def bill(checks: Checks, manifest: dict, suite: Path) -> None:
    """Does the recorded SBOM still describe what is pinned in this image?"""
    path = HERE / "sbom.cdx.json"
    recorded = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    found = sbom.build(manifest, suite) if (suite / "license").is_dir() else {}
    platforms = [sbom.platform_of(b) for b in (recorded, found)]
    if not found or sys.platform != "linux" or platforms[0] != platforms[1]:
        why = f"the SBOM is that of the image for {platforms[0] or 'no platform'}"
        checks.rows.append({"phase": INSTALL, "check": "the SBOM", "ok": None,
                            "seen": f"not compared: {why}, and this is another place"})  # fmt: skip
        print(f"--    {INSTALL:<16} the SBOM: not compared, {why}", flush=True)
        return
    hard, soft = sbom.differences(recorded, found)
    seen = "; ".join(hard[:4]) or f"{len(recorded['components'])} components, {len(soft)} of the " \
        "unpinned ones have another version"  # fmt: skip
    checks.add(INSTALL, "the pinned components are those of sbom.cdx.json", not hard, seen)


def first_report(checks: Checks, manifest: dict, project: Path, out: Path) -> dict | None:
    began = time.monotonic()
    done = gate("check", "--config", project / "lemma.yaml", "--out", out / "run", "--jobs", 2,
                "--mode", "enforce")  # fmt: skip
    record = out / "run/attestation.json"
    # The example is conditional, and its policy does not accept that: a gate has to say so.
    code = manifest["self_check"]["enforce_exit_code"]
    if not checks.add(FIRST, f"the reference project is graded, and --mode enforce gives {code}",
                      done.returncode == code and record.is_file(), last(done)):  # fmt: skip
        return None
    data = json.loads(record.read_text(encoding="utf-8"))
    made = [
        gate("report", "--attestation", record, "--out", out / "report.html"),
        gate("report", "--executive", "--attestation", record, "--out", out / "executive.html"),
    ]
    seconds = time.monotonic() - began
    wrong = [last(d) for d in made if d.returncode]
    checks.add(FIRST, "time from the config to both reports", not wrong,
               "; ".join(wrong) or f"{seconds:.0f} s with 2 workers")  # fmt: skip
    digest = re.search(r"cross-host sha256\s+([0-9a-f]{64})", done.stdout)
    wanted = manifest["self_check"]["cross_host_sha256"]
    checks.add(FIRST, "the result has the digest of the manifest",
               bool(digest) and digest[1] == wanted, digest[1] if digest else "none")  # fmt: skip
    export = gate("export", "--attestation", record, "--config", project / "lemma.yaml",
                  "--out-dir", out / "exports")  # fmt: skip
    files = sorted(p.name for p in (out / "exports").rglob("*") if p.is_file())
    checks.add(FIRST, "JUnit, SARIF, UCIS and the kit are written",
               export.returncode == 0 and {"junit.xml", "lemma-gate.sarif"} <= set(files),
               f"{len(files)} files" if files else last(export))  # fmt: skip
    (out / "portfolio.yaml").write_text(
        "version: 1\nname: Lifecycle check\nmodules:\n"
        "  - {name: axil_regs, owner: reference, attestation: run/attestation.json, "
        "report: report.html}\n  - {name: planned_block, owner: reference, planned: later}\n",
        encoding="utf-8",
    )
    pages = gate("portfolio", "--manifest", out / "portfolio.yaml", "--out",
                 out / "portfolio_report.html")  # fmt: skip
    checks.add(FIRST, "the portfolio shows an assessed and a planned module",
               pages.returncode == 0, last(pages))  # fmt: skip
    return data


class Page(HTMLParser):
    """Everything that a browser could load from another place, and the anchors."""

    LOADS = ("src", "srcset", "poster", "data", "action", "formaction", "background", "ping")

    def __init__(self, text: str) -> None:
        super().__init__()
        self.outside: list[str] = []
        self.links: list[str] = []
        self.ids: set[str] = set()
        self.policy, self.drawings, self._style = "", 0, False
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k: v or "" for k, v in attrs}
        self.ids.add(values.get("id", ""))
        self.drawings += tag == "svg"
        self._style = tag == "style"
        if values.get("http-equiv", "").lower() == "content-security-policy":
            self.policy = values["content"]
        if tag in ("link", "iframe", "object", "embed", "base"):
            self.outside.append(f"<{tag}>")
        self.outside += [f"{tag} {k}={values[k][:60]}" for k in self.LOADS if values.get(k)]
        self._css(values.get("style", ""))
        for name in ("href", "xlink:href"):
            if target := values.get(name):
                self.links.append(target)

    def handle_data(self, data: str) -> None:
        if self._style:
            self._css(data)

    def handle_endtag(self, tag: str) -> None:
        self._style = self._style and tag != "style"

    def _css(self, text: str) -> None:
        self.outside += re.findall(r"@import[^;]*|url\([^)]*\)|@font-face", text)


def viewing(checks: Checks, out: Path) -> None:
    drawings = 0
    for name in PAGES:
        path = out / name
        if not path.is_file():
            checks.add(VIEW, name, False, "the page is not there")
            continue
        text = path.read_text(encoding="utf-8")
        page = Page(text)
        drawings += page.drawings
        away = [t for t in page.links if re.match(r"[a-z][a-z0-9+.-]*:|//", t, re.IGNORECASE)]
        dead = [t for t in page.links if t.startswith("#") and t[1:] not in page.ids]
        dead += [t for t in page.links if not t.startswith("#") and t not in away
                 and not (path.parent / t.partition("#")[0]).is_file()]  # fmt: skip
        calls = CALLS.findall(text)
        problems = [*page.outside, *away, *(f"dead link {t}" for t in dead), *calls]
        if "default-src 'none'" not in page.policy:
            problems.append("no policy that forbids every load")
        checks.add(VIEW, f"{name} loads nothing: no font, style, script or picture from outside",
                   not problems, "; ".join(problems[:4]) or f"{len(text) // 1024} kB, "
                   f"{len(page.links)} links, all inside the folder")  # fmt: skip
    checks.add(VIEW, "waveforms are drawn in the pages", drawings > 0, f"{drawings} drawings")


def upgrade(checks: Checks, previous: Path, project: Path, out: Path, new: dict) -> dict | None:
    """The previous release ran here before. Does this one read what it left?"""
    folder = out / "previous"
    done = gate("check", "--config", project / "lemma.yaml", "--out", folder / "run", "--jobs", 2,
                code=previous)  # fmt: skip
    path = folder / "run/attestation.json"
    if not checks.add(UPGRADE, "the previous release grades the reference project",
                      done.returncode == 0 and path.is_file(), last(done)):  # fmt: skip
        return None
    old = json.loads(path.read_text(encoding="utf-8"))
    version = old["tools"]["lemma-gate"]
    checks.add(UPGRADE, "it is another release", version != new["tools"]["lemma-gate"],
               f"{version}, then {new['tools']['lemma-gate']}")  # fmt: skip
    for name, words in (
        ("report", ("--out", folder / "report.html")),
        ("report --executive", ("--executive", "--out", folder / "executive.html")),
        ("export", ("--config", project / "lemma.yaml", "--out-dir", folder / "exports")),
    ):
        command = name.split()[0]
        made = gate(command, "--attestation", path, *words)
        checks.add(
            UPGRADE, f"this release reads its record: {name}", made.returncode == 0, last(made)
        )
    made = gate("compare", path, out / "run/attestation.json")
    if knows_certified(old):
        same_method(checks, old, new, made)
        return old
    checks.add(UPGRADE, "compare asks for a new baseline, because the grading method is another",
               made.returncode == 0 and made.stdout.startswith("BASELINE_RESET_REQUIRED"),
               made.stdout.partition("\n")[0] or last(made))  # fmt: skip
    from lemma_gate import report

    done = gate("check", "--config", project / "lemma.yaml", "--out", folder / "bounded",
                "--jobs", 2, "--method", "bounded")  # fmt: skip
    path = folder / "bounded/attestation.json"
    same = False
    if path.is_file():
        again = json.loads(path.read_text(encoding="utf-8"))
        # The record says how the run was started, and here that was with --method.
        again["settings"].pop("command_line", None)
        same = report.same_result(old, {**again, "replay": old["replay"]})
    checks.add(UPGRADE, "with the method of the previous release, both give the same result for "
               "every property and fault", same,
               "all but the command of the run" if path.is_file() else last(done))  # fmt: skip
    return old


def knows_certified(record: dict) -> bool:
    """Did a release from 1.0 on make this record?"""
    return int(record["tools"]["lemma-gate"].partition(".")[0]) >= 1


def same_method(checks: Checks, old: dict, new: dict, compared) -> None:
    """Both releases grade in the same way, so an upgrade must not change a single result."""
    from lemma_gate import report

    first = compared.stdout.partition("\n")[0]
    checks.add(UPGRADE, "compare accepts the record of the previous release as a baseline",
               compared.returncode == 0 and "BASELINE_RESET" not in first,
               first or last(compared))  # fmt: skip
    # As the older release writes them: a newer one can add a field that says more.
    version = old["tools"]["lemma-gate"]
    digests = [report.cross_host_digest(report.as_version(r, version)) for r in (old, new)]
    checks.add(UPGRADE, "both releases give every property and fault the same result",
               digests[0] == digests[1], digests[1])  # fmt: skip


def rollback_same_method(checks: Checks, previous: Path, project: Path, out: Path) -> None:
    """The previous release grades like this one. So it has to read what this one wrote."""
    folder, path = out / "rollback", out / "run/attestation.json"
    for name, words in (
        ("report", ("--out", folder / "report.html")),
        ("report --executive", ("--executive", "--out", folder / "executive.html")),
        ("export", ("--config", project / "lemma.yaml", "--out-dir", folder / "exports")),
    ):
        made = gate(name.split()[0], "--attestation", path, *words, code=previous)
        checks.add(ROLLBACK, f"the previous release reads a new record: {name}",
                   made.returncode == 0, last(made))  # fmt: skip
    if not lacks_the_simulation_setting(previous):
        return
    config = project / "with_new_setting.yaml"
    text = (project / "lemma.yaml").read_text(encoding="utf-8")
    config.write_text(text.rstrip() + "\n" + NEWER_SIMULATION, encoding="utf-8")
    refused = gate("check", "--config", config, "--out", folder / "setting", code=previous)
    said = refused.returncode == 2 and "meta_chunk_size" in refused.stderr
    checks.add(ROLLBACK, "known limit: it refuses a config with a new setting, and names it",
               said, last(refused))  # fmt: skip


def lacks_the_simulation_setting(previous: Path) -> bool:
    """``simulation.meta_chunk_size`` came with 1.1. No release after it has a new setting."""
    text = (previous / "lemma_gate/__init__.py").read_text(encoding="utf-8")
    version = re.search(r'__version__ = "(\d+)\.(\d+)', text)
    return version is None or (int(version[1]), int(version[2])) < (1, 1)


def rollback(checks: Checks, previous: Path, project: Path, out: Path, old: dict) -> None:
    """This release ran here before, and the previous one comes back."""
    folder, path = out / "rollback", out / "previous/bounded/attestation.json"
    again_as_before(checks, previous, project, folder, old)
    if knows_certified(old):
        rollback_same_method(checks, previous, project, out)
        return
    for name, words in (
        ("report", ("--out", folder / "report.html")),
        ("export", ("--config", project / "lemma.yaml", "--out-dir", folder / "exports")),
    ):
        made = gate(name, "--attestation", path, *words, code=previous)
        checks.add(ROLLBACK, f"the previous release reads a new record of its own method: {name}",
                   made.returncode == 0, last(made))  # fmt: skip
    made = gate("report", "--attestation", out / "run/attestation.json",
                "--out", folder / "certified.html", code=previous)  # fmt: skip
    checks.add(ROLLBACK, "known limit: it does not draw a record of the method certified",
               made.returncode == 2 and "not a survivor" in made.stderr, last(made))  # fmt: skip
    config = project / "with_method.yaml"
    text = (project / "lemma.yaml").read_text(encoding="utf-8")
    config.write_text(text.replace(*NEWER, 1), encoding="utf-8")
    refused = gate("check", "--config", config, "--out", folder / "method", code=previous)
    said = refused.returncode == 2 and "method" in refused.stderr
    checks.add(ROLLBACK, "known limit: it refuses a config with mutation.method, and says so",
               said, last(refused))  # fmt: skip


def again_as_before(checks: Checks, previous: Path, project: Path, folder: Path, old: dict):
    from lemma_gate import report

    done = gate("check", "--config", project / "lemma.yaml", "--out", folder / "run", "--jobs", 2,
                code=previous)  # fmt: skip
    path = folder / "run/attestation.json"
    if not path.is_file():
        checks.add(ROLLBACK, "it grades the project again", False, last(done))
        return
    new = json.loads(path.read_text(encoding="utf-8"))
    if knows_certified(old):  # its whole digest covers which engine answered first
        digests = [report.cross_host_digest(r) for r in (old, new)]
    else:
        digests = [r["attestation_sha256"] for r in (old, new)]
    checks.add(ROLLBACK, "it grades the project again with its own digest from before",
               digests[0] == digests[1], digests[1])  # fmt: skip


# ----------------------------------------------------------------------------- Commands


def run(args: argparse.Namespace) -> int:
    whole = json.loads(args.manifest.read_text(encoding="utf-8"))
    manifest = selfcheck.for_this_platform(whole)
    checks = Checks()
    args.out.mkdir(parents=True, exist_ok=True)
    seen = install(checks, manifest, args.any_network)
    bill(checks, manifest, args.suite)
    project = args.out / "project"  # a copy without a git checkout, so no commit is in a record
    shutil.copytree(args.example, project, ignore=shutil.ignore_patterns("lemma-out", ".git"))
    new = first_report(checks, manifest, project, args.out)
    viewing(checks, args.out)
    if new and (old := upgrade(checks, args.previous, project, args.out, new)):
        rollback(checks, args.previous, project, args.out, old)
    data = {"release": manifest["release"], "tools": seen, "checks": checks.rows}
    (args.out / "results.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return 0 if all(row["ok"] is not False for row in checks.rows) else 1


def limits(rows: list[dict]) -> list[str]:
    """What a rollback to the release of this run cannot do."""
    if any("mutation.method" in r["check"] for r in rows):
        return [
            "- Rollback works for records of the method `bounded`. 0.9.0 does not know the fault "
            "classes of `certified`. It refuses to draw such a record if `witnesses.json` is "
            "beside it. If not, it draws a page that leaves out the open faults. So read a "
            "certified record with 1.0 or later.",
            "- A `lemma.yaml` with a setting that came with 1.0, such as `mutation.method`, has "
            "to lose it before 0.9.0 reads it.",
        ]
    if not any("a new setting" in r["check"] for r in rows):
        return []
    return [
        "- A `lemma.yaml` with a setting that came with 1.1, such as `simulation.meta_chunk_size`, "
        "has to lose it before 1.0.1 reads it.",
        "- A suite with a form that came with 1.1, such as a range on the left side or "
        "`s_eventually`, stops 1.0.1 with an error. The reference project has none.",
    ]


def record(args: argparse.Namespace) -> int:
    data = json.loads((args.out / "results.json").read_text(encoding="utf-8"))
    rows = data["checks"]
    seen = args.out / "browser.json"
    if seen.is_file():
        for page in json.loads(seen.read_text(encoding="utf-8")):
            rows.append({"phase": BROWSER, "check": f"{page['page']} opens in Chrome from the disk",
                         "ok": page["ok"], "seen": page["seen"]})  # fmt: skip
    else:
        rows.append({"phase": BROWSER, "check": "the pages open in Chrome", "ok": None,
                     "seen": "not checked: there is no Chrome on this host"})  # fmt: skip
    failed = [r for r in rows if r["ok"] is False]
    skipped = [r for r in rows if r["ok"] is None]
    held = len(rows) - len(failed) - len(skipped)
    lines = [
        "# Offline validation record", "",
        f"**{'PASS' if not failed else 'FAIL'}**, lemma-gate {data['release']}, {args.date}", "",
        f"{held} checks hold, {len(failed)} fail, {len(skipped)} not made. "
        "`appliance/test_offline_lifecycle.sh` made this file. It is a record of one run on one "
        "host, and no promise for another one. Run the script on your own host for that.", "",
        "| | |", "| --- | --- |",
        f"| Date | {args.date} |", f"| Host | {args.host} |", f"| Where | {args.image} |",
        *([f"| Archive SHA-256 | `{args.archive}` |"] if args.archive else []),
        *([f"| Run | {args.source} |"] if args.source else []),
        "",
    ]  # fmt: skip
    for phase in dict.fromkeys(r["phase"] for r in rows):
        lines += [f"## {phase}", "", "| Result | Check | Seen |", "| --- | --- | --- |"]
        for row in (r for r in rows if r["phase"] == phase):
            word = {True: "holds", False: "**FAILS**", None: "not made"}[row["ok"]]
            text = row["seen"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {word} | {row['check']} | {text} |")
        lines.append("")
    lines += [
        "## What this does not show", "",
        "- The reference project is small. The time to its first report says nothing about your "
        "module.",
        *limits(rows),
        "- The test does not check who made the archive. The archive of a release is signed: "
        "`gh attestation verify ARCHIVE --repo lemma-silicon/lemma-gate`, on a host with a "
        "network. For any other one, compare the SHA-256 with one that you got another way.", "",
        "## Tools", "", "| Tool | Version |", "| --- | --- |",
        *(f"| {k} | {v} |" for k, v in data["tools"].items()), "",
    ]  # fmt: skip
    args.record.write_text("\n".join(lines), encoding="utf-8")
    print(f"offline lifecycle: {'PASS' if not failed else 'FAIL'}, {args.record}")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="The offline life of an appliance.")
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("run")
    first.add_argument("--previous", type=Path, required=True)
    first.add_argument("--manifest", type=Path, default=HERE / "APPLIANCE_MANIFEST.json")
    first.add_argument("--example", type=Path, default=HERE / "example")
    first.add_argument("--suite", type=Path, default=sbom.SUITE)
    first.add_argument("--any-network", action="store_true")
    second = commands.add_parser("record")
    for name in ("--date", "--host", "--image"):
        second.add_argument(name, required=True)
    second.add_argument("--archive", default="")
    second.add_argument("--source", default="")
    second.add_argument("--record", type=Path, required=True)
    for command in (first, second):
        command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    return run(args) if args.command == "run" else record(args)


if __name__ == "__main__":
    sys.exit(main())
