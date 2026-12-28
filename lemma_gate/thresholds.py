"""Does a kill rate meet its threshold? Exact counts are compared, never rounded rates."""

from __future__ import annotations

from fractions import Fraction

from . import scaling
from .config import Mutation
from .verdicts import denominator


def is_census(sampling: dict) -> bool:
    """True if the sample took in every mutant that there is. Then its rate has no error."""
    return sampling.get("examined") == sampling.get("population_size")


def shortfalls(
    name: str, graded: dict, settings: Mutation, threshold: float, census: bool
) -> list[str]:
    """Why a split does not pass, or an empty list.

    The measured rate of all graded mutants must meet the threshold. With ``strict_ci_gate``, two
    parts must meet it too, each by the number that says something about it: the sample by its
    lower bound, and the classes that are covered in full by their rate. For the method
    ``certified`` this is the default, and the bound is the one that ``graded`` holds.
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
    if settings.certified:
        return reasons + _below_the_bound(name, graded["lower_bounds"][basis], basis, threshold)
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


def _below_the_bound(name: str, bound: dict, basis: str, threshold: float) -> list[str]:
    """The reason if a sample does not show that the rate of all faults meets the threshold."""
    if bound["method"] == scaling.NO_ERROR or not bound["population"]:
        return []
    if Fraction(str(bound["low"])) >= Fraction(str(threshold)):
        return []
    rate = bound["killed"] / bound["counted"] if bound["counted"] else 0.0
    enough = scaling.graded_to_clear(threshold, rate, bound["population"])
    advice = (
        f"with this rate it takes about {enough} mutants in this split, and it has "
        f"{bound['counted']}" if enough else "grading all of them with this rate would not change "
        "that"
    )  # fmt: skip
    return [
        f"{name} {basis} kill rate {rate:.2%} is that of a sample: the 95 % lower bound for all "
        f"{bound['population']} faults, {bound['low']:.2%}, is below {threshold:.2%}; {advice}"
    ]


def meets(killed: int, total: int, threshold: float) -> bool:
    """Compare the exact rate, not a rounded one, with the threshold."""
    return total > 0 and Fraction(killed, total) >= Fraction(str(threshold))
