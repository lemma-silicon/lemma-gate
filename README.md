# lemma-gate

A command-line gate and GitHub Action for RTL formal verification, from [Lemma Silicon](https://lemmasilicon.dev).

It answers two questions about a block and its SystemVerilog assertions. Do the assertions hold on the design? Would they notice if the design were wrong? Every verdict comes from open-source tools, and the same inputs and tools give the same attestation, byte for byte.

## Quickstart

```sh
git clone https://github.com/lemma-silicon/lemma-gate && cd lemma-gate
pip install .
lemma-gate check --config examples/axi_lite_handshake/lemma.yaml
```

You need Python 3.12 or later, and [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build/releases/tag/2026-12-09) on your `PATH`. The results are in `lemma-out/REPORT.md` and `lemma-out/attestation.json`, next to the config.

## GitHub Action

```yaml
name: formal
on: pull_request
jobs:
  gate:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7
      - uses: lemma-silicon/lemma-gate@v0.1.0
        with:
          config: lemma.yaml
```

The report is added to the job summary. The image holds pinned versions of all tools. GitHub builds it at the start of each job, which includes a download of about 700 MB.

## What the gate checks

| Stage | Fails if |
| --- | --- |
| Lint and elaboration | Verilator `-Wall` reports anything on the RTL that is not waived, or the RTL and the SVA do not elaborate together |
| SVA portability | The SVA uses a Yosys-only construct, such as `$anyconst`, or an assertion without a clock |
| Golden soundness | An assertion fails, is not proven for unbounded time, or was never bound to the design |
| Non-vacuity | A cover is unreachable, a required cover is missing, or the left side of an implication can never be true |
| Tuning kill rate | Too few visible mutants are killed |
| Held-out kill rate | Too few held-out mutants are killed |

Exit codes: `0` the gate passed, `1` it failed, `2` it could not run. A timeout or an unknown result is never a pass. Only a counterexample counts as a kill.

## Configuration

```yaml
version: 1
top: my_block
clock: clk
reset: {signal: rst_n, active: low}   # assumed active in the first cycle, then free
rtl: [rtl/my_block.sv]
sva: [sva/my_block_sva.sv]            # checker modules and their bind statements
headers: []                           # `include files
defines: {}
lint:
  waive: []                           # Verilator rules, for example UNUSEDSIGNAL
formal:                               # the values below are the defaults
  depth: 20
  timeout: 600
  bmc_engine: smtbmc bitwuzla
  prove_engine: abc pdr
  cover_engine: smtbmc z3
  required_covers: []
mutation:
  seed: 1
  max_mutants: 100
  held_out_fraction: 0.4
  tuning_threshold: 0.9
  held_out_threshold: 0.9
  timeout: 120
```

### Which SVA you can write

Write standard clocked assertions in a checker module and attach it with `bind`. The body is a boolean expression, or one top-level `|->` or `|=>` between two boolean expressions. `disable iff`, `$past`, `$stable`, `$rose` and `$fell` work.

Yosys cannot read an implication, so lemma-gate rewrites it to an equivalent boolean property for the engine. The test suite compares that rewrite with Verilator's own implication operators on random stimulus. Your file is not changed. Sequences (`##1`, `[*n]`), liveness operators and named properties stop the gate with an error; they are never skipped.

## Mutation grading

Each mutant changes one operator: a relational, arithmetic or bitwise operator, a guard such as one half of `valid && ready`, or a constant. A keyed hash of the seed splits the mutants into two sets, with the same mix of operators in each:

- **Tuning:** visible. Use the survivors to improve the assertions.
- **Held-out:** used only for the final grade. Its SHA-256 is fixed before grading.

A high tuning rate with a low held-out rate means that the assertions were fitted to the mutants that were visible.

The split can be computed by anyone who has the RTL and the seed. To keep it secret, set `LEMMA_GATE_HELD_OUT_SALT` to a random value and reveal it after grading. The report names held-out survivors, so change the seed or the salt after you have acted on them.

## Agent interface

`lemma_gate.agent_api.AgentSession` is a JSON interface for a program that writes assertions. `SCHEMAS` holds the JSON Schema of every request and response.

```python
session = AgentSession("lemma.yaml", out="agent-out")
session.handle({"method": "propose_sva", "params": {"sva": text}})
session.handle({"method": "evaluate_tuning", "params": {}})
session.handle({"method": "counterexample_feedback", "params": {}})  # repeat from the top
session.handle({"method": "seal_held_out_grade", "params": {}})  # once, then closed
```

The agent never grades itself. A proposal can add assertions and covers. It cannot add assumptions, drive the design or read files. Before the final grade the agent sees only the hash of the held-out set. Run the agent without access to the output directory or to the environment of this process.

## Limits

- Mutants are graded up to `formal.depth`. A mutant that fails only later counts as survived.
- Equivalent mutants are not detected and count as survived. They can only lower a kill rate, so a threshold of 1.0 is often out of reach.
- Held-out grading does not detect assertions that copy the RTL. Such assertions kill mutants in both sets. Review them, and prefer checkers that see only the ports.
- One clock per block. Asynchronous resets are modelled as synchronous.
- The portability check reads the source against IEEE 1800. It has not been validated by running JasperGold, VC Formal or Questa Formal.
- The attestation is a hash, not a signature. To show who made it, sign the file, for example with `cosign` or GitHub artifact attestations.

## Development

```sh
pip install -e '.[dev]'
pytest -n 4                 # tests that need the EDA tools are skipped if these are missing
```

## Lemma Silicon

- [Evidence](https://lemmasilicon.dev/evidence.html): public verification records and their limits
- [Services](https://lemmasilicon.dev/engagements.html): mutation diagnostics, formal and CI hardening

MIT license. See [LICENSE](LICENSE).
