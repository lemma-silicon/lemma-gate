# OpenTitan `rv_timer`: a clean-room lemma-agent run

**Verdict of the gate: PASS.** 88 assertions are proven without a bound, and every cover is reached.
On mutants that the model had not seen, the sealed suite killed 78 of 88, or 78 of the 80 that are
not proven equivalent to the design. The raw rates are above the threshold too, so the verdict does
not depend on how equivalent mutants are counted.

The model started with no assertion. It got the documents, the port list and the packages with the
types of the ports, and no other RTL. The rules were committed before its first prompt, in commit
[`356a3c7`](https://github.com/lemma-silicon/lemma-gate/commit/356a3c728616c01032af584e510f42764faf2bbd).
Read [METHODOLOGY.md](METHODOLOGY.md) before you quote a number.

## Target

| | |
| --- | --- |
| Module | `hw/ip/rv_timer/rtl/rv_timer.sv`, the top with its TL-UL port, all submodules real, no stub, no change |
| Upstream | lowRISC/opentitan `12cbb7711d0d955060abe0626bfe144428450a4c`, Apache-2.0 |
| Assumptions | none, except that reset is active in the first cycle |
| Model | `claude-opus-5-6`, effort `xhigh`, through `claude -p` without tools; no fallback |
| Files | downloaded and checked by `fetch.py` against `manifest.json` |

## From nothing to the sealed suite

| Round | Properties written | Assertions proven | Covers reached | Rejected by lemma-gate | Tuning, raw | Tuning, effective |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| 0 | 0 | 0 | 0 | - | 0 / 133 (0.0 %) | 0 / 118 (0.0 %) |
| 1 | 99 | 58 | 19 | 22 not proven in time | 102 / 133 (76.7 %) | 102 / 118 (86.4 %) |
| 2 | 107 | 82 | 19 | 6 false | 105 / 133 (78.9 %) | 105 / 118 (89.0 %) |
| 3 | 107 | 88 | 19 | none | 118 / 133 (88.7 %) | 118 / 118 (100.0 %) |

- Raw rate: killed / all mutants. Effective rate: killed / (all - proven equivalent).
- lemma-gate removes each rejected property before it grades the rest of the round.
- In all rounds together, 28 drafts were rejected: 22 not proven in time, 6 false.

## The sealed grade

The suite was graded once on the held-out mutants, after the last round. Nobody edited it, before
or after.

| | Tuning | Held-out |
| --- | ---: | ---: |
| Mutants | 133 | 88 |
| Killed | 118 | 78 |
| `PROVEN_EQUIVALENT` | 15 | 8 |
| `SURVIVED_REAL` | 0 | 1 |
| `EQUIV_UNDECIDED` | 0 | 1 |
| Raw kill rate | 118 / 133 (88.7 %) | 78 / 88 (88.6 %) |
| Effective kill rate | **118 / 118 (100.0 %)** | **78 / 80 (97.5 %)** |

The registered threshold is 85 % on the effective rate, in both sets.

| Other checks | |
| --- | --- |
| Assertions | 88, unbounded proof PASS, BMC to depth 12 PASS |
| Covers and triggers | 102 / 102 reached |
| Port-only and portability checks | PASS and PASS. Static only: Jasper and Questa were **not** run |
| Plan | 54 obligations, 0 without a property in the sealed suite |
| Replay in another process and directory | byte-identical |
| Mutants not counted | 45 did not elaborate, 16 gave the netlist of the design |

## Survivors

25 mutants were not killed: 15 of the tuning set and 10 of the held-out set.

- **23 are proven equivalent.** An unbounded proof shows that no output ever differs. Most of them
  change a constant or a guard of the register block that nothing uses.
- **1 is a gap in the suite** (`1de4c0480101`, `rv_timer_reg_top.sv:87`). After a bus integrity
  fault, the mutant raises the fatal alert one cycle late. The suite asks for the alert within three
  cycles. The documents say that there is an alert, but not in which cycle.
- **1 is undecided** (`5eb157141daf`, `rv_timer_reg_top.sv:185`). The mutant connects two drivers to
  one net, so the solvers reject it. It is counted as not killed.

This was read from the RTL after the seal. The suite was not changed for it.

No defect in OpenTitan is claimed.

## Repeat it

```sh
python3 benchmarks/opentitan_rv_timer/replay.py
```

It downloads the pinned files, runs the full gate in a new directory and compares the result with
`attestation.json`. It needs no model. Two solvers run at once: with more of them than real cores,
the check of a few equivalent mutants can reach its time limit, and the replay then reports a
difference. The CI of this repository does the same on x64 Linux, in the image that the action uses,
and fails if a verdict, a count or the outcome of one mutant differs.

| | SHA-256 |
| --- | --- |
| Sealed attestation, macOS (`attestation_sha256`) | `a743e2aa1d4770a9b6e0340c90d077fde8adbc5979d64db3664b35777615dfad` |
| Cross-host, the same on both platforms | `23bbb2cd1d926a69a532968ed2e970a74fdd60b2f09dd24be9f741acbc14f072` |
| Attestation on x64 Linux (`attestation_sha256`) | `cdb8a911a5b8535ed117a976dc0082cd5f70e8033c320696bc66697d08903148` |
| Sealed suite `lemma_proposal.sv` | `779672d6adfc1b87b66d890d0c89cb73d0b757ef3d8f750e01a65e456cbaf483` |
| `PREREGISTRATION.json` | `4df111d6083419c1a3d6c71c0148f7b755956651976e338a8b4f2215347b4ae3` |

`tests/test_clean_room.py` checks the published record: that the run is the registered one, that
one model wrote each answer, that each signal in a trace is a port or inside the model's own
checker, and that the sealed suite is an answer of the model without the rejected properties.

For a commercial tool, run `fetch.py`, set `LEMMA_RTL_ROOT` to this directory, and start from
`jasper_import.tcl` or `questa_formal_import.tcl`. Neither was run on a commercial license.

## Files

| File | Content |
| --- | --- |
| `PREREGISTRATION.json` | the rules and the hashes, committed before round 1 |
| `lemma_proposal.sv` | the sealed suite |
| `attestation.json`, `gate_report.md` | the sealed grade |
| `attestation_x64_linux.json` | the same grade, repeated by CI |
| `evidence.json` | each round, each rejected property, each answer with its model and hashes |
| `verif_plan.json` | the plan that the model wrote first |
| `transcript/` | every prompt (`prompts.tar.gz`) and every answer |
| `revealed_salt.txt` | the salt of the split, secret until the grade was sealed |
| `jasper_import.tcl`, `questa_formal_import.tcl`, `bind_sva.sv` | for other tools |
