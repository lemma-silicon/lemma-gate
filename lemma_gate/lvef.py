"""LVEF 1.0: what one run shows, in separate dimensions, and what a policy makes of it.

Two things are kept apart here, and docs/LVEF_v1_0.md explains both:

- ``measure`` is the method. It counts and has no threshold.
- ``decide`` applies the rules of the customer, the section ``policy`` of lemma.yaml, to these
  counts, and gives one of seven dispositions with a reason for each rule.

There is no total score and no grade. A number that mixes the dimensions could hide that a run
ended early behind a high kill rate.

Everything is computed from the attestation alone, so anybody who has it can check it.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict

from . import equivalence, scaling
from .classes import CLASSES, OPERATOR
from .config import Config, Mutation, Policy
from .thresholds import is_census, meets, shortfalls

SCHEMA_VERSION = "lvef-1.0"
SINCE = (0, 9, 0)  # the first release that writes these fields
# What an attestation has in addition to those of earlier releases.
KEYS = ("schema_version", "disposition", "disposition_basis", "dimensions", "acceptance_policy",
        "input_roles", "catalogue_settings", "decision_support", "stopped")  # fmt: skip

CRITERIA_MET, CONDITIONAL, REVIEW_REQUIRED = "CRITERIA_MET", "CONDITIONAL", "REVIEW_REQUIRED"
INCOMPLETE, INCONCLUSIVE = "INCOMPLETE", "INCONCLUSIVE"
UNSUPPORTED, NOT_ASSESSED = "UNSUPPORTED", "NOT_ASSESSED"
DISPOSITIONS = (CRITERIA_MET, CONDITIONAL, REVIEW_REQUIRED, INCOMPLETE, INCONCLUSIVE, UNSUPPORTED,
                NOT_ASSESSED)  # fmt: skip
MEANING = {
    CRITERIA_MET: "Every criterion of the policy is met, and no point is open.",
    CONDITIONAL: "Every criterion of the policy is met. The open points need a person who accepts "
    "or closes them.",
    REVIEW_REQUIRED: "A criterion is not met, and nothing that is unfinished or undecided could "
    "change that.",
    INCOMPLETE: "A limit of time or memory, or a tool error, kept required checks from ending. "
    "This says nothing against the design or its assertions.",
    INCONCLUSIVE: "The checks ended, but too much is undecided to say whether the criteria are "
    "met.",
    UNSUPPORTED: "The open-source front end or engine cannot read the design or a property. This "
    "says nothing against the design or its assertions.",
    NOT_ASSESSED: "Nothing was assessed.",
}
# The result of one criterion.
MET, NOT_MET, NOT_EVALUATED = "MET", "NOT_MET", "NOT_EVALUATED"

DEVELOPMENT, HOLDOUT = "DEVELOPMENT", "PREDECLARED_HOLDOUT"
NOT_REPLAYED, IDENTICAL = "NOT_REPLAYED", "REPLAYED_IDENTICAL"
DIFFERENT = "REPLAYED_DIFFERENT"
SAMPLE, CENSUS, MIXED = "SAMPLE", "CENSUS", "MIXED"
SPLITS = ("held_out", "tuning")

DECISION_SUPPORT = (
    "This record supports an engineering decision. It does not say that the design, the block or "
    "the silicon is correct, complete or ready for release, and it replaces no sign-off."
)
CATALOGUE = (
    "The catalogue holds the faults that the operators of lemma-gate make in the named files under "
    "these settings. It is no list of the faults that the design can have, and nothing is claimed "
    "about a fault outside of it."
)
INTERVAL = (
    "95 % Wilson score interval. For a sample it covers the sampling error for the faults of this "
    "catalogue. If every fault was graded, it reads them as a sample of faults like them. It "
    "covers no other error."
)
NO_ASSERTION = "the SVA files contain no concurrent assertion"
_NO_END = re.compile(r"(?:cover|prove|bmc): (TIMEOUT|UNKNOWN|ERROR)\b")
_LIMITS = {"TIMEOUT": "time_limit", "ERROR": "tool_error"}


# --------------------------------------------------------------------- Words for one row


def unfinished(row: dict) -> bool:
    """True for a real difference on which the solver did not get through all assertions."""
    return row["outcome"] == "unresolved" and row.get("class") == equivalence.REAL


def conclusive(row: dict) -> bool:
    return row["class"] != equivalence.UNDECIDED and not unfinished(row)


def _rows(mutation: dict) -> list[dict]:
    return [row for split in SPLITS for row in mutation.get(split, {}).get("mutants", [])]


# ------------------------------------------------------------------------------ Measure


def measure(attestation: dict, held_out_sha256: str = "", replay: str = NOT_REPLAYED) -> dict:
    """The six dimensions. ``held_out_sha256`` is what the config declared before the run."""
    mutation = attestation["stages"]["mutation"]
    mode, why = _mode(mutation, held_out_sha256)
    return {
        "assertion_effectiveness": _effectiveness(mutation),
        "assessment_completeness": _completeness(attestation),
        "classification_certainty": _certainty(mutation),
        "catalogue_scope": _scope(attestation),
        "reproducibility_status": replay,
        "reproducibility_basis": _repeated(attestation, replay),
        "assessment_mode": mode,
        "assessment_mode_basis": why,
    }


def _effectiveness(mutation: dict) -> dict:
    found: dict = {"interval_method": INTERVAL}
    for split in SPLITS:
        score = mutation.get(split)
        if not score:
            found[split] = None
            continue
        mixed = "sampled" in score and score["exhaustive"]["total"] > 0 and _is_sample(mutation)
        basis = MIXED if mixed else SAMPLE if _is_sample(mutation) else CENSUS
        # A rate over a sample and over classes that were graded in full estimates nothing.
        found[split] = {"basis": basis, **_rates(score, interval=not mixed)}
        if mixed:
            found[split]["parts"] = {
                "census": _rates(score["exhaustive"]), "sample": _rates(score["sampled"]),
            }  # fmt: skip
    return found


def _is_sample(mutation: dict) -> bool:
    """Were faults left out that this catalogue could have graded?"""
    if sampling := mutation.get("sampling"):
        return not is_census(sampling)
    coi = mutation.get("coi")
    return mutation["drawn"] < (coi["mutants_in_cone"] if coi else mutation["generated"])


def _rates(score: dict, interval: bool = True) -> dict:
    found = {}
    for name, counted in (
        ("raw", score["total"]),
        ("effective", score["total"] - score["proven_equivalent"]),
    ):
        low, high = scaling.wilson(score["killed"], counted)
        shown = interval and counted > 0
        found[name] = {
            "killed": score["killed"],
            "counted": counted,
            "rate": round(score["killed"] / counted, 6) if counted else None,
            "wilson_95": {"low": round(low, 6), "high": round(high, 6)} if shown else None,
        }
    return found


def _completeness(attestation: dict) -> dict:
    """Did the declared checks end? What they found is not the question here."""
    mutation = attestation["stages"]["mutation"]
    found: dict = {
        "percent": None, "declared": None, "finished": None,
        "not_finished": {"time_limit": 0, "tool_error": 0, "no_result": 0},
        "proof_obligations": _obligations(attestation["stages"]["soundness"]),
        "stopped_by": _stopped(attestation),
    }  # fmt: skip
    if "held_out" not in mutation:
        return found
    rows = _rows(mutation)
    left = Counter(_LIMITS.get(r["engine_status"], "no_result")
                   for r in rows if r["outcome"] == "unresolved")  # fmt: skip
    finished = len(rows) - left.total()
    return found | {
        "percent": _percent(finished, len(rows)), "declared": len(rows), "finished": finished,
        "not_finished": {k: left[k] for k in found["not_finished"]},
    }  # fmt: skip


def _obligations(soundness: dict) -> dict:
    """The assertions that have an unbounded proof or a counterexample, of all that were read."""
    if soundness["status"] == "NOT_RUN":
        return {"declared": None, "finished": None}
    failed = {f["assertion"] for f in soundness["failures"]}
    names = {*soundness["assertions"], *failed, *soundness["unproven"]}
    if soundness["prove"] == "PASS" and not failed:
        finished = names
    elif soundness["unproven"]:
        finished = names - set(soundness["unproven"])
    else:
        finished = failed
    return {"declared": len(names), "finished": len(finished)}


def _stopped(attestation: dict) -> dict | None:
    """The limit that ended the run before the faults were graded, or None."""
    if stop := attestation.get("stopped"):
        return stop
    for name in ("soundness", "non_vacuity"):
        for reason in attestation["stages"][name].get("reasons", []):
            if match := _NO_END.match(reason):
                kind = _LIMITS.get(match[1], "no_result")
                return {"kind": kind, "stage": name, "detail": reason}
    if attestation["stages"]["soundness"].get("unproven"):
        detail = "no unbounded proof in the time limit"
        return {"kind": "time_limit", "stage": "soundness", "detail": detail}
    return None


def _certainty(mutation: dict) -> dict:
    """How many of the graded faults have a class that nothing can change any more?"""
    rows = _rows(mutation)
    if not rows:
        return {"percent": None, "classified": None, "conclusive": None, "undecided": None,
                "undecided_equivalence": None, "undecided_check_not_finished": None}  # fmt: skip
    clear = sum(map(conclusive, rows))
    stopped = sum(map(unfinished, rows))
    return {
        "percent": _percent(clear, len(rows)), "classified": len(rows), "conclusive": clear,
        "undecided": len(rows) - clear,
        "undecided_equivalence": len(rows) - clear - stopped,
        "undecided_check_not_finished": stopped,
    }  # fmt: skip


def _scope(attestation: dict) -> dict:
    """What was in the catalogue, and what became of each part of it.

    For the faults: generated = completed + inconclusive + excluded. ``unsupported`` counts the
    statements of the suite that the engine cannot check.
    """
    mutation, suite = attestation["stages"]["mutation"], attestation.get("suite", {})
    aside = [a["name"] for a in suite.get("set_aside", [])]
    unread = attestation.get("stopped", {}).get("kind") == "unsupported"
    made = mutation.get("fault_classes", [OPERATOR])
    known = attestation["stages"]["non_vacuity"].get("known_unreached", [])
    found = {
        "completed": None, "excluded": None, "inconclusive": None,
        "unsupported": len(aside) + unread,
        "faults": None,
        "statements_set_aside": aside,
        "statements_not_triggered": list(known),
        "fault_classes": list(made),
        "fault_classes_not_declared": [c for c in CLASSES if c not in made],
        "mutated_files": list(attestation["settings"]["mutated_files"]),
        "statement": CATALOGUE,
    }  # fmt: skip
    if "held_out" not in mutation:
        return found
    rows, coi = _rows(mutation), mutation.get("coi")
    outside = coi["mutants_before"] - coi["mutants_in_cone"] if coi else 0
    excluded = {
        "outside_the_declared_cone": outside,
        "not_drawn": mutation["generated"] - outside - mutation["drawn"],
        "does_not_elaborate": len(mutation["stillborn"]),
        "no_effect_on_the_netlist": len(mutation["inactive"]),
        "same_circuit_as_another": len(mutation.get("duplicates", [])),
    }
    clear = sum(map(conclusive, rows))
    return found | {
        "completed": clear, "excluded": sum(excluded.values()), "inconclusive": len(rows) - clear,
        "faults": {"generated": mutation["generated"], "graded": len(rows), "excluded": excluded},
    }  # fmt: skip


def _mode(mutation: dict, declared: str) -> tuple[str, str]:
    """Was the held-out set fixed and hidden before the run? Only the config can say so."""
    if "held_out" not in mutation:
        return DEVELOPMENT, "No held-out set was graded."
    if not declared:
        return DEVELOPMENT, "The policy declares no hash of the held-out set."
    if declared != mutation["commitments"]["held_out_sha256"]:
        return DEVELOPMENT, "The held-out set is not the one that the policy declares."
    if not mutation["salted"]:
        return DEVELOPMENT, (
            "The hash of the held-out set was declared, but the split is public: anybody who has "
            "the RTL and the seed can compute it."
        )
    return HOLDOUT, (
        "The held-out set has the hash that the policy declares, and a secret salt chose it. That "
        "the declaration is older than the run is shown by the history of the config, not here."
    )


def _repeated(attestation: dict, replay: str) -> str:
    words = {
        NOT_REPLAYED: "The run was not repeated.",
        IDENTICAL: "A second run in a new directory on the same host gave the same result.",
        DIFFERENT: "A second run in a new directory on the same host gave another result.",
    }[replay]
    source = attestation["source"]
    place = "The inputs are in no git commit."
    if source["git_commit"]:
        place = ("An input differs from the git commit." if source["git_dirty"]
                 else "The inputs are those of the git commit.")  # fmt: skip
    return f"{words} Every input is named with its SHA-256 and every tool with its version. {place}"


def _percent(part: int, whole: int) -> float | None:
    """With two digits, and never 100.0 unless it is all of it."""
    if not whole:
        return None
    return 100.0 if part == whole else min(99.99, round(100 * part / whole, 2))


# ------------------------------------------------------------------------------- Decide


def policy_record(policy: Policy, declared: bool) -> dict:
    values = {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(policy).items()}
    return {**values, "declared_by_customer": declared}


def decide(attestation: dict, dimensions: dict, policy: dict) -> tuple[str, dict]:
    """The disposition, and what it rests on: each criterion, and each open point."""
    criteria = [*_prerequisites(attestation), *_rules(attestation, dimensions, policy)]
    points = open_points(attestation, dimensions, policy)
    results = {c["result"] for c in criteria}
    reasons = attestation["stages"]["soundness"].get("reasons", [])
    if UNSUPPORTED in results:
        found = UNSUPPORTED
    elif NO_ASSERTION in reasons:
        found = NOT_ASSESSED
    elif NOT_MET in results:
        found = REVIEW_REQUIRED
    elif INCOMPLETE in results or "stopped" in attestation:
        found = INCOMPLETE
    elif INCONCLUSIVE in results:
        found = INCONCLUSIVE
    elif NOT_EVALUATED in results:
        found = NOT_ASSESSED
    else:
        found = CONDITIONAL if points else CRITERIA_MET
    return found, {"meaning": MEANING[found], "criteria": criteria, "open_points": points}


def _criterion(name: str, set_by: str, requirement: str, result: str, measured: str) -> dict:
    return {"id": name, "set_by": set_by, "requirement": requirement, "result": result,
            "measured": measured}  # fmt: skip


def _prerequisites(attestation: dict) -> list[dict]:
    """What the method needs before a kill rate means anything. No policy can switch it off."""
    stages, stop = attestation["stages"], attestation.get("stopped", {})
    names = [n for n in ("lint", "portability", "port_only") if n in stages]
    failed = [n for n in names if stages[n]["status"] == "FAIL"]
    result = NOT_MET if failed else MET
    measured = f"failed: {', '.join(failed)}" if failed else "no finding"
    errors = [m for run in ("rtl_strict", "rtl_with_sva") for m in stages["lint"][run]["messages"]
              if m["severity"] == "error"]  # fmt: skip
    if beyond := [m for m in errors if m["rule"] == "UNSUPPORTED"]:
        result, measured = UNSUPPORTED, beyond[0]["message"]
    if stages["lint"]["status"] == "NOT_RUN":
        result, measured = NOT_EVALUATED, "not run"
    if stop.get("kind") == "unsupported":
        result, measured = UNSUPPORTED, stop["detail"]
    return [
        _criterion("static_checks", "method",
                   "the RTL and the assertions elaborate, without a lint or portability finding",
                   result, measured),
        _stage("assertions_hold", "every assertion has an unbounded proof on the design",
               stages["soundness"], stop, "soundness"),
        _stage("assertions_exercised", "every cover and every trigger is reached",
               stages["non_vacuity"], stop, "non_vacuity"),
    ]  # fmt: skip


def _stage(name: str, requirement: str, stage: dict, stop: dict, key: str) -> dict:
    """A counterexample is a result. A limit of the runner is none."""
    if stop.get("stage") == key:
        return _criterion(name, "method", requirement, INCOMPLETE, stop["detail"])
    if stage["status"] == "NOT_RUN":
        return _criterion(name, "method", requirement, NOT_EVALUATED, "not run")
    reasons = stage.get("reasons", [])
    result = MET if stage["status"] == "PASS" else NOT_MET
    if result == NOT_MET and not stage.get("failures"):
        ended = [m[1] for r in reasons if (m := _NO_END.match(r))]
        if any(r.startswith("bmc: ERROR") for r in reasons) and not stage["assertions"]:
            result = UNSUPPORTED  # Verilator has read it before, and the engine did not
        elif ended or stage.get("unproven"):
            # A search that is cut off can miss the list of the assertions too.
            others = [r for r in reasons if not _NO_END.match(r)
                      and not r.startswith(("no unbounded proof", "not elaborated"))]  # fmt: skip
            result = NOT_MET if others else INCOMPLETE
    return _criterion(name, "method", requirement, result, "; ".join(reasons) or "all of them")


def _rules(attestation: dict, dimensions: dict, policy: dict) -> list[dict]:
    """The criteria of the customer."""
    mutation = attestation["stages"]["mutation"]
    stop = attestation.get("stopped", {})
    found = [_effective_enough(name, mutation, policy, stop) for name in SPLITS]
    for name, key, part, whole, short, what in (
        ("completeness", "assessment_completeness", "finished", "declared", INCOMPLETE,
         "of the declared fault checks ended"),
        ("certainty", "classification_certainty", "conclusive", "classified", INCONCLUSIVE,
         "of the graded faults have a conclusive class"),
    ):  # fmt: skip
        counts, least = dimensions[key], policy[f"min_{name}"]
        result, measured = NOT_EVALUATED, "nothing was graded"
        if counts[whole]:
            result = MET if meets(counts[part], counts[whole], least) else short
            measured = f"{counts[part]} of {counts[whole]}, {counts['percent']:g} %"
        found.append(_criterion(name, "policy", f"at least {100 * least:g} % {what}", result,
                                measured))  # fmt: skip
    audit = attestation["settings"].get("assurance", {}).get("fail_on", [])
    if audit:
        record = attestation["assertion_assurance_record"]
        kinds = Counter(f["kind"] for f in record.get("findings", []) if f["kind"] in audit)
        result = {"FAIL": NOT_MET, "PASS": MET}.get(record["status"], NOT_EVALUATED)
        if stop.get("stage") == "assurance":
            result = INCOMPLETE
        said = ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())) or "no finding"
        wanted = f"the audit finds no {', '.join(audit)}"
        found.append(_criterion("assertion_audit", "policy", wanted, result, said))
    mode = dimensions["assessment_mode"]
    if policy["require_predeclared_holdout"] or policy["held_out_sha256"]:
        graded = "held_out" in mutation
        result = MET if mode == HOLDOUT else NOT_MET if graded else NOT_EVALUATED
        found.append(_criterion("predeclared_holdout", "policy",
                                "the held-out set was declared before the run and hidden",
                                result, dimensions["assessment_mode_basis"]))  # fmt: skip
    status = dimensions["reproducibility_status"]
    if policy["require_replay"] or status == DIFFERENT:
        result = {IDENTICAL: MET, DIFFERENT: INCONCLUSIVE}.get(status, INCOMPLETE)
        found.append(_criterion("replay", "policy", "a second run gives the same result", result,
                                status))  # fmt: skip
    return found


def _effective_enough(split: str, mutation: dict, policy: dict, stop: dict) -> dict:
    """Is the rate high enough? If not: could the faults without a result still change that?"""
    least = policy["min_held_out_effectiveness" if split == "held_out"
                   else "min_tuning_effectiveness"]  # fmt: skip
    basis, name = policy["basis"], f"{split}_effectiveness"
    requirement = f"{split.replace('_', '-')} {basis} kill rate of at least {100 * least:g} %"
    if policy["require_lower_bound"]:
        requirement += ", also of the lower end of the 95 % interval of a sample"
    if stop.get("stage") == "mutation":
        return _criterion(name, "policy", requirement, INCOMPLETE, stop["detail"])
    if split not in mutation:
        return _criterion(name, "policy", requirement, NOT_EVALUATED, "nothing was graded")
    score = mutation[split]
    settings = Mutation(
        threshold_basis=basis, strict_ci_gate=policy["require_lower_bound"],
        strict_coverage_classes=tuple(mutation.get("strict_coverage", {}).get("classes", ())),
    )  # fmt: skip
    census = is_census(mutation.get("sampling", {}))
    why = shortfalls(split, score, settings, least, census)
    counted = score["total"] - (score["proven_equivalent"] if basis == "effective" else 0)
    measured = f"{score['killed']} of {counted}"
    if not why:
        return _criterion(name, "policy", requirement, MET, measured)
    result = NOT_MET
    if not counted:
        result = INCONCLUSIVE  # there was no fault that an assertion could notice
    elif not shortfalls(split, _at_best(score), settings, least, census):
        open_checks = any(r["outcome"] == "unresolved" and r["class"] != equivalence.EQUIVALENT
                          for r in score["mutants"])  # fmt: skip
        result = INCOMPLETE if open_checks else INCONCLUSIVE
    return _criterion(name, "policy", requirement, result, f"{measured}; {'; '.join(why)}")


def _at_best(score: dict) -> dict:
    """The score if each open question had the best answer that it still can have.

    A check that did not end could have killed its fault. A fault that all assertions pass, and of
    which nobody knows whether it changes an output, could be equivalent.
    """
    rows = []
    for row in score["mutants"]:
        if row["outcome"] == "unresolved" and row["class"] != equivalence.EQUIVALENT:
            row = {**row, "class": equivalence.KILLED}
        elif row["class"] == equivalence.UNDECIDED:
            row = {**row, "class": equivalence.EQUIVALENT}
        rows.append(row)
    return {**equivalence.summarize(rows), "mutants": rows}


def open_points(attestation: dict, dimensions: dict, policy: dict) -> list[dict]:
    """What a person has to accept or close, also if every criterion is met."""
    found: list[dict] = []

    def add(kind: str, count: int, one: str, more: str, detail: str = "") -> None:
        if count:
            text = (one if count == 1 else more) + detail
            found.append({"kind": kind, "count": count, "text": text})

    certainty, scope = dimensions["classification_certainty"], dimensions["catalogue_scope"]
    not_finished = sum(dimensions["assessment_completeness"]["not_finished"].values())
    add("check_not_finished", not_finished, "fault check ended without a result",
        "fault checks ended without a result")  # fmt: skip
    add(
        "undecided_equivalence",
        certainty["undecided_equivalence"] or 0,
        "fault may or may not change an output",
        "faults may or may not change an output",
    )
    classes = policy["review_open_faults"]
    rows = [r for r in _rows(attestation["stages"]["mutation"])
            if r["class"] in (equivalence.REAL, equivalence.UNDECIDED)
            and r.get("fault_class", OPERATOR) in classes]  # fmt: skip
    add("open_fault_for_review", len(rows), "open fault of a class that the policy names",
        "open faults of the classes that the policy names")  # fmt: skip
    add("statement_set_aside", len(scope["statements_set_aside"]),
        "statement of the suite was not checked, because the engine cannot",
        "statements of the suite were not checked, because the engine cannot")  # fmt: skip
    add("not_triggered", len(scope["statements_not_triggered"]),
        "cover or trigger is not reached within the depth, as the config says",
        "covers or triggers are not reached within the depth, as the config says")  # fmt: skip
    record = attestation.get("assertion_assurance_record", {})
    kinds = Counter(f["kind"] for f in record.get("findings", []))
    add("audit_finding", kinds.total(), "finding about the assertions that pass: ",
        "findings about the assertions that pass: ",
        ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())))  # fmt: skip
    return found


# -------------------------------------------------------------------------- The record


def complete(attestation: dict, config: Config, extra_sva: tuple[str, ...] = (),
             replay: str = NOT_REPLAYED) -> dict:  # fmt: skip
    """The attestation with the fields of LVEF 1.0. The digest comes after this."""
    policy = policy_record(config.policy, config.policy_declared)
    dimensions = measure(attestation, config.policy.held_out_sha256, replay)
    disposition, basis = decide(attestation, dimensions, policy)
    return {
        **attestation,
        "schema_version": SCHEMA_VERSION,
        "disposition": disposition,
        "disposition_basis": basis,
        "dimensions": dimensions,
        "acceptance_policy": policy,
        "input_roles": _roles(config, extra_sva),
        "catalogue_settings": _settings(config, attestation["stages"]["mutation"]),
        "decision_support": DECISION_SUPPORT,
    }


def _roles(config: Config, extra_sva: tuple[str, ...]) -> dict[str, str]:
    roles = {config.name(config.path): "config"}
    for role, paths in (("rtl", config.rtl), ("header", config.headers), ("sva", config.sva)):
        roles |= {config.name(p): role for p in paths}
    return dict(sorted((roles | dict.fromkeys(extra_sva, "sva")).items()))


def _settings(config: Config, mutation: dict) -> dict:
    """What decides which faults are made, drawn and graded, and how hard the solvers try."""
    m, f = config.mutation, config.formal
    return {
        "seed": m.seed, "salted": mutation.get("salted"),
        "held_out_fraction": m.held_out_fraction,
        "fault_classes": list(m.fault_classes),
        "strict_coverage_classes": list(m.strict_coverage_classes),
        "coi_targets": list(m.coi_targets), "targets": list(m.targets),
        "sampling": m.sampling, "max_mutants": m.max_mutants,
        "max_mutants_per_split": m.max_mutants_per_split,
        "inline_assertions": config.suite.inline, "defines": dict(sorted(config.defines.items())),
        "depth": f.depth, "engines": [f.bmc_engine, f.prove_engine, f.cover_engine],
        "equivalence": m.equivalence, "equivalence_engine": m.equivalence_engine,
        "cone_slicing": m.cone_slicing, "history_registers": f.history_registers,
        "timeouts": {"formal": f.timeout, "mutation": m.timeout,
                     "equivalence": m.equivalence_timeout},
    }  # fmt: skip


def is_record(attestation: dict) -> bool:
    return attestation.get("schema_version") == SCHEMA_VERSION


def of(attestation: dict) -> dict:
    """{"disposition", "disposition_basis", "dimensions", "acceptance_policy"} of any attestation.

    An attestation from before LVEF 1.0 holds none of them. They are then worked out here with the
    thresholds of its gate, for the exports, which have to tell a failed criterion from a limit of
    the runner. No report shows them as if the attestation held them.
    """
    names = ("disposition", "disposition_basis", "dimensions", "acceptance_policy")
    if is_record(attestation):
        return {name: attestation[name] for name in names}
    mutation = attestation["stages"]["mutation"]
    policy = Policy(
        min_tuning_effectiveness=mutation.get("tuning", {}).get("threshold", 0.9),
        min_held_out_effectiveness=mutation.get("held_out", {}).get("threshold", 0.9),
        basis=mutation.get("threshold_basis", "effective"),
        require_lower_bound=mutation.get("strict_ci_gate", False),
    )
    rules = policy_record(policy, False)
    dimensions = measure(attestation)
    disposition, basis = decide(attestation, dimensions, rules)
    return dict(zip(names, (disposition, basis, dimensions, rules), strict=True))


def result_of(attestation: dict, name: str) -> str:
    """The result of one criterion, or NOT_EVALUATED if there is none of this name."""
    for criterion in of(attestation)["disposition_basis"]["criteria"]:
        if criterion["id"] == name:
            return criterion["result"]
    return NOT_EVALUATED
