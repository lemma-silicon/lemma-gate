# LVEF 1.0: the Lemma Verification Effectiveness Framework

Methodology specification, version 1.0. Record identifier: `lvef-1.0`. Reference implementation: lemma-gate 0.9.0.

| Document | |
| --- | --- |
| Subject | How the effectiveness of a set of SystemVerilog assertions is measured, recorded, judged and compared |
| Readers | Verification leads, CAD and quality teams, auditors, and managers who decide on the basis of a record |
| Normative parts | Chapters 2 to 13 and 16. Chapters 1, 14 and 15 explain |
| Machine-readable form | [`schemas/lvef_1_0.schema.json`](../schemas/lvef_1_0.schema.json), JSON Schema 2020-12 |

The words **must** and **must not** state a requirement on a record or on the tool that writes it. **May** states a permission. Names in `code` are fields or values of the record.

**Contents:** [1 Purpose](#1-purpose-and-scope) · [2 Terms](#2-terms) · [3 The record](#3-the-record) · [4 The fault catalogue](#4-the-fault-catalogue) · [5 Prerequisites](#5-prerequisites) · [6 Classification](#6-classification-of-a-fault) · [7 Effectiveness](#7-assertion-effectiveness) · [8 Completeness](#8-assessment-completeness) · [9 Certainty](#9-classification-certainty) · [10 Scope and exclusions](#10-catalogue-scope-and-exclusions) · [11 Holdout and replay](#11-development-predeclared-holdout-and-replay) · [12 Comparison](#12-comparison-of-two-records) · [13 Policy and disposition](#13-acceptance-policy-and-disposition) · [14 Reports](#14-reports-and-operating-modes) · [15 Human review](#15-obligations-of-the-human-review) · [16 Versioning and references](#16-versioning-conformance-and-references)

---

## 1. Purpose and scope

A formal tool says whether an assertion holds on a design. It does not say whether the assertions would notice a design that is wrong. LVEF measures that second question. It plants known faults in the design, one at a time, runs the assertions against each one, and records which faults they notice.

LVEF 1.0 specifies five things:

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
| **Fault class** | A kind of fault: `operator`, `temporal`, `cwe_1262_lock_bypass`, `cwe_1280_access_guard`, `cwe_1271_reset_leak` |
| **Graded fault** | A fault of the catalogue that was drawn, elaborates, changes the netlist, is no copy of another one, and ran against the suite |
| **Split** | One of two disjoint sets of graded faults: **tuning**, which may be seen while the suite is written, and **held-out**, which is for the grade |
| **Killed** | At least one assertion has a counterexample on the design with the fault |
| **Observable** | At least one output of the design differs in at least one cycle, for some input |
| **Record** | One file `attestation.json` |
| **Method** | The rules of this document. No customer setting changes them |
| **Policy** | The thresholds and rules of the customer. They are no part of the method |
| **Criterion** | One requirement of the method or of the policy, with its result |
| **Disposition** | What the policy makes of the measurements, one of seven values |
| **Open point** | Something that a person has to accept or close, although every criterion is met |
| **Runner** | The machine and the tools that run the assessment, with their limits of time and memory |

"Finished" and "conclusive" are different words here. A check is **finished** if the engine ended it with an answer (chapter 8). The class of a fault is **conclusive** if no further run could change it (chapter 9).

## 3. The record

A record is a JSON object with sorted, deterministic content. It has two layers.

**Evidence.** `stages`, `settings`, `source`, `tools`, `suite`, `exports_sha256` and `limits` hold what the engine saw: every assertion with its result, every fault with its place, its change and its class, the SHA-256 of every input file, the version of every tool. The identifier of this layer is `schema`, `lemma-gate/attestation/v2`. It is unchanged since lemma-gate 0.3.0.

**Assessment.** The fields that LVEF 1.0 adds. All of them are computed from the evidence and the policy alone, so anybody who has the record can compute them again.

| Field | Content | Chapter |
| --- | --- | --- |
| `schema_version` | always `lvef-1.0` | 16 |
| `dimensions` | the six dimensions | 7–11 |
| `acceptance_policy` | the rules of the customer, and whether the customer declared them | 13 |
| `disposition` | one of seven values | 13 |
| `disposition_basis` | its meaning, every criterion with its result, every open point | 13 |
| `catalogue_settings` | what decides which faults are made, drawn and graded, and how hard the solvers try | 4 |
| `input_roles` | which input file is RTL, header, SVA or configuration | 12 |
| `decision_support` | the statement of chapter 1 about what a record is not | 1 |
| `stopped` | only if a limit ended the run: `kind`, `stage`, `detail` | 8 |

`verdict` is the answer of the gate of earlier releases, `PASS` or `FAIL`. It uses the same thresholds as the policy. A run that a limit ended has the verdict `NOT_ISSUED`.

**Integrity.** `attestation_sha256` is the SHA-256 of the whole record without itself and without `telemetry`. Every command that reads a record must check it and must refuse a record that does not match. A digest shows that the content is unchanged. It is not a signature and does not say who made the record.

**Determinism.** The same inputs, settings and tool releases give the same bytes, except `telemetry` (times and memory, in no digest). A second digest, printed as "cross-host", leaves out the three things that can differ between platforms: the container record, the compiler that built Yosys, and which of several failing assertions the solver names first.

## 4. The fault catalogue

**Generation.** The operators work on the source text and change one place each. `operator` faults change a relational, logical, arithmetic or bitwise operator, a guard, or a constant. The other classes make an output late, shorten a pulse, weaken a lock or a write enable, weaken an error, privilege or address check, or remove or change a reset. The three classes with a CWE number are examples of a weakness of that kind. They are no complete test for it.

**Settings that define the catalogue.** The mutated files, `fault_classes`, `coi_targets`, `targets`, macro definitions and parameters decide which faults exist. `seed`, the salt, `sampling`, `max_mutants`, `max_mutants_per_split`, `strict_coverage_classes` and `held_out_fraction` decide which of them are drawn, and into which split. All of them must stand in the record.

**Drawing.** If the catalogue is larger than the limit, a keyed hash of the seed and the identifier of each fault orders the faults, and the first ones are drawn. With `sampling: equal`, each fault class gets the same number of places, and what a small class leaves goes to the others. With `sampling: stratified`, each class gets a share in proportion to its size. A class in `strict_coverage_classes` is never sampled: each of its faults is examined.

**Splitting.** A keyed hash of the seed and, if there is one, of the secret salt puts each fault into the tuning or the held-out split, with the same mix of classes and operators in both. Before the first assertion runs, the record commits to both splits: `tuning_sha256` and `held_out_sha256` are hashes of every field of every fault in the split.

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

Each graded fault runs against all assertions: first a bounded search, then, for those that survive, a comparison with the original design in a miter. In the miter both circuits get the same inputs, and all outputs must be equal in every cycle. Each fault gets exactly one class.

| Class | Condition | Conclusive |
| --- | --- | --- |
| `KILLED` | An assertion has a counterexample on the design with the fault | yes |
| `PROVEN_EQUIVALENT` | An unbounded proof shows that no output ever differs | yes |
| `SURVIVED_REAL` | A counterexample shows an output that differs, and no assertion failed | yes, if every assertion check of this fault finished; otherwise no |
| `EQUIV_UNDECIDED` | Neither the proof nor a counterexample was found in time | no |

Rules:

1. Only a counterexample counts as a kill. A timeout, an unknown answer and a tool error must not count as a kill.
2. Only an unbounded proof counts as equivalence. A bounded search without a difference must not.
3. The equivalence check has two controls in each split: the design must equal itself, and a killed fault must differ. If a control fails, no fault of that split counts as equivalent.
4. A fault that survives because the solver stopped is marked as such, and it counts as not noticed until a later run says otherwise.

The proof of equivalence rests on the assumptions of the suite as the original design sees them, on the reset in the first cycle, and on the same arbitrary power-up state of both circuits. An assumption that is too strong can make a fault look equivalent. This is a reason to review the assumptions (chapter 15).

## 7. Assertion effectiveness

`dimensions.assertion_effectiveness` answers: which share of the graded faults do the assertions notice? It is given for each split on its own. The two splits must not be added up, because the suite may have been written with the tuning split in view.

For a split with *n* graded faults, *k* of them `KILLED` and *e* of them `PROVEN_EQUIVALENT`:

```
raw rate        R = k / n
effective rate  E = k / (n − e)
```

`raw` counts an equivalent fault as a gap. `effective` leaves it out, because no assertion can notice a change that changes nothing. Undecided faults stay in both denominators. So a question without an answer can only lower a rate and never raise it. If the denominator is 0, the rate is `null`.

**Interval.** Each rate has the two-sided 95 % Wilson score interval without continuity correction [1, 2]. With *p* = *k*/*m* for the denominator *m*, and *z* = 1.959964:

```
low, high = ( p + z²/2m  ∓  z · sqrt( p(1−p)/m + z²/4m² ) )  /  ( 1 + z²/m )
```

It stays inside 0 and 1 and has a width also at 0 % and 100 %. Example: 23 of 23 is a rate of 100 % with the interval from 85.7 % to 100 %. This is why a rate must not be shown without its counts and its interval.

**What the interval says.** `basis` names what was graded:

| `basis` | Meaning | How to read the interval |
| --- | --- | --- |
| `SAMPLE` | A sample of the faults that can be graded | the sampling error for the rate over this catalogue |
| `CENSUS` | All of them | there is no sampling error for this catalogue. The interval reads the faults as a sample of faults like them |
| `MIXED` | A sample, and classes that were graded in full | the whole split has no interval, because its rate estimates nothing. `parts.census` and `parts.sample` have their own |

The interval covers no other error: not the choice of the operators, not an assumption that is too strong, not a mistake in the specification.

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
| `no_result` | the solver gave up without an answer |

`proof_obligations` counts in the same way how many assertions have an unbounded proof or a counterexample. `stopped_by` names the limit that ended the whole run before the faults were graded: `time_limit`, `memory_limit`, `tool_error`, `no_result` or `unsupported`, with the stage in which it happened.

**A limit of the runner is no finding about the design.** A report, an export or an exit code must not show a timeout, a lack of memory or a tool error as a failed check of the RTL or as a false assertion. The percentage must be 100 only if every check finished. 99.996 % is shown as 99.99.

## 9. Classification certainty

`dimensions.classification_certainty` answers: how many graded faults have a class that no further run can change?

```
certainty = 100 · conclusive / classified
undecided = undecided_equivalence + undecided_check_not_finished
```

`undecided_equivalence` counts the faults of the class `EQUIV_UNDECIDED`. `undecided_check_not_finished` counts the faults of the class `SURVIVED_REAL` whose assertion check did not finish.

Completeness and certainty are different. A fault can have a finished check, which all assertions pass, and still be undecided, because nobody knows whether it changes an output. And a fault whose check timed out can be conclusive, if it is then proven equivalent.

**Inconclusive items.** They follow four rules:

1. They stay visible, with their number, in every report.
2. They count as not noticed in both rates (chapter 7).
3. Before a rate is called too low, the tool recounts it with the best answer that each open question can still have: an unfinished check becomes `KILLED`, an undecided equivalence becomes `PROVEN_EQUIVALENT`. If the rate would then meet the policy, the criterion is `INCOMPLETE` or `INCONCLUSIVE`, and not `NOT_MET`.
4. A policy may accept a share of them (`min_completeness`, `min_certainty`). They then remain open points.

## 10. Catalogue scope and exclusions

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

## 11. Development, predeclared holdout and replay

### Assessment mode

A number that everybody could see while the suite was written says less than one that was fixed and hidden before. `dimensions.assessment_mode` keeps the two apart.

`DEVELOPMENT` is the default. `PREDECLARED_HOLDOUT` needs all of these:

1. The hash of the held-out split stands in the policy (`held_out_sha256`) before the run.
2. The held-out split of the run has this hash.
3. A secret salt chose the split. Without a salt, anybody who has the RTL and the seed can compute it.

The procedure:

```sh
export LEMMA_GATE_HELD_OUT_SALT=$(openssl rand -hex 24)   # keep it secret until the grade
lemma-gate declare-holdout --config lemma.yaml            # prints held_out_sha256
# write the hash into the section policy, commit, and then write or freeze the suite
lemma-gate check --config lemma.yaml                      # grade once
```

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
| `BASELINE_RESET_REQUIRED` | The rates are about different things. The current record starts a new baseline |
| `INSUFFICIENT_INFO` | A record does not hold what the comparison needs |

| Difference | Effect | Reason |
| --- | --- | --- |
| methodology version, one record from before LVEF 1.0 | `INSUFFICIENT` | it holds no dimensions and no policy |
| methodology version, two LVEF versions | `RESET` | the dimensions are not defined in the same way |
| no graded fault in one record | `INSUFFICIENT` | there is no rate |
| module | `RESET` | two designs |
| catalogue settings: files, classes, cone, sampling, limits, seed, salt, held-out share | `RESET` | they choose other faults. If the two splits have the same hashes all the same, the change is only `NOTED` |
| fault catalogue on the same RTL | `RESET` | other faults were graded |
| equivalence check: switched on or off | `RESET` | without it, the effective rate is the raw rate |
| assessment mode | `RESET` | a development number was visible, a holdout was not |
| RTL, headers, parameters or macro definitions | `CONDITIONAL` | another design has other faults |
| lemma-gate version, EDA tool versions | `CONDITIONAL` | they can make or judge faults in another way |
| solver settings: depth, engines, time limits, cone slicing, history registers | `CONDITIONAL` | more effort can kill or classify more faults |
| acceptance policy: a rule of it | `CONDITIONAL` | the rates can be compared, the dispositions cannot |
| completeness below 100 %, or a replay that differed, in either record | `CONDITIONAL` | the rate can be too low, or is not stable |
| assertions | `NOTED` | this is what the rates are meant to show |
| name of the policy or its version, platform | `NOTED` | no number depends on it |

The answer must list every difference with both values, its effect and its reason, and also what is the same. The rates stand side by side in it only if the eligibility is `DIRECTLY_COMPARABLE` or `CONDITIONALLY_COMPARABLE`. A trend chart must start a new line at each `BASELINE_RESET_REQUIRED`.

## 13. Acceptance policy and disposition

### Whose rule is it?

The method measures. It has no opinion on which rate is good enough. That is the policy of the customer, the section `policy` of `lemma.yaml`:

```yaml
policy:
  name: block-milestone-2                # any name; it stands in every report
  version: "3"
  min_tuning_effectiveness: 0.90
  min_held_out_effectiveness: 0.90
  basis: effective                       # or raw
  require_lower_bound: false             # true: the lower end of the interval must meet it too
  min_completeness: 0.95
  min_certainty: 0.95
  review_open_faults: [cwe_1262, cwe_1280, cwe_1271]
  require_predeclared_holdout: false
  held_out_sha256: ""
  require_replay: false
  accept_conditional: false              # with --mode enforce: does CONDITIONAL pass?
```

Without this section, the thresholds of the gate apply, and the record says that the customer declared none (`declared_by_customer: false`). The values above are the defaults of the tool, except the name. They are a place to start and **no recommendation for a product**. Each criterion in a record says who set it, `method` or `policy`.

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

**Open points** turn `CRITERIA_MET` into `CONDITIONAL`: fault checks that did not finish, undecided equivalences, open faults of the classes in `review_open_faults`, statements that were set aside, covers that are known not to be reached, and findings of the audit. A person accepts or closes each one (chapter 15).

`CRITERIA_MET` means exactly this: the criteria of the named policy are met for the named catalogue, and no point is open. It must not be shortened to "verified", "signed off", "clean" or "ready".

## 14. Reports and operating modes

**Engineering Action Plan.** Every report about a record lists the next steps in a table with five columns: Priority, Observation, Recommended Action, Owner Role, Closure Evidence. P1 comes before any decision, P2 before the next milestone, P3 as time allows. Open faults of the security classes come first, then timing, then the rest. The closure evidence always names something that a new record shows, or a signed acceptance. The plan proposes work. Closing all of it does not make a design ready for release.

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
2. **Read the assumptions.** Each `assume property` can hide a case and can make a fault look equivalent. Is each one guaranteed by the neighbour block?
3. **Judge the open faults.** `SURVIVED_REAL` is not always a missing check. The outputs may differ only where they have no meaning, for example data while `valid` is low. Whoever accepts such a fault writes down why, with the identifier of the fault.
4. **Check the declaration of a holdout.** Is the commit with `held_out_sha256` older than the suite and the run? Who knew the salt?
5. **Check the origin of the record.** The digest shows integrity, not authorship. Get the record or its digest on a way that you trust.
6. **Look at the policy.** Who set the thresholds, and when? A threshold that was lowered in the change that needed it is a finding.
7. **Sign for one record.** An acceptance names the first digits of `attestation_sha256`. It is void for any other record. The portfolio shows an acceptance of an older record as outdated.
8. **Decide with other evidence.** Simulation, coverage, reviews, CDC and lint sign-off, and silicon results stand beside a record. None of them is replaced by it.

The person who accepts a record should not be the one who wrote the suite. The method cannot check this either.

### Known limits of the method

- The faults are small and stand at one place each. A misunderstanding of the specification that runs through the whole design is no such fault.
- The engines are open source and read a subset of SVA. What they cannot read is named, and not graded.
- One time model for each clock setup. Metastability, glitches and timing constraints are not modelled.
- A high rate on operator faults does not carry over to security weaknesses. This is why the classes are reported on their own.

## 16. Versioning, conformance and references

**Versions.** `schema_version` names the method, and the version of lemma-gate names the implementation. Within `lvef-1.0` the meaning, the formulas and the values of every field in this document stay as they are. A new field in the assessment layer, a new value of a disposition or a changed formula needs a new version, and `compare` then asks for a new baseline. The evidence layer may get new fields.

**Older records.** An attestation of lemma-gate 0.3.0 to 0.8.0 holds no LVEF disposition. A report must say so and show the recorded verdict. It must not work out a disposition later and present it as if the record held it. To get one, grade the module again.

**Conformance.** A record conforms to LVEF 1.0 if it is valid for the schema, if its digest is right, and if its assessment layer follows from its evidence and its policy by the rules of chapters 7 to 13. Lemma Silicon is the author of this method and of its reference implementation. LVEF is no standard of IEEE, Accellera or ISO, and no such body has reviewed or endorsed it. Nobody is certified by it.

**References**

1. E. B. Wilson, "Probable inference, the law of succession, and statistical inference", *Journal of the American Statistical Association* 22 (158), 1927, pp. 209–212.
2. L. D. Brown, T. T. Cai, A. DasGupta, "Interval estimation for a binomial proportion", *Statistical Science* 16 (2), 2001, pp. 101–133.
3. R. A. DeMillo, R. J. Lipton, F. G. Sayward, "Hints on test data selection: help for the practicing programmer", *Computer* 11 (4), 1978, pp. 34–41.
4. Y. Jia, M. Harman, "An analysis and survey of the development of mutation testing", *IEEE Transactions on Software Engineering* 37 (5), 2011, pp. 649–678.
5. IEEE Std 1800-2017, *IEEE Standard for SystemVerilog: Unified Hardware Design, Specification, and Verification Language*.
6. MITRE, Common Weakness Enumeration: CWE-1262, CWE-1271, CWE-1280.
7. OASIS, *Static Analysis Results Interchange Format (SARIF) Version 2.1.0*, 2020.
8. OWASP Foundation, *CycloneDX Bill of Materials Specification*, version 1.6, 2024 (ECMA-424).

Other documents here: [CI_FORMATS.md](CI_FORMATS.md) (exit codes, JUnit, SARIF), [ASSURANCE.md](ASSURANCE.md) (the audit of the assertions that pass), [MULTI_CYCLE_SVA.md](MULTI_CYCLE_SVA.md) (how sequences are rewritten), [APPLIANCE_SUPPORT.md](APPLIANCE_SUPPORT.md) (the offline appliance).
