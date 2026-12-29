"""A second reading of IEEE 1800 sequences, for tests/test_sva_nfa.py.

It builds no automaton and shares no attempt with another one. For each attempt it works out the set
of cycles in which the sequence can end, directly from the definitions in IEEE 1800-2023 16.9 and
16.12. What comes after the present cycle is unknown, so an expression there may be true. An attempt
has failed when that set is empty.
"""

from collections.abc import Callable
from functools import cache

from lemma_gate.sva_nfa import Both, Chain, Is, Sequence, Throughout, Times

REACH = 40  # cycles after the present one that count for a sequence without a longest match
Value = Callable[[str, int], bool]


def ends(sequence: Sequence, start: int, now: int, value: Value) -> frozenset[int]:
    """The cycles in which an attempt from ``start`` can end, seen from the cycle ``now``."""

    def true(text: str, cycle: int) -> bool:
        return cycle > now or value(text, cycle)

    @cache
    def of(item: Sequence, begin: int) -> frozenset[int]:
        if begin > now + REACH:
            return frozenset()
        if isinstance(item, Is):
            return frozenset({begin} if true(item.text, begin) else ())
        if isinstance(item, Throughout):
            return frozenset(
                e for e in of(item.item, begin)
                if all(true(item.text, c) for c in range(begin, e + 1))
            )  # fmt: skip
        if isinstance(item, Both):
            return of(item.left, begin) & of(item.right, begin)
        if isinstance(item, Times):
            found, last, count = set(), {begin - 1}, 0
            most = REACH + now - begin + 1 if item.high is None else item.high
            while last and count < most:
                last, count = {e for b in last for e in of(item.item, b + 1)}, count + 1
                found |= last if count >= item.low else set()
            return frozenset(found)
        assert isinstance(item, Chain)
        last = {begin}
        for low, high, part in item.parts:
            longest = now + REACH if high is None else high
            last = {e for b in last for d in range(low, longest + 1) for e in of(part, b + d)}
        return frozenset(last)

    return of(sequence, start)


def verdicts(
    left: Sequence | None, late: bool, right: Sequence, off: str, cycles: int, value: Value
) -> tuple[set[int], set[int]]:
    """(cycles in which an attempt fails, cycles in which one succeeds)."""
    failed, matched = set(), set()
    longest = 60  # no attempt of the tables is open for longer, and the test checks that

    def disabled(first: int, last: int) -> bool:
        return bool(off) and any(value(off, c) for c in range(first, last + 1))

    for start in range(cycles):
        begins = [start]
        if left is not None:
            known = min(start + longest, cycles - 1)
            begins = sorted(e for e in ends(left, start, known, value) if e <= known)
        for begin in begins:
            if disabled(start, begin):
                continue
            first = begin + late
            for now in range(begin, min(cycles, begin + longest)):
                if disabled(start, now):
                    break
                if now < first:
                    continue
                found = ends(right, first, now, value)
                if not found:
                    failed.add(now)
                    break
                if now in found:
                    matched.add(now)
                    break
            else:
                assert begin + longest > cycles, "an attempt is open for too long"
    return failed, matched
