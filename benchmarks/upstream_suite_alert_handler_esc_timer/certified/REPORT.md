# lemma-gate report: `alert_handler_esc_timer`

**Disposition: Review required** (lvef-2.0)

A criterion is not met, and nothing that is unfinished or undecided could change that.

_This record supports an engineering decision. It does not say that the design, the block or the silicon is correct, complete or ready for release, and it replaces no sign-off._

**Verdict: FAIL**

- Attestation SHA-256: `400be416c73f032d7e00c8e281e66a30cb9fd2468798a412662c99f694547a43`
- Cross-host SHA-256: `5fbaa503e55499a06977c1ad0c103b83c90dee6c1505c6fca4e10b83df9b9a98`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 17 message(s), waived: PINCONNECTEMPTY, UNUSEDPARAM |
| SVA portability | PASS | 0 finding(s) |
| Golden soundness | PASS | 39 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 33/35 covers and triggers reached |
| Tuning kill rate | FAIL | raw 65/105 = 61.90%; effective 65/93 = 69.89%; certified 65/97 = 67.01% (threshold 90.00% on certified) |
| Held-out kill rate | FAIL | raw 44/69 = 63.77%; effective 44/62 = 70.97%; certified 44/66 = 66.67% (threshold 90.00% on certified) |

## Assessment dimensions

| Dimension | Value | Detail |
| --- | --- | --- |
| Assertion effectiveness, held-out | certified 44/66 = 66.67%; effective 44/62 = 70.97%; raw 44/69 = 63.77% | every fault that can be graded |
| Minimal set, held-out | 14/25 = 56.00% | 25 elements stand for 66 faults: whoever notices these notices the others too |
| Assertion effectiveness, tuning | certified 65/97 = 67.01%; effective 65/93 = 69.89%; raw 65/105 = 61.90% | every fault that can be graded |
| Minimal set, tuning | 18/32 = 56.25% | 32 elements stand for 97 faults: whoever notices these notices the others too |
| Registers that influence an assertion | 4 of 4, 100 % | inverted one at a time; 0 more are read by an assertion, 0 by none |
| Outputs that influence an assertion | 4 of 5, 80 % | inverted one at a time; 0 more are read by an assertion, 1 by none |
| Assessment completeness | 100 % | 174 of 174 fault checks ended |
| Classification certainty | 99.43 % | 173 conclusive, 1 undecided, of 174 |
| Catalogue scope | 173 completed, 7 excluded, 2 unsupported, 1 inconclusive | of 181 faults made; unsupported are statements |
| Reproducibility status | NOT_REPLAYED | The run was not repeated. Every input is named with its SHA-256 and every tool with its version. The inputs are in no git commit. |
| Assessment mode | PREDECLARED_HOLDOUT | The held-out set has the hash that the policy declares, and a secret salt chose it. That the declaration is older than the run is shown by the history of the config, not here. |

Brackets: exact 95 % interval of a sample. A census has none, because nothing is estimated. The lower bounds of both splits hold together with 95 %. There is no total score.

The catalogue holds the faults that the operators of lemma-gate make in the named files under these settings. It is no list of the faults that the design can have, and nothing is claimed about a fault outside of it.

## Acceptance criteria

Policy profile milestone, version 1, unchanged. Its name here: esc-timer-certified, version 1.

| Criterion | Set by | Result | Measured |
| --- | --- | --- | --- |
| the RTL and the assertions elaborate, without a lint or portability finding | method | MET | no finding |
| every assertion has an unbounded proof on the design | method | MET | all of them |
| every cover and every trigger is reached | method | MET | all of them |
| held-out certified kill rate of at least 90 %, and for a sample its lower bound too (95 % for both splits together) | policy | NOT_MET | 44 of 66, all that can be graded; held_out certified kill rate 66.67% is below 90.00% |
| tuning certified kill rate of at least 90 %, and for a sample its lower bound too (95 % for both splits together) | policy | NOT_MET | 65 of 97, all that can be graded; tuning certified kill rate 67.01% is below 90.00% |
| at least 95 % of the declared fault checks ended | policy | MET | 174 of 174, 100 % |
| at least 95 % of the graded faults have a conclusive class | policy | MET | 173 of 174, 99.43 % |
| the held-out set was declared before the run and hidden | policy | MET | The held-out set has the hash that the policy declares, and a secret salt chose it. That the declaration is older than the run is shown by the history of the config, not here. |

Open points, which a person has to accept or close:

- [blocking] 8 faults cannot be seen while assume properties hide them; check those assumptions
- [advisory] 1 fault may or may not change an output
- [advisory] 46 open faults of the classes that the policy does not name
- [advisory] 1 output or register that no assertion noticed inverted: latch_crashdump_o
- [blocking] 2 statements of the suite were not checked, because the engine cannot
- [advisory] 2 covers or triggers are not reached within the depth, as the config says
- [advisory] 12 findings about the assertions that pass: 8 dead_clause, 2 over_constraint, 2 zero_kill

