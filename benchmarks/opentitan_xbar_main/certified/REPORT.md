# lemma-gate report: `xbar_main`

**Disposition: Conditional (1 blocking, 2 advisory)** (lvef-2.0)

Every criterion of the policy is met. The open points need a person who accepts or closes them.

_This record supports an engineering decision. It does not say that the design, the block or the silicon is correct, complete or ready for release, and it replaces no sign-off._

**Verdict: PASS**

- Attestation SHA-256: `d474dbb5eeaa7658e9dded787468e5c175eb511470f001c5983a939b546485df`
- Cross-host SHA-256: `c33298a9881394b20aa48649e99d7a1a26c83713ac3df80931db1490662ebfc5`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 5 message(s), waived: ALWCOMBORDER, PINCONNECTEMPTY, UNUSEDPARAM, UNUSEDSIGNAL, WIDTHEXPAND |
| SVA portability | PASS | 0 finding(s) |
| Port-only SVA | PASS | 0 problem(s) |
| Golden soundness | PASS | 68 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 92/92 covers and triggers reached |
| Tuning kill rate | PASS | raw 539/571 = 94.40%; effective 539/545 = 98.90%; certified 539/545 = 98.90% (threshold 90.00% on certified) |
| Held-out kill rate | PASS | raw 353/380 = 92.89%; effective 353/361 = 97.78%; certified 353/361 = 97.78% (threshold 90.00% on certified) |

## Assessment dimensions

| Dimension | Value | Detail |
| --- | --- | --- |
| Assertion effectiveness, held-out | certified 353/361 = 97.78%; effective 353/361 = 97.78%; raw 353/380 = 92.89% | every fault that can be graded |
| Minimal set, held-out | 148/150 = 98.67% | 150 elements stand for 361 faults: whoever notices these notices the others too |
| Assertion effectiveness, tuning | certified 539/545 = 98.90%; effective 539/545 = 98.90%; raw 539/571 = 94.40% | every fault that can be graded |
| Minimal set, tuning | 197/199 = 99.00% | 199 elements stand for 545 faults: whoever notices these notices the others too |
| Registers that influence an assertion | 569 of 1223, 46.52 % | inverted one at a time; 378 more are read by an assertion, 276 by none |
| Outputs that influence an assertion | 35 of 35, 100 % | inverted one at a time; 0 more are read by an assertion, 0 by none |
| Assessment completeness | 100 % | 951 of 951 fault checks ended |
| Classification certainty | 100 % | 951 conclusive, 0 undecided, of 951 |
| Catalogue scope | 951 completed, 143 excluded, 0 unsupported, 0 inconclusive | of 1094 faults made; unsupported are statements |
| Reproducibility status | NOT_REPLAYED | The run was not repeated. Every input is named with its SHA-256 and every tool with its version. The inputs are in no git commit. |
| Assessment mode | PREDECLARED_HOLDOUT | The held-out set has the hash that the policy declares, and a secret salt chose it. That the declaration is older than the run is shown by the history of the config, not here. |

Brackets: exact 95 % interval of a sample. A census has none, because nothing is estimated. The lower bounds of both splits hold together with 95 %. There is no total score.

The catalogue holds the faults that the operators of lemma-gate make in the named files under these settings. It is no list of the faults that the design can have, and nothing is claimed about a fault outside of it.

## Acceptance criteria

Policy profile milestone, version 1, unchanged. Its name here: xbar-main-certified, version 1.

| Criterion | Set by | Result | Measured |
| --- | --- | --- | --- |
| the RTL and the assertions elaborate, without a lint or portability finding | method | MET | no finding |
| every assertion has an unbounded proof on the design | method | MET | all of them |
| every cover and every trigger is reached | method | MET | all of them |
| held-out certified kill rate of at least 90 %, and for a sample its lower bound too (95 % for both splits together) | policy | MET | 353 of 361, all that can be graded |
| tuning certified kill rate of at least 90 %, and for a sample its lower bound too (95 % for both splits together) | policy | MET | 539 of 545, all that can be graded |
| at least 95 % of the declared fault checks ended | policy | MET | 951 of 951, 100 % |
| at least 95 % of the graded faults have a conclusive class | policy | MET | 951 of 951, 100 % |
| the held-out set was declared before the run and hidden | policy | MET | The held-out set has the hash that the policy declares, and a secret salt chose it. That the declaration is older than the run is shown by the history of the config, not here. |

