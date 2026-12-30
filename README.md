# lemma-gate

**Your assertions pass. Would they catch a bug?** lemma-gate grades the SystemVerilog assertions that you already have, written by a person or by any AI tool. It proves them on your RTL, plants faults in the design, and lists the faults that nothing notices. It is a command line tool and a GitHub Action, from [Lemma Silicon](https://lemmasilicon.dev).

Grading needs no language model, no API key and no network. Every verdict comes from open-source tools, and the same inputs and tools give the same record, byte for byte. Only the times and the memory that a run took stand beside it, under `telemetry`, and no digest covers them.

## Grade your own assertions

```sh
pip install git+https://github.com/lemma-silicon/lemma-gate@v1.1.1
lemma-gate mirror rtl/ --sva sva/ --top my_block --out-dir grade/
```

`v1.1.1` is the latest release, and this page describes it. A suite without the new forms gets the same result for every fault as with 1.0, so the sealed records below still name 1.0.0. [What is new in 1.1](#new-in-11) lists the differences.

You need Python 3.12 or later, and [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build/releases/tag/2026-12-09) on your `PATH`.

`mirror` holds up a mirror to the suite that is there. It writes no assertion, changes no file of yours and calls no model. In `grade/` you get:

| File | What it is |
| --- | --- |
| `executive_triage.html` | two pages to hand on: the disposition, what the passing assertions are worth, and the Engineering Action Plan |
| `report.html` | the full report, with a waveform for each fault that escaped |
| `attestation.json` | the record: every input with its hash, every tool with its version, every result |
| `lemma-gate.sarif`, `junit.xml` | the same for a code host and for a CI server |
| `lemma.yaml` | the config that it found. `lemma-gate check --config grade/lemma.yaml` repeats the grade |

### How long until you know something

These are two questions, and they have two answers.

| | Path A: does the tool work here? | Path B: can it read my block? |
| --- | --- | --- |
| What you run | the reference project in this repository | your own RTL and assertions |
| Command | `lemma-gate check --config examples/axi_lite_handshake/lemma.yaml` | `lemma-gate init rtl/ --sva sva/ --top my_block` |
| It ends with | the first full report | a decision: exit code 0 = ready to grade, 1 = the gate will stop at what is listed, 2 = it cannot be read, with the reason |
| Measured | 70 s with 2 workers on a GitHub runner, in the container without a network ([record](appliance/OFFLINE_VALIDATION_RECORD.md)) | OpenTitan `rv_timer`, 38 files: 2 s. OpenTitan `xbar_main`, 29 files: 7 s. A FIFO with two clocks, 6 files: 1 s |
| It does not say | anything about your design | whether each proof ends in time. Only the grade shows that |

The other times are from a laptop with 8 GB of memory that also did other work.

The grade of your block is a third question, and its answer depends on the block. OpenTitan's escalation timer with its complete upstream suite, 38 assertions and all 174 faults that can be graded, took 9 minutes with 3 workers on the same laptop, with a proof for each fault but one. The first grade draws 60 faults, unless you set `--max-mutants`.

It reads suites that were written for other tools: macros such as `` `ASSERT``, wrapper modules that hold only a `bind`, and assertions inside the RTL. A statement that the open-source engine cannot check, for example one with `within`, is taken out by name, and every report lists it with the reason. Nothing is left out without a word.

### Step by step

```sh
lemma-gate init rtl/ --sva sva/    # finds the design and writes lemma.yaml
lemma-gate check                   # writes lemma-out/REPORT.md
lemma-gate report --executive --attestation lemma-out/attestation.json   # two pages to hand on
```

`init` finds the top module, the files that it needs and their order, the clock, the reset, and the checkers. It tries which front end reads your RTL, and writes the Verilator rules that the RTL breaks today into the config as waivers. If it cannot decide something, it stops and names the option that does, such as `--top`. A checker that is not bound yet gets a `bind` file. If there are no assertions, you get a starter checker with every port, and a first report of what nothing covers.

The first grade is small, 60 mutants, so that it ends soon. A large block takes longer.

What it cannot do: a design without a clock, and assertions that need an operator from [this list](#which-sva-you-can-write). It says so at once and not at the end.

To see it on the reference project first:

```sh
git clone https://github.com/lemma-silicon/lemma-gate && cd lemma-gate && pip install .
lemma-gate check --config examples/axi_lite_handshake/lemma.yaml
```

### New in 1.1

- **1.1.1: two-state semantics by name.** Each record says `"semantic_model": "two_state_formal_only"`. X and Z are out of scope and fail-closed, see [chapter 3 of LVEF 2.0](docs/LVEF_v2_0.md#3-the-record). No result changes.
- **1.1.1: a signed appliance.** The CI signs the offline archive for x64 and its manifest, see [the appliance](docs/APPLIANCE_SUPPORT.md#who-made-the-archive).
- **Sequences.** Ranges on both sides of `|->`, `[*m:n]`, `throughout`, `intersect` and `##[1:$]` work, as finite automata. See [docs/MULTI_CYCLE_SVA.md](docs/MULTI_CYCLE_SVA.md).
- **Liveness.** `s_eventually` is proven at any depth, or the report has the shortest loop in which a request waits for ever.
- **Two fast filters before the proofs of equivalence**, see [The kill engine](#the-kill-engine).
- **One simulation for all machines.** A coordinator simulates every fault once, and the machines that share the proofs start from its file.
- **Blind recall.** [`benchmarks/blind_defects`](benchmarks/blind_defects/README.md): a script chose seven historical bugs, and the suites were sealed before anybody looked at them. They find four. The three misses are in the record too.

The method, the classes and the thresholds are those of 1.0. A suite without the new forms gets the same class for each fault.

### New in 1.0

- **Certified kill rate.** Only a fault that is proven to change nothing, with no `assume` of yours, leaves the denominator. A fault that your assumptions hide stays in it, and the report names the line that hides it.
- **No fixed depth.** A survivor is followed along the trace that shows it, and then gets an unbounded proof. `CERTIFIED_ESCAPE` means that no assertion can see it at any depth.
- **A simulation before the proofs.** All faults go into one netlist, and Verilator runs the assertions on it. Only the survivors need a proof. See [The kill engine](#the-kill-engine).
- **Faults from the syntax tree.** slang elaborates the design, and seven new classes follow the bugs that designers make: a slice that is one bit off, a missing `case` item, a wrong next state, and more.
- **Locks are found by what they do.** The security classes come from the elaborated netlist, so a lock with a neutral name that no port shows gets its faults too.
- **A census is a count.** It has no interval. A sample is judged by an exact lower bound, and the chance of 5 % holds for both sets together.
- **What the suite can see at all:** which registers and outputs influence an assertion, beside the kill rate.
- **Open points are `blocking` or `advisory`**, and a policy can be one of three named profiles.
- **Whole classes can be held out**, and `commit-hash` commits to the hidden faults in public before the run.
- **Signed records.** The records of our CI carry a signature that `gh attestation verify` checks. See [Signed records](#signed-records).
- **Bugs that really happened.** [`benchmarks/real_defects`](benchmarks/real_defects/README.md) puts five suites in front of historical bugs of open-source projects.
- **Budgets are counted, not timed.** A slow machine gets the same classes as a fast one. If the wall clock ends a check, there is no verdict.
- **Requirements** with a matrix, **output qualifiers** for signals that mean something only while another is high, and a search for **assertions that repeat the RTL**.

A suite that passed with 0.9.0 can fail with 1.0, because the defaults ask for more. `mutation.method: bounded` gives the method and the records of 0.9.0.

## What the result says

Each `attestation.json` is a record of the Lemma Verification Effectiveness Framework, **LVEF 2.0**. [docs/LVEF_v2_0.md](docs/LVEF_v2_0.md) is the whole method, [schemas/lvef_2_0.schema.json](schemas/lvef_2_0.schema.json) is its schema, and [`conformance/`](conformance/README.md) has reference cases for anybody who wants to check it or write it again. Records of [LVEF 1.0](docs/LVEF_v1_0.md) keep their meaning. There is no total score and no grade. There are measurements, and one word that says what your policy makes of them.

| Disposition | Meaning |
| --- | --- |
| `CRITERIA_MET` | every criterion of the policy is met, and no point is open |
| `CONDITIONAL` | every criterion is met, and a person has to accept or close the listed points. A report shows how many block: `Conditional (1 blocking, 3 advisory)` |
| `REVIEW_REQUIRED` | a check ended, and its result does not meet a criterion |
| `INCOMPLETE` | time, memory or a tool ended the run before it could decide. This is no failed check of the RTL |
| `INCONCLUSIVE` | the checks ended, and too much is undecided to judge |
| `UNSUPPORTED` | the open-source tools cannot read a construct |
| `NOT_ASSESSED` | nothing was graded |

| Dimension | What it holds |
| --- | --- |
| `assertion_effectiveness` | the share of the faults that an assertion noticed: raw, certified and effective, with their counts. A sample also has an exact lower bound, an exact interval, and a bootstrap over the statements. Beside it stands the rate of the [minimal set](docs/LVEF_v2_0.md#the-minimal-set) |
| `assessment_completeness` | how many of the declared fault checks ended without a timeout or an error |
| `classification_certainty` | how many faults have a conclusive class |
| `catalogue_scope` | the counts of what was completed, excluded, unsupported and inconclusive |
| `state_and_output_coverage` | which registers and outputs an assertion notices when they are inverted |
| `requirement_traceability` | how many of your requirements are `PROVEN`, `BOUNDED`, `UNKNOWN` or `MISSING` |
| `reproducibility_status` | whether a second run gave the same result. `check --replay` makes one |
| `assessment_mode` | `DEVELOPMENT`, or `PREDECLARED_HOLDOUT` if the hidden faults were declared before the run with `lemma-gate commit-hash` |

The measurements are the method of Lemma. The limits are yours, and stand in the section [`policy`](#configuration) of `lemma.yaml`. A record supports an engineering decision. It does not say that a design is correct or ready for release.

### What a CI job does with it

```sh
lemma-gate check --mode observe     # exit code 0 whatever the result is, for the first weeks
lemma-gate check --mode advisory    # the same, and PR_REVIEW_SUMMARY.md for the review of a change
lemma-gate check --mode enforce     # applies your policy: 0 accepted, 1 not accepted, 3 no decision
```

In every mode, 2 means that the gate did not run. [docs/CI_FORMATS.md](docs/CI_FORMATS.md) has each exit code, and says how JUnit XML and SARIF keep a criterion that is not met apart from a run that ran out of time or memory.

### May two results be compared?

```sh
lemma-gate compare baseline/attestation.json lemma-out/attestation.json
```

A rate can move because the assertions changed, or because the RTL, the faults, a tool or the policy did. The answer is `DIRECTLY_COMPARABLE`, `CONDITIONALLY_COMPARABLE`, `PROFILE_COMPARABLE`, `BASELINE_RESET_REQUIRED` or `INSUFFICIENT_INFO`, with each change and why it matters. `PROFILE_COMPARABLE` is for two designs whose faults come from the same standard catalogue. It comes with a warning about what that does not mean.

### All modules on one page

```sh
lemma-gate portfolio --manifest portfolio.yaml --out portfolio_report.html
```

The manifest names every module, also those that nobody has graded yet, so the page always shows the whole denominator. It has the dispositions, the reviews, what can be compared, and a link to the report of each module. It is one HTML file that loads nothing. [`examples/portfolio`](examples/portfolio) has a sample that was made from real runs.

## GitHub Action

```yaml
name: formal
on: pull_request
jobs:
  gate:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7
      - uses: lemma-silicon/lemma-gate@v1.1.1
        with:
          config: lemma.yaml
          mode: advisory      # or observe, enforce; without it, the verdict decides
```

The report is added to the job summary. The image holds pinned versions of all tools. GitHub builds it at the start of each job, which includes a download of about 700 MB.

### Signed records

A file that says "97 %" proves nothing by itself. GitHub can sign it with the identity of the workflow that made it. Give the job the right to do so, and add two steps:

```yaml
    permissions:
      contents: read
      id-token: write
      attestations: write
    steps:
      # ... checkout and lemma-gate as above
      - uses: actions/attest-build-provenance@v2   # where, when and from which commit
        with:
          subject-path: lemma-out/attestation.json
      - uses: actions/attest@v4                    # and what LVEF 2.0 says about it
        with:
          subject-path: lemma-out/attestation.json
          predicate-type: https://github.com/lemma-silicon/lemma-gate/blob/main/docs/LVEF_v2_0.md
          predicate-path: lemma-out/lvef_predicate.json
```

The action writes `lvef_predicate.json`, a short summary for an [in-toto](https://in-toto.io) statement. Anybody can then check a copy of the record:

```sh
gh attestation verify attestation.json --repo OWNER/REPO
```

The signature says who ran the grade and where. It does not make a weak suite better, and it is no certificate for the design.

For the README of your block there is a badge. It shows the disposition with its open points and the certified kill rate, both as they stand in the record:

```sh
lemma-gate badge --attestation attestation.json --out badge.svg --link https://github.com/OWNER/REPO/attestations/ID
```

## GitLab, Jenkins, and machines without a network

Nothing in lemma-gate needs GitHub at run time. Build the image once, push it to your own registry, and copy a template from [`templates/ci`](templates/ci):

| Template | What it does |
| --- | --- |
| [`.gitlab-ci.lemma-gate.yml`](templates/ci/.gitlab-ci.lemma-gate.yml) | runs the gate, uploads SARIF, JUnit and `report.html`, and fails the pipeline in a second job if the verdict is FAIL |
| [`Jenkinsfile.lemma-gate`](templates/ci/Jenkinsfile.lemma-gate) | a declarative pipeline that publishes JUnit and archives the HTML report |
| [`run_airgapped.sh`](templates/ci/run_airgapped.sh) | packs the image into one file with its SHA-256, and runs it elsewhere with no network, a read-only file system and no capabilities |

[docs/COMMERCIAL_BRIDGE.md](docs/COMMERCIAL_BRIDGE.md) says how each of them was tested, and where it was not.

### The offline appliance

[`appliance/`](appliance) turns the image into something that a CAD team can check by itself. [`APPLIANCE_MANIFEST.json`](appliance/APPLIANCE_MANIFEST.json) names every tool with its version and the SHA-256 of its binaries. `appliance/verify_appliance.sh lemma-gate-1.1.1-linux-x64.tar.gz` compares the image with it, with no network, and grades an example whose result is known.

| File | What it is for |
| --- | --- |
| [`sbom.cdx.json`](appliance/sbom.cdx.json) | the software bill of materials, CycloneDX 1.6: every package in the image |
| [`THIRD_PARTY_LICENSES.md`](appliance/THIRD_PARTY_LICENSES.md) | the licence of each part. lemma-gate is MIT, and the tools in the image have licences of their own |
| [`test_offline_lifecycle.sh`](appliance/test_offline_lifecycle.sh) | install, first report, viewing, upgrade and rollback, all without a network |
| [`OFFLINE_VALIDATION_RECORD.md`](appliance/OFFLINE_VALIDATION_RECORD.md) | what that test found, with its date |

[docs/APPLIANCE_SUPPORT.md](docs/APPLIANCE_SUPPORT.md) says what is pinned, what is not, and who keeps it working when the tools change.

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
| [Assurance](#the-assertions-that-pass) (option) | Only if you ask for it: an assertion has a dead clause or notices no fault, or an assumption hides a case |

Both rates are judged without the mutants that are [proven equal](#equivalent-mutants) to the design with no assumption. The raw rates, which count them, are always reported too.

Exit codes: `0` the gate passed, `1` it failed, `2` it could not run. With [`--mode`](#what-a-ci-job-does-with-it) the policy decides instead. A timeout or an unknown result is never a pass. Only a counterexample counts as a kill.

Each SVA file gets an unbounded proof of its own. If a proof does not end within `formal.timeout`, its open assertions are tried one by one, and then what is left together. All of them must be proven. The report names those that are not.

### Reproducibility

The same inputs and tools give the same `attestation.json`, byte for byte. Only with the settings
for large designs does it also have a field `telemetry`, with memory and times, which is in no
digest and never the same twice. Between platforms two things can differ. Yosys names the compiler that built it. And if a mutant breaks several assertions
in the same cycle, the solver can show a counterexample to another one of them (`killed_by`). The
report therefore also gives a cross-host SHA-256, which leaves out these two and the container
record. Tool releases, source commits, inputs, settings, and the outcome of every property and
mutant stay in it. OSS CAD Suite 2026-12-09 has a Verilator for arm64 Linux that is one commit newer
than the one for x64 Linux and macOS, so on arm64 Linux the cross-host SHA-256 is another one too.

`killed_by` holds at most five assertions, because the summary of SBY ends there. The kills in
`assertion_assurance_record` are complete.

In the image, the attestation records the digest of the base image and of the OSS CAD Suite
archive. The Ubuntu packages in the image are not pinned.

## Configuration

```yaml
version: 1
top: my_block
clock: clk
reset: {signal: rst_n, active: low}   # assumed active in the first cycle, then free
rtl: [rtl/my_block.sv]
sva: [sva/my_block_sva.sv]            # checker modules and their bind statements; [] for lemma-agent
headers: []                           # `include files
defines: {}
parameters: {}                        # of the top module
frontend: slang                       # or verilog: convert the RTL with sv2v first
multiclock: false                     # true: see "Several clocks"
more_clocks: []                       # the clocks besides `clock`
more_resets: []                       # for example [{signal: dst_rst_n, active: low}]
port_only_sva: false                  # true: reject SVA that uses an internal signal
lint:
  waive: []                           # Verilator rules, for example UNUSEDSIGNAL
formal:                               # the values below are the defaults
  depth: 20
  timeout: 600
  bmc_engine: smtbmc bitwuzla
  prove_engine: abc pdr               # with the method certified, others help: see "The kill engine"
  cover_engine: smtbmc z3
  required_covers: []
  history_registers: false            # true: for checkers that follow the design one cycle late
  known_unreached: []                 # covers that the depth does not reach; an error if one is reached
suite:                                # for assertions that were written for another tool
  expand_macros: false                # true: with macros such as `ASSERT
  defines: []                         # for the assertions only, for example FPV_ON
  inline: false                       # true: grade the assertions inside the RTL files too
  set_aside: []                       # statements that the engine cannot check; every report names them
requirements: []                      # [{id: LOCK-1, text: "A locked register keeps its value."}]
output_qualifiers: {}                 # {rdata: rvalid}: rdata has a meaning only while rvalid is 1
copy_check:                           # see "Assertions that repeat the RTL"
  enabled: true
  rule: structure                     # or meaning, which suspects much more
effort:                               # how hard the solvers try, counted and not timed
  pdr_frames: 400
  pdr_conflicts: 200000
  induction_depth: 24
  search_conflicts: 200000
  witness_margin: 4
  ric3: auto                          # on: rIC3 must be there; off: never use it
simulation:                           # before the proofs. It can only add kills and save time
  mode: auto                          # on: there must be a C++ compiler; off: proofs only
  episodes: 96
  cycles: 64
  deep_episodes: 768                  # more runs for the faults that the first ones do not kill
  meta_chunk_size: 128                # faults in one compiled model, 0: all. Less needs less memory
  confirm: 3                          # kills of each set that a proof repeats as a control
assurance:                            # see "The assertions that pass"
  enabled: false
  max_clauses: 200
  timeout: 120
  fail_on: []                         # zero_kill, dead_clause, over_constraint
mutation:
  method: certified                   # or bounded: the method of 0.9.0 and before
  seed: 1
  max_mutants: 100                    # 0: every fault, a full census
  held_out_fraction: 0.4
  holdout_families: []                # fault classes that are held out as a whole
  holdout_families_drawn: 0           # how many more of them the secret salt draws
  tuning_threshold: 0.9
  held_out_threshold: 0.9
  timeout: 120
  equivalence: true                   # classify the survivors with a proof
  equivalence_timeout: 300
  equivalence_engine: abc pdr
  threshold_basis: certified          # or effective, or raw: see "Equivalent mutants"
  targets: []                         # RTL files to mutate; empty means all of them
  fault_classes: [operator]           # more classes: see "Fault classes"
  coi_targets: []                     # these four are for large designs, see "Large designs"
  sampling: equal                     # or stratified, or sequential
  max_mutants_per_split: 0            # with stratified sampling, in place of max_mutants
  cone_slicing: false
  strict_coverage_classes: []         # never sample these, see "Strict coverage"
  security_coi: false                 # find the coi_targets by name: alerts, errors, locks
  strict_ci_gate: true                # a sample must clear the threshold with its lower bound
policy:                               # what you accept, see docs/LVEF_v2_0.md, chapter 13
  name: gate-thresholds               # any name and version; they stand in every report
  version: "1"
  profile: ""                         # exploration, milestone or release_review: fills in the rest
  # These four are the thresholds from `mutation` under another name. Set each in one place only.
  # min_tuning_effectiveness: 0.9     # mutation.tuning_threshold
  # min_held_out_effectiveness: 0.9   # mutation.held_out_threshold
  # basis: certified                  # mutation.threshold_basis
  # require_lower_bound: true         # mutation.strict_ci_gate
  min_completeness: 0.95
  min_certainty: 0.95
  review_open_faults: [cwe_1262, cwe_1280, cwe_1271]   # an open fault of these needs a person
  require_predeclared_holdout: false
  held_out_sha256: ""                 # from lemma-gate commit-hash
  require_replay: false
  accept_conditional: false           # with --mode enforce: does CONDITIONAL pass?
  accept_advisory: false              # ... or only if no open point is blocking?
  blocking: [check_not_finished, open_fault_for_review, assumption_masked, rtl_copy_suspect,
             requirement_not_proven, statement_set_aside]   # all other open points are advisory
  min_requirement_coverage: 0.0       # share of `requirements` that must be PROVEN
  accepted_rtl_copies: []             # suspected copies of the RTL that you sign for
```

`--max-workers` (or `--jobs`) limits how many solvers run at once. The default is one for each core
and each 4 GB of memory, so 2 on a machine with 8 GB. Every check has a time limit as a fuse, and a solver
that runs out of memory stops the gate with an error, not with a verdict. With `--mode`, that run
leaves a record that says `INCOMPLETE`.

### History registers

A checker that sees only the ports often learns one cycle late what the design did. Its model of a
register then lags behind, and an unbounded proof can run forever. With
`formal.history_registers: true`, the proof runs on a copy of the design in which each register
with a reset also has a register that holds its last value. They drive nothing in the design or in
a checker, so a proof on the copy holds for the design. Bounded checks and mutants are not affected.

### Several clocks

```yaml
clock: src_clk
reset: {signal: src_rst_n, active: low}
multiclock: true
more_clocks: [dst_clk]
more_resets: [{signal: dst_rst_n, active: low}]
```

The model then has steps of its own, and in each step every clock can rise, fall or stay. So one proof covers every ratio and every phase of the clocks, also a clock that stops. Every reset is active until each clock has risen once, and acts at once after that. `disable iff` ends an attempt at any time, as IEEE 1800 says, and not only at a clock edge. An assertion can use either clock, and an assumption about a reset can use `$global_clock`. Verilator does not read `$global_clock`, and other tools need a `global clocking` block for it, so the validation kit of such a checker does not get the label "dual-parser verified". `formal.depth` counts steps, and one clock period takes at least two, so choose about twice the depth.

What this finds is an error of the protocol between two clocks: a pointer in the wrong code, a flag that comes too early, data that is read before it is there. **It does not model metastability.** It is no structural CDC check, and it says nothing about timing constraints. A synchronizer that is one stage too short still moves the data correctly in this model.

`init` and `mirror` find the clocks of the top module by themselves. Use `--max-workers 2` on a small machine, because these proofs take more memory. [`benchmarks/multiclock_cdc_fifo_gray`](benchmarks/multiclock_cdc_fifo_gray/METHODOLOGY.md) is a complete example.

### Front ends

`frontend: slang` reads the RTL and the SVA with `read_slang`: packages, structs, typedefs and `bind`. lemma-gate uses the slang plugin of OSS CAD Suite, or the `read_slang` that is built into Yosys 0.67 and later if there is no plugin.

`frontend: verilog` first converts the RTL to plain Verilog with [sv2v](https://github.com/zachjs/sv2v), which must be on your `PATH`. The image of the GitHub Action does not contain sv2v, so this front end is for local use. Use it if slang cannot elaborate the RTL. The SVA is still read by slang, because neither sv2v nor the Verilog reader of Yosys supports `bind` with clocked assertions.

### Port-only SVA

With `port_only_sva: true` the body of the top module is cut out, and the SVA must elaborate against what is left. A hierarchical name, a `bind` connection to an internal signal, or a `.*` that picks one up fails in the compiler. SVA that binds to a submodule, instantiates a design module, or hides text in `` `include `` or an unknown macro is rejected too.

This shows that the assertions use the ports only. It cannot show that their author did not read the RTL.

### Which SVA you can write

Write standard clocked assertions in a checker module and attach it with `bind`. The body is a boolean expression, or one top-level `|->` or `|=>`. `disable iff`, `$past`, `$stable`, `$rose` and `$fell` work. So do named properties and sequences with arguments, `default clocking` and `default disable iff`: they are written into each assertion before anything else happens.

Delays work on both sides of an implication, and in covers:

```systemverilog
a_alert: assert property (@(posedge clk) disable iff (!rst_n) bad |-> ##1 alert);
a_ack:   assert property (@(posedge clk) disable iff (!rst_n) req ##1 gnt |-> ##[1:3] ack);
a_data:  assert property (@(posedge clk) disable iff (!rst_n) done |-> q == $past(d, 4));
```

| Form | Limits |
| --- | --- |
| `##k`, `##[m:n]` | from 0 to 16, on both sides of `\|->` and `\|=>`. One side: at most 32 cycles |
| `a [*n]`, `a [*m:n]` | from 1 to 16 times, on both sides, also for a sequence |
| `##[m:$]`, `[*m:$]` | on the left side, and on the right side where the property can fail |
| `a throughout s`, `s intersect t` | both sides |
| `s_eventually e` | alone, or after `\|->` and `\|=>`; in an `assume` it is a fairness assumption |
| `$past(x, k)` | `k` from 1 to 8 |

`k`, `m` and `n` can be constant expressions with parameters, such as `##LATENCY`. slang says what they are in your configuration.

Yosys cannot read an implication or a sequence, so lemma-gate rewrites it for the engine: to a boolean property, and for sequences to registers that run a finite automaton. slang's syntax tree has to show the same structure as that translation, or the gate stops. Your file is not changed, and the export holds it as you wrote it. The test suite compares these forms with Verilator's own implementation on random stimulus, over 50,000 cycles for each property, and those that Verilator does not read with a reference of our own, with resets in the middle of an attempt, overlapping attempts, and attempts that are never triggered.

Two assertions can have the same label, for example in two checkers. The second one then gets a name of its own, `a_ready_2`, and every report says which statement that is.

Everything else stops the gate with an error and is never skipped: `$isunknown`, since the engine has no `x`, `[->n]`, `[=n]`, `within`, `first_match`, liveness operators other than `s_eventually`, local variables, and a clocking block with signals. In a suite that you do not want to change, name such a statement in `suite.set_aside`. It is then taken out, and listed in every report.

`s_eventually` is proven with a liveness-to-safety reduction: either no request can wait for ever, at any depth, or the record names the shortest loop in which one does. For `a ##[1:2] b |-> c`, IEEE 1800 asks for `c` after every match, and Verilator 5.055 misses matches that overlap. So lemma-gate can report a failure that your simulation does not show. [docs/MULTI_CYCLE_SVA.md](docs/MULTI_CYCLE_SVA.md) lists four such differences, each with a test that repeats it.

## Mutation grading

Each mutant changes one operator: a relational, arithmetic or bitwise operator, a guard such as one half of `valid && ready`, or a constant. A keyed hash of the seed splits the mutants into two sets, with the same mix of operators in each:

- **Tuning:** visible. Use the survivors to improve the assertions.
- **Held-out:** used only for the final grade. Its SHA-256 is fixed before grading.

### Fault classes

`mutation.fault_classes` adds faults that a wrong operator does not make. Each mutant has its class in `attestation.json`, both sets get a proportional share of each class, and `REPORT.md` shows the kill rates by class.

| Class | Faults |
| --- | --- |
| `operator` | the default: one wrong operator, guard or constant |
| `temporal` | an output is one cycle late, loses the first cycle of each pulse, or keeps only that one |
| `cwe_1262_lock_bypass` | a register lock or a write enable is ignored or weakened |
| `cwe_1280_access_guard` | an error, privilege or address check is ignored, weakened, or one cycle late |
| `cwe_1271_reset_leak` | a register is not reset, or gets a wrong value from reset |
| `part_select` | a slice is one bit off or one bit short, or an index is one off |
| `shift_op` | a shift goes in the other direction |
| `ternary_mux` | the two arms of `c ? a : b` are swapped |
| `case_drop` | an item of a `case` statement is missing, or its default |
| `fsm_redirect` | a state machine goes to another legal state |
| `const_boundary` | a constant is 0, 1, the largest value of its width, or the one below it |
| `concat_reorder` | two neighbours in a concatenation are swapped |

`security` names the three classes with a CWE number, and `rtl_bugs` the last seven. The numbers are those of the [Common Weakness Enumeration](https://cwe.mitre.org/). The faults are examples of these weaknesses, not a complete test for them.

The faults come from the syntax tree of slang after elaboration, so each one is about logic that these parameters build, with its real width. If slang cannot elaborate the design, the operator faults come from the text, and the report says so.

A lock is not found by its name. lemma-gate looks in the elaborated netlist for registers that keep a value until reset and stop another register while they have it, and for comparisons of an input with a constant that decide whether a register can change. Names inside the design, comments and layout play no part. A port or struct field with a name such as `regwen`, `we` or `err` counts too.

### The two sets

A high tuning rate with a low held-out rate means that the assertions were fitted to the mutants that were visible.

Mutants that do not elaborate, or that leave the netlist unchanged (for example in a generate branch that the parameters switch off), are listed and not graded. An assertion inside the RTL counts as a kill only with `suite.inline: true`. lemma-gate then first proves that the RTL with its assertions is the same circuit as the RTL without them.

The split can be computed by anyone who has the RTL and the seed. To keep it secret, set `LEMMA_GATE_HELD_OUT_SALT` to a random value of at least 16 characters and reveal it after grading. The salt is read from the environment only. It is not passed to the tools, and lemma-gate stops if it would appear in a response, a report or an attestation. The report names held-out survivors, so change the seed or the salt after you have acted on them.

### Equivalent mutants

Some mutants change the text of the design and not its behaviour. No assertion can kill them. lemma-gate compares each survivor with the design in a miter: the same inputs drive both, and all outputs must be equal in every cycle. It asks twice, first without any `assume` of yours and then with all of them. Each mutant gets one class.

| Class | Meaning | In the certified rate |
| --- | --- | --- |
| `KILLED_SIM` | An assertion fails on it in the simulation. The report has the cycle and the trace | killed |
| `KILLED` | An assertion fails on it within `formal.depth` | killed |
| `KILLED_LATE` | An assertion fails on it, and only later. The report says in which cycle | killed |
| `PROVEN_EQUIVALENT_DESIGN` | No output ever differs, whatever the environment does | left out |
| `ASSUMPTION_MASKED` | An output can differ, but not while your assumptions hold. The report names the line that hides it | a gap |
| `EQUIVALENT_UNDER_PROTOCOL` | An output can differ, but only where one of your `output_qualifiers` excuses it | a gap, listed apart |
| `CERTIFIED_ESCAPE` | An output can differ, and no assertion fails on it at any depth | a gap |
| `UNDECIDED_EFFORT`, `EQUIV_UNDECIDED` | The effort budget ended first | a gap, and the result is `INCOMPLETE` if it could matter |

- `raw_kill_rate` = killed / all mutants
- `certified_kill_rate` = killed / (all mutants - `PROVEN_EQUIVALENT_DESIGN`). The gate uses this one.
- `effective_kill_rate` = killed / (all mutants - `PROVEN_EQUIVALENT_DESIGN` - `ASSUMPTION_MASKED`). The rate of the older releases.

So an `assume` that is too strong cannot make a suite look better. It makes a list of faults that it hides.

A proof of `PROVEN_EQUIVALENT_DESIGN` rests on two things: the reset in the first cycle, and the same arbitrary power-up state in both circuits. Each grade also runs controls. The design must equal itself, and a killed mutant must differ. If one fails, no mutant counts as equivalent.

`CERTIFIED_ESCAPE` is not always a missing check. The outputs may differ only where they have no meaning, such as data while `valid` is low. Say so with `output_qualifiers: {rdata: rvalid}`. The mutant stays in the rate, and the report lists it with your rule.

### The kill engine

Most faults are easy to notice, and a proof for each of them is a waste. So all of them go into **one** netlist that is elaborated once, and an input `mutsel` chooses which fault is active. Verilator runs the lowered assertions beside it on random stimulus that keeps your assumptions, on the traces that reached the covers, and on the traces of earlier proofs. Whatever fails an assertion there is `KILLED_SIM`. This needs a C++ compiler. Without one, every fault goes to the proofs, which takes longer.

The model is compiled in parts of `meta_chunk_size` faults, 128 unless you set another number, so that the memory of the compiler does not grow with the design. The size of a part changes the cost and never a result.

What the simulation leaves goes through two fast filters before a proof of equivalence is tried:

- **The falsifier.** A fault that looks like the design so far runs on inputs that may break your assumptions. If an output differs in any cycle, no proof of equivalence can succeed, and none is tried. This is a `NON_EQUIVALENT_SIM_WITNESS`. Each one is a trace, and a trace that keeps your assumptions is also the start of the next search for a kill.
- **The fast proof.** A SAT solver is asked whether the fault changes the next value of a register or an output, whatever the registers hold. If not, it is equal to the design. Only the logic around the edit is in that question, so it takes a fraction of a second, and it needs no new elaboration.

The simulation adds kills and witnesses, and never decides alone that a fault escapes. These controls guard it: with `mutsel` 0 the netlist is proven equal to the design, the design runs through all of the stimulus without a failure and gives the same outputs in every part, the formal engine repeats some of the kills and one witness, and the fast proof has to say no for faults that are known to differ.

A fault that shows itself after 30 cycles survives a search of 20. So the survivors go through three stages:

1. A bounded search to `formal.depth`. Most faults end here.
2. The miter gives a trace that shows the fault at an output. This trace is replayed against the assertions, and the search goes on until just after it.
3. An unbounded proof of the assertions on the faulty design. It ends with a kill, however late, or with the proof that there is none.

PDR and k-induction work on a proof at the same time, and the first answer counts. Each budget is a number of frames, conflicts or cycles and stands in the attestation. [rIC3](https://github.com/gipsyh/rIC3) gives a second opinion if it is on `PATH`, as in the image. It has no budget that can be counted, so it never decides: a verdict could then depend on how fast the machine is. If it contradicts the other two, the check ends as an error.

### Requirements

```systemverilog
// @req:LOCK-1
a_locked: assert property (@(posedge clk) disable iff (!rst_n) locked |=> $stable(cfg));
```

With `requirements` in `lemma.yaml`, every report has a matrix: each requirement is `PROVEN`, `BOUNDED`, `UNKNOWN` or `MISSING`, with the assertions that name it. `policy.min_requirement_coverage` makes it a criterion.

### Assertions that repeat the RTL

An assertion that computes the same expression as the design is always proven and kills everything. It says nothing about the specification. lemma-gate marks an assertion as `RTL_COPY_SUSPECT` if it holds an expression of at least 8 operators that stands in the design too, whatever the names are. A suspect does not take part in the grading, unless you sign for it in `policy.accepted_rtl_copies`. A copy that was rewritten into another form is not found this way. `copy_check.rule: meaning` finds more, and also suspects many independent assertions; [chapter 7](docs/LVEF_v2_0.md#7-assertion-effectiveness) has the numbers.

### The assertions that pass

A kill rate says how good a suite is. It does not say which assertion is worth its line. With `assurance.enabled: true`, which `mirror` sets, lemma-gate audits each assertion that passes:

- **Dead clauses.** lemma-gate drops a condition from the left side, drops an alternative from the right side, makes a bound tighter or a window shorter, or takes a reason out of `disable iff`. Each change makes the property ask for more. If it is still proven, the clause does nothing: the assertion could say more than it does, or the design cannot do what the clause is about. The report shows the stronger property, and which surviving faults it would notice.
- **Assertions without a kill.** Every killed fault runs against all assertions, not only until the first one fails. So the report says for each assertion which faults it notices, and which nobody else does. An assertion without a kill is not wrong. It says that none of these faults touches what it is about.
- **Assumptions that hide something.** Each `assume` is taken out once. The report says which cases can happen only then, which input bits it holds still, and which assertions need it. The assumptions of a formal testbench are often there on purpose. Then this is the list to read before you say what was proven.
- **Triggers.** An assertion whose left side is true only during reset, or never within the depth, is named.

It all stands in `attestation.json` as `assertion_assurance_record`, and in all reports. These are questions to an engineer, so they do not change the verdict unless you name them in `assurance.fail_on`. [docs/ASSURANCE.md](docs/ASSURANCE.md) says how each check works and what it does not show.

### Large designs

Four settings keep the work bounded when a design has too many mutants to grade them all. They need `frontend: slang`.

```yaml
mutation:
  coi_targets: [tl_o, alert_o]        # only logic that can reach these outputs
  sampling: stratified
  max_mutants_per_split: 60           # for each of the two sets
  cone_slicing: true
```

- **`coi_targets`** makes mutants only in the structural backward cone of influence of these outputs, as Yosys finds it, and compares mutants with the design only there. Nothing is claimed about other outputs. How much this saves depends on the design: a block with separate paths loses most of its mutants, a crossbar almost none.
- **`sampling: stratified`** draws a sample of the mutants in which each fault class has its share. The order depends on the seed only, so a larger sample contains the smaller one. Every kill rate then gets a **95 % Wilson score interval** and an exact **95 % lower bound**, and the lower bound has to meet the threshold.
- **`sampling: sequential`** grades in batches and stops as soon as the lower bound is above the threshold or the upper bound is below it. The bounds are made for that, so looking after each batch does not spoil them.
- **`cone_slicing`** gives each solver job only the logic that its question can see. An equivalent mutant is often shown by one induction step over matching registers, as a logic equivalence checker does it, and not by a proof over all cycles.
- **`local_state`** is for equivalent mutants that this step does not settle, for example another reset value of the mask of an arbiter. It follows only the registers that the fault can change over all cycles, with every other register as a free input. On OpenTitan's crossbar, this took less than a minute for faults that needed more than an hour before. It can only show that a mutant is equivalent. It is off unless you set it.

#### Strict coverage: no sample for security and timing

A sample is fine for wrong operators. It is not for a register lock. `strict_coverage_classes`, or the option on the command line, grades **every** mutant of a class and samples only the others:

```sh
lemma-gate check --strict-coverage cwe_1262,cwe_1280,cwe_1271,temporal
```

`REPORT.md` then shows for each class how many mutants were made, how many can be graded, and what became of them. The interval is about the sampled classes only, because a rate over both parts would estimate nothing. "Every mutant" means every one that lemma-gate makes, not every weakness of that kind.

`security_coi: true` takes the outputs whose names say alert, error, lock or privilege as `coi_targets`. What that saves depends on the design, and the report states it: 45 % of the cells of `secure_reg_alert_ctrl` are outside of that cone, and only 2 % of OpenTitan's `rv_timer`, where the bus interface can raise the alert.

#### A gate that does not flicker: `strict_ci_gate`

A sample of 20 with 19 kills has a rate of 95 %, and says much less about the other faults. So the lower bound of a sample must meet the threshold too. This is the default since 1.0. If every fault was graded, there is no sampling error, and the rate itself decides. If a sample is too small, the reason says how many mutants would do. You can also ask before, with the Wilson interval as a first guess:

```sh
lemma-gate sample-size --threshold 0.85 --rate 0.95    # a lower bound of 85 % at a rate of 95 %
lemma-gate sample-size --margin 0.05 --rate 0.95       # an interval of +/- 5 points
```

The attestation then also has `design_scale`: modules, instances, word-level Yosys cells, wires, flip-flop bits. These cells are not gates. And it has `telemetry`: the largest memory of one tool process, the p50, p95 and longest solver time, and mutants per minute. Telemetry is measured, so it is never the same twice. It stands in `attestation.json` outside every digest.

The largest design that we have graded is the main crossbar of OpenTitan Earlgrey, see below. We have not tried designs of a million gates, and make no claim about them. Grade such a chip block by block.

## Hand-over to other tools

```sh
lemma-gate export --attestation lemma-out/attestation.json --out-dir dist/
```

| Format | Output |
| --- | --- |
| `sarif` | `lemma-gate.sarif`, SARIF 2.1.0: why the gate failed, and each surviving mutant at its line, marked as a verification gap and not as a defect |
| `junit` | `junit.xml`: one test case for each assertion, cover and fault class |
| `ucis` | `ucis_bridge.xml` and `.json`: assertions and mutants in the hierarchy of the coverage standard UCIS 1.0 |
| `commercial-kit` | `commercial_kit/`: scripts to check the generated SVA in VCS, Xcelium, Questa Formal and JasperGold on your own machine |

`--format sarif,junit` selects some of them. The kit is **ready for client-hosted verification; statically dual-parser verified**: slang in its strict IEEE 1800-2017 mode and Verilator both accept the RTL with the SVA. We have not run a commercial tool. [docs/COMMERCIAL_BRIDGE.md](docs/COMMERCIAL_BRIDGE.md) has the details.

### Start scripts of each run

Every run writes `export/`: `bind_sva.sv` with your SVA as you wrote it, and the start scripts `jasper_import.tcl` and `questa_formal_import.tcl`. The SVA is checked as source text. **Neither the SVA nor the scripts were run in a commercial tool.** Expect to adapt the commands to your version.

## Reports

### Two pages for a manager

```sh
lemma-gate report --executive --attestation lemma-out/attestation.json --out executive_triage.html
```

Page 1 has the disposition, the dimensions, both kill rates with their intervals, the security and timing classes, the size of the design, what the run took, and the digest. Page 2 is the **Engineering Action Plan**: for each point a priority, the observation, the recommended action, the role that owns it, and the evidence that closes it. Security comes first, then timing, then the rest, with the cycle in which a fault shows and a small waveform. It prints on two pages of A4 or US Letter. A property that it proposes comes from one trace, so prove it before you keep it.

Two examples, both on the unchanged suites of the benchmarks below: [OpenTitan `rv_timer`](https://lemmasilicon.dev/demos/opentitan-rv-timer-executive.html) and [OpenTitan `xbar_main`](https://lemmasilicon.dev/demos/opentitan-xbar-main-executive.html).

### The full report

```sh
lemma-gate report --attestation lemma-out/attestation.json --out report.html
```

This writes one HTML file without any external resource, so it also works offline and prints cleanly. It shows the disposition with each criterion, the dimensions, the Engineering Action Plan, the rounds of an agent run, the fault classes, and the waveforms of surviving mutants at the ports, with the cycle in which they differ. It reads the files that lie beside the attestation, for example `evidence.json` and `witnesses.json`, and stops if one of them belongs to another result.

Three examples: the [main crossbar of OpenTitan](https://lemmasilicon.dev/demos/opentitan-xbar-main-report.html), [`secure_reg_alert_ctrl`](https://lemmasilicon.dev/demos/cleanroom-secure-ctrl-report.html) and [OpenTitan `rv_timer`](https://lemmasilicon.dev/demos/opentitan-rv-timer-report.html).

## Optional: let a model write assertions

Nothing above needs this part. `lemma-agent` writes the assertions, and lemma-gate judges them. The model works blind: it gets the
specification and the ports, and it sees the design only as a black box.

```sh
pip install '.[agent]'
export LEMMA_GATE_HELD_OUT_SALT=$(openssl rand -hex 24)
lemma-agent run --config lemma.yaml --spec spec.md --out agent-out
```

1. **Plan.** The model gets the specification, the port list and the packages you name with `--interface`. The run stops if a line of the RTL body is in that text. The answer is `verif_plan.json`.
2. **Draft.** For each requirement the model writes 4 drafts in two answers: two about protocol and safety, and two about corner cases and security. Each draft goes through a silent loop: slang and Verilator read it, it needs only the ports, it is proven and exercised, no clause of it is dead, it does not repeat the RTL, and no other draft implies it. What is left is the checker of round 1. The model hears no reasons. `evidence.json` holds how many drafts each check took out. `--candidates 0` switches this off, and then the model writes the checker of round 1 itself.
3. **Refine**, at most 4 rounds. The model sees counterexample traces, unreachable covers, and a port-level witness for each surviving tuning mutant that is not proven equivalent. Assertions that are false, vacuous or not proven in the time limit are removed and recorded in `evidence.json`.
4. **Seal.** The best suite is graded once on the held-out mutants. Then the bundle runs again in another process and directory, and `attestation.json` must have the same bytes.

`port_only_sva: true` and a salt are required. The specification and the port list go to the provider that you choose.

### Witnesses: no RTL in the feedback

A miter of the design and the mutant gives an input that tells them apart. The model gets this trace and nothing else about the mutant:

```json
{"id": "94e65949a50a", "first_cycle": 0, "differs_in_cycle": 2,
 "inputs":         {"rst_n": "0 1 1", "in_valid": "0 1 0", "in_data": "0 5 0"},
 "golden_outputs": {"out_valid": "0 0 1", "out_data": "0 0 5"},
 "mutant_outputs": {"out_data": "0 0 4"}}
```

Struct ports are shown field by field. Before a response leaves lemma-gate, a guard compares it with the RTL. It stops the run if there is a line, a file name or an internal name of the RTL in it.

### One pinned model

```yaml
agent:
  provider: claude-cli          # or anthropic, openai, openai_compat, cli_exec
  model: claude-opus-5-6
  effort: high                  # or xhigh, max
  max_rounds: 4
  allow_model_fallback: false   # true is an error
```

A run has one model. The command line cannot overrule the config, and an answer from any other model stops the run. `evidence.json` holds the model that each answer names and the SHA-256 of each prompt.

| `--provider` | Settings |
| --- | --- |
| `anthropic` (default) | `ANTHROPIC_API_KEY`, or a login with the [ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart). The default model is `claude-opus-5-6`, which needs 30-day data retention. A refused request is an error. |
| `openai` | `LEMMA_AGENT_MODEL`, `LEMMA_AGENT_API_KEY` |
| `openai_compat` | An open-weight model on a server of your own, such as vLLM or Ollama: `--base-url http://localhost:11434/v1 --model NAME`. It refuses a host with a public address, uses no proxy, follows no redirect, and sends no key but `LEMMA_AGENT_API_KEY`. See [docs/APPLIANCE_SUPPORT.md](docs/APPLIANCE_SUPPORT.md) |
| `claude-cli` | A login of [Claude Code](https://code.claude.com/docs). Each prompt starts a new `claude -p` without tools, settings, memory or session, in an empty directory in `/tmp`. The salt is not in its environment. On macOS it also runs in a sandbox that cannot read the project, lemma-gate or the output; on other systems there is no such sandbox. |
| `cli_exec` | Any program that reads a prompt on stdin and writes the answer to stdout, see below |
| `replay` | `--transcript`: recorded answers, without a model or a network |
| `mailbox` | `--transcript`: prompts and answers as files, for an agent or a person outside the process |

#### Your own command line model

`cli_exec` runs a program of your choice, for example a wrapper for a local vLLM or Ollama server, `codex exec`, or a tool inside an air-gapped network:

```yaml
agent:
  provider: cli_exec
  model: my-model-2026-10
  command: [my-llm, --model, "{model}", --effort, "{effort}", --json]
  answer: json                  # or text (the default): all of stdout is the answer
  answer_field: choices.0.message.content
  model_field: model            # an answer of another model stops the run
  pass_env: [MY_LLM_TOKEN]      # names only; nothing else of your environment is passed on
```

`command` is a list of arguments, not a shell line. `{system}` puts the rules of the task into an argument. Without it, they come first on stdin. Each prompt starts a new process in an empty directory in `/tmp`, with the same sandbox on macOS as `claude-cli`. **On other systems there is no sandbox**, so use a program that cannot read files, or an account that cannot read the RTL. The receipt of each answer says whether there was one.

With `answer: text`, nothing shows which model answered. The receipt then has `model_confirmed: false`. The tests use small stand-in programs. No run with Codex has been made here. `openai_compat` is tested with a mock server that speaks the same protocol, and with no real open-weight model.

If the model is busy, the same model is asked again for about two minutes. If it still does not answer, or if memory runs out, the run ends with exit code 3. Its state is in `checkpoint.json`, which is replaced in one step after each answer and each round. The same command with `--resume` goes on from there. A run that was killed can be resumed in the same way, and `evidence.json` lists every interruption.

### Pre-registration

```sh
lemma-agent preregister --config lemma.yaml --spec spec.md --design "my_block at 1a2b3c" --out PREREGISTRATION.json
git add PREREGISTRATION.json && git commit -m "Register the run"
lemma-agent run --config lemma.yaml --spec spec.md --out agent-out --preregistration PREREGISTRATION.json
```

The file fixes the model, the thresholds, the number of rounds, and the SHA-256 of the config, of every input, of both sets of mutants, of the salt and of lemma-gate itself. The run does not start if the file is not committed or if one of these is different.

## Benchmarks: every fault, with proofs that have no depth limit

Four public blocks under LVEF 2.0, with the policy profile `milestone` as it is: at least 90 % certified in each half. The two halves are never added up. Every fault that can be graded was graded, so a rate is a count and has no interval.

<!-- certified results: written by benchmarks/certified_table.py. Do not edit by hand. -->
| Block | Faults | Raw | Certified | Minimal set | Proven to escape | Hidden by an `assume` | States and outputs noticed | Disposition |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [`alert_handler_esc_timer`](benchmarks/upstream_suite_alert_handler_esc_timer/certified/REPORT.md) | 174 | 63.8 % held-out (44/69)<br>61.9 % tuning (65/105) | 66.7 % held-out (44/66)<br>67.0 % tuning (65/97) | 56.0 % held-out (14/25)<br>56.2 % tuning (18/32) | 45 | 8 | 88.9 % | Review required |
| [`xbar_main`](benchmarks/opentitan_xbar_main/certified/REPORT.md) | 951 | 92.9 % held-out (353/380)<br>94.4 % tuning (539/571) | 97.8 % held-out (353/361)<br>98.9 % tuning (539/545) | 98.7 % held-out (148/150)<br>99.0 % tuning (197/199) | 14 | 0 | 48.0 % | Conditional (1 blocking, 2 advisory) |
| [`rv_timer`](benchmarks/opentitan_rv_timer/certified/REPORT.md) | 297 | 83.1 % held-out (98/118)<br>82.7 % tuning (148/179) | 98.0 % held-out (98/100)<br>98.0 % tuning (148/151) | 98.9 % held-out (92/93)<br>99.2 % tuning (122/123) | 5 | 0 | 88.5 % | Conditional (1 blocking, 2 advisory) |
| [`cc_cdc_fifo_gray`](benchmarks/multiclock_cdc_fifo_gray/certified/REPORT.md) | 52 | 95.0 % held-out (19/20)<br>78.1 % tuning (25/32) | 100 % held-out (19/19)<br>86.2 % tuning (25/29) | 100 % held-out (9/9)<br>92.3 % tuning (12/13) | 4 | 0 | 100 % | Review required |
<!-- /certified results -->

- **`alert_handler_esc_timer` is OpenTitan's own suite.** We added nothing. If the default of `fsm_error` at line 141 becomes 1, all four escalation signals are always on, and it is proven that no assertion ever fails: the ones that forbid this make an exception when that flag is set.
- **The suites of `xbar_main` and `rv_timer` were written by a model** from documents and ports, for the older records below. Nobody has changed them since. OpenTitan is public, so the model may have seen this RTL in training.
- **The checker of the FIFO is ours,** and it was written with the RTL in sight.
- **No assertion was changed after a result.** The hash of each hidden half stood in this repository before its run (`holdout_commitment.json`), and the salt was added with the record (`revealed_salt.txt`). lemma-gate itself was developed with these public blocks as test cases.
- **The record of `xbar_main` is from its second complete run.** The first one, CI run 52237444135, had the same class for all 951 faults, and it revealed the hidden half. A defect of lemma-gate had made it drop every kill of the simulation. We repaired that and ran it again, so this second run was not blind.
- **The faults are planted.** No defect in OpenTitan or pulp-platform is claimed.

What it cost, as measured by the tool. "Faults per minute" is the check of the faults against the assertions, the same step in both releases. The proofs that a fault escapes or is equivalent come after it and are in the wall time. The laptop has 8 GB of memory and was in normal use. That was not enough for the crossbar: we stopped its run there when the disk filled with swapped memory, so its record is from the x64 CI, where a runner has 16 GB. Its proofs also take longer than one job may run there, so several machines share them ([how](docs/ARCHITECTURE.md#a-grade-on-several-machines)), and their time is added up.

**The rate of the crossbar in this table is lower than before, and is no measure of the speed on one machine.** The table is about 1.0. There, each of the machines repeats the setup and the simulation, about 16 minutes of the 18 that a short share takes, and all of that is in the figure. The CI job `speed (xbar_main, one machine)` does the same step on one machine, as v0.6.0 did. In the [run for v1.0.0](https://github.com/lemma-silicon/lemma-gate/actions/runs/52345882096/job/161911850481) it had 4.2 faults per minute with 3 workers, and v0.6.0 had 2.3 with 2. A [later run](https://github.com/lemma-silicon/lemma-gate/actions/runs/52396479950) of the same step had 5.4, so the runners differ. The proofs that a fault escapes come after this step and are not in the figure.

**With 1.1 the same step is faster, and the whole grade of the crossbar is not.** On one machine, the [run of the release](https://github.com/lemma-silicon/lemma-gate/actions/runs/52611173468) checked the 951 faults in 9,066 s: 6.3 per minute, with a peak of 1,155 MB for the largest process. A [run just before it](https://github.com/lemma-silicon/lemma-gate/actions/runs/52568907095/job/162687070779) had 6.5. 1.0.1 took [13,057 s](https://github.com/lemma-silicon/lemma-gate/actions/runs/52433187196/job/162205161057) in its one run: 4.4 per minute, with 1,816 MB. The complete grade with all unbounded proofs took 17.7 h and 20.3 h of machine time in the two runs, in 18 jobs, against 20.6 h in 26 jobs with 1.0.1. From start to end it took 3.4 h and 3.5 h, against 3.4 h. The long proofs that a fault escapes take most of that time, and 1.1 does not make them shorter. The result is the same, digest for digest.

**On a laptop, 1.1 makes little difference to a small block.** An Apple M2 with 8 GB graded three blocks with 1.0.1 and then with 1.1.0, with 3 workers and in normal use. The table has one run each. An earlier set, which other work on the laptop had disturbed, is left out: there each block took 6 to 18 % less time with 1.1.0. Every result is the recorded one, digest for digest. Memory is the peak of all processes together:

| Block | 1.0.1 | 1.1.0 |
| --- | --- | --- |
| `cc_cdc_fifo_gray` | 124 s, 630 MB | 104 s, 632 MB |
| `alert_handler_esc_timer` | 472 s, 864 MB | 482 s, 869 MB |
| `rv_timer` | 467 s, 1,470 MB | 466 s, 1,447 MB |

The simulation phase of `xbar_main`, up to the list of survivors, ends on this laptop with 1.1.0: 1,068 s and 1,336 MB. It killed 791 of the 951 faults. We did not measure that phase alone with 1.0.1, and we did not run the proofs for the other 160 on the laptop. Keep some GB of the disk free. In one run fewer than 400 MB were left, two solver jobs broke off, and the grade ended as `INCOMPLETE`.

**The two fast filters save seconds, not minutes.** They get the faults that still look like the design after the simulation. The counts are from the signed records of 1.1.0. For the time, we ran the equivalence check of 1.0.1 on the same laptop, one fault after the other, only for the faults that a filter settles:

| Block | Shown to differ by the falsifier | Shown to be equal by the fast proof | Left | Solver time saved |
| --- | --- | --- | --- | --- |
| `cc_cdc_fifo_gray` | 0 of 1 | 1 of 1 | 0 | 23 s |
| `alert_handler_esc_timer` | 6 of 18 | 1 of 18 | 11 | about 13 s |
| `rv_timer` | 0 of 49 | 7 of 49 | 42 | 3 s |
| `xbar_main` | 0 of 35 | 3 of 35 | 32 | not measured |

The simulation runs and the fast proofs took 0.4, 6 and 15 s on these three blocks. The runs also look for kills, so that is not the cost of the filters alone. On `rv_timer` the filters probably cost more than they save.

<!-- certified cost: written by benchmarks/certified_table.py. Do not edit by hand. -->
| Block | Cells / flip-flops | Host | Killed in simulation | Left for the solvers | Faults per minute | Before | Peak memory | Wall time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `alert_handler_esc_timer` | 119 / 75 | laptop, 3 workers | 95 of 109 kills, 87.2 % | 79 | 41.8 | not measured | 694 MB | 9 min |
| `alert_handler_esc_timer` | 119 / 75 | x64 CI, 4 workers | 95 of 109 kills, 87.2 % | 79 | 25.3 | not measured | 938 MB | 17 min |
| `xbar_main` | 3,245 / 4,553 | x64 CI, 3 workers | 781 of 892 kills, 87.6 % | 170 | 1.8 | 2.3 on one machine | 2,700 MB | 23.1 h on 26 machines together, 4.4 h elapsed |
| `rv_timer` | 405 / 240 | laptop, 3 workers | 239 of 246 kills, 97.2 % | 58 | 38 | not measured | 263 MB | 10 min |
| `rv_timer` | 405 / 240 | x64 CI, 4 workers | 229 of 246 kills, 93.1 % | 68 | 25.9 | not measured | 312 MB | 15 min |
| `cc_cdc_fifo_gray` | 48 / 22 | laptop, 3 workers | 44 of 44 kills, 100 % | 8 | 64.9 | not measured | 246 MB | 2 min |
| `cc_cdc_fifo_gray` | 48 / 22 | x64 CI, 4 workers | 44 of 44 kills, 100 % | 8 | 50 | not measured | 312 MB | 3 min |
<!-- /certified cost -->

Grade one of them again and compare the result with the record:

```sh
python3 benchmarks/replay_certified.py upstream_suite_alert_handler_esc_timer
```

The CI does this for all four on x64 Linux, and signs the records that it makes. They are in the [release](https://github.com/lemma-silicon/lemma-gate/releases/tag/v1.1.1):

```sh
gh release download v1.1.1 --repo lemma-silicon/lemma-gate --pattern '*.attestation.json'
gh attestation verify xbar_main.attestation.json --repo lemma-silicon/lemma-gate
```

The benchmarks below are the records of earlier releases. They had a depth limit and left out what an assumption hides, so `lemma-gate compare` does not put their rates beside these.

## Benchmark: an upstream suite that passes, and what escapes it

[`benchmarks/upstream_suite_alert_handler_esc_timer`](benchmarks/upstream_suite_alert_handler_esc_timer/REPORT.md):
OpenTitan's escalation timer with every assertion that upstream has for it. No assertion was written
for this benchmark, no file was changed, and no model took part. One command made it, `lemma-gate
mirror`.

| | |
| --- | ---: |
| Upstream assertions, written / checked / set aside | 40 / 38 / 2 |
| Of the checked ones, with an unbounded proof | 38 |
| Faults graded, which is every fault that can be graded in the file | 107 |
| Noticed | 59 |
| Proven to change no output | 12 |
| **Escaped, each with a waveform** | **36** |
| Kill rate, raw | 59 / 107 (55.1 %) |
| Kill rate, effective | 59 / 95 (62.1 %) |
| Assertions that notice no fault | 5 of 28 |
| Assertions with a clause that is not needed | 8 of 28 |
| Assumptions that hide a case | 2 of 7, both on purpose |

**The gate verdict is FAIL**, because the default threshold is 90 %. One of the 36 is a security
fault (CWE-1280): the error flag of the state machine is always set, so all four escalation signals
are always on. The assertions that forbid this make an exception for the same flag, so all of them pass. The block has no place for the CWE-1262, CWE-1271
and timing faults that lemma-gate makes.

This shows no bug in OpenTitan, and it is no review of its verification. OpenTitan also has
simulation and larger formal testbenches, which may notice many of these faults. The two assertions
that are set aside need a commercial tool.
[METHODOLOGY.md](benchmarks/upstream_suite_alert_handler_esc_timer/METHODOLOGY.md) says what they could
add. CI repeats the grade on x64 Linux.

## Benchmark: a FIFO between two clocks

[`benchmarks/multiclock_cdc_fifo_gray`](benchmarks/multiclock_cdc_fifo_gray/REPORT.md): the grey-code
FIFO `cc_cdc_fifo_gray` of [pulp-platform/common_cells](https://github.com/pulp-platform/common_cells),
unmodified, graded with `multiclock: true`. Its two clocks may tick at any time, and its two resets are
released at any time. The checker was written for this benchmark, because upstream has none for this
block.

| | |
| --- | ---: |
| Assertions, all proven for unbounded time | 9 |
| Faults graded, which is every fault that can be graded | 45 |
| Noticed | 38 |
| Proven to change no output | 3 |
| Escaped | 4 |
| Kill rate, raw | 38 / 45 (84.4 %) |
| Kill rate, effective | 38 / 42 (90.5 %) |

**The gate verdict is FAIL**: the held-out half is at 14 of 17 (82.4 %), below the default threshold of
90 %. We changed neither the checker nor the threshold after that. One of the four is a synchronizer
with one stage less. It still follows the protocol, so this kind of proof cannot object, and a
structural CDC check has to.
[METHODOLOGY.md](benchmarks/multiclock_cdc_fifo_gray/METHODOLOGY.md) lists all four. It took 2 minutes
with 2 workers, and CI repeats the grade on x64 Linux.

## Benchmark: a clean-room run on the OpenTitan crossbar `xbar_main`

[`benchmarks/opentitan_xbar_main`](benchmarks/opentitan_xbar_main/REPORT.md): the main crossbar of
OpenTitan Earlgrey, unmodified, with 17 modules, 1,433 instances, 3,245 word-level Yosys cells and
4,553 flip-flop bits. `claude-opus-5-6` started with no assertion and got the documents, the port
list and the packages with the types of the ports, and no other RTL. The rules were [committed
before round
1](https://github.com/lemma-silicon/lemma-gate/commit/ce7e94edd1ca810be7a423d0ceb0ae38f6bbb8d9).
**The gate verdict is PASS.**

| Step | Assertions proven | Rejected by lemma-gate | Kill rate, raw | Kill rate, effective |
| --- | ---: | --- | ---: | ---: |
| Round 0 | 0 | - | 0 / 60 (0.0 %) | 0 / 57 (0.0 %) |
| Round 1 | 0 | all 156: the bounded check did not end in time | not graded | not graded |
| Round 2 | 64 | 4 false | 56 / 60 (93.3 %) | 56 / 57 (98.2 %) |
| Round 3 | 68 | 1 not proven in time | 57 / 60 (95.0 %) | 57 / 57 (100.0 %) |
| **Sealed suite, held-out** | 68 | - | 50 / 60 (83.3 %) | **50 / 53 (94.3 %)** |

**Two limits belong beside that verdict.** The raw held-out rate is 83.3 %, below the threshold of
85 %; the registered basis is the effective rate. And the sample is small: the 95 % Wilson interval
of the effective held-out rate is 84.6 % to 98.1 %.

**The same suite, graded again with strict coverage: PASS.** All 91 security and timing faults that
can be graded were graded, and 110 of the 1,145 operator faults as a sample. The strict classes are at
33 / 36 (91.7 %) held-out, and the sample at 50 / 52, with an interval that starts at 87.0 %. The 6
open faults of the strict classes are registers with a wrong value after reset; one of them is
undecided. These settings were chosen after the blind result was known, so this is [a second look at
the suite and not a second blind run](benchmarks/opentitan_xbar_main/strict/README.md).

The sample has 120 of 1,281 mutants. The largest tool process took 902 MB, and the sealed grade 56
minutes on a laptop with 8 GB. The three real gaps change only response fields that mean nothing
while `d_valid` is low. The run models one clock, and OpenTitan is public, so the model may have
seen its RTL in training: [METHODOLOGY.md](benchmarks/opentitan_xbar_main/METHODOLOGY.md) lists what
the run does not show.

## Benchmark: a blind run on RTL that is in no training data

[`benchmarks/cleanroom_secure_ctrl`](benchmarks/cleanroom_secure_ctrl/REPORT.md): the RTL of
`secure_reg_alert_ctrl` was written for this benchmark on the day of the run, so it cannot be in the
training data of a model. `claude-opus-5-6` started with no assertion and got a specification and
the port list. The design, the bugs and the rules were
[committed before round 1](https://github.com/lemma-silicon/lemma-gate/commit/c6c3412c8b407d46cc3aadafbb7a33edbf2e4b70).
**The gate verdict is PASS.**

| Step | Assertions proven | Rejected by lemma-gate | Kill rate, raw | Kill rate, effective |
| --- | ---: | --- | ---: | ---: |
| Round 0 | 0 | - | 0 / 117 (0.0 %) | 0 / 114 (0.0 %) |
| Round 1 | 91 | none | 114 / 117 (97.4 %) | 114 / 114 (100.0 %) |
| **Sealed suite, held-out** | 91 | - | 75 / 77 (97.4 %) | **75 / 75 (100.0 %)** |

| Fault class | Tuning: killed | proven equivalent | real | undecided | Held-out: killed | proven equivalent | real | undecided |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Operator | 42 / 43 | 1 | 0 | 0 | 28 / 30 | 2 | 0 | 0 |
| Temporal | 12 / 12 | 0 | 0 | 0 | 7 / 7 | 0 | 0 | 0 |
| CWE-1262, lock bypass | 15 / 15 | 0 | 0 | 0 | 10 / 10 | 0 | 0 | 0 |
| CWE-1280, access guard | 26 / 26 | 0 | 0 | 0 | 17 / 17 | 0 | 0 | 0 |
| CWE-1271, reset | 19 / 21 | 2 | 0 | 0 | 13 / 13 | 0 | 0 | 0 |
| **All** | 114 / 117 | 3 | 0 | 0 | 75 / 77 | 2 | 0 | 0 |

The same suite, unchanged, then ran on three designs with one planted bug each:

| Defective design | What is wrong | Found | First failing assertion | Cycle | Failing assertions |
| --- | --- | --- | --- | ---: | ---: |
| `bug_01_late_alert` | The fatal alert comes one cycle late | yes | `a_fatal_parity` | 2 | 30 |
| `bug_02_lock_bypass` | A locked register can still be written | yes | `a_rd_thresh_hi` | 4 | 18 |
| `bug_03_silent_error_drop` | The error of a refused access is lost | yes | `a_err_locked_ctrl` | 3 | 11 |

This is a favourable case. The specification is short, complete and exact to the cycle, and the same
model wrote it and the RTL in another session.
[METHODOLOGY.md](benchmarks/cleanroom_secure_ctrl/METHODOLOGY.md) lists what the run does not show.
CI repeats the grade and the bug hunt on x64 Linux.

## Benchmark: a clean-room run on OpenTitan `rv_timer`

[`benchmarks/opentitan_rv_timer`](benchmarks/opentitan_rv_timer/REPORT.md): `claude-opus-5-6`
started with no assertion on unmodified OpenTitan RTL. It got the documents, the port list and the
packages with the types of the ports, and no other RTL. The model, the threshold and the hashes of
both sets of mutants were
[committed before round 1](https://github.com/lemma-silicon/lemma-gate/commit/356a3c728616c01032af584e510f42764faf2bbd).
**The gate verdict is PASS.**

| Step | Assertions proven | Rejected by lemma-gate | Kill rate, raw | Kill rate, effective |
| --- | ---: | --- | ---: | ---: |
| Round 0 | 0 | - | 0 / 133 (0.0 %) | 0 / 118 (0.0 %) |
| Round 1 | 58 | 22 not proven in time | 102 / 133 (76.7 %) | 102 / 118 (86.4 %) |
| Round 2 | 82 | 6 false | 105 / 133 (78.9 %) | 105 / 118 (89.0 %) |
| Round 3 | 88 | none | 118 / 133 (88.7 %) | 118 / 118 (100.0 %) |
| **Sealed suite, held-out** | 88 | - | 78 / 88 (88.6 %) | **78 / 80 (97.5 %)** |

Rounds are graded on the tuning mutants, the sealed suite once on the held-out mutants. The
threshold is 85 % on the effective rate. 1 held-out mutant shows a real gap in the suite, and 1
could not be compared with the design and counts as not killed. OpenTitan is public, so the model
may have seen its RTL in training: [METHODOLOGY.md](benchmarks/opentitan_rv_timer/METHODOLOGY.md)
says what the run shows and what it does not. CI repeats the grade on x64 Linux.

**The same suite, graded again with strict coverage: PASS**, with 140 / 142 (98.6 %) held-out and
139 / 144 (96.5 %) tuning. All 229 security and timing faults that can be graded were graded. Seven
faults are open, and five of them are security or timing faults that the first grade did not plant.
[This is not a second blind run](benchmarks/opentitan_rv_timer/strict/README.md).

## Earlier benchmark: OpenTitan `tlul_adapter_sram`

[`benchmarks/opentitan_tlul_adapter_sram`](benchmarks/opentitan_tlul_adapter_sram/REPORT.md)
holds one sealed `lemma-agent` run on unmodified OpenTitan RTL. **The gate verdict is PASS on the
effective rate. On the raw rate it would be FAIL**, as it was in v0.2.0, which judged the raw rate.
The rule was changed after that result was known.

| Mutants killed | Raw | Effective, without the proven equivalents |
| --- | ---: | ---: |
| Tuning | 70 / 109 (64.2 %) | 70 / 76 (92.1 %) |
| Held-out | 45 / 72 (62.5 %) | 45 / 49 (91.8 %) |

All 65 assertions are proven for unbounded time. 10 survivors are not equivalent, and 4 of them are
a real gap in the assertions. Only a part of the suite is blind, and
[METHODOLOGY.md](benchmarks/opentitan_tlul_adapter_sram/METHODOLOGY.md) says which.

v0.2.0 also listed two findings in the OpenTitan RTL. That claim is withdrawn: both need something
that OpenTitan does not do. CI repeats the grade on x64 Linux.

## Agent interface

`lemma_gate.agent_api.AgentSession` is a JSON interface for a program that writes assertions. `SCHEMAS` holds the JSON Schema of every request and response.

```python
session = AgentSession("lemma.yaml", out="agent-out")
session.handle({"method": "propose_sva", "params": {"sva": text}})
session.handle({"method": "evaluate_tuning", "params": {}})
session.handle({"method": "counterexample_feedback", "params": {}})  # repeat from the top
session.handle({"method": "seal_held_out_grade", "params": {}})  # once, then closed
```

The agent never grades itself. A proposal can add assertions and covers. It cannot add assumptions, drive the design or read files. A surviving tuning mutant is shown as a trace of the ports, never as a line of the RTL. Before the final grade the agent sees only the hash of the held-out set. Run the agent without access to the output directory or to the environment of this process.

## Limits

- Two-state values only (`semantic_model: two_state_formal_only`). Every signal is 0 or 1. X and Z are out of scope: `$isunknown` and Z literals in an assertion are refused, and an X stands for an arbitrary 0 or 1. X-propagation needs a four-state simulator or a tool of its own.
- The effort budget is finite. A fault that uses it up has no class, and the reports say so.
- A kill rate says nothing about faults that these mutants do not contain.
- The search for assertions that copy the RTL finds what is written like the RTL. A copy in another form still kills mutants in both sets. `port_only_sva` rules out internal signals, not a copy of the logic between the ports.
- Without `multiclock: true`, a block has one clock and asynchronous resets are modelled as synchronous. With it, every clock may tick at any time and resets act at once, but metastability is not modelled, and nothing checks the structure of a clock crossing. That stays the work of a CDC tool.
- The audit of the passing assertions looks at one clause or one assumption at a time. It does not see two clauses that are only needed when the other is gone.
- The portability check reads the source against IEEE 1800. It has not been validated by running JasperGold, VC Formal or Questa Formal.
- The attestation is a hash, not a signature. To show who made it, sign the file, for example with `cosign` or GitHub artifact attestations.

## Development

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) shows how the parts fit together, and [docs/PLUGIN_GUIDE.md](docs/PLUGIN_GUIDE.md) how to add a fault rule, an engine or an export. Three issue templates are for a first contribution.

```sh
pip install -e '.[dev]'
pytest -n 4                 # tests that need the EDA tools are skipped if these are missing
```

## Lemma Silicon

- [Evidence](https://lemmasilicon.dev/evidence.html): public verification records and their limits
- [Services](https://lemmasilicon.dev/engagements.html): mutation diagnostics, formal and CI hardening

MIT license. See [LICENSE](LICENSE).
