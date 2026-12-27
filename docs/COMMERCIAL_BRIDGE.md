# From lemma-gate to the tools that your team already uses

```sh
lemma-gate export --attestation lemma-out/attestation.json \
  --format sarif,junit,ucis,commercial-kit --out-dir dist/
```

This reads a finished attestation and writes it in other formats. It runs no proof and changes no verdict. It refuses an attestation whose content does not match its digest.

| File | For | Checked by us | Not checked |
| --- | --- | --- | --- |
| `lemma-gate.sarif` | GitHub code scanning, GitLab, Jenkins Warnings plugin | valid for the SARIF 2.1.0 schema | how each server shows it |
| `junit.xml` | Jenkins, GitLab, Jira Xray, Polarion | valid for the schema of the Jenkins xUnit plugin | import into Xray and Polarion |
| `ucis_bridge.xml` | tools and scripts that read UCIS | valid for the UCIS 1.0 XML schema; read back with PyUCIS 0.2.3, with the same rates | any commercial tool |
| `ucis_bridge.json` | your own scripts | the same content as the XML | |
| `commercial_kit/` | Synopsys VCS, Cadence Xcelium, Siemens Questa Formal, Cadence JasperGold | the RTL with the generated SVA is accepted by slang (`--std 1800-2017`) and by Verilator | **every commercial tool: we have not run them** |
| `lvef_predicate.json` | an in-toto statement, for example with `actions/attest`. Only with `--format in-toto` | signed and verified in the CI of lemma-gate | other signers |

## SARIF: findings at a line

| Rule | Level | Meaning |
| --- | --- | --- |
| `LG-UNSOUND`, `LG-VACUOUS`, `LG-LINT`, `LG-PORTABILITY`, `LG-PORT-ONLY`, `LG-GATE` | error | a criterion that is not met |
| `LG-INCOMPLETE`, `LG-INCONCLUSIVE`, `LG-UNSUPPORTED` | none | a check without a result. This is no finding about the RTL |
| `LG-GAP-TEMPORAL`, `LG-GAP-CWE-1262-LOCK-BYPASS`, `LG-GAP-CWE-1280-ACCESS-GUARD`, `LG-GAP-CWE-1271-RESET-LEAK` | warning | a surviving mutant of this class |
| `LG-GAP-OPERATOR`, and one for each class of RTL bugs, such as `LG-GAP-PART-SELECT` | note | a surviving mutant of this class |

A `LG-GAP` finding is **not a defect of the RTL**. lemma-gate put a fault there on purpose, and no assertion noticed. The text of each finding says so, because a security dashboard shows it next to real defects. A mutant that could not be decided has the kind `review`, and one whose check did not end has the kind `open`. [CI_FORMATS.md](CI_FORMATS.md) has the whole mapping.

GitLab reads `artifacts:reports:sarif` from version 19.2, in the tier Ultimate, and only from a job that succeeds. That is why our template has two jobs. The JUnit report works in every tier.

## JUnit: one test for each assertion

There is one suite for each stage, `static`, `assertions`, `non_vacuity` and `mutation`, and one for the run as a whole, `assessment`. A `<failure>` is a check that ended with a result that is not good enough. An `<error>` is a check without a result, for example after a timeout. [CI_FORMATS.md](CI_FORMATS.md) says which is which. Survivors are in the output of their fault class and are no failures of their own, because the policy has a threshold for that.

## UCIS: mutants beside your coverage

UCIS is the Accellera standard for coverage data. Verdi, IMC and Visualizer keep coverage in databases of their own (VDB, the IMC database, UCDB). We do not write these formats, and **we make no claim that a version of these tools imports our file**. Ask your vendor whether your version imports UCIS 1.0 XML, or use the JSON in a script.

The hierarchy:

| UCIS | lemma-gate |
| --- | --- |
| `instanceCoverages` | the top module |
| `assertion` with `passBin`, `failBin`, `coverBin` | an assertion: proven, violated, and whether its left side was reached |
| `assertion` of the kind `cover` | a cover |
| `cgInstance` `mutation_tuning`, `mutation_held_out` | the two sets of mutants |
| `coverpoint` | a fault class |
| `coverpointBin` | one mutant. The bin is hit if an assertion killed it |
| `coverpointBin` with `type="ignore"` | a mutant that is proven equivalent to the design |

So the coverage of `mutation_held_out` is the certified kill rate. In a record of the method `bounded`, which every release before 1.0 used, it is the effective one. Keep it apart from functional coverage: a covergroup says that a situation occurred, and a mutation bin says that a checker would notice a fault. One number for both has no meaning.

UCIS asks for a time, and an attestation has none, so that the same inputs give the same bytes. The file holds `SOURCE_DATE_EPOCH`, or 1970-01-01 without it.

## The validation kit

`commercial_kit/` lets you check the generated SVA on your own machine, with your own licence. Its status is **ready for client-hosted verification; statically dual-parser verified**. That label is written only if both front ends accept the files at the time of the export. Otherwise the kit says so, and the command ends with exit code 1.

| File | What it does |
| --- | --- |
| `vcs_check.sh`, `xcelium_check.sh` | compile and elaborate the RTL with the SVA |
| `questa_formal.do`, `jasper_check.tcl` | read both, and start the proofs |
| `bind_sva.sv` | the SVA of the run, with the hash that is in the attestation |
| `README_VERIFY_60S.md` | how to run it |
| `MANIFEST.json` | the hash of each file, and what each front end said |

Each script writes a receipt with the name of the tool and the hashes. The two shell scripts add the version of the tool and whether it accepted the files. The two Tcl scripts only say that they ran to the end: read the verdict of each property in the report of the tool. The name "60S" is what we aim for with the compile step of a small block. We have no measurement, because we have no such tool.

Two front ends that accept a file are a good sign and no proof. Tools differ in what they support beyond the standard, and in the options of each version. If one of them rejects the kit, send us its receipt and its message, without your RTL.

## CI templates

| Template | How it was tested |
| --- | --- |
| [`.gitlab-ci.lemma-gate.yml`](../templates/ci/.gitlab-ci.lemma-gate.yml) | valid for the CI schema of GitLab; its scripts run in our tests. Not run on a GitLab server |
| [`Jenkinsfile.lemma-gate`](../templates/ci/Jenkinsfile.lemma-gate) | accepted by the declarative linter of a Jenkins server in our CI; its scripts run in our tests. The pipeline as a whole was not run |
| [`run_airgapped.sh`](../templates/ci/run_airgapped.sh) | run in our CI with Docker, with no network, a read-only file system and no capabilities |