Open points, which a person has to accept or close:

- [blocking] 5 open faults of the classes that the policy names
- [advisory] 9 open faults of the classes that the policy does not name
- [advisory] 654 outputs and registers that no assertion noticed inverted: tl_sm1_42_us_d2h, tl_sm1_58_us_d2h, tl_sm1_59_us_d2h, tl_sm1_60_us_d2h, tl_sm1_62_us_d2h, tl_sm1_65_us_d2h and 648 more

## Engineering Action Plan

| Priority | Observation | Recommended Action | Owner Role | Closure Evidence |
| --- | --- | --- | --- | --- |
| P1 | CWE-1271 fault at opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:118 goes unnoticed: fifo_rptr_sync_q is not reset. A register could leave reset with a wrong value. | Write a property on the outputs that depend on this line, then grade again. | Security verification engineer | Fault 083070af7ffa and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P1 | CWE-1271 fault at opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:118 goes unnoticed: dev_select_outstanding is not reset. A register could leave reset with a wrong value. | Write a property on the outputs that depend on this line, then grade again. | Security verification engineer | Fault cf3b9a6de69a and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P1 | CWE-1271 fault at opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:91 goes unnoticed: mask is not reset. A register could leave reset with a wrong value. | Write a property on the outputs that depend on this line, then grade again. | Security verification engineer | Fault a10c1ee7b746 is KILLED in a new record, or its acceptance is signed. |
| P3 | 654 outputs and registers that no assertion noticed inverted: tl_sm1_42_us_d2h, tl_sm1_58_us_d2h, tl_sm1_59_us_d2h, tl_sm1_60_us_d2h, tl_sm1_62_us_d2h, tl_sm1_65_us_d2h and 648 more. | Assert something about each one, or note why no assertion has to see it. | Verification engineer | state_and_output_coverage counts it as observed in a new record. |
| P3 | Operator fault at opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:95 goes unnoticed: valid_o → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault acd2a0b33498 and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:92 goes unnoticed: valid_o → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault e70c6800c064 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:103 goes unnoticed: '0 → '1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 2ec7df7b70d9 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:130 goes unnoticed: ^ → \|. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 4c7a6ccdba49 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:211 goes unnoticed: '0 → '1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 3c310150a684 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:101 goes unnoticed: 0 → 1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 28154d2b89c1 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:64 goes unnoticed: '0 → '1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault c5247ed81cd0 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:133 goes unnoticed: 1'b0 → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault ba48b6326de2 is KILLED in a new record, or its acceptance is signed. |

_This record supports an engineering decision. It does not say that the design, the block or the silicon is correct, complete or ready for release, and it replaces no sign-off._

## Design scale and telemetry

| What | Value |
| --- | --- |
| Modules / instances | 17 / 1433 |
| Yosys cells (word-level, not gates) | 3245 |
| Flip-flop bits / memory bits | 4553 / 1026 |
| Port bits | 6137 |
| Cone of influence | 6054 of 6078 cells (-0.4%), 1089 of 1094 mutants (-0.5%) |
| Mutants in one netlist | 1047, and 42 elaborated alone |
| Killed in the simulation | 781 of 951 graded (82.1%), 170 left for the proofs |
| Stimulus | 167 episodes, 11414 cycles |
| Simulated cycles in all | 27663188 |
| Peak memory of one tool process | 2699.9 MB |
| Solver job p50 / p95 / max | 14.69 / 2554.99 / 5857.38 s |
| Mutants graded per minute | 1.8 |
| Wall time | 83077.9 s with 3 worker(s) on each machine: the sum of 26 machines that shared the proofs, 15765.9 s from start to end without waiting for a machine |

## Findings

- Verilator warning WIDTHEXPAND ../opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:13: Operator VAR 'ReqDepth' expects 32 bits on the Initial value, but Initial value's CONST '4'h0' generates 4 bits.
- Verilator warning WIDTHEXPAND ../opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:14: Operator VAR 'RspDepth' expects 32 bits on the Initial value, but Initial value's CONST '4'h0' generates 4 bits.
- Verilator warning WIDTHEXPAND ../opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:13: Operator VAR 'ReqDepth' expects 32 bits on the Initial value, but Initial value's CONST '4'h1' generates 4 bits.
- Verilator warning WIDTHEXPAND ../opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:14: Operator VAR 'RspDepth' expects 32 bits on the Initial value, but Initial value's CONST '4'h1' generates 4 bits.
- Verilator warning ALWCOMBORDER ../opentitan/hw/ip/prim/rtl/prim_leading_one_ppc.sv:25: always_comb reads 'ppc_out' before assigning it later in the same block; behavior may imply latch/state-like behavior and is not purely combinational

