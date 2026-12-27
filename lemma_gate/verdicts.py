"""The classes that a graded mutant can get, and the kill rates that follow from them.

There are two methods, see ``mutation.method`` in config.py.

``certified`` is the method of lemma-gate 1.0. A mutant leaves the denominator of the Certified
Kill Rate only if it is proven equal to the design without any assumption of a user:

    KILLED_SIM                an assertion fails in the simulation before the proofs, and the trace
                              is in the record
    KILLED                    an assertion fails within formal.depth
    KILLED_LATE               an assertion fails, and only after formal.depth
    PROVEN_EQUIVALENT_DESIGN  no output ever differs, whatever the environment does
    ASSUMPTION_MASKED         an output can differ, but not while the assume properties hold
    EQUIVALENT_UNDER_PROTOCOL an output can differ, but only where output_qualifiers excuse it
    CERTIFIED_ESCAPE          an output can differ, and no assertion fails at any depth
    UNDECIDED_EFFORT          the effort budget ended before a kill or a proof
    EQUIV_UNDECIDED           no assertion fails at any depth, and nobody knows if an output differs

``bounded`` is the method of the releases before 1.0. Sealed records are replayed with it.
"""

from __future__ import annotations

from collections.abc import Callable

KILLED, KILLED_LATE, KILLED_SIM = "KILLED", "KILLED_LATE", "KILLED_SIM"
# The method "bounded". UNDECIDED belongs to both.
EQUIVALENT, REAL, UNDECIDED = "PROVEN_EQUIVALENT", "SURVIVED_REAL", "EQUIV_UNDECIDED"
CLASSES = (KILLED, EQUIVALENT, REAL, UNDECIDED)
# The method "certified".
DESIGN, MASKED = "PROVEN_EQUIVALENT_DESIGN", "ASSUMPTION_MASKED"
PROTOCOL = "EQUIVALENT_UNDER_PROTOCOL"
ESCAPE, EFFORT = "CERTIFIED_ESCAPE", "UNDECIDED_EFFORT"
CERTIFIED_CLASSES = (
    KILLED_SIM, KILLED, KILLED_LATE, DESIGN, MASKED, PROTOCOL, ESCAPE, EFFORT, UNDECIDED,
)  # fmt: skip

KILLS = frozenset({KILLED_SIM, KILLED, KILLED_LATE})
# What the effective kill rate leaves out: under the assumptions of the suite nobody can see it.
UNSEEN = frozenset({EQUIVALENT, DESIGN, MASKED})
# A fault that the suite misses, or may miss. A person has to look at it.
OPEN = frozenset({REAL, ESCAPE, EFFORT, UNDECIDED})
# The search for a kill or a proof has ended for good. Nothing that is undecided is in here.
SETTLED = KILLS | {EQUIVALENT, REAL, DESIGN, MASKED, PROTOCOL, ESCAPE}

MEANING = {
    KILLED_SIM: "an assertion fails in the simulation",
    KILLED: "an assertion fails within the depth",
    KILLED_LATE: "an assertion fails, and only after the depth",
    EQUIVALENT: "no output differs under the assumptions of the suite",
    REAL: "an output differs and no assertion fails within the depth",
    DESIGN: "no output differs, with no assume property",
    MASKED: "an output differs, but not while the assume properties hold",
    PROTOCOL: "an output differs only where a declared output qualifier excuses it",
    ESCAPE: "an output differs and the assertions are proven not to see it at any depth",
    EFFORT: "the effort budget ended before a kill or a proof",
    UNDECIDED: "it is not known whether an output differs",
}


def is_certified(score: dict) -> bool:
    """Was this score made with the method ``certified``? Its record has the rate of that name."""
    return "certified_kill_rate" in score


def real(row: dict) -> bool:
    """Is an output known to differ, on a mutant that no assertion killed?"""
    if row["class"] == EFFORT:
        return row["equivalence"]["design"] == "FAIL"
    return row["class"] in (REAL, ESCAPE, PROTOCOL)


def summarize(rows: list[dict], certified: bool = False) -> dict:
    """The counts of each class and the kill rates, also for each fault class if there are any."""
    summary = count(rows, certified)
    if any("fault_class" in r for r in rows):
        names = sorted({r["fault_class"] for r in rows})
        summary["by_fault_class"] = {
            name: count([r for r in rows if r["fault_class"] == name], certified) for name in names
        }
    return summary


