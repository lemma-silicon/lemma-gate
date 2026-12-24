# lemma-gate report: `rv_timer`

**Verdict: PASS**

- Attestation SHA-256: `a743e2aa1d4770a9b6e0340c90d077fde8adbc5979d64db3664b35777615dfad`
- Cross-host SHA-256: `23bbb2cd1d926a69a532968ed2e970a74fdd60b2f09dd24be9f741acbc14f072`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 1 message(s), waived: PINCONNECTEMPTY, UNUSEDPARAM, UNUSEDSIGNAL, WIDTHEXPAND |
| SVA portability | PASS | 0 finding(s) |
| Port-only SVA | PASS | 0 problem(s) |
| Golden soundness | PASS | 88 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 102/102 covers and triggers reached |
| Tuning kill rate | PASS | raw 118/133 = 88.72%; effective 118/118 = 100.00% (threshold 85.00% on effective) |
| Held-out kill rate | PASS | raw 78/88 = 88.64%; effective 78/80 = 97.50% (threshold 85.00% on effective) |

## Findings

- Verilator warning WIDTHEXPAND opentitan/hw/ip/prim/rtl/prim_diff_decode.sv:162: Operator LT expects 32 bits on the LHS, but LHS's VARREF 'skew_cnt_q' generates 1 bits.

## Mutants that were not killed

| Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 133 | 118 | 15 | 0 | 0 | 88.72% | 100.00% |
| held-out | 88 | 78 | 8 | 1 | 1 | 88.64% | 97.50% |

| Split | Id | Location | Operator | Original | Mutant | Class |
| --- | --- | --- | --- | --- | --- | --- |
| tuning | `6eaabef1025c` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:13 | guard | `reg_we` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `c28b857730a7` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:20 | guard | `&&` | `\|\|` | PROVEN_EQUIVALENT |
| tuning | `1a2dfb26541c` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:23 | guard | `!addrmiss` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `4229681ba0d7` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:81:16 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |
| tuning | `a6c7e5b3f1c3` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:124:41 | bitwise | `&` | `\|` | PROVEN_EQUIVALENT |
| tuning | `c2724ce9f351` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:175:32 | guard | `alert_test_we` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `e999e3718bb1` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:180:14 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `0f88f4c34f4d` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:183:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `68120a1b7c9d` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:239:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `cba91f136e5e` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:269:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `1d181d296ffe` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:319:14 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `a595b0bbf0da` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:322:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `e3d828cf4d5e` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:378:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `607858c85267` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:517:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `b12462fb9016` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:585:76 | bitwise | `\|` | `&` | PROVEN_EQUIVALENT |
| held-out | `5c388b8137c2` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:80:27 | guard | `\|\|` | `&&` | PROVEN_EQUIVALENT |
| held-out | `1de4c0480101` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:87:40 | bitwise | `\|` | `&` | SURVIVED_REAL |
| held-out | `5eb157141daf` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:185:33 | constant | `0` | `1` | EQUIV_UNDECIDED |
| held-out | `2e7a2f732bd6` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:209:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `e3f1fa9204b6` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:350:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `207dfe818f68` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:476:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `1ff6fd5ad41c` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:551:28 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `e8782b65ae6a` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:583:55 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `c40af715579b` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:711:26 | constant | `'1` | `'0` | PROVEN_EQUIVALENT |
| held-out | `50a832ecd347` | opentitan/hw/ip/rv_timer/rtl/timer_core.sv:29:21 | constant | `12'h0` | `12'h1` | PROVEN_EQUIVALENT |

Split by seed and a secret salt (seed 20261224). 282 mutants generated, 282 drawn, 45 did not elaborate and 16 gave the netlist of the design; these are not counted.

- Tuning bank: `ce03eb5e71487fe4b0845b5f3fe70a07c12978d061068b2fe9c64cd1e6bee56a`
- Held-out bank: `0e562a4166f2543095276eee9bc0ce755fe181418e53417be840080c730563d6`

Equivalence check: miter of all outputs, unbounded proof with abc scorr; pdr.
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

