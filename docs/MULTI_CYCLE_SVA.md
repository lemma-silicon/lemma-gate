# Multi-cycle SVA and liveness: what works, and how it is checked

lemma-gate accepts a multi-cycle form only if its meaning was compared with a second implementation. This page lists the forms, says how each was compared, and names four places where Verilator 5.055, the release in our pinned tool set, does not do what IEEE 1800 says.

## Sequences

| Form | Example | Where | Limits |
| --- | --- | --- | --- |
| Delay | `a ##1 b ##2 c \|-> d ##1 e` | both sides | each `##k`: `k` from 0 to 16 |
| Range of delays | `a ##[1:3] b \|-> ##[0:2] c ##1 d` | both sides, at any place | the same |
| Repetition | `busy [*3] \|=> done`, `(a ##1 b) [*2] \|-> c` | both sides, also of a sequence | from 1 to 16 times |
| Range of counts | `req \|-> busy [*1:4] ##1 done` | both sides | from 1 to 16 times |
| `throughout` | `req \|-> !err throughout (##[1:3] ack)` | both sides | an expression on its left |
| `intersect` | `req \|-> (b ##[1:3] c) intersect (d [*2:4])` | both sides | |
| No upper limit | `a ##[1:$] b \|-> c`, `req \|-> busy [*1:$] ##1 done` | both sides | see the next section |
| Long history | `$past(d, 4)` | in any expression | from 1 to 8 cycles |

One side can last for 32 cycles, not counting `$`. A property whose monitor needs more than 512 registers is refused.

A delay or a count can also be a constant expression, such as `##LATENCY` or `##[1:DEPTH/2]`. slang elaborates the checker with the parameters that its instance gets, and lemma-gate puts the number in place of the expression. If two instances of one checker give a delay two values, lemma-gate stops and says so, because one text cannot stand for both. With `mutation.method: bounded`, or if slang cannot elaborate the design, only a `localparam` that is a plain number works, as before 1.0.

`|->` and `|=>`, `disable iff`, `$stable`, `$rose` and `$fell` work together with all of them.

### `$` on the right side

`req |-> ##[1:$] ack` can never fail in a simulation or in a proof of single cycles. IEEE 1800 reads such a sequence in an assertion as weak, so an attempt may wait for ever. lemma-gate refuses a property that can never fail, and says to write `s_eventually ack`.

`req |-> busy [*1:$] ##1 done` is another matter. It fails in the first cycle in which neither `busy` nor `done` is true, and that is what is checked. It does not say that `done` ever comes. For that, add `req |-> s_eventually done`.

### How it works

The open-source engine reads no sequence. So lemma-gate translates each side to a finite automaton and writes registers that run it (`lemma_gate/sva_nfa.py`). On the left side every match counts. On the right side an attempt is done at its first match, and it has failed when no way is left on which it could still match.

The text is read twice. lemma-gate reads the tokens of the statement, and slang builds its own syntax tree. Before anything is proven, the structure of both must be the same: every delay, count, operator and their order. If it is not, the gate stops and shows both.

## Liveness: `s_eventually`

```systemverilog
a_served: assert property (@(posedge clk) disable iff (!rst_n) req |-> s_eventually gnt);
m_answer: assume property (@(posedge clk) disable iff (!rst_n) s_eventually ready);
```

| Form | Limits |
| --- | --- |
| `s_eventually e`, `L \|-> s_eventually e`, `L \|=> s_eventually e` | `e` is an expression; `L` is any left side from above; one clock; `mutation.method: certified` with slang |

No finite trace breaks such a property. A design has finitely many states, so if some request waits for ever, there is a trace that comes back to a state in which it has been before, and nothing was served in between. This is a *lasso*: a stem, and a loop that repeats. lemma-gate looks for one with the reduction of Biere, Artho and Schuppan (*Liveness Checking as Safety Checking*, FMICS 2002): an input stores a copy of the state at some cycle, and an assertion says that the state never comes back to the copy while the request still waits. A proof of that assertion with PDR or k-induction holds for every infinite trace. If it fails, the record says how long the stem and the loop are, and no lasso is shorter.

An `assume` with `s_eventually` is a fairness assumption: a loop counts only if what it promises comes in it. Without one, an environment that never answers is legal, and the lasso shows it.

