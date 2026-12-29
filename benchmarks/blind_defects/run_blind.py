#!/usr/bin/env python3
"""What happens after the seal, see PROTOCOL.md. No step shows a defect to the author of the suites
before the verdicts are written.

    python3 run_blind.py files CLONES    the RTL of both sides, and a lemma.yaml for each module
    python3 run_blind.py adjust [ID]     step 1: take out what does not hold on the fixed module
    python3 run_blind.py grade [ID] [--out NEW_DIRECTORY]      steps 2 to 4

``adjust`` changes no suite. It writes the names into ``suite.set_aside`` of lemma.yaml, and the
reason of each into adjusted.json.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import yaml
from select_defects import git

HERE = Path(__file__).resolve().parent
FORMAL = {"depth": 24}
MUTATION = {"seed": 20261229, "max_mutants": 100, "held_out_fraction": 0.4,
            "fault_classes": ["operator", "temporal", "rtl_bugs"]}  # fmt: skip
# The switch of common_cells for the assertions in its RTL, some of which the engine cannot read.
UPSTREAM_OFF = {"COMMON_CELLS_ASSERTS_OFF": 1}
LIBRARY = {
    "pulp-platform/common_cells": ["src", "include"],
    "alexforencich/verilog-axi": ["rtl"],
    "alexforencich/verilog-axis": ["rtl"],
    "alexforencich/verilog-ethernet": ["rtl"],
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal() -> dict[str, str]:
    """Every file that was fixed before a suite met a module."""
    names = ["PROTOCOL.md", "candidates.json", "run_blind.py", "select_defects.py"]
    files = [HERE / n for n in names]
    files += [*HERE.glob("*/SPEC.txt"), *HERE.glob("*/*_sva.sv")]
    return {str(p.relative_to(HERE)): sha256(p) for p in sorted(files)}


def check_seal() -> None:
    sealed = json.loads((HERE / "sealed.json").read_text(encoding="utf-8"))["files"]
    now = seal()
    wrong = [n for n in {**sealed, **now} if sealed.get(n) != now.get(n)]
    # These scripts may be corrected after the seal. The history shows how. A suite may not.
    if bad := [n for n in wrong if not n.endswith(".py")]:
        sys.exit(f"changed after the seal: {', '.join(sorted(bad))}")


def used(tree: Path, side: str, file: str, module: str, folders: list[str]) -> list[str]:
    """The files that slang reads for this module, packages first."""
    look = [w for f in folders for w in (f"-I{side}/{f}", f"-y{side}/{f}")]
    list_file = tree / f"{side}.txt"
    done = subprocess.run(
        ["slang", *look, "-Y.sv", "-Y.v", f"{side}/{file}", "--top", module, "--lint-only",
         "--Mall", str(list_file), "-Wnone"],
        cwd=tree, capture_output=True, text=True, check=False,
    )  # fmt: skip
    if not list_file.is_file():
        sys.exit(f"slang cannot list the files of {module}: {done.stderr[-500:]}")
    names = [line.strip().rstrip("\\").strip() for line in list_file.read_text().splitlines()]
    root = (tree / side).resolve()
    return [str((tree / n).resolve().relative_to(root)) for n in names if n]


def files(clones: Path) -> None:
    check_seal()
    entries = []
    for one in json.loads((HERE / "candidates.json").read_text(encoding="utf-8"))["taken"]:
        name, fix, file = one["module"], one["fix"], one["file"]
        clone, folder = clones / one["repository"].replace("/", "_"), HERE / one["module"]
        folders = LIBRARY[one["repository"]]
        with tempfile.TemporaryDirectory() as scratch:
            tree = Path(scratch)
            for side, commit in (("fixed", fix), ("defective", f"{fix}^")):
                for path in git(clone, "ls-tree", "-r", "--name-only", commit).splitlines():
                    if path.startswith(tuple(f"{f}/" for f in folders)):
                        (tree / side / path).parent.mkdir(parents=True, exist_ok=True)
                        (tree / side / path).write_text(git(clone, "show", f"{commit}:{path}"),
                                                        encoding="utf-8")  # fmt: skip
            needed = used(tree, "fixed", file, name, folders)
            rtl, headers = [], []
            for path in needed:
                target = "fixed/" + Path(path).name if path == file else f"library/{path}"
                (folder / target).parent.mkdir(parents=True, exist_ok=True)
                (folder / target).write_bytes((tree / "fixed" / path).read_bytes())
                (headers if path.endswith(("h",)) else rtl).append(target)
            (folder / "defective").mkdir(exist_ok=True)
            broken = folder / "defective" / Path(file).name
            broken.write_bytes((tree / "defective" / file).read_bytes())
        # A package has to be read before what uses it.
        rtl.sort(key=lambda t: ("_pkg." not in t, t.startswith("fixed/"), t))
        config = {
            "version": 1, "top": name, "clock": one["clock"],
            "reset": {"signal": one["reset"], "active": one["reset_active"]},
            "rtl": rtl, "sva": [f"{name}_sva.sv"],
            **({"headers": headers, "defines": UPSTREAM_OFF} if headers else {}),
            "formal": FORMAL, "mutation": {**MUTATION, "targets": [f"fixed/{Path(file).name}"]},
        }  # fmt: skip
        (folder / "lemma.yaml").write_text(yaml.safe_dump(config, sort_keys=False), "utf-8")
        date = git(clone, "log", "-1", "--format=%cs", fix).strip()
        entries.append({
            "id": name, "title": f"Defect of {name}, corrected on {date}",
            "upstream": f"https://github.com/{one['repository']}", "commit": fix, "date": date,
            "message": "see the commit", "path": file, "license": one["licence"],
            "config": f"{name}/lemma.yaml",
            "fixed": {"file": f"{name}/fixed/{Path(file).name}",
                      "sha256": sha256(folder / "fixed" / Path(file).name)},
            "defective": {"file": f"{name}/defective/{Path(file).name}", "sha256": sha256(broken)},
        })  # fmt: skip
        print(f"{name}: {len(rtl)} RTL files, {len(headers)} headers")
    manifest = {"version": 1, "suites": "blind", "defects": entries}
    text = yaml.safe_dump(manifest, sort_keys=False, width=1000)
    (HERE / "defects.yaml").write_text(text, encoding="utf-8")


def broken(golden: dict) -> dict[str, str]:
    """{statement: why it goes}, by the rule of step 1."""
    sound, reached = golden["soundness"], golden["non_vacuity"]
    out = {f["assertion"]: f"does not hold on the fixed module ({f['mode']}, cycle {f['step']})"
           for f in sound["failures"]}  # fmt: skip
    for name in sound["unproven"]:
        out.setdefault(name, "no proof within the budget")
    for name, found in golden["soundness"].get("liveness", {}).get("properties", {}).items():
        if found["status"] != "PASS":
            out.setdefault(name, f"liveness: {found['status']}")
    for name in (n for n, seen in reached["covers"].items() if not seen):
        out.setdefault(name.removeprefix("lemma_trigger_"), "never triggered, or never reached")
    return out


def adjust(name: str, jobs: int) -> None:
    from lemma_gate import formal, liveness
    from lemma_gate.config import load

    check_seal()
    path, gone = HERE / name / "lemma.yaml", {}
    if (before := HERE / name / "adjusted.json").is_file():  # go on where the last call ended
        gone = json.loads(before.read_text(encoding="utf-8"))["taken_out"]
    assumed = set(re.findall(r"^\s*(\w+)\s*:\s*assume\b",
                             (HERE / name / f"{name}_sva.sv").read_text(), re.M))  # fmt: skip
    for turn in range(40):
        with tempfile.TemporaryDirectory() as scratch:
            config = load(path)  # every false assertion at once, and not only the first one
            engine = formal.keep_going(config.formal.bmc_engine)
            config = replace(config, formal=replace(config.formal, bmc_engine=engine))
            workspace = formal.Workspace(config, Path(scratch) / "run")
            golden = liveness.add(formal.check_golden(workspace, jobs), workspace, jobs)
        statuses = [golden[k]["status"] for k in ("soundness", "non_vacuity")]
        print(f"{name}, run {turn + 1}: {statuses} {golden['soundness']['reasons']}", flush=True)
        found = {k: v for k, v in broken(golden).items() if k not in gone and k not in assumed}
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        depth = config["formal"]["depth"]
        if golden["soundness"]["bmc"] == "TIMEOUT" and not found and depth > 8:
            config["formal"]["depth"] = depth - 8  # the proofs have no depth and come after it
        elif found:
            gone |= found
            config["suite"] = {"set_aside": sorted(gone)}
        else:
            break
        path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    record = {"holds": statuses == ["PASS", "PASS"], "taken_out": dict(sorted(gone.items()))}
    text = json.dumps(record, indent=2) + "\n"
    (HERE / name / "adjusted.json").write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=["seal", "files", "adjust", "grade"])
    parser.add_argument("what", nargs="?", default="")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    if args.step == "seal":
        text = json.dumps({"files": seal()}, indent=2) + "\n"
        (HERE / "sealed.json").write_text(text, encoding="utf-8")
    elif args.step == "files":
        files(Path(args.what).resolve())
    elif args.step == "adjust":
        adjust(args.what, args.jobs)
    else:
        from lemma_gate import real_defects

        check_seal()
        found = real_defects.run(HERE / "defects.yaml", args.out, args.jobs, args.what,
                                 progress=lambda line: print(line, flush=True))  # fmt: skip
        text = json.dumps(found, indent=2, sort_keys=True) + "\n"
        (args.out / "real_defects.json").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
