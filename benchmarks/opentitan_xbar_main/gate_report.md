# lemma-gate report: `xbar_main`

**Verdict: PASS**

- Attestation SHA-256: `cf0050fd0657078612b909b29a89517f90a0c6d1f7419a7869897030c89b5292`
- Cross-host SHA-256: `c9d762933e3dc7e3d11e0e60fc0a47866a558531cd209b098b4f5f415207b140`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 5 message(s), waived: ALWCOMBORDER, PINCONNECTEMPTY, UNUSEDPARAM, UNUSEDSIGNAL, WIDTHEXPAND |
| SVA portability | PASS | 0 finding(s) |
| Port-only SVA | PASS | 0 problem(s) |
| Golden soundness | PASS | 68 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 92/92 covers and triggers reached |
| Tuning kill rate | PASS | raw 57/60 = 95.00%; effective 57/57 = 100.00% (threshold 85.00% on effective) |
| Held-out kill rate | PASS | raw 50/60 = 83.33%; effective 50/53 = 94.34% (threshold 85.00% on effective) |

## Design scale and telemetry

| What | Value |
| --- | --- |
| Modules / instances | 17 / 1433 |
| Yosys cells (word-level, not gates) | 3245 |
| Flip-flop bits / memory bits | 4553 / 1026 |
| Port bits | 6137 |
| Cone of influence | 6054 of 6078 cells (-0.4%), 1281 of 1285 mutants (-0.3%) |
| Stratified sample | 120 graded, 207 examined, 1281 in the population |
| Tuning raw kill rate, 95 % interval | 95.00% [86.30%, 98.28%] |
| Tuning effective kill rate, 95 % interval | 100.00% [93.69%, 100.00%] |
| Held-out raw kill rate, 95 % interval | 83.33% [71.97%, 90.69%] |
| Held-out effective kill rate, 95 % interval | 94.34% [84.63%, 98.06%] |
| Peak memory of one tool process | 901.8 MB |
| Solver job p50 / p95 / max | 7.38 / 149.58 / 602.0 s |
| Mutants graded per minute | 4.7 |
| Wall time | 3353.9 s with 2 worker(s) |

## Findings

- Verilator warning WIDTHEXPAND opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:13: Operator VAR 'ReqDepth' expects 32 bits on the Initial value, but Initial value's CONST '4'h0' generates 4 bits.
- Verilator warning WIDTHEXPAND opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:14: Operator VAR 'RspDepth' expects 32 bits on the Initial value, but Initial value's CONST '4'h0' generates 4 bits.
- Verilator warning WIDTHEXPAND opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:13: Operator VAR 'ReqDepth' expects 32 bits on the Initial value, but Initial value's CONST '4'h1' generates 4 bits.
- Verilator warning WIDTHEXPAND opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:14: Operator VAR 'RspDepth' expects 32 bits on the Initial value, but Initial value's CONST '4'h1' generates 4 bits.
- Verilator warning ALWCOMBORDER opentitan/hw/ip/prim/rtl/prim_leading_one_ppc.sv:25: always_comb reads 'ppc_out' before assigning it later in the same block; behavior may imply latch/state-like behavior and is not purely combinational

## Mutants that were not killed

| Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 60 | 57 | 3 | 0 | 0 | 95.00% | 100.00% |
| held-out | 60 | 50 | 7 | 3 | 0 | 83.33% | 94.34% |

### By fault class

