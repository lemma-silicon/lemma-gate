# A sample portfolio

[`portfolio_report.html`](portfolio_report.html) is what `lemma-gate portfolio` makes of [`portfolio.yaml`](portfolio.yaml). Download the folder and open the page from your disk. It loads nothing.

**What is real.** The records of `axil_regs`, `esc_timer` and `cdc_fifo_gray` are runs of lemma-gate 0.9.0, and every number on the pages comes from them. `make_sample.py` makes all files again.

**What is made up.** The two planned modules and the names of the teams, so that the page has something to count that nobody has graded. No person has reviewed the records, and the page says so.

| Module | What it is | Shows |
| --- | --- | --- |
| `axil_regs` | the [reference project](../axi_lite_handshake), with a policy that asks for a second run. The baseline is the same project without the assertion `a_r_misaligned` | a comparison of two records that differ only in the assertions |
| `esc_timer` | OpenTitan's escalation timer with its upstream assertions, see the [benchmark](../../benchmarks/upstream_suite_alert_handler_esc_timer/METHODOLOGY.md) | a result that needs a review, and a baseline from before LVEF 1.0 |
| `cdc_fifo_gray` | a FIFO between two clocks, see the [benchmark](../../benchmarks/multiclock_cdc_fifo_gray/METHODOLOGY.md) | the same method with two clocks |

Each folder has the record, the full report and the two pages for a manager:

- [`axil_regs/executive.html`](axil_regs/executive.html)
- [`esc_timer/executive.html`](esc_timer/executive.html)
- [`cdc_fifo_gray/executive.html`](cdc_fifo_gray/executive.html)

Nothing here is a review of OpenTitan or of the PULP platform. Both projects also have other tests, which may notice what these assertions do not.
