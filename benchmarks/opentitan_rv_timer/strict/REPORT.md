# lemma-gate report: `rv_timer`

**Verdict: PASS**

- Attestation SHA-256: `2d6bf54035563960be8e4deb6b30d2de33020c9f421df19ebdac0eee133b7215`
- Cross-host SHA-256: `6c15ea728c9cda9bc4bd893a7b7f121573ec728ae7faf5dd65eabc2d83da467a`
- Git commit: `854f04d6f9618ec5523a331c103101c9f01ea6a5 (inputs have uncommitted changes)`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 1 message(s), waived: PINCONNECTEMPTY, UNUSEDPARAM, UNUSEDSIGNAL, WIDTHEXPAND |
| SVA portability | PASS | 0 finding(s) |
| Port-only SVA | PASS | 0 problem(s) |
| Golden soundness | PASS | 88 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 102/102 covers and triggers reached |
| Tuning kill rate | PASS | raw 139/162 = 85.80%; effective 139/144 = 96.53% (threshold 85.00% on effective) |
| Held-out kill rate | PASS | raw 140/160 = 87.50%; effective 140/142 = 98.59% (threshold 85.00% on effective) |

## Design scale and telemetry

| What | Value |
| --- | --- |
| Modules / instances | 26 / 65 |
| Yosys cells (word-level, not gates) | 405 |
| Flip-flop bits / memory bits | 240 / 0 |
| Port bits | 225 |
| Stratified sample | 93 graded, 137 examined, 137 in the population |
| Tuning effective kill rate of the sample, 95 % interval | 97.56% [87.40%, 99.57%] |
| Tuning raw kill rate of the sample, 95 % interval | 85.11% [72.31%, 92.59%] |
| Held-out effective kill rate of the sample, 95 % interval | 100.00% [90.82%, 100.00%] |
| Held-out raw kill rate of the sample, 95 % interval | 82.61% [69.28%, 90.91%] |
| Threshold | also for the lower bound of the interval (strict_ci_gate) |
| Peak memory of one tool process | 197.2 MB |
| Solver job p50 / p95 / max | 1.37 / 91.51 / 121.98 s |
| Mutants graded per minute | 11.5 |
| Wall time | 2794.4 s with 2 worker(s) |

## Findings

- Verilator warning WIDTHEXPAND ../opentitan/hw/ip/prim/rtl/prim_diff_decode.sv:162: Operator LT expects 32 bits on the LHS, but LHS's VARREF 'skew_cnt_q' generates 1 bits.

## Mutants that were not killed

| Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 162 | 139 | 18 | 5 | 0 | 85.80% | 96.53% |
| held-out | 160 | 140 | 18 | 2 | 0 | 87.50% | 98.59% |

### Strict coverage

Every mutant of these classes was examined, and every one that can be graded was graded. Not gradable: it does not elaborate, changes nothing, or is the same circuit as another mutant.

| Fault class | Generated | Outside the cone | Not gradable | Graded | Killed | Proven equivalent | Gaps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cwe_1262_lock_bypass | 105 | 0 | 11 | 94 | 86 | 6 | 2 |
| cwe_1271_reset_leak | 4 | 0 | 0 | 4 | 2 | 2 | 0 |
| cwe_1280_access_guard | 140 | 0 | 20 | 120 | 106 | 13 | 1 |
| temporal | 11 | 0 | 0 | 11 | 7 | 1 | 3 |

### By fault class

