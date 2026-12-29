"""Would the suite have found a bug that really happened?

A planted fault is a model of a bug. This module takes real ones: files of open-source projects
as they were before and after a commit that corrected them. The suite is proven on the corrected
file and graded there with planted faults, as always. Then the whole file is replaced by the one
from before the commit, and that change is graded like a single planted fault: with the same three
stages and the same budgets. So the two numbers, the certified kill rate and the recall of real
defects, come from one engine.

A handful of defects that a person chose is no sample of all bugs. The recall is a count, and no
interval stands beside it.
"""

import hashlib
import re
from collections.abc import Callable
from pathlib import Path

import yaml

from lemma_gate import equivalence, formal, pipeline
from lemma_gate.config import Config, ConfigError, load
from lemma_gate.mutate import Mutant
from lemma_gate.report import cross_host_digest
from lemma_gate.tools import ToolError
from lemma_gate.verdicts import DESIGN, ESCAPE, KILLED, KILLED_LATE, MASKED, PROTOCOL

FORMAT = "lemma-real-defects/1"
FIELDS = {"id", "title", "upstream", "commit", "date", "message", "path", "license", "config",
          "fixed", "defective"}  # fmt: skip
FOUND = (KILLED, KILLED_LATE)
# How the suites were written. A manifest says ``suites: blind`` only if its folder shows it.
CLOCK = "stopped_by_the_clock"  # how many faults had a check that it stopped
DEPENDS = (CLOCK, "cross_host_sha256")  # what then depends on the machine
BASIS = {
    "informed": "a count of chosen defects, not a sample; the suites were written with knowledge "
                "of them",
    "blind": "a count, not a sample; a script chose the defects, and the suites were sealed before "
             "their author saw a module, a defect or a fix",
}  # fmt: skip
REFUSED = "REFUSED_BY_FRONT_END"
WORDS = {
    KILLED: "found",
    KILLED_LATE: "found",
    ESCAPE: "missed: no assertion can fail on it, at any depth",
    MASKED: "missed: an assumption hides it",
    PROTOCOL: "missed: an output qualifier excuses it",
    REFUSED: "refused by the front end before any assertion",
    DESIGN: "no output differs with these parameters",
}


