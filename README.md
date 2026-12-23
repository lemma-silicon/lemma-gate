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
      - uses: lemma-silicon/lemma-gate@v0.2.0
        with:
          config: lemma.yaml
```

The report is added to the job summary. The image holds pinned versions of all tools. GitHub builds it at the start of each job, which includes a download of about 700 MB.

## What the gate checks

| Stage | Fails if |
| --- | --- |
| Lint and elaboration | Verilator `-Wall` reports anything on the RTL that is not waived, or the RTL and the SVA do not elaborate together |
| SVA portability | The SVA uses a Yosys-only construct, such as `$anyconst`, or an assertion without a clock |
| Port-only SVA (option) | The SVA does not elaborate against an empty module that has only the ports of the design |
| Golden soundness | An assertion fails, is not proven for unbounded time, or was never bound to the design |
| Non-vacuity | A cover is unreachable, a required cover is missing, or the left side of an implication can never be true |
| Tuning kill rate | Too few visible mutants are killed |
| Held-out kill rate | Too few held-out mutants are killed |

Exit codes: `0` the gate passed, `1` it failed, `2` it could not run. A timeout or an unknown result is never a pass. Only a counterexample counts as a kill.

### Reproducibility

The same inputs and tools give the same `attestation.json`, byte for byte. Between platforms two
things can differ. Yosys names the compiler that built it. And if a mutant breaks several assertions
in the same cycle, the solver can show a counterexample to another one of them (`killed_by`). The
report therefore also gives a cross-host SHA-256, which leaves out these two and the container
record. Tool releases, source commits, inputs, settings, and the outcome of every property and
mutant stay in it.

In the image, the attestation records the digest of the base image and of the OSS CAD Suite
archive. The Ubuntu packages in the image are not pinned.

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
parameters: {}                        # of the top module
frontend: slang                       # or verilog: convert the RTL with sv2v first
port_only_sva: false                  # true: reject SVA that uses an internal signal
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
  targets: []                         # RTL files to mutate; empty means all of them
```

### Front ends

`frontend: slang` reads the RTL and the SVA with `read_slang`: packages, structs, typedefs and `bind`. lemma-gate uses the slang plugin of OSS CAD Suite, or the `read_slang` that is built into Yosys 0.67 and later if there is no plugin.

