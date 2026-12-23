# How this suite was written

- **Author.** No API key was configured. Claude Opus 5.6 wrote every answer in a
  Claude Code session, through the `mailbox` provider of `lemma-agent`. The loop,
  the prompts and the gate are the same as with an API provider.
- **What the author read before sealing.** The TL-UL documentation, the header comment,
  parameters and ports of `tlul_adapter_sram`, the interface packages, and the ECC
  function in `prim_secded_pkg`. The RTL bodies were not opened. The model may know
  OpenTitan from its training data.
- **What the feedback shows by design.** The mutated source line of each surviving
  tuning mutant, so single lines of RTL were visible from round 1 on.

## A discarded run, and what it leaked

The first run was stopped after round 1. Its counterexample traces held internal
signals of the design, which breaks the port-only rule. The gate now removes them
(`AgentSession._visible`, with a regression test), and the run was started again with
a new salt, so the held-out split is a new one.

The restart does not undo what the author saw:

- The author had read internal signal names and values in three of those traces
  (`a_legal_request_forwarded`, `a_intg_no_false_alert`, `a_rmw_write_after_read`).
- The plan and the round 1 checker were written before that and were submitted again
  unchanged. The checkers of round 2 and later were written after it.
- The discarded run was deleted, so its transcript is not part of this bundle.

So this suite is port-only in what it refers to, which the gate checks. It is not a
clean demonstration that the author worked from the ports alone.

## Mistakes that the sealed files still contain

The sealed checker cannot be changed, so these stay in it:

- Its header lists a "suspected defect C" about `rmw_intg_error_o`. **C is not a defect.**
  The adapter registers `rmw_intg_chk_en_i` while the bus is idle, and the rejected
  assertions compared the alert with the present value. The RTL, read after sealing,
  explains every trace.
- For that reason no version of `a_rmw_alert` was sound. The plan trace counts ERR6 as
  covered, but only "no false alert" is proven. That the alert is raised is not proven.
- The plan gives "README, Explicit Error Cases" as the source of ERR7. That section does
  not mention memory errors.

## Other conditions

- Each draft was compiled against the empty port stub before it was submitted.
- The environment makes two assumptions about the memory: read data comes only for an
  open granted read, and none comes in reset. There are none about the TL-UL host.
- Readback is off (`EnableReadback = 0`).
- The Jasper and Questa scripts were checked for portability only. They were not run.
