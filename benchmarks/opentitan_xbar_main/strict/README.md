# The sealed `xbar_main` suite, graded on every security and timing fault

The assertions are those of [the clean-room benchmark](../METHODOLOGY.md), byte for byte. Only the
grade is new: strict coverage of `cwe_1262`, `cwe_1280`, `cwe_1271` and `temporal`, a sample of the
operator faults, and `strict_ci_gate`. **PASS.**

**This is not a second blind result.** The suite was sealed for other settings, its first grade was
known, and these settings came later. They were fixed in [lemma.yaml](lemma.yaml) before this grade.
The split has a public seed and no salt, and all 120 faults of the first grade are in it again. The
blind result is the one in [the parent folder](../REPORT.md). It stays as it is: 50 of 53, with an
interval that starts at 84.6 %, which `strict_ci_gate` would not have passed.

| Split | Part | Raw | Effective | 95 % interval, effective |
| --- | --- | --- | --- | --- |
| Tuning | strict classes, every fault | 34 of 46, 73.9 % | 34 of 37, 91.9 % | not a sample |
| Tuning | operator, a sample | 52 of 55, 94.5 % | 52 of 52, 100 % | 93.1 % to 100 % |
| Held-out | strict classes, every fault | 33 of 45, 73.3 % | 33 of 36, 91.7 % | not a sample |
| Held-out | operator, a sample | 50 of 55, 90.9 % | 50 of 52, 96.2 % | 87.0 % to 98.9 % |

| Class | Made | Graded | Killed | Proven equivalent | Open |
| --- | --- | --- | --- | --- | --- |
| `cwe_1262_lock_bypass` | 0 | 0 | 0 | 0 | 0 |
| `cwe_1280_access_guard` | 57 | 35 | 33 | 2 | 0 |
| `cwe_1271_reset_leak` | 38 | 26 | 14 | 6 | 6 |
| `temporal` | 42 | 30 | 20 | 10 | 0 |

A crossbar has no lock, so lemma-gate finds nothing to change for `cwe_1262`. What was made and not
graded does not elaborate, changes nothing, or cannot reach the graded outputs.

What the numbers do not say:

- `cwe_1271` alone is at 14 of 20, and one of its six open faults is undecided. The gate has one threshold for each part of a split and none for
  each class.
- On the raw rate the strict classes are below 85 %. The basis is the effective rate, as in the
  first grade.
- The six outputs behind an asynchronous FIFO are not graded, and the run models one clock.
- "Every fault" means every one that lemma-gate makes. It is not a full test for a CWE entry.

Files: [the two pages for a manager](executive_triage.html), [REPORT.md](REPORT.md),
`attestation.json`, and `witnesses.json` with the waveforms. To repeat it, run `../fetch.py` and
then `lemma-gate check --config lemma.yaml --out out` here. It took two hours on a laptop with two
solvers at a time.
