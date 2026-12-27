"""What makes a larger design affordable, and how large it is.

Three things, each off unless the config asks for it:

- ``coi_targets`` names outputs of the top module. Yosys marks everything that can reach one of
  them, backwards through logic, registers and memories. Mutants are made only there, and a
  mutant is compared with the design only at these outputs.
- ``sampling: stratified`` grades a sample of the mutants. Its size does not depend on the size
  of the design, and a confidence interval says what it shows about the rest.
- ``cone_slicing`` cuts everything out of a mutant job that no assertion can see.

``describe`` counts the design as Yosys elaborates it. A cell is a word-level cell, such as one
32-bit adder or one 109-bit multiplexer. It is not a logic gate, and the counts must not be
quoted as gates.
"""

from __future__ import annotations

import functools
import json
import math
import random
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from . import ports, suite, verdicts
from .classes import OPERATOR
from .config import Config, ConfigError
from .merge import union
from .mutate import Mutant, rank
from .tools import ToolError, read_slang, run

Z95 = 1.959963984540054  # the 97.5 % quantile of the standard normal distribution
CONE = "lemma_cone"
LIVE = "lemma_live"
_FLIP_FLOP = re.compile(r"\$(a|s|al)?dff\w*|\$dffsre?|\$ff|\$dlatch\w*")
_RANGE = re.compile(r"(?P<file>[^|]+?):(\d+)\.(\d+)-(\d+)\.(\d+)")
SAMPLING_METHOD = (
    "proportional stratified by fault class, without replacement; edits that do not elaborate, "
    "change nothing or repeat another one are passed over"
)
INTERVAL_METHOD = (
    "Wilson score interval, 95 %, two-sided, for the mutants of the split that can be graded"
)


# ------------------------------------------------------------- Confidence intervals


def wilson(killed: int, total: int, z: float = Z95) -> tuple[float, float]:
    """The Wilson score interval of a proportion, without continuity correction.

    It is the set of all rates p for which the observed rate is at most z standard errors from
    p, with the standard error taken at p. Unlike the usual textbook interval it stays inside
    [0, 1] and has a width above 0 at 0 % and 100 %.
    """
    if total <= 0:
        return 0.0, 1.0
    if not 0 <= killed <= total:
        raise ValueError(f"{killed} of {total} is not a proportion")
    rate, square = killed / total, z * z
    middle = rate + square / (2 * total)
    half = z * math.sqrt(rate * (1 - rate) / total + square / (4 * total * total))
    scale = 1 + square / total
    low = 0.0 if killed == 0 else (middle - half) / scale
    high = 1.0 if killed == total else (middle + half) / scale
    return low, high


def bound(rate: float, total: float, z: float = Z95) -> tuple[float, float]:
    """The same interval for any rate, also one that no whole number of mutants gives."""
    spread = z * z / total
    half = z * math.sqrt(rate * (1 - rate) / total + spread / (4 * total))
    return (rate + spread / 2 - half) / (1 + spread), (rate + spread / 2 + half) / (1 + spread)


def mutants_for_margin(margin: float, rate: float = 0.5) -> int:
    """The least number of mutants for which the interval is at most ``margin`` to each side of
    its middle, if the measured rate is ``rate``. The rate 0.5 needs the most."""
    if not (0 < margin < 0.5 and 0 <= rate <= 1):
        raise ValueError("the margin must be between 0 and 0.5, and the rate from 0 to 1")

    def enough(total: int) -> bool:
        low, high = bound(rate, total)
        return (high - low) / 2 <= margin

    return _smallest(enough)


def mutants_to_clear(threshold: float, rate: float) -> int | None:
    """The least number of mutants for which the lower bound of a measured ``rate`` meets the
    threshold. None if no number is enough, because the rate itself is not above it."""
    if not (0 <= threshold <= 1 and 0 <= rate <= 1):
        raise ValueError("the threshold and the rate must be from 0 to 1")
    if rate <= threshold or threshold == 1:
        return None
    return _smallest(lambda total: bound(rate, total)[0] >= threshold)


