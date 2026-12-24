# OpenTitan `tlul_adapter_sram`: a sealed lemma-agent run

**Verdict of the gate: PASS.** All assertions are proven, every cover is reached, and the
effective kill rate is above the 80 % threshold on both splits.

**The verdict changed because the rule changed, not because the suite got better.** v0.2.0 judged
the raw rate and gave FAIL. v0.3.0 judges the effective rate, which leaves out mutants that are
proven equivalent to the design. The new, blind part of the suite adds 18 proven assertions,
but it kills no mutant that the suite of v0.2.0 did not kill: 115 of 181, the same ones. Under the
old rule this suite would fail too.

Read [METHODOLOGY.md](METHODOLOGY.md) before you quote a number. Only the new part is blind, and
its author changed during the run.

## Target

| | |
| --- | --- |
| Module | `hw/ip/tlul/rtl/tlul_adapter_sram.sv` with its real submodules, no stub, no change |
| Upstream | lowRISC/opentitan `12cbb7711d0d955060abe0626bfe144428450a4c`, Apache-2.0 |
| Configuration | as in `sram_ctrl.sv`, but with `EnableReadback = 0` |
| Assumptions | two, about the memory (`env/sram_env.sv`); none about the TL-UL host |
| Files | downloaded and checked by `fetch.py` against `manifest.json` |

## Result

Both suites were graded on the same mutants. The baseline was graded after the seal.

| | Baseline (`baseline.sv`) | Sealed suite (`base_suite.sv` + `lemma_proposal.sv`) |
| --- | ---: | ---: |
| Assertions, all proven without a bound (abc pdr) and by BMC to depth 12 | 5 | 65 |
| Assertions that fail on the unmodified RTL | 0 | 0 |
| Covers and triggers reached | 9 / 9 | 94 / 94 |
| Tuning, raw kill rate | 17 / 109 (15.6 %) | 70 / 109 (64.2 %) |
| Tuning, effective kill rate | 17 / 76 (22.4 %) | **70 / 76 (92.1 %)** |
| Held-out, raw kill rate | 8 / 72 (11.1 %) | 45 / 72 (62.5 %) |
| Held-out, effective kill rate | 8 / 49 (16.3 %) | **45 / 49 (91.8 %)** |
| Gate verdict (threshold 80 % on the effective rate) | FAIL | PASS |

- Raw rate: killed / all mutants. Effective rate: killed / (all - proven equivalent).
- 449 mutants were generated and 260 drawn. 72 change nothing in this configuration and 7 do not
  elaborate; the other 181 were graded.
- The held-out split is new, but 45 of its 72 mutants were in the tuning set of v0.2.0, which the
  author of the base suite had worked with. On the 27 mutants that no author of assertions was
  shown, the rates are 14 / 27 (51.9 %) raw and 14 / 16 (87.5 %) effective.

| Other checks | |
| --- | --- |
| Replay in another process and directory | byte-identical, `attestation.json` SHA-256 `97aaf367475c65b324cb617fa8ffe82f686f51743909b6223e4315e5ca0721b4` |
| Port-only and portability checks | PASS, 0 findings. Static only: Jasper and Questa were **not** run |
| Plan of the blind part | 13 obligations. 4 of them have only a cover left, not an assertion: R1 to R4 |
| Assertions removed from the blind part | 11, in 4 rounds: 6 with a counterexample, 5 without a proof in time |

## Survivors

The gate compares each survivor with the design in a miter of all outputs. Only an unbounded
proof counts as equivalent.

| | Tuning | Held-out |
| --- | ---: | ---: |
| Survivors | 39 | 27 |
| `PROVEN_EQUIVALENT` | 33 | 23 |
| `SURVIVED_REAL` | 6 | 4 |
| `EQUIV_UNDECIDED` | 0 | 0 |

The 10 real survivors are the same as in v0.2.0:

- **4 are a real gap** (`tlul_sram_byte.sv:328`). They change when `rmw_intg_chk_en_i` is
  registered. The sealed suite does not state that the read-modify-write integrity alert is
  raised. The blind part planned it, but one version had no proof in time and another was false.
