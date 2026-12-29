#!/usr/bin/env python3
"""Choose historical defects without showing them, see PROTOCOL.md.

    python3 select_defects.py CLONES     (a folder for the repositories)

What it prints is the name of each candidate and the rule that it broke, never a message or a diff.
It writes candidates.json and <module>/SPEC.txt.
"""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORD = "lemma-gate 1.1.0 blind defects"
WANTED, PER_REPOSITORY = 8, 2
MOST_STATE, DEPTH, SECONDS = 700, 20, 60
# (address, licence, folder of the RTL, the last commit that is searched)
REPOSITORIES = [
    ("alexforencich/verilog-axis", "MIT", "rtl"),
    ("alexforencich/verilog-axi", "MIT", "rtl"),
    ("alexforencich/verilog-ethernet", "MIT", "rtl"),
    ("alexforencich/verilog-i2c", "MIT", "rtl"),
    ("alexforencich/verilog-uart", "MIT", "rtl"),
    ("pulp-platform/common_cells", "SHL-0.51", "src"),
    ("pulp-platform/register_interface", "SHL-0.51", "src"),
    ("pulp-platform/apb", "SHL-0.51", "src"),
]
# Read by the author before, for ../real_defects/.
KNOWN = {"axis_fifo", "axis_frame_len", "fifo_v3", "delta_counter", "stream_throttle"}
MESSAGE = ["fix", "bug", "error", "incorrect", "wrong"]


def git(folder: Path, *words: str) -> str:
    done = subprocess.run(["git", "-C", str(folder), *words], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else ""


def header(text: str, module: str) -> str | None:
    """The file from its start to the end of the port list, or None."""
    begin = re.search(rf"^\s*module\s+{module}\b", text, re.M)
    if not begin:
        return None
    plain = re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)
    depth, at = 0, begin.end()
    while at < len(plain) and (plain[at] != ";" or depth):
        depth += (plain[at] == "(") - (plain[at] == ")")
        at += 1
    return text[: at + 1] if at < len(plain) else None


def interface(text: str) -> str:
    """The header without comments and spaces."""
    return re.sub(r"\s+|//[^\n]*|/\*.*?\*/", "", text, flags=re.S)


def yosys(folder: Path, script: str) -> tuple[int, str]:
    try:
        done = subprocess.run(["yosys", "-m", "slang", "-p", script], cwd=folder, text=True,
                              capture_output=True, timeout=4 * SECONDS)  # fmt: skip
    except subprocess.TimeoutExpired:
        return 1, ""
    return done.returncode, done.stdout


def differs(folder: Path, module: str, reset: str, low: bool) -> str:
    """ "" if an output differs after a reset in the first cycle, or why it is not known to. Every
    register starts at 0."""
    (folder / "miter.sby").write_text(f"""[options]
mode bmc
depth {DEPTH}
timeout {SECONDS}

[engines]
smtbmc bitwuzla

[script]
read_json old.json
rename {module} gold
read_json new.json
rename {module} gate
miter -equiv -make_assert -flatten gold gate miter
hierarchy -top miter
setundef -undriven -init -zero
fminit -seq in_{reset} 1'b{int(not low)},1'bz
prep -top miter

[files]
old.json
new.json
""")
    done = subprocess.run(["sby", "-f", "miter.sby"], cwd=folder, capture_output=True, text=True)
    status = re.search(r"DONE \((\w+)", done.stdout)
    return {"FAIL": "", "PASS": f"no output differs within {DEPTH} cycles"}.get(
        status[1] if status else "", "the comparison did not finish"
    )


