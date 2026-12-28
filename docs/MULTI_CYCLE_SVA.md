# Multi-cycle SVA: what works, and why a range on the left side does not

lemma-gate accepts a multi-cycle form only if its meaning was compared with a second implementation. This page lists the forms, and explains the one that is refused most often.

## What works

| Form | Example | Limits |
| --- | --- | --- |
| Fixed delay, either side | `a ##1 b ##2 c \|-> d ##1 e` | each `##k`: `k` from 0 to 16; one side: at most 32 cycles |
| Range as the last delay of the right side | `req \|-> ##[1:3] ack` | the same |
| Range as the last delay of a cover | `cover property (... req ##[1:3] ack)` | the same |
| Repetition of an expression | `busy [*3] \|=> done` | from 1 to 16 times |
| Long history | `$past(d, 4)` | from 1 to 8 cycles |

A delay or a count can also be a constant expression, such as `##LATENCY` or `##[1:DEPTH/2]`. slang elaborates the checker with the parameters that its instance gets, and lemma-gate puts the number in place of the expression. If two instances of one checker give a delay two values, lemma-gate stops and says so, because one text cannot stand for both. With `mutation.method: bounded`, or if slang cannot elaborate the design, only a `localparam` that is a plain number works, as before 1.0.

`|->` and `|=>`, `disable iff`, `$stable`, `$rose` and `$fell` work together with them.

The open-source engine reads no sequence, so lemma-gate rewrites each of these forms to registers that follow every attempt. `tests/test_lowering_semantics.py` runs 54 properties next to Verilator's own implementation on random inputs, 50,000 cycles for each property, with resets in the middle of an attempt, overlapping attempts, and attempts that are never triggered. Both must fail in the same cycles.

## What is refused: a range on the left side

```systemverilog
a_done: assert property (@(posedge clk) a ##[1:2] b |-> c);   // refused
```

IEEE 1800 starts the right side after **every** match of the left side. The attempt that begins at `a` can match one cycle later and also two cycles later, and both matches ask for `c`. So the property means the same as two assertions:

```systemverilog
a_done_1: assert property (@(posedge clk) a ##1 b |-> c);
a_done_2: assert property (@(posedge clk) a ##2 b |-> c);
```

Verilator 5.055, which is in our pinned tool set, does not agree on the first form. In this trace, the attempt from cycle 2 matches in cycle 4, where `c` is low:

| Cycle | 1 | 2 | 3 | 4 |
| --- | :---: | :---: | :---: | :---: |
| `a` | 1 | 1 | 0 | 0 |
| `b` | 0 | 0 | 1 | 1 |
| `c` | 0 | 0 | 1 | 0 |
| `a ##1 b \|-> c` | | | holds | |
| `a ##2 b \|-> c` | | | holds | **fails** |
| `a ##[1:2] b \|-> c` in Verilator | | | | nothing is reported |

The test `test_verilator_misses_an_overlapping_match_of_a_left_side_range` repeats this trace with the installed Verilator. If a later release reports the failure, the test fails and tells us that the form can be compared, and then accepted.

We could still translate the range as we read the standard. But then the simulation of your team and the proof of lemma-gate could disagree about the same line, and no test of ours would show who is wrong. So the gate stops with exit code 2 and says what to write:

```
lemma-gate: error: my_sva.sv:12: 'a_done' has a range on its left side, which the open-source
engine cannot check. Write 2 assertions, with ##1 and ##2 in place of ##[1:2]. ...
```

The separate assertions work in every tool, and a failure names the delay that broke.

## Other forms that are refused

| Form | What to write |
| --- | --- |
| A range that is not the last delay of the right side | one assertion for each delay before it |
| `[*m:n]`, `[*]`, `[->n]`, `[=n]` | `[*n]` with one number, or a counter in the checker |
| `throughout`, `within`, `intersect` | a register in the checker that remembers the condition |
| `s_eventually`, `##[m:$]` and other unbounded forms | a bounded range, or a counter with a limit |
| `$isunknown(x)` | nothing: the engine knows only 0 and 1, so this check belongs in simulation |
| `if (a) p else q` as a property | two assertions, `a \|-> p` and `!a \|-> q` |

None of these forms can pass. lemma-gate names the assertion and stops, or, for `if`, the engine reports an error and the gate fails. It never skips a property on its own.

A suite that was written for another tool can hold a few of these forms among many that work. Then name each such statement under `suite: set_aside` in `lemma.yaml`, or let `lemma-gate mirror` do it. It is taken out, and the attestation and every report list it with the file, the line and the reason.
