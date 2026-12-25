# lemma-gate report: `cc_cdc_fifo_gray`

**Verdict: FAIL**

- Attestation SHA-256: `77154dd3a147095af93c93e24a03032f00427514da8031c3e37670442af9039d`
- Cross-host SHA-256: `7ad6828703d9c5c84cb21635eb20bc258f4b52aba92ffd20a942144164c8fe11`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 0 message(s), waived: DECLFILENAME, UNUSEDSIGNAL, GENUNNAMED |
| SVA portability | PASS | 1 finding(s) |
| Golden soundness | PASS | 9 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 10/10 covers and triggers reached |
| Tuning kill rate | PASS | raw 24/28 = 85.71%; effective 24/25 = 96.00% (threshold 90.00% on effective) |
| Held-out kill rate | FAIL | raw 14/17 = 82.35%; effective 14/17 = 82.35% (threshold 90.00% on effective) |

## Findings

- warning initial-state sva/cc_cdc_fifo_gray_sva.sv:25: formal tools start from the reset state; this initial value may be ignored
- mutation: held_out effective kill rate 82.35% is below 90.00%

## Mutants that were not killed

| Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 28 | 24 | 3 | 1 | 0 | 85.71% | 96.00% |
| held-out | 17 | 14 | 0 | 3 | 0 | 82.35% | 82.35% |

### Strict coverage

Every mutant of these classes was examined, and every one that can be graded was graded. Not gradable: it does not elaborate, changes nothing, or is the same circuit as another mutant.

| Fault class | Generated | Outside the cone | Not gradable | Graded | Killed | Proven equivalent | Gaps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cwe_1262_lock_bypass | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| cwe_1271_reset_leak | 1 | 0 | 0 | 1 | 1 | 0 | 0 |
| cwe_1280_access_guard | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| temporal | 3 | 0 | 0 | 3 | 3 | 0 | 0 |

### By fault class

| Fault class | Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 25 | 21 | 3 | 1 | 0 | 84.00% | 95.45% |
| operator | held-out | 16 | 13 | 0 | 3 | 0 | 81.25% | 81.25% |
| temporal | tuning | 2 | 2 | 0 | 0 | 0 | 100.00% | 100.00% |
| temporal | held-out | 1 | 1 | 0 | 0 | 0 | 100.00% | 100.00% |
| cwe_1271_reset_leak | tuning | 1 | 1 | 0 | 0 | 0 | 100.00% | 100.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class |
| --- | --- | --- | --- | --- | --- | --- |
| tuning | `646a842e29e4` | pulp/common_cells/src/cc_spill_register_flushable.sv:60:43 | guard | `(!flush_i)` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `e5a2f004c793` | pulp/common_cells/src/cc_spill_register_flushable.sv:66:46 | guard | `(!flush_i)` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `49544957b4b7` | pulp/common_cells/src/cc_spill_register_flushable.sv:67:23 | guard | `b_full_q` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `87d77d28fe8c` | pulp/common_cells/src/cc_spill_register_flushable.sv:72:32 | guard | `\|\|` | `&&` | SURVIVED_REAL |
| held-out | `720bdb645460` | pulp/common_cells/src/cc_binary_to_gray.sv:23:21 | constant | `1'b0` | `1'b1` | SURVIVED_REAL |
| held-out | `df596b953edf` | pulp/common_cells/src/cc_spill_register_flushable.sv:37:7 | guard | `Bypass` | `1'b1` | SURVIVED_REAL |
| held-out | `5b0cfc7a526e` | pulp/tech_cells_generic/src/rtl/tc_sync.sv:38:34 | constant | `1` | `2` | SURVIVED_REAL |

Split by public seed (seed 1). 54 mutants generated, 54 drawn, 9 did not elaborate and 0 gave the netlist of the design; these are not counted. 0 gave the netlist of another mutant.

- Tuning bank: `fea1d0db019a4087c0f5cc18e4353230d6417e35011ad0b6461539057cef154f`
- Held-out bank: `0dc22f3adaa3e0e3a1026222364fcf6f874932598b2a75a357a7b0e47cd47756`