def examine(clone: Path, rtl: str, fix: str, file: str) -> tuple[str, dict]:
    """("" or the rule that is broken, what is known about the candidate)."""
    module = Path(file).stem
    new, old = git(clone, "show", f"{fix}:{file}"), git(clone, "show", f"{fix}^:{file}")
    heads = [header(t, module) for t in (old, new)]
    if None in heads:
        return "no module with the name of the file", {}
    if interface(heads[0][heads[0].index("module") :]) != interface(
        heads[1][heads[1].index("module") :]
    ):
        return "other ports or parameters", {}
    with tempfile.TemporaryDirectory() as scratch:
        folder = Path(scratch)
        for side, commit in (("old", f"{fix}^"), ("new", fix)):
            for name in git(clone, "ls-tree", "-r", "--name-only", commit).splitlines():
                if Path(name).suffix in (".v", ".sv", ".svh", ".vh") and (
                    name.startswith((f"{rtl}/", "include/"))
                ):
                    target = folder / side / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(git(clone, "show", f"{commit}:{name}"), encoding="utf-8")
            script = [
                f"read_slang --top {module} -I{side}/include -I{side}/{rtl} -y {side}/{rtl} "
                f"-Y .v -Y .sv {side}/{file}",
                f"hierarchy -top {module}", "proc", "flatten", "memory_map", "opt_clean",
                "async2sync", "dffunmap", f"write_json {side}.json",
            ]  # fmt: skip
            code, _ = yosys(folder, "; ".join(script))
            if code != 0:
                return f"the {side} version does not elaborate", {}
        top = json.loads((folder / "new.json").read_text())["modules"][module]
        inputs = [n for n, p in top["ports"].items() if p["direction"] == "input"]
        clocks = [n for n in inputs if re.search(r"(^|_)(clk|clock)(_|$|i)", n)]
        resets = [n for n in inputs if re.search(r"(^|_)a?(rst|reset)n?(_|$|n)", n)]
        if len(clocks) != 1 or len(resets) != 1:
            return "not one clock and one reset", {}
        state = sum(len(c["connections"]["Q"]) for c in top["cells"].values()
                    if c["type"] in ("$dff", "$ff"))  # fmt: skip
        if not 0 < state <= MOST_STATE:
            return "too large, or without state", {}
        low = bool(re.search(r"n(i)?$|_n", resets[0]))
        if why := differs(folder, module, resets[0], low):
            return why, {}
    return "", {"module": module, "file": file, "clock": clocks[0], "reset": resets[0],
                "reset_active": "low" if low else "high", "register_bits": state,
                "spec": heads[0]}  # fmt: skip


def main() -> int:
    clones = Path(sys.argv[1]).resolve()
    clones.mkdir(parents=True, exist_ok=True)
    pinned = HERE / "repositories.json"
    heads = json.loads(pinned.read_text()) if pinned.is_file() else {}
    queue = []
    for name, licence, rtl in REPOSITORIES:
        clone = clones / name.replace("/", "_")
        if not clone.is_dir():
            address = f"https://github.com/{name}"
            subprocess.run(["git", "clone", "-q", "--bare", address, str(clone)], check=True)
        head = heads.setdefault(name, git(clone, "rev-parse", "HEAD").strip())
        words = [w for m in MESSAGE for w in ("--grep", m)]
        for fix in git(clone, "log", "--no-merges", "-i", *words, "--format=%H", head).split():
            changed = [
                line.split("\t")
                for line in git(
                    clone, "diff-tree", "--no-commit-id", "--name-status", "-r", fix
                ).splitlines()
            ]
            rtls = [(s, f) for s, *_, f in changed
                    if f.startswith(f"{rtl}/") and Path(f).suffix in (".v", ".sv")]  # fmt: skip
            if len(rtls) == 1 and rtls[0][0] == "M" and Path(rtls[0][1]).stem not in KNOWN:
                rank = hashlib.sha256(f"{WORD} {fix}".encode()).hexdigest()
                queue.append((rank, name, licence, rtl, clone, fix, rtls[0][1]))
    pinned.write_text(json.dumps(heads, indent=2) + "\n")
    queue.sort()
    print(f"{len(queue)} commits to look at")
    taken, log = [], []
    with ThreadPoolExecutor(3) as pool:
        for start in range(0, len(queue), 6):
            batch = queue[start : start + 6]
            answers = pool.map(lambda q: examine(q[4], q[3], q[5], q[6]), batch)
            for (_, name, licence, _, _, fix, file), (why, found) in zip(
                batch, answers, strict=True
            ):
                if len(taken) == WANTED:
                    break
                if not why and sum(t["repository"] == name for t in taken) >= PER_REPOSITORY:
                    why = "enough from this repository"
                if not why and any(t["module"] == found["module"] for t in taken):
                    why = "this module is taken"
                log.append({"repository": name, "commit": fix, "result": why or "taken"})
                print(f"{name.split('/')[1]:<20} {fix[:10]} {Path(file).stem:<28} {why or 'TAKEN'}",
                      flush=True)  # fmt: skip
                if why:
                    continue
                folder = HERE / found["module"]
                folder.mkdir(exist_ok=True)
                (folder / "SPEC.txt").write_text(
                    found.pop("spec").rstrip() + "\n", encoding="utf-8"
                )
                taken.append({"repository": name, "licence": licence, "fix": fix, **found})
            if len(taken) == WANTED:
                break
    record = {"word": WORD, "looked_at": len(log), "taken": taken, "log": log}
    (HERE / "candidates.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0 if len(taken) == WANTED else 1


if __name__ == "__main__":
    sys.exit(main())
