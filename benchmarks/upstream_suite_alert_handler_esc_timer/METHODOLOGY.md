# How this benchmark was made

The question: a block has a formal suite from its own authors, and every assertion passes. Which
faults would that suite not notice?

No assertion was written for this benchmark, by a person or by a model. No file of OpenTitan was
changed. No model takes part in the grade.

| | |
| --- | --- |
| Design | `alert_handler_esc_timer` of OpenTitan Earlgrey, unmodified |
| Source | [lowRISC/opentitan](https://github.com/lowRISC/opentitan) at `e73a27bade715c15bfb8e867dfc06d23c85257b4`, 23 December 2026, Apache-2.0. [`manifest.json`](manifest.json) has the SHA-256 of every file |
| Suite | every assertion that upstream has for this block: the checker of its FPV environment with its bind file, the assertions inside the RTL, and those of the counter cell in it |
| Command | the one in [`replay.py`](replay.py). It wrote [`lemma.yaml`](lemma.yaml) and every result here |

```sh
lemma-gate mirror opentitan/hw --sva opentitan/hw/top_earlgrey/ip_autogen/alert_handler/fpv \
  --top alert_handler_esc_timer --target alert_handler_esc_timer --sva-define FPV_ON \
  --strict-coverage cwe_1262,cwe_1280,cwe_1271,temporal --max-mutants 300 --depth 24 --out-dir .
```

`bind_sva.sv` is upstream's checker with its macros expanded, as lemma-gate hands it on. It is the
work of the lowRISC contributors under Apache-2.0 ([`LICENSE.opentitan`](LICENSE.opentitan)).

## The assertions

| | |
| --- | ---: |
| Written upstream and present in this configuration | 40 |
| Checked here, each with an unbounded proof | 38 |
| Set aside, because the open-source engine cannot read them | 2 |

The two that are set aside are named in every report:

- `TerminalState_A` is a liveness property (`strong(##[1:$] ...)`).
- `CrashdumpTrigger_A` uses `posedge esc_state_o == FsmError` as its clock.

A commercial tool can read both. So we checked what the first one could add: written with a bound of
40 cycles, it holds on the design and would notice 1 of the 36 surviving faults (line 187, `cnt_en`
from 1 to 0). That bounded form is our own, so it is not in the grade. For the second one we have no
such form. Its attempts start only when the state machine enters `FsmError`, a state that it never
leaves, so its `##1` finds no second clock event.

The seven assumptions of the upstream checker are used as they are.

## The faults

[`lemma.yaml`](lemma.yaml) plants faults in `alert_handler_esc_timer.sv` only, because this is the
block that the suite is for. lemma-gate can make 265 faults there, and all of them were taken. This
is a census and not a sample:

| | |
| --- | ---: |
| Made | 265 |
| In a branch that this configuration does not build | 155 |
| Not legal SystemVerilog after the change | 3 |
| Graded | 107 |

Strict coverage was asked for the classes CWE-1262, CWE-1280, CWE-1271 and `temporal`. The block has
places for CWE-1280 faults only: it has no lock register, and its registers and outputs give no place
for the reset and timing faults that lemma-gate makes. A report with "0" there says nothing good or
bad about the suite.

Each fault is one small change in one line. "Survived" means that all 38 assertions still pass. It is
then compared with the design: either it is proven to be the same at every port, or there is a trace
that shows the difference. [`witnesses.json`](witnesses.json) and `report.html` have those traces.

One example shows why this is worth a look. At line 141 the default of the error flag `fsm_error`
becomes 1. No other line sets it back to 0, so all four escalation signals are always on. Every
assertion still passes: `ClassDisabledNoEsc_A`, `EscDisabledNoEsc_A` and `EscBkwd_A` make an exception
whenever that same flag is set, and no assertion says when the flag may be set. Any simulation that
looks at the escalation signals should notice this at once.

lemma-gate splits every bank in two halves, a tuning set and a held-out set. That matters if somebody
writes assertions against the first half. Nobody did here, so read both halves together.

## What this does not show

- **It is not a review of OpenTitan's verification.** OpenTitan also has simulation (UVM), a
  testbench for the whole alert handler, and FPV of other blocks. Many of these faults may be noticed
  there. This grade is about the 38 assertions of this one block.
- **It shows no bug in OpenTitan.** Every assertion that was checked holds on the design. The faults
  are planted.
- **A surviving fault is not always worth an assertion.** For example, many survivors change when the
  latch for the crash dump is set, or how the counter is cleared in a state in which it is not used
  for a time-out.
- **A dead clause is not an error.** Each one says that the assertion would hold without it. Authors
  write such a clause on purpose, for example to say in which case the property is meant.
- **The two assumptions that hide cases are deliberate.** They stand below the comment "constrain the
  state-spaces" and keep each time-out below 10 cycles. The audit lists the input bits that are
  therefore never 1.
- **Two assertions are never triggered here** (`UpCntIncrStable_A` and `DnCntIncrStable_A` in
  `prim_count`). This is known upstream: issue
  [#22824](https://github.com/lowRISC/opentitan/issues/22824) says that a 32-bit counter cannot reach
  its end in a proof.
- **The block was chosen by hand.** We looked for a block of an active project that has a suite from
  its own authors, that the open-source tools can read, and that is small enough for all faults. We
  tried the tool on this block while it was being built, and changed the tool until it read the suite
  completely. Before that we read the suites of three more OpenTitan blocks (`rv_timer`,
  `prim_fifo_sync`, `rv_plic`) and ran none of them, so this is not the worst of several grades.
- lemma-gate models one clock here, and a reset that is active in the first cycle and free after that.

## The same suite under LVEF 2.0

This page is about the record of its own release. `certified/` has a second one, made with lemma-gate
1.0: every fault that can be graded, and for each survivor a proof that has no depth limit.

- **The same:** the RTL, the assertions, the assumptions, and the files that get faults.
- **Different:** the method, more classes of faults, another seed, the policy profile `milestone`, and
  longer time limits.
- **Fixed before the run:** `lemma.yaml` and the hash of the hidden half in `holdout_commitment.json`.
  The salt behind it was added with the record, as `revealed_salt.txt`.

The two rates must not stand in one trend. An assumption that hides a fault left the old rate alone,
and counts against the new one.

```sh
python3 benchmarks/replay_certified.py upstream_suite_alert_handler_esc_timer
```
