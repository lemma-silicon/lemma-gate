# How lemma-gate is built

This page is for people who want to change the code or to check it. [LVEF 2.0](LVEF_v2_0.md) says what the results mean. This page says which module makes them.

## The path of a run

```
lemma.yaml ──► config.py
                  │
RTL and SVA ──► formal.Workspace ──► switch.py     what slang builds with these parameters
                  │                  lowering.py   SVA in a form that the open-source engine reads
                  ▼
              lint.py, portability.py, ports.py    before any proof
                  ▼
              formal.check_golden                  every assertion proven, every cover reached
                  ▼
              pipeline.build_bank
                ├─ ast_mutate.py, mutate.py        the faults, from the syntax tree of slang
                ├─ faults.py, dataflow.py          locks and checks, from the elaborated netlist
                └─ numbering, partition            valid, not equal, split into tuning and held-out
                  ▼
              prepass.py                           all faults at once, in a simulation
                ├─ schemata.py, metamutant.py      one netlist with the input mutsel
                └─ simulation.py, simulation.cpp   Verilator, the traces, the first kill of each fault
                  ▼
              formal.grade                         stage 1: a search to formal.depth
              equivalence.Certifier                stages 2 and 3, and the proofs of equivalence
                └─ engines.py                      PDR, k-induction, and rIC3 as a second opinion
                  ▼
              subsumption.py, scaling.py           minimal set, exact bounds
              lvef.py, profiles.py                 dimensions, open points, the disposition
              report.py                            attestation.json and its digests
                  ▼
              html_report.py, executive.py, badge.py, interop/, portfolio.py, compare.py
```

Everything below `attestation.json` only reads it. No report runs a tool, and no report can change a verdict.

## Five rules that hold everywhere

1. **An answer that nobody has is not a pass.** A timeout, a tool error or an unknown result never counts for the suite.
2. **Budgets are counted, not timed.** What decides is a number of frames, conflicts or cycles. If the wall clock ends a check, the run has no verdict. So a slow computer and a fast one cannot disagree.
3. **A fast path can only add kills that somebody can replay.** The simulation finds kills. It never says that a fault survives or that it is harmless.
4. **Each method checks itself.** The netlist with all faults must equal the design when none is active. The design must equal itself in the miter, and a killed fault must not. If a control fails, what rests on it is not used.
5. **The same inputs give the same bytes.** Lists are sorted, seeds stand in the config, and times are only in `telemetry`, which no digest covers.

## Where a claim comes from

| In the record | Made by | What it rests on |
| --- | --- | --- |
| `KILLED_SIM` | `simulation.py` | a trace of the ports; `prepass.py` repeats some with the formal engine |
| `KILLED`, `KILLED_LATE` | `formal.py`, `equivalence.py` | a counterexample |
| `PROVEN_EQUIVALENT_DESIGN` | `equivalence.py` | equal netlists, one induction step, a proof over the registers that the fault can change (`local_state`), or an unbounded proof on the miter, all with no `assume` of the suite |
| `ASSUMPTION_MASKED` | `equivalence.py` | an unbounded proof with the `assume` lines, and which of them it needs |
| `CERTIFIED_ESCAPE` | `formal.prove_mutant` | an unbounded proof of every assertion on the faulty design |
| lower bounds, intervals | `scaling.py` | the hypergeometric distribution, for the set of faults that was drawn from |
| `state_and_output_coverage` | `prepass.py` | each register and each output inverted, and an assertion that fails or not |
| the disposition | `lvef.assess` | a pure function, tested by [`conformance/`](../conformance/README.md) |

## A grade on several machines

The proofs for one large block can take longer than one CI job may run. What happens to a fault depends on no other fault, so machines can share the proofs (`shares.py`). One machine, the coordinator, checks the design and simulates every fault once. It writes what is left to `sim_survivors.json`, with the class of evidence for each fault that already has one. Every other machine reads that file, takes its part of the survivors and proves. It compiles no simulator. Each machine writes the answers of its solvers into a folder (`answers.py`). At the end, one complete run makes every question again from the sources and looks up the answer. The name of an answer is the hash of the job, of every file that the job reads and of the tool versions. If an answer is missing, the solver runs. So sharing changes the cost and not the result, and a test compares both.

The telemetry adds up the time of all machines. Who can write into that folder can write answers, so it may only come from jobs of the same CI run.

## What you have to trust

yosys-slang reads the design, and Yosys turns it into a circuit. ABC, yosys-smtbmc and Bitwuzla do the proofs. Two engines with different methods work on each unbounded question, but both read the same netlist, so an error in the front end reaches both. Verilator reads the lowered netlist for the simulation and the text for lint. slang reads the text a second time for the faults.

An attestation names every tool with its version, and in the image also the hash of the archive that the tools came from.

## Tests

`pytest -m "not eda"` needs no EDA tool and takes about half a minute. `pytest -m eda` runs the real tools. The benchmarks in `benchmarks/` are graded again by CI on x64 Linux, and the records must be the same.
