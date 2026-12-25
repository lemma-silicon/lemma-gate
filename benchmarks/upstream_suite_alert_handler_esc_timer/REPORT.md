# lemma-gate report: `alert_handler_esc_timer`

**Verdict: FAIL**

- Attestation SHA-256: `4318c1895ea1b83cf4d01a004572a22d5c8d600b6da82797653db88b1d20b658`
- Cross-host SHA-256: `51db598011f7c79736cb91fb880047a4d7aa1d5f8b77ff5036393032a4877336`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 17 message(s), waived: PINCONNECTEMPTY, UNUSEDPARAM |
| SVA portability | PASS | 0 finding(s) |
| Golden soundness | PASS | 39 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 33/35 covers and triggers reached |
| Tuning kill rate | FAIL | raw 35/65 = 53.85%; effective 35/56 = 62.50% (threshold 90.00% on effective) |
| Held-out kill rate | FAIL | raw 24/42 = 57.14%; effective 24/39 = 61.54% (threshold 90.00% on effective) |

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
- mutation: tuning effective kill rate 62.50% is below 90.00%
- mutation: held_out effective kill rate 61.54% is below 90.00%

## Mutants that were not killed

| Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 65 | 35 | 9 | 21 | 0 | 53.85% | 62.50% |
| held-out | 42 | 24 | 3 | 15 | 0 | 57.14% | 61.54% |

### Strict coverage

Every mutant of these classes was examined, and every one that can be graded was graded. Not gradable: it does not elaborate, changes nothing, or is the same circuit as another mutant.

| Fault class | Generated | Outside the cone | Not gradable | Graded | Killed | Proven equivalent | Gaps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| cwe_1262_lock_bypass | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| cwe_1271_reset_leak | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| cwe_1280_access_guard | 9 | 0 | 1 | 8 | 5 | 2 | 1 |
| temporal | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

### By fault class

