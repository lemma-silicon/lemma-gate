# lemma-gate report: `cc_cdc_fifo_gray`

**Disposition: Review required** (lvef-2.0)

A criterion is not met, and nothing that is unfinished or undecided could change that.

_This record supports an engineering decision. It does not say that the design, the block or the silicon is correct, complete or ready for release, and it replaces no sign-off._

**Verdict: FAIL**

- Attestation SHA-256: `54cfce24bccf04ec5c6926b7343a662d4dddb5601a734b7ad832f6e6b1e6115e`
- Cross-host SHA-256: `f7a8a96b0fa8cd463dd1cbef7e2065b13e9d01637016039f145bcb47a19faeb4`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 0 message(s), waived: DECLFILENAME, UNUSEDSIGNAL, GENUNNAMED |
| SVA portability | PASS | 1 finding(s) |
| Golden soundness | PASS | 9 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 10/10 covers and triggers reached |
| Tuning kill rate | FAIL | raw 25/32 = 78.12%; effective 25/29 = 86.21%; certified 25/29 = 86.21% (threshold 90.00% on certified) |
| Held-out kill rate | PASS | raw 19/20 = 95.00%; effective 19/19 = 100.00%; certified 19/19 = 100.00% (threshold 90.00% on certified) |

## Assessment dimensions

| Dimension | Value | Detail |
| --- | --- | --- |
| Assertion effectiveness, held-out | certified 19/19 = 100.00%; effective 19/19 = 100.00%; raw 19/20 = 95.00% | every fault that can be graded |
| Minimal set, held-out | 9/9 = 100.00% | 9 elements stand for 19 faults: whoever notices these notices the others too |
| Assertion effectiveness, tuning | certified 25/29 = 86.21%; effective 25/29 = 86.21%; raw 25/32 = 78.12% | every fault that can be graded |
| Minimal set, tuning | 12/13 = 92.31% | 13 elements stand for 29 faults: whoever notices these notices the others too |
| Registers that influence an assertion | 15 of 15, 100 % | inverted one at a time; 0 more are read by an assertion, 0 by none |
| Outputs that influence an assertion | 3 of 3, 100 % | inverted one at a time; 0 more are read by an assertion, 0 by none |
| Assessment completeness | 100 % | 52 of 52 fault checks ended |
| Classification certainty | 100 % | 52 conclusive, 0 undecided, of 52 |
| Catalogue scope | 52 completed, 11 excluded, 0 unsupported, 0 inconclusive | of 63 faults made; unsupported are statements |
| Reproducibility status | NOT_REPLAYED | The run was not repeated. Every input is named with its SHA-256 and every tool with its version. The inputs are in no git commit. |
| Assessment mode | PREDECLARED_HOLDOUT | The held-out set has the hash that the policy declares, and a secret salt chose it. That the declaration is older than the run is shown by the history of the config, not here. |

Brackets: exact 95 % interval of a sample. A census has none, because nothing is estimated. The lower bounds of both splits hold together with 95 %. There is no total score.

The catalogue holds the faults that the operators of lemma-gate make in the named files under these settings. It is no list of the faults that the design can have, and nothing is claimed about a fault outside of it.

## Acceptance criteria

Policy profile milestone, version 1, unchanged. Its name here: cdc-fifo-gray-certified, version 1.

| Criterion | Set by | Result | Measured |
| --- | --- | --- | --- |
| the RTL and the assertions elaborate, without a lint or portability finding | method | MET | no finding |
| every assertion has an unbounded proof on the design | method | MET | all of them |
| every cover and every trigger is reached | method | MET | all of them |
| held-out certified kill rate of at least 90 %, and for a sample its lower bound too (95 % for both splits together) | policy | MET | 19 of 19, all that can be graded |
| tuning certified kill rate of at least 90 %, and for a sample its lower bound too (95 % for both splits together) | policy | NOT_MET | 25 of 29, all that can be graded; tuning certified kill rate 86.21% is below 90.00% |
| at least 95 % of the declared fault checks ended | policy | MET | 52 of 52, 100 % |
| at least 95 % of the graded faults have a conclusive class | policy | MET | 52 of 52, 100 % |
| the held-out set was declared before the run and hidden | policy | MET | The held-out set has the hash that the policy declares, and a secret salt chose it. That the declaration is older than the run is shown by the history of the config, not here. |

Open points, which a person has to accept or close:

- [advisory] 4 open faults of the classes that the policy does not name
- [advisory] 1 finding about the assertions that pass: 1 zero_kill

## Engineering Action Plan

