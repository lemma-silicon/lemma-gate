# How this benchmark was made

The question: does lemma-gate prove and grade assertions on a block with two unrelated clocks, on RTL
that somebody else wrote?

| | |
| --- | --- |
| Design | `cc_cdc_fifo_gray`, a FIFO between two clock domains with grey-coded pointers, unmodified. Two items deep, 2 bits wide, two synchronizer stages |
| Source | [pulp-platform/common_cells](https://github.com/pulp-platform/common_cells) at `1adcbe9310df0486372aece00843cb9bb19e2278`, 22 December 2026, and the synchronizer cell from [pulp-platform/tech_cells_generic](https://github.com/pulp-platform/tech_cells_generic) v0.2.14, the version in upstream's lock file. Solderpad Hardware License 0.51. [`manifest.json`](manifest.json) has the SHA-256 of every file |
| Clocks | `src_clk_i` and `dst_clk_i`. Each may tick at any step, alone or together with the other, or wait |
| Resets | `src_rst_ni` and `dst_rst_ni`, asynchronous. Both are active at the start, and each is released at any time after that |
| Checker | [`sva/cc_cdc_fifo_gray_sva.sv`](sva/cc_cdc_fifo_gray_sva.sv), **written for this benchmark**. It uses the ports only. Upstream ships no suite for this block |

The checker was written by the same model that wrote this release of lemma-gate, `claude-opus-5-6`,
with the RTL in sight. So this benchmark shows that the several-clock mode works. It is not a blind
run and not a grade of upstream's work. The benchmark with upstream's own assertions is
[`upstream_suite_alert_handler_esc_timer`](../upstream_suite_alert_handler_esc_timer/METHODOLOGY.md).

## The properties

Nine assertions: nothing is lost, made up, changed or out of order; both handshakes keep an offer
until it is taken; the state in reset; and an item or a free place is seen on the other side after a
few clock edges there. Two covers show that the FIFO can be full, and that two items can leave it in
a row.

Two assumptions say that no reset comes back after its release. The header of the RTL asks for that:
the module "must not be used if warm reset capabily is a requirement".

## The faults, and the verdict

[`lemma.yaml`](lemma.yaml) asks for 60 faults, and lemma-gate can make 54 in these six files, so all of
them were taken. 9 are not legal SystemVerilog, and 45 were graded: 38 are noticed, 3 are proven to
change nothing, and 4 escape.

**The gate verdict is FAIL.** The held-out half is at 14 of 17 (82.35 %), and the default threshold is
90 %. The checker was written before the first grade, and neither it nor the threshold was changed after
a result was known. These four escape:

| Fault | What changes | Why no assertion notices it |
| --- | --- | --- |
| `tc_sync.sv:38`, `1` to `2` | the synchronizer has one stage less, so an item arrives one edge earlier | the protocol is still right. This is a question for a structural CDC check |
| `cc_spill_register_flushable.sv:37`, `Bypass` to `1'b1` | the output register is gone | the checker says nothing about where registers are |
| `cc_spill_register_flushable.sv:72`, `\|\|` to `&&` | the output register takes a second item later, so `dst_valid_o` has gaps | the checker asks that an item arrives in time, and not for full throughput |
| `cc_binary_to_gray.sv:23`, `1'b0` to `1'b1` | the pointers do not start at 0 in grey code, so `src_ready_o` falls although the FIFO is empty | a gap of the checker. It happens if the destination reset is released and applied again before the first clock edge there, and the checker gives the source two edges to recover |

Before this grade there was a first one, on a sample of 30 of the same faults. Between the two,
lemma-gate itself changed: a reset between two clock edges now ends an assertion that is waiting, as the
standard asks.

## What this does not show

- **Not metastability.** The model has clocks that tick at any time, but every flip-flop takes a clean
  0 or 1. The random delay of a real synchronizer, setup and hold times, and two bits of a bus that
  arrive one cycle apart are not modelled.
- **Not a structural CDC check.** Whether every crossing has a synchronizer, and whether it is long
  enough, is a question for a CDC tool. The first fault in the table shows the difference.
- **Not checked by two parsers.** The two assumptions use `$global_clock`. slang reads the checker, and
  Verilator does not know that function. A commercial tool needs a `global clocking` block for it.
- **One small size.** The proofs hold for two items of 2 bits with two synchronizer stages. Nothing
  is said about other parameters.
- **Upstream's own three assertions are off.** Two check the parameters, and one checks a flush input
  that this FIFO ties to 0.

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
python3 benchmarks/replay_certified.py multiclock_cdc_fifo_gray
```
