# How this benchmark was made

The question: how many faults can a model find in a real crossbar of 35 TL-UL ports if it starts with
no assertion and gets the documents and the definition of the ports, but no other RTL? And does
lemma-gate stay within a laptop's memory on a design of this size?

## Why this design

We looked at two candidates before we made anything for either of them.

| Candidate | Finding |
| --- | --- |
| `fpganinja/taxi`, AXI crossbar | CERN-OHL-S-2.0, a reciprocal licence and not Apache-2.0 or MIT. The project has no document that describes the crossbar, so a model without RTL has nothing to start from. Its ports are SystemVerilog interfaces, which need a wrapper that we would have to write. |
| **OpenTitan Earlgrey `xbar_main`** | Apache-2.0. Documented by the project itself. The top module of the generated crossbar has plain struct ports, so nothing had to be written around it. |

## Rules fixed before the run

`PREREGISTRATION.json` was committed before the model got its first prompt. It fixes the design, its
size, the model, the threshold, the number of rounds, the size of the sample, and the SHA-256 of the
config, of every input, of both sets of mutants, of the salt, and of lemma-gate itself. `lemma-agent
run` compares all of these before the first prompt, and stops if one is different or if the file is
not committed.

| | |
| --- | --- |
| Design | OpenTitan Earlgrey `xbar_main` with every module below it, unmodified |
| Start | no assertion. One assumption: the four resets of the crossbar are equal in every cycle |
| Model | `claude-opus-5-6`, effort `xhigh`, no fallback |
| Rounds | at most 4 |
| Sample | up to 60 tuning and 60 held-out mutants, stratified by fault class |
| Pass | every stage of the gate passes, and in both sets at least 85 % of the mutants that are not proven equivalent are killed. The measured rate counts, not the interval |
| Mutated files | the crossbar and the FIFOs, sockets, arbiters and the error responder in it. Packages, integrity coders and flip-flop cells are not mutated |

## What the model saw

- Four OpenTitan documents: the description of the crossbar from which OpenTitan generates it
  (`xbar_main.hjson`: hosts, devices, connections, pipeline settings), the README of the generator
  `tlgen`, and the README and protocol checker document of TL-UL.
- Four packages: `tlul_pkg` with the types of the ports and the functions for the integrity bits,
  `tl_main_pkg` with the address map, `top_pkg` and `prim_mubi_pkg`. `tlul_pkg` also uses
  `prim_secded_pkg`. The model did not get that one, because it holds the logic of the coders.
- The port list of `xbar_main`, and the file with the one assumption.
- After each round: traces of the ports for its own false assertions, the names of its own
  assertions that were vacuous or not proven, and one port-level witness for each surviving tuning
  mutant that is not proven equivalent. The design has about 6,100 port bits. So a signal that is 0
  in the whole trace is left out, one that never changes is written once, and the prompt says so.

The feedback held no line, line number, file name or internal name of the RTL. lemma-gate checks
every response for that before it leaves, and the tests of this repository check the published
transcript again.

Each prompt went to a new `claude -p` process without tools, settings, memory or session, in an
empty directory. Its sandbox could not read this repository, the RTL, the output of the run or the
salt. The program adds a short text of its own to each prompt: the name of the empty directory, the
operating system, the date, the name of the model and the account. That text is not in the
transcript.

## What happened in the run