def read(manifest: Path) -> list[dict]:
    """The entries of a manifest. Every file must have the hash that stands there."""
    raw = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("version") != 1 or not raw.get("defects"):
        raise ConfigError(f"{manifest.name}: 'version: 1' and a list 'defects' are needed")
    for entry in raw["defects"]:
        name = entry.get("id", "?")
        if set(entry) != FIELDS:
            raise ConfigError(f"{manifest.name}: {name} needs exactly {', '.join(sorted(FIELDS))}")
        if not re.fullmatch(r"[0-9a-f]{40}", str(entry["commit"])):
            raise ConfigError(f"{manifest.name}: {name}: 'commit' must be a full commit id")
        for side in ("fixed", "defective"):
            path = manifest.parent / entry[side]["file"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != entry[side]["sha256"]:
                raise ConfigError(f"{manifest.name}: {path.name} is not the {side} file of {name}")
    if raw.get("suites", "informed") not in BASIS:
        raise ConfigError(f"{manifest.name}: 'suites' is one of {', '.join(BASIS)}")
    if len({e["id"] for e in raw["defects"]}) < len(raw["defects"]):
        raise ConfigError(f"{manifest.name}: two defects have the same id")
    return raw["defects"]


def as_fault(config: Config, entry: dict, folder: Path) -> Mutant:
    """The step from the corrected file back to the defective one, as one edit of that file."""
    fixed = (folder / entry["fixed"]["file"]).resolve()
    if fixed not in config.rtl:
        raise ConfigError(f"{entry['id']}: {config.path.name} does not read {fixed.name}")
    before = fixed.read_text(encoding="utf-8")
    after = (folder / entry["defective"]["file"]).read_text(encoding="utf-8")
    return Mutant(
        id=f"historical_{entry['id']}", file=config.name(fixed), line=1, column=1,
        category="historical", original="", replacement=after, start=0, end=len(before),
        source_sha256=entry["fixed"]["sha256"], note=entry["title"],
    )  # fmt: skip


def meet(config: Config, entry: dict, folder: Path, out: Path) -> dict:
    """What the suite says about the defective file."""
    workspace = formal.Workspace(config, out)
    fault = as_fault(config, entry, folder)
    try:
        graded = formal.grade(workspace, [fault], 1)
    except ToolError:
        if why := refusal(workspace.path / "mutants" / fault.id):
            return {"class": REFUSED, "found": False, "assertions": [], "depth": None,
                    "front_end": why}  # fmt: skip
        raise
    prover = equivalence.prover(workspace)
    row = prover.classify(graded, [fault], 1)["mutants"][0]
    return {
        "class": row["class"],
        "found": row["class"] in FOUND,
        "assertions": row["killed_by"],
        "depth": row.get("kill_depth"),
        **({"masked_by": row["masked_by"]} if row.get("masked_by") else {}),
        **({"stopped_by": row["stopped_by"]} if row.get("stopped_by") else {}),
    }


def refusal(job: Path) -> str:
    """The first error of the front end about the RTL, for example a reset whose level does not
    fit its edge. "" if the job ended for another reason."""
    log = job / "model" / "design.log"
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    found = re.search(r"^\S+:(\d+): ERROR: (.+)$", text, re.MULTILINE)
    return f"line {found[1]}: {found[2]}" if found and "elaboration failed" in text else ""


def grade(config: Config, out: Path, jobs: int) -> dict:
    """The grade of the suite with planted faults, in short."""
    record = pipeline.run_check(config, out, jobs)
    mutation = record["stages"]["mutation"]
    if mutation["status"] == "NOT_RUN":
        raise ConfigError(f"{config.top}: the suite does not hold on the corrected design")
    short = {}
    for split in ("tuning", "held_out"):
        score = mutation[split]
        short[split] = {
            "killed": score["killed"],
            "of": score["total"] - score["proven_equivalent_design"],
            "certified_kill_rate": score["certified_kill_rate"],
        }
    # The wall clock is only a fuse, and another machine reaches it at another fault. So the digest
    # of such a grade is not the same everywhere, and the record says how many faults it stopped.
    rows = [m for split in ("tuning", "held_out") for m in mutation[split]["mutants"]]
    stopped = sum(m.get("stopped_by") == "time_limit" for m in rows)
    return {
        "disposition": record["disposition"],
        **short,
        **({CLOCK: stopped} if stopped else {}),
        "cross_host_sha256": cross_host_digest(record),
    }


def same(found: dict, recorded: dict) -> tuple[bool, list[str]]:
    """Is it the recorded result? And the defects whose digest says nothing, because the wall clock
    stopped a check of one of the two grades. All the rest has to be equal there too."""
    open_ = []

    def rest(record: dict, names: list[str]) -> dict:
        rows = []
        for row in record["defects"]:
            planted = dict(row.get("planted_faults", {}))
            if row["id"] in names:
                planted = {k: v for k, v in planted.items() if k not in DEPENDS}
            rows.append({**row, "planted_faults": planted})
        return {**record, "defects": rows}

    for record in (found, recorded):
        open_ += [r["id"] for r in record["defects"] if r.get("planted_faults", {}).get(CLOCK)]
    names = sorted(set(open_))
    return rest(found, names) == rest(recorded, names), names


def run(
    manifest: Path,
    out: Path,
    jobs: int,
    only: str = "",
    planted: bool = True,
    progress: Callable[[str], None] = lambda _: None,
) -> dict:
    """Every defect of the manifest, or only one. Without ``planted``, no fault is planted."""
    folder, rows = manifest.parent, []
    entries = [e for e in read(manifest) if only in ("", e["id"])]
    if not entries:
        raise ConfigError(f"{manifest.name} has no defect {only}")
    for entry in entries:
        config = load(folder / entry["config"])
        row = {k: str(v) for k, v in entry.items() if k not in ("config", "fixed", "defective")}
        row["sha256"] = {side: entry[side]["sha256"] for side in ("fixed", "defective")}
        if planted:
            row["planted_faults"] = grade(config, out / entry["id"], jobs)
        row["historical_defect"] = meet(config, entry, folder, out / f"{entry['id']}_defective")
        rows.append(row)
        found = row["historical_defect"]
        by = f" by {found['assertions'][0]}, cycle {found['depth']}" if found["found"] else ""
        progress(f"{entry['id']:<16} {WORDS.get(found['class'], 'not decided')}{by}")
    how = yaml.safe_load(manifest.read_text(encoding="utf-8")).get("suites", "informed")
    return {"format": FORMAT, "recall": recall(rows, how), "defects": rows}


def recall(rows: list[dict], how: str = "informed") -> dict:
    """found / of, for the defects that the suite got to judge. Two kinds are counted apart: a file
    that the front end refuses, because then no assertion found anything, and a defect that no
    output shows with these parameters. One that no check could settle stays in, as not found."""
    kinds = [r["historical_defect"]["class"] for r in rows]
    of = [k for k in kinds if k not in (DESIGN, REFUSED)]
    return {
        "found": sum(k in FOUND for k in of),
        "of": len(of),
        "refused_by_front_end": kinds.count(REFUSED),
        "not_visible": kinds.count(DESIGN),
        "undecided": sum(k not in (*FOUND, ESCAPE, MASKED, PROTOCOL) for k in of),
        "basis": BASIS[how],
    }


def text(record: dict) -> str:
    """The same as a table in Markdown."""
    seen = record["recall"]
    first = f"Real-defect recall: {seen['found']} of {seen['of']}"
    if apart := seen["refused_by_front_end"]:
        first += f", and {apart} more that the front end refused before any assertion"
    lines = [
        first,
        "",
        "| Defect | Upstream commit | Found by | Cycle | Certified kill rate of the suite |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in record["defects"]:
        found, planted = row["historical_defect"], row.get("planted_faults")
        name = row["upstream"].removeprefix("https://github.com/")
        link = f"[{name}@{row['commit'][:7]}]({row['upstream']}/commit/{row['commit']})"
        by = f"`{found['assertions'][0]}`" if found["found"] else WORDS.get(found["class"], "?")
        rate = "-"
        if planted:  # the two halves are never added up
            rate = "<br>".join(
                f"{words} {half['killed']} of {half['of']}, "
                f"{100 * half['certified_kill_rate']:.4g} %"
                for words, half in (
                    ("held-out", planted["held_out"]),
                    ("tuning", planted["tuning"]),
                )
            )
            if stopped := planted.get(CLOCK):
                rate += f"<br>the clock stopped a check of {stopped}"
        lines.append(f"| {row['title']} | {link} | {by} | {found['depth'] or '-'} | {rate} |")
    return "\n".join(lines) + "\n"
