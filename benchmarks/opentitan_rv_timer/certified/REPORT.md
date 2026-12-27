# lemma-gate report: `rv_timer`

**Disposition: Conditional (1 blocking, 2 advisory)** (lvef-2.0)

Every criterion of the policy is met. The open points need a person who accepts or closes them.

_This record supports an engineering decision. It does not say that the design, the block or the silicon is correct, complete or ready for release, and it replaces no sign-off._

**Verdict: PASS**

- Attestation SHA-256: `58b583c5f470bcea3f2390a73449d0a6df64e54547504d89b8a5137da904c571`
- Cross-host SHA-256: `dceb6b741c20121c287f792a00dae424f9c35c165dd2788c4ae92b63fda7e575`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 1 message(s), waived: PINCONNECTEMPTY, UNUSEDPARAM, UNUSEDSIGNAL, WIDTHEXPAND |
| SVA portability | PASS | 0 finding(s) |
| Port-only SVA | PASS | 0 problem(s) |
| Golden soundness | PASS | 88 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 102/102 covers and triggers reached |
| Tuning kill rate | PASS | raw 148/179 = 82.68%; effective 148/151 = 98.01%; certified 148/151 = 98.01% (threshold 90.00% on certified) |
| Held-out kill rate | PASS | raw 98/118 = 83.05%; effective 98/100 = 98.00%; certified 98/100 = 98.00% (threshold 90.00% on certified) |

## Assessment dimensions

| Dimension | Value | Detail |
| --- | --- | --- |
| Assertion effectiveness, held-out | certified 98/100 = 98.00%; effective 98/100 = 98.00%; raw 98/118 = 83.05% | every fault that can be graded |
| Minimal set, held-out | 92/93 = 98.92% | 93 elements stand for 100 faults: whoever notices these notices the others too |
| Assertion effectiveness, tuning | certified 148/151 = 98.01%; effective 148/151 = 98.01%; raw 148/179 = 82.68% | every fault that can be graded |
| Minimal set, tuning | 122/123 = 99.19% | 123 elements stand for 151 faults: whoever notices these notices the others too |
| Registers that influence an assertion | 50 of 57, 87.72 % | inverted one at a time; 7 more are read by an assertion, 0 by none |
| Outputs that influence an assertion | 4 of 4, 100 % | inverted one at a time; 0 more are read by an assertion, 0 by none |
| Assessment completeness | 100 % | 297 of 297 fault checks ended |
| Classification certainty | 100 % | 297 conclusive, 0 undecided, of 297 |
| Catalogue scope | 297 completed, 15 excluded, 0 unsupported, 0 inconclusive | of 312 faults made; unsupported are statements |
| Reproducibility status | NOT_REPLAYED | The run was not repeated. Every input is named with its SHA-256 and every tool with its version. The inputs are in no git commit. |
| Assessment mode | PREDECLARED_HOLDOUT | The held-out set has the hash that the policy declares, and a secret salt chose it. That the declaration is older than the run is shown by the history of the config, not here. |

Brackets: exact 95 % interval of a sample. A census has none, because nothing is estimated. The lower bounds of both splits hold together with 95 %. There is no total score.

The catalogue holds the faults that the operators of lemma-gate make in the named files under these settings. It is no list of the faults that the design can have, and nothing is claimed about a fault outside of it.

## Acceptance criteria

Policy profile milestone, version 1, unchanged. Its name here: rv-timer-certified, version 1.

| Criterion | Set by | Result | Measured |
| --- | --- | --- | --- |
| the RTL and the assertions elaborate, without a lint or portability finding | method | MET | no finding |
| every assertion has an unbounded proof on the design | method | MET | all of them |
| every cover and every trigger is reached | method | MET | all of them |
| held-out certified kill rate of at least 90 %, and for a sample its lower bound too (95 % for both splits together) | policy | MET | 98 of 100, all that can be graded |
| tuning certified kill rate of at least 90 %, and for a sample its lower bound too (95 % for both splits together) | policy | MET | 148 of 151, all that can be graded |
| at least 95 % of the declared fault checks ended | policy | MET | 297 of 297, 100 % |
| at least 95 % of the graded faults have a conclusive class | policy | MET | 297 of 297, 100 % |
| the held-out set was declared before the run and hidden | policy | MET | The held-out set has the hash that the policy declares, and a secret salt chose it. That the declaration is older than the run is shown by the history of the config, not here. |

Open points, which a person has to accept or close:

