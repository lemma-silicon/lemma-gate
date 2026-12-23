# lemma-gate report: `tlul_adapter_sram`

**Verdict: FAIL**

- Attestation SHA-256: `302bc9ef47dfe28edac07b1487cfd50e2ae9a0828b6384b21de992a78a627a89`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 0 message(s), waived: PINCONNECTEMPTY, UNUSEDPARAM, UNUSEDSIGNAL |
| SVA portability | PASS | 0 finding(s) |
| Port-only SVA | PASS | 0 problem(s) |
| Golden soundness | PASS | 47 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 61/61 covers and triggers reached |
| Tuning kill rate | FAIL | 74/109 = 67.89% (threshold 80.00%) |
| Held-out kill rate | FAIL | 41/72 = 56.94% (threshold 80.00%) |

## Findings

- mutation: tuning kill rate 67.89% is below 80.00%
- mutation: held_out kill rate 56.94% is below 80.00%

## Mutants that were not killed

| Split | Id | Location | Operator | Original | Mutant | Outcome |
| --- | --- | --- | --- | --- | --- | --- |
| tuning | `aa16ec203e56` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:399:7 | guard | `DataXorAddr` | `1'b1` | survived |
| tuning | `b28dd8833f16` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:516:29 | constant | `'0` | `'1` | survived |
| tuning | `83bcca55d127` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:564:17 | constant | `'0` | `'1` | survived |
| tuning | `b672e9940fdc` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:570:60 | guard | `&&` | `\|\|` | survived |
| tuning | `855f28689b90` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:570:97 | constant | `'0` | `'1` | survived |
| tuning | `54a265fa2cb4` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:576:19 | constant | `'0` | `'1` | survived |
| tuning | `6c8831a970cb` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:579:9 | guard | `tl_i_int.a_valid` | `1'b1` | survived |
| tuning | `6bf7707ab2cf` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:656:13 | guard | `DataXorAddr` | `1'b1` | survived |
| tuning | `94a48c86a251` | opentitan/hw/ip/tlul/rtl/tlul_err.sv:59:20 | constant | `1'b0` | `1'b1` | survived |
| tuning | `da974c136039` | opentitan/hw/ip/tlul/rtl/tlul_err.sv:86:26 | constant | `1'b0` | `1'b1` | survived |
| tuning | `036ff01a6c49` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:239:39 | constant | `1'b0` | `1'b1` | survived |
| tuning | `633d41132a34` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:301:15 | guard | `mubi4_test_true_loose(rdback_en_q)` | `1'b1` | survived |
| tuning | `74c145987fca` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:311:30 | constant | `1'b1` | `1'b0` | survived |
| tuning | `c197cc2f4e99` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:320:71 | guard | `!` | `(removed)` | survived |
| tuning | `d91e82645f33` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:328:15 | guard | `!tl_sram_o.a_valid` | `1'b1` | survived |
| tuning | `457d5c9a6502` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:328:37 | guard | `!tl_o.d_valid` | `1'b1` | survived |
| tuning | `b27dd70495f6` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:398:28 | constant | `1'b1` | `1'b0` | survived |
| tuning | `39ce83b14606` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:411:33 | constant | `0` | `1` | survived |
| tuning | `f5cef7ebaef9` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:431:30 | relational | `==` | `!=` | survived |
| tuning | `71f77811f262` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:438:24 | constant | `1'b1` | `1'b0` | survived |
| tuning | `22918af84780` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:444:15 | guard | `d_ack` | `1'b1` | survived |
| tuning | `2cd28a3a9b3d` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:460:33 | constant | `0` | `1` | survived |
| tuning | `b6466d332b93` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:462:28 | constant | `1'b1` | `1'b0` | survived |
| tuning | `ba973b66ce95` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:475:28 | constant | `1'b1` | `1'b0` | survived |
| tuning | `e3e8cc4dad4a` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:478:24 | constant | `1'b1` | `1'b0` | survived |
| tuning | `d8f816b0509d` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:483:15 | guard | `d_ack` | `1'b1` | survived |
| tuning | `39134ccc34c7` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:502:15 | guard | `sync_fifo_a_size_outputs.pending_txn_cnt == PendingTxnCntW'(1)` | `1'b1` | survived |
| tuning | `2e415d83df18` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:502:75 | constant | `1` | `2` | survived |
| tuning | `ed8c09586a21` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:503:28 | constant | `1'b1` | `1'b0` | survived |
| tuning | `7f7d4f662f33` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:577:14 | constant | `1'b0` | `1'b1` | survived |
| tuning | `a5c1241eb63a` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:676:20 | guard | `txn_data_intg_wr` | `1'b1` | survived |
| tuning | `1bff1f58940e` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:686:22 | guard | `&&` | `\|\|` | survived |
| tuning | `9e19f1dd400e` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:753:58 | constant | `'0` | `'1` | survived |
| tuning | `bcdb9553ae30` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:754:58 | constant | `'0` | `'1` | survived |
| tuning | `3baa9211c777` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:772:29 | constant | `1'b0` | `1'b1` | survived |
| held-out | `b573006c9d78` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:513:53 | constant | `'0` | `'1` | survived |
| held-out | `f8ebedb8e793` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:517:18 | guard | `d_valid` | `1'b1` | survived |
| held-out | `7c200658c3d8` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:693:35 | constant | `0` | `1` | survived |
| held-out | `ca6970ab7a93` | opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv:797:7 | guard | `!` | `(removed)` | survived |
| held-out | `43eb37041e8c` | opentitan/hw/ip/tlul/rtl/tlul_err.sv:57:20 | constant | `1'b0` | `1'b1` | survived |
| held-out | `6e0f876d3cb0` | opentitan/hw/ip/tlul/rtl/tlul_err.sv:58:20 | constant | `1'b0` | `1'b1` | survived |
| held-out | `707f4bd77704` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:292:22 | constant | `1'b0` | `1'b1` | survived |
| held-out | `75795c31568c` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:306:30 | constant | `1'b1` | `1'b0` | survived |
| held-out | `92159b585b60` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:310:17 | guard | `!` | `(removed)` | survived |
| held-out | `c080f77cf138` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:310:17 | guard | `!rdback_chk_ok` | `1'b1` | survived |
| held-out | `551f1d743db4` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:320:71 | guard | `!error_i` | `1'b1` | survived |
| held-out | `0bbe4628084f` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:324:28 | constant | `1'b1` | `1'b0` | survived |
| held-out | `aad036237c54` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:328:15 | guard | `!` | `(removed)` | survived |
| held-out | `3757cf881fc7` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:328:37 | guard | `!` | `(removed)` | survived |
| held-out | `53f7ea32d0a6` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:373:24 | constant | `1'b1` | `1'b0` | survived |
| held-out | `ae3a0f965031` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:377:15 | guard | `sync_fifo_a_size_outputs.pending_txn_cnt == PendingTxnCntW'(1)` | `1'b1` | survived |
| held-out | `a64dea91226a` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:383:17 | guard | `d_ack` | `1'b1` | survived |
| held-out | `4df9f73caa8b` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:411:30 | relational | `==` | `!=` | survived |
| held-out | `6c3d0d732846` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:431:33 | constant | `0` | `1` | survived |
| held-out | `6933392c7d47` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:433:28 | constant | `1'b1` | `1'b0` | survived |
| held-out | `dff7c0b1e78c` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:473:30 | relational | `==` | `!=` | survived |
| held-out | `ba8a7780c71f` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:493:28 | constant | `1'b1` | `1'b0` | survived |
| held-out | `5f453920f1b4` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:498:24 | constant | `1'b1` | `1'b0` | survived |
| held-out | `e1eb4cbb6142` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:505:17 | guard | `d_ack` | `1'b1` | survived |
| held-out | `7efb567c813f` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:523:24 | constant | `1'b1` | `1'b0` | survived |
| held-out | `1bb779968c1b` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:536:26 | constant | `1'b1` | `1'b0` | survived |
| held-out | `38934d440552` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:660:17 | constant | `1'b1` | `1'b0` | survived |
| held-out | `e8f12bdc14c6` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:686:11 | guard | `sram_d_ack` | `1'b1` | survived |
| held-out | `43237ad53a8c` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:743:23 | bitwise | `\|` | `&` | survived |
| held-out | `d6e8726f9c5e` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:750:23 | bitwise | `\|` | `&` | survived |
| held-out | `cbc0fa930494` | opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv:910:65 | bitwise | `\|` | `&` | survived |