| Priority | Observation | Recommended Action | Owner Role | Closure Evidence |
| --- | --- | --- | --- | --- |
| P1 | Too few faults are noticed: 25 of 29, all that can be graded; tuning certified kill rate 86.21% is below 90.00%. | Close the open faults below, first those of security and timing. Then grade with a new seed or salt. | Verification engineer | The criterion tuning_effectiveness is MET in a new record. |
| P3 | 1 finding about the assertions that pass: 1 zero_kill. | Take the stronger property that the report proposes, or note why the assertion stays as it is. | Verification engineer | The finding is gone in a new record, or its acceptance is signed. |
| P3 | Part select fault at pulp/tech_cells_generic/src/rtl/tc_sync.sv:38 goes unnoticed: Stages-1 → (Stages-1) - 1. A slice or an index that is one off would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault ec6fbd7bdfe6 is KILLED in a new record, or its acceptance is signed. |
| P3 | Concatenation fault at pulp/tech_cells_generic/src/rtl/tc_sync.sv:34 goes unnoticed: reg_q[Stages-2:0], serial_i → serial_i, reg_q[Stages-2:0]. Two parts of a concatenation swapped would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 142648191862 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at pulp/common_cells/src/cc_binary_to_gray.sv:23 goes unnoticed: 1'b0 → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault c231afb8de10 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at pulp/common_cells/src/cc_spill_register_flushable.sv:72 goes unnoticed: \|\| → &&. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 740f77016baa is KILLED in a new record, or its acceptance is signed. |

_This record supports an engineering decision. It does not say that the design, the block or the silicon is correct, complete or ready for release, and it replaces no sign-off._

## Design scale and telemetry

| What | Value |
| --- | --- |
| Modules / instances | 12 / 19 |
| Yosys cells (word-level, not gates) | 48 |
| Flip-flop bits / memory bits | 22 / 0 |
| Port bits | 12 |
| Mutants in one netlist | 55, and 8 elaborated alone |
| Killed in the simulation | 44 of 52 graded (84.6%), 8 left for the proofs |
| Stimulus | 103 episodes, 8614 cycles |
| Simulated cycles in all | 577138 |
| Peak memory of one tool process | 246.4 MB |
| Solver job p50 / p95 / max | 1.1 / 17.63 / 31.78 s |
| Mutants graded per minute | 64.9 |
| Wall time | 128.6 s with 3 worker(s) |

## Findings

- warning initial-state sva/cc_cdc_fifo_gray_sva.sv:25: formal tools start from the reset state; this initial value may be ignored
- mutation: tuning certified kill rate 86.21% is below 90.00%

## Mutants that were not killed

| Split | Mutants | Killed | Of these in simulation | Of these only after the depth | Equivalent to the design | Masked by assumptions | Excused by the protocol | Certified escapes | Undecided | Raw kill rate | Certified kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 32 | 25 | 25 | 0 | 3 | 0 | 0 | 4 | 0 | 78.12% | 86.21% | 86.21% |
| held-out | 20 | 19 | 19 | 0 | 1 | 0 | 0 | 0 | 0 | 95.00% | 100.00% | 100.00% |

- Every fault that can be graded was graded, so the rate has no sampling error.

### By fault class