| Fault class | Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 47 | 40 | 6 | 1 | 0 | 85.11% | 97.56% |
| operator | held-out | 46 | 38 | 8 | 0 | 0 | 82.61% | 100.00% |
| temporal | tuning | 6 | 4 | 1 | 1 | 0 | 66.67% | 80.00% |
| temporal | held-out | 5 | 3 | 0 | 2 | 0 | 60.00% | 60.00% |
| cwe_1262_lock_bypass | tuning | 47 | 42 | 3 | 2 | 0 | 89.36% | 95.45% |
| cwe_1262_lock_bypass | held-out | 47 | 44 | 3 | 0 | 0 | 93.62% | 100.00% |
| cwe_1280_access_guard | tuning | 60 | 52 | 7 | 1 | 0 | 86.67% | 98.11% |
| cwe_1280_access_guard | held-out | 60 | 54 | 6 | 0 | 0 | 90.00% | 100.00% |
| cwe_1271_reset_leak | tuning | 2 | 1 | 1 | 0 | 0 | 50.00% | 100.00% |
| cwe_1271_reset_leak | held-out | 2 | 1 | 1 | 0 | 0 | 50.00% | 100.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class |
| --- | --- | --- | --- | --- | --- | --- |
| tuning | `3a9d1ecf03a7` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:29:16 | pulse_cut | `intg_err_o` | `intg_err_o keeps the first cycle of a pulse only` | PROVEN_EQUIVALENT |
| tuning | `e35be77a1536` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:26:42 | late | `racl_error_o` | `racl_error_o is one cycle late` | SURVIVED_REAL |
| tuning | `c28b857730a7` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:20 | guard | `&&` | `\|\|` | PROVEN_EQUIVALENT |
| tuning | `5c388b8137c2` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:80:27 | guard | `\|\|` | `&&` | PROVEN_EQUIVALENT |
| tuning | `be593764f838` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:87:23 | ignored | `err_q` | `1'b0` | PROVEN_EQUIVALENT |
| tuning | `ba33cf95e9a2` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:87:31 | ignored | `intg_err` | `1'b0` | SURVIVED_REAL |
| tuning | `1de4c0480101` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:87:40 | bitwise | `\|` | `&` | SURVIVED_REAL |
| tuning | `5eb157141daf` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:185:33 | constant | `0` | `1` | SURVIVED_REAL |
| tuning | `2e7a2f732bd6` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:209:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `e3f1fa9204b6` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:350:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `e3d828cf4d5e` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:378:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `207dfe818f68` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:476:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `1ff6fd5ad41c` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:551:28 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| tuning | `1186a147924b` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:583:32 | ignored | `reg_we` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `e8782b65ae6a` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:583:55 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `b12462fb9016` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:585:76 | bitwise | `\|` | `&` | PROVEN_EQUIVALENT |
| tuning | `767c33cb1268` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:586:56 | ignored | `racl_addr_hit_write` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `785261e9a958` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:601:15 | ignored | `reg_we` | `1'b1` | SURVIVED_REAL |
| tuning | `4a898a5512a7` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:603:17 | ignored | `racl_addr_hit_write[1]` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `73785dd43422` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:604:17 | ignored | `racl_addr_hit_write[2]` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `9bf458b6a69b` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:605:17 | ignored | `racl_addr_hit_write[3]` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `c40af715579b` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:711:26 | constant | `'1` | `'0` | PROVEN_EQUIVALENT |
| tuning | `50a832ecd347` | opentitan/hw/ip/rv_timer/rtl/timer_core.sv:29:21 | constant | `12'h0` | `12'h1` | PROVEN_EQUIVALENT |
| held-out | `aa0bf39243ab` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:29:16 | late | `intg_err_o` | `intg_err_o is one cycle late` | SURVIVED_REAL |
| held-out | `bd3c42bf26d4` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:29:16 | pulse_lost | `intg_err_o` | `intg_err_o loses the first cycle of each pulse` | SURVIVED_REAL |
| held-out | `6eaabef1025c` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:13 | guard | `reg_we` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `1a2dfb26541c` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:23 | guard | `!addrmiss` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `db62ec69ad29` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:80:18 | ignored | `intg_err` | `1'b0` | PROVEN_EQUIVALENT |
| held-out | `4229681ba0d7` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:81:16 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |
| held-out | `a6c7e5b3f1c3` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:124:41 | bitwise | `&` | `\|` | PROVEN_EQUIVALENT |
| held-out | `8639054cdeba` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:124:43 | ignored | `racl_error_o.valid` | `1'b0` | PROVEN_EQUIVALENT |
| held-out | `c2724ce9f351` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:175:32 | guard | `alert_test_we` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `e999e3718bb1` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:180:14 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `0f88f4c34f4d` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:183:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `68120a1b7c9d` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:239:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `cba91f136e5e` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:269:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `1d181d296ffe` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:319:14 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `a595b0bbf0da` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:322:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `607858c85267` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:517:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `c8b06460cf60` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:585:56 | ignored | `racl_addr_hit_read` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `d0bbe410879f` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:586:45 | ignored | `reg_we` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `5ab2d53815c9` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:606:17 | ignored | `racl_addr_hit_write[4]` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `a96dbdde1025` | opentitan/hw/ip/rv_timer/rtl/timer_core.sv:29:7 | not_reset | `tick_count <= 12'h0` | `tick_count is not reset` | PROVEN_EQUIVALENT |

The solver stopped before it had checked every assertion on `5eb157141daf`, `aa0bf39243ab`, `bd3c42bf26d4`. An output differs there and no assertion was seen to fail, so each counts as a gap. With more time, one may.

Split by public seed (seed 20261224). 397 mutants generated, 397 drawn, 55 did not elaborate and 18 gave the netlist of the design; these are not counted. 2 gave the netlist of another mutant.