| Fault class | Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 51 | 51 | 0 | 0 | 0 | 100.00% | 100.00% |
| operator | held-out | 50 | 43 | 5 | 2 | 0 | 86.00% | 95.56% |
| temporal | tuning | 3 | 2 | 1 | 0 | 0 | 66.67% | 100.00% |
| temporal | held-out | 4 | 2 | 2 | 0 | 0 | 50.00% | 100.00% |
| cwe_1280_access_guard | tuning | 3 | 2 | 1 | 0 | 0 | 66.67% | 100.00% |
| cwe_1280_access_guard | held-out | 4 | 4 | 0 | 0 | 0 | 100.00% | 100.00% |
| cwe_1271_reset_leak | tuning | 3 | 2 | 1 | 0 | 0 | 66.67% | 100.00% |
| cwe_1271_reset_leak | held-out | 2 | 1 | 0 | 1 | 0 | 50.00% | 50.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class |
| --- | --- | --- | --- | --- | --- | --- |
| tuning | `c759dbb7a211` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:37:27 | late | `full_o` | `full_o is one cycle late` | PROVEN_EQUIVALENT |
| tuning | `f1f44169dc0a` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:111:22 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `ada6b24c0756` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:42:26 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `5d9cabaf9d45` | opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:95:31 | guard | `!ready_i` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `6677fb21fc9b` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:30:29 | late | `rdepth_o` | `rdepth_o is one cycle late` | PROVEN_EQUIVALENT |
| held-out | `5b2a40b76517` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:202:28 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |
| held-out | `0ac2df4aba7f` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:210:33 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| held-out | `ea97e2c92231` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:211:49 | constant | `'0` | `'1` | SURVIVED_REAL |
| held-out | `bcd443946a1d` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:38:27 | late | `depth_o` | `depth_o is one cycle late` | PROVEN_EQUIVALENT |
| held-out | `6934dc09e316` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:55:21 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |
| held-out | `1cd75d8a3bfb` | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:118:7 | not_reset | `dev_select_outstanding <= '0` | `dev_select_outstanding is not reset` | SURVIVED_REAL |
| held-out | `81f4936f7e18` | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:139:34 | constant | `1` | `2` | PROVEN_EQUIVALENT |
| held-out | `f21140596e65` | opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv:157:19 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT |

Split by seed and a secret salt (seed 20261224). 1285 mutants generated, 207 drawn, 39 did not elaborate and 46 gave the netlist of the design; these are not counted. 2 gave the netlist of another mutant.

- Tuning bank: `2a1247cf36e71be559bf5ef27dc7cdcd0ab7a4ecd07cf9ff0468ed04508bd165`
- Held-out bank: `5962c007bfb4087e6e27b584174aedcdad09cf03cdbc7ca17ec16606a3596c0e`

Equivalence check: one induction step over matched registers with abc pdr, and if that does not show the two equal, a miter of coi_targets, unbounded proof with abc scorr; pdr.
- Assumes: the assume properties of the SVA files, on the design side only.
- Assumes: reset is active in the first cycle, if the config names a reset.
- Assumes: both circuits power up in the same, arbitrary state.

## Author of the assertions, as named in the config

| Setting | Value |
| --- | --- |
| allow_model_fallback | False |
| effort | xhigh |
| max_rounds | 4 |
| model | claude-opus-5-6 |
| provider | claude-cli |
| witness_mode | port_miter_only |

## Assumptions