| Fault class | Split | Mutants | Killed | Of these in simulation | Of these only after the depth | Equivalent to the design | Masked by assumptions | Excused by the protocol | Certified escapes | Undecided | Raw kill rate | Certified kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 24 | 19 | 19 | 0 | 3 | 0 | 0 | 2 | 0 | 79.17% | 90.48% | 90.48% |
| operator | held-out | 15 | 15 | 15 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| temporal | tuning | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| temporal | held-out | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| cwe_1271_reset_leak | held-out | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| part_select | tuning | 3 | 2 | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 66.67% | 66.67% | 66.67% |
| part_select | held-out | 3 | 2 | 2 | 0 | 1 | 0 | 0 | 0 | 0 | 66.67% | 100.00% | 100.00% |
| ternary_mux | tuning | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| concat_reorder | tuning | 2 | 1 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 50.00% | 50.00% | 50.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class | Because |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | `c231afb8de10` | pulp/common_cells/src/cc_binary_to_gray.sv:23:21 | constant | `1'b0` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `47202da825b5` | pulp/common_cells/src/cc_spill_register_flushable.sv:60:44 | guard | `!flush_i` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `2696ff86c00c` | pulp/common_cells/src/cc_spill_register_flushable.sv:66:47 | guard | `!flush_i` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `4b42de40b0c8` | pulp/common_cells/src/cc_spill_register_flushable.sv:67:23 | guard | `b_full_q` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `740f77016baa` | pulp/common_cells/src/cc_spill_register_flushable.sv:72:32 | guard | `\|\|` | `&&` | CERTIFIED_ESCAPE | `an output differs in cycle 11, and no assertion fails at any depth` |
| tuning | `142648191862` | pulp/tech_cells_generic/src/rtl/tc_sync.sv:34:17 | operands_swapped | `reg_q[Stages-2:0], serial_i` | `serial_i, reg_q[Stages-2:0]` | CERTIFIED_ESCAPE | `an output differs in cycle 7, and no assertion fails at any depth` |
| tuning | `ec6fbd7bdfe6` | pulp/tech_cells_generic/src/rtl/tc_sync.sv:38:27 | index_off | `Stages-1` | `(Stages-1) - 1` | CERTIFIED_ESCAPE | `an output differs in cycle 7, and no assertion fails at any depth` |
| held-out | `c2629d699302` | pulp/common_cells/src/cc_binary_to_gray.sv:24:32 | range_shorter | `Width:1` | `(Width) - 1:1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |

Split by seed and a secret salt (seed 20261227). 63 mutants generated, 63 drawn, 8 did not elaborate and 0 gave the netlist of the design; these are not counted. 3 gave the netlist of another mutant.

- Tuning bank: `2c67c3b05a063acfb962d6ff6224b2afa313f718486c39f4d37c2f98f49953f0`
- Held-out bank: `ef2fd6223f04d8bd0719a25a4c11e2443229e7b8932c20a9502751af5e5d3fb3`

Effort budget of each proof: `smtbmc bitwuzla`; `abc pdr -l -F 400 -C 200000`, with k-induction up to 24 cycles. The wall clock decides no class.
Equivalence check: structural comparison and one induction step on the netlists after opt and opt_clean, then a miter of all outputs, first without any assume property and then with those of the suite; every proof is unbounded Outputs are compared at each rising edge of a clock..
- Assumes: reset is active in the first cycle, if the config names a reset.
- Assumes: both circuits power up in the same, arbitrary state.
- Assumes: PROVEN_EQUIVALENT_DESIGN uses no assume property of a user, and only this class leaves the denominator of the certified kill rate.
- Assumes: ASSUMPTION_MASKED also uses the assume properties, on the design side only, and names those that hide the fault.

## Assurance of the assertions that pass

| Question | Result | Detail |
| --- | --- | --- |
| Assertions without a kill | 1 of 9 | 44 killed faults, each run against all assertions |
| Assertions with a dead clause | 0 of 9 | 0 of 11 clauses |
| Assumptions that hide something | 0 of 2 | each one taken out once |

| Finding | Name | Location | What was seen |
| --- | --- | --- | --- |
| Zero kills | `a_dst_reset` | sva/cc_cdc_fifo_gray_sva.sv:62 | notices none of the 44 faults that the suite kills |

| Assertion | Trigger | Kills | Clauses checked | Dead |
| --- | --- | --- | --- | --- |
| `a_no_underflow` | reached | 23 | 1 | 0 |
| `a_no_overflow` | always | 26 | 1 | 0 |
| `a_data` | reached | 36 (5 by it alone) | 1 | 0 |
| `a_dst_hold` | reached | 12 | 2 | 0 |
| `a_src_ready_hold` | reached | 8 | 2 | 0 |
| `a_dst_reset` | reached | 0 | 0 | 0 |
| `a_src_reset` | reached | 2 | 0 | 0 |
| `a_dst_sees_item` | reached | 28 (4 by it alone) | 2 | 0 |
| `a_src_sees_room` | reached | 24 | 2 | 0 |

| Assumption | Location | Assertions that fail without it |
| --- | --- | --- |
| `m_no_warm_reset_src` | sva/cc_cdc_fifo_gray_sva.sv:44 | a_data, a_no_overflow, a_no_underflow, a_src_ready_hold, a_src_sees_room |
| `m_no_warm_reset_dst` | sva/cc_cdc_fifo_gray_sva.sv:45 | a_data, a_dst_sees_item, a_no_overflow, a_src_ready_hold |

- A dead clause is one without which an unbounded proof still succeeds. A clause that is needed has a counterexample.
- What can be reached, what rests on an assumption and what an assertion notices is checked up to formal.depth steps. A case that happens only later counts as one that does not happen.
- An assertion in an RTL file in which no fault is planted belongs to a library cell. It runs and can notice a fault, and it is not audited.
- An assertion without a kill notices none of the faults that were graded. Another fault may still break it.

## Assertions that may repeat the RTL

Nobody looked for assertions that repeat the RTL: a design with several clocks is not looked at.

## Stage 0: the design after elaboration

10 ports and 3 parameters, read from slang. attestation.json has each one with its width and its line.

| Rule | Subject | Decision | From |
| --- | --- | --- | --- |
| S0-CLOCK | `dst_clk_i` | posedge, one of several clocks: multiclock | pulp/common_cells/src/cc_cdc_fifo_gray.sv:385 |
| S0-CLOCK | `src_clk_i` | posedge, one of several clocks: multiclock | pulp/common_cells/src/cc_cdc_fifo_gray.sv:296 |
| S0-RESET | `dst_rst_ni` | asynchronous, active low | pulp/common_cells/src/cc_cdc_fifo_gray.sv:385 |
| S0-RESET | `src_rst_ni` | asynchronous, active low | pulp/common_cells/src/cc_cdc_fifo_gray.sv:296 |
| S0-CHECKER | `u_sva` | checked with LogDepth = 1, Width = 2 | sva/cc_cdc_fifo_gray_sva.sv:77 |

## Assumptions

- active until every clock has risen once: src_rst_ni (low), dst_rst_ni (low) (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
| `certified/lemma.yaml` | `b17c7f3a10b826b187d489a38f42ea06b9d48f2ce07b60f698574a31376b62b7` |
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
| lemma-gate | 1.0.0 |
| rIC3 | rIC3 1.5.2 |
| sby | SBY v0.71-7-gb21f778 |
| slang | slang version 12.1.0+42710c788 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/target/bin/aarch64-apple-darwin25.5-clang++ 21.1.8) |
| z3 | Z3 version 4.15.5 - 64 bit |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module cc_cdc_fifo_gray -DCOMMON_CELLS_ASSERTS_OFF -DSYNTHESIS -GLogDepth=1 -GWidth=2 -I../pulp/common_cells/include -I../pulp/common_cells/include/common_cells -I../pulp/common_cells/include/common_cells/deprecated -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-GENUNNAMED -Wno-EOFNEWLINE -Wno-MISINDENT ../pulp/tech_cells_generic/src/rtl/tc_sync.sv ../pulp/common_cells/src/cc_gray_to_binary.sv ../pulp/common_cells/src/cc_binary_to_gray.sv ../pulp/common_cells/src/cc_spill_register_flushable.sv ../pulp/common_cells/src/cc_spill_register.sv ../pulp/common_cells/src/cc_cdc_fifo_gray.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module cc_cdc_fifo_gray -DCOMMON_CELLS_ASSERTS_OFF -DSYNTHESIS -GLogDepth=1 -GWidth=2 -I../pulp/common_cells/include -I../pulp/common_cells/include/common_cells -I../pulp/common_cells/include/common_cells/deprecated --assert -Wno-fatal ../pulp/tech_cells_generic/src/rtl/tc_sync.sv ../pulp/common_cells/src/cc_gray_to_binary.sv ../pulp/common_cells/src/cc_binary_to_gray.sv ../pulp/common_cells/src/cc_spill_register_flushable.sv ../pulp/common_cells/src/cc_spill_register.sv ../pulp/common_cells/src/cc_cdc_fifo_gray.sv <output directory>/suite/sva/cc_cdc_fifo_gray_sva.sv` |
| golden bmc | output directory | `sby -f golden_bmc.sby` |
| golden prove | output directory | `sby -f golden_prove.sby` |
| golden cover | output directory | `sby -f golden_cover.sby` |
| one mutant | output directory | `sby -f mutants/<id>.sby` |

## Limits

- The first search on a mutant is bounded by formal.depth. A mutant that it does not kill gets an unbounded proof of the suite within the effort budget. CERTIFIED_ESCAPE says that the assertions cannot fail on it at any depth, and UNDECIDED_EFFORT that the budget was used up.
- The certified kill rate leaves out only what is proven equal to the design with no assume property of a user. Mutants that an assume property hides count as not killed. The effective kill rate leaves those out too, and the raw kill rate counts every mutant.
- A kill rate measures these operators on this RTL. It is not a proof that the assertions are complete.
- Every clock can rise in any step of the model, so all ratios and phases of the clocks are covered, and asynchronous resets act at once. formal.depth counts these steps, and one period of a clock takes at least two. Metastability is not modelled: this is no structural CDC check and says nothing about timing constraints.
- The portability check reads the source against IEEE 1800. No commercial tool was run.
- A port-only check shows that the SVA uses no internal signal. It does not show that its author did not read the RTL.
- The digest shows that the content is unchanged. It is not a signature and does not show who made it.
- The design size is in word-level Yosys cells. These are not gates, and a cell can be a wide adder or multiplexer.