## Engineering Action Plan

| Priority | Observation | Recommended Action | Owner Role | Closure Evidence |
| --- | --- | --- | --- | --- |
| P1 | Too few faults are noticed: 44 of 66, all that can be graded; held_out certified kill rate 66.67% is below 90.00%. | Close the open faults below, first those of security and timing. Then grade with a new seed or salt. | Verification engineer | The criterion held_out_effectiveness is MET in a new record. |
| P1 | Too few faults are noticed: 65 of 97, all that can be graded; tuning certified kill rate 67.01% is below 90.00%. | Close the open faults below, first those of security and timing. Then grade with a new seed or salt. | Verification engineer | The criterion tuning_effectiveness is MET in a new record. |
| P1 | 8 faults cannot be seen while assume properties hide them; check those assumptions. They are: PhaseCycles_M at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54. | Show that the surrounding design keeps each assumption, or relax it. | Verification engineer | Each named assumption has a proof on the driving side, or a signature. |
| P1 | 2 statements of the suite were not checked, because the engine cannot. They are: TerminalState_A, CrashdumpTrigger_A. | Check them in a formal tool that supports them. | Formal verification engineer | The report of that tool for each statement. |
| P3 | 1 output or register that no assertion noticed inverted: latch_crashdump_o. | Assert something about each one, or note why no assertion has to see it. | Verification engineer | state_and_output_coverage counts it as observed in a new record. |
| P3 | 2 covers or triggers are not reached within the depth, as the config says. | Raise formal.depth, or show with another method that each one can happen. | Verification engineer | known_unreached is empty in a new record. |
| P3 | 12 findings about the assertions that pass: 8 dead_clause, 2 over_constraint, 2 zero_kill. | Take the stronger property that the report proposes, or note why the assertion stays as it is. | Verification engineer | The finding is gone in a new record, or its acceptance is signed. |
| P3 | Part select fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:189 goes unnoticed: 0 → (0) + 1. A slice or an index that is one off would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 155f4266545a is KILLED in a new record, or its acceptance is signed. |
| P3 | Case item fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:273 is undecided: default: begin state_d = FsmErrorSt; esc_state_o = FsmError; fsm_error = 1'b1; end → there is no default. An item or the default of a case statement missing would pass your regression. | Raise the budgets in the section effort of lemma.yaml before anybody works on it. | CAD or compute owner | Fault 0d4b191e9bf7 has a conclusive class in a new record. |
| P3 | Constant fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:191 goes unnoticed: 2'b00 → 2'h2. A constant at the end of its range would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 2e7c74c0360a and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Constant fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:208 goes unnoticed: 2'b01 → 2'h2. A constant at the end of its range would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault ab199357c8ac and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Constant fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:225 goes unnoticed: 2'b10 → 2'h0. A constant at the end of its range would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 1e0c02e16567 and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Constant fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:242 goes unnoticed: 2'b11 → 2'h1. A constant at the end of its range would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 6a99b0710de5 and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:69 goes unnoticed: cnt_clr → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 065b14c379de and 2 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:157 goes unnoticed: timeout_en_i → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 528dabf6c66a and 2 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:171 goes unnoticed: !clr_i → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 08a250767e17 and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:191 goes unnoticed: == → !=. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault fa92da64d7ec and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:208 goes unnoticed: == → !=. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 353cf9607fa6 and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:225 goes unnoticed: 2'b10 → 2'b11. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault b2315f7bf73d and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:242 goes unnoticed: == → !=. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault e9d834166bf5 and 1 more here is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:71 goes unnoticed: 1 → 2. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 0fe6e307e005 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:74 goes unnoticed: 1 → 2. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault d9fafb70dfbc is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:141 goes unnoticed: 1'b0 → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 82bd111dbf93 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:142 goes unnoticed: 1'b0 → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 703bc4f57555 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:151 goes unnoticed: !clr_i → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault be1742f70831 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:153 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault f1698bf6f01c is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:158 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 8d6b4bfa1ee1 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:173 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 97469c5c6a5d is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:174 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault e89b2662e9f1 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:187 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 5b274382718b is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:197 goes unnoticed: cnt_ge → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault c84c910d03f6 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:199 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 616a733a4fd1 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:200 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 0859a8354413 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:216 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault c6a4fe716197 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:217 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault c67fc56852cf is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:221 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault d7ec7b0d46fe is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:234 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 15a93d54a733 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:250 goes unnoticed: 1'b1 → 1'b0. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 334e13f86866 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:251 goes unnoticed: 1'b0 → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault 56df074ead23 is KILLED in a new record, or its acceptance is signed. |
| P3 | Operator fault at opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:260 goes unnoticed: clr_i → 1'b1. A wrong operator, guard or constant here would pass your regression. | Write a property on the outputs that depend on this line, then grade again. | Verification engineer | Fault ef49693200e6 is KILLED in a new record, or its acceptance is signed. |

