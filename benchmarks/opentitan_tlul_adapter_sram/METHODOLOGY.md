# How this suite was written

The suite has two parts with two authors, and only the second part is blind.

| | `base_suite.sv` | `lemma_proposal.sv` |
| --- | --- | --- |
| Author | Claude Opus 5.6, in a Claude Code session | Gemini models of Google, through the public API: `gemini-4-helium` (plan and round 1), `gemini-3.6-flash` (rounds 2 and 3), `gemini-3.5-flash` (round 4) |
| Written for | lemma-gate v0.2.0 | lemma-gate v0.3.0 |
| Saw the RTL bodies | no, but some internal signal values, see below | no |
| Changed since | comments only | sealed |

So this is **not a clean blind result as a whole**.

## The blind part

`lemma-agent` sent the model text only. It had no files, no tools and no network.

- **Before round 1:** the TL-UL README, the TL-UL protocol checker document, the theory of
  operation of `sram_ctrl`, three interface packages, the port list and parameters of
  `tlul_adapter_sram`, and the two given checker files. `lemma-agent` stops if a line of the
  RTL body is in that text. The hashes are in `evidence.json`.
- **After each round:** traces of the ports, unreachable covers, and the surviving tuning
  mutants. Each of those shows the mutated source line, so single lines of RTL were visible.
- The model may know OpenTitan from its training data.

Claude Opus 5.6 operated the run and was not blind. It had read the RTL and the published
survivors of v0.2.0. This is what it decided:

- It started from the suite of v0.2.0 and corrected its comments. The header names three
  requirements that the suite leaves open. One of them is that `rmw_intg_error_o` is raised,
  which is where the four real gaps of v0.2.0 are.
- It added the `sram_ctrl` document to the specification. That document says when a change of
  the read-modify-write check takes effect, which the documents of v0.2.0 did not.
- It added one general rule to the planning prompt: plan first what a given checker leaves open.
- It wrote no assertion of the new part and did not edit the answers.
- **It discarded a first run.** In that run the unbounded proof of the whole suite did not end in
  round 1, and the gate could not say which assertion was too hard. The gate was changed: each SVA
  file gets a proof of its own, the open assertions are then tried one by one, and `lemma-agent`
  removes those without a proof and tells the model. While the run was being continued with the
  changed gate, the computer restarted, and the answers of the model and the salt were lost. No
  mutant had been graded, tuning or held-out, so no score was seen. The run recorded here started
  from zero with the final gate, a new salt and new answers of the same model.
- **It restarted the recorded run after round 1.** The computer ran out of memory because of
  unrelated programs. Two proofs of round 1 did not end for that reason, and round 2 could not be
  graded. The server of the model then failed too. The run went on from the first two answers of
  the model, with the same salt. Round 1 was judged again with enough memory and had the same
  score, 70 of 109. The first answer to round 2 was dropped without a score. No held-out mutant
  had been graded.
- **The model changed during the run.** The free quota of `gemini-4-helium` was used up and other
  models were overloaded. From round 2 on, each prompt went to a list of six Gemini models until
  one answered. The model that had answered last was tried first, and the others followed in a
  fixed order. The first answer was taken, whatever it said. Each model got the whole
  conversation.
- After the last round it wrote `gap_closure/rmw_alert.sv` for the gap that the suite leaves open.
  That file is **not blind**, and it is in no score.
- The comments of the base suite, which name the open requirements, were in the prompt. So the
  model was told where to look, but not what the RTL does there.

## The held-out split is new, but not unseen

The mutants are the same 181 as in v0.2.0, because the RTL, the seed and the operators are the
same. The salt is new, so the split is new, and it was secret from the author of the new part.

For the base suite it is weaker. Its author worked with the tuning set of v0.2.0, and about 60 %
of the new held-out set comes from there. REPORT.md therefore also gives the rate for the
held-out mutants that no author was shown.

## The rule of the gate changed

v0.2.0 judged the raw rate and gave FAIL. v0.3.0 judges the effective rate, which leaves out
mutants that are proven equivalent. The threshold is still 80 %. **This change was made after the
FAIL was known.** The reason is that no assertion can kill an equivalent mutant, so the raw rate
has a ceiling that has nothing to do with the assertions. REPORT.md gives both rates, and
`threshold_basis: raw` brings the old rule back.

## The base suite, and what leaked into it

The author of v0.2.0 read the TL-UL documentation, the header comment, parameters and ports of
the adapter, the packages, and the ECC function in `prim_secded_pkg`. A first run was stopped
after round 1, because its traces held internal signals of the design. The gate has removed them
from traces since then, and the run was started again with a new salt. The author had already read
internal names and values in three traces (`a_legal_request_forwarded`,
`a_intg_no_false_alert`, `a_rmw_write_after_read`). The checkers of round 2 and later were
written after that. The discarded run was deleted.

The full record of that suite, with its transcript, is at the tag
[v0.2.0](https://github.com/lemma-silicon/lemma-gate/tree/v0.2.0/benchmarks/opentitan_tlul_adapter_sram).

## Other conditions

- The environment makes two assumptions about the memory: read data comes only for an
  open granted read, and none comes in reset. There are none about the TL-UL host.
- Readback is off (`EnableReadback = 0`). `reachability/` has it on.
- The Jasper and Questa scripts were checked for portability only. They were not run.