| Fault class | Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 60 | 32 | 8 | 20 | 0 | 53.33% | 61.54% |
| operator | held-out | 39 | 22 | 2 | 15 | 0 | 56.41% | 59.46% |
| cwe_1280_access_guard | tuning | 5 | 3 | 1 | 1 | 0 | 60.00% | 75.00% |
| cwe_1280_access_guard | held-out | 3 | 2 | 1 | 0 | 0 | 66.67% | 100.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class |
| --- | --- | --- | --- | --- | --- | --- |
| tuning | `92720e27f8cb` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:69:12 | guard | `cnt_clr` | `1'b1` | SURVIVED_REAL |
| tuning | `1d7542a51ad8` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:69:20 | guard | `&&` | `\|\|` | SURVIVED_REAL |
| tuning | `8dcf6478a00f` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:69:23 | guard | `!cnt_en` | `1'b1` | SURVIVED_REAL |
| tuning | `443074e7a4c2` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:70:23 | guard | `cnt_en` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `c2ee2a993969` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:74:23 | constant | `1` | `2` | SURVIVED_REAL |
| tuning | `0a7abbd652c0` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:141:19 | constant | `1'b0` | `1'b1` | SURVIVED_REAL |
| tuning | `42ecf436fe5d` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:148:19 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |
| tuning | `4956d73d858c` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:157:22 | guard | `timeout_en_i` | `1'b1` | SURVIVED_REAL |
| tuning | `d9625a03a254` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:157:38 | guard | `!cnt_ge` | `1'b1` | SURVIVED_REAL |
| tuning | `a446217523dd` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:158:21 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| tuning | `ffe49d6e1afd` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:171:37 | guard | `!clr_i` | `1'b1` | SURVIVED_REAL |
| tuning | `1b7995a422d0` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:173:24 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| tuning | `9fe1cd2b32de` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:174:24 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| tuning | `9e2738d3cacd` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:189:35 | constant | `0` | `1` | SURVIVED_REAL |
| tuning | `3ed443ac192d` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:191:51 | constant | `2'b00` | `2'b01` | SURVIVED_REAL |
| tuning | `db934428dfd9` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:197:22 | guard | `cnt_ge` | `1'b1` | SURVIVED_REAL |
| tuning | `82163ea3cd44` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:204:23 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |
| tuning | `1b938176c8d2` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:206:35 | constant | `1` | `2` | PROVEN_EQUIVALENT |
| tuning | `0d5f66bc3a09` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:208:48 | relational | `==` | `!=` | SURVIVED_REAL |
| tuning | `a99c0148cf41` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:208:51 | constant | `2'b01` | `2'b00` | SURVIVED_REAL |
| tuning | `6a200c571510` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:214:22 | guard | `cnt_ge` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `1b17937070a9` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:216:21 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| tuning | `d8db832774c4` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:221:23 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| tuning | `0a4755ba93e3` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:223:35 | constant | `2` | `3` | PROVEN_EQUIVALENT |
| tuning | `735fae369423` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:225:51 | constant | `2'b10` | `2'b11` | SURVIVED_REAL |
| tuning | `a3073239cdd7` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:238:23 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |
| tuning | `b887dd9752c4` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:242:48 | relational | `==` | `!=` | SURVIVED_REAL |
| tuning | `1923afbe053d` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:250:21 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| tuning | `f5c1b83a0901` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:258:19 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |
| tuning | `168101f461df` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:283:24 | ignored | `cnt_error` | `1'b0` | PROVEN_EQUIVALENT |
| held-out | `b3dddd40946c` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:71:26 | constant | `1` | `2` | SURVIVED_REAL |
| held-out | `34dabc4756c5` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:142:25 | constant | `1'b0` | `1'b1` | SURVIVED_REAL |
| held-out | `e7bea83202c5` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:151:36 | guard | `!clr_i` | `1'b1` | SURVIVED_REAL |
| held-out | `add7031d6383` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:153:24 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| held-out | `32306e68031a` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:171:29 | guard | `en_i` | `1'b1` | SURVIVED_REAL |
| held-out | `3f5bbb515a71` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:187:23 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| held-out | `3bb0fd028f20` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:191:48 | relational | `==` | `!=` | SURVIVED_REAL |
| held-out | `09bf4de636ae` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:199:21 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| held-out | `e54f540316cc` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:200:21 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| held-out | `f7d4d5dabde7` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:217:21 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| held-out | `d5f83d4a4cfc` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:225:48 | relational | `==` | `!=` | SURVIVED_REAL |
| held-out | `27952f05eca7` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:232:22 | guard | `cnt_ge` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `b227d4961882` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:234:21 | constant | `1'b1` | `1'b0` | SURVIVED_REAL |
| held-out | `f840d1a920b1` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:242:51 | constant | `2'b11` | `2'b10` | SURVIVED_REAL |
| held-out | `28dbf69e5bc3` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:248:22 | guard | `cnt_ge` | `1'b1` | PROVEN_EQUIVALENT |
| held-out | `2fbc0395f3ef` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:251:21 | constant | `1'b0` | `1'b1` | SURVIVED_REAL |
| held-out | `619091710044` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:260:13 | guard | `clr_i` | `1'b1` | SURVIVED_REAL |
| held-out | `a3314cdd551a` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:276:21 | constant | `1'b1` | `1'b0` | PROVEN_EQUIVALENT |

Split by public seed (seed 1). 265 mutants generated, 265 drawn, 3 did not elaborate and 155 gave the netlist of the design; these are not counted. 0 gave the netlist of another mutant.

- Tuning bank: `ffb9c2dd8ebad1f401f935f3773b14a7da7b87022d8ce5ad2348f9b2ddf065e3`
- Held-out bank: `b24f81c102ea84807eba8b32fa0e9131276059df9a389ce34a519d0dfe3ded23`

Equivalence check: miter of all outputs, unbounded proof with abc pdr.
- Assumes: the assume properties of the SVA files, on the design side only.
- Assumes: reset is active in the first cycle, if the config names a reset.
- Assumes: both circuits power up in the same, arbitrary state.

## Assurance of the assertions that pass

| Question | Result | Detail |
| --- | --- | --- |
| Assertions without a kill | 5 of 28 | 59 killed faults, each run against all assertions |
| Assertions with a dead clause | 8 of 28 | 8 of 108 clauses |
| Assumptions that hide something | 2 of 7 | each one taken out once |