_This record supports an engineering decision. It does not say that the design, the block or the silicon is correct, complete or ready for release, and it replaces no sign-off._

## Design scale and telemetry

| What | Value |
| --- | --- |
| Modules / instances | 4 / 6 |
| Yosys cells (word-level, not gates) | 119 |
| Flip-flop bits / memory bits | 75 / 0 |
| Port bits | 222 |
| Mutants in one netlist | 174, and 7 elaborated alone |
| Killed in the simulation | 95 of 174 graded (54.6%), 79 left for the proofs |
| Stimulus | 115 episodes, 7137 cycles |
| Simulated cycles in all | 1640388 |
| Peak memory of one tool process | 693.9 MB |
| Solver job p50 / p95 / max | 1.95 / 5.77 / 51.69 s |
| Mutants graded per minute | 41.8 |
| Wall time | 559.2 s with 3 worker(s) |

## Findings

- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:190: Logical operator LOGNOT expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:193: Logical operator LOGNOT expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:196: Logical operator LOGNOT expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:199: Logical operator LOGNOT expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:211: Logical operator GENIF expects 1 bit on the If, but If's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:221: Logical operator GENIF expects 1 bit on the If, but If's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:231: Logical operator LOGAND expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:231: Logical operator LOGAND expects 1 bit on the RHS, but RHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:240: Logical operator LOGAND expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:265: Logical operator LOGAND expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:279: Logical operator LOGAND expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:304: Logical operator LOGAND expects 1 bit on the LHS, but LHS's AND generates 4 bits.
- Verilator warning WIDTHEXPAND <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:245: Operator ADD expects 34 bits on the LHS, but LHS's PAST generates 32 bits.
- Verilator warning WIDTHEXPAND <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:245: Operator EQ expects 34 bits on the LHS, but LHS's VARREF 'cnt_o' generates 32 bits.
- Verilator warning WIDTHEXPAND <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv:250: Operator EQ expects 34 bits on the LHS, but LHS's SEL generates 32 bits.
- Verilator warning WIDTHEXPAND <output directory>/suite/opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54: Operator LT expects 128 bits on the RHS, but RHS's VARREF 'MAX_PHASE_CYCLES' generates 32 bits.
- Verilator warning WIDTHTRUNC <output directory>/suite/opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:70: Logical operator LOGNOT expects 1 bit on the LHS, but LHS's VARREF 'esc_sig_req_o' generates 4 bits.
- mutation: tuning certified kill rate 67.01% is below 90.00%
- mutation: held_out certified kill rate 66.67% is below 90.00%

## Mutants that were not killed

| Split | Mutants | Killed | Of these in simulation | Of these only after the depth | Equivalent to the design | Masked by assumptions | Excused by the protocol | Certified escapes | Undecided | Raw kill rate | Certified kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 105 | 65 | 55 | 0 | 8 | 4 | 0 | 27 | 1 | 61.90% | 67.01% | 69.89% |
| held-out | 69 | 44 | 40 | 0 | 3 | 4 | 0 | 18 | 0 | 63.77% | 66.67% | 70.97% |

- Every fault that can be graded was graded, so the rate has no sampling error.

### By fault class

