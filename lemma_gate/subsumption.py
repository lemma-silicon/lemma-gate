"""The minimal set of mutants, so that a hundred easy faults do not hide one hard one.

Many mutants are noticed by almost every test. A rate over all of them says more about how many easy
ones the operators make than about the suite. The usual answer is the order of Ammann, Delamaro and
Offutt ("Establishing Theoretical Minimal Sets of Mutants", ICST 2014):

    a mutant a subsumes a mutant b if some test shows a, and every test that shows a shows b too.

Who catches a catches b for free, so b can go. What is left is a minimal set.

Here a test is a pair (episode of the simulation, output of the design), and it shows a mutant if
that output differs from the design in that episode. So the order comes from the design and its
stimulus and not from the suite that is graded: no assertion can make its own set easier. The pool
holds the random episodes only. The traces of the solvers are left out of it, because another
release of a solver can choose others, and the set has to be the same on every machine.

Two things keep the rate on the careful side:

- Mutants that the same tests show are one element, and it counts as killed only if all are.
- A mutant with no test is an element of its own: one that only a solver could show, one that an
  assume property masks, one that is undecided, one that was not simulated.

The order is that of this pool. More tests could take a pair apart again, so the set is an estimate
of the true minimal set. That is why the rate stands beside the certified rate and not in its place.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field

from . import verdicts

METHOD = (
    "dynamic mutant subsumption (Ammann, Delamaro and Offutt, ICST 2014) over pairs of a random "
    "episode and an output of the design"
)


@dataclass(frozen=True)
class Order:
    groups: tuple[tuple[str, ...], ...]  # the minimal ones, each with its equal mutants
    alone: tuple[str, ...]  # without any test
    subsumed: dict[str, str] = field(default_factory=dict)  # {mutant: one that subsumes it}
    tests: int = 0


def order(mutants: Iterable[str], shown_by: Mapping[str, Iterable[Hashable]]) -> Order:
    """The minimal elements. ``shown_by`` has the tests that show each mutant."""
    place: dict[Hashable, int] = {}
    same: dict[int, list[str]] = defaultdict(list)
    alone = []
    for name in mutants:
        tests = 0
        for test in shown_by.get(name, ()):
            tests |= 1 << place.setdefault(test, len(place))
        if tests:
            same[tests].append(name)
        else:
            alone.append(name)
    minimal: list[int] = []
    subsumed: dict[str, str] = {}
    # A set can only hold a smaller one, so by size each new one is compared with minimal ones only.
    for tests in sorted(same, key=lambda t: (t.bit_count(), min(same[t]))):
        smaller = next((m for m in minimal if m & tests == m), None)
        if smaller is None:
            minimal.append(tests)
        else:
            subsumed |= dict.fromkeys(same[tests], min(same[smaller]))
    groups = tuple(sorted(tuple(sorted(same[m])) for m in minimal))
    return Order(groups, tuple(sorted(alone)), subsumed, len(place))


def score(rows: list[dict], shown_by: Mapping[str, Iterable[Hashable]]) -> dict:
    """``minimal_set`` of one split. Mutants that are proven equal to the design are no faults."""
    kind = {r["id"]: r["class"] for r in rows if r["class"] != verdicts.DESIGN}
    found = order(kind, shown_by)
    elements = [*found.groups, *((name,) for name in found.alone)]
    killed = [group for group in elements if all(kind[i] in verdicts.KILLS for i in group)]
    return {
        "method": METHOD,
        "tests": found.tests,
        "mutants": len(kind),
        "elements": len(elements),
        "without_a_test": len(found.alone),
        "killed": len(killed),
        "certified_rate": round(len(killed) / len(elements), 6) if elements else None,
        "open": sorted(group[0] if len(group) == 1 else _open(group, kind)
                       for group in elements if group not in killed),
    }  # fmt: skip


def _open(group: tuple[str, ...], kind: dict[str, str]) -> str:
    return next(i for i in group if kind[i] not in verdicts.KILLS)
