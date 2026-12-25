# The sealed `rv_timer` suite, graded on every security and timing fault

The assertions are those of [the clean-room benchmark](../METHODOLOGY.md), byte for byte. Only the
grade is new: strict coverage of `cwe_1262`, `cwe_1280`, `cwe_1271` and `temporal`, and
`strict_ci_gate`. **PASS.**

**This is not a second blind result.** The suite was sealed for other settings, its first grade was
known, and these settings came later. They were fixed in [lemma.yaml](lemma.yaml) before this grade.
The split has a public seed and no salt, and 220 of the 221 faults of the first grade are in it
again. The blind result is the one in [the parent folder](../REPORT.md).

| Split | Raw | Effective | Open |
| --- | --- | --- | --- |
| Tuning | 139 of 162, 85.8 % | 139 of 144, 96.5 % | 5 |
| Held-out | 140 of 160, 87.5 % | 140 of 142, 98.6 % | 2 |

| Class | Made | Graded | Killed | Proven equivalent | Open |
| --- | --- | --- | --- | --- | --- |
| `cwe_1262_lock_bypass` | 105 | 94 | 86 | 6 | 2 |
| `cwe_1280_access_guard` | 140 | 120 | 106 | 13 | 1 |
| `cwe_1271_reset_leak` | 4 | 4 | 2 | 2 | 0 |
| `temporal` | 11 | 11 | 7 | 1 | 3 |

What was made and not graded does not elaborate, changes nothing, or gives the circuit of another
fault. The config allows a sample of the operator faults, but the block is small: all 137 were
examined, so nothing was sampled here. The crossbar shows [the sampled case](../../opentitan_xbar_main/strict).

What the numbers do not say:

- Seven faults are open. Five of them are security and timing faults that the first grade did not
  plant. The other two were open there as well: `1de4c0480101`, and `5eb157141daf`, which was
  undecided then and has a waveform now.
- On three of the seven, the solver stopped before it had checked every assertion. They count as
  gaps, and [REPORT.md](REPORT.md) names them.
- `temporal` alone is at 7 of 10. The gate has one threshold for each split and none for each class.
- "Every fault" means every one that lemma-gate makes. It is not a full test for a CWE entry.

Files: [the two pages for a manager](executive_triage.html), [REPORT.md](REPORT.md),
`attestation.json`, and `witnesses.json` with the waveforms. To repeat it, run `../fetch.py` and
then `lemma-gate check --config lemma.yaml --out out` here. It took 47 minutes on a laptop with
two solvers at a time.
