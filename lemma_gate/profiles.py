"""Three named sets of rules, so that two people who say "milestone" mean the same thing.

``policy.profile: milestone`` in lemma.yaml fills in every rule and every setting of the catalogue
that the file leaves out. What the file says itself wins, and the record names each such setting.

A profile has a version. Its values never change under the same version: a new value is a new
version, and ``compare`` shows it.

    exploration      a first look at a suite. Nothing blocks, a small sample is enough.
    milestone        a block on its way. The rules are the defaults of the gate, for every fault.
    release_review   before a review that decides. The hidden half has to be declared before the
                     run, a second run has to agree, and nothing may stay undecided.

None of them says that a design is ready for release, not even the last one. They are places to
start, and a customer can change every number.

``STANDARD`` is another thing: the settings that decide which faults exist. Two designs that were
graded with the standard catalogue had the same rules for their faults, whatever their policies are.
Then ``compare`` calls them PROFILE_COMPARABLE and prints what that does not mean.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .classes import CLASSES, SECURITY

# The kinds of open points. ``policy.blocking`` names those that somebody has to close first.
POINTS = (
    "check_not_finished", "effort_used_up", "undecided_equivalence", "open_fault_for_review",
    "open_fault", "assumption_masked", "rate_without_lower_bound", "rtl_copy_suspect",
    "rtl_copy_accepted", "requirement_not_proven", "requirement_tag_astray",
    "statement_set_aside", "not_triggered", "audit_finding", "not_influenced",
)  # fmt: skip
# Without an answer to one of these, nobody knows what a rate that is met is worth.
BLOCKING = (
    "check_not_finished", "open_fault_for_review", "assumption_masked", "rtl_copy_suspect",
    "requirement_not_proven", "statement_set_aside",
)  # fmt: skip
SIGNED = ("rtl_copy_accepted",)  # somebody has decided on it already


@dataclass(frozen=True)
class Profile:
    name: str
    version: str
    purpose: str
    policy: dict = field(default_factory=dict)
    mutation: dict = field(default_factory=dict)


PROFILES = {
    p.name: p
    for p in (
        Profile(
            "exploration", "1", "a first look at a suite",
            {
                "min_tuning_effectiveness": 0.5, "min_held_out_effectiveness": 0.5,
                "basis": "certified", "require_lower_bound": False, "min_completeness": 0.8,
                "min_certainty": 0.8, "review_open_faults": [], "blocking": [],
                "accept_advisory": True,
            },
            {"method": "certified", "fault_classes": list(CLASSES), "max_mutants": 60},
        ),
        Profile(
            "milestone", "1", "a block on its way",
            {
                "min_tuning_effectiveness": 0.9, "min_held_out_effectiveness": 0.9,
                "basis": "certified", "require_lower_bound": True, "min_completeness": 0.95,
                "min_certainty": 0.95, "review_open_faults": list(SECURITY),
                "blocking": list(BLOCKING), "accept_advisory": True,
            },
            {"method": "certified", "fault_classes": list(CLASSES), "max_mutants": 0},
        ),
        Profile(
            "release_review", "1", "before a review that decides",
            {
                "min_tuning_effectiveness": 0.95, "min_held_out_effectiveness": 0.95,
                "basis": "certified", "require_lower_bound": True, "min_completeness": 1.0,
                "min_certainty": 1.0, "review_open_faults": list(CLASSES),
                "blocking": [p for p in POINTS if p not in SIGNED], "accept_advisory": False,
                "require_predeclared_holdout": True, "require_replay": True,
            },
            {"method": "certified", "fault_classes": list(CLASSES), "max_mutants": 0},
        ),
    )
}  # fmt: skip

STANDARD = "lemma-standard/1"
# With these values the operators, and nobody's choice, decide which faults a design gets.
_STANDARD = {
    "method": "certified", "fault_classes": list(CLASSES), "held_out_fraction": 0.4,
    "equivalence": True, "coi_targets": [], "holdout_families": [], "holdout_families_drawn": 0,
}  # fmt: skip


def fill(raw: dict, names: dict[str, str]) -> dict:
    """The settings of a file with those of its profile below them. ``names`` are the rules that can
    stand in ``mutation`` too: a file that sets one there has set it."""
    policy = raw.get("policy")
    profile = PROFILES.get(policy.get("profile", "")) if isinstance(policy, dict) else None
    if not profile:
        return raw
    mutation = raw.get("mutation") or {}
    rules = {k: v for k, v in profile.policy.items() if names.get(k) not in mutation}
    return {
        **raw, "policy": {**rules, **policy}, "mutation": {**profile.mutation, **mutation}
    }  # fmt: skip


def record(name: str, policy: dict, mutation: dict) -> dict | None:
    """What stands in the record about a profile: its version, and each setting that differs."""
    if not name:
        return None
    profile = PROFILES[name]
    changed = [f"policy.{k}" for k, v in profile.policy.items() if policy[k] != v]
    changed += [f"mutation.{k}" for k, v in profile.mutation.items() if mutation[k] != v]
    return {"name": name, "version": profile.version, "changed": sorted(changed)}


def catalogue(settings: dict, engine: str) -> str | None:
    """The name of the standard catalogue if these ``catalogue_settings`` are those of it."""
    from .ast_mutate import SLANG

    same = all(settings.get(k) == v for k, v in _STANDARD.items())
    return STANDARD if same and engine == SLANG else None
