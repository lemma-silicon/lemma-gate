# OpenTitan `tlul_adapter_sram`: a sealed lemma-agent run

**Verdict of the gate: FAIL.** The suite is sound and not vacuous, but both mutation scores
are below the 80 % threshold that was set before the run. 56 of the 66 survivors were later
proven impossible to kill. That explains most of the shortfall and does not change the verdict.

Read [METHODOLOGY.md](METHODOLOGY.md) before you quote a number. The author, Claude Opus 5.6,
had seen some internal signal values in a discarded run, so this is not a clean blind result.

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

| | Baseline (`baseline.sv`) | Sealed suite (`lemma_proposal.sv`) |
| --- | ---: | ---: |
| Assertions, all proven without a bound (abc pdr) and by BMC to depth 12 | 5 | 47 |
| Assertions that fail on the unmodified RTL | 0 | 0 |
| Covers and triggers reached | 9 / 9 | 61 / 61 |
| Tuning mutants killed | 21 / 109 (19.3 %) | 74 / 109 (67.9 %) |
| **Held-out mutants killed** | **4 / 72 (5.6 %)** | **41 / 72 (56.9 %)** |
| Gate verdict (threshold 80 %) | FAIL | FAIL |

449 mutants were generated and 260 drawn. 72 change nothing in this configuration and 7 do not
elaborate; the other 181 were graded.

| Other checks | |
| --- | --- |
| Replay in another directory | byte-identical, `attestation.json` SHA-256 `cdcffbd7f65c8907bb42cae6a0c223e64afbff44ba639cd580d77a26f74de20c` |
| Port-only and portability checks | PASS, 0 findings. Static only: Jasper and Questa were **not** run |
| Plan obligations with a property | 20 of 21 (ERR7 is open, see finding B; ERR6 is only half proven, see METHODOLOGY.md) |
| Properties rejected by the gate during the loop | 40, in 4 rounds, all with a counterexample |
| Wall time of the agent run | 76 min, with other heavy work on the same 8-core machine |

## Survivors

`lemma-gate equiv` compared each survivor with the design, after the seal
([equivalence.json](equivalence.json)).

| | Tuning | Held-out |
| --- | ---: | ---: |
| Survivors | 35 | 31 |
| Proven equivalent at the outputs | 28 | 28 |
| Not equivalent | 7 | 3 |
| Killed, of the mutants that are not proven equivalent | 74 / 81 (91.4 %) | 41 / 44 (93.2 %) |

The last row was computed after the seal. It is not the score that the gate judged.

The 10 that are not equivalent:

- **4 are a real gap** (`tlul_sram_byte.sv:328`). They change when `rmw_intg_chk_en_i` is
  registered. No assertion states that the read-modify-write integrity alert is raised.
- **6 look harmless** (`tlul_adapter_sram.sv:513, 564, 570 twice, 576, 579`). They change
  `d_source` without `d_valid`, or `wdata_o`/`wmask_o` without a write. This was read from the
  code, not proven.

## Findings in the RTL

Both fail on the unmodified RTL. `findings/check.py` shows this with small rules that do not
depend on the sealed suite. Nothing was reported upstream.

**A. A partial write that is accepted without a grant overwrites bytes that it does not
select.** Scenario c in the header comment of the adapter says that a request accepted while
`gnt_i` is low gets the registered error. For a legal partial write that does not happen:

1. A wrong request is refused while `gnt_i` is low, and the error is registered.
2. In the next cycle the host presents a legal partial write instead. It is accepted, still
   without a grant, so the old word is never read.
3. `StWaitRd` in `tlul_sram_byte.sv` waits for a response and does not look at `d_error`. It
   takes the error response as the old word.
4. The word is written with `0xFF` in the bytes that were not selected and with valid
   integrity bits. The host gets a response without error.

Reads and full writes in the same situation do get the error (`g_a_other_without_grant`).

**B. An uncorrectable error of the read inside a partial write is lost.** The same state
ignores the error of a real read. The word is written with `0xFF` and valid integrity, and the
response has no error. The adapter documentation has no rule for this. `sram_ctrl.sv` says that
uncorrectable errors "are passed through to the requester", and plain reads do report them.

Neither was shown in a complete system. `sram_ctrl` holds the grant low while it initialises
the memory or waits for a scrambling key, so A also needs a bus that replaces a refused request
in that time. B needs the ECC correction option, which also logs the error on a separate output.
Both were checked with readback off.

## Repeat it

```sh
python3 benchmarks/opentitan_tlul_adapter_sram/replay.py
```

It downloads the pinned files, runs the full gate in a new directory and compares the result
with `attestation.json`. `--baseline` repeats the baseline, `--survivors` repeats
`equivalence.json`, and `findings/check.py` repeats the findings.

The sealed run was made on macOS. On x64 Linux, every verdict, count and mutant outcome is the
same, and the bytes differ in two ways. Yosys names its compiler in its version line. And where a
mutant breaks several assertions in the same cycle, the solver can show another one of them, so
`killed_by` differs for 16 of the 181 mutants. The cross-host digest leaves out these two and the record
of the container, and nothing else.

| | SHA-256 |
| --- | --- |
| Sealed suite, cross-host | `a7485b6d10af1312671cb8e15f91f6dfb0ab3f87de260d7098e475b2fb7d357e` |
| Attestation on x64 Linux (`attestation_sha256`) | `1ecd4a47ff5dcf169829c62f8e6f88c0e36c069afa9cbd255f6e5f249bfb6f23` |
| Baseline, cross-host | `8266a0c92343e51192171386671316987fe12231a9c51c4fb692de53c60c685e` |

The CI of this repository repeats all four steps on x64 Linux, in the image that the action uses,
and fails if a result differs. The grade must also give
`attestation_x64_linux.json` again, byte for byte.

For a commercial tool, run `fetch.py`, set `LEMMA_RTL_ROOT` to this directory, and start from
`jasper_import.tcl` or `questa_formal_import.tcl`.

## Files

| File | Content |
| --- | --- |
| `lemma_proposal.sv`, `bind_sva.sv` | the sealed suite; the same with the environment, for other tools |
| `attestation.json`, `gate_report.md` | the sealed grade |
| `attestation_x64_linux.json` | the same grade, repeated by CI |
| `baseline_attestation.json` | the grade of the baseline |
| `verif_plan.json`, `evidence.json`, `transcript/` | plan, rejected properties, every prompt and answer |
| `revealed_salt.txt` | the salt of the held-out split, secret until the seal |