Split by seed and a secret salt (seed 20261223). 449 mutants generated, 260 drawn, 7 did not elaborate and 72 gave the netlist of the design; these are not counted.

- Tuning bank: `5701c958f9437d6afa3ba32f1578a3093e176b8f4290772f5b97851cf7e3f7d0`
- Held-out bank: `eb43e863af048269d206096ae0561d3b00b6fd3b9a5b8ca5d8a4c47b67e315a9`

## Assumptions

- rst_ni is active (low) in the first cycle (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
| `env/sram_env.sv` | `33abc29c5771ab36eec7ed5c3ef713d427c7b59be2d9292ad9d0d306613a6074` |
| `lemma.yaml` | `124ed1459237ea4265820d97815706c73c83c1fb365ae044f907caeaf22cff2c` |
| `lemma_proposal.sv` | `f6a5bbcbe634968040264724722603798ab1e86558b47b0ac3dcfaaf4140dde4` |
| `opentitan/hw/ip/prim/rtl/prim_assert.sv` | `d717d5dbcba3b5aa8a731ef9f8af18b036b49edef282f0a43a51f5ad2dd9bb40` |
| `opentitan/hw/ip/prim/rtl/prim_assert_dummy_macros.svh` | `cac4a930105da662547de873f0b80246074fb22df9a398663e1c8ac3e7998218` |
| `opentitan/hw/ip/prim/rtl/prim_assert_sec_cm.svh` | `25db89fe5f250c1bcbd808d0b4808206b9e85ac337b26e4ebb23f2ad569e1a13` |
| `opentitan/hw/ip/prim/rtl/prim_count.sv` | `d1004b35b275b79e45325e475f9570342e557d562ae66f8d332ea7f69a1c215a` |
| `opentitan/hw/ip/prim/rtl/prim_count_pkg.sv` | `8e465ed25b7d59f29faf0f315243a774cf0e50d178ec2068d8c71983cb2f18df` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_assert.svh` | `4d695096c6582de1e723474e06ca002d3aa2cc87f85e9ffd25bb8c8275ff6118` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv` | `2655befe56a70ee672c2f1259a82ef2beb2adf429ed0405bcf26bea7c4de3630` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_sync_cnt.sv` | `33b87939c31a6d71ccd2fe005e5a5dcaaeb343990f9425568cb8686def9f4fb7` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_sync_redundant.sv` | `82bbc2bb3a0cc101114c7894f4c8c4ccc2a28e40f77a567d99188060ea41557e` |
| `opentitan/hw/ip/prim/rtl/prim_flop_macros.sv` | `2e8e6c2ee484899ae5d0020eaf0c9732c31537c60c30cb2a0a0acd2e92baee03` |
| `opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv` | `11a2f1a16ddaf750d859c95e07fc48c54743fe6ad3b5c5eabe2e14a51d9fb1af` |
| `opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv` | `c413cad04e3ce83cb8e3987d026b4776ed6537e123751fe20beccfd87241daf0` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv` | `04359a3170300c16bd8da489025f8bf9e9a47057097154bad4a58b0c3dc95ce3` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv` | `e509c07a2bff0940e9472c9d81662e5bb5d2bd38e1f1eb085333669cc6fce88c` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv` | `620150185cf885b5b9fe990e07d8ec963d604b8fef13144514ef97d88811d44a` |
| `opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv` | `161e803ff13c84ce5ceedfe020491481f7f37dd4c65e5de98f68c78d1f1d59bf` |
| `opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv` | `150ef0ca05e835a1b46ba96f4eeacf315395e018869f7a44d1f506ecba546e57` |
| `opentitan/hw/ip/prim/rtl/prim_sparse_fsm_flop.sv` | `7c9fdf97523bb5eac16f0d219668811a790c2b5bc591660340e75b1cf429d11f` |
| `opentitan/hw/ip/prim/rtl/prim_util_pkg.sv` | `12ec73502dc8115cf1e6051f10cba6fc73259f066581722d9d895d1e634676b2` |
| `opentitan/hw/ip/prim_generic/rtl/prim_buf.sv` | `4eab11951a0016aa912b65f74c37334ad106a72b768cd6df37374c2fd5c83e9e` |
| `opentitan/hw/ip/prim_generic/rtl/prim_flop.sv` | `fb37474bc9fd82e648f7fda5f935d83f0f9269fe9193e82a8d47e458151460a8` |
| `opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv` | `0750fd1495da66ade853c62d8815e5d378f928db24dac9a0b0344195227d40a0` |
| `opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv` | `1b56b9fca7e0b8643110622f6e9d5e6d8bb263bec923a5836748ba3b6f7f76ad` |
| `opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv` | `0df25d94c03bef617e6ef309375c2d40cbc27719a0696fb1119ca53c3a68d2cb` |
| `opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv` | `28567bc5483eddcf20b51890bc82497f32728b6a46b134a43c01f7180a14c7a9` |
| `opentitan/hw/ip/tlul/rtl/tlul_err.sv` | `850cefc36e1a5c6f78161b8bf04786dc72138336a48edaf5ca92242690294462` |
| `opentitan/hw/ip/tlul/rtl/tlul_pkg.sv` | `a26274dd17824645eedac5160e01ed2ab422e04daefcde2306b167ee65c9833c` |
| `opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv` | `673bce2f23ef8e60f95f96f14bb3a71de6e88d788e12f0b3e89bc7125ed7e145` |
| `opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv` | `2342f6daade7bd959468e72320e589f9d5c71463c2290cdb3f699b475d5d565a` |
| `opentitan/hw/top_earlgrey/rtl/top_pkg.sv` | `5f8a0e366b9e6f300dc58552e693342173b4e0a716221b583a2a55550785b55f` |

## Hand-over files

| File in `export/` | SHA-256 |
| --- | --- |
| `bind_sva.sv` | `c72a9630d9ddc2810dea46b4f62de2b31bc7f3e5fa47a38385ef6d6096695f55` |
| `jasper_import.tcl` | `4f6564dd15aa7b5f291bda25f2631b809457c0a614645d82738026203c9e9e48` |
| `questa_formal_import.tcl` | `d7f0acaaa0771c058426d5a9812ceb1022a7ec504e7a754e29553f89fa2691a6` |

Checked for portability as source text. Not run in a commercial tool.

## Tools

| Tool | Version |
| --- | --- |
| bitwuzla | 0.9.1 |
| lemma-gate | 0.2.0 |
| sby | SBY v0.71-7-gb21f778 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/target/bin/aarch64-apple-darwin25.5-clang++ 21.1.8) |
| z3 | Z3 version 4.15.5 - 64 bit |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module tlul_adapter_sram -DSYNTHESIS -GByteAccess=1 -GCmdIntgCheck=1 -GEnableDataIntgGen=0 -GEnableDataIntgPt=1 -GEnableReadback=0 -GEnableRmwIntgChk=1 -GEnableRspIntgGen=1 -GOutstanding=2 -GSecFifoPtr=1 -Iopentitan/hw/ip/prim/rtl -Wall -Wno-PINCONNECTEMPTY -Wno-UNUSEDPARAM -Wno-UNUSEDSIGNAL opentitan/hw/ip/prim/rtl/prim_util_pkg.sv opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv opentitan/hw/ip/prim/rtl/prim_count_pkg.sv opentitan/hw/top_earlgrey/rtl/top_pkg.sv opentitan/hw/ip/tlul/rtl/tlul_pkg.sv opentitan/hw/ip/prim/rtl/prim_count.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync_cnt.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync_redundant.sv opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv opentitan/hw/ip/prim/rtl/prim_sparse_fsm_flop.sv opentitan/hw/ip/prim_generic/rtl/prim_buf.sv opentitan/hw/ip/prim_generic/rtl/prim_flop.sv opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv opentitan/hw/ip/tlul/rtl/tlul_err.sv opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module tlul_adapter_sram -DSYNTHESIS -GByteAccess=1 -GCmdIntgCheck=1 -GEnableDataIntgGen=0 -GEnableDataIntgPt=1 -GEnableReadback=0 -GEnableRmwIntgChk=1 -GEnableRspIntgGen=1 -GOutstanding=2 -GSecFifoPtr=1 -Iopentitan/hw/ip/prim/rtl --assert -Wno-fatal opentitan/hw/ip/prim/rtl/prim_util_pkg.sv opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv opentitan/hw/ip/prim/rtl/prim_count_pkg.sv opentitan/hw/top_earlgrey/rtl/top_pkg.sv opentitan/hw/ip/tlul/rtl/tlul_pkg.sv opentitan/hw/ip/prim/rtl/prim_count.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync_cnt.sv opentitan/hw/ip/prim/rtl/prim_fifo_sync_redundant.sv opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv opentitan/hw/ip/prim/rtl/prim_sparse_fsm_flop.sv opentitan/hw/ip/prim_generic/rtl/prim_buf.sv opentitan/hw/ip/prim_generic/rtl/prim_flop.sv opentitan/hw/ip/tlul/rtl/tlul_adapter_sram.sv opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv opentitan/hw/ip/tlul/rtl/tlul_err.sv opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv opentitan/hw/ip/tlul/rtl/tlul_sram_byte.sv env/sram_env.sv <output directory>/proposal/lemma_proposal.sv` |
| golden bmc | output directory | `sby -f golden_bmc.sby` |
| golden prove | output directory | `sby -f golden_prove.sby` |
| golden cover | output directory | `sby -f golden_cover.sby` |
| one mutant | output directory | `sby -f mutants/<id>.sby` |

## Limits

- BMC and mutant grading are bounded by formal.depth. A mutant that fails only later counts as survived.
- Equivalent mutants are not detected. They count as survived, so they can only lower a kill rate.
- A kill rate measures these operators on this RTL. It is not a proof that the assertions are complete.
- Asynchronous resets are modelled as synchronous (the SBY default), with one clock.
- The portability check reads the source against IEEE 1800. No commercial tool was run.
- A port-only check shows that the SVA uses no internal signal. It does not show that its author did not read the RTL.
- The digest shows that the content is unchanged. It is not a signature and does not show who made it.
