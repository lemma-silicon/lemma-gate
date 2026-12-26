# What a CI job sees: exit codes, JUnit XML, SARIF

A CI server has two words for a bad result: failed and not failed. An assessment has more. This page says exactly how the seven dispositions of [LVEF 1.0](LVEF_v1_0.md) become an exit code, a JUnit test case and a SARIF result. One rule stands above the tables:

> **A check that ran out of time or memory is never shown as a failed check of the RTL.**

## Exit codes

```sh
lemma-gate check --config lemma.yaml --mode observe     # or advisory, or enforce
```

| Disposition | `observe` | `advisory` | `enforce` | no `--mode` |
| --- | --- | --- | --- | --- |
| `CRITERIA_MET` | 0 | 0 | 0 | 0 |
| `CONDITIONAL` | 0 | 0 | 1, or 0 with `policy.accept_conditional: true` | 0 |
| `REVIEW_REQUIRED` | 0 | 0 | 1 | 1, or 0 if only `predeclared_holdout` is not met, which the verdict does not know |
| `INCOMPLETE` | 0 | 0 | 3 | the verdict decides: 0 or 1 |
| `INCONCLUSIVE` | 0 | 0 | 3 | the verdict decides: 0 or 1 |
| `UNSUPPORTED` | 0 | 0 | 3 | 1, or 2 if no record could be written |
| `NOT_ASSESSED` | 0 | 0 | 3 | 1 |
| the gate did not run, there is no record | 2 | 2 | 2 | 2 |

- **`observe`** never stops a pipeline because of a result. The code is not 0 only if there is no record: an unreadable config, a missing tool, a crash.
- **`advisory`** does the same and also writes `PR_REVIEW_SUMMARY.md`: the disposition, each criterion, the open points and the first five steps of the Engineering Action Plan. The GitHub Action puts it on top of the job summary.
- **`enforce`** applies the section `policy` of `lemma.yaml`, or the thresholds of the gate if there is none. The code 1 says "the policy does not accept this". The code 3 says "there is no decision". A pipeline can repeat the job on a larger runner after a 3, and must not after a 1.
- **Without `--mode`** the exit code follows the verdict `PASS` or `FAIL`, as in every release before 0.9.0.

With a mode, a run that ends early leaves a record too: a property that the engine cannot read gives `UNSUPPORTED`, and a solver that runs out of memory gives `INCOMPLETE`. Both have the verdict `NOT_ISSUED`. Without a mode these two are an error with the code 2 and no record, as before.

`lemma-gate mirror` has the same option. The mode is not in the record, because it is no property of the result.

### In the templates

| Where | Setting |
| --- | --- |
| GitHub Action | `with: {mode: advisory}`. The outputs are `verdict`, `disposition` and `attestation-sha256` |
| GitLab, Jenkins, `run_airgapped.sh` | `LEMMA_GATE_MODE` |

## The classes of a problem

Both formats name one of these classes for each problem.

| Class | Result of the criterion | Meaning | Typical cause |
| --- | --- | --- | --- |
| `ASSESSMENT_CRITERIA_NOT_MET` | `NOT_MET` | a check ended, and its result is not good enough | a counterexample, a dead cover, a low rate |
| `ASSESSMENT_INCOMPLETE_RUNNER_LIMIT` | `INCOMPLETE` | time, memory or a tool error ended the check before a result | `formal.timeout`, `mutation.timeout`, out of memory |
| `ASSESSMENT_INCONCLUSIVE` | `INCONCLUSIVE` | the checks ended, and too much is undecided to judge | equivalence proofs without an answer |
| `ASSESSMENT_UNSUPPORTED_CONSTRUCT` | `UNSUPPORTED` | the open-source tools cannot read it | an SVA operator outside the supported subset |

## JUnit XML

The file is valid for the schema of the Jenkins xUnit plugin (`junit-10.xsd`). JUnit has two elements for a problem, and test pages count them apart.

| Class | Element | Attribute `type` |
| --- | --- | --- |
| `ASSESSMENT_CRITERIA_NOT_MET` | `<failure>` | the name of the class |
| the three others | `<error>` | the name of the class |
| not evaluated, because an earlier criterion is not met | `<skipped>` | |

