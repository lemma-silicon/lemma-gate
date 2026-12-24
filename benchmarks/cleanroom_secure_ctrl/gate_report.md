# lemma-gate report: `secure_reg_alert_ctrl`

**Verdict: PASS**

- Attestation SHA-256: `8455d15e08f21eb3b7ce829766c08fba7d3d5440a904e15a19408dcd942d3a7c`
- Cross-host SHA-256: `c2d17ec98cebeffa0a08b14e5ddd1af944e6e4d971f908875d795f7dd1718caa`
- Git commit: `not in a git commit`

| Stage | Status | Detail |
| --- | --- | --- |
| Lint and elaboration | PASS | 0 message(s) |
| SVA portability | PASS | 0 finding(s) |
| Port-only SVA | PASS | 0 problem(s) |
| Golden soundness | PASS | 91 assertion(s); BMC PASS, unbounded proof PASS |
| Non-vacuity | PASS | 123/123 covers and triggers reached |
| Tuning kill rate | PASS | raw 114/117 = 97.44%; effective 114/114 = 100.00% (threshold 85.00% on effective) |
| Held-out kill rate | PASS | raw 75/77 = 97.40%; effective 75/75 = 100.00% (threshold 85.00% on effective) |

## Mutants that were not killed

| Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tuning | 117 | 114 | 3 | 0 | 0 | 97.44% | 100.00% |
| held-out | 77 | 75 | 2 | 0 | 0 | 97.40% | 100.00% |

### By fault class

| Fault class | Split | Mutants | KILLED | PROVEN_EQUIVALENT | SURVIVED_REAL | EQUIV_UNDECIDED | Raw kill rate | Effective kill rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| operator | tuning | 43 | 42 | 1 | 0 | 0 | 97.67% | 100.00% |
| operator | held-out | 30 | 28 | 2 | 0 | 0 | 93.33% | 100.00% |
| temporal | tuning | 12 | 12 | 0 | 0 | 0 | 100.00% | 100.00% |
| temporal | held-out | 7 | 7 | 0 | 0 | 0 | 100.00% | 100.00% |
| cwe_1262_lock_bypass | tuning | 15 | 15 | 0 | 0 | 0 | 100.00% | 100.00% |
| cwe_1262_lock_bypass | held-out | 10 | 10 | 0 | 0 | 0 | 100.00% | 100.00% |
| cwe_1280_access_guard | tuning | 26 | 26 | 0 | 0 | 0 | 100.00% | 100.00% |
| cwe_1280_access_guard | held-out | 17 | 17 | 0 | 0 | 0 | 100.00% | 100.00% |
| cwe_1271_reset_leak | tuning | 21 | 19 | 2 | 0 | 0 | 90.48% | 100.00% |
| cwe_1271_reset_leak | held-out | 13 | 13 | 0 | 0 | 0 | 100.00% | 100.00% |

### Survivors

| Split | Id | Location | Operator | Original | Mutant | Class |
| --- | --- | --- | --- | --- | --- | --- |
| tuning | `c1dff5e6e8ae` | rtl/secure_reg_alert_ctrl.sv:121:19 | guard | `accept` | `1'b1` | PROVEN_EQUIVALENT |
| tuning | `fe958a397ccd` | rtl/secure_reg_alert_ctrl.sv:245:7 | not_reset | `payload_q <= '0` | `payload_q is not reset` | PROVEN_EQUIVALENT |
| tuning | `0bf53f6190d5` | rtl/secure_reg_alert_ctrl.sv:245:20 | constant | `'0` | `'1` | PROVEN_EQUIVALENT |
| held-out | `d37d4df05f44` | rtl/secure_reg_alert_ctrl.sv:199:17 | constant | `32'h0` | `32'h1` | PROVEN_EQUIVALENT |
| held-out | `7cc08ff8119f` | rtl/secure_reg_alert_ctrl.sv:209:41 | constant | `32'h0` | `32'h1` | PROVEN_EQUIVALENT |

Split by seed and a secret salt (seed 20261225). 212 mutants generated, 212 drawn, 18 did not elaborate and 0 gave the netlist of the design; these are not counted. 0 gave the netlist of another mutant.

- Tuning bank: `ef313adb68bbc86ec7db585d49938696c743a6caabaff97d590b9db9cc6fa79e`
- Held-out bank: `a506e14f89f4107117dc20436cc03dd0f48351df865f5c59bfa08e8fb894916e`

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
| `lemma.yaml` | `e3a3f3e12a82d988fe0309de594ad09882e7772c3086dfe1cca28584d55f6612` |
| `lemma_proposal.sv` | `15cce3f445bc492621cf4d826da66d870b76c3f2e93c7f7ed1508083409377ec` |
| `rtl/secure_reg_alert_ctrl.sv` | `67f26eb1feaf67ffd55d34be20ff84506b8e57562377ca523d4c0ca88b790787` |

## Hand-over files

| File in `export/` | SHA-256 |
| --- | --- |
| `bind_sva.sv` | `90eda8889ea903e3fce9728f8dd1351713f7cffe9307ccadd752a4d15a664f54` |
| `jasper_import.tcl` | `ffa527b1e38f44c29116c3179f098034ce247807948776857dae4001b09d260d` |
| `questa_formal_import.tcl` | `0cffbc0bc0eceb5d6652b8fbea0dd73abf250c9591d04a2982689f0426f5d6ca` |

Checked for portability as source text. Not run in a commercial tool.

## Tools

| Tool | Version |
| --- | --- |
| bitwuzla | 0.9.1 |
| lemma-gate | 0.5.0 |
| sby | SBY v0.71-7-gb21f778 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab, Release, Clang /usr/local/osxcross/target/bin/aarch64-apple-darwin25.5-clang++ 21.1.8) |
| z3 | Z3 version 4.15.5 - 64 bit |

## Replay

| Step | Run in | Command |
| --- | --- | --- |
| full gate | config directory | `lemma-gate check --config lemma.yaml` |
| lint, RTL only | config directory | `verilator --lint-only --quiet --top-module secure_reg_alert_ctrl -Wall rtl/secure_reg_alert_ctrl.sv` |
| lint, RTL with SVA | config directory | `verilator --lint-only --quiet --top-module secure_reg_alert_ctrl --assert -Wno-fatal rtl/secure_reg_alert_ctrl.sv <output directory>/proposal/lemma_proposal.sv` |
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
