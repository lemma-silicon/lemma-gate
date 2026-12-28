# Conformance suite of LVEF 2.0

These are 22 reference inputs with the assessment that has to come out of each. They test the rules of [LVEF 2.0](../docs/LVEF_v2_0.md), chapters 7 to 13: the counts and rates, the exact bounds, the minimal set, the criteria, the open points with their severity, and the disposition.

```sh
lemma-gate conformance                      # checks conformance/cases, in about a second
python conformance/make_cases.py            # writes them again
```

No RTL, no EDA tool and no network is needed.

## A case

| File | Content |
| --- | --- |
| `input.json` | `evidence` of a run (its faults are rows with a class, a statement and a fault class), `policy`, and `replay`, the result of a second run |
| `expected.json` | `scores` of both splits with their bounds and the minimal set, `dimensions`, `disposition_basis`, `disposition`, and `label` as a report shows it |

The runs are made up. No design stands behind them, and no rate in them is a result of lemma-gate.

An implementation conforms if it writes the same bytes: UTF-8, keys in the order of their code points, an indent of two spaces, one line feed at the end. A number that is a count has no decimal point. Every other number is a double in its shortest form, `1.0` and not `1`, and it is rounded as chapter 7 says. To look for a mistake, compare the parsed values first.

## Where the expected values come from

`expected.json` is written by lemma-gate, so on its own it would only show that lemma-gate agrees with itself. For each case, `make_cases.py` also holds values that were worked out by hand from the text of the methodology: the disposition and its counts, a rate, a bound or the result of a criterion. If the code does not agree with one of them, nothing is written.

## What it does not test

It does not test how the evidence was found: which faults were made, whether a proof is right, or whether an engine is sound. The controls in every record and the benchmarks are there for that. Passing this suite is no certification.