- [blocking] 2 open faults of the classes that the policy names
- [advisory] 3 open faults of the classes that the policy does not name
- [advisory] 7 outputs and registers that no assertion noticed inverted: gen_alert_tx[0].u_prim_alert_sender.u_decode_ack.gen_async.skew_cnt_q, gen_alert_tx[0].u_prim_alert_sender.u_decode_ack.gen_async.state_q, gen_alert_tx[0].u_prim_alert_sender.u_decode_ack.level_q, gen_alert_tx[0].u_prim_alert_sender.u_decode_ping.gen_async.diff_nq, gen_alert_tx[0].u_prim_alert_sender.u_decode_ping.gen_async.diff_pq, gen_alert_tx[0].u_prim_alert_sender.u_decode_ping.gen_async.skew_cnt_q and 1 more

## Engineering Action Plan

| Priority | Observation | Recommended Action | Owner Role | Closure Evidence |
| --- | --- | --- | --- | --- |
| P1 | CWE-1280 fault at opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:87 goes unnoticed: \| → &. An error, privilege or address check could be weaker, or act too late. | Write a property on the outputs that depend on this line, then grade again. | Security verification engineer | Fault 1cb13026f277 is KILLED in a new record, or its acceptance is signed. |
| P1 | CWE-1280 fault at opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:601 goes unnoticed: reg_we → 1'b1. An error, privilege or address check could be weaker, or act too late. | Write a property on the outputs that depend on this line, then grade again. | Security verification engineer | Fault 27d1af13c8e8 is KILLED in a new record, or its acceptance is signed. |
| P2 | Temporal fault at opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:29 goes unnoticed: intg_err_o is one cycle late. A neighbour block could sample this output in the wrong cycle. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 20fc77835257 and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P2 | Temporal fault at opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:26 goes unnoticed: racl_error_o is one cycle late. A neighbour block could sample this output in the wrong cycle. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 5662eef0a47f is KILLED in a new record, or its acceptance is signed. |
| P3 | 7 outputs and registers that no assertion noticed inverted: gen_alert_tx[0].u_prim_alert_sender.u_decode_ack.gen_async.skew_cnt_q, gen_alert_tx[0].u_prim_alert_sender.u_decode_ack.gen_async.state_q, gen_alert_tx[0].u_prim_alert_sender.u_decode_ack.level_q, gen_alert_tx[0].u_prim_alert_sender.u_decode_ping.gen_async.diff_nq, gen_alert_tx[0].u_prim_alert_sender.u_decode_ping.gen_async.diff_pq, gen_alert_tx[0].u_prim_alert_sender.u_decode_ping.gen_async.skew_cnt_q and 1 more. | Assert something about each one, or note why no assertion has to see it. | Verification engineer | state_and_output_coverage counts it as observed in a new record. |

_This record supports an engineering decision. It does not say that the design, the block or the silicon is correct, complete or ready for release, and it replaces no sign-off._

## Design scale and telemetry

| What | Value |
| --- | --- |
| Modules / instances | 26 / 65 |
| Yosys cells (word-level, not gates) | 405 |
| Flip-flop bits / memory bits | 240 / 0 |
| Port bits | 225 |
| Mutants in one netlist | 303, and 9 elaborated alone |
| Killed in the simulation | 239 of 297 graded (80.5%), 58 left for the proofs |
| Stimulus | 151 episodes, 13120 cycles |
| Simulated cycles in all | 5274240 |
| Peak memory of one tool process | 263.4 MB |
| Solver job p50 / p95 / max | 2.19 / 56.74 / 69.8 s |
| Mutants graded per minute | 38.0 |
| Wall time | 598.2 s with 3 worker(s) |

## Findings

- Verilator warning WIDTHEXPAND ../opentitan/hw/ip/prim/rtl/prim_diff_decode.sv:162: Operator LT expects 32 bits on the LHS, but LHS's VARREF 'skew_cnt_q' generates 1 bits.

## Mutants that were not killed

| Split | Mutants | Killed | Of these in simulation | Of these only after the depth | Equivalent to the design | Masked by assumptions | Excused by the protocol | Certified escapes | Undecided | Raw kill rate | Certified kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 179 | 148 | 143 | 0 | 28 | 0 | 0 | 3 | 0 | 82.68% | 98.01% | 98.01% |
| held-out | 118 | 98 | 96 | 0 | 18 | 0 | 0 | 2 | 0 | 83.05% | 98.00% | 98.00% |

