"""``lemma-gate compare``: may two results stand in one trend, and what changed between them?

A kill rate is a fraction of one set of faults, found with one set of tools. If either changes,
the number can move although nobody touched the assertions. So this reads the conditions of both
records before anybody reads their numbers. Each difference gets an effect:

- NOTED: it changes no number, or it is what the numbers are meant to show, such as new assertions.
- CONDITIONAL: the numbers can stand side by side, together with this difference.
- PROFILE: two designs whose faults were made by the same rules, the standard catalogue.
- RESET: the numbers are about different things. The current record starts a new baseline.
- INSUFFICIENT: a record does not hold what the comparison needs.

The strongest effect decides the answer. docs/LVEF_v2_0.md, chapter 12, has the whole table.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import lvef
from .report import DIGEST, SCHEMA, digest
from .tools import without_build_host

COMPARISON = "lemma-gate/comparison/v1"
DIRECT, CONDITIONAL = "DIRECTLY_COMPARABLE", "CONDITIONALLY_COMPARABLE"
RESET, INSUFFICIENT = "BASELINE_RESET_REQUIRED", "INSUFFICIENT_INFO"
PROFILE = "PROFILE_COMPARABLE"
STATES = (DIRECT, CONDITIONAL, PROFILE, RESET, INSUFFICIENT)
EFFECTS = {"NOTED": DIRECT, "CONDITIONAL": CONDITIONAL, "PROFILE": PROFILE, "RESET": RESET,
           "INSUFFICIENT": INSUFFICIENT}  # fmt: skip
MEANING = {
    DIRECT: "Both records grade the same faults in the same way. A difference in the rates is a "
    "difference in what the assertions notice.",
    CONDITIONAL: "The rates can stand side by side only together with the changes below.",
    PROFILE: "Two designs, and the same rules made and judged their faults. The rates can stand in "
    "one table. They are no trend and no ranking.",
    RESET: "The rates are about different things. Do not put them into one trend. The current "
    "record starts a new baseline.",
    INSUFFICIENT: "A record does not hold what a comparison needs.",
}
CROSS_DESIGN = (
    "These are two designs. Each has faults of its own, and some designs are easier to check "
    "than others. A higher rate does not say that its suite is better, that its block has fewer "
    "bugs, or that the team did better work. Compare each block with its own policy first."
)
# Settings that decide which faults are made, drawn and held out.
_CATALOGUE = ("seed", "salted", "held_out_fraction", "fault_classes", "strict_coverage_classes",
              "coi_targets", "targets", "sampling", "max_mutants", "max_mutants_per_split",
              "inline_assertions")  # fmt: skip
# Settings that decide how hard a solver tries.
_EFFORT = ("depth", "engines", "timeouts", "equivalence_engine", "cone_slicing",
           "history_registers")  # fmt: skip
_NO_RULE = ("name", "version", "declared_by_customer", "held_out_sha256")  # of a policy


# What a difference means, by aspect: (effect, why).
_WHY = {
    "module": ("RESET", "These are two designs."),
    "RTL": ("CONDITIONAL", "Another design has other faults. The rates are about two sets of "
            "faults."),
    "assertions": ("NOTED", "This is what the rates are meant to show."),
    "catalogue settings": ("RESET", "Other settings choose other faults."),
    "fault catalogue": ("RESET", "The design is the same, and other faults were graded."),
    "lemma-gate version": ("CONDITIONAL", "Another release can make or judge faults in another "
                           "way. Its release notes say so."),
    "EDA tool versions": ("CONDITIONAL", "Another solver release can decide what was undecided "
                          "before, and the reverse."),
    "solver settings": ("CONDITIONAL", "More depth or time can kill or classify more faults with "
                        "the same assertions."),
    "equivalence check": ("RESET", "Without this check the effective rate is the raw rate, so it "
                          "means something else."),
    "grading method": ("RESET", "bounded stops at formal.depth and leaves out what an assumption "
                       "hides. certified does neither, so the same suite gets other rates."),
    "effort budget": ("CONDITIONAL", "A larger budget can kill or classify more faults with the "
                      "same assertions."),
    "output qualifiers": ("NOTED", "They change how a survivor is listed, and no rate."),
    "assessment mode": ("RESET", "A development number was visible while the assertions were "
                        "written. A predeclared holdout was not."),
    "acceptance policy": ("CONDITIONAL", "The rates can be compared. The dispositions cannot, "
                          "because other rules made them."),
    "name of the policy": ("NOTED", "The name or the version changed. A change of the rules has "
                           "its own line."),
    "platform": ("NOTED", "The digest for all hosts shows whether this matters."),
}  # fmt: skip


class CompareError(ValueError):
    """A file is no whole attestation."""


def read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CompareError(f"cannot read {path}: {error}") from error
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise CompareError(f"{path} is not an attestation of lemma-gate ({SCHEMA})")
    if data.get(DIGEST) != digest(data):
        raise CompareError(f"{path} was changed: its content does not match its digest")
    return data


def files(baseline: Path, current: Path) -> dict:
    return records(read(baseline), read(current))


def records(old: dict, new: dict) -> dict:
    """The answer, every difference with its effect, and what is the same in both."""
    found = _Differences()
    before = [name for name, one in (("baseline", old), ("current", new))
              if not str(one.get("schema_version", "")).startswith("lvef-")]  # fmt: skip
    if before:
        found.add("methodology version", _method(old), _method(new), "INSUFFICIENT",
                  f"LVEF 1.0 is younger than the {' and the '.join(before)} record. Grade it "
                  "again.")  # fmt: skip
    elif old["schema_version"] != new["schema_version"]:
        found.add("methodology version", _method(old), _method(new), "RESET",
                  "The dimensions are not defined in the same way.")  # fmt: skip
    else:
        found.same.append("methodology version")
        _conditions(old, new, found)
    return _answer(old, new, found)


class _Differences:
    """What differs, with its effect, and the aspects that are the same."""

    def __init__(self) -> None:
        self.changes: list[dict] = []
        self.same: list[str] = []

    def add(self, aspect: str, was: object, now: object, effect: str = "", why: str = "") -> None:
        usual = _WHY.get(aspect, ("", ""))
        self.changes.append({"aspect": aspect, "baseline": was, "current": now,
                             "effect": effect or usual[0], "why": why or usual[1]})  # fmt: skip

    def look(self, aspect: str, was: object, now: object) -> None:
        if was == now:
            self.same.append(aspect)
        else:
            self.add(aspect, was, now)


def _conditions(old: dict, new: dict, found: _Differences) -> None:
    both = (old, new)
    if old["top"] != new["top"] and _standard(old) and _standard(old) == _standard(new):
        why = f"These are two designs. Both have the faults of the catalogue {_standard(old)}."
        found.add("module", old["top"], new["top"], "PROFILE", why)
        found.same.append("catalogue profile")
        _judged(old, new, found)
        return
    found.look("module", old["top"], new["top"])
    rtl = [{**_files(one, "rtl"), **_files(one, "header")} for one in both]
    options = [(one["settings"]["parameters"], one["catalogue_settings"]["defines"])
               for one in both]  # fmt: skip
    same_design = rtl[0] == rtl[1] and options[0] == options[1]
    if same_design:
        found.same.append("RTL")
    else:
        found.add("RTL", *(_only_changed(*rtl) if rtl[0] != rtl[1] else options))
    found.look("assertions", *_only_changed(*(_files(one, "sva") for one in both)))
    _catalogue(old, new, found, same_design)
    _judged(old, new, found)


def _standard(record: dict) -> str | None:
    return record["catalogue_settings"].get("profile")


def _judged(old: dict, new: dict, found: _Differences) -> None:
    """The tools, the effort, the mode and the policy. They count for two designs as well."""
    both = (old, new)
    settings = [one["catalogue_settings"] for one in both]
    versions = [{k: without_build_host(v) for k, v in one["tools"].items() if k != "lemma-gate"}
                for one in both]  # fmt: skip
    found.look("lemma-gate version", *(one["tools"]["lemma-gate"] for one in both))
    found.look("EDA tool versions", *_only_changed(*versions))
    found.look("solver settings", *_only_changed(*({k: s[k] for k in _EFFORT} for s in settings)))
    found.look("equivalence check", *(s["equivalence"] for s in settings))
    if any("method" in s for s in settings):
        found.look("grading method", *(s.get("method", "bounded") for s in settings))
    graded = [one["stages"]["mutation"] for one in both]
    for aspect, key in (("effort budget", "effort"), ("output qualifiers", "output_qualifiers")):
        if any(key in one for one in graded) and all("method" in s for s in settings):
            found.look(aspect, *_only_changed(*(one.get(key, {}) for one in graded)))
    found.look("assessment mode", *(one["dimensions"]["assessment_mode"] for one in both))

    policies = [one["acceptance_policy"] for one in both]
    rules = [{k: v for k, v in p.items() if k not in _NO_RULE} for p in policies]
    found.look("acceptance policy", *_only_changed(*rules))
    found.look("name of the policy", *(f"{p['name']}, version {p['version']}" for p in policies))
    hosts = [one.get("container", {}).get("platform", "no container") for one in both]
    found.look("platform", *hosts)
    for name, one in (("baseline", old), ("current", new)):
        _doubts(name, one, found)


def _doubts(name: str, one: dict, found: _Differences) -> None:
    """What makes the rates of one record weaker, also if the other has the same weakness."""
    if "held_out" not in one["stages"]["mutation"]:
        found.add(f"grade of the {name}", "graded", one["disposition"], "INSUFFICIENT",
                  "No fault was graded, so there is no rate to compare.")  # fmt: skip
        return
    done = one["dimensions"]["assessment_completeness"]["percent"]
    if done is not None and done < 100:
        found.add(f"completeness of the {name}", 100.0, done, "CONDITIONAL",
                  "A check that did not end counts as not noticed, so the rate can be too "
                  "low.")  # fmt: skip
    if one["dimensions"]["reproducibility_status"] == lvef.DIFFERENT:
        why = "The same run gave two results, so a small difference means nothing."
        found.add(f"reproducibility of the {name}", lvef.IDENTICAL, lvef.DIFFERENT, "CONDITIONAL",
                  why)  # fmt: skip


def _catalogue(old: dict, new: dict, found: _Differences, same_design: bool) -> None:
    """The faults themselves, and the settings that chose them."""
    settings = [
        {**{k: one["catalogue_settings"][k] for k in _CATALOGUE},
         "mutated_files": one["settings"]["mutated_files"]} for one in (old, new)
    ]  # fmt: skip
    banks = [one["stages"]["mutation"].get("commitments") for one in (old, new)]
    if banks[0] and banks[0] == banks[1]:
        found.same.append("fault catalogue")
        if settings[0] != settings[1]:
            found.add("catalogue settings", *_only_changed(*settings), "NOTED",
                      "Both records have the same faults all the same.")  # fmt: skip
        return
    found.look("catalogue settings", *_only_changed(*settings))
    if same_design and all(banks):
        found.add("fault catalogue", *_only_changed(*banks))


def _method(record: dict) -> str:
    return record.get("schema_version") or f"before LVEF 1.0 ({record['schema']})"


def _files(record: dict, role: str) -> dict[str, str]:
    hashes = record["source"]["files_sha256"]
    return {n: hashes[n] for n, r in record["input_roles"].items() if r == role and n in hashes}


def _only_changed(was: dict, now: dict) -> tuple[dict, dict]:
    names = sorted(n for n in was | now if was.get(n) != now.get(n))
    return {n: was.get(n) for n in names}, {n: now.get(n) for n in names}


def _answer(old: dict, new: dict, differences: _Differences) -> dict:
    changes = differences.changes
    found = max((EFFECTS[c["effect"]] for c in changes), key=STATES.index, default=DIRECT)
    return {
        "schema": COMPARISON,
        "eligibility": found,
        "meaning": MEANING[found],
        "baseline": _named(old),
        "current": _named(new),
        "changes": sorted(changes, key=lambda c: -list(EFFECTS).index(c["effect"])),
        "unchanged": differences.same,
        "rates": _rates(old, new) if found in (DIRECT, CONDITIONAL, PROFILE) else None,
        **({"warning": CROSS_DESIGN} if found == PROFILE else {}),
        "decision_support": lvef.DECISION_SUPPORT,
    }


def _named(record: dict) -> dict:
    return {"top": record["top"], DIGEST: record[DIGEST],
            "disposition": record.get("disposition"), "verdict": record["verdict"],
            "git_commit": record["source"]["git_commit"]}  # fmt: skip


def _rates(old: dict, new: dict) -> list[dict]:
    """The rates side by side. They are left out if they must not be read as a trend."""
    rows = []
    for split in lvef.SPLITS:
        both = [one["dimensions"]["assertion_effectiveness"][split] for one in (old, new)]
        rows += [
            {"split": split, "rate": kind, "baseline": both[0][kind], "current": both[1][kind]}
            for kind in ("certified", "effective", "raw")
            if all(kind in one for one in both)
        ]
    return rows


def text(found: dict) -> str:
    """The answer for a terminal."""
    lines = [found["eligibility"], found["meaning"], ""]
    if "warning" in found:
        lines += [f"WARNING: {found['warning']}", ""]
    for name in ("baseline", "current"):
        one = found[name]
        lines.append(f"{name:<9} {one['top']}  {one['disposition'] or one['verdict']}  "
                     f"{one[DIGEST][:16]}")  # fmt: skip
    lines += ["", "What changed:"]
    for change in found["changes"]:
        lines.append(f"  [{change['effect']}] {change['aspect']}: {_short(change['baseline'])} -> "
                     f"{_short(change['current'])}")  # fmt: skip
        lines.append(f"      {change['why']}")
    if not found["changes"]:
        lines.append("  nothing")
    if found["unchanged"]:
        lines += ["", f"The same in both: {', '.join(found['unchanged'])}"]
    if found["rates"]:
        lines += ["", "Rates, with 95 % intervals if there is one:"]
        lines += [
            f"  {r['split'].replace('_', '-'):<9} {r['rate']:<10} {_rate(r['baseline'])} -> "
            f"{_rate(r['current'])}" for r in found["rates"]
        ]  # fmt: skip
    return "\n".join([*lines, "", found["decision_support"], ""])


def _short(value: object) -> str:
    shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return shown if len(shown) <= 160 else shown[:157] + "..."


def _rate(rate: dict) -> str:
    if rate["rate"] is None:
        return "none"
    ci = rate.get("wilson_95") or rate.get("exact_95")
    between = f" [{ci['low']:.1%}, {ci['high']:.1%}]" if ci else ""
    return f"{rate['killed']}/{rate['counted']} = {rate['rate']:.1%}{between}"