In the grade, a fault that breaks no other assertion is checked against the liveness properties too. If it makes a request wait for ever, it is killed, with the lasso in its row. A certified escape has a proof that every wait ends on the faulty design as well.

What the rest of the gate does with it: `s_eventually` in an `assume` has no effect on assertions about single cycles. They are proven without it, which is the stronger statement.

## How it was compared

`tests/test_sva_nfa.py` holds 86 properties with sequences. Each runs on 50,000 random cycles: half of them with inputs that change at the clock edge, half with inputs that change between two edges, with resets in the middle of an attempt, overlapping attempts and attempts that are never triggered.

| Compared with | Properties | Result |
| --- | ---: | --- |
| Verilator, on the property as it is written | 40 | the same cycles |
| Verilator, on the same property written without a range on the left side | 21 | the same cycles |
| A reference in Python that keeps every attempt apart (`tests/sva_reference.py`), on the first 1,500 cycles of both runs | 83, all but the covers | the same cycles |

25 of the 86 have only the Python reference, because Verilator does not read the form or reads it in another way. A property that never fails on the random inputs counts as a failure of the test. `tests/test_lowering_semantics.py` compares 54 more, those of the releases before, in the same way.

`tests/test_liveness.py` checks liveness on designs whose answer is known: a fair arbiter and one that starves a port, two parties that step back from each other for ever, a slot that depends on its environment, and a timer. Verilator then runs each lasso 60 times round and must see the same loop every time.

## Where Verilator 5.055 and IEEE 1800 differ

Each of these has a test with the installed Verilator. If a later release does what the standard says, that test fails and tells us, and the form can then be compared as it is written.

**1. A range on the left side misses matches that overlap.** IEEE 1800 starts the right side after *every* match of the left side. In this trace, the attempt from cycle 2 matches in cycle 4, where `c` is low:

| Cycle | 1 | 2 | 3 | 4 |
| --- | :---: | :---: | :---: | :---: |
| `a` | 1 | 1 | 0 | 0 |
| `b` | 0 | 0 | 1 | 1 |
| `c` | 0 | 0 | 1 | 0 |
| `a ##1 b \|-> c` | | | holds | |
| `a ##2 b \|-> c` | | | holds | **fails** |
| `a ##[1:2] b \|-> c` in Verilator | | | | nothing is reported |
| `a ##[1:2] b \|-> c` in lemma-gate | | | holds | **fails** |

Releases before 1.1 refused this form. It is accepted now, because there is something to compare it with: the assertions that name each delay. **If your team simulates with Verilator, write those separate assertions.** The simulation can miss a failure of the short form that lemma-gate reports.

**2. A range of counts on the right side gives up too early.** With `b` true in cycles 1 and 2 and `c` in cycle 3, `b [*2] ##1 c` matches, and so must `b [*1:3] ##1 c`. Verilator reports a failure in cycle 2.

**3. A logical or before a delay hides failures.** `(b || c) ##2 d` and `(b | c) ##2 d` mean the same for single bits. With `b` and `c` at 0 all the time, Verilator reports only the second one.

**4. Some forms are not read at all:** a range that is not the last delay of the right side, `intersect` of sequences with several lengths, and the repetition of a sequence.

## What is refused

| Form | What to write |
| --- | --- |
| `req \|-> ##[1:$] ack` | `req \|-> s_eventually ack` |
| `[*0]`, `[*0:n]`, `[*]`, `[->n]`, `[=n]` | a count from 1, or a counter in the checker |
| `within`, `first_match`, `and` and `or` of sequences | `throughout` or `intersect`, or a register in the checker |
| `s_always`, `until`, `nexttime`, `strong(...)`, `s_eventually [m:n]` | a bounded range, or `s_eventually` with one expression |
| Local variables | a register in the checker |
| `$isunknown(x)` | nothing: the engine knows only 0 and 1, so this check belongs in simulation |
| `if (a) p else q` as a property | two assertions, `a \|-> p` and `!a \|-> q` |

None of these forms can pass. lemma-gate names the assertion and stops, or, for `if`, the engine reports an error and the gate fails. It never skips a property on its own.

A suite that was written for another tool can hold a few of these forms among many that work. Then name each such statement under `suite: set_aside` in `lemma.yaml`, or let `lemma-gate mirror` do it. It is taken out, and the attestation and every report list it with the file, the line and the reason.