- Tuning bank: `1ddeac908afb5fc431c05ea25e14131144e347a905380371f9576989eaa66f11`
- Held-out bank: `9034b88b26ae17166b2401453044a209547863a33088ecad4fa72522182e8994`

Equivalence check: one induction step over matched registers with abc pdr, and if that does not show the two equal, a miter of all outputs, unbounded proof with abc scorr; pdr.
- Assumes: the assume properties of the SVA files, on the design side only.
- Assumes: reset is active in the first cycle, if the config names a reset.
- Assumes: both circuits power up in the same, arbitrary state.

## Assumptions

- rst_ni is active (low) in the first cycle (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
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
| `strict/lemma.yaml` | `ba75ae48514ce0c2e225f06819a0b6f880af3d4caf997e8ce6e2f9d79e85b753` |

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
| lemma-gate | 0.7.0 |
| sby | SBY v0.71-7-gb21f778 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/target/bin/aarch64-apple-darwin25.5-clang++ 21.1.8) |
| z3 | Z3 version 4.15.5 - 64 bit |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module rv_timer -DSYNTHESIS -I../opentitan/hw/ip/prim/rtl -Wall -Wno-PINCONNECTEMPTY -Wno-UNUSEDPARAM -Wno-UNUSEDSIGNAL -Wno-WIDTHEXPAND ../opentitan/hw/ip/prim/rtl/prim_util_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_alert_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_pkg.sv ../opentitan/hw/top_earlgrey/rtl/top_pkg.sv ../opentitan/hw/ip/tlul/rtl/tlul_pkg.sv ../opentitan/hw/top_earlgrey/rtl/autogen/top_racl_pkg.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_alert_sender.sv ../opentitan/hw/ip/prim/rtl/prim_diff_decode.sv ../opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv ../opentitan/hw/ip/prim/rtl/prim_intr_hw.sv ../opentitan/hw/ip/prim/rtl/prim_onehot_check.sv ../opentitan/hw/ip/prim/rtl/prim_onehot_enc.sv ../opentitan/hw/ip/prim/rtl/prim_reg_we_check.sv ../opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv ../opentitan/hw/ip/prim/rtl/prim_sec_anchor_flop.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv ../opentitan/hw/ip/prim/rtl/prim_subreg.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_arb.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_ext.sv ../opentitan/hw/ip/prim_generic/rtl/prim_buf.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv ../opentitan/hw/ip/prim_generic/rtl/prim_xnor2.sv ../opentitan/hw/ip/tlul/rtl/tlul_adapter_reg.sv ../opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv ../opentitan/hw/ip/tlul/rtl/tlul_err.sv ../opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv ../opentitan/hw/ip/rv_timer/rtl/timer_core.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module rv_timer -DSYNTHESIS -I../opentitan/hw/ip/prim/rtl --assert -Wno-fatal ../opentitan/hw/ip/prim/rtl/prim_util_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_alert_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_pkg.sv ../opentitan/hw/top_earlgrey/rtl/top_pkg.sv ../opentitan/hw/ip/tlul/rtl/tlul_pkg.sv ../opentitan/hw/top_earlgrey/rtl/autogen/top_racl_pkg.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_alert_sender.sv ../opentitan/hw/ip/prim/rtl/prim_diff_decode.sv ../opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv ../opentitan/hw/ip/prim/rtl/prim_intr_hw.sv ../opentitan/hw/ip/prim/rtl/prim_onehot_check.sv ../opentitan/hw/ip/prim/rtl/prim_onehot_enc.sv ../opentitan/hw/ip/prim/rtl/prim_reg_we_check.sv ../opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv ../opentitan/hw/ip/prim/rtl/prim_sec_anchor_flop.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv ../opentitan/hw/ip/prim/rtl/prim_subreg.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_arb.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_ext.sv ../opentitan/hw/ip/prim_generic/rtl/prim_buf.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv ../opentitan/hw/ip/prim_generic/rtl/prim_xnor2.sv ../opentitan/hw/ip/tlul/rtl/tlul_adapter_reg.sv ../opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv ../opentitan/hw/ip/tlul/rtl/tlul_err.sv ../opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv ../opentitan/hw/ip/rv_timer/rtl/timer_core.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer.sv ../lemma_proposal.sv` |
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
- Strict coverage means that every mutant which lemma-gate makes for these classes was graded and none was sampled. It does not mean that every weakness of that kind was tried: locks, enables and checks are found by their names.
- The design size is in word-level Yosys cells. These are not gates, and a cell can be a wide adder or multiplexer.
- The kill rates of the classes without strict coverage come from a sample. The confidence interval covers the sampling error for these mutation operators, and no other error.