| Fault class | Split | Mutants | Killed | Of these in simulation | Of these only after the depth | Equivalent to the design | Masked by assumptions | Excused by the protocol | Certified escapes | Undecided | Raw kill rate | Certified kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 59 | 33 | 23 | 0 | 2 | 2 | 0 | 22 | 0 | 55.93% | 57.89% | 60.00% |
| operator | held-out | 39 | 21 | 17 | 0 | 1 | 3 | 0 | 14 | 0 | 53.85% | 55.26% | 60.00% |
| cwe_1280_access_guard | tuning | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| cwe_1280_access_guard | held-out | 2 | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 50.00% | 100.00% | 100.00% |
| part_select | tuning | 2 | 0 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 0.00% | 0.00% | 0.00% |
| part_select | held-out | 2 | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 0.00% | 0.00% | 0.00% |
| shift_op | tuning | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| case_drop | tuning | 6 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 1 | 83.33% | 83.33% | 83.33% |
| case_drop | held-out | 3 | 2 | 2 | 0 | 1 | 0 | 0 | 0 | 0 | 66.67% | 100.00% | 100.00% |
| fsm_redirect | tuning | 30 | 24 | 24 | 0 | 6 | 0 | 0 | 0 | 0 | 80.00% | 100.00% | 100.00% |
| fsm_redirect | held-out | 20 | 20 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| const_boundary | tuning | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 0 | 0.00% | 0.00% | 0.00% |
| const_boundary | held-out | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 0 | 0.00% | 0.00% | 0.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class | Because |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | `edfb9c12a425` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:70:23 | guard | `cnt_en` | `1'b1` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `0fe6e307e005` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:71:26 | constant | `1` | `2` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `d9fafb70dfbc` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:74:23 | constant | `1` | `2` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `3d2c677ae925` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:135:19 | next_state | `Idle` | `FsmError` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `1ba308f54cfc` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:135:19 | next_state | `Idle` | `Timeout` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `82bd111dbf93` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:141:19 | constant | `1'b0` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| tuning | `703bc4f57555` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:142:25 | constant | `1'b0` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| tuning | `be1742f70831` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:151:36 | guard | `!clr_i` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 1, and no assertion fails at any depth` |
| tuning | `08815588bc06` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:157:22 | guard | `timeout_en_i && !cnt_ge` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `cbe70eb9f553` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:157:38 | guard | `!cnt_ge` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `7aba249c941c` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:171:29 | guard | `en_i` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `97469c5c6a5d` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:173:24 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `e89b2662e9f1` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:174:24 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `5b274382718b` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:187:23 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `db70d3535566` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:191:51 | constant | `2'b00` | `2'b01` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `2e7c74c0360a` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:191:51 | boundary_value | `2'b00` | `2'h2` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `2e5fc8aceda8` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:191:51 | boundary_value | `2'b00` | `2'h3` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| tuning | `c84c910d03f6` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:197:22 | guard | `cnt_ge` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `616a733a4fd1` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:199:21 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `0859a8354413` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:200:21 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `bc86d096e96d` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:206:35 | index_off | `1` | `(1) + 1` | ASSUMPTION_MASKED | `hidden by PhaseCycles_M (opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54)` |
| tuning | `353cf9607fa6` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:208:48 | relational | `==` | `!=` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `29a0da2a4e48` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:208:51 | constant | `2'b01` | `2'b00` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `e8618e68e1f9` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:208:51 | boundary_value | `2'b01` | `2'h3` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| tuning | `bdaf8e91a925` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:214:22 | guard | `cnt_ge` | `1'b1` | ASSUMPTION_MASKED | `hidden by PhaseCycles_M (opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54)` |
| tuning | `c67fc56852cf` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:217:21 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 5, and no assertion fails at any depth` |
| tuning | `136d46de77e4` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:223:35 | index_off | `2` | `(2) + 1` | ASSUMPTION_MASKED | `hidden by PhaseCycles_M (opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54)` |
| tuning | `ccc5fdec3e66` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:225:48 | relational | `==` | `!=` | CERTIFIED_ESCAPE | `an output differs in cycle 5, and no assertion fails at any depth` |
| tuning | `0a464f0d9627` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:225:51 | boundary_value | `2'b10` | `2'h1` | CERTIFIED_ESCAPE | `an output differs in cycle 5, and no assertion fails at any depth` |
| tuning | `fb8b32bcebd1` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:232:22 | guard | `cnt_ge` | `1'b1` | ASSUMPTION_MASKED | `hidden by PhaseCycles_M (opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54)` |
| tuning | `081acc82c604` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:242:51 | boundary_value | `2'b11` | `2'h0` | CERTIFIED_ESCAPE | `an output differs in cycle 6, and no assertion fails at any depth` |
| tuning | `334e13f86866` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:250:21 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 7, and no assertion fails at any depth` |
| tuning | `56df074ead23` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:251:21 | constant | `1'b0` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 7, and no assertion fails at any depth` |
| tuning | `5d721d91a4aa` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:258:19 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `ef49693200e6` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:260:13 | guard | `clr_i` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 8, and no assertion fails at any depth` |
| tuning | `0d4b191e9bf7` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:273:7 | case_default | `default: begin state_d = FsmErrorSt; esc_state_o = FsmError; fsm_error = 1'b1; end` | `there is no default` | EQUIV_UNDECIDED | `it is not known whether an output differs` |
| tuning | `f3a6a10f7876` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:274:19 | next_state | `FsmErrorSt` | `IdleSt` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `d0114f803093` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:274:19 | next_state | `FsmErrorSt` | `TerminalSt` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `74e6ef0478a7` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:275:23 | next_state | `FsmError` | `Idle` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| tuning | `5b89d9cbc182` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:275:23 | next_state | `FsmError` | `Phase3` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `065b14c379de` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:69:12 | guard | `cnt_clr` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| held-out | `20dde2c01d02` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:69:20 | guard | `&&` | `\|\|` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `5ab179787c04` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:69:23 | guard | `!cnt_en` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `0e201afeff70` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:148:19 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `f1698bf6f01c` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:153:24 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `528dabf6c66a` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:157:22 | guard | `timeout_en_i` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `8d6b4bfa1ee1` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:158:21 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `08a250767e17` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:171:37 | guard | `!clr_i` | `1'b1` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `155f4266545a` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:189:35 | index_off | `0` | `(0) + 1` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| held-out | `fa92da64d7ec` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:191:48 | relational | `==` | `!=` | CERTIFIED_ESCAPE | `an output differs in cycle 3, and no assertion fails at any depth` |
| held-out | `ec81fa60a4a9` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:204:23 | constant | `1'b1` | `1'b0` | ASSUMPTION_MASKED | `hidden by PhaseCycles_M (opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54)` |
| held-out | `ab199357c8ac` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:208:51 | boundary_value | `2'b01` | `2'h2` | CERTIFIED_ESCAPE | `an output differs in cycle 4, and no assertion fails at any depth` |
| held-out | `c6a4fe716197` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:216:21 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 5, and no assertion fails at any depth` |
| held-out | `d7ec7b0d46fe` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:221:23 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 6, and no assertion fails at any depth` |
| held-out | `b2315f7bf73d` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:225:51 | constant | `2'b10` | `2'b11` | CERTIFIED_ESCAPE | `an output differs in cycle 5, and no assertion fails at any depth` |
| held-out | `1e0c02e16567` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:225:51 | boundary_value | `2'b10` | `2'h0` | CERTIFIED_ESCAPE | `an output differs in cycle 5, and no assertion fails at any depth` |
| held-out | `15a93d54a733` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:234:21 | constant | `1'b1` | `1'b0` | CERTIFIED_ESCAPE | `an output differs in cycle 6, and no assertion fails at any depth` |
| held-out | `d513d4220c20` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:238:23 | constant | `1'b1` | `1'b0` | ASSUMPTION_MASKED | `hidden by PhaseCycles_M (opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54)` |
| held-out | `0ef5fd0178ae` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:240:35 | index_off | `3` | `(3) - 1` | ASSUMPTION_MASKED | `hidden by PhaseCycles_M (opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54)` |
| held-out | `e9d834166bf5` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:242:48 | relational | `==` | `!=` | CERTIFIED_ESCAPE | `an output differs in cycle 6, and no assertion fails at any depth` |
| held-out | `c710559849b3` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:242:51 | constant | `2'b11` | `2'b10` | CERTIFIED_ESCAPE | `an output differs in cycle 6, and no assertion fails at any depth` |
| held-out | `6a99b0710de5` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:242:51 | boundary_value | `2'b11` | `2'h1` | CERTIFIED_ESCAPE | `an output differs in cycle 6, and no assertion fails at any depth` |
| held-out | `ca6e923b3483` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:248:22 | guard | `cnt_ge` | `1'b1` | ASSUMPTION_MASKED | `hidden by PhaseCycles_M (opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54)` |
| held-out | `c6fff0f5734a` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:267:7 | case_item | `FsmErrorSt: begin esc_state_o = FsmError; fsm_error = 1'b1; end` | `the item FsmErrorSt is missing` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |
| held-out | `2b8a471654ab` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:276:21 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT_DESIGN | `no output differs, with no assume property` |