## Mutants that were not killed

| Split | Mutants | Killed | Of these in simulation | Of these only after the depth | Equivalent to the design | Masked by assumptions | Excused by the protocol | Certified escapes | Undecided | Raw kill rate | Certified kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 571 | 539 | 475 | 5 | 26 | 0 | 0 | 6 | 0 | 94.40% | 98.90% | 98.90% |
| held-out | 380 | 353 | 306 | 1 | 19 | 0 | 0 | 8 | 0 | 92.89% | 97.78% | 97.78% |

- Every fault that can be graded was graded, so the rate has no sampling error.

### By fault class

| Fault class | Split | Mutants | Killed | Of these in simulation | Of these only after the depth | Equivalent to the design | Masked by assumptions | Excused by the protocol | Certified escapes | Undecided | Raw kill rate | Certified kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 241 | 230 | 211 | 0 | 7 | 0 | 0 | 4 | 0 | 95.44% | 98.29% | 98.29% |
| operator | held-out | 162 | 148 | 134 | 0 | 9 | 0 | 0 | 5 | 0 | 91.36% | 96.73% | 96.73% |
| temporal | tuning | 17 | 13 | 13 | 0 | 4 | 0 | 0 | 0 | 0 | 76.47% | 100.00% | 100.00% |
| temporal | held-out | 12 | 7 | 7 | 0 | 5 | 0 | 0 | 0 | 0 | 58.33% | 100.00% | 100.00% |
| cwe_1280_access_guard | tuning | 13 | 9 | 7 | 0 | 4 | 0 | 0 | 0 | 0 | 69.23% | 100.00% | 100.00% |
| cwe_1280_access_guard | held-out | 8 | 7 | 7 | 0 | 1 | 0 | 0 | 0 | 0 | 87.50% | 100.00% | 100.00% |
| cwe_1271_reset_leak | tuning | 16 | 8 | 8 | 0 | 6 | 0 | 0 | 2 | 0 | 50.00% | 80.00% | 80.00% |
| cwe_1271_reset_leak | held-out | 12 | 6 | 6 | 0 | 3 | 0 | 0 | 3 | 0 | 50.00% | 66.67% | 66.67% |
| part_select | tuning | 99 | 99 | 74 | 5 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| part_select | held-out | 66 | 66 | 45 | 1 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| shift_op | tuning | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0.00% | 0.00% | 0.00% |
| ternary_mux | tuning | 7 | 7 | 7 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| ternary_mux | held-out | 4 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| fsm_redirect | tuning | 4 | 3 | 3 | 0 | 1 | 0 | 0 | 0 | 0 | 75.00% | 100.00% | 100.00% |
| fsm_redirect | held-out | 2 | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 50.00% | 100.00% | 100.00% |
| const_boundary | tuning | 164 | 162 | 145 | 0 | 2 | 0 | 0 | 0 | 0 | 98.78% | 100.00% | 100.00% |
| const_boundary | held-out | 108 | 108 | 97 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| concat_reorder | tuning | 9 | 8 | 7 | 0 | 1 | 0 | 0 | 0 | 0 | 88.89% | 100.00% | 100.00% |
| concat_reorder | held-out | 6 | 6 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class | Because |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | `ce17fb6ee1f4` | opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:91:17 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `e70c6800c064` | opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:92:20 | guard | `valid_o` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `e8970d29becb` | opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:95:28 | guard | `&&` | `\|\|` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `2ec7df7b70d9` | opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:103:18 | constant | `'0` | `'1` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| tuning | `dfb5fb7a203f` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:30:29 | late | `rdepth_o` | `rdepth_o is one cycle late` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `727ac6f338c4` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:56:36 | arithmetic | `+` | `-` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `083070af7ffa` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:118:7 | not_reset | `fifo_rptr_sync_q <= '0` | `fifo_rptr_sync_q is not reset` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| tuning | `ef973a901100` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:118:27 | constant | `'0` | `'1` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| tuning | `de6133e80a4d` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:129:41 | shift_direction | `<<` | `>>` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `4c7a6ccdba49` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:130:57 | bitwise | `^` | `\|` | CERTIFIED_ESCAPE | `an output differs in cycle 9, and no assertion fails at any depth` |
| tuning | `122d98c86033` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:39:27 | late | `err_o` | `err_o is one cycle late` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `9c65f25ed88d` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:39:27 | pulse_cut | `err_o` | `err_o keeps the first cycle of a pulse only` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `df9b64aa59f0` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:37:27 | late | `full_o` | `full_o is one cycle late` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `619c85916e4a` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:55:21 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `6343f6f3179a` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:83:58 | guard | `!clr_i` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `1bc27c939fdd` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:95:11 | guard | `wvalid_i` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `b386b6943c99` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:111:22 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `db5b27056ca4` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:126:14 | late | `err_d` | `err_d is one cycle late` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `5ee5e084abae` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:132:20 | ignored | `err_d` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `cbe7925e0d36` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:136:22 | ignored | `err_q` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `60a113a15489` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:151:9 | not_reset | `under_rst <= 1'b1` | `under_rst is not reset` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `9634ed931370` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:40:7 | not_reset | `err_source <= {top_pkg::TL_AIW{1'b0}}` | `err_source is not reset` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `d878125b51ae` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:40:43 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `0ebd9def8bdf` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:42:26 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `bba7b122616a` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:43:7 | not_reset | `err_instr_type <= MuBi4False` | `err_instr_type is not reset` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `890cd94ea49b` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:43:26 | next_state | `MuBi4False` | `MuBi4True` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `ae946fc6d8ef` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:68:32 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `a58dc43763d1` | opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:104:22 | operands_swapped | `tl_h_i.a_user.cmd_intg, tl_h_i.a_user.data_intg` | `tl_h_i.a_user.data_intg,
                     tl_h_i.a_user.cmd_intg` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `93a2d8ffffd0` | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:98:19 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `04875b6104c9` | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:221:21 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `a90594c80ba1` | opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv:693:49 | index_off | `1` | `(1) - 1` | KILLED_LATE | `a_req_payload_first_sba fails in cycle 14` |
