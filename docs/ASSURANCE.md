# The audit of the assertions that pass

A formal tool says "proven". It does not say how much that means. An assertion can be proven because its left side never happens, because an assumption forbids the interesting case, or because half of its conditions do nothing. `assurance.enabled: true` asks these questions about each proven assertion. `lemma-gate mirror` asks them always.

The result is `assertion_assurance_record` in `attestation.json`, and a panel in `REPORT.md`, `report.html` and the two pages for a manager. It is deterministic: the same inputs and tools give the same bytes.

## Dead clauses

For each assertion, lemma-gate makes variants that ask for **more** than the assertion does, and tries to prove them on the unchanged design.

| Kind | The change | If the variant is still proven |
| --- | --- | --- |
| `condition` | one conjunct of the left side is dropped, or all of a left side that has only one | the assertion also holds without this condition |
| `alternative` | one operand of `\|\|` on the right side, or one value of `inside {...}`, is dropped | the design never needs this way out |
| `bound` | `<=` becomes `<` on the right side, `<` becomes `<=` on the left side, and so on | the bound is not tight |
| `window` | `##[m:n]` loses its first or its last cycle | the answer never comes that early, or that late |
| `disable` | one reason in `disable iff` is dropped, but never the reset | the assertion looks away without a need |
| `branch` | one side of `c ? a : b` is replaced by the constant that asks for more | this branch is never needed |
| `case` | asked as a cover: can this alternative of the left side happen? | this case was never checked |

Below `!`, dropping a clause has the opposite effect, so the direction turns around there. Where neither direction asks for more, for example below `==`, the property is asked to hold in both forms, with the clause and without it. So each variant implies the assertion that it comes from.

Two changes are not made, because the answer is known before:

- **Inverting a condition.** If `a && b |-> c` is proven, then `!a && b |-> c` is proven exactly if `b |-> c` is. So it is the same question as dropping `a`.
- **Dropping a part of a right side with `&&`.** That asks for less. It is proven whenever the assertion is, so it says nothing.

An assertion whose left side never happens gets no clause questions: each answer would be "dead". It is listed as never triggered.

All variants are first checked together to `formal.depth`. What fails there is needed. The others must get an unbounded proof, together or one by one, each with `assurance.timeout` seconds. A clause without an answer is reported as undecided, and never as dead or as needed. At most `max_clauses` variants are asked, shared evenly among the assertions, and the record says how many were not.

A dead clause is not a bug. A condition that repeats what the design guarantees can be there for the reader. But often it shows an assertion that was meant to say more. So lemma-gate also runs the stronger property against each surviving fault, and names those that it would notice.

## Assertions without a kill

The grade stops at the first assertion that fails. Here each killed fault runs again until every assertion was checked to `formal.depth`. The record then has, for each assertion, the faults that it notices (`kills`), split into the two sets, and those that no other assertion notices (`only_killer_of`).

`zero_kill: true` means that the assertion noticed none of the faults that the suite kills. It does not mean that it is useless. A rule about a parameter, or about a part of the design that got no fault, looks the same. The number of faults behind the statement is always next to it.

## Assumptions

Each `assume` is taken out once, and all covers, all triggers and each input bit out of reset are asked again.

- `hides`: covers and triggers that can be reached only without it.
- `fixes_inputs`: input bits that can take a value only without it.
- `needed_by`: assertions that fail without it.

An assumption that hides something gets the finding `over_constraint`. For a formal testbench this is often on purpose, for example to keep counters small. The finding says what was therefore not proven for the full range.

If all assumptions together contradict each other in some cycle, the bounded check stops there. The gate then fails in the stage soundness.

## Triggers

A trigger is the left side of an implication. `reset_only` means that it is true only while a reset is active, and that the assertion does not name a reset itself. `never_triggered` means that it is not reached within `formal.depth`. The gate fails on that too, unless `formal.known_unreached` names it.

## What it does not show

- The questions are about the clauses that are there. A check that nobody wrote is found by the faults that escape, not by this audit.
- The kills depend on the faults that were drawn.
- Reachability is bounded by `formal.depth`. "Dead" and "needed by" are not: they rest on an unbounded proof or on a counterexample.
- Assertions of a library cell in the RTL, in a file that gets no faults, run with the others and can kill. They are not audited, because the block under test did not write them.

## Settings

```yaml
assurance:
  enabled: true
  max_clauses: 200     # variants that are asked
  timeout: 120         # seconds for each proof that is made alone
  fail_on: []          # zero_kill, dead_clause, over_constraint: these fail the gate
```
