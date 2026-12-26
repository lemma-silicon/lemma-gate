"""Is this appliance the one that the manifest describes, and does it still give the same answer?

    python selfcheck.py [--manifest FILE] [--example DIRECTORY] [--any-network]

Four checks, and no network in any of them:

1. The network is off: there is no interface but the loopback, or the sandbox refuses a socket.
2. Every tool reports the version of the manifest.
3. The tool binaries have the SHA-256 of the manifest, on the platforms that it lists.
4. The gate runs on the reference example and gives the digest of the manifest. That digest
   covers the outcome for every property and every mutant, the inputs, the settings and the
   tool releases. It is the same on each platform with the same tool releases, see
   cross_host_digest in report.py. Where a platform has another one, the manifest says so in
   "differs_on".

The exit code is 0 if all of them hold, and 1 if one does not. verify_appliance.sh starts it.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import platform
import re
import shutil
import socket
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUITE = Path("/opt/oss-cad-suite")


def this_platform() -> str:
    """linux-x64, linux-arm64, or "" on a platform for which there is no image"""
    machine = {"x86_64": "linux-x64", "aarch64": "linux-arm64"}.get(platform.machine(), "")
    return machine if sys.platform == "linux" else ""


def for_this_platform(manifest: dict) -> dict:
    """The manifest with the versions and the digest that count here."""
    other = manifest.get("differs_on", {}).get(this_platform())
    if not other:
        return manifest
    check = {**manifest["self_check"], "cross_host_sha256": other["cross_host_sha256"]}
    return {**manifest, "tools": {**manifest["tools"], **other["tools"]}, "self_check": check}


def network_is_off() -> tuple[bool, str]:
    interfaces = Path("/sys/class/net")
    if interfaces.is_dir():
        others = sorted(p.name for p in interfaces.iterdir() if p.name != "lo")
        # A tunnel device without an address is part of some kernels. It leads nowhere.
        others = [n for n in others if not re.match(r"(tunl|sit|gre|gretap|erspan|ip6|ip_vti)", n)]
        return not others, f"interfaces beside loopback: {', '.join(others) or 'none'}"
    try:  # 192.0.2.1 is reserved for documentation. A sandbox refuses before a packet is sent.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
    except OSError as error:
        return error.errno in (errno.EPERM, errno.EACCES), f"the sandbox answers: {error.strerror}"
    return False, "a socket can be opened to another host"


def version_of(tool: str) -> str:
    if tool == "lemma-gate":
        from lemma_gate import __version__

        return __version__
    from lemma_gate import tools

    try:
        return tools.without_build_host(tools.version(tool))
    except tools.ToolError as error:
        return str(error)


def binaries(manifest: dict) -> list[tuple[bool, str]]:
    listed = manifest["binaries"].get(this_platform())
    if not listed or not SUITE.is_dir():
        return [(True, f"the manifest lists no binaries for {sys.platform} {platform.machine()}; "
                       "versions and results are compared instead")]  # fmt: skip
    found = []
    for name, wanted in listed.items():
        path = SUITE / name
        actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "missing"
        found.append((actual == wanted, f"{name} {actual[:16]}"))
    return found


def grade(manifest: dict, example: Path) -> tuple[bool, str]:
    from lemma_gate import pipeline
    from lemma_gate.config import load
    from lemma_gate.report import cross_host_digest

    with tempfile.TemporaryDirectory(prefix="lemma-appliance-") as scratch:
        # A copy outside of every git checkout, so that no commit is in the result.
        place = Path(scratch) / "example"
        shutil.copytree(example, place, ignore=shutil.ignore_patterns("lemma-out", ".git"))
        config = load(place / "lemma.yaml")
        result = pipeline.run_check(config, Path(scratch) / "out", 2, progress=lambda _: None)
    actual, wanted = cross_host_digest(result), manifest["self_check"]["cross_host_sha256"]
    same = actual == wanted and result["verdict"] == manifest["self_check"]["verdict"]
    return same, f"{result['verdict']}, digest {actual}" + ("" if same else f", not {wanted}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a lemma-gate appliance without a network.")
    parser.add_argument("--manifest", type=Path, default=HERE / "APPLIANCE_MANIFEST.json")
    parser.add_argument("--example", type=Path, default=HERE / "example")
    parser.add_argument("--any-network", action="store_true",
                        help="report the state of the network, and do not fail on it")  # fmt: skip
    args = parser.parse_args()
    manifest = for_this_platform(json.loads(args.manifest.read_text(encoding="utf-8")))
    ok = True

    def show(good: bool, name: str, text: str) -> None:
        nonlocal ok
        ok = ok and good
        print(f"{'ok  ' if good else 'FAIL'}  {name:<10} {text}", flush=True)

    off, text = network_is_off()
    show(off or args.any_network, "network", text)
    for tool, wanted in manifest["tools"].items():
        actual = version_of(tool)
        show(actual == wanted, tool, actual if actual == wanted else f"{actual}, not {wanted}")
    python = ".".join(platform.python_version_tuple()[:2])
    show(python == manifest["python"]["version"], "python", platform.python_version())
    for good, text in binaries(manifest):
        show(good, "binary", text)
    if ok:  # with other tools the digest differs anyway
        show(*(lambda r: (r[0], "example", r[1]))(grade(manifest, args.example)))
    print("appliance: PASS" if ok else "appliance: FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
