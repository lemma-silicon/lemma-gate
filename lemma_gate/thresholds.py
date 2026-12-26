"""Does a kill rate meet its threshold? Exact counts are compared, never rounded rates."""

from __future__ import annotations

from fractions import Fraction

from . import scaling
from .config import Mutation


def is_census(sampling: dict) -> bool:
    """True if the sample took in every mutant that there is. Then its rate has no error."""
    return sampling.get("examined") == sampling.get("population_size")


def shortfalls(
    name: str, graded: dict, settings: Mutation, threshold: float, census: bool
) -> list[str]:
    """Why a split does not pass, or an empty list.

    The measured rate of all graded mutants must meet the threshold. With ``strict_ci_gate``, two
    parts must meet it too, each by the number that says something about it: the sample by the
    lower bound of its interval, and the classes that are covered in full by their rate.
    """
    basis = settings.threshold_basis
    if not graded["total"]:
        return [f"the {name} split is empty"]
    if not denominator(graded, basis):
        return [f"every mutant of the {name} split is equivalent, so nothing was graded"]
    reasons = []
    if not meets(graded["killed"], denominator(graded, basis), threshold):
        found = graded[f"{basis}_kill_rate"]
        reasons.append(f"{name} {basis} kill rate {found:.2%} is below {threshold:.2%}")
    if not settings.strict_ci_gate:
        return reasons
    apart = scaling.split_by_coverage(graded, settings.strict_coverage_classes)
    full, sample = apart["exhaustive"], apart["sampled"]
    if denominator(full, basis) and not meets(full["killed"], denominator(full, basis), threshold):
        reasons.append(
            f"{name} {basis} kill rate {full[f'{basis}_kill_rate']:.2%} of the classes with strict "
            f"coverage is below {threshold:.2%}"
        )
    if census or not sample["total"]:
        return reasons
    left = denominator(sample, basis)
    low, _ = scaling.wilson(sample["killed"], left)
    if low < threshold:
        rate = sample["killed"] / left if left else 0.0
        enough = scaling.mutants_to_clear(threshold, rate)
        advice = (
            f"with this rate it takes {enough} mutants that can be killed in this split, and it "
            f"has {left}" if enough else "a larger sample with this rate would not change that"
        )  # fmt: skip
        reasons.append(
            f"{name} {basis} kill rate {rate:.2%} of the sample: the lower bound of its 95 % "
            f"interval, {low:.2%}, is below {threshold:.2%}; {advice}"
        )
    return reasons


def denominator(graded: dict, basis: str) -> int:
    """How many mutants the rate counts. Only a proven equivalent one is ever left out."""
    return graded["total"] - (graded["proven_equivalent"] if basis == "effective" else 0)


def meets(killed: int, total: int, threshold: float) -> bool:
    """Compare the exact rate, not a rounded one, with the threshold."""
    return total > 0 and Fraction(killed, total) >= Fraction(str(threshold))
