"""Decide whether a surviving mutant could be killed at all.

Each survivor is compared with the design in a miter: the same inputs drive
both, and an unbounded proof shows that every output is equal in every cycle.
The proof uses the assumptions of the SVA files and starts both circuits from
the same all-zero power-up state, because registers without a reset are otherwise
free to differ. A survivor that is proven equal is invisible to any checker of
the ports. A survivor that is not equal is a gap in the assertions, or it shows
only later than ``formal.depth``.

This runs after the gate. It changes neither the verdict nor the attestation.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import formal, mutate, ports
from .config import Config, ConfigError
from .tools import ToolError, read_slang, run_sby

OUTCOMES = {"PASS": "equivalent", "FAIL": "distinguishable"}


def run(
    config: Config, out: Path, jobs: int, progress: Callable[[str], None] = lambda _: None
) -> dict:
    """Classify the survivors of the gate run in ``out`` and write equivalence.json."""
    record = out / "attestation.json"
    if not record.is_file():
        raise ConfigError(f"{out} holds no attestation.json; run the gate first")
    attestation = json.loads(record.read_text(encoding="utf-8"))
    mutation = attestation["stages"]["mutation"]
    if mutation["status"] == "NOT_RUN":
        raise ConfigError("the gate did not grade any mutant")
    graded = {
        m["id"]: {**m, "split": split}
        for split in ("tuning", "held_out")
        for m in mutation[split]["mutants"]
    }
    known = {
        m.id: m
        for path in config.mutated
        for m in mutate.generate(path.read_text(encoding="utf-8"), config.name(path))
    }
    if missing := graded.keys() - known.keys():
        raise ConfigError(f"the RTL is not the one that was graded: {sorted(missing)[0]}")

    survivors = [i for i, m in graded.items() if m["outcome"] != "killed"]
    killed = [i for i, m in graded.items() if m["outcome"] == "killed"]
    workspace = formal.Workspace(config, out / "equivalence")

    def prove(identifier: str | None) -> str:
        job = f"miter_{identifier or 'control'}"
        _write_job(workspace, job, known[identifier] if identifier else None)
        return run_sby(job, workspace.path).status

    # The design must equal itself, and a mutant with a counterexample must not.
    controls = {"design_against_itself": prove(None)}
    expected = {"design_against_itself": "PASS"}
    if killed:
        controls["killed_mutant"] = prove(killed[0])
        expected["killed_mutant"] = "FAIL"
    if controls != expected:
        raise ToolError(f"the equivalence check cannot be trusted here: {controls}")
    progress("controls     ok")

    with ThreadPoolExecutor(jobs) as pool:
        statuses = list(pool.map(prove, survivors))
    keys = ("id", "split", "file", "line", "column", "operator", "original", "replacement")
    results = [
        {k: graded[i][k] for k in keys} | {"verdict": OUTCOMES.get(status, "unresolved")}
        for i, status in zip(survivors, statuses, strict=True)
    ]
    summary = {
        verdict: sum(r["verdict"] == verdict for r in results)
        for verdict in (*OUTCOMES.values(), "unresolved")
    }
    answer = {
        "schema": "lemma-gate/equivalence/v1",
        "attestation_sha256": attestation["attestation_sha256"],
        "method": "miter of all outputs, abc pdr, equal all-zero power-up state",
        "controls": controls,
        "summary": summary,
        "survivors": results,
    }
    text = json.dumps(answer, indent=2, sort_keys=True) + "\n"
    (out / "equivalence.json").write_text(text, encoding="utf-8")
    progress(", ".join(f"{count} {verdict}" for verdict, count in summary.items()))
    return answer


def _write_job(workspace: formal.Workspace, job: str, mutant: mutate.Mutant | None) -> None:
    config = workspace.config
    if mutant:
        workspace.write_mutant(mutant)
    files = workspace.job_files(None)
    changed = [(n, path) for n, path in workspace.job_files(mutant) if (n, path) not in files]
    renamed = {name: f"mutant/{name}" for name, _ in changed}
    script = []
    for side, names in (("gold", {}), ("gate", renamed)):
        sources = [names.get(name, name) for name in workspace.job_sources()]
        words = [*read_slang(), "--top", config.top, *ports.arguments(config), *sources]
        script += [
            *" ".join(words).split("; "),
            f"prep -flatten -top {config.top}",
            "async2sync",
            "chformal -lower",
            "chformal -assert -cover -remove",
            # A clocked assumption is registered. The miter is not, so an input that
            # breaks an assumption would be seen one cycle too late.
            "chformal -assume -early",
            f"rename {config.top} {side}",
            f"design -stash {side}",
        ]
    script += [
        "design -copy-from gold gold",
        "design -copy-from gate gate",
        "miter -equiv -make_assert -flatten gold gate miter",
        "prep -top miter",
        "setundef -init -zero",
    ]
    sections = {
        "options": ["mode prove", f"timeout {config.formal.timeout}"],
        "engines": ["abc pdr"],
        "script": script,
        "files": [f"{n} {p}" for n, p in files] + [f"{renamed[n]} {p}" for n, p in changed],
    }
    workspace.write_sections(job, sections)