- Every fault that can be graded was graded, so the rate has no sampling error.

### By fault class

| Fault class | Split | Mutants | Killed | Of these in simulation | Of these only after the depth | Equivalent to the design | Masked by assumptions | Excused by the protocol | Certified escapes | Undecided | Raw kill rate | Certified kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 69 | 55 | 54 | 0 | 14 | 0 | 0 | 0 | 0 | 79.71% | 100.00% | 100.00% |
| operator | held-out | 46 | 39 | 39 | 0 | 7 | 0 | 0 | 0 | 0 | 84.78% | 100.00% | 100.00% |
| temporal | tuning | 7 | 5 | 5 | 0 | 0 | 0 | 0 | 2 | 0 | 71.43% | 71.43% | 71.43% |
| temporal | held-out | 4 | 2 | 2 | 0 | 1 | 0 | 0 | 1 | 0 | 50.00% | 66.67% | 66.67% |
| cwe_1280_access_guard | tuning | 50 | 46 | 46 | 0 | 3 | 0 | 0 | 1 | 0 | 92.00% | 97.87% | 97.87% |
| cwe_1280_access_guard | held-out | 34 | 27 | 27 | 0 | 6 | 0 | 0 | 1 | 0 | 79.41% | 96.43% | 96.43% |
| cwe_1271_reset_leak | tuning | 3 | 2 | 2 | 0 | 1 | 0 | 0 | 0 | 0 | 66.67% | 100.00% | 100.00% |
| cwe_1271_reset_leak | held-out | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0.00% | 0.00% | 0.00% |
| part_select | tuning | 37 | 29 | 26 | 0 | 8 | 0 | 0 | 0 | 0 | 78.38% | 100.00% | 100.00% |
| part_select | held-out | 25 | 22 | 20 | 0 | 3 | 0 | 0 | 0 | 0 | 88.00% | 100.00% | 100.00% |
| ternary_mux | tuning | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| case_drop | tuning | 6 | 6 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| case_drop | held-out | 4 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| const_boundary | tuning | 4 | 2 | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 50.00% | 100.00% | 100.00% |
| const_boundary | held-out | 4 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| concat_reorder | tuning | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class | Because |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | `e232a1664dd3` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:29:16 | pulse_lost | `intg_err_o` | `intg_err_o loses the first cycle of each pulse` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `5662eef0a47f` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:26:42 | late | `racl_error_o` | `racl_error_o is one cycle late` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| tuning | `173ad6ab627b` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:23 | guard | `!addrmiss` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `4c7c9b9deed5` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:80:27 | guard | `\|\|` | `&&` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `ca6312e7cda6` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:81:16 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `33e968744939` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:124:41 | bitwise | `&` | `\|` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `14c59a6aa195` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:175:32 | guard | `alert_test_we` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `7a93ea53aec9` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:209:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `e8c359399bf9` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:239:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `86369360b811` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:269:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `15068d1df8bf` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:476:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `b1cf45eb89a2` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:517:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `4a84b71fb15a` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:551:28 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `371546dcf131` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:571:22 | index_off | `slice_idx` | `(slice_idx) + 1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `27482ff39811` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:571:33 | bitwise | `&` | `\|` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `e5d7d6dcbc56` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:571:71 | index_off | `slice_idx` | `(slice_idx) + 1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `e119d113025e` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:572:39 | bitwise | `&` | `\|` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `8122b2d9b671` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:574:33 | bitwise | `&` | `\|` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `1ce2f184ca8d` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:574:71 | index_off | `slice_idx` | `(slice_idx) + 1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `c499e123555a` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:583:32 | ignored | `reg_we` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `8a663014baf4` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:588:41 | ignored | `racl_role` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `27d1af13c8e8` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:601:15 | ignored | `reg_we` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `9028c088a956` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:603:61 | index_off | `1` | `(1) + 1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `17c4165f4cd7` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:604:61 | index_off | `2` | `(2) + 1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `c3020a042c8d` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:608:61 | index_off | `6` | `(6) + 1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `e74f1de4b3c7` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:609:61 | index_off | `7` | `(7) + 1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `2e68e4352b86` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:610:61 | index_off | `8` | `(8) + 1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `eee52fbea46a` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:711:26 | constant | `'1` | `'0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `34788b926364` | opentitan/hw/ip/rv_timer/rtl/timer_core.sv:29:21 | constant | `12'h0` | `12'h1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `93ac2394a8e5` | opentitan/hw/ip/rv_timer/rtl/timer_core.sv:29:21 | boundary_value | `12'h0` | `12'hffe` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `c809c2801d70` | opentitan/hw/ip/rv_timer/rtl/timer_core.sv:29:21 | boundary_value | `12'h0` | `12'hfff` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `20fc77835257` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:29:16 | late | `intg_err_o` | `intg_err_o is one cycle late` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `f015e420c316` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:29:16 | pulse_cut | `intg_err_o` | `intg_err_o keeps the first cycle of a pulse only` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `91e2a070ab64` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:13 | guard | `reg_we` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `5c7e7932c069` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:72:20 | guard | `&&` | `\|\|` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `1cb13026f277` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:87:40 | bitwise | `\|` | `&` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `d20363056562` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:124:43 | ignored | `racl_error_o.valid` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `f481f5c9c7c6` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:180:14 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `a020052a8648` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:183:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `92b1591c8b62` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:319:14 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `5b7d677574f0` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:350:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `40004bdc159b` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:378:14 | constant | `'0` | `'1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `643e41b7b9a5` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:550:12 | late | `racl_role` | `racl_role is one cycle late` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `c65d5c8088a9` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:574:22 | index_off | `slice_idx` | `(slice_idx) + 1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `7b94ff9d2df3` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:575:39 | bitwise | `&` | `\|` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `526217c401ea` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:583:55 | constant | `1'b0` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `09dae99c4510` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:585:76 | bitwise | `\|` | `&` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `733e8529143a` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:586:45 | ignored | `reg_we` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `0058460e31d1` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:605:61 | index_off | `3` | `(3) + 1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `2173acb75446` | opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv:611:61 | index_off | `9` | `(9) - 1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `a644c26a926a` | opentitan/hw/ip/rv_timer/rtl/timer_core.sv:29:7 | not_reset | `tick_count <= 12'h0` | `tick_count is not reset` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |

Split by seed and a secret salt (seed 20261227). 312 mutants generated, 312 drawn, 9 did not elaborate and 5 gave the netlist of the design; these are not counted. 1 gave the netlist of another mutant.

- Tuning bank: `eeaef6b806d05dda6454a822f3361c7f1a3ff95ddfa8c41d9446e79146fe3cd3`
- Held-out bank: `439c87b2ef359e5d434fd772b0f1f5837bcd73e3eb736795ee90bf3b4a483784`

Effort budget of each proof: `smtbmc bitwuzla`; `abc pdr -l -F 400 -C 200000`, with k-induction up to 24 cycles. The wall clock decides no class.
Equivalence check: structural comparison and one induction step on the netlists after opt and opt_clean, then a miter of all outputs, first without any assume property and then with those of the suite; every proof is unbounded.
- Assumes: reset is active in the first cycle, if the config names a reset.
- Assumes: both circuits power up in the same, arbitrary state.
- Assumes: PROVEN_EQUIVALENT_DESIGN uses no assume property of a user, and only this class leaves the denominator of the certified kill rate.
- Assumes: ASSUMPTION_MASKED also uses the assume properties, on the design side only, and names those that hide the fault.

## Assertions that may repeat the RTL

88 assertions were searched for an expression of 8 or more operators that is written like one in the design and proven equal to it. No assertion is left out of the grading.

## Stage 0: the design after elaboration

9 ports and 5 parameters, read from slang. attestation.json has each one with its width and its line.

| Rule | Subject | Decision | From |
| --- | --- | --- | --- |
| S0-CLOCK | `clk_i` | posedge, the only clock | opentitan/hw/ip/prim/rtl/prim_intr_hw.sv:96 |
| S0-RESET | `rst_ni` | asynchronous, active low | opentitan/hw/ip/prim/rtl/prim_intr_hw.sv:96 |
| S0-FLAG | `AlertAsyncOn` | on | opentitan/hw/ip/rv_timer/rtl/rv_timer.sv:11 |
| S0-FLAG | `EnableRacl` | off | opentitan/hw/ip/rv_timer/rtl/rv_timer.sv:14 |
| S0-FLAG | `RaclErrorRsp` | off | opentitan/hw/ip/rv_timer/rtl/rv_timer.sv:15 |
| S0-GENERATE | `unnamed` | built: LoopIteration | opentitan/hw/ip/rv_timer/rtl/rv_timer.sv:86 |
| S0-GENERATE | `unnamed` | built: LoopIteration | opentitan/hw/ip/rv_timer/rtl/rv_timer.sv:153 |
| S0-CHECKER | `u_rv_timer_checker` | checked with no parameters | lemma_proposal.sv:992 |