def count(rows: list[dict], certified: bool = False) -> dict:
    """The keys up to ``effective_kill_rate`` have the same meaning in both methods:
    ``proven_equivalent`` is what no assertion can see under the assumptions of the suite."""
    counts = {name: sum(r["class"] == name for r in rows) for name in CERTIFIED_CLASSES}
    total = len(rows)
    killed = sum(r["class"] in KILLS for r in rows)
    unseen = sum(r["class"] in UNSEEN for r in rows)
    unknown = sum(r["class"] in (UNDECIDED, EFFORT) and not real(r) for r in rows)
    found = {
        "total": total,
        "killed": killed,
        "proven_equivalent": unseen,
        "survived_real": total - killed - unseen - unknown,
        "equiv_undecided": unknown,
        "raw_kill_rate": rate(killed, total),
        "effective_kill_rate": rate(killed, total - unseen),
    }
    if certified:
        found |= {
            "killed_sim": counts[KILLED_SIM],
            "killed_late": counts[KILLED_LATE],
            "proven_equivalent_design": counts[DESIGN],
            "assumption_masked": counts[MASKED],
            "protocol_equivalent": counts[PROTOCOL],
            "certified_escapes": counts[ESCAPE],
            "undecided_effort": counts[EFFORT],
            "certified_kill_rate": rate(killed, total - counts[DESIGN]),
        }
    return found


def bases(score: dict) -> tuple[str, ...]:
    """The kill rates of a score, the one that says the most first."""
    return ("certified", "effective", "raw") if is_certified(score) else ("effective", "raw")


def columns(score: dict) -> dict[str, str | int]:
    """{title: value}: the counts and the rates of a score, side by side, for every report."""
    if not is_certified(score):
        return {
            "Mutants": score["total"], KILLED: score["killed"],
            EQUIVALENT: score["proven_equivalent"], REAL: score["survived_real"],
            UNDECIDED: score["equiv_undecided"], "Raw kill rate": f"{score['raw_kill_rate']:.2%}",
            "Effective kill rate": f"{score['effective_kill_rate']:.2%}",
        }  # fmt: skip
    known = sum(score[k] for k in ("killed", "proven_equivalent", "protocol_equivalent",
                                   "certified_escapes", "undecided_effort"))  # fmt: skip
    return {
        "Mutants": score["total"], "Killed": score["killed"],
        "Of these in simulation": score["killed_sim"],
        "Of these only after the depth": score["killed_late"],
        "Equivalent to the design": score["proven_equivalent_design"],
        "Masked by assumptions": score["assumption_masked"],
        "Excused by the protocol": score["protocol_equivalent"],
        "Certified escapes": score["certified_escapes"],
        "Undecided": score["undecided_effort"] + score["total"] - known,
        "Raw kill rate": f"{score['raw_kill_rate']:.2%}",
        "Certified kill rate": f"{score['certified_kill_rate']:.2%}",
        "Effective kill rate": f"{score['effective_kill_rate']:.2%}",
    }  # fmt: skip


def because(row: dict) -> str:
    """What the class of a mutant rests on, with the source lines that decide it."""

    def places(rows: list[dict], name: Callable[[dict], str]) -> str:
        return ", ".join(f"{name(r)} ({r['file']}:{r['line']})" for r in rows)

    kind = row["class"]
    if kind in KILLS and "kill_depth" in row:
        return f"{', '.join(row['killed_by'])} fails in cycle {row['kill_depth']}"
    if kind == MASKED:
        together = "together, " if row["masked_jointly"] and len(row["masked_by"]) > 1 else ""
        return f"hidden by {together}{places(row['masked_by'], lambda r: r['name'])}"
    if kind == PROTOCOL:
        rules = places(row["excused_by"], lambda r: f"{r['output']}: {r['qualifier']}")
        return f"excused by {rules}"
    if kind == ESCAPE:
        length = row["equivalence"]["witness_length"]
        seen = f"an output differs in cycle {length}, and" if length else "an output differs, and"
        return f"{seen} no assertion fails at any depth"
    return MEANING[kind] if "equivalence" in row else ""


def denominator(score: dict, basis: str) -> int:
    """How many mutants a rate counts. ``certified`` leaves out only what is equal to the design
    without any assumption of a user."""
    left_out = {
        "raw": 0,
        "effective": score["proven_equivalent"],
        "certified": score.get("proven_equivalent_design", 0),
    }
    return score["total"] - left_out[basis]


def rate(killed: int, total: int) -> float:
    return round(killed / total, 4) if total else 0.0