So `failures="0" errors="3"` reads: nothing is known to be wrong, and three checks have no result.

| Suite | One test case for each | `<failure>` | `<error>` |
| --- | --- | --- | --- |
| `static` | static check | a lint or portability finding, a checker that is not port-only | an unsupported construct |
| `assertions` | assertion | a counterexample. The message has the step | no unbounded proof in the time limit |
| `non_vacuity` | cover and trigger | it cannot be reached | the search was cut off before it was reached |
| `mutation` | threshold of a split, and fault class | the rate is too low, also with the best answer to every open question | the rate is too low, and open questions could change that |
| `assessment` | completeness, certainty, and if they are asked for: audit, predeclared holdout, replay | a forbidden audit finding, no valid declaration | too few checks ended, too much is undecided, a replay is missing or differs |

- A surviving fault alone is no failure, because the policy has a threshold for that. It stands in the output of its fault class.
- A cover in `formal.known_unreached` is `<skipped>`.
- The properties of the first suite hold `verdict`, `disposition`, `attestation_sha256` and the tool versions.
- Jenkins and GitLab turn a pipeline or a build unstable for errors as well as for failures. The two counts tell a reader which one it is, and the exit code of `enforce` tells a script.

## SARIF 2.1.0

The file is valid for the schema that it names. Each result has `properties.assessment_class`.

| Rule | `level` | `kind` | Class |
| --- | --- | --- | --- |
| `LG-UNSOUND` an assertion that the design violates | `error` | `fail` | `ASSESSMENT_CRITERIA_NOT_MET` |
| `LG-VACUOUS` a cover or trigger that cannot be reached | `error` | `fail` | `ASSESSMENT_CRITERIA_NOT_MET` |
| `LG-LINT`, `LG-PORTABILITY`, `LG-PORT-ONLY` | `error` | `fail` | `ASSESSMENT_CRITERIA_NOT_MET` |
| `LG-GATE` another criterion that is not met, for example a rate | `error` | `fail` | `ASSESSMENT_CRITERIA_NOT_MET` |
| `LG-INCOMPLETE` a limit of the runner ended a check | `none` | `open` | `ASSESSMENT_INCOMPLETE_RUNNER_LIMIT` |
| `LG-INCONCLUSIVE` too much is undecided | `none` | `open` | `ASSESSMENT_INCONCLUSIVE` |
| `LG-UNSUPPORTED` the tools cannot read it | `none` | `open` | `ASSESSMENT_UNSUPPORTED_CONSTRUCT` |
| `LG-GAP-…` a fault that no assertion noticed | `warning`, or `note` for an operator fault | `fail` | `VERIFICATION_GAP` |
| `LG-GAP-…` a fault whose check did not end | `none` | `open` | `ASSESSMENT_INCOMPLETE_RUNNER_LIMIT` |
| `LG-GAP-…` a fault that may change no output | `none` | `review` | `ASSESSMENT_INCONCLUSIVE` |

SARIF leaves out `kind` if it is `fail`, which is its default, and asks for the level `none` with every other kind.

- **The run.** `invocations[0].executionSuccessful` is `false` only if a limit ended the whole run. It says nothing about the findings. Each `LG-INCOMPLETE` also stands in `toolExecutionNotifications` with the level `warning`, because that is the place in SARIF for problems of the tool.
- **A gap is no defect of the RTL.** lemma-gate put the fault there on purpose. The text of each result says so.
- `runs[0].properties` holds `verdict`, `disposition`, `attestation_sha256` and `failed_stages`.
- `LG-UNPROVEN` of earlier releases is now `LG-INCOMPLETE`. If a filter of yours names the old rule, change it.

## Records from before 0.9.0

`lemma-gate export` still reads them. They hold no LVEF disposition: SARIF has `"disposition": null`, and JUnit says `none, before LVEF 1.0`. To tell a failed check from a limit of the runner, the exporter applies the rules of LVEF to the recorded counts with the thresholds of that gate.

## Checked by us

`tests/test_ci_formats.py` runs a record of each situation through both formats and compares the exit codes and the classes with these tables. `tests/test_interop.py` checks every published record in both formats against its schema. How each server shows the files was not checked by us.