| Finding | Name | Location | What was seen |
| --- | --- | --- | --- |
| Zero kills | `EscCntOut_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:85 | notices none of the 59 faults that the suite kills |
| Zero kills | `ClrCheck_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv:90 | notices none of the 59 faults that the suite kills |
| Zero kills | `CheckClr_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:317 | notices none of the 59 faults that the suite kills |
| Zero kills | `ErrorStIsTerminal_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:411 | notices none of the 59 faults that the suite kills |
| Zero kills | `EscStateOut_A` | opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv:429 | notices none of the 59 faults that the suite kills |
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
| `ClassDisabledNoEscTrig_A` | reached | 4 | 2 | 0 |
| `ClassDisabledNoEsc_A` | reached | 2 | 3 | 1 |
| `EscDisabledNoEsc_A` | reached | 1 | 2 | 0 |
| `TimeoutEscTrig_A` | reached | 12 (5 by it alone) | 8 | 1 |
| `AccumEscTrig_A` | reached | 5 | 7 | 1 |
| `EscCntOut_A` | always | 0 | 0 | 0 |
| `ClrCheck_A` | reached | 0 | 6 | 0 |
| `PhaseEscMap_A` | reached | 8 | 3 | 0 |
| `EscTrigBkwd_A` | reached | 10 | 6 | 0 |
| `NoEscTrigBkwd_A` | reached | 5 | 6 | 1 |
| `EscBkwd_A` | reached | 4 | 3 | 0 |
| `NoEscBkwd_A` | reached | 11 | 4 | 1 |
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
| `CheckClr_A` | reached | 0 | 6 | 0 |
| `CheckEn_A` | reached | 7 (3 by it alone) | 3 | 0 |
| `CheckAccumTrig0_A` | reached | 2 | 5 | 0 |
| `CheckAccumTrig1_A` | reached | 2 | 5 | 0 |
| `CheckTimeout0_A` | reached | 16 (9 by it alone) | 6 | 0 |
| `CheckTimeoutSt1_A` | reached | 6 | 6 | 0 |
| `CheckTimeoutSt2_A` | reached | 7 (2 by it alone) | 4 | 0 |
| `CheckTimeoutStTrig_A` | reached | 2 | 4 | 0 |
| `CheckPhase0_A` | reached | 2 (1 by it alone) | 4 | 0 |
| `CheckPhase1_A` | reached | 1 (1 by it alone) | 4 | 1 |
| `CheckPhase2_A` | reached | 1 (1 by it alone) | 4 | 1 |
| `CheckPhase3_A` | reached | 1 (1 by it alone) | 4 | 1 |
| `AccuFailToFsmError_A` | reached | 1 (1 by it alone) | 1 | 0 |
| `ErrorStIsTerminal_A` | reached | 0 | 1 | 0 |
| `ErrorStAllEscAsserted_A` | reached | 4 | 1 | 0 |
| `EscStateOut_A` | always | 0 | 0 | 0 |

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
| `lemma.yaml` | `eacfd6b544a88dec4dccb13fa61609135b9ba62b0f3f31ac7153df48e95520c6` |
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
| lemma-gate | 0.8.0 |
| sby | SBY v0.71-7-gb21f778 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/target/bin/aarch64-apple-darwin25.5-clang++ 21.1.8) |
| z3 | Z3 version 4.15.5 - 64 bit |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module alert_handler_esc_timer -DSYNTHESIS -Iopentitan/hw/ip/prim/rtl -Wall -Wno-PINCONNECTEMPTY -Wno-UNUSEDPARAM opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_reg_pkg.sv opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_pkg.sv opentitan/hw/ip/prim/rtl/prim_count_pkg.sv opentitan/hw/ip/prim_generic/rtl/prim_flop.sv opentitan/hw/ip/prim/rtl/prim_count.sv opentitan/hw/ip/prim/rtl/prim_sparse_fsm_flop.sv opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module alert_handler_esc_timer -DSYNTHESIS -Iopentitan/hw/ip/prim/rtl --assert -Wno-fatal opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_reg_pkg.sv opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_pkg.sv opentitan/hw/ip/prim/rtl/prim_count_pkg.sv opentitan/hw/ip/prim_generic/rtl/prim_flop.sv <output directory>/suite/opentitan/hw/ip/prim/rtl/prim_count.sv opentitan/hw/ip/prim/rtl/prim_sparse_fsm_flop.sv <output directory>/suite/opentitan/hw/top_earlgrey/ip_autogen/alert_handler/rtl/alert_handler_esc_timer.sv <output directory>/suite/opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/tb/alert_handler_esc_timer_bind_fpv.sv <output directory>/suite/opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv/vip/alert_handler_esc_timer_assert_fpv.sv` |
| golden bmc | output directory | `sby -f golden_bmc.sby` |
| golden prove | output directory | `sby -f golden_prove.sby` |
| golden prove 1 | output directory | `sby -f golden_prove_1.sby` |
| golden prove 2 | output directory | `sby -f golden_prove_2.sby` |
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