Equivalence check: miter of all outputs, unbounded proof with abc pdr. Outputs are compared at each rising edge of a clock..
- Assumes: the assume properties of the SVA files, on the design side only.
- Assumes: every reset is active until each clock has risen once.
- Assumes: both circuits power up in the same, arbitrary state.

## Assurance of the assertions that pass

| Question | Result | Detail |
| --- | --- | --- |
| Assertions without a kill | 1 of 9 | 38 killed faults, each run against all assertions |
| Assertions with a dead clause | 0 of 9 | 0 of 11 clauses |
| Assumptions that hide something | 0 of 2 | each one taken out once |

| Finding | Name | Location | What was seen |
| --- | --- | --- | --- |
| Zero kills | `a_dst_reset` | sva/cc_cdc_fifo_gray_sva.sv:62 | notices none of the 38 faults that the suite kills |

| Assertion | Trigger | Kills | Clauses checked | Dead |
| --- | --- | --- | --- | --- |
| `a_no_underflow` | reached | 21 | 1 | 0 |
| `a_no_overflow` | always | 23 | 1 | 0 |
| `a_data` | reached | 31 (4 by it alone) | 1 | 0 |
| `a_dst_hold` | reached | 11 | 2 | 0 |
| `a_src_ready_hold` | reached | 8 | 2 | 0 |
| `a_dst_reset` | reached | 0 | 0 | 0 |
| `a_src_reset` | reached | 2 | 0 | 0 |
| `a_dst_sees_item` | reached | 23 (3 by it alone) | 2 | 0 |
| `a_src_sees_room` | reached | 24 | 2 | 0 |

| Assumption | Location | Assertions that fail without it |
| --- | --- | --- |
| `m_no_warm_reset_src` | sva/cc_cdc_fifo_gray_sva.sv:44 | a_data, a_no_overflow, a_no_underflow, a_src_ready_hold, a_src_sees_room |
| `m_no_warm_reset_dst` | sva/cc_cdc_fifo_gray_sva.sv:45 | a_data, a_dst_sees_item, a_no_overflow, a_src_ready_hold |

- A dead clause is one without which an unbounded proof still succeeds. A clause that is needed has a counterexample.
- What can be reached, what rests on an assumption and what an assertion notices is checked up to formal.depth steps. A case that happens only later counts as one that does not happen.
- An assertion in an RTL file in which no fault is planted belongs to a library cell. It runs and can notice a fault, and it is not audited.
- An assertion without a kill notices none of the faults that were graded. Another fault may still break it.

## Assumptions