def _smallest(enough: Callable[[int], bool]) -> int:
    """The least whole number that is enough. More of it is always enough too."""
    high = 1
    while not enough(high):
        high *= 2
    low = high // 2
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (low, middle) if enough(middle) else (middle, high)
    return high


def intervals(score: dict) -> dict[str, dict[str, float]]:
    """The intervals of the kill rates of one split."""
    found = {}
    for name in reversed(verdicts.bases(score)):
        low, high = wilson(score["killed"], verdicts.denominator(score, name))
        found[name] = {"wilson_ci_95_low": round(low, 6), "wilson_ci_95_high": round(high, 6)}
    return found


def shown_intervals(graded: dict) -> dict[str, tuple[float, float]]:
    """{basis: (low, high)} of the sample of a split, for a report. A census has none. The method
    ``certified`` has exact ones, and the one before it those of Wilson."""
    if found := graded.get("confidence_intervals"):
        return {b: (v["wilson_ci_95_low"], v["wilson_ci_95_high"]) for b, v in found.items()}
    return {
        basis: (bound["interval_95"]["low"], bound["interval_95"]["high"])
        for basis, bound in graded.get("lower_bounds", {}).items() if "interval_95" in bound
    }  # fmt: skip


# --------------------------------------------------------- Bounds for a finite bank of faults
#
# The faults of a catalogue are a finite set, and no fault is graded twice. So the number of kills
# in a sample has a hypergeometric distribution. The bounds below are exact: they are computed with
# whole numbers, and no normal approximation is used.

ALPHA = Fraction(1, 20)  # the risk that any lower bound of a record is above the truth
CRITERIA = 2  # rates that rest on a sample: that of the tuning and that of the held-out split
EACH = ALPHA / CRITERIA  # the risk of one bound. By Bonferroni, both hold together with 95 %
HYPERGEOMETRIC, SEQUENCE, NO_ERROR = "hypergeometric", "confidence_sequence", "census"
BOUND_METHODS = {
    HYPERGEOMETRIC: "exact lower confidence bound, one-sided, of the hypergeometric distribution "
    "(sampling without replacement). The bounds of both splits hold together with 95 %",
    SEQUENCE: "confidence sequence for sampling without replacement (prior-posterior ratio with a "
    "uniform prior), valid at every time at which the run may stop. Those of both splits hold "
    "together with 95 %",
    NO_ERROR: "every fault that can be graded was graded, so the rate has no sampling error",
}


@functools.lru_cache(maxsize=100_000)
def hypergeometric_low(killed: int, sampled: int, population: int, alpha: Fraction = ALPHA) -> int:
    """The least number of faults in the ``population`` that the suite kills, as far as a random
    sample can say: the smallest K for which ``killed`` kills or more have a chance above alpha."""
    _check_sample(killed, sampled, population)
    every = math.comb(population, sampled)

    def possible(some: int) -> bool:
        """P(at least ``killed`` of the sample | ``some`` of the population) > alpha"""
        others = population - some
        k = max(killed, sampled - others)
        term, ways = math.comb(some, k) * math.comb(others, sampled - k), 0
        while k <= min(sampled, some):
            ways += term
            # The next term from this one. The division leaves no remainder.
            term = term * (some - k) * (sampled - k) // ((k + 1) * (others - sampled + k + 1))
            k += 1
        return ways * alpha.denominator > every * alpha.numerator

    # No fewer than were seen, and no more than all but the survivors that were seen.
    low, high = killed, population - (sampled - killed)
    while low < high:
        middle = (low + high) // 2
        low, high = (low, middle) if possible(middle) else (middle + 1, high)
    return low