| tuning | `5c07cf165cc1` | opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv:696:49 | index_off | `1` | `(1) - 1` | KILLED_LATE | `a_req_payload_first_sba fails in cycle 14` |
| tuning | `e11373a4d4b6` | opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv:699:49 | index_off | `1` | `(1) - 1` | KILLED_LATE | `a_req_payload_first_sba fails in cycle 14` |
| tuning | `ef510fe45a75` | opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv:702:50 | index_off | `1` | `(1) - 1` | KILLED_LATE | `a_req_payload_first_sba fails in cycle 14` |
| tuning | `bf4b1a1ef819` | opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv:705:50 | index_off | `1` | `(1) - 1` | KILLED_LATE | `a_req_payload_first_sba fails in cycle 14` |
| tuning | `2117d3e24064` | opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv:889:22 | boundary_value | `3'd5` | `3'h6` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `6277bbdc6eb1` | opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv:889:22 | boundary_value | `3'd5` | `3'h7` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `a10c1ee7b746` | opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:91:9 | not_reset | `mask <= '0` | `mask is not reset` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| held-out | `acd2a0b33498` | opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:95:20 | guard | `valid_o` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| held-out | `530ccf5f023e` | opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv:95:31 | guard | `!ready_i` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `72d3a7b1d200` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:22:29 | late | `wdepth_o` | `wdepth_o is one cycle late` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `4d83da7525ff` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:89:36 | arithmetic | `+` | `-` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `3c310150a684` | opentitan/hw/ip/prim/rtl/prim_fifo_async.sv:211:49 | constant | `'0` | `'1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `e876ca7c1c92` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:39:27 | pulse_lost | `err_o` | `err_o loses the first cycle of each pulse` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `ea6bdff9e62e` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:37:27 | pulse_cut | `full_o` | `full_o keeps the first cycle of a pulse only` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `109d553a8a69` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:37:27 | pulse_lost | `full_o` | `full_o loses the first cycle of each pulse` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `706a74e446cd` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:38:27 | late | `depth_o` | `depth_o is one cycle late` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `399040e7ee1a` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:47:22 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `1bcd66ea085f` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:62:20 | constant | `1'b 0` | `1'b 1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `3260d0fec4cc` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:101:23 | guard | `OutputZeroIfEmpty` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `28154d2b89c1` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:101:64 | constant | `0` | `1` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| held-out | `d1ab6613c348` | opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv:130:11 | not_reset | `err_q <= 1'b0` | `err_q is not reset` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `90f3dcb2ab5b` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:41:7 | not_reset | `err_opcode <= Get` | `err_opcode is not reset` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `e7a92ada0fc5` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:41:26 | next_state | `Get` | `PutFullData` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `f5ffe9feefab` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:42:7 | not_reset | `err_size <= '0` | `err_size is not reset` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `c5247ed81cd0` | opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv:64:32 | constant | `'0` | `'1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `ba48b6326de2` | opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv:133:85 | constant | `1'b0` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| held-out | `cf3b9a6de69a` | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:118:7 | not_reset | `dev_select_outstanding <= '0` | `dev_select_outstanding is not reset` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| held-out | `9f0da0890d6e` | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:118:33 | constant | `'0` | `'1` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| held-out | `41a21715f371` | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:223:21 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `6cdf5b2614a2` | opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv:136:21 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `8cdee295c416` | opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv:138:21 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `0c3e4a0d19fd` | opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv:157:19 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `9754854821a5` | opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv:159:19 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `c3e56fcf2d72` | opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv:690:49 | index_off | `1` | `(1) - 1` | KILLED_LATE | `a_req_payload_first_sba fails in cycle 14` |

Split by seed and a secret salt (seed 20261227). 1094 mutants generated, 1089 drawn, 39 did not elaborate and 19 gave the netlist of the design; these are not counted. 80 gave the netlist of another mutant.

- Tuning bank: `33512fb46fe4db952c814f2cfef2f2f9b4ba48ca3e031565a0749949cbdcdb74`
- Held-out bank: `d69faf03a2d809e9a56f19c65c173fff386f10680217589eaebc28467a4a0c65`

Effort budget of each proof: `smtbmc bitwuzla`; `abc pdr -l -F 400 -C 200000`, with k-induction up to 24 cycles. The wall clock decides no class.
Equivalence check: structural comparison and one induction step on the netlists after opt and opt_clean, then a miter of coi_targets, first without any assume property and then with those of the suite; every proof is unbounded; where the step fails, the registers that can differ are followed over all cycles, with every other register as a free input.
- Assumes: reset is active in the first cycle, if the config names a reset.
- Assumes: both circuits power up in the same, arbitrary state.
- Assumes: PROVEN_EQUIVALENT_DESIGN uses no assume property of a user, and only this class leaves the denominator of the certified kill rate.
- Assumes: ASSUMPTION_MASKED also uses the assume properties, on the design side only, and names those that hide the fault.

## Assertions that may repeat the RTL

68 assertions were searched for an expression of 8 or more operators that is written like one in the design and proven equal to it. No assertion is left out of the grading.

## Stage 0: the design after elaboration

79 ports and 0 parameters, read from slang. attestation.json has each one with its width and its line.

| Rule | Subject | Decision | From |
| --- | --- | --- | --- |
| S0-CLOCK | `clk_main_i` | posedge, one of several clocks: multiclock | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:115 |
| S0-CLOCK | `clk_fixed_i` | posedge, one of several clocks: multiclock | opentitan/hw/ip/prim_generic/rtl/prim_flop.sv:15 |
| S0-RESET | `rst_main_ni` | asynchronous, active low | opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv:115 |
| S0-RESET | `rst_fixed_ni` | asynchronous, active low | opentitan/hw/ip/prim_generic/rtl/prim_flop.sv:15 |
| S0-CHECKER | `u_xbar_main_env` | checked with no parameters | xbar_main_env.sv:18 |
| S0-CHECKER | `u_xbar_main_checker` | checked with no parameters | lemma_proposal.sv:864 |

## Assumptions

- rst_main_ni is active (low) in the first cycle (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
| `certified/lemma.yaml` | `8f5909c2c8473a70ab7f931e13d8738529508daa1f7bd0f5d1358e4e41b1e233` |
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
| lemma-gate | 1.0.0 |
| rIC3 | rIC3 1.5.2 |
| sby | SBY v0.71-7-gb21f778 |
| slang | slang version 12.1.0+42710c788 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/bin/clang++ 21.1.8) |

## Container

| Pinned input | Value |
| --- | --- |
| base_image | ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 |
| oss_cad_suite | 2026-12-09 |
| oss_cad_suite_sha256 | 47d45d058469b7b6b7ca0cdbaa2c9c8ce4f381b3b08271f6b2df91c77ec8b964 |
| platform | linux-x64 |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module xbar_main -DSYNTHESIS -I../opentitan/hw/ip/prim/rtl -Wall -Wno-ALWCOMBORDER -Wno-PINCONNECTEMPTY -Wno-UNUSEDPARAM -Wno-UNUSEDSIGNAL -Wno-WIDTHEXPAND -Wno-EOFNEWLINE -Wno-MISINDENT ../opentitan/hw/ip/prim/rtl/prim_util_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_count_pkg.sv ../opentitan/hw/top_earlgrey/rtl/top_pkg.sv ../opentitan/hw/ip/tlul/rtl/tlul_pkg.sv ../opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/tl_main_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_count.sv ../opentitan/hw/ip/prim/rtl/prim_fifo_sync_cnt.sv ../opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv ../opentitan/hw/ip/prim/rtl/prim_fifo_async.sv ../opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv ../opentitan/hw/ip/prim/rtl/prim_leading_one_ppc.sv ../opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv ../opentitan/hw/ip/prim_generic/rtl/prim_buf.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv ../opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_gen.sv ../opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv ../opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv ../opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv ../opentitan/hw/ip/tlul/rtl/tlul_fifo_async.sv ../opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv ../opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv ../opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv ../opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module xbar_main -DSYNTHESIS -I../opentitan/hw/ip/prim/rtl --assert -Wno-fatal ../opentitan/hw/ip/prim/rtl/prim_util_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_count_pkg.sv ../opentitan/hw/top_earlgrey/rtl/top_pkg.sv ../opentitan/hw/ip/tlul/rtl/tlul_pkg.sv ../opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/tl_main_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_count.sv ../opentitan/hw/ip/prim/rtl/prim_fifo_sync_cnt.sv ../opentitan/hw/ip/prim/rtl/prim_fifo_sync.sv ../opentitan/hw/ip/prim/rtl/prim_fifo_async.sv ../opentitan/hw/ip/prim/rtl/prim_arbiter_ppc.sv ../opentitan/hw/ip/prim/rtl/prim_leading_one_ppc.sv ../opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv ../opentitan/hw/ip/prim_generic/rtl/prim_buf.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv ../opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_gen.sv ../opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv ../opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv ../opentitan/hw/ip/tlul/rtl/tlul_fifo_sync.sv ../opentitan/hw/ip/tlul/rtl/tlul_fifo_async.sv ../opentitan/hw/ip/tlul/rtl/tlul_err_resp.sv ../opentitan/hw/ip/tlul/rtl/tlul_socket_1n.sv ../opentitan/hw/ip/tlul/rtl/tlul_socket_m1.sv ../opentitan/hw/top_earlgrey/ip/xbar_main/rtl/autogen/xbar_main.sv ../xbar_main_env.sv ../lemma_proposal.sv` |
| golden bmc | output directory | `sby -f golden_bmc.sby` |
| golden prove | output directory | `sby -f golden_prove.sby` |
| golden cover | output directory | `sby -f golden_cover.sby` |
| one mutant | output directory | `sby -f mutants/<id>.sby` |

## Limits

- The first search on a mutant is bounded by formal.depth. A mutant that it does not kill gets an unbounded proof of the suite within the effort budget. CERTIFIED_ESCAPE says that the assertions cannot fail on it at any depth, and UNDECIDED_EFFORT that the budget was used up.
- The certified kill rate leaves out only what is proven equal to the design with no assume property of a user. Mutants that an assume property hides count as not killed. The effective kill rate leaves those out too, and the raw kill rate counts every mutant.
- A kill rate measures these operators on this RTL. It is not a proof that the assertions are complete.
- Asynchronous resets are modelled as synchronous (the SBY default), with one clock.
- The portability check reads the source against IEEE 1800. No commercial tool was run.
- A port-only check shows that the SVA uses no internal signal. It does not show that its author did not read the RTL.
- The digest shows that the content is unchanged. It is not a signature and does not show who made it.
- The design size is in word-level Yosys cells. These are not gates, and a cell can be a wide adder or multiplexer.
- Mutants outside the cone of influence of coi_targets were not made, and the others were compared with the design at these outputs only. Nothing is claimed about the other outputs.
