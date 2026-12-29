# Does a suite find a bug that its author has never seen?

[`../real_defects`](../real_defects/README.md) asks this too, but there the author of the suites knew the corrections. Here nobody did. A script chose the bugs, an AI model wrote each suite from the comments, the parameters and the ports of the module, and all suites were sealed before one of them met a module.

The rules are in [PROTOCOL.md](PROTOCOL.md), which was committed before any defect was chosen. The result is in [REAL_DEFECTS.md](REAL_DEFECTS.md), and [real_defects.json](real_defects.json) has the details. To repeat it:

```sh
python3 benchmarks/real_defects/replay.py --benchmark blind_defects
```

## What came out: 4 of 7

| Module | Real bug | Held-out planted faults, certified |
| --- | --- | --- |
| `eth_axis_rx` | found by `a_early` | 21 of 39 |
| `ptp_perout` | found by `a_step_error` | 5 of 38 |
| `cc_passthrough_stream_fifo` | found by `a_one_cycle` | 25 of 26 |
| `axis_pipeline_fifo` | found by `a_not_empty` | 19 of 25 |
| `axi_ram_wr_if` | **missed** | 32 of 38 |
| `cc_lfsr_16bit` | **missed** | 4 of 6 |
| `axil_interconnect` | **missed** | 12 of 29 |

**On these seven, the kill rate does not say which bug is found.** The suite with the lowest rate finds its bug, and the one with the second highest misses it. A rate over many planted faults is about the suite as a whole, and one bug is one fault.

**Three of the seven grades are not finished** on the machine that made this record. In `axil_interconnect` the wall clock stopped a check of 14 faults, in `ptp_perout` of 4 and in `axi_ram_wr_if` of 1. A fault without an answer counts against the suite, so these rates can only be too low, and by the rules of LVEF such a grade has no verdict. Another machine reaches the clock at other faults. So the replay does not compare the digest where that happened, here or there. It compares everything else. On an x64 runner of our CI the clock stopped a check of 19, 4 and 4 faults. All results in the table were the same there.

The misses are proven: no assertion that was left can fail on the old file, at any depth. The corrections were opened only after all seven verdicts were written. What the suites did not see:

- `axi_ram_wr_if`: two states of the state machine had the same code, so the state for the response was the one for the burst.
- `cc_lfsr_16bit`: the feedback read the wrong bits of the register. The suite says nothing about which bits they are.
- `axil_interconnect`: for a read, `rready` went to the port that was selected before, and not to the one that had just been selected.

## The order of the steps, in the git history

| Commit | What was fixed there |
| --- | --- |
| "Blind recall: the protocol and the selection script, before any defect is chosen" | the rules |
| "Blind recall: the seven defects that the script chose, with the specification of each" | [candidates.json](candidates.json), and `SPEC.txt` for each module, which is all that the author got |
| "Blind recall: the suites, sealed before any of them met a module" | the suites, with their hashes in [sealed.json](sealed.json) |
| "Blind recall: the sealed suites on the corrected modules" | what the rule took out, in `adjusted.json` for each module |

A test compares every suite with its sealed hash.

## What the rule took out

The seven suites have 124 assertions, and 88 of them are graded. No suite was edited. An assertion that is wrong about the **corrected** module says nothing about the bug, so the protocol takes it out by name:

| Reason | Assertions |
| --- | --- |
| It does not hold on the corrected module: a wrong guess about the specification | 18 |
| No unbounded proof within the budget | 14 |
| Never triggered, or never reached | 4 |

The 18 wrong guesses are a result of their own. Who writes assertions from the comments and the ports alone gets about one in seven wrong here, and a proof on the module shows it.

## What this shows, and what it does not

- **Seven is no sample.** The protocol asked for eight. The script looked at 158 commits, and seven passed. The modules are small, so no rate for other designs follows, and there is no interval beside the number.
- **The author may have seen the code before.** The repositories are public, and the author is a language model (Claude), which also maintains this repository. It did not open the bug, the correction or the body of a module for this work, but nobody can rule out that they were in its training data.
- **A miss stays a miss.** No assertion was added or repaired after the seal.

## What differs from the plan

The scripts were corrected after the seal, and the suites were not. `git log` of this folder shows each change:

- The modules of common_cells carry assertions of their own, and the front end cannot read some of them. They are switched off with the switch that upstream has for it.
- While the rule is applied, the engine reports every false assertion at once and not only the first one. The grades use the default engine.
- If the bounded search does not end within the budget, its depth is lowered by 8. This was so for `axis_pipeline_fifo` and `ptp_perout`, which run at depth 16 and not 24. The unbounded proofs have no depth.
- Three defects had a trial run before the last of the commits above: `cc_lfsr_16bit`, `cc_passthrough_stream_fifo` and `eth_axis_rx`. Nothing was changed because of what it showed. The recorded result is from one complete run after that commit.

## Sources and licences

[defects.yaml](defects.yaml) has the repository, the full commit, the date, the path and the SHA-256 of every file. The files are unchanged copies.

| Project | Licence |
| --- | --- |
| [pulp-platform/common_cells](https://github.com/pulp-platform/common_cells), Copyright ETH Zurich and University of Bologna | Solderpad Hardware License 0.51, [text](licenses/common_cells.LICENSE) |
| [alexforencich/verilog-axi](https://github.com/alexforencich/verilog-axi), Copyright Alex Forencich | MIT, [text](licenses/verilog-axi.COPYING) |
| [alexforencich/verilog-axis](https://github.com/alexforencich/verilog-axis), Copyright Alex Forencich | MIT, [text](licenses/verilog-axis.COPYING) |
| [alexforencich/verilog-ethernet](https://github.com/alexforencich/verilog-ethernet), Copyright Alex Forencich | MIT, [text](licenses/verilog-ethernet.COPYING) |
