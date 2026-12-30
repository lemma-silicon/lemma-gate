# LVEF 2.0: the Lemma Verification Effectiveness Framework

Methodology specification, version 2.0. Record identifier: `lvef-2.0`. Reference implementation: lemma-gate 1.0.0.

| Document | |
| --- | --- |
| Subject | How the effectiveness of a set of SystemVerilog assertions is measured, recorded, judged and compared |
| Readers | Verification leads, CAD and quality teams, auditors, and managers who decide on the basis of a record |
| Normative parts | Chapters 2 to 13, 16 and 17. Chapters 1, 14, 15 and 18 explain |
| Machine-readable form | [`schemas/lvef_2_0.schema.json`](../schemas/lvef_2_0.schema.json), JSON Schema 2020-12 |
| Test of an implementation | [`conformance/`](../conformance/README.md): input records with the assessment that must come out, byte for byte |
| Version before | [LVEF 1.0](LVEF_v1_0.md), still in force for records with `lvef-1.0` |

The words **must** and **must not** state a requirement on a record or on the tool that writes it. **May** states a permission. Names in `code` are fields or values of the record.

**Contents:** [1 Purpose](#1-purpose-and-scope) · [2 Terms](#2-terms) · [3 The record](#3-the-record) · [4 The fault catalogue](#4-the-fault-catalogue) · [5 Prerequisites](#5-prerequisites) · [6 Classification](#6-classification-of-a-fault) · [7 Effectiveness](#7-assertion-effectiveness) · [8 Completeness](#8-assessment-completeness) · [9 Certainty](#9-classification-certainty) · [10 Scope, influence and requirements](#10-catalogue-scope-influence-and-requirements) · [11 Holdout and replay](#11-development-predeclared-holdout-and-replay) · [12 Comparison](#12-comparison-of-two-records) · [13 Policy and disposition](#13-acceptance-policy-and-disposition) · [14 Reports](#14-reports-and-operating-modes) · [15 Human review](#15-obligations-of-the-human-review) · [16 Versioning and conformance](#16-versioning-and-conformance) · [17 Industry terms](#17-mapping-to-industry-standards) · [18 References](#18-references)

### What is new in 2.0

| Subject | 1.0 | 2.0 |
| --- | --- | --- |
| Survivor | survives up to a depth | `CERTIFIED_ESCAPE`: proven that no assertion fails at any depth |
| Fault that an `assume` hides | left out of the rate as equivalent | stays in the denominator, and the `assume` is named |
| A census | had a Wilson interval | is a count and has no interval |
| A sample | Wilson interval | exact one-sided bound that the policy checks, an exact interval, and a bootstrap over statements |
| Several criteria | each at 5 % | 5 % for the whole record |
| What the suite can see at all | not measured | `state_and_output_coverage` |
| Open points | a list | each is `blocking` or `advisory` |
| Policy | thresholds | thresholds, or one of three named profiles |
| Two designs | not comparable | `PROFILE_COMPARABLE` if both used the standard catalogue |

---

## 1. Purpose and scope

A formal tool says whether an assertion holds on a design. It does not say whether the assertions would notice a design that is wrong. LVEF measures that second question. It plants known faults in the design, one at a time, runs the assertions against each one, and records which faults they notice.

LVEF 2.0 specifies five things:

1. what is measured, in dimensions that are kept apart (chapters 7 to 11);
2. how a check without a result is treated (chapters 8 and 9);
3. how the customer's acceptance policy turns the measurements into one of seven dispositions (chapter 13);
4. when two records may stand in one trend (chapter 12);
5. what the record has to hold so that another person can check it (chapter 3).

**What it does not cover.** LVEF says nothing about whether the specification is right, whether the design meets it beyond the given assertions, or whether timing, power, layout, analogue behaviour, metastability or software are correct. It is no functional coverage and no substitute for simulation, for a review, or for a sign-off. A record supports an engineering decision. It does not say that a design, a block or a silicon part is correct, complete or ready for release.

**No total score.** A record holds several numbers with their limits, and no grade, letter, index or weighted sum. One number over all dimensions could hide that a run ended early behind a high kill rate. A report that follows LVEF must not add such a number.

## 2. Terms

| Term | Meaning |
| --- | --- |
| **Design** | The RTL that is assessed, with its parameters and macro definitions |
| **Suite** | The assertions, assumptions and covers that are assessed, whoever wrote them |
| **Fault** | One small change of the RTL that is made on purpose. Also called a mutant |
| **Catalogue** | All faults that the declared operators make in the declared files under the declared settings |
| **Grading method** | `certified`: kills, equivalence and escapes are decided by proofs without a depth limit. It stands in `catalogue_settings.method`. The method `bounded` belongs to LVEF 1.0 |
| **Effort budget** | How hard the solvers try, counted in frames, conflicts and cycles, and never in seconds |
| **Output qualifier** | A rule of the customer such as `rdata: rvalid`: the first signal has a meaning only while the second is 1 |
| **Certified escape** | An observable fault of which it is proven that no assertion fails, at any depth |
| **Census** | Every fault of the catalogue that can be graded was graded |
| **Fault class** | A kind of fault, one of the twelve of chapter 4 |
| **Graded fault** | A fault of the catalogue that was drawn, elaborates, changes the netlist, is no copy of another one, and ran against the suite |
| **Split** | One of two disjoint sets of graded faults: **tuning**, which may be seen while the suite is written, and **held-out**, which is for the grade |
| **Killed** | At least one assertion that takes part in the grading fails on a trace of the design with the fault |
| **Observable** | At least one output of the design differs in at least one cycle, for some input |
| **Record** | One file `attestation.json` |
| **Method** | The rules of this document. No customer setting changes them |
| **Policy** | The thresholds and rules of the customer. They are no part of the method |
| **Criterion** | One requirement of the method or of the policy, with its result |
| **Disposition** | What the policy makes of the measurements, one of seven values |
| **Open point** | Something that a person has to accept or close, although every criterion is met. It is `blocking` or `advisory` |
| **Profile** | A named set of rules for the policy, or the name of the standard catalogue |
| **Runner** | The machine and the tools that run the assessment, with their limits of time and memory |

"Finished" and "conclusive" are different words here. A check is **finished** if the engine ended it with an answer (chapter 8). The class of a fault is **conclusive** if no further run could change it (chapter 9).

## 3. The record

A record is a JSON object with sorted, deterministic content. It has two layers.

**Evidence.** `stages`, `settings`, `source`, `tools`, `suite`, `exports_sha256` and `limits` hold what the engine saw: every assertion with its result, every fault with its place, its change and its class, the SHA-256 of every input file, the version of every tool. The identifier of this layer is `schema`, `lemma-gate/attestation/v2`. It is unchanged since lemma-gate 0.3.0.

**Assessment.** The fields that LVEF adds. All of them are computed from the evidence and the policy alone, so anybody who has the record can compute them again.

| Field | Content | Chapter |
| --- | --- | --- |
| `schema_version` | always `lvef-2.0` | 16 |
| `dimensions` | the eight dimensions | 7–11 |
| `acceptance_policy` | the rules of the customer, and whether the customer declared them | 13 |
| `disposition` | one of seven values | 13 |
| `disposition_basis` | its meaning, every criterion with its result, every open point with its severity, and the criteria that decided | 13 |
| `catalogue_settings` | what decides which faults are made, drawn and graded, and how hard the solvers try | 4 |
| `input_roles` | which input file is RTL, header, SVA or configuration | 12 |
| `decision_support` | the statement of chapter 1 about what a record is not | 1 |
| `stopped` | only if a limit ended the run: `kind`, `stage`, `detail` | 8 |
| `policy_source` | for each rule of the policy, the line of `lemma.yaml` | 13 |

The evidence layer also holds `stage0` (the design as slang elaborates it: ports, widths, parameter values, clock and reset), `copy_check` (chapter 7) and `requirement_traceability` (chapter 10).

**Two-state semantics.** Since lemma-gate 1.1.1 the evidence layer names how the engines read a value: `semantic_model` is `two_state_formal_only`. Every signal is 0 or 1 in every cycle. The four-state values X and Z of IEEE 1800 are out of scope, and the gate is fail-closed there:

| In the source | What happens |
| --- | --- |
| `$isunknown`, `$countbits` or a Z literal in an assertion | the assertion is refused. The run stops or ends as `UNSUPPORTED`, unless the statement is set aside by name. It is never counted as passed |
| an X literal in an assertion, for example `q !== 1'bx` | X is an arbitrary 0 or 1, and the assertion has to hold for both. A check for unknown values therefore fails and does not pass by accident |
| an X that the RTL assigns, a register without a reset value | an arbitrary 0 or 1 |

So a record says nothing about the propagation of X, about X-optimism or X-pessimism of a simulator, or about tri-state nets. A four-state simulation or an X-propagation tool has to answer that. A record of 1.0.0 to 1.1.0 has no such field, and the same holds for it.

**Pointers.** A decision must name its source: a `file`, a `line`, an `ast_kind` (what stands there) and a `rule_id` (which rule looked at it). This holds for every graded fault, every assumption in `masked_by`, every rule in `excused_by`, every requirement and its links, and every criterion of the disposition.

`verdict` is the answer of the gate of earlier releases, `PASS` or `FAIL`. It uses the same thresholds as the policy. A run that a limit ended has the verdict `NOT_ISSUED`.

**Integrity.** `attestation_sha256` is the SHA-256 of the whole record without itself and without `telemetry`. Every command that reads a record must check it and must refuse a record that does not match. A digest shows that the content is unchanged. It is not a signature and does not say who made the record. A signature can stand beside it: the CI of lemma-gate wraps its records in an in-toto statement and signs them, and `gh attestation verify` checks that.

**Determinism.** The same inputs, settings and tool releases give the same bytes, except `telemetry` (times and memory, in no digest). A second digest, printed as "cross-host", leaves out what can differ between platforms: the container record, the compiler that built Yosys, and the trace of each kill (which stage found it, in which cycle, and which of several failing assertions it names first). That a fault is killed must not differ.

## 4. The fault catalogue

**Generation.** For SystemVerilog, faults are made from the syntax tree of slang after elaboration (`stages.mutation.generator.engine: slang-ast`). The tree has the width and the type of every expression, the value of every parameter, and only the generate branches that these parameters build. Each fault is an edit at one place of the source text. If slang cannot elaborate the design, the operator faults are found in the tokens of the text (`tokens`), and the record says so. The families of RTL bugs need the tree.

| Class | A fault of this class |
| --- | --- |
| `operator` | another relational, logical, arithmetic or bitwise operator, a guard that is inverted or always true, a constant that is one off |
| `temporal` | an output one cycle late, a pulse that is too short or lost |
| `cwe_1262_lock_bypass` | a register lock or a write enable that does not hold |
| `cwe_1280_access_guard` | an error, privilege, address or alarm check that is weakened or comes late |
| `cwe_1271_reset_leak` | a register that is not reset, or has another value after reset |
| `part_select` | a slice that is one bit off or one bit short, an index that is one off |
| `shift_op` | a shift in the other direction |
| `ternary_mux` | the two arms of `c ? a : b` swapped, which is the same as an inverted `c` |
| `case_drop` | one item of a case statement is missing, or the default is |
| `fsm_redirect` | a state machine goes to another legal state |
| `const_boundary` | a constant is 0, 1, the largest value of its width, or the one below it |
| `concat_reorder` | two neighbours in a concatenation swapped |

The three classes with a CWE number are examples of a weakness of that kind. They are no complete test for it.

**What makes a signal a lock or a check.** The class of a security fault follows from what a signal does in the elaborated netlist, and not from its name:

| Found | Rule |
| --- | --- |
| lock | a register of up to 4 bits with a value that it keeps until reset and that is not its reset value. While it has this value, another register cannot change, whatever the inputs do. Every signal that alone can hold that register, such as its write enable, belongs to the lock. A lock that no port shows is found too |
| check | a comparison of an input with a constant (an address, a command, a privilege) that decides whether a register can change, and the signals between the two |
| alarm | a signal that alone can keep an alert or error output quiet. The output is known by its name, because a port is a part of the interface |
| reset | a signal with the value of a reset input that the configuration names, or its inverse |

The names of ports and struct fields can add to this and take nothing away. The counts stand in `stages.mutation.generator`.

**Settings that define the catalogue.** The mutated files, `fault_classes`, `coi_targets`, `targets`, macro definitions and parameters decide which faults exist. `seed`, the salt, `sampling`, `max_mutants`, `max_mutants_per_split`, `strict_coverage_classes`, `holdout_families` and `held_out_fraction` decide which of them are drawn, and into which split. All of them must stand in the record.

**The standard catalogue.** `catalogue_settings.profile` is `lemma-standard/1` if nobody chose anything that decides which faults exist: all twelve classes, made from the tree of slang, a held-out share of 0.4, no cone, no families, with the equivalence check. Otherwise it is `null`. Chapter 12 uses it to compare two designs.

**Names and layout have no part in it.** The identifier of a fault is a hash of the tokens of the file with the internal signals numbered. So other comments, another layout or other names of internal signals give the same faults, the same split and the same disposition.

**Drawing.** `max_mutants: 0` grades every fault, which is a **census**. If the catalogue is larger than another limit, a keyed hash of the seed and the identifier of each fault orders the faults, and the first ones are drawn. With `sampling: equal`, each fault class gets the same number of places, and what a small class leaves goes to the others. With `sampling: stratified`, each class gets a share in proportion to its size. A class in `strict_coverage_classes` is never sampled: each of its faults is examined. With `sampling: sequential`, the faults of each split are graded in batches, in an order that the seed fixes. The run ends as soon as the confidence sequence of chapter 7 is above the threshold or below it.

**Splitting.** A keyed hash of the seed and, if there is one, of the secret salt puts each fault into the tuning or the held-out split, with the same mix of classes and operators in both. Before the first assertion runs, the record commits to both splits: `tuning_sha256` and `held_out_sha256` are hashes of every field of every fault in the split.

**Families that are held out as a whole.** If the tuning split has faults of a class, its author knows that this class exists. `holdout_families` puts whole classes into the held-out split, and `holdout_families_drawn: n` lets the secret salt draw *n* more. The rate of the held-out split then also says how the suite does on kinds of faults that nobody saw. The run grades every fault of these classes.

**What the catalogue is not.** It is no list of the faults that the design can have. A rate over the catalogue estimates how the suite does on faults *like these*. The record must not call the catalogue complete.

## 5. Prerequisites

A kill rate has a meaning only if the assertions are true on the design as it is, and if they are exercised. So the method requires three things before any fault is graded. No policy can switch them off.

| Criterion | Requirement | Not met by |
| --- | --- | --- |
| `static_checks` | The design and the suite elaborate, without a lint or portability finding that is not waived by name | a finding |
| `assertions_hold` | Every assertion has an **unbounded** proof on the design | a counterexample, or an assertion that was never bound |
| `assertions_exercised` | Every cover and the left side of every implication is reached | one that cannot be reached |

If a prerequisite is not met, no fault is graded, and the fields of chapters 7, 9 and 10 that count faults are `null`. A `null` must be shown as "not graded" and never as 0 or 100.

A prerequisite can also have no result. If the proof of an assertion reaches its time limit, `assertions_hold` is `INCOMPLETE` and not `NOT_MET`: nobody has shown that the assertion is false. If the open-source front end or engine cannot read the design or a property, the criterion is `UNSUPPORTED`.

**Assumptions.** Every `assume property` of the suite restricts what is proven. The record lists the assumptions that the tool adds, for example the reset in the first cycle. With the audit switched on, it also says which assumption hides a case and which assertions need it.

## 6. Classification of a fault

Each graded fault gets exactly one class. In a **miter**, the design and the design with the fault get the same inputs, and all outputs must be equal in every cycle.

**Stage 0, the simulation.** All faults go into one netlist that is elaborated once. An input of it, `mutsel`, says which fault is active: 0 is the design, *k* is fault *k*. The lowered assertions run beside it on random stimulus that keeps the assumptions, on the traces that reached the covers, and on the traces that earlier proofs found. If an assertion fails, the fault is killed, and the record names the cycle, the assertion and the stimulus. The simulation can only add kills. What it does not kill goes on as if there had been none. Three controls guard it: with `mutsel` 0 the netlist must be proven equal to the design, the design must run through all of the stimulus without a failure, and the formal engine must confirm some of the kills. If one of them fails, nothing of the simulation is used. The simulation may also run a fault without the `assume` lines of the suite, with the same reset and inputs for the design. If an output then differs in any cycle, that trace is a counterexample of the design-only miter below, so its proof is not tried. It says nothing about a kill unless the trace keeps the assumptions.

After that, three formal stages look for a kill, and two miters ask whether there is anything to see. The order is fixed:

1. **Stage 1.** A bounded search to `formal.depth`, over all assertions.
2. **Equal netlists.** Is the netlist of the fault the one of the design after `opt` and `opt_clean`, or does one induction step prove both equal? Then no miter is needed. A tool may also prove it by following only the registers that the fault can change over all cycles, with every other register as a free input that both circuits share (`mutation.local_state`). This is an unbounded proof too, because it allows more behaviours than the design has.
3. **The design-only miter.** Only the reset in the first cycle and the same arbitrary power-up state are assumed, and no `assume property` of the suite. An unbounded proof here is the only way out of the certified denominator.
4. **Stage 2.** A counterexample of that miter is a witness of length *L* that shows the fault at an output. Its inputs are replayed on the faulty design with the assertions. If none fails, a bounded search goes on to *L* plus a margin.
5. **The assumption-scoped miter.** The same comparison with the `assume` properties of the suite, on the side of the original design. If only this one is proven, the assumptions hide the fault. The tool then takes them away one at a time and names those without which the fault can be seen.
6. **Stage 3.** An unbounded proof of the assertions on the faulty design. A proof means that no assertion sees this fault at any depth. A counterexample is a kill, however late.
7. **Output qualifiers.** A fault that is left is compared once more, and a difference at an output counts only while its qualifier is 1.

| Class | Condition | Conclusive |
| --- | --- | --- |
| `KILLED_SIM` | An assertion fails in the simulation. `kill_depth` is the cycle in which it did, and an earlier one may be possible | yes |
| `KILLED` | An assertion fails within `formal.depth` cycles | yes |
| `KILLED_LATE` | An assertion fails, and only later. `kill_depth` says when | yes |
| `PROVEN_EQUIVALENT_DESIGN` | No output ever differs, with no assumption of the suite | yes |
| `ASSUMPTION_MASKED` | An output can differ, but not while the assumptions of the suite hold. `masked_by` names them | yes |
| `EQUIVALENT_UNDER_PROTOCOL` | An output can differ, but only where a declared qualifier excuses it. `excused_by` names the rule | yes |
| `CERTIFIED_ESCAPE` | An output can differ, and no assertion fails at any depth | yes |
| `EQUIV_UNDECIDED` | No assertion fails at any depth, and it is not known whether an output differs | no |
| `UNDECIDED_EFFORT` | The effort budget ended before a kill or a proof | no |

**Rules**

1. Only a trace on which an assertion fails counts as a kill. A timeout, an unknown answer and a tool error must not count as a kill.
2. Only an unbounded proof counts as equivalence or as an escape. A bounded search without a difference must not.
3. A kill always wins: a fault that any stage kills is killed, whatever a miter says.
4. The equivalence check has two controls in each split: the design must equal itself, and a killed fault must differ. If a control fails, no fault of that split counts as equivalent.
5. A fault without a conclusive class counts as not noticed until a later run says otherwise.

**The effort budget.** Every engine that can decide has a limit that is counted: time frames and conflicts for PDR, cycles for k-induction, conflicts for the search. So a slow machine comes to the same class as a fast one. The budget and the list of the engines stand in `stages.mutation.effort`. Several engines can work on one proof at the same time. The record does not say which one was first, because that depends on the machine.

**A second opinion never decides.** rIC3 takes part if it is installed. It has no limit that can be counted, so its answer must not settle a class: that class could hang on the machine. If it contradicts the engines with a budget, one of the tools is wrong, and the check ends as an error.

**The wall clock is only a fuse.** If it stops a check, the fault gets no class from that, the run gets no verdict (`NOT_ISSUED`), and the disposition is `INCOMPLETE`.

## 7. Assertion effectiveness

`dimensions.assertion_effectiveness` answers: which share of the graded faults do the assertions notice? It is given for each split on its own. The two splits must not be added up, because the suite may have been written with the tuning split in view.

For a split with *n* graded faults, *k* of them killed (`KILLED_SIM`, `KILLED` or `KILLED_LATE`), *d* of them `PROVEN_EQUIVALENT_DESIGN` and *m* of them `ASSUMPTION_MASKED`:

```
raw rate        R = k / n
certified rate  C = k / (n − d)
effective rate  E = k / (n − d − m)
```

The **certified kill rate** is the default of the gate. Only a fault that is proven to change nothing, for every environment, leaves its denominator. `effective` also leaves out what the assumptions hide. Faults that a qualifier excuses stay in every denominator and are listed apart. A report must show `raw`, `certified` and the numbers of masked and excused faults next to each other. Undecided faults stay in all denominators. So a question without an answer can only lower a rate and never raise it. If the denominator is 0, the rate is `null`.

### What was graded

| `basis` | Meaning | Uncertainty |
| --- | --- | --- |
| `CENSUS` | Every fault that can be graded | none. The rate is a count, and the record must hold no interval for it |
| `SAMPLE` | A sample of them | the three fields below |
| `MIXED` | A sample, and classes that were graded in full | the whole split has none, because its rate estimates nothing. `parts.sample` has its own, and `parts.census` has none |

A census says nothing about a larger set of faults, because there is none from which this catalogue was drawn. LVEF 1.0 gave it an interval for "faults like these". That number looked like knowledge about faults that nobody had made, so it is gone.

### The uncertainty of a sample

| Field | Question that it answers | Used by a gate |
| --- | --- | --- |
| `lower_bound` | How low can the rate over *all* gradable faults be? One side | yes, with `require_lower_bound: true`, which is the default |
| `exact_95` | Between which two values is it? Two sides, 95 % | no |
| `cluster_bootstrap_95` | How much does the rate hang on a few statements? | no |

**The lower bound decides.** The catalogue is a finite set, and no fault is graded twice, so the bound is exact:

| `method` | When | Bound |
| --- | --- | --- |
| `hypergeometric` | a sample of fixed size | the smallest number *K* of kills in the population *N* for which *k* or more kills among *n* draws have a probability above α |
| `confidence_sequence` | `sampling: sequential` | the prior-posterior ratio with a uniform prior on *K* [6, 7]. It holds at every time at which the run can stop, so looking after each batch costs nothing |

The bounds are computed with whole numbers and rounded down. How many of the faults that were not drawn could be graded is not known. The bound takes all of them, which is the worst case. With `sampling: equal`, a small class is drawn more often than its share. Each class then has a bound of its own, at α divided by the number of classes, and the bound of the whole is their mean, weighted by size. This is careful, and for small samples it is low.

**The level holds for the whole record.** Two criteria use a lower bound, one for each split. If each had a level of 5 %, the chance that at least one is wrong could be almost 10 %. So `family_wise` states one level for both: α = 2.5 % for each (Bonferroni), and at most 5 % together. This is the chance that a policy accepts a suite whose true rate, over its own catalogue, is below a threshold. A census adds nothing to it. The level covers the draw of the faults, and no other error: not the choice of the operators, not an assumption that is too strong, not a mistake in the specification.

**Clusters.** The faults of one statement are often noticed or missed together. The exact bound does not need them to be independent, because it is about the draw from a fixed catalogue. A statement ends at a semicolon, and `statement` in each row is its number in the file. It is counted in tokens, so comments, line breaks and names do not move it. The bootstrap [8] draws whole statements again, 2,000 times with a fixed seed, and shows how far the rate moves. A wide interval says that a few statements carry the result. It is `null` if all faults stand in one statement.

Example: a rate of 84.6 % does not pass a threshold of 85 %, in a census or in a sample. A sample of 40 faults with 38 kills, 95 %, out of 104 has the lower bound 84.6 % and does not pass either.

### The minimal set

Many faults are noticed by almost every test, so a rate over all of them can hide one hard fault behind a hundred easy ones. `minimal_set` answers with the order of Ammann, Delamaro and Offutt [5]: a fault *a* subsumes a fault *b* if some test shows *a*, and every test that shows *a* shows *b* too. Whoever notices *a* notices *b* as well, so *b* can go.

A test is a pair of a random episode of the simulation and an output of the design, and it shows a fault if that output differs in that episode. So the order comes from the design and its stimulus, and no assertion can make its own set easier. Faults that the same tests show are one element, and it counts as killed only if all of them are. A fault without a test is an element of its own. Both halves of the bank run on the same inputs. If a solver had to find a witness for a fault of the tuning half, the registers without a reset start with other values in the held-out half. Release 1.0 did this without saying so, and the sealed records rest on it. It moves no class.

`certified_rate` = killed elements / elements. It stands beside the certified rate and must not replace it: with more tests, the order can become finer. No gate uses it.

### Assertions that repeat the RTL

An assertion that is a copy of the logic is proven by construction and notices every fault. It says nothing about the specification. `copy_check` looks for such assertions. A suspect (`RTL_COPY_SUSPECT`) must hold like every other assertion, and it takes no part in the grading, so no rate rests on it. `policy.accepted_rtl_copies` signs for one by name; it then counts, and stays an open point.

| `copy_check.rule` | A suspect is an assertion whose monitor |
| --- | --- |
| `structure` (default) | holds an expression of at least 8 operators and registers that stands in the design too, as the same tree on the same signals, whatever the names are, and that is proven equal to it |
| `meaning` | holds an expression of that size that is proven equal to a signal inside the design, however it is written; or has at least 12 operators and 60 % of the size of the logic behind the outputs that it reads |

`meaning` is the wider rule. It is not the default, because a precise specification and a correct design compute the same functions. We measured both rules on 367 assertions of six suites in this repository. In four of them (`cleanroom_secure_ctrl` and the three `opentitan` suites), a model wrote the assertions from the specification and the ports, without a view of the RTL:

| Suite | Assertions | `structure` | `meaning` | Largest piece with the structure of the design |
| --- | ---: | ---: | ---: | ---: |
| `axi_lite_handshake` (example) | 17 | 0 | 7 | 2 operators |
| `cleanroom_secure_ctrl` | 91 | 0 | 60 | 5 |
| `opentitan_rv_timer` | 88 | 0 | 59 | 6 |
| `opentitan_tlul_adapter_sram` | 65 | 0 | 0 | 5 |
| `opentitan_xbar_main` | 68 | 0 | 33 | 3 |
| `alert_handler_esc_timer` (upstream) | 38 | 0 | 0 | 1 |

So `meaning` suspects 159 of 367 assertions, and 152 of these stand in the four suites whose author never saw the RTL. It is a good question for a review and a bad rule for a gate. The limit of `structure` is the other side of this: a copy that was rewritten into another form is not found by it. `cells` and `cone_share` of every monitor stand in the record under both rules. The check does not run on designs with several clocks; `copy_check.checked` is then `false`.

## 8. Assessment completeness

`dimensions.assessment_completeness` answers: did the declared checks end? It says nothing about what they found.

```
completeness = 100 · finished / declared
```

`declared` is the number of graded faults in both splits. `finished` are those whose check against the assertions ended with an answer. `not_finished` counts the others by reason:

| Reason | Cause |
| --- | --- |
| `time_limit` | the solver reached `mutation.timeout` |
| `tool_error` | the solver ended with an error |
| `effort_limit` | every engine used up its budget |

`proof_obligations` counts in the same way how many assertions have an unbounded proof or a counterexample. `stopped_by` names the limit that ended the whole run before the faults were graded: `time_limit`, `memory_limit`, `tool_error`, `no_result`, `effort_limit` or `unsupported`, with the stage in which it happened.

**A limit of the runner is no finding about the design.** A report, an export or an exit code must not show a timeout, a lack of memory or a tool error as a failed check of the RTL or as a false assertion. The percentage must be 100 only if every check finished. 99.996 % is shown as 99.99.

## 9. Classification certainty

`dimensions.classification_certainty` answers: how many graded faults have a class that no further run can change?

```
certainty = 100 · conclusive / classified
undecided = undecided_equivalence + undecided_check_not_finished
```

`undecided_equivalence` counts the faults of the class `EQUIV_UNDECIDED`. `undecided_check_not_finished` counts the faults whose assertion check did not finish: `UNDECIDED_EFFORT`.

Completeness and certainty are different. A fault can have a finished check, which all assertions pass, and still be undecided, because nobody knows whether it changes an output. And a fault whose search for a kill used up its budget can be conclusive, if it is then proven equivalent.

**Inconclusive items.** They follow four rules:

1. They stay visible, with their number, in every report.
2. They count as not noticed in every rate (chapter 7).
3. Before a rate is called too low, the tool recounts it with the best answer that each open question can still have: an unfinished check becomes `KILLED`, an undecided equivalence becomes a proven one. If the rate would then meet the policy, the criterion is `INCOMPLETE` and not `NOT_MET`, because only a larger budget is missing.
4. A policy may accept a share of them (`min_completeness`, `min_certainty`). They then remain open points.

## 10. Catalogue scope, influence and requirements

### Catalogue scope

`dimensions.catalogue_scope` answers: what was in the catalogue, and what became of each part of it? Every fault that was generated is in exactly one of three groups:

```
generated = completed + inconclusive + excluded
graded    = completed + inconclusive
```

| Count | Meaning |
| --- | --- |
| `completed` | graded, with a conclusive class |
| `inconclusive` | graded, without one |
| `excluded` | generated and not graded, for one of the five reasons below |
| `unsupported` | statements **of the suite** that the engine cannot check. They are no faults and stand beside the sum |

| Reason for an exclusion | Why the fault is not graded |
| --- | --- |
| `outside_the_declared_cone` | it cannot reach an output of `coi_targets` |
| `not_drawn` | the sample did not take it |
| `does_not_elaborate` | the changed RTL is no valid design |
| `no_effect_on_the_netlist` | the change disappears in synthesis, for example in a branch that a parameter switches off |
| `same_circuit_as_another` | its netlist is the one of another fault, so it would count twice |

The scope also names the classes that were declared and those that were **not** (`fault_classes_not_declared`), the files that got faults, the statements that the customer set aside, and the covers that are known not to be reached.

**Wording.** A report must give the counts, and must not say or suggest that the catalogue, a class or an assessment covers all faults. "Every fault that was made for this class was examined" is allowed if it is true. The evidence layer has a key `exhaustive` from earlier releases. It means "every generated fault of these classes was examined", and no more than that. The key stays, because the published records have it.

### State and output coverage

A kill rate depends on the faults that were made. `dimensions.state_and_output_coverage` asks a question that needs no fault operator, after Chockler, Kupferman and Vardi [4]: which registers and outputs of the design can the suite notice at all? Each one is inverted on its own, in every cycle of the simulation.

| Count | Meaning |
| --- | --- |
| `observed` | an assertion failed when this register or output was inverted |
| `in_cone` | the logic of an assertion reads it, and none failed on this stimulus |
| `not_reached` | no assertion depends on it |

`percent` is the share of `observed`. `not_observed` names the others, and they are an open point of the kind `not_influenced`. The counts are given for registers and for outputs on their own. They are no part of a kill rate, and a report must show them apart from it. 100 % says that every register matters to some assertion. It does not say that the assertion checks the right thing. Without a simulation, `measured` is `false` and the counts are `null`.

### Requirements

`requirements` in `lemma.yaml` lists what has to be checked, and a comment `// @req:<id>` at an assertion says what it checks. `requirement_traceability` joins the two, and the dimension of the same name counts them. The weakest assertion decides the status of a requirement:

| Status | Meaning |
| --- | --- |
| `PROVEN` | every assertion with this tag has an unbounded proof and is exercised |
| `BOUNDED` | no counterexample within the depth, and no proof |
| `UNKNOWN` | an assertion fails or is never exercised, or only suspected copies have this tag |
| `MISSING` | no assertion has this tag |

With `min_requirement_coverage`, the share of the requirements that are `PROVEN` is a criterion of the policy. The matrix shows which assertion somebody has linked to a requirement. Whether that assertion says what the requirement means is a question for the review. The dimension is `null` if no requirement was declared.

## 11. Development, predeclared holdout and replay

### Assessment mode

A number that everybody could see while the suite was written says less than one that was fixed and hidden before. `dimensions.assessment_mode` keeps the two apart.

`DEVELOPMENT` is the default. `PREDECLARED_HOLDOUT` needs all of these:

1. The hash of the held-out split stands in the policy (`held_out_sha256`) before the run.
2. The held-out split of the run has this hash.
3. A secret salt chose the split. Without a salt, anybody who has the RTL and the seed can compute it.

The procedure is commit and reveal:

```sh
export LEMMA_GATE_HELD_OUT_SALT=$(openssl rand -hex 24)   # keep it secret until the grade
lemma-gate commit-hash --config lemma.yaml                # writes holdout_commitment.json
# write held_out_sha256 into the section policy, commit both files, then write or freeze the suite
lemma-gate check --config lemma.yaml --publish            # refuses to start without hash and salt
# publish the salt. Anybody can now make the held-out faults again and compare both hashes:
lemma-gate commit-hash --config lemma.yaml --check holdout_commitment.json
```

The file holds the hash of the held-out faults and the hash of the salt, and nothing about the faults. The salt belongs to the customer. No service of Lemma Silicon has or needs it. `commit-hash --rekor` also signs the file with cosign, which writes an entry with a time into the public transparency log Rekor. It is the only command of lemma-gate that uses the network, and only with this option.

The tool cannot see when the hash was written into the configuration. That the declaration is older than the suite and the run is shown by the history of the repository, and a reviewer has to look at it (chapter 15). If `require_predeclared_holdout` is set or a hash is declared, and the run does not meet the conditions, the criterion `predeclared_holdout` is `NOT_MET`.

The held-out split can be used once. The report names its survivors. After somebody has acted on them, the split is a tuning split, and the next grade needs a new salt.

### Reproducibility

`dimensions.reproducibility_status` is one of three values:

| Value | Meaning |
| --- | --- |
| `NOT_REPLAYED` | the run was not repeated |
| `REPLAYED_IDENTICAL` | `check --replay` ran everything a second time in a new directory on the same host, and the record had the same digest |
| `REPLAYED_DIFFERENT` | it had another digest. The criterion `replay` is then `INCONCLUSIVE`, whatever the policy says |

A replay on the same host shows that the result does not hang on chance or on files that were left over. It does not show that another host gives the same result. For that, compare the cross-host digests of two runs on two platforms.

## 12. Comparison of two records

A kill rate is a fraction of one set of faults, found with one set of tools. If either changes, the number can move although nobody touched the assertions. So `lemma-gate compare baseline.json current.json` reads the conditions before the numbers. Each difference has an effect, and the strongest effect decides.

| Eligibility | Meaning |
| --- | --- |
| `DIRECTLY_COMPARABLE` | Both records grade the same faults in the same way. A difference in the rates is a difference in what the assertions notice |
| `CONDITIONALLY_COMPARABLE` | The rates can stand side by side only together with the listed changes |
| `PROFILE_COMPARABLE` | Two designs, and the faults of both come from the same standard catalogue (chapter 4). The rates can stand in one table. They are no trend and no ranking |
| `BASELINE_RESET_REQUIRED` | The rates are about different things. The current record starts a new baseline |
| `INSUFFICIENT_INFO` | A record does not hold what the comparison needs |

| Difference | Effect | Reason |
| --- | --- | --- |
| methodology version, one record from before LVEF 1.0 | `INSUFFICIENT` | it holds no dimensions and no policy |
| methodology version, two LVEF versions | `RESET` | the dimensions are not defined in the same way |
| no graded fault in one record | `INSUFFICIENT` | there is no rate |
| module | `RESET` | two designs |
| module, both with the same standard catalogue | `PROFILE` | two designs whose faults were made by the same rules |
| catalogue settings: files, classes, cone, sampling, limits, seed, salt, held-out share, families that are held out | `RESET` | they choose other faults. If the two splits have the same hashes all the same, the change is only `NOTED` |
| fault catalogue on the same RTL | `RESET` | other faults were graded |
| equivalence check: switched on or off | `RESET` | without it, the effective rate is the raw rate |
| grading method: `bounded` or `certified` | `RESET` | the same suite gets other rates: one stops at a depth and leaves out what an assumption hides, the other does neither. This is also the difference between LVEF 1.0 and 2.0 |
| effort budget: frames, conflicts, cycles, engines | `CONDITIONAL` | a larger budget can kill or classify more faults |
| output qualifiers | `NOTED` | they change how a survivor is listed, and no rate |
| assessment mode | `RESET` | a development number was visible, a holdout was not |
| RTL, headers, parameters or macro definitions | `CONDITIONAL` | another design has other faults |
| lemma-gate version, EDA tool versions | `CONDITIONAL` | they can make or judge faults in another way |
| solver settings: depth, engines, time limits, cone slicing, history registers | `CONDITIONAL` | more effort can kill or classify more faults |
| acceptance policy: a rule of it | `CONDITIONAL` | the rates can be compared, the dispositions cannot |
| completeness below 100 %, or a replay that differed, in either record | `CONDITIONAL` | the rate can be too low, or is not stable |
| assertions | `NOTED` | this is what the rates are meant to show |
| name of the policy or its version, platform | `NOTED` | no number depends on it |

The answer must list every difference with both values, its effect and its reason, and also what is the same. The rates stand side by side in it only if the eligibility is `DIRECTLY_COMPARABLE`, `CONDITIONALLY_COMPARABLE` or `PROFILE_COMPARABLE`.

With `PROFILE_COMPARABLE`, the answer must print this warning: each design has faults of its own, and some designs are easier to check than others, so a higher rate does not say that its suite is better, that its block has fewer bugs, or that the team did better work. A trend chart must start a new line at each `BASELINE_RESET_REQUIRED`.

## 13. Acceptance policy and disposition

### Whose rule is it?

The method measures. It has no opinion on which rate is good enough. That is the policy of the customer, the section `policy` of `lemma.yaml`:

```yaml
policy:
  name: block-milestone-2                # any name; it stands in every report
  version: "3"
  profile: ""                            # exploration, milestone or release_review, see below
  min_tuning_effectiveness: 0.90
  min_held_out_effectiveness: 0.90
  basis: certified                       # or effective, or raw
  require_lower_bound: true              # a sample must meet it with its lower bound
  min_completeness: 0.95
  min_certainty: 0.95
  review_open_faults: [cwe_1262, cwe_1280, cwe_1271]
  require_predeclared_holdout: false
  held_out_sha256: ""
  require_replay: false
  accept_conditional: false              # with --mode enforce: does CONDITIONAL pass?
  accept_advisory: false                 # ... or only if no open point is blocking?
  blocking: [check_not_finished, open_fault_for_review, assumption_masked, rtl_copy_suspect,
             requirement_not_proven, statement_set_aside]
  min_requirement_coverage: 0            # share of `requirements` that must be PROVEN
  accepted_rtl_copies: []                # suspected copies of the RTL that you sign for
```

Without this section, the thresholds of the gate apply, and the record says that the customer declared none (`declared_by_customer: false`). The values above are the defaults of the tool, except the name. They are a place to start and **no recommendation for a product**. Each criterion in a record says who set it, `method` or `policy`.

### Three profiles

`policy.profile` names a set of rules, so that two teams who say "milestone" mean the same thing. It fills in what the file leaves out. What the file says itself wins, and the record lists every such setting in `acceptance_policy.profile.changed`.

| | `exploration` | `milestone` | `release_review` |
| --- | --- | --- | --- |
| For | a first look at a suite | a block on its way | before a review that decides |
| Certified rate, both splits | 50 % | 90 % | 95 % |
| Lower bound of a sample | no | yes | yes |
| Completeness and certainty | 80 % | 95 % | 100 % |
| Open faults to review | none | the three security classes | every class |
| Blocking open points | none | those of the default | all but signed copies of the RTL |
| Fault classes | all twelve | all twelve | all twelve |
| Faults | at most 60 | every one | every one |
| Predeclared holdout, replay | no | no | yes, both |
| `accept_advisory` | yes | yes | no |

Each profile has a version, now `1`. Its values must not change under the same version. No profile says that a design is ready for release, not even the last one. All of them are places to start, and **no recommendation for a product**.

### The result of a criterion

| Result | Meaning |
| --- | --- |
| `MET` | the requirement is met |
| `NOT_MET` | it is not met, and no open question could change that |
| `INCOMPLETE` | a limit of the runner left it without an answer |
| `INCONCLUSIVE` | the checks ended, and too much is undecided to answer it |
| `UNSUPPORTED` | the open-source tools cannot read what it is about |
| `NOT_EVALUATED` | an earlier criterion kept it from being asked |

### The disposition

The first line that applies decides.

| # | Condition | Disposition |
| --- | --- | --- |
| 1 | a criterion is `UNSUPPORTED` | `UNSUPPORTED` |
| 2 | there is no record, or the suite has no assertion | `NOT_ASSESSED` |
| 3 | a criterion is `NOT_MET` | `REVIEW_REQUIRED` |
| 4 | a criterion is `INCOMPLETE`, or a limit stopped the run | `INCOMPLETE` |
| 5 | a criterion is `INCONCLUSIVE` | `INCONCLUSIVE` |
| 6 | a criterion is `NOT_EVALUATED` | `NOT_ASSESSED` |
| 7 | every criterion is `MET`, and there are open points | `CONDITIONAL` |
| 8 | every criterion is `MET`, and there are none | `CRITERIA_MET` |

`REVIEW_REQUIRED` comes before `INCOMPLETE`, because a requirement that is certainly not met stays so when the rest of the run ends. `UNSUPPORTED`, `INCOMPLETE` and `INCONCLUSIVE` say nothing against the design or its assertions.

**Open points** turn `CRITERIA_MET` into `CONDITIONAL`. A person accepts or closes each one (chapter 15). `policy.blocking` names the kinds that have to be closed first:

| Kind | What it counts | Default |
| --- | --- | --- |
| `check_not_finished` | fault checks that ended without a result | `blocking` |
| `open_fault_for_review` | open faults of the classes in `review_open_faults` | `blocking` |
| `assumption_masked` | faults that an assumption hides | `blocking` |
| `rtl_copy_suspect` | assertions that may repeat the RTL, so their kills do not count | `blocking` |
| `requirement_not_proven` | requirements that are not `PROVEN` | `blocking` |
| `statement_set_aside` | statements of the suite that the engine cannot check | `blocking` |
| `open_fault` | open faults of the other classes | `advisory` |
| `not_influenced` | registers and outputs that no assertion noticed | `advisory` |
| `effort_used_up` | faults that used up the budget | `advisory` |
| `undecided_equivalence` | faults that may or may not change an output | `advisory` |
| `rate_without_lower_bound` | the rate is that of a sample, and the policy does not ask for its bound | `advisory` |
| `rtl_copy_accepted` | copies of the RTL that somebody has signed for | `advisory` |
| `requirement_tag_astray` | tags that lead nowhere | `advisory` |
| `not_triggered` | covers that are known not to be reached | `advisory` |
| `audit_finding` | findings of the audit | `advisory` |

`open_point_counts` counts the points of each severity, and a report must show both numbers with the disposition: `Conditional (1 blocking, 3 advisory)`. The severity changes no result of a criterion and no disposition. With `accept_advisory: true`, the mode `enforce` lets a `CONDITIONAL` record pass that has no blocking point.

`CRITERIA_MET` means exactly this: the criteria of the named policy are met for the named catalogue, and no point is open. It must not be shortened to "verified", "signed off", "clean" or "ready".

## 14. Reports and operating modes

**Engineering Action Plan.** Every report about a record lists the next steps in a table with five columns: Priority, Observation, Recommended Action, Owner Role, Closure Evidence. P1 comes before any decision, P2 before the next milestone, P3 as time allows. A blocking open point is P1. Open faults of the security classes come first, then timing, then the rest. The closure evidence always names something that a new record shows, or a signed acceptance. The plan proposes work. Closing all of it does not make a design ready for release.

**Operating modes.** A CI job chooses with `--mode` what the disposition does to the pipeline. The mode is not in the record, because it is no property of the result.

| Mode | Exit code | For |
| --- | --- | --- |
| `observe` | 0 for every result | the first weeks |
| `advisory` | 0 for every result, and a summary for the review of a change | teams that read it before they enforce it |
| `enforce` | 0 accepted, 1 not accepted, 3 no decision | a gate |

In every mode the exit code 2 says that the gate did not run and that there is no record. [CI_FORMATS.md](CI_FORMATS.md) has the exact table, and the mapping to JUnit XML and SARIF 2.1.0.

**Portfolio.** `lemma-gate portfolio` puts the records of several modules on one page. The manifest must name every planned module, and the page must show the whole denominator, also the modules without a record. It must not average the rates of different modules, because each has a catalogue of its own.

## 15. Obligations of the human review

The tool cannot do the following. Whoever accepts a record has to.

1. **Read the scope before the rate.** Which files, which fault classes, which exclusions, which statements set aside? Is the part of the design that carries the risk in the catalogue?
2. **Read the assumptions.** Each `assume property` can hide a case. `ASSUMPTION_MASKED` counts the faults that it hides, and `masked_by` names the line. Is each one guaranteed by the neighbour block?
3. **Judge the open faults.** `CERTIFIED_ESCAPE` is not always a missing check. The outputs may differ only where they have no meaning, for example data while `valid` is low. Whoever accepts such a fault writes down why, with the identifier of the fault, or declares the rule as an output qualifier. A qualifier is a claim about the protocol, and somebody has to check it.
4. **Check the declaration of a holdout.** Is the commit with `held_out_sha256` older than the suite and the run? Who knew the salt?
5. **Check the origin of the record.** The digest shows integrity, not authorship. Check its signature, or get the record or its digest on a way that you trust.
6. **Look at the policy.** Who set the thresholds, and when? A threshold that was lowered in the change that needed it is a finding.
7. **Sign for one record.** An acceptance names the first digits of `attestation_sha256`. It is void for any other record. The portfolio shows an acceptance of an older record as outdated.
8. **Decide with other evidence.** Simulation, coverage, reviews, CDC and lint sign-off, and silicon results stand beside a record. None of them is replaced by it.

The person who accepts a record should not be the one who wrote the suite. The method cannot check this either.

### Known limits of the method

- The faults are small and stand at one place each. A misunderstanding of the specification that runs through the whole design is no such fault.
- The engines are open source and read a subset of SVA. What they cannot read is named, and not graded.
- `CERTIFIED_ESCAPE` is a statement about this suite, this environment and this one fault. It does not say that the fault matters.
- The search for copies of the RTL finds what is written like the RTL. It does not find who wrote an assertion, or from which text.
- Two-state values only. X and Z are out of scope, see `semantic_model` in chapter 3.
- One time model for each clock setup. Metastability, glitches and timing constraints are not modelled.
- A high rate on operator faults does not carry over to security weaknesses. This is why the classes are reported on their own.

## 16. Versioning and conformance

**Versions.** `schema_version` names the method, and the version of lemma-gate names the implementation. Within `lvef-2.0` the meaning and the formula of every field stay as they are, and so do the dispositions and the values of each profile version. A changed formula, a new field of the assessment layer or a new disposition needs a new version, and `compare` then asks for a new baseline. The evidence layer may get new fields.

**LVEF 1.0 stays as it is.** Its text and its schema are those of lemma-gate 0.9.0. A record of 1.0 keeps its meaning and its bytes. lemma-gate 1.0.0 still writes such records with `mutation.method: bounded`, for the replay of older ones, and reads them in every command. It must not turn one into a record of 2.0: the evidence does not hold what 2.0 asks for. To get one, grade the module again. The defaults of 2.0 are stricter than those of 1.0. A suite that passed before can fail now although nobody touched it.

**Older records.** An attestation of lemma-gate 0.3.0 to 0.8.0 holds no LVEF disposition. A report must say so and show the recorded verdict. It must not work out a disposition later and present it as if the record held it.

**Conformance of a record.** A record conforms to LVEF 2.0 if it is valid for the schema, if its digest is right, and if its assessment layer follows from its evidence and its policy by the rules of chapters 7 to 13.

**Conformance of an implementation.** [`conformance/`](../conformance/README.md) holds reference inputs (evidence, policy and the result of the replay) and the assessment that must come out. An implementation of chapters 7 to 13 conforms if it gives the same JSON for each of them, byte for byte, with sorted keys and an indent of two. The suite tests the arithmetic and the decisions. It does not test how the evidence was found.

Lemma Silicon is the author of this method and of its reference implementation. LVEF is no standard of IEEE, Accellera or ISO, and no such body has reviewed or endorsed it. Nobody is certified by it.

## 17. Mapping to industry standards

This chapter says which words of other documents mean the same as a word of LVEF, and which only sound like it. **It is no claim of compliance.** An LVEF record is no functional safety certification, no security certification and no part of one.

### IEEE 1800-2023, SystemVerilog Assertions

| LVEF | SystemVerilog (clause 16, and Annex F for the semantics) | Relation |
| --- | --- | --- |
| assertion | `assert property`, a concurrent assertion statement | the same |
| assumption | `assume property` | the same. Its place is recorded, and `ASSUMPTION_MASKED` says what it hides |
| cover | `cover property`, and the antecedent of each implication | wider: LVEF adds a cover for each antecedent |
| `assertions_hold` | the property holds on every trace | the same, by an unbounded proof |
| `assertions_exercised` | a nonvacuous success is possible | the same question, asked of the design and not of one simulation |
| fault that is killed | the property fails on the design with the fault | the same failure, on another design |

The engine reads a subset of the language. [MULTI_CYCLE_SVA.md](MULTI_CYCLE_SVA.md) names it. A statement outside of it is set aside by name and is never counted as checked.

### Common Weakness Enumeration

| Class | CWE | What the faults show | What they do not show |
| --- | --- | --- | --- |
| `cwe_1262_lock_bypass` | CWE-1262, Improper Access Control for Register Interface | whether the suite notices a lock or a write enable that no longer holds | that every register has the access rights that it should have |
| `cwe_1280_access_guard` | CWE-1280, Access Control Check Implemented After Asset is Accessed | whether it notices a check that is weakened, skipped or one cycle late | that a check exists for every asset |
| `cwe_1271_reset_leak` | CWE-1271, Uninitialized Value on Reset for Registers Holding Security Settings | whether it notices a register that is not reset, or to another value | that the value after reset is the right one |

A kill rate for such a class says how the assertions do on these examples. It does not say that the design is free of the weakness.

### ISO 26262, fault injection

ISO 26262-5:2018 and ISO 26262-11:2018 use fault campaigns to show how well a **safety mechanism** handles **random hardware faults** in the finished circuit. LVEF uses faults to show how well **assertions** notice **design changes** before there is a circuit. The method looks alike, and the subject is another one.

| ISO 26262 term | Nearest term of LVEF | Why it is not the same |
| --- | --- | --- |
| safe fault | `PROVEN_EQUIVALENT_DESIGN` | "safe" is about a safety goal. LVEF asks only whether an output ever differs |
| detected fault | `KILLED_SIM`, `KILLED`, `KILLED_LATE` | detected by an assertion during verification, not by a mechanism in the product, and without a time for the reaction |
| residual or undetected fault | `CERTIFIED_ESCAPE` | proven that no assertion sees it. Whether it can violate a safety goal is not asked |
| fault whose effect is not known | `UNDECIDED_EFFORT`, `EQUIV_UNDECIDED` | both count against the suite |
| diagnostic coverage | certified kill rate | diagnostic coverage is weighted with failure rates. A kill rate counts each fault once and has no failure rates |
| single-point and latent-fault metric | none | must not be computed from a record |

A record can support an argument about the quality of the *verification* of a block. It must not be used as evidence for a hardware architectural metric, and it does not give or support an ASIL.

## 18. References

1. R. A. DeMillo, R. J. Lipton, F. G. Sayward, "Hints on test data selection: help for the practicing programmer", *Computer* 11 (4), 1978, pp. 34–41.
2. Y. Jia, M. Harman, "An analysis and survey of the development of mutation testing", *IEEE Transactions on Software Engineering* 37 (5), 2011, pp. 649–678.
3. A. R. Bradley, "SAT-based model checking without unrolling", *Verification, Model Checking, and Abstract Interpretation (VMCAI)*, 2011, pp. 70–87.
4. H. Chockler, O. Kupferman, M. Y. Vardi, "Coverage metrics for formal verification", *Correct Hardware Design and Verification Methods (CHARME)*, 2003, pp. 111–125.
5. P. Ammann, M. E. Delamaro, J. Offutt, "Establishing theoretical minimal sets of mutants", *IEEE International Conference on Software Testing, Verification and Validation (ICST)*, 2014, pp. 21–30.
6. S. R. Howard, A. Ramdas, J. McAuliffe, J. Sekhon, "Time-uniform, nonparametric, nonasymptotic confidence sequences", *Annals of Statistics* 49 (2), 2021, pp. 1055–1080.
7. I. Waudby-Smith, A. Ramdas, "Confidence sequences for sampling without replacement", *Advances in Neural Information Processing Systems* 33, 2020.
8. A. C. Davison, D. V. Hinkley, *Bootstrap Methods and their Application*, Cambridge University Press, 1997.
9. IEEE Std 1800-2023, *IEEE Standard for SystemVerilog: Unified Hardware Design, Specification, and Verification Language*.
10. MITRE, Common Weakness Enumeration: CWE-1262, CWE-1271, CWE-1280.
11. ISO 26262-5:2018 and ISO 26262-11:2018, *Road vehicles: Functional safety*, parts 5 and 11.
12. OASIS, *Static Analysis Results Interchange Format (SARIF) Version 2.1.0*, 2020.
13. OWASP Foundation, *CycloneDX Bill of Materials Specification*, version 1.6, 2024 (ECMA-424).
14. in-toto Attestation Framework, *Statement v1*, and SLSA, *Provenance v1*.

Other documents here: [CI_FORMATS.md](CI_FORMATS.md) (exit codes, JUnit, SARIF), [ASSURANCE.md](ASSURANCE.md) (the audit of the assertions that pass), [MULTI_CYCLE_SVA.md](MULTI_CYCLE_SVA.md) (how sequences are rewritten), [APPLIANCE_SUPPORT.md](APPLIANCE_SUPPORT.md) (the offline appliance).