## Assumptions

- rst_ni is active (low) in the first cycle (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
| `certified/lemma.yaml` | `ee532ee4237c220920b82065adceac89553fb9000cad944b977c0721d517fb79` |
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
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module rv_timer -DSYNTHESIS -I../opentitan/hw/ip/prim/rtl -Wall -Wno-PINCONNECTEMPTY -Wno-UNUSEDPARAM -Wno-UNUSEDSIGNAL -Wno-WIDTHEXPAND -Wno-EOFNEWLINE -Wno-MISINDENT ../opentitan/hw/ip/prim/rtl/prim_util_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_alert_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_pkg.sv ../opentitan/hw/top_earlgrey/rtl/top_pkg.sv ../opentitan/hw/ip/tlul/rtl/tlul_pkg.sv ../opentitan/hw/top_earlgrey/rtl/autogen/top_racl_pkg.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_alert_sender.sv ../opentitan/hw/ip/prim/rtl/prim_diff_decode.sv ../opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv ../opentitan/hw/ip/prim/rtl/prim_intr_hw.sv ../opentitan/hw/ip/prim/rtl/prim_onehot_check.sv ../opentitan/hw/ip/prim/rtl/prim_onehot_enc.sv ../opentitan/hw/ip/prim/rtl/prim_reg_we_check.sv ../opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv ../opentitan/hw/ip/prim/rtl/prim_sec_anchor_flop.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv ../opentitan/hw/ip/prim/rtl/prim_subreg.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_arb.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_ext.sv ../opentitan/hw/ip/prim_generic/rtl/prim_buf.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv ../opentitan/hw/ip/prim_generic/rtl/prim_xnor2.sv ../opentitan/hw/ip/tlul/rtl/tlul_adapter_reg.sv ../opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv ../opentitan/hw/ip/tlul/rtl/tlul_err.sv ../opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv ../opentitan/hw/ip/rv_timer/rtl/timer_core.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module rv_timer -DSYNTHESIS -I../opentitan/hw/ip/prim/rtl --assert -Wno-fatal ../opentitan/hw/ip/prim/rtl/prim_util_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_mubi_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_secded_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_alert_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_pkg.sv ../opentitan/hw/top_earlgrey/rtl/top_pkg.sv ../opentitan/hw/ip/tlul/rtl/tlul_pkg.sv ../opentitan/hw/top_earlgrey/rtl/autogen/top_racl_pkg.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_alert_sender.sv ../opentitan/hw/ip/prim/rtl/prim_diff_decode.sv ../opentitan/hw/ip/prim/rtl/prim_cdc_rand_delay.sv ../opentitan/hw/ip/prim/rtl/prim_intr_hw.sv ../opentitan/hw/ip/prim/rtl/prim_onehot_check.sv ../opentitan/hw/ip/prim/rtl/prim_onehot_enc.sv ../opentitan/hw/ip/prim/rtl/prim_reg_we_check.sv ../opentitan/hw/ip/prim/rtl/prim_sec_anchor_buf.sv ../opentitan/hw/ip/prim/rtl/prim_sec_anchor_flop.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_39_32_enc.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_dec.sv ../opentitan/hw/ip/prim/rtl/prim_secded_inv_64_57_enc.sv ../opentitan/hw/ip/prim/rtl/prim_subreg.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_arb.sv ../opentitan/hw/ip/prim/rtl/prim_subreg_ext.sv ../opentitan/hw/ip/prim_generic/rtl/prim_buf.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop_2sync.sv ../opentitan/hw/ip/prim_generic/rtl/prim_xnor2.sv ../opentitan/hw/ip/tlul/rtl/tlul_adapter_reg.sv ../opentitan/hw/ip/tlul/rtl/tlul_cmd_intg_chk.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_dec.sv ../opentitan/hw/ip/tlul/rtl/tlul_data_integ_enc.sv ../opentitan/hw/ip/tlul/rtl/tlul_err.sv ../opentitan/hw/ip/tlul/rtl/tlul_rsp_intg_gen.sv ../opentitan/hw/ip/rv_timer/rtl/timer_core.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer_reg_top.sv ../opentitan/hw/ip/rv_timer/rtl/rv_timer.sv ../lemma_proposal.sv` |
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