- rst_ni is active (low) in the first cycle (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
| `lemma.yaml` | `0c646df1d6294e0a18de2acf927e58ea5cec2703cd573556c030a90cbf87f3ea` |
| `lemma_proposal.sv` | `779672d6adfc1b87b66d890d0c89cb73d0b757ef3d8f750e01a65e456cbaf483` |
| `opentitan/hw/ip/prim/rtl/prim_alert_pkg.sv` | `32d9e1647d61bab570c41c5d61b7464c29925c9d38f03d0648b626e8ce42c1f4` |
| `opentitan/hw/ip/prim/rtl/prim_alert_sender.sv` | `36f398022f5a34799e358408de59c6ec1f3f54193f20469d44996f7a27c5d4d5` |
| `opentitan/hw/ip/prim/rtl/prim_assert.sv` | `d717d5dbcba3b5aa8a731ef9f8af18b036b49edef282f0a43a51f5ad2dd9bb40` |
| `opentitan/hw/ip/prim/rtl/prim_assert_dummy_macros.svh` | `cac4a930105da662547de873f0b80246074fb22df9a398663e1c8ac3e7998218` |
| `opentitan/hw/ip/prim/rtl/prim_assert_sec_cm.svh` | `25db89fe5f250c1bcbd808d0b4808206b9e85ac337b26e4ebb23f2ad569e1a13` |
| `opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv` | `6b0f9f46a5559a354c9770e6eb7a4721b50b09d40d34b4efb62218c7a777829c` |
| `opentitan/hw/ip/prim/rtl/prim_diff_decode.sv` | `e3ed6f83329589eed061c893d8b9ad1e00e975e23e9347ed31f68b50f0822d6d` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_assert.svh` | `4d695096c6582de1e723474e06ca002d3aa2cc87f85e9ffd25bb8c8275ff6118` |
| `opentitan/hw/ip/prim/rtl/prim_flop_macros.sv` | `2e8e6c2ee484899ae5d0020eaf0c9732c31537c60c30cb2a0a0acd2e92baee03` |
| `opentitan/hw/ip/prim/rtl/prim_intr_hw.sv` | `2fb312f9db786982dd4c2bb656f9ba7862637b045dd704ea128a4ce6a4a1f8bc` |
| `opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv` | `11a2f1a16ddaf750d859c95e07fc48c54743fe6ad3b5c5eabe2e14a51d9fb1af` |
| `opentitan/hw/ip/prim/rtl/prim_onehot_check.sv` | `97aefa2e7ebd26e12ea9fc691908a62315e2135bdbb127f3c3d640eeb15096ca` |
| `opentitan/hw/ip/prim/rtl/prim_onehot_enc.sv` | `e9a65c74e4478063ea00fc3d80eaff214fdbacfe07e91f13f28ceb725e5ad362` |
| `opentitan/hw/ip/prim/rtl/prim_reg_we_check.sv` | `efd2fb4ee003e1715df236726f50f4237a743cb0057d28a5ea8e3745f5aeb405` |
| `opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv` | `c413cad04e3ce83cb8e3987d026b4776ed6537e123751fe20beccfd87241daf0` |
| `opentitan/hw/ip/prim/rtl/prim_sec_anchor_flop.sv` | `4adde6e6048b3f7e739c0e8c0156eb9a2004b65e0632b74528a967728f666f47` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv` | `04359a3170300c16bd8da489025f8bf9e9a47057097154bad4a58b0c3dc95ce3` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv` | `e509c07a2bff0940e9472c9d81662e5bb5d2bd38e1f1eb085333669cc6fce88c` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv` | `620150185cf885b5b9fe990e07d8ec963d604b8fef13144514ef97d88811d44a` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv` | `161e803ff13c84ce5ceedfe020491481f7f37dd4c65e5de98f68c78d1f1d59bf` |
| `opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv` | `150ef0ca05e835a1b46ba96f4eeacf315395e018869f7a44d1f506ecba546e57` |
| `opentitan/hw/ip/prim/rtl/prim_subreg.sv` | `200e9213932ab3ac02015dfbd620b878eebaaf81d9861f0d2390c9c2ea4fc498` |
| `opentitan/hw/ip/prim/rtl/prim_subreg_arb.sv` | `16530c91931e97b25e33334bfc5942fd254324189115f942585f26f56d8ae758` |
| `opentitan/hw/ip/prim/rtl/prim_subreg_ext.sv` | `dc22ea14c164661970db2a76060fc54cbbe1d432534eaadce0caa8a3a2935ce5` |
| `opentitan/hw/ip/prim/rtl/prim_subreg_pkg.sv` | `a38c3243535348fb4b0e5d233c0baa89eea3588b976d8bb050c7de4a2fd09bf0` |
| `opentitan/hw/ip/prim/rtl/prim_util_pkg.sv` | `12ec73502dc8115cf1e6051f10cba6fc73259f066581722d9d895d1e634676b2` |
| `opentitan/hw/ip/prim_generic/rtl/prim_buf.sv` | `4eab11951a0016aa912b65f74c37334ad106a72b768cd6df37374c2fd5c83e9e` |
| `opentitan/hw/ip/prim_generic/rtl/prim_flop.sv` | `fb37474bc9fd82e648f7fda5f935d83f0f9269fe9193e82a8d47e458151460a8` |
| `opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv` | `5780aef67607c161eb8a4b3326757af5b416eb5337aef0afc457fdebf2891c53` |
| `opentitan/hw/ip/prim_generic/rtl/prim_xnor2.sv` | `4b912dc805fb592cae5e9ebce94e21046ddbdce4ea06e210ebc3b609172959be` |
| `opentitan/hw/ip/rv_timer/rtl/rv_timer.sv` | `24b5d04b0528290b3d36a1b6050b13c1d9769a8f01306450e4c4de6a2ad78404` |
| `opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_pkg.sv` | `68423ea3148d096638ea815d7077929f82ca019cdaa8b0fc2eeb75fe499ed453` |
| `opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv` | `505e6a69a90712a3d31e0af89e279070832f0884f4e3c7e1c882b383a99eea14` |
| `opentitan/hw/ip/rv_timer/rtl/timer_core.sv` | `9ebebe1c5517edbba276c25e7594a43ae11588a5627c0e070fe6b927c6944644` |
| `opentitan/hw/ip/tlul/rtl/tlul_adapter_reg.sv` | `6993b14697bc826c619793697ffaea382d4bba3775c23af3add25ad3914ef531` |
| `opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv` | `1b56b9fca7e0b8643110622f6e9d5e6d8bb263bec923a5836748ba3b6f7f76ad` |
| `opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv` | `0df25d94c03bef617e6ef309375c2d40cbc27719a0696fb1119ca53c3a68d2cb` |
| `opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv` | `28567bc5483eddcf20b51890bc82497f32728b6a46b134a43c01f7180a14c7a9` |
| `opentitan/hw/ip/tlul/rtl/tlul_err.sv` | `850cefc36e1a5c6f78161b8bf04786dc72138336a48edaf5ca92242690294462` |
| `opentitan/hw/ip/tlul/rtl/tlul_pkg.sv` | `a26274dd17824645eedac5160e01ed2ab422e04daefcde2306b167ee65c9833c` |
| `opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv` | `673bce2f23ef8e60f95f96f14bb3a71de6e88d788e12f0b3e89bc7125ed7e145` |
| `opentitan/hw/top_earlgrey/rtl/autogen/top_racl_pkg.sv` | `fd932f944025a1ab8f064fc03afeaafdae4fce3f3c69d40083b3ef206bebaf7f` |
| `opentitan/hw/top_earlgrey/rtl/top_pkg.sv` | `5f8a0e366b9e6f300dc58552e693342173b4e0a716221b583a2a55550785b55f` |

## Hand-over files

| File in `export/` | SHA-256 |
| --- | --- |
| `bind_sva.sv` | `cc121756a1ebc037cd1e7f3bef06d70765f87231f989e3a90831549f5deac259` |
| `jasper_import.tcl` | `9916a8423d2d133cfb51ee5804b04753e4a6479d620cffd7a0afa29ac4a73ba5` |
| `questa_formal_import.tcl` | `b28996f561a285b4fb4953263de763e4444301cfef680b395e78f367c293bb90` |

Checked for portability as source text. Not run in a commercial tool.

## Tools

| Tool | Version |
| --- | --- |
| bitwuzla | 0.9.1 |
| lemma-gate | 0.4.0 |
| sby | SBY v0.71-7-gb21f778 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/target/bin/aarch64-apple-darwin25.5-clang++ 21.1.8) |
| z3 | Z3 version 4.15.5 - 64 bit |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module rv_timer -DSYNTHESIS -Iopentitan/hw/ip/prim/rtl -Wall -Wno-PINCONNECTEMPTY -Wno-UNUSEDPARAM -Wno-UNUSEDSIGNAL -Wno-WIDTHEXPAND opentitan/hw/ip/prim/rtl/prim_util_pkg.sv opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv opentitan/hw/ip/prim/rtl/prim_alert_pkg.sv opentitan/hw/ip/prim/rtl/prim_subreg_pkg.sv opentitan/hw/top_earlgrey/rtl/top_pkg.sv opentitan/hw/ip/tlul/rtl/tlul_pkg.sv opentitan/hw/top_earlgrey/rtl/autogen/top_racl_pkg.sv opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_pkg.sv opentitan/hw/ip/prim/rtl/prim_alert_sender.sv opentitan/hw/ip/prim/rtl/prim_diff_decode.sv opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv opentitan/hw/ip/prim/rtl/prim_intr_hw.sv opentitan/hw/ip/prim/rtl/prim_onehot_check.sv opentitan/hw/ip/prim/rtl/prim_onehot_enc.sv opentitan/hw/ip/prim/rtl/prim_reg_we_check.sv opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv opentitan/hw/ip/prim/rtl/prim_sec_anchor_flop.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv opentitan/hw/ip/prim/rtl/prim_subreg.sv opentitan/hw/ip/prim/rtl/prim_subreg_arb.sv opentitan/hw/ip/prim/rtl/prim_subreg_ext.sv opentitan/hw/ip/prim_generic/rtl/prim_buf.sv opentitan/hw/ip/prim_generic/rtl/prim_flop.sv opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv opentitan/hw/ip/prim_generic/rtl/prim_xnor2.sv opentitan/hw/ip/tlul/rtl/tlul_adapter_reg.sv opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv opentitan/hw/ip/tlul/rtl/tlul_err.sv opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv opentitan/hw/ip/rv_timer/rtl/timer_core.sv opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv opentitan/hw/ip/rv_timer/rtl/rv_timer.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module rv_timer -DSYNTHESIS -Iopentitan/hw/ip/prim/rtl --assert -Wno-fatal opentitan/hw/ip/prim/rtl/prim_util_pkg.sv opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv opentitan/hw/ip/prim/rtl/prim_alert_pkg.sv opentitan/hw/ip/prim/rtl/prim_subreg_pkg.sv opentitan/hw/top_earlgrey/rtl/top_pkg.sv opentitan/hw/ip/tlul/rtl/tlul_pkg.sv opentitan/hw/top_earlgrey/rtl/autogen/top_racl_pkg.sv opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_pkg.sv opentitan/hw/ip/prim/rtl/prim_alert_sender.sv opentitan/hw/ip/prim/rtl/prim_diff_decode.sv opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv opentitan/hw/ip/prim/rtl/prim_intr_hw.sv opentitan/hw/ip/prim/rtl/prim_onehot_check.sv opentitan/hw/ip/prim/rtl/prim_onehot_enc.sv opentitan/hw/ip/prim/rtl/prim_reg_we_check.sv opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv opentitan/hw/ip/prim/rtl/prim_sec_anchor_flop.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv opentitan/hw/ip/prim/rtl/prim_subreg.sv opentitan/hw/ip/prim/rtl/prim_subreg_arb.sv opentitan/hw/ip/prim/rtl/prim_subreg_ext.sv opentitan/hw/ip/prim_generic/rtl/prim_buf.sv opentitan/hw/ip/prim_generic/rtl/prim_flop.sv opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv opentitan/hw/ip/prim_generic/rtl/prim_xnor2.sv opentitan/hw/ip/tlul/rtl/tlul_adapter_reg.sv opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv opentitan/hw/ip/tlul/rtl/tlul_err.sv opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv opentitan/hw/ip/rv_timer/rtl/timer_core.sv opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv opentitan/hw/ip/rv_timer/rtl/rv_timer.sv <output directory>/proposal/lemma_proposal.sv` |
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