- **6 look harmless** (`tlul_adapter_sram.sv:513, 564, 570 twice, 576, 579`). They change
  `d_source` without `d_valid`, or `wdata_o`/`wmask_o` without a write. This was read from the
  code, not proven.

**The gap can be closed from the ports.** `gap_closure/rmw_alert.sv` holds one assertion, proven
without a bound, that kills all 4. It was written with knowledge of the RTL and of these mutants.
So it is not blind, it is not in the sealed suite, and no rate on this page counts it.

## No defect in OpenTitan is claimed

The report of v0.2.0 listed two "findings in the RTL". **That claim is withdrawn.** Both need
something that OpenTitan does not do.

| v0.2.0 | Needs | In OpenTitan |
| --- | --- | --- |
| A. A partial write is accepted without a grant | a host that replaces a refused request with another one in the next cycle | hosts keep the A channel stable, as the maintainers state in [#30902](https://github.com/lowRISC/opentitan/pull/30902). The difference to the TL-UL specification is known: [#30952](https://github.com/lowRISC/opentitan/issues/30952) |
| B. The error of the read in a partial write is not returned | `rerror_i[1]` | `sram_ctrl` drives it only with `EccCorrection = 1`. Every top uses 0 |

`reachability/check.py` checks A with the parameters of `sram_ctrl.sv`:

- If a refused request is held or withdrawn, a legal partial write is never accepted without a
  grant. Proven without a bound.
- Without that constraint there is a counterexample, so the constraint matters.
- `tlul_socket_m1`, the crossbar in front of `sram_ctrl`, keeps the constraint if its hosts do.
  Proven without a bound.

That each host keeps it is not proven here. The sealed suite leaves both cases open, and the
header of `base_suite.sv` says so.

## Repeat it

```sh
python3 benchmarks/opentitan_tlul_adapter_sram/replay.py
```

It downloads the pinned files, runs the full gate in a new directory and compares the result
with `attestation.json`. `--baseline` repeats the baseline. `reachability/check.py` and
`gap_closure/check.py` repeat the other proofs.

The sealed run was made on macOS. On x64 Linux, every verdict, count and mutant outcome is the
same, and the bytes differ in two ways. Yosys names its compiler in its version line. And where a
mutant breaks several assertions in the same cycle, the solver can show another one of them, so
`killed_by` differs for 23 of the 181 mutants. The cross-host digest leaves out these two and the
record of the container, and nothing else.

| | SHA-256 |
| --- | --- |
| Sealed suite, cross-host | `ba67180d4bbc9adf386bb747b9968ad185c647726605a8229c992967d74334ec` |
| Attestation on x64 Linux (`attestation_sha256`) | `62d66a010d8ad287b826e972f7bd03fc9a67425b82436e5e9dced72e36475e4f` |
| Baseline, cross-host | `bcd2cc4a442c3a0934cb137b82f22b15ad0f240a60797eecbd8bcbb2c02241e4` |

The CI of this repository repeats all four steps on x64 Linux, in the image that the action uses,
and fails if a result differs. The grade must also give
`attestation_x64_linux.json` again, byte for byte. That file is from lemma-gate 0.3.0. A newer
release writes its own version into an attestation, so `replay.py` sets that one line, and the hash
over the file, to the recorded version before it compares.

For a commercial tool, run `fetch.py`, set `LEMMA_RTL_ROOT` to this directory, and start from
`jasper_import.tcl` or `questa_formal_import.tcl`.

## Files

| File | Content |
| --- | --- |
| `base_suite.sv` | the suite of v0.2.0, with corrected comments |
| `lemma_proposal.sv` | the blind part, sealed |
| `bind_sva.sv` | both, with the environment, for other tools |
| `attestation.json`, `gate_report.md` | the sealed grade |
| `attestation_x64_linux.json` | the same grade, repeated by CI |
| `baseline_attestation.json` | the grade of the baseline |
| `verif_plan.json`, `evidence.json`, `transcript/` | plan, rejected properties, every prompt and answer of the recorded run |
| `reachability/`, `gap_closure/` | the two extra checks above, in no score |
| `revealed_salt.txt` | the salt of the held-out split, secret until the seal |