Split by seed and a secret salt (seed 20261227). 181 mutants generated, 181 drawn, 7 did not elaborate and 0 gave the netlist of the design; these are not counted. 0 gave the netlist of another mutant.

- Tuning bank: `153c23a76dfd6ee6eae818da5b88326e2184eda285b9a8ab324ab3f1a6197488`
- Held-out bank: `b75a53bf427fb7908c898c0ec7285e52cb087ab15b21a95c72e2c604f66642ba`

Effort budget of each proof: `smtbmc bitwuzla`; `abc pdr -l -F 400 -C 200000`, with k-induction up to 24 cycles. The wall clock decides no class.
Equivalence check: structural comparison and one induction step on the netlists after opt and opt_clean, then a miter of all outputs, first without any assume property and then with those of the suite; every proof is unbounded.
- Assumes: reset is active in the first cycle, if the config names a reset.
- Assumes: both circuits power up in the same, arbitrary state.
- Assumes: PROVEN_EQUIVALENT_DESIGN uses no assume property of a user, and only this class leaves the denominator of the certified kill rate.
- Assumes: ASSUMPTION_MASKED also uses the assume properties, on the design side only, and names those that hide the fault.

## Assurance of the assertions that pass

| Question | Result | Detail |
| --- | --- | --- |
| Assertions without a kill | 2 of 28 | 109 killed faults, each run against all assertions |
| Assertions with a dead clause | 8 of 28 | 8 of 108 clauses |
| Assumptions that hide something | 2 of 7 | each one taken out once |