@functools.lru_cache(maxsize=100_000)
def sequence_bounds(
    killed: int, sampled: int, population: int, alpha: Fraction = ALPHA
) -> tuple[int, int]:
    """The least and the largest number of killed faults that a confidence sequence allows.

    With a uniform prior on the number K of faults that the suite kills, the ratio of prior to
    posterior at the true K is a martingale. By the inequality of Ville it stays below 1/alpha at
    all times together, with a chance of 1 - alpha. So a run may look at its result after every
    mutant and stop when it likes. This is the beta-binomial mixture of Howard, Ramdas, McAuliffe
    and Sekhon (Annals of Statistics, 2021), for sampling without replacement as in Waudby-Smith
    and Ramdas (NeurIPS, 2020).
    """
    _check_sample(killed, sampled, population)
    bar = Fraction(math.comb(population, sampled)) * alpha / (sampled + 1)

    def inside(some: int) -> bool:
        ways = math.comb(some, killed) * math.comb(population - some, sampled - killed)
        return ways > bar

    least, most = killed, population - (sampled - killed)
    # The ways have one peak. The value there is always inside, so each side is one search.
    peak = min(most, max(least, (population + 1) * killed // sampled)) if sampled else least
    low, high = least, peak
    while low < high:
        middle = (low + high) // 2
        low, high = (low, middle) if inside(middle) else (middle + 1, high)
    first = low
    low, high = peak, most
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if inside(middle) else (low, middle - 1)
    return first, low


def _check_sample(killed: int, sampled: int, population: int) -> None:
    if not 0 <= killed <= sampled <= population:
        raise ValueError(f"{killed} of {sampled} out of {population} is no sample")


def describe_population(
    everything: int, population: list[Mutant], parts: tuple[list[Mutant], ...],
    strict: tuple[str, ...], sampling: str,
) -> dict:  # fmt: skip
    """What the graded mutants are a sample of. ``parts`` are those of ``formal.triage``.

    Which of the mutants that were not drawn could be graded is not known. That all of them could
    is the case with the lowest bound, so the bound holds whatever the truth is.
    """
    valid, *passed = parts
    idle = Counter(m.fault_class for part in passed for m in part)
    examined = sum(map(len, parts))
    return {
        "sampling": sampling,
        "generated": everything,
        "in_scope": len(population),
        "examined": examined,
        "graded": len(valid),
        "census": examined == len(population),
        "gradable_at_most": {
            name: count - idle[name] for name, count in _by_class(population).items()
        },
        "strict_coverage_classes": list(strict),
    }


def bounds(
    population: dict, graded: dict, others: Iterable[dict] = (), alpha: Fraction = EACH
) -> dict:
    """{basis: the lower bound of its kill rate} of one split. ``others`` are the other splits.
    Beside it stands the exact interval of 95 % with two sides, which no gate uses.

    A mutant that is known not to count, for example because it equals the design, is taken out of
    the population too. With ``sampling: equal`` a small class is drawn more often than its share.
    Then each class gets a bound of its own, all of them hold together, and the bound of the whole
    is their mean, weighted by the number of mutants of each class.
    """
    strict = set(population["strict_coverage_classes"])
    found = {}
    for basis, left_out in _LEFT_OUT.items():
        killed, counted, away = Counter(), Counter(), Counter()
        for row in graded["mutants"]:
            if row["class"] not in left_out:
                counted[_class_of(row)] += 1
                killed[_class_of(row)] += row["class"] in verdicts.KILLS
        for score in (graded, *others):
            away.update(_class_of(r) for r in score["mutants"] if r["class"] in left_out)
        sizes = {n: size - away[n] for n, size in population["gradable_at_most"].items()
                 if n not in strict}  # fmt: skip
        groups = [(killed[n], counted[n], size) for n, size in sorted(sizes.items())]
        method = NO_ERROR if population["census"] else HYPERGEOMETRIC
        if not population["census"] and population["sampling"] != "equal":
            groups = [tuple(map(sum, zip(*groups, strict=True)))] if groups else []
            method = SEQUENCE if population["sampling"] == "sequential" else HYPERGEOMETRIC
        bound = _bound_of(groups, method, alpha)
        found[basis] = {"method": method, **bound}
        if method != NO_ERROR:
            missed = [(n - k, n, size) for k, n, size in groups]
            high = 1 - _bound_of(missed, method, ALPHA / 2)["low"]
            found[basis] |= {
                "confidence": float(1 - alpha),
                "interval_95": {"low": _bound_of(groups, method, ALPHA / 2)["low"],
                                "high": round(high, 6)},
            }  # fmt: skip
    return found


def _bound_of(groups: list[tuple[int, int, int]], method: str, alpha: Fraction = EACH) -> dict:
    """The bound for (killed, counted, population) of each group. It is rounded down."""
    groups = [g for g in groups if g[2] > 0]
    killed, counted, population = (sum(g[k] for g in groups) for k in range(3))
    low = Fraction(0)
    if method == NO_ERROR:
        low = Fraction(killed, counted) if counted else low
    elif population:
        share = alpha / len(groups)
        low = Fraction(sum(_least(*group, share, method) for group in groups), population)
    return {"killed": killed, "counted": counted, "population": population,
            "low": math.floor(low * 10**6) / 10**6}  # fmt: skip


def _least(killed: int, sampled: int, population: int, alpha: Fraction, method: str) -> int:
    """The least number of killed faults, if there are at most ``population`` faults.

    With fewer faults the share can come out a little lower, because the number of faults is
    whole. That is always less than one fault, so one is taken off, and the bound holds for every
    size up to this one. If all of them were graded, nothing is left open.
    """
    if sampled == population:
        return killed
    least = (sequence_bounds(killed, sampled, population, alpha)[0] if method == SEQUENCE
             else hypergeometric_low(killed, sampled, population, alpha))  # fmt: skip
    return max(0, least - 1)


def graded_to_clear(threshold: float, rate: float, population: int) -> int | None:
    """How many mutants of a split it takes until the bound of a measured ``rate`` meets the
    threshold, or None if grading all of them would not do it."""
    least = Fraction(str(threshold))

    def enough(sampled: int) -> bool:
        killed = math.floor(rate * sampled + 1e-9)
        found = _least(killed, sampled, population, EACH, HYPERGEOMETRIC)
        return Fraction(found, population) >= least

    if population < 1 or not enough(population):
        return None
    low, high = 1, population
    while low < high:
        middle = (low + high) // 2
        low, high = (low, middle) if enough(middle) else (middle + 1, high)
    return high


RESAMPLES = 2000
BOOTSTRAP_METHOD = (
    f"percentile bootstrap, 95 %, two-sided, {RESAMPLES} resamples of whole clusters. A cluster "
    "holds all faults of one statement, because these are often noticed or missed together"
)


def cluster_bootstrap(rows: list[dict], basis: str, seed: int) -> dict | None:
    """How far does a rate hang on a few places in the source? No gate uses this interval.

    The faults of one statement are not independent of each other. The exact bound does not need
    that they are, because it is about the draw from the catalogue. This asks another question: what
    if the design had other statements like these? A line would be no good cluster, because the
    interval would then change with the layout of the text.
    """
    groups: dict[tuple[str, int], list[int]] = defaultdict(lambda: [0, 0])
    for row in rows:
        if row["class"] not in _LEFT_OUT[basis]:
            group = groups[row["file"], row["statement"]]
            group[0] += row["class"] in verdicts.KILLS
            group[1] += 1
    if len(groups) < 2:
        return None
    draw, clusters = random.Random(f"lemma-gate bootstrap {seed}"), sorted(groups.items())
    killed, counted = ([g[k] for _, g in clusters] for k in range(2))
    places, rates = range(len(clusters)), []
    for _ in range(RESAMPLES):
        some = draw.choices(places, k=len(clusters))
        rates.append(Fraction(sum(killed[c] for c in some), sum(counted[c] for c in some)))
    rates.sort()
    cut = RESAMPLES // 40  # 2.5 % on each side
    return {
        "low": round(float(rates[cut]), 6), "high": round(float(rates[-cut - 1]), 6),
        "clusters": len(clusters),
    }  # fmt: skip


def _class_of(row: dict) -> str:
    return row.get("fault_class", OPERATOR)


_LEFT_OUT = {
    "raw": frozenset(),
    "effective": verdicts.UNSEEN,
    "certified": frozenset({verdicts.DESIGN}),
}


# ------------------------------------------------------------------------- Sampling


def stratified_order(mutants: Iterable[Mutant], seed: int, salt: str) -> list[Mutant]:
    """All mutants, in an order of which every beginning is a proportional stratified sample.

    Inside a fault class the order is that of a keyed hash. The k-th of the n mutants of a class
    gets the place (k + 1/2) / n, and the classes are merged by place. So whoever takes the first
    m takes the same share of each class, give or take one mutant, and each mutant of a class
    has the same chance to be among them.
    """
    groups: dict[str, list[Mutant]] = defaultdict(list)
    for mutant in sorted(mutants, key=lambda m: rank(m, seed, salt)):
        groups[mutant.fault_class].append(mutant)
    placed = [
        ((k + 0.5) / len(group), name, k, mutant)
        for name, group in groups.items()
        for k, mutant in enumerate(group)
    ]
    return [mutant for *_, mutant in sorted(placed, key=lambda p: p[:3])]


def sample_size(per_split: int, held_out_fraction: float) -> int:
    """The largest sample of which no split gets more than ``per_split`` mutants."""
    share = Fraction(str(held_out_fraction))
    return math.floor(per_split / max(share, 1 - share))


def split_by_coverage(graded: dict, strict: tuple[str, ...]) -> dict[str, dict]:
    """The counts of one split apart: the classes that are covered in full, and the sample.

    A rate over both would be no estimate of anything, because the first are graded more often
    than their share. So only the sample gets an interval.
    """
    parts: dict[str, list[dict]] = {"exhaustive": [], "sampled": []}
    for row in graded["mutants"]:  # a row names no class if there are operator mutants only
        full = row.get("fault_class", OPERATOR) in strict
        parts["exhaustive" if full else "sampled"].append(row)
    certified = verdicts.is_certified(graded)
    return {name: verdicts.count(rows, certified) for name, rows in parts.items()}


def describe_strict(
    everything: list[Mutant], population: list[Mutant], parts: tuple[list[Mutant], ...],
    strict: tuple[str, ...],
) -> dict:  # fmt: skip
    """What became of each mutant of the classes that are covered in full. None is left out."""
    names = ("graded", "does_not_elaborate", "no_effect", "same_circuit_as_another")
    found = {}
    for kind in strict:
        counts = {n: _of(p, kind) for n, p in zip(names, parts, strict=True)}
        generated, wanted = _of(everything, kind), _of(population, kind)
        if sum(counts.values()) != wanted:
            raise ToolError(f"{wanted} mutants of {kind} were made, and {counts} were examined")
        found[kind] = {
            "generated": generated, "outside_the_cone": generated - wanted, **counts,
        }  # fmt: skip
    return {"classes": list(strict), "by_fault_class": found}


def _of(mutants: list[Mutant], kind: str) -> int:
    return sum(m.fault_class == kind for m in mutants)


def describe_sample(population: list[Mutant], parts: tuple[list[Mutant], ...]) -> dict:
    """What was drawn from what. ``parts`` is the result of ``formal.draw``."""
    valid = parts[0]
    examined = sum(map(len, parts))
    rest = len(population) - examined
    return {
        "method": SAMPLING_METHOD,
        "interval_method": INTERVAL_METHOD,
        "population_size": len(population),
        "population_by_class": _by_class(population),
        "examined": examined,
        "sampled_size": len(valid),
        "sampled_by_class": _by_class(valid),
        # How many of the population could be graded. Exact if all of it was examined.
        "gradable_estimate": len(valid) + (round(rest * len(valid) / examined) if rest else 0),
    }


def _by_class(mutants: list[Mutant]) -> dict[str, int]:
    return dict(sorted(Counter(m.fault_class for m in mutants).items()))


# --------------------------------------------------------------- Cone of influence


@dataclass(frozen=True)
class Region:
    """A piece of a source file: (line, column) of its start and of its end."""

    start: tuple[int, int]
    end: tuple[int, int]


@dataclass(frozen=True)
class Cone:
    """What can influence the targets, and what cannot."""

    targets: tuple[str, ...]
    cells: int
    cells_total: int
    inside: dict[str, list[Region]]
    outside: dict[str, list[Region]]

    def record(self, before: int, after: int) -> dict:
        return {
            "targets": list(self.targets),
            "yosys_cells_total": self.cells_total,
            "yosys_cells_in_cone": self.cells,
            "cell_reduction": round(1 - self.cells / self.cells_total, 4)
            if self.cells_total
            else 0.0,
            "mutants_before": before,
            "mutants_in_cone": after,
            "mutant_reduction": round(1 - after / before, 4) if before else 0.0,
        }


def check_targets(config: Config) -> None:
    """Refuse a target that is no port, before any work is done."""
    if targets := config.mutation.coi_targets:
        source = ports.top_source(config).read_text(encoding="utf-8")
        known = ports.port_names(source, config.top)
        if unknown := [t for t in targets if t not in known]:
            raise ConfigError(f"'mutation.coi_targets': {unknown[0]} is not a port of {config.top}")


def cone(config: Config, source: Path) -> Cone:
    """The backward cone of ``mutation.coi_targets``, found by Yosys. ``source`` is staged RTL.

    The cone is taken before any optimization, and through whole words: if one bit of a signal
    can reach a target, all of it counts. Both make the cone larger than it has to be, never
    smaller. It is compared with the logic that can reach any output. What reaches none is left
    over from the front end, and counting it would make the reduction look better than it is.
    """
    targets = config.mutation.coi_targets
    module = _flat(config, source, [
        "proc", "flatten", "memory_collect",
        f"select -set {CONE} {union(f'{config.top}/w:{t}' for t in targets)} %ci*",
        f"select -set {LIVE} {config.top}/o:* %ci*",
        f"setattr -set {CONE} 1 @{CONE}", f"setattr -set {LIVE} 1 @{LIVE}", "select -clear",
    ])  # fmt: skip
    outputs = {n for n, p in module["ports"].items() if p["direction"] == "output"}
    unknown = [t for t in targets if t not in outputs]
    if unknown:
        raise ConfigError(f"'mutation.coi_targets': {unknown[0]} is not an output of {config.top}")
    inside: dict[str, list[Region]] = defaultdict(list)
    outside: dict[str, list[Region]] = defaultdict(list)
    count, total = 0, 0
    for cell in _cells(module):
        marked = CONE in cell["attributes"]
        count, total = count + marked, total + (LIVE in cell["attributes"])
        for match in _RANGE.finditer(cell["attributes"].get("src", "")):
            line, column, last, end = (int(match[k]) for k in range(2, 6))
            (inside if marked else outside)[match["file"]].append(
                Region((line, column), (last, end))
            )
    return Cone(targets, count, total, dict(inside), dict(outside))


def prune(mutants: Iterable[Mutant], found: Cone, sources: dict[str, str]) -> list[Mutant]:
    """Leave out each mutant that changes only logic which cannot reach a target.

    An edit is left out if it lies inside logic that is not in the cone, and touches none that
    is. An edit that Yosys cannot place, for example in a constant that it has folded, is kept.
    So the doubtful ones cost time and do not distort the result.
    """
    kept = []
    starts = {name: _line_starts(text) for name, text in sources.items()}
    for mutant in mutants:
        lines = starts[mutant.file]
        edit = Region(_place(lines, mutant.start), _place(lines, mutant.end))
        touches = any(
            r.start < edit.end and edit.start < r.end for r in found.inside.get(mutant.file, [])
        )
        within = any(
            r.start <= edit.start and edit.end <= r.end for r in found.outside.get(mutant.file, [])
        )
        if touches or not within:
            kept.append(mutant)
    return kept


def _line_starts(text: str) -> list[int]:
    return [0, *(m.end() for m in re.finditer("\n", text))]


def _place(starts: list[int], offset: int) -> tuple[int, int]:
    """(line, column) of a position, both from 1. slang counts in the same way."""
    line = bisect_right(starts, offset)
    return line, offset - starts[line - 1] + 1


# ----------------------------------------------------------------------------- Size


def describe(config: Config, source: Path) -> dict:
    """The size of the design without checkers, as Yosys sees it after elaboration."""
    tree = _read(config, source, ["hierarchy -top " + config.top], "--keep-hierarchy")
    instances: list[str] = []
    waiting = [config.top]
    while waiting:
        name = waiting.pop()
        instances.append(name)
        waiting += [
            c["type"] for c in tree[name]["cells"].values()
            if c["type"] in tree and not c["type"].startswith("$")
        ]  # fmt: skip
    module = _flat(config, source, [f"prep -flatten -top {config.top}"])
    cells = _cells(module)
    return {
        "module_count": len({_source_name(n) for n in instances}),
        "instance_count": len(instances),
        "yosys_cell_count": len(cells),
        "wire_count": len(module["netnames"]),
        "dff_count": sum(
            len(c["connections"]["Q"]) for c in cells if _FLIP_FLOP.fullmatch(c["type"])
        ),
        "memory_bits": sum(
            int(c["parameters"]["SIZE"], 2) * int(c["parameters"]["WIDTH"], 2)
            for c in cells
            if c["type"].startswith("$mem")
        ),
        "port_bits": sum(len(p["bits"]) for p in module["ports"].values()),
        "unit": "word-level Yosys cells after prep -flatten, not gates; dff_count in bits",
    }


def ports_of(config: Config, source: Path) -> dict[str, dict]:
    """{port: {"direction", "bits"}} of the top module, as Yosys sees it."""
    return _flat(config, source, [f"prep -top {config.top}"])["ports"]


def _source_name(name: str) -> str:
    """The name in the source of a module that slang elaborated for one instance."""
    return name.removeprefix("\\").split("$", 1)[0]


def _cells(module: dict) -> list[dict]:
    """The cells that do something. The front end leaves markers of scopes and plain buffers."""
    idle = ("$scopeinfo", "$buf")
    return [c for c in module["cells"].values() if c["type"] not in idle]


def _flat(config: Config, source: Path, steps: list[str]) -> dict:
    return _read(config, source, steps)[config.top]


def _read(config: Config, source: Path, steps: list[str], *options: str) -> dict:
    """The modules of the staged design in ``source`` as Yosys JSON, after ``steps``."""
    target = source.parent / "scale.json"
    names = [config.name(p) for p in config.rtl]
    words = [*read_slang(), *suite.circuit_only(config), *options, "--top", config.top]
    words += [*ports.arguments(config), *names]
    script = "; ".join([" ".join(words), *steps, f"write_json ../{target.name}"])
    code, output = run(["yosys", "-q", "-p", script], source, timeout=config.formal.timeout)
    if code != 0:
        raise ToolError(f"Yosys cannot size the design: {output.strip()[-300:]}")
    modules = json.loads(target.read_text(encoding="utf-8"))["modules"]
    target.unlink()
    return modules
