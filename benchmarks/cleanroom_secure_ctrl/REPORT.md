# `secure_reg_alert_ctrl`: a blind run on RTL that is in no training data

**Verdict of the gate: PASS.** 91 assertions are proven without a bound, and every cover is reached.
On mutants that the model had not seen, the sealed suite killed 75 of 77. The other 2 are
proven equivalent to the design. The raw rates are above the threshold too. The same suite, unchanged,
then found all three designs with a planted bug.

The RTL was written for this benchmark on the day of the run, so it cannot be in the training data of
the model. The model started with no assertion and got a specification and the port list. The design,
the bugs and the rules were committed before its first prompt, in commit
[`c6c3412`](https://github.com/lemma-silicon/lemma-gate/commit/c6c3412c8b407d46cc3aadafbb7a33edbf2e4b70).

**This is a favourable case.** The specification is short, complete and exact to the cycle, and the
same model wrote it in another session. Read [METHODOLOGY.md](METHODOLOGY.md) before you quote a
number.

## Target

| | |
| --- | --- |
| Module | [`rtl/secure_reg_alert_ctrl.sv`](rtl/secure_reg_alert_ctrl.sv), 285 lines: a valid/ready register bus, a write-once lock, a range monitor and two alerts |
| Shown to the model | [`spec/SPEC.md`](spec/SPEC.md) and the port list, [`spec/ports.svh`](spec/ports.svh) |
| Assumptions | none, except that reset is active in the first cycle |
| Model | `claude-opus-5-6`, effort `xhigh`, through `claude -p` without tools; no fallback |

## From nothing to the sealed suite

| Step | Assertions proven | Rejected by lemma-gate | Kill rate, raw | Kill rate, effective |
| --- | ---: | --- | ---: | ---: |
| Round 0 | 0 | - | 0 / 117 (0.0 %) | 0 / 114 (0.0 %) |
| Round 1 | 91 | none | 114 / 117 (97.4 %) | 114 / 114 (100.0 %) |
| **Sealed suite, held-out** | 91 | - | 75 / 77 (97.4 %) | **75 / 75 (100.0 %)** |

- Raw rate: killed / all mutants. Effective rate: killed / (all - proven equivalent).
- The rounds use the tuning mutants, the last row the held-out ones.
- lemma-gate rejected no draft in this run. After round 1 no mutant was left that an assertion could
  still kill, so there was no second round.

## The sealed grade

The suite was graded once on the held-out mutants. Nobody edited it, before or after.

| | Tuning | Held-out |
| --- | ---: | ---: |
| Mutants | 117 | 77 |
| Killed | 114 | 75 |
| `PROVEN_EQUIVALENT` | 3 | 2 |
| `SURVIVED_REAL` | 0 | 0 |
| `EQUIV_UNDECIDED` | 0 | 0 |
| Raw kill rate | 114 / 117 (97.4 %) | 75 / 77 (97.4 %) |
| Effective kill rate | **114 / 114 (100.0 %)** | **75 / 75 (100.0 %)** |

The registered threshold is 85 % on the effective rate, in both sets.

| Fault class | Tuning: killed | proven equivalent | real | undecided | Held-out: killed | proven equivalent | real | undecided |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Operator | 42 / 43 | 1 | 0 | 0 | 28 / 30 | 2 | 0 | 0 |
| Temporal | 12 / 12 | 0 | 0 | 0 | 7 / 7 | 0 | 0 | 0 |
| CWE-1262, lock bypass | 15 / 15 | 0 | 0 | 0 | 10 / 10 | 0 | 0 | 0 |
| CWE-1280, access guard | 26 / 26 | 0 | 0 | 0 | 17 / 17 | 0 | 0 | 0 |
| CWE-1271, reset | 19 / 21 | 2 | 0 | 0 | 13 / 13 | 0 | 0 | 0 |
| **All** | 114 / 117 | 3 | 0 | 0 | 75 / 77 | 2 | 0 | 0 |

The 5 equivalent mutants change the reset value of the copy of the last request, which is only
compared after it was written (2), default values of the read multiplexer that every accepted read
overwrites or discards (2), and a guard that a later one repeats (1). An unbounded proof shows for
each that no output ever differs.

| Other checks | |
| --- | --- |
| Assertions | 91, unbounded proof PASS, BMC to depth 16 PASS |
| Covers and triggers | 123 / 123 reached |
| Port-only and portability checks | PASS and PASS. Static only: Jasper and Questa were **not** run |
| Plan | 53 obligations |
| Replay in another process and directory | byte-identical |
| Mutants not counted | 18 did not elaborate, 0 gave the netlist of the design |

## The bug hunt

The sealed suite ran on three designs with one planted bug each. They were committed before the run,
and the model was never told about them.

| Defective design | What is wrong | Found | First failing assertion | Cycle | Failing assertions |
| --- | --- | --- | --- | ---: | ---: |
| `bug_01_late_alert` | The fatal alert comes one cycle late | yes | `a_fatal_parity` | 2 | 30 |
| `bug_02_lock_bypass` | A locked register can still be written | yes | `a_rd_thresh_hi` | 4 | 18 |
| `bug_03_silent_error_drop` | The error of a refused access is lost | yes | `a_err_locked_ctrl` | 3 | 11 |

The cycle is that of the shortest counterexample, and cycle 0 is the reset. Several assertions can
fail in the same cycle; the table shows the first by name. [`report.html`](https://lemmasilicon.dev/demos/cleanroom-secure-ctrl-report.html)
shows each counterexample as a waveform, with the correct design beside the defective one.

## Repeat it

```sh
python3 benchmarks/cleanroom_secure_ctrl/replay.py            # the sealed grade
python3 benchmarks/cleanroom_secure_ctrl/bug_hunt.py --check  # the bug hunt
```

Neither needs a model. The CI of this repository does both on x64 Linux, in the image that the action
uses, and fails if a byte of the recorded x64 attestation differs.

| | SHA-256 |
| --- | --- |
| Sealed attestation, macOS (`attestation_sha256`) | `8455d15e08f21eb3b7ce829766c08fba7d3d5440a904e15a19408dcd942d3a7c` |
| Cross-host, the same on both platforms | `c2d17ec98cebeffa0a08b14e5ddd1af944e6e4d971f908875d795f7dd1718caa` |
| Attestation on x64 Linux (`attestation_sha256`) | `7f0ac165a186ac2039eeee8ad6d9b1689ab40aff76de58bbc2b5b4c7a9dba039` |
| Sealed suite `lemma_proposal.sv` | `15cce3f445bc492621cf4d826da66d870b76c3f2e93c7f7ed1508083409377ec` |
| `PREREGISTRATION.json` | `b116eb2d37f6062cf3cd5155f39ccd0856dbfa3e68e9bedeea3a1d987b535d2d` |

`tests/test_cleanroom_secure_ctrl.py` checks the published record: that the run is the registered
one, that one model wrote each answer, that no prompt holds a line or an internal name of the RTL,
and that the sealed suite is an answer of the model.

## Files

| File | Content |
| --- | --- |
| `PREREGISTRATION.json` | the rules and the hashes, committed before round 1 |
| `lemma_proposal.sv` | the sealed suite |
| `attestation.json`, `gate_report.md` | the sealed grade |
| `attestation_x64_linux.json` | the same grade, repeated by CI |
| `evidence.json`, `verif_plan.json` | the round, each answer with its model and hashes, and the plan |
| `bugs/`, `bug_hunt.json` | the defective designs, and what the suite says about them |
| `report.html` | the interactive report, one file without external resources |
| `transcript/` | every prompt (`prompts.tar.gz`) and every answer |
| `revealed_salt.txt` | the salt of the split, secret until the grade was sealed |
| `jasper_import.tcl`, `questa_formal_import.tcl`, `bind_sva.sv` | for other tools |
