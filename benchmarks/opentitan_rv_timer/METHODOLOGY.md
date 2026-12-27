# How this benchmark was made

The question: how many faults can a model find in a real block if it starts with no assertion and
gets the documents and the definition of the ports, but no other RTL?

## Rules fixed before the run

`PREREGISTRATION.json` was committed before the model got its first prompt. It fixes the design, the
model, the threshold, the number of rounds, and the SHA-256 of the config, of every input, of both
sets of mutants, of the salt, and of lemma-gate itself. `lemma-agent run` compares all of these
before the first prompt, and stops if one is different or if the file is not committed.

| | |
| --- | --- |
| Design | OpenTitan `rv_timer`, the top with its TL-UL port, unmodified |
| Start | no assertion |
| Model | `claude-opus-5-6`, effort `xhigh`, no fallback |
| Rounds | at most 4 |
| Pass | every stage of the gate passes, and in both sets at least 85 % of the mutants that are not proven equivalent are killed |
| Mutated files | `rv_timer.sv`, `timer_core.sv`, `rv_timer_reg_top.sv` |

## What the model saw

- Seven OpenTitan documents: the README, theory of operation, interfaces, programmer's guide and
  register list of `rv_timer`, and the README and protocol checker document of TL-UL.
- Five packages that define the types of the ports: `tlul_pkg`, `top_pkg`, `prim_mubi_pkg`,
  `prim_alert_pkg` and `top_racl_pkg`. `tlul_pkg` also has the functions for the integrity bits.
- The port list of `rv_timer`. It names a sixth package, `rv_timer_reg_pkg`. The model did not get
  that one, because it also describes the inside of the register block.
- After each round: traces of the ports for its own false assertions, the names of its own
  assertions that were vacuous or not proven, and one port-level witness for each surviving tuning
  mutant that is not proven equivalent.

The feedback held no line, line number, file name or internal name of the RTL. lemma-gate checks
every response for that before it leaves, and the tests of this repository check the published
transcript again. The public documents do use some words that are also names in the RTL, such as
`prescaler`, `tick` and `active`.

Each prompt went to a new `claude -p` process without tools, settings, memory or session, in an
empty directory. Its sandbox could not read this repository, the RTL, the output of the run or the
salt. The program adds a short text of its own to each prompt: the name of the empty directory, the
operating system, the date, the name of the model and the account. That text is not in the
transcript.

## What happened in the run

The registration was committed at 07:36 UTC on 24 December 2026. GitHub
[started CI for that commit](https://github.com/lemma-silicon/lemma-gate/actions/runs/51537495756)
at 07:36:54 UTC, and the run started at 07:43 UTC. It was not interrupted, and no answer came from
another model.

1. **Round 0.** No assertion: 0 of 133 tuning mutants killed.
2. **Round 1.** The model planned 54 obligations and wrote 80 assertions. None was false. 22 had no
   unbounded proof in the time limit and were removed. Most of them used one large model of the
   64-bit timer.
3. **Round 2.** The model saw the names of those 22 and 16 witnesses. It split its timer model into
   small ones, and every assertion that was kept had a proof. 6 of 88 were false and were removed:
   they assumed the wrong byte lanes for a legal write to `ALERT_TEST`.
4. **Round 3.** It corrected that from the traces. All 88 assertions were proven, nothing was
   rejected, and no tuning mutant was left except those that are proven equivalent.

lemma-agent stops when no such mutant is left, so there was no round 4. The operator read the prompts
and the answers during the run, and changed nothing that the run used: `evidence.json` holds the same
hash of lemma-gate as the registration.

## What this does not show

- **The model may know OpenTitan.** The project is public and older than the model. "Blind" means
  that no prompt had RTL of the timer. It does not mean that the model never saw the RTL in training.
- **The operator was not blind.** The operator was the same model, `claude-opus-5-6`, in another
  session with tools. Before the registration it read the documents, looked at parts of the RTL, and
  wrote a small checker of its own to tune the proof engine and the depth. No text from that checker
  or about this design went into a prompt. The prompts are those of lemma-agent for any design, and
  they are in `lemma_agent/prompts.py`.
- **One change to lemma-gate came from that tuning:** `formal.history_registers`. Without it, the
  unbounded proof of a 64-bit timer model did not end in 100 seconds. It is a general option, and it
  does not make a false assertion pass.
- **lemma-agent was rehearsed on another design**, the AXI-Lite example of this repository, with the
  same model. That run found a fault in the proof stage and unclear words in the prompts. Both were
  corrected before the registration. No answer about `rv_timer` was asked for before it.
- **The mutants were counted before the registration**, once with another salt, to see that the
  number is large enough, and compared with the design to see that the miters end in time. The split
  of this run uses a new salt, which was made after that.
- **A first draft of the registration was not committed.** It also gave the model
  `rv_timer_reg_pkg`, and it lost the hash of one of two files with the same name. Both were
  corrected before the commit and before the first prompt.
- **The settings of the design** are those of `lemma.yaml`: the assertions inside the RTL are off,
  and one alert and one timer, as in the RTL.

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
python3 benchmarks/replay_certified.py opentitan_rv_timer
```