- rst_main_ni is active (low) in the first cycle (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
| `lemma.yaml` | `e9dda910512de7d174c08d0bcdfe474263a9f5f509f24951a5dbac64d8655b4f` |
| `lemma_proposal.sv` | `c408d535bd30dbfb5aa3a57db07d0963426302258fdc42d27ed2cc413d116281` |
| `opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv` | `20c831d4b8b8d7d9ef87bcd24f1b6dd0c5a4db95acc8ce1feb0ac75505016e99` |
| `opentitan/hw/ip/prim/rtl/prim_assert.sv` | `d717d5dbcba3b5aa8a731ef9f8af18b036b49edef282f0a43a51f5ad2dd9bb40` |
| `opentitan/hw/ip/prim/rtl/prim_assert_dummy_macros.svh` | `cac4a930105da662547de873f0b80246074fb22df9a398663e1c8ac3e7998218` |
| `opentitan/hw/ip/prim/rtl/prim_assert_sec_cm.svh` | `25db89fe5f250c1bcbd808d0b4808206b9e85ac337b26e4ebb23f2ad569e1a13` |
| `opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv` | `6b0f9f46a5559a354c9770e6eb7a4721b50b09d40d34b4efb62218c7a777829c` |
| `opentitan/hw/ip/prim/rtl/prim_count.sv` | `d1004b35b275b79e45325e475f9570342e557d562ae66f8d332ea7f69a1c215a` |
| `opentitan/hw/ip/prim/rtl/prim_count_pkg.sv` | `8e465ed25b7d59f29faf0f315243a774cf0e50d178ec2068d8c71983cb2f18df` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_assert.svh` | `4d695096c6582de1e723474e06ca002d3aa2cc87f85e9ffd25bb8c8275ff6118` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_async.sv` | `0fde480a5f513a4273540e0d70c7502d0e179b759414e3020c8d4d3d349cf6c7` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv` | `2655befe56a70ee672c2f1259a82ef2beb2adf429ed0405bcf26bea7c4de3630` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_sync_cnt.sv` | `33b87939c31a6d71ccd2fe005e5a5dcaaeb343990f9425568cb8686def9f4fb7` |
| `opentitan/hw/ip/prim/rtl/prim_flop_macros.sv` | `2e8e6c2ee484899ae5d0020eaf0c9732c31537c60c30cb2a0a0acd2e92baee03` |
| `opentitan/hw/ip/prim/rtl/prim_leading_one_ppc.sv` | `5fd9c8bc227da9d599e6f7cdf7acf75214c7e0e776e0e30892be6fc9d71106c9` |
| `opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv` | `11a2f1a16ddaf750d859c95e07fc48c54743fe6ad3b5c5eabe2e14a51d9fb1af` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv` | `04359a3170300c16bd8da489025f8bf9e9a47057097154bad4a58b0c3dc95ce3` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv` | `e509c07a2bff0940e9472c9d81662e5bb5d2bd38e1f1eb085333669cc6fce88c` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv` | `620150185cf885b5b9fe990e07d8ec963d604b8fef13144514ef97d88811d44a` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv` | `161e803ff13c84ce5ceedfe020491481f7f37dd4c65e5de98f68c78d1f1d59bf` |
| `opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv` | `150ef0ca05e835a1b46ba96f4eeacf315395e018869f7a44d1f506ecba546e57` |
| `opentitan/hw/ip/prim/rtl/prim_util_pkg.sv` | `12ec73502dc8115cf1e6051f10cba6fc73259f066581722d9d895d1e634676b2` |
| `opentitan/hw/ip/prim_generic/rtl/prim_buf.sv` | `4eab11951a0016aa912b65f74c37334ad106a72b768cd6df37374c2fd5c83e9e` |
| `opentitan/hw/ip/prim_generic/rtl/prim_flop.sv` | `fb37474bc9fd82e648f7fda5f935d83f0f9269fe9193e82a8d47e458151460a8` |
| `opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv` | `5780aef67607c161eb8a4b3326757af5b416eb5337aef0afc457fdebf2891c53` |
| `opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv` | `1b56b9fca7e0b8643110622f6e9d5e6d8bb263bec923a5836748ba3b6f7f76ad` |
| `opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_gen.sv` | `1b212e8f085ccc89d16b38e4731762165c11bad51cc275c356bd08f097e42518` |
| `opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv` | `0df25d94c03bef617e6ef309375c2d40cbc27719a0696fb1119ca53c3a68d2cb` |
| `opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv` | `28567bc5483eddcf20b51890bc82497f32728b6a46b134a43c01f7180a14c7a9` |
| `opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv` | `5cff3d6a33502f36fb059cb6cf626cb154633afe0dc621bddd1c40e98544372a` |
| `opentitan/hw/ip/tlul/rtl/tlul_fifo_async.sv` | `fa4c988cef0b604595159409213662022c5f6df42adf431d6c2341f8c0eda539` |
| `opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv` | `a3895f40bbbe0247cab57b22d52cf122b6e500a9e73d31a326cc89c8ccf4fafe` |
| `opentitan/hw/ip/tlul/rtl/tlul_pkg.sv` | `a26274dd17824645eedac5160e01ed2ab422e04daefcde2306b167ee65c9833c` |
| `opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv` | `673bce2f23ef8e60f95f96f14bb3a71de6e88d788e12f0b3e89bc7125ed7e145` |
| `opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv` | `be19c91722dab2b5b6645281c16a59a2fbbbfbeca2518b12cacf3a07ab9aa2bf` |
| `opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv` | `2d1d8d5c55b7a6a733a78dfcd099f671b23ff5570bc37a754a29b919a9818c52` |
| `opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/tl_main_pkg.sv` | `1dbc999b37cda4b30141c38dfac5c77c5c8f95f70648306610c328da9ab08318` |
| `opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv` | `5b734c86991419cb61354b5fd1c94aabd42949b10d60973f9ef51cafeb18e1d0` |
| `opentitan/hw/top_earlgrey/rtl/top_pkg.sv` | `5f8a0e366b9e6f300dc58552e693342173b4e0a716221b583a2a55550785b55f` |
| `xbar_main_env.sv` | `b0cc4d8fccf97294886da7992c763b575f150f55fd3565b7f7bf5cab8da1b6b0` |

## Hand-over files

| File in `export/` | SHA-256 |
| --- | --- |
| `bind_sva.sv` | `9b3774a98e064f1d9400f47e3a5b322ae5ce37530f4333a8b855fe3c148d20d7` |
| `jasper_import.tcl` | `9f3a0d7a3ed527c4111cff3c6eb6a670e80bf912f6fb6e039e00ab6afa6eccac` |
| `questa_formal_import.tcl` | `357c13a192cabe4448f5f81242bf37df8605ecb521f750b00386d3f2ea2f1234` |

Checked for portability as source text. Not run in a commercial tool.

## Tools

| Tool | Version |
| --- | --- |
| bitwuzla | 0.9.1 |
| lemma-gate | 0.6.0 |
| sby | SBY v0.71-7-gb21f778 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/target/bin/aarch64-apple-darwin25.5-clang++ 21.1.8) |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module xbar_main -DSYNTHESIS -Iopentitan/hw/ip/prim/rtl -Wall -Wno-ALWCOMBORDER -Wno-PINCONNECTEMPTY -Wno-UNUSEDPARAM -Wno-UNUSEDSIGNAL -Wno-WIDTHEXPAND opentitan/hw/ip/prim/rtl/prim_util_pkg.sv opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv opentitan/hw/ip/prim/rtl/prim_count_pkg.sv opentitan/hw/top_earlgrey/rtl/top_pkg.sv opentitan/hw/ip/tlul/rtl/tlul_pkg.sv opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/tl_main_pkg.sv opentitan/hw/ip/prim/rtl/prim_count.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync_cnt.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv opentitan/hw/ip/prim/rtl/prim_fifo_async.sv opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv opentitan/hw/ip/prim/rtl/prim_leading_one_ppc.sv opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv opentitan/hw/ip/prim_generic/rtl/prim_flop.sv opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv opentitan/hw/ip/prim_generic/rtl/prim_buf.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_gen.sv opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv opentitan/hw/ip/tlul/rtl/tlul_fifo_async.sv opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module xbar_main -DSYNTHESIS -Iopentitan/hw/ip/prim/rtl --assert -Wno-fatal opentitan/hw/ip/prim/rtl/prim_util_pkg.sv opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv opentitan/hw/ip/prim/rtl/prim_count_pkg.sv opentitan/hw/top_earlgrey/rtl/top_pkg.sv opentitan/hw/ip/tlul/rtl/tlul_pkg.sv opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/tl_main_pkg.sv opentitan/hw/ip/prim/rtl/prim_count.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync_cnt.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv opentitan/hw/ip/prim/rtl/prim_fifo_async.sv opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv opentitan/hw/ip/prim/rtl/prim_leading_one_ppc.sv opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv opentitan/hw/ip/prim_generic/rtl/prim_flop.sv opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv opentitan/hw/ip/prim_generic/rtl/prim_buf.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_gen.sv opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv opentitan/hw/ip/tlul/rtl/tlul_fifo_async.sv opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv xbar_main_env.sv <output directory>/proposal/lemma_proposal.sv` |
| golden bmc | output directory | `sby -f golden_bmc.sby` |
| golden prove | output directory | `sby -f golden_prove.sby` |
| golden cover | output directory | `sby -f golden_cover.sby` |
| one mutant | output directory | `sby -f mutants/<id>.sby` |

## Limits

- BMC and mutant grading are bounded by formal.depth. A mutant that fails only later counts as survived.
- PROVEN_EQUIVALENT rests on an unbounded proof under the assumptions listed with it. The effective kill rate leaves these mutants out and the raw kill rate counts them. A mutant that is undecided counts as a gap in both.
- A kill rate measures these operators on this RTL. It is not a proof that the assertions are complete.
- Asynchronous resets are modelled as synchronous (the SBY default), with one clock.
- The portability check reads the source against IEEE 1800. No commercial tool was run.
- A port-only check shows that the SVA uses no internal signal. It does not show that its author did not read the RTL.
- The digest shows that the content is unchanged. It is not a signature and does not show who made it.
- The design size is in word-level Yosys cells. These are not gates, and a cell can be a wide adder or multiplexer.
- Mutants outside the cone of influence of coi_targets were not made, and the others were compared with the design at these outputs only. Nothing is claimed about the other outputs.
- The kill rates come from a sample. The confidence interval covers the sampling error for these mutation operators, and no other error.