The registration was committed at 17:01 UTC on 24 December 2026. GitHub
[started CI for that commit](https://github.com/lemma-silicon/lemma-gate/actions/runs/51630295905)
at 17:01:56 UTC, and the run started after that. No answer came from another model.

- **Round 0.** No assertion: 0 of 60 tuning mutants killed.
- **An interruption before the first answer.** The operator had hidden a folder from the sandbox that
  `claude` needs for its temporary files, so the program stopped at its start. No prompt had been
  answered. The operator hid the folders inside it instead, asked one question about astronomy to
  see that the sandbox works, and went on with `--resume`. `evidence.json` lists the interruption.
- **Round 1.** The model planned 52 obligations and wrote 156 assertions. The bounded check of all of
  them together did not end in the registered 600 seconds. So the gate gave no verdict on any of
  them, and graded nothing. The model was told only that two checks had timed out.
- **Round 2.** It decided that its checker was too large, and wrote a new one with 68 assertions. 4
  were false and were removed. The other 64 are proven, and they killed 56 of 60 tuning mutants.
- **Round 3.** It corrected the 4 from the traces, and added a check for the one mutant that was left
  and not equivalent. 1 of 69 assertions had no unbounded proof in the time limit and was removed.
  No tuning mutant was left except 3 that are proven equivalent.

lemma-agent stops when no such mutant is left, so there was no round 4. The operator read the prompts
and the answers during the run, and changed nothing that the run used: `evidence.json` holds the same
hash of lemma-gate as the registration.

**The model wrote of a "possible design bug" in its third answer. We do not claim one.** It saw that
the crossbar loses a response if a device answers in the same cycle in which it takes the request.
That is right: `tlul_socket_1n` picks the response with a register that is one cycle behind. The
protocol document allows such an answer. But the SRAM adapter of OpenTitan, `tlul_adapter_sram`, puts
each request through a FIFO that takes one cycle, so it cannot answer that early. The model could not
know this, since it had only the documents. It then left this case out of its assertions and said so.
The crossbar thus relies on something that its documents do not state.

**After the run: more time for the repeat on x64 Linux.** The first repeat in CI had not ended after
90 minutes, the limit of that CI job, and was stopped without a result. The recorded grade took 56
minutes on an Apple M2. Since then `replay.py` can multiply the time limits, and CI uses three times
the registered ones. That repeat took 129 minutes and gave the same verdict, counts and mutant
outcomes. Five mutant checks took 301 to 327 seconds there, over the registered limit of 300. The
x64 attestation still names the registered limits, since the settings file is the same. The code of
lemma-gate, the assertions and the mutants are unchanged. The registered result is the one from the
laptop, with the registered limits.

## What this does not show

- **The model may know OpenTitan.** The project is public and older than the model. "Blind" means
  that no prompt had RTL of the crossbar. It does not mean that the model never saw it in training.
- **The operator was not blind.** The operator was the same model, `claude-opus-5-6`, in another
  session with tools. Before the registration it read the documents and the RTL, and wrote two small
  checkers of its own, one for the timing between ports and one that tracks open requests. They
  served to choose the depth, the proof engine and the time limits, and to build the comparison of
  large designs. No text from them went into a prompt. The prompts are those of lemma-agent for any
  design, in `lemma_agent/prompts.py`.
- **lemma-agent was rehearsed on this design**, with recorded answers in place of a model, 8 mutants
  for each set and another salt. No model was asked about this design before the registration. The
  rehearsal led to the shortened traces.
- **The mutants were counted before the registration**, and some were graded, with other salts. The
  salt of this run was made after that.
- **One clock.** The crossbar has four clocks, and lemma-gate models one. All four tick together, and
  the four resets are assumed to be equal. So the run says nothing about clock crossings, and the six
  devices behind an asynchronous FIFO are not among the target outputs.
- **The suite does not check all that the model had planned.** 21 of its 52 obligations have no
  property of their own in the sealed suite. [REPORT.md](REPORT.md) names what is left out.
- **A sample.** 120 of 1,281 mutants were drawn. The intervals say how far the rate of all gradable
  mutants can be from the measured one. They do not cover the choice of the fault classes. A rate for
  one of the small classes, with 2 to 4 mutants in a set, says very little.
- **Cells are not gates.** Yosys counts word-level cells: 3,245 after its optimization, and 6,078
  before it, which is what the cone of influence is counted in. One cell can be a 32-bit adder.
- **The cone of influence removes almost nothing here**, 0.4 % of the cells: the targets are 29
  of the 35 outputs. So this run shows that the setting works, not that it saves time.
- **This is one design of moderate size.** It is no evidence for a chip of a million gates.
- **The settings of the design** are those of `lemma.yaml`: the assertions inside the RTL are off.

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
python3 benchmarks/replay_certified.py opentitan_xbar_main
```