| Finding | Name | Location | What was seen |
| --- | --- | --- | --- |
| Zero kills | `EscCntOut_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:85 | notices none of the 109 faults that the suite kills |
| Zero kills | `ErrorStIsTerminal_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:411 | notices none of the 109 faults that the suite kills |
| Dead clause | `ClassDisabledNoEsc_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:70 | the condition `!en_i` can be dropped from the trigger |
| Dead clause | `TimeoutEscTrig_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:78 | the property also holds while `accu_trig_i` is true, and it looks away then |
| Dead clause | `AccumEscTrig_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:82 | the property also holds while `accu_fail_i` is true, and it looks away then |
| Dead clause | `NoEscTrigBkwd_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:116 | the alternative `!timeout_en_i` is never needed |
| Dead clause | `NoEscBkwd_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:124 | the property also holds while `clr_i` is true, and it looks away then |
| Dead clause | `CheckPhase1_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:389 | the condition `esc_cnt_o >= phase_cyc_i[1]` can be dropped from the trigger |
| Dead clause | `CheckPhase2_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:396 | the condition `esc_cnt_o >= phase_cyc_i[2]` can be dropped from the trigger |
| Dead clause | `CheckPhase3_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:403 | the condition `esc_cnt_o >= phase_cyc_i[3]` can be dropped from the trigger |
| Over-constrained | `TimeoutCycles_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:51 | timeout_cyc_i: bits 31:4 are never 1 |
| Over-constrained | `PhaseCycles_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54 | phase_cyc_i: bits 127:4 are never 1 |

| Assertion | Trigger | Kills | Clauses checked | Dead |
| --- | --- | --- | --- | --- |
| `ClassDisabledNoEscTrig_A` | reached | 6 | 2 | 0 |
| `ClassDisabledNoEsc_A` | reached | 2 | 3 | 1 |
| `EscDisabledNoEsc_A` | reached | 1 | 2 | 0 |
| `TimeoutEscTrig_A` | reached | 16 (5 by it alone) | 8 | 1 |
| `AccumEscTrig_A` | reached | 6 | 7 | 1 |
| `EscCntOut_A` | always | 0 | 0 | 0 |
| `ClrCheck_A` | reached | 14 | 6 | 0 |
| `PhaseEscMap_A` | reached | 13 | 3 | 0 |
| `EscTrigBkwd_A` | reached | 15 | 6 | 0 |
| `NoEscTrigBkwd_A` | reached | 7 | 6 | 1 |
| `EscBkwd_A` | reached | 5 | 3 | 0 |
| `NoEscBkwd_A` | reached | 17 | 4 | 1 |
| `DecrNeverTrue_A` | always | 1 | 0 | 0 |
| `CntNext_A` | reached | 0 | 0 | 0 |
| `ClrFwd_A` | reached | 0 | 0 | 0 |
| `SetFwd_A` | reached | 0 | 0 | 0 |
| `IncrUpCnt_A` | reached | 0 | 0 | 0 |
| `IncrDnCnt_A` | reached | 0 | 0 | 0 |
| `UpCntIncrStable_A` | never | 0 | 0 | 0 |
| `DnCntIncrStable_A` | never | 0 | 0 | 0 |
| `ChangeBackward_A` | reached | 0 | 0 | 0 |
| `CntErrReported_A` | reached | 0 | 0 | 0 |
| `CheckClr_A` | reached | 15 | 6 | 0 |
| `CheckEn_A` | reached | 9 (3 by it alone) | 3 | 0 |
| `CheckAccumTrig0_A` | reached | 5 (2 by it alone) | 5 | 0 |
| `CheckAccumTrig1_A` | reached | 5 | 5 | 0 |
| `CheckTimeout0_A` | reached | 21 (9 by it alone) | 6 | 0 |
| `CheckTimeoutSt1_A` | reached | 8 | 6 | 0 |
| `CheckTimeoutSt2_A` | reached | 11 (4 by it alone) | 4 | 0 |
| `CheckTimeoutStTrig_A` | reached | 5 | 4 | 0 |
| `CheckPhase0_A` | reached | 5 (3 by it alone) | 4 | 0 |
| `CheckPhase1_A` | reached | 4 (3 by it alone) | 4 | 1 |
| `CheckPhase2_A` | reached | 4 (3 by it alone) | 4 | 1 |
| `CheckPhase3_A` | reached | 4 (3 by it alone) | 4 | 1 |
| `AccuFailToFsmError_A` | reached | 3 (2 by it alone) | 1 | 0 |
| `ErrorStIsTerminal_A` | reached | 0 | 1 | 0 |
| `ErrorStAllEscAsserted_A` | reached | 3 | 1 | 0 |
| `EscStateOut_A` | always | 23 (1 by it alone) | 0 | 0 |

Each of these stronger properties is proven for the design as it is:

| Assertion | Stronger property | Survivors that it would catch |
| --- | --- | --- |
| `ClassDisabledNoEsc_A` | `@(posedge clk_i) disable iff ((!rst_ni) !== '0) esc_state_o == Idle && !alert_handler_esc_timer.fsm_error \|-> !esc_sig_req_o` | none |
| `TimeoutEscTrig_A` | `@(posedge clk_i) disable iff ((!rst_ni \|\| clr_i \|\| accu_fail_i) !== '0) esc_state_o == Idle ##1 en_i && $rose(timeout_en_i) && (timeout_cyc_i > 0) ##1 timeout_en_i [*10] \|=> esc_has_triggered_q` | none |
| `AccumEscTrig_A` | `@(posedge clk_i) disable iff ((!rst_ni \|\| clr_i) !== '0) ##1 en_i && accu_trig_i && esc_state_o inside {Idle, Timeout} \|=> esc_has_triggered_q` | none |
| `NoEscTrigBkwd_A` | `@(posedge clk_i) disable iff ((!rst_ni) !== '0) !esc_trig_o \|-> !(esc_state_o inside {Idle, Timeout}) \|\| !en_i \|\| !accu_trig_i \|\| clr_i` | none |
| `NoEscBkwd_A` | `@(posedge clk_i) disable iff ((!rst_ni) !== '0) !esc_sig_req_o[esc_sel] \|-> !esc_en_i[esc_sel] \|\| esc_state_o != Phases[esc_map_i[esc_sel]] && esc_state_o != FsmError` | none |
| `CheckPhase1_A` | `@(posedge clk_i) disable iff ((!rst_ni) !== '0) !accu_fail_i && state_q == Phase1St && !clr_i \|=> state_q == Phase2St` | none |
| `CheckPhase2_A` | `@(posedge clk_i) disable iff ((!rst_ni) !== '0) !accu_fail_i && state_q == Phase2St && !clr_i \|=> state_q == Phase3St` | none |
| `CheckPhase3_A` | `@(posedge clk_i) disable iff ((!rst_ni) !== '0) !accu_fail_i && state_q == Phase3St && !clr_i \|=> state_q == TerminalSt` | none |

| Assumption | Location | Assertions that fail without it |
| --- | --- | --- |
| `TimeoutCycles_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:51 | TimeoutEscTrig_A |
| `TimeoutCyclesConst_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:52 | none within the depth |
| `PhaseCycles_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:54 | none within the depth |
| `PhaseCyclesConst_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:55 | none within the depth |
| `CrashdumpPhaseConst_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:57 | none within the depth |
| `EscSelConst_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:59 | none within the depth |
| `PhaseSelConst_M` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:60 | none within the depth |

- A dead clause is one without which an unbounded proof still succeeds. A clause that is needed has a counterexample.
- What can be reached, what rests on an assumption and what an assertion notices is checked up to formal.depth steps. A case that happens only later counts as one that does not happen.
- An assertion in an RTL file in which no fault is planted belongs to a library cell. It runs and can notice a fault, and it is not audited.
- An assertion without a kill notices none of the faults that were graded. Another fault may still break it.

## Assertions that may repeat the RTL

12 assertions were searched for an expression of 8 or more operators that is written like one in the design and proven equal to it. No assertion is left out of the grading.

## Stage 0: the design after elaboration

17 ports and 1 parameters, read from slang. attestation.json has each one with its width and its line.

| Rule | Subject | Decision | From |
| --- | --- | --- | --- |
| S0-CLOCK | `clk_i` | posedge, the only clock | opentitan/hw/ip/prim_generic/rtl/prim_flop.sv:15 |
| S0-RESET | `rst_ni` | asynchronous, active low | opentitan/hw/ip/prim_generic/rtl/prim_flop.sv:15 |
| S0-GENERATE | `unnamed` | built: LoopIteration | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:290 |
| S0-GENERATE | `unnamed` | built: LoopIteration | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:290 |
| S0-GENERATE | `unnamed` | built: LoopIteration | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:290 |
| S0-GENERATE | `unnamed` | built: LoopIteration | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:290 |
| S0-CHECKER | `i_alert_handler_esc_timer_assert_fpv` | checked with no parameters | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/tb/alert_handler_esc_timer_bind_fpv.sv:10 |

## The suite as it was read

38 of 40 assertions were checked, with 7 assumptions and 0 covers.
These signals of the suite have no driver and take any value: `opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:esc_sel`, `opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:phase_sel`.

Taken out by name in lemma.yaml, and not counted as checked:

| Statement | Location | Reason |
| --- | --- | --- |
| `TerminalState_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:98 | 'TerminalState_A' uses 'strong', which the open-source engine cannot check here; use one top-level \|-> or \|=>, bounded ## delays and boolean expressions |
| `CrashdumpTrigger_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:105 | 'CrashdumpTrigger_A' is clocked by the expression 'posedge esc_state_o == FsmError', and not by a clock |

## Assumptions

- rst_ni is active (low) in the first cycle (generated: src/lemma_reset_env.sv)
- Any `assume property` in the SVA files listed below.

## Inputs