`frontend: verilog` first converts the RTL to plain Verilog with [sv2v](https://github.com/zachjs/sv2v), which must be on your `PATH`. The image of the GitHub Action does not contain sv2v, so this front end is for local use. Use it if slang cannot elaborate the RTL. The SVA is still read by slang, because neither sv2v nor the Verilog reader of Yosys supports `bind` with clocked assertions.

### Port-only SVA

With `port_only_sva: true` the body of the top module is cut out, and the SVA must elaborate against what is left. A hierarchical name, a `bind` connection to an internal signal, or a `.*` that picks one up fails in the compiler. SVA that binds to a submodule, instantiates a design module, or hides text in `` `include `` or an unknown macro is rejected too.

This shows that the assertions use the ports only. It cannot show that their author did not read the RTL.

### Which SVA you can write

Write standard clocked assertions in a checker module and attach it with `bind`. The body is a boolean expression, or one top-level `|->` or `|=>` between two boolean expressions. `disable iff`, `$past`, `$stable`, `$rose` and `$fell` work.

Yosys cannot read an implication, so lemma-gate rewrites it to an equivalent boolean property for the engine. The test suite compares that rewrite with Verilator's own implication operators on random stimulus. Your file is not changed. Sequences (`##1`, `[*n]`), liveness operators and named properties stop the gate with an error; they are never skipped.

## Mutation grading

Each mutant changes one operator: a relational, arithmetic or bitwise operator, a guard such as one half of `valid && ready`, or a constant. A keyed hash of the seed splits the mutants into two sets, with the same mix of operators in each:

- **Tuning:** visible. Use the survivors to improve the assertions.
- **Held-out:** used only for the final grade. Its SHA-256 is fixed before grading.

A high tuning rate with a low held-out rate means that the assertions were fitted to the mutants that were visible.

Mutants that do not elaborate, or that leave the netlist unchanged (for example in a generate branch that the parameters switch off), are listed and not graded. An assertion inside the RTL never counts as a kill.

The split can be computed by anyone who has the RTL and the seed. To keep it secret, set `LEMMA_GATE_HELD_OUT_SALT` to a random value of at least 16 characters and reveal it after grading. The salt is read from the environment only. It is not passed to the tools, and lemma-gate stops if it would appear in a response, a report or an attestation. The report names held-out survivors, so change the seed or the salt after you have acted on them.

### Which survivors matter

```sh
lemma-gate equiv --config lemma.yaml   # after check
```

This compares each surviving mutant with the design in a miter and tries to prove that all outputs are equal in every cycle. `equivalent` means that no port-level assertion can kill it. `distinguishable` means that the assertions have a gap, or that only a value without meaning differs, such as data while `valid` is low. The result is in `equivalence.json`. The verdict and the kill rates do not change.

## Hand-over to a commercial tool

Every run writes `export/`: `bind_sva.sv` with your SVA as you wrote it, and the start scripts `jasper_import.tcl` and `questa_formal_import.tcl`. The SVA is checked as source text. **Neither the SVA nor the scripts were run in a commercial tool.** Expect to adapt the commands to your version.

## lemma-agent

`lemma-agent` writes the assertions, and lemma-gate judges them.

```sh
pip install '.[agent]'
export LEMMA_GATE_HELD_OUT_SALT=$(openssl rand -hex 24)
lemma-agent run --config lemma.yaml --spec spec.md --out agent-out
```

1. **Plan.** The model gets the specification, the port list and the packages you name with `--interface`. The run stops if a line of the RTL body is in that text. The answer is `verif_plan.json`.
2. **Write.** The model writes a checker with `bind`.
3. **Refine**, at most 4 rounds. The model sees counterexample traces, unreachable covers and surviving tuning mutants, which include the mutated line. Assertions that are false or vacuous are removed and recorded in `evidence.json`.
4. **Seal.** The best suite is graded once on the held-out mutants. Then the bundle runs again in another process and directory, and `attestation.json` must have the same bytes.

| `--provider` | Settings |
| --- | --- |
| `anthropic` (default) | `ANTHROPIC_API_KEY`, or a login with the [ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart). The default model is `claude-opus-5-6`, which needs 30-day data retention. A refused request falls back to another Claude model. |
| `openai` | `LEMMA_AGENT_MODEL`, `LEMMA_AGENT_BASE_URL` for a local server, `LEMMA_AGENT_API_KEY` |
| `replay` | `--transcript`: recorded answers, without a model or a network |
| `mailbox` | `--transcript`: prompts and answers as files, for an agent or a person outside the process |

`port_only_sva: true` and a salt are required. The specification and the port list go to the provider that you choose.

## Benchmark: OpenTitan

[`benchmarks/opentitan_tlul_adapter_sram`](benchmarks/opentitan_tlul_adapter_sram/REPORT.md)
holds one sealed `lemma-agent` run on unmodified OpenTitan RTL. **The gate verdict is FAIL**:
all 47 assertions are proven, but 41 of 72 held-out mutants were killed (56.9 %, threshold
80 %). `lemma-gate equiv` later proved 28 of the 31 held-out survivors equivalent. A baseline
with 5 assertions killed 4 of 72. The report also describes two findings in the RTL, and why
the run is not a clean blind result. CI repeats the grade on x64 Linux.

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
- Equivalent mutants count as survived in the kill rates, also when `lemma-gate equiv` proves them equivalent. They can only lower a kill rate, so a threshold of 1.0 is often out of reach.
- Held-out grading does not detect assertions that copy the RTL. Such assertions kill mutants in both sets. `port_only_sva` rules out internal signals, not a copy of the logic between the ports.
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