- active until every clock has risen once: src_rst_ni (low), dst_rst_ni (low) (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
| `lemma.yaml` | `61e497dcdfff6ff20d4604d14b27b74a312bc2ba4cbba4377f95fcf1d9955ef4` |
| `pulp/common_cells/include/common_cells/assertions.svh` | `e9606c554d2562f2d282455a676503dd14655da51774c7069ee59773061b4a31` |
| `pulp/common_cells/include/common_cells/deprecated/registers.svh` | `be67e5fa153d49da2c35cba286fedc94bbdde8d873bd2c6d3a58f3b78b4d1754` |
| `pulp/common_cells/include/common_cells/registers.svh` | `cd2133df2638447e7d55e4b3b16e4e856cb21d53bea03b35985f31abfecaa868` |
| `pulp/common_cells/src/cc_binary_to_gray.sv` | `1194d14306408bc594cafb3a0c2f5af557644465b661ce3b6738d9f35923d79c` |
| `pulp/common_cells/src/cc_cdc_fifo_gray.sv` | `d3957e376134fa3020f45edc9573fdae10f504167ebc7d6aadf71fbd7474680a` |
| `pulp/common_cells/src/cc_gray_to_binary.sv` | `af6ea8c7bccc71783330e3f251f91bffb00ce8ec17e7546c9e7b5cbb7535674d` |
| `pulp/common_cells/src/cc_spill_register.sv` | `9fa980c80e230330d8ac7ef3af35bcec60014fd81a43f7adaf2ce3e6a4666094` |
| `pulp/common_cells/src/cc_spill_register_flushable.sv` | `734e199551750b46f0da373d6d8c70f13c84db24e8d61e06146717219e155f9b` |
| `pulp/tech_cells_generic/src/rtl/tc_sync.sv` | `4e5155a2a8b3794ce9a9dc8220669b4ac28fa9155f29e1eb9cb198bf1a6aa416` |
| `sva/cc_cdc_fifo_gray_sva.sv` | `1756ba6987491603f50e58c3184bc2f379763ba99c2cc650b9d097a634081352` |

## Hand-over files

| File in `export/` | SHA-256 |
| --- | --- |
| `bind_sva.sv` | `1af4a5712d566f95b23958ea3ef39f366828091e8eff099118584c952930058d` |
| `jasper_import.tcl` | `89f985d13e4c22ad8fda8bb35b7190f362fd6b4243d12456c75000748a29b7eb` |
| `questa_formal_import.tcl` | `5cb0bc169f70cc14fc0fd56b1a03ff0395b4b7b43bf1ca39c7d24f71de0cd618` |

Checked for portability as source text. Not run in a commercial tool.

## Tools

| Tool | Version |
| --- | --- |
| bitwuzla | 0.9.1 |
| lemma-gate | 0.8.0 |
| sby | SBY v0.71-7-gb21f778 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/target/bin/aarch64-apple-darwin25.5-clang++ 21.1.8) |
| z3 | Z3 version 4.15.5 - 64 bit |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module cc_cdc_fifo_gray -DCOMMON_CELLS_ASSERTS_OFF -DSYNTHESIS -GLogDepth=1 -GWidth=2 -Ipulp/common_cells/include -Ipulp/common_cells/include/common_cells -Ipulp/common_cells/include/common_cells/deprecated -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-GENUNNAMED pulp/tech_cells_generic/src/rtl/tc_sync.sv pulp/common_cells/src/cc_gray_to_binary.sv pulp/common_cells/src/cc_binary_to_gray.sv pulp/common_cells/src/cc_spill_register_flushable.sv pulp/common_cells/src/cc_spill_register.sv pulp/common_cells/src/cc_cdc_fifo_gray.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module cc_cdc_fifo_gray -DCOMMON_CELLS_ASSERTS_OFF -DSYNTHESIS -GLogDepth=1 -GWidth=2 -Ipulp/common_cells/include -Ipulp/common_cells/include/common_cells -Ipulp/common_cells/include/common_cells/deprecated --assert -Wno-fatal pulp/tech_cells_generic/src/rtl/tc_sync.sv pulp/common_cells/src/cc_gray_to_binary.sv pulp/common_cells/src/cc_binary_to_gray.sv pulp/common_cells/src/cc_spill_register_flushable.sv pulp/common_cells/src/cc_spill_register.sv pulp/common_cells/src/cc_cdc_fifo_gray.sv <output directory>/suite/sva/cc_cdc_fifo_gray_sva.sv` |
| golden bmc | output directory | `sby -f golden_bmc.sby` |
| golden prove | output directory | `sby -f golden_prove.sby` |
| golden cover | output directory | `sby -f golden_cover.sby` |
| one mutant | output directory | `sby -f mutants/<id>.sby` |

## Limits

- BMC and mutant grading are bounded by formal.depth. A mutant that fails only later counts as survived.
- PROVEN_EQUIVALENT rests on an unbounded proof under the assumptions listed with it. The effective kill rate leaves these mutants out and the raw kill rate counts them. A mutant that is undecided counts as a gap in both.
- A kill rate measures these operators on this RTL. It is not a proof that the assertions are complete.
- Every clock can rise in any step of the model, so all ratios and phases of the clocks are covered, and asynchronous resets act at once. formal.depth counts these steps, and one period of a clock takes at least two. Metastability is not modelled: this is no structural CDC check and says nothing about timing constraints.
- The portability check reads the source against IEEE 1800. No commercial tool was run.
- A port-only check shows that the SVA uses no internal signal. It does not show that its author did not read the RTL.
- The digest shows that the content is unchanged. It is not a signature and does not show who made it.
- Strict coverage means that every mutant which lemma-gate makes for these classes was graded and none was sampled. It does not mean that every weakness of that kind was tried: locks, enables and checks are found by their names.
