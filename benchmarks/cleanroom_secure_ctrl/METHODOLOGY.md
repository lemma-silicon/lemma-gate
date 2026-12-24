# How this benchmark was made

The question: how many faults can a model find in a block that nobody has published before, if it
starts with no assertion and gets a specification and the port list, but no RTL?

The benchmark on [OpenTitan `rv_timer`](../opentitan_rv_timer/METHODOLOGY.md) has a limit that no
sandbox can remove: OpenTitan is public, so the model may have seen its RTL in training. The design
here, `secure_reg_alert_ctrl`, was written on 24 December 2026 for this run. No training data can
hold it.

## Rules fixed before the run

The RTL, the specification, the three defective designs and `lemma.yaml` were committed first, and
then `PREREGISTRATION.json`, before the model got its first prompt. The registration fixes the
model, the threshold, the number of rounds, and the SHA-256 of the config, of the RTL, of both sets
of mutants, of the salt, and of lemma-gate itself. `lemma-agent run` compares all of these before
the first prompt, and stops if one is different or if the file is not committed.

| | |
| --- | --- |
| Design | `secure_reg_alert_ctrl`, 285 lines of SystemVerilog, written for this benchmark |
| Start | no assertion |
| Model | `claude-opus-5-6`, effort `xhigh`, no fallback |
| Rounds | at most 4 |
| Faults | 212 mutants in five classes, of which 18 did not elaborate; 117 for the rounds, 77 held out |
| Pass | every stage of the gate passes, and in both sets at least 85 % of the mutants that are not proven equivalent are killed |

## What the model saw

- `spec/SPEC.md`, which describes the behaviour at the ports and the registers that software sees.
- The port list, as in `spec/ports.svh`.
- After each round: traces of the ports for its own false assertions, the names of its own
  assertions that were vacuous or not proven, and one port-level witness for each surviving tuning
  mutant that is not proven equivalent.

It did not see the RTL, the fault classes, the number of held-out mutants, or that defective designs
exist. lemma-gate checks every response for lines and internal names of the RTL before it leaves.
`tests/test_cleanroom_secure_ctrl.py` checks the published prompts again: none holds a line of the
RTL or one of its internal names, unless the model had written that name itself before.

Each prompt went to a new `claude -p --model claude-opus-5-6 --tools ""` process without settings,
memory or session, in an empty directory in `/tmp`. Its sandbox could not read this repository, the
output of the run, the salt, or the sessions in which the design was written. The program adds a
short text of its own to each prompt: the name of the empty directory, the operating system, the
date, the name of the model and the account. That text is not in the transcript.

## What happened in the run

The registration was committed and pushed at 12:43 UTC on 24 December 2026. GitHub
[started CI for that commit](https://github.com/lemma-silicon/lemma-gate/actions/runs/51587566879)
at 12:43:53 UTC, and the run started at 12:44:05 UTC. It took 14 minutes, it was not interrupted,
and no answer came from another model.

1. **Round 0.** No assertion: 0 of 117 tuning mutants killed.
2. **Round 1.** The model planned 53 obligations and wrote 91 assertions and 34 covers. lemma-gate
   rejected none of them. The suite killed 114 tuning mutants, and the other 3 are proven
   equivalent to the design.

lemma-agent stops when no other mutant is left, so there was no round 2, and the model never got a
witness. The suite was sealed and graded once on the held-out mutants. The operator read the
prompts and the answers during the run, and changed nothing that the run used: `evidence.json`
holds the same hash of lemma-gate as the registration.

## The bug hunt

`bug_hunt.py` runs the sealed suite, unchanged, on the three designs in `bugs/`. They were
committed before the run, and no prompt mentions them. Every assertion is checked up to cycle 15.
The script then replays the shortest counterexample on the correct and the defective design side by
side, and requires that the defective one gives the same outputs again. The first failing assertion
is the first by name if several fail in the same cycle.

The first version of the script read the failing assertions from the summary of SBY, which names only
a few of them. CI on x64 Linux therefore listed others than the Mac. The script now reads the log of
the engine. The verdicts and the cycles stayed the same, the lists became longer, and for bug_03 the
first assertion by name became another one. A run with a second solver, z3, gives the same lists.

## What this does not show

- **The specification is a best case.** It is short, complete and exact to the cycle. It was
  written so that every behaviour at the ports has one sentence. Real documents have gaps and
  contradictions. A perfect effective rate in the first round says that this design was easy for the
  model under these conditions. It does not say that another block will be.
- **The same model is on both sides.** `claude-opus-5-6`, in another session with tools, wrote the
  RTL, the specification, the defective designs and the settings. The blind model had no access to
  that session, but both share the same habits, for example in how to describe or to check a bus.
- **The design is small and our own.** It has eight registers and one clock. The result on
  third-party RTL is that of `rv_timer`.
- **The operator knew what the mutants look like.** Before the registration, the operator wrote a
  private checker to see that the proofs end in time and that the mutants can be seen at the ports.
  That run used another salt. The checker is not in this repository, and nothing of it went into a
  prompt.
- **The fault classes were tuned on this design.** While it was written, the rules that sort a fault
  under CWE-1262 or CWE-1280 were corrected, because they put lock faults into the wrong class. That
  moves mutants between classes. It does not depend on any answer of the model.
- **The planted bugs resemble the fault classes.** A late alert, an open lock and a lost error are
  also what the mutants look like. The hunt shows that the suite finds such bugs when they are
  written by hand as real code changes. It is no estimate for unknown bugs.
- **The multi-cycle syntax was used little.** One assertion and nine covers of the sealed suite use
  `##`. For the other delays the model wrote registers in its own checker.
- **Mutants are graded to a depth of 16 cycles**, and one run is one sample.