| File | SHA-256 |
| --- | --- |
| `certified/lemma.yaml` | `582a27b86ce267a21e764ef54b73fc2e7e7e258b6431c02beabded6e097c89df` |
| `opentitan/hw/ip/prim/rtl/prim_assert.sv` | `d717d5dbcba3b5aa8a731ef9f8af18b036b49edef282f0a43a51f5ad2dd9bb40` |
| `opentitan/hw/ip/prim/rtl/prim_assert_dummy_macros.svh` | `cac4a930105da662547de873f0b80246074fb22df9a398663e1c8ac3e7998218` |
| `opentitan/hw/ip/prim/rtl/prim_assert_sec_cm.svh` | `25db89fe5f250c1bcbd808d0b4808206b9e85ac337b26e4ebb23f2ad569e1a13` |
| `opentitan/hw/ip/prim/rtl/prim_assert_standard_macros.svh` | `4835706249e017eae999256ea807c526a39a49729196fc0aa18bb8818de86ab6` |
| `opentitan/hw/ip/prim/rtl/prim_assert_yosys_macros.svh` | `d1fd8c350785a7c6d8cccc0b0c385392b71575397e7dc58c70f07716c8f9f3a3` |
| `opentitan/hw/ip/prim/rtl/prim_count.sv` | `d1004b35b275b79e45325e475f9570342e557d562ae66f8d332ea7f69a1c215a` |
| `opentitan/hw/ip/prim/rtl/prim_count_pkg.sv` | `8e465ed25b7d59f29faf0f315243a774cf0e50d178ec2068d8c71983cb2f18df` |
| `opentitan/hw/ip/prim/rtl/prim_fifo_assert.svh` | `4d695096c6582de1e723474e06ca002d3aa2cc87f85e9ffd25bb8c8275ff6118` |
| `opentitan/hw/ip/prim/rtl/prim_flop_macros.sv` | `2e8e6c2ee484899ae5d0020eaf0c9732c31537c60c30cb2a0a0acd2e92baee03` |
| `opentitan/hw/ip/prim/rtl/prim_sparse_fsm_flop.sv` | `7c9fdf97523bb5eac16f0d219668811a790c2b5bc591660340e75b1cf429d11f` |
| `opentitan/hw/ip/prim_generic/rtl/prim_flop.sv` | `fb37474bc9fd82e648f7fda5f935d83f0f9269fe9193e82a8d47e458151460a8` |
| `opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/tb/alert_handler_esc_timer_bind_fpv.sv` | `dd64d2e1544440f27cabd6feb430036a6b4042df9ae328b99586cd956e5f6fdb` |
| `opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv` | `78a33f53c956f78abab71c5d7fa17c23ba7f2e14111fccb8bcd89a8d026c8a36` |
| `opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv` | `5f14ff6296bd8f11740653243711b05de9fc3d9f7023a4c1fb05ebb8a1fbaa1b` |
| `opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_pkg.sv` | `5b22c3ee4a93c38fac03ac0fbffa492293e1dac5bc6c35d2de9f4fc875bf1475` |
| `opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_reg_pkg.sv` | `1e59306d6cbef1431c628c07132b2e194ea81528c279715d2d6f0db9e6ca81a2` |

## Hand-over files

| File in `export/` | SHA-256 |
| --- | --- |
| `bind_sva.sv` | `f7ec285e36f4005a032889a4e1377881d02f3914169bb4a7e0fb18915248aaf9` |
| `jasper_import.tcl` | `2c81f22b8ce445739316605f10a64c63ff9411fcfd0be22fdd74c52626b5adc4` |
| `questa_formal_import.tcl` | `a2d64507c2ad1e59aac392c17771441883d61d78973bdfa28426c745977d63e5` |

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
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module alert_handler_esc_timer -DSYNTHESIS -I../opentitan/hw/ip/prim/rtl -Wall -Wno-PINCONNECTEMPTY -Wno-UNUSEDPARAM -Wno-EOFNEWLINE -Wno-MISINDENT ../opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_reg_pkg.sv ../opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_count_pkg.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop.sv ../opentitan/hw/ip/prim/rtl/prim_count.sv ../opentitan/hw/ip/prim/rtl/prim_sparse_fsm_flop.sv ../opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module alert_handler_esc_timer -DSYNTHESIS -I../opentitan/hw/ip/prim/rtl --assert -Wno-fatal ../opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_reg_pkg.sv ../opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_pkg.sv ../opentitan/hw/ip/prim/rtl/prim_count_pkg.sv ../opentitan/hw/ip/prim_generic/rtl/prim_flop.sv <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv ../opentitan/hw/ip/prim/rtl/prim_sparse_fsm_flop.sv <output directory>/suite/opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv <output directory>/suite/opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/tb/alert_handler_esc_timer_bind_fpv.sv <output directory>/suite/opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv` |
| golden bmc | output directory | `sby -f golden_bmc.sby` |
| golden prove | output directory | `sby -f golden_prove.sby` |
| golden prove 1 | output directory | `sby -f golden_prove_1.sby` |
| golden prove 2 | output directory | `sby -f golden_prove_2.sby` |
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
