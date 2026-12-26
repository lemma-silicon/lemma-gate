# Schemas that the exports are checked against

These files are not ours. They are unchanged copies, used by the tests only.

| File | From | Licence |
| --- | --- | --- |
| `sarif-2.1.0.json` | [SchemaStore](https://json.schemastore.org/sarif-2.1.0.json), the address that a SARIF file names in `$schema` | Apache-2.0 |
| `junit-10.xsd` | [jenkinsci/xunit-plugin](https://github.com/jenkinsci/xunit-plugin), commit `3326501e135a52d9cd1d6010accd228b86caffb6` | MIT |
| `ucis.xsd` | [fvutils/pyucis](https://github.com/fvutils/pyucis), commit `539460a5e2cf2aa519ec9da176993037b8d77b41` | Apache-2.0 |
| `gitlab-ci.json` | [gitlab-org/gitlab](https://gitlab.com/gitlab-org/gitlab/-/blob/master/app/assets/javascripts/editor/schema/ci.json), the schema of the pipeline editor, copied on 2026-12-24 | MIT |
| `bom-1.6.schema.json`, and `spdx.schema.json` and `jsf-0.82.schema.json` that it refers to | [CycloneDX/specification](https://github.com/CycloneDX/specification), branch `1.6`, folder `schema`, copied on 2026-12-26 | Apache-2.0 |

Accellera prints the XML schema of UCIS 1.0 in the standard and offers no file. `ucis.xsd` is the
transcription of the PyUCIS project. It is not an official file.

JUnit XML has no official schema. `junit-10.xsd` is the one that Jenkins uses.
