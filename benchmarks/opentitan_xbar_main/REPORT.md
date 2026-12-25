# OpenTitan Earlgrey `xbar_main`: a clean-room lemma-agent run on a multi-module design

**Verdict of the gate: PASS.** 68 assertions are proven without a bound, and 92 of
92 covers and triggers are reached. On mutants that the model had not seen, the sealed suite killed
50 of 60, or 50 of the 53 that are not proven equivalent to the design.

Two limits of this verdict belong beside it:

- **The raw held-out rate is 83.3 %, below 85 %.** The registration names the effective rate as the
  basis, as in every run since v0.3.0, so the verdict is PASS. On the raw rate it would be FAIL.
- **The sample is small.** The 95 % interval of the effective held-out rate starts at 84.6 %, just
  below the threshold. The measured rate passes; the run does not prove that the rate over all
  mutants would.

The model started with no assertion. It got the documents, the port list and the packages with the
types of the ports, and no other RTL. The rules were committed before its first prompt, in commit
[`ce7e94e`](https://github.com/lemma-silicon/lemma-gate/commit/ce7e94edd1ca810be7a423d0ceb0ae38f6bbb8d9).
Read [METHODOLOGY.md](METHODOLOGY.md) before you quote a number.

## Target

| | |
| --- | --- |
| Module | `xbar_main`, the main crossbar of OpenTitan Earlgrey, with every module below it. No stub, no change |
| Upstream | lowRISC/opentitan `e73a27bade715c15bfb8e867dfc06d23c85257b4`, Apache-2.0 |
| Assumption | one: the four resets of the crossbar are equal in every cycle |
| Model | `claude-opus-5-6`, effort `xhigh`, through `claude -p` without tools; no fallback |
| Files | 42, downloaded and checked by `fetch.py` against `manifest.json` |

## Size of the design, and what was sampled

| | |
| --- | --- |
| Modules, instances | 17 modules, 1,433 instances |
| Yosys cells after elaboration | 3,245 word-level cells. One of them can be a 32-bit adder, so this is not a gate count |
| Wires | 15,061 |
| State | 4,553 flip-flop bits, 1,026 memory bits |
| Cone of influence of 29 target outputs | 0.4 % fewer cells, 1,281 of 1,285 mutants left |
| Stratified sample | 120 of 1,281 mutants, half for tuning and half held out |

The cone removes almost nothing here, because the targets are 29 of the 35 outputs. It is counted
before the optimization of Yosys, where the design has 6,078 cells. What made this size
possible was to give each job only the logic that it needs, and to settle most comparisons with one
induction step.

## From nothing to the sealed suite

| Round | Properties written | Assertions proven | Covers reached | Rejected by lemma-gate | Tuning, raw | Tuning, effective |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| 0 | 0 | 0 | 0 | - | 0 / 60 (0.0 %) | 0 / 57 (0.0 %) |
| 1 | 185 | 0 | 0 | no verdict: the bounded check of all 156 assertions did not end in time | not graded | not graded |
| 2 | 91 | 64 | 23 | 4 false | 56 / 60 (93.3 %) | 56 / 57 (98.2 %) |
| 3 | 93 | 68 | 24 | 1 not proven in time | 57 / 60 (95.0 %) | 57 / 57 (100.0 %) |

- Raw rate: killed / all mutants. Effective rate: killed / (all - proven equivalent).
- lemma-gate removes each rejected property before it grades the rest of the round.
- In rounds 2 and 3 together, 5 drafts were rejected: 1 not proven in time, 4 false. The 156 assertions of round 1 got no
  verdict, so nothing is known about how many of them were right.

## The sealed grade

The suite was graded once on the held-out mutants, after the last round. Nobody edited it, before
or after.

| | Tuning | Held-out |
| --- | ---: | ---: |
| Mutants | 60 | 60 |
| Killed | 57 | 50 |
| `PROVEN_EQUIVALENT` | 3 | 7 |
| `SURVIVED_REAL` | 0 | 3 |
| `EQUIV_UNDECIDED` | 0 | 0 |
| Raw kill rate | 57 / 60 (95.0 %) | 50 / 60 (83.3 %) |
| 95 % Wilson interval | 86.3 % to 98.3 % | 72.0 % to 90.7 % |
| Effective kill rate | **57 / 57 (100.0 %)** | **50 / 53 (94.3 %)** |
| 95 % Wilson interval | 93.7 % to 100.0 % | 84.6 % to 98.1 % |

The registered threshold is 85 % on the effective rate, in both sets. The measured rate is compared
with it, not the interval.

| Fault class | Tuning, killed | Equivalent | Held-out, killed | Equivalent |
| --- | ---: | ---: | ---: | ---: |
| Operator | 51 / 51 | 0 | 43 / 50 | 5 |
| Temporal | 2 / 3 | 1 | 2 / 4 | 2 |
| CWE-1262, lock bypass | 0 / 0 | 0 | 0 / 0 | 0 |
| CWE-1280, access guard | 2 / 3 | 1 | 4 / 4 | 0 |
| CWE-1271, reset | 2 / 3 | 1 | 1 / 2 | 0 |

| Other checks | |
| --- | --- |
| Assertions | 68, unbounded proof PASS, BMC to depth 10 PASS |
| Covers and triggers | 92 / 92 reached |
| Port-only and portability checks | PASS and PASS. Static only: Jasper and Questa were **not** run |
| Plan | 52 obligations, 21 without a property of their own in the sealed suite, see below |
| Replay in another process and directory | identical, except for the measured telemetry |
| Mutants not counted | 39 did not elaborate, 46 gave the netlist of the design |

## Memory and time of the sealed grade

| | |
| --- | --- |
| Peak memory of one tool process | 902 MB |
| Solver time | p50 7.38 s, p95 149.58 s, longest 602 s, over 154 jobs |
| Throughput | 4.7 mutants per minute with 2 workers |
| Sealed grade | 56 minutes |
| Whole run, with the model | 227 minutes |

Measured on a laptop with 8 GB of memory. These numbers are in the attestation under `telemetry`,
and in no digest, because they are never the same twice.

## What the suite does not check

The model planned 52 obligations before round 1. After the timeout it made its checker much smaller,
and 21 of them have no property of their own any more. It merged some into others, for example 31
address checks into 4. In its second answer it lists where the
payload is not checked at all:

- in transactions of the debug host `sba` after its first one, and if other hosts are active too,
- in `sba` requests to the devices behind an asynchronous FIFO.

The check of the first `sba` response (`a_rsp_payload_first_sba`) was then removed for lack of a proof.
So a high kill rate on this sample does not mean that every documented rule is checked.

## Survivors

13 mutants were not killed: 3 of the tuning set and 10 of the held-out set.

- **10 are proven equivalent**: no target output ever differs. They change, for example, an output
  that nothing reads (`depth_o`, `rdepth_o`, `full_o`), or a spare input that carries nothing.
- **3 are gaps in the suite**, all in the held-out set. In the witness of each, a response shows other
  payload while its `d_valid` is low.
  - `0ac2df4aba7f` and `ea97e2c92231` (`prim_fifo_async.sv:210` and `:211`): an empty asynchronous
    FIFO shows old data, or all ones, in place of zeros.
  - `1cd75d8a3bfb` (`tlul_socket_1n.sv:118`): the register that remembers which device was asked is not
    reset. Until the first request, a host sees the idle response lines of another device.

TL-UL gives these fields no meaning while `d_valid` is low, and no document says that they are zero.
So the suite does not check it, and a host that keeps to the protocol would not notice. The gate
compares ports strictly and counts all three as missed.

This was read from the RTL after the seal. The suite was not changed for it.

No defect in OpenTitan is claimed.

## Repeat it

```sh
python3 benchmarks/opentitan_xbar_main/replay.py
```

It downloads the pinned files, runs the full gate in a new directory and compares the result with
`attestation.json`. It needs no model. The CI of this repository does the same on x64 Linux, in the
image that the action uses, and fails if a verdict, a count or the outcome of one mutant differs.

Some checks of the recorded run came close to their time limit, and the CI machine is slower than the
laptop. So CI gives each solver job three times its limit, with `--time-scale 3`. That can turn "no
result in time" into a result, and never one result into another.

| | SHA-256 |
| --- | --- |
| Sealed attestation, macOS (`attestation_sha256`) | `cf0050fd0657078612b909b29a89517f90a0c6d1f7419a7869897030c89b5292` |
| Cross-host, the same on both platforms | `c9d762933e3dc7e3d11e0e60fc0a47866a558531cd209b098b4f5f415207b140` |
| Attestation on x64 Linux (`attestation_sha256`) | `b2463479e0c3e59bfbfe050563ff3135a06becf86abbaf71663e6e7b6795aec4` |
| Sealed suite `lemma_proposal.sv` | `c408d535bd30dbfb5aa3a57db07d0963426302258fdc42d27ed2cc413d116281` |
| `PREREGISTRATION.json` | `93ec737e13c95f2092f3216fd7455ec9df1b5bd290d50a2338b47b4c620b89af` |

`tests/test_xbar_main.py` checks the published record: that the run is the registered one, that one
model wrote each answer, that each signal in a trace is a port or inside the model's own checker,
and that the sealed suite is an answer of the model without the rejected properties.

## Files

| File | Content |
| --- | --- |
| `PREREGISTRATION.json` | the rules and the hashes, committed before round 1 |
| `xbar_main_env.sv` | the one assumption |
| `lemma_proposal.sv` | the sealed suite |
| `attestation.json`, `gate_report.md`, `report.html` | the sealed grade, as data, text and waveforms |
| `attestation_x64_linux.json` | the same grade, repeated by CI |
| `evidence.json` | each round, each rejected property, each answer with its model and hashes |
| `verif_plan.json` | the plan that the model wrote first |
| `transcript/` | every prompt (`prompts.tar.gz`) and every answer |
| `revealed_salt.txt` | the salt of the split, secret until the grade was sealed |
| `dist/` | SARIF, JUnit, UCIS, and the kit for VCS, Xcelium, Questa Formal and JasperGold. **None of these four tools was run** |
