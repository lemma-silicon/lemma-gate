# Offline validation record

**PASS**, lemma-gate 1.0.0, 2026-12-27

28 checks hold, 0 fail, 0 not made. `appliance/test_offline_lifecycle.sh` made this file. It is a record of one run on one host, and no promise for another one. Run the script on your own host for that.

| | |
| --- | --- |
| Date | 2026-12-27 |
| Host | Linux x86_64 |
| Where | container of lemma-gate:airgapped, sha256:5686cd3e0fc7, --network none --read-only --cap-drop ALL --pull never |
| Archive SHA-256 | `c448ab8279b3c7f0709036c4b39e5da5bb271f492f9103f9ffb7516b7cf5796d` |
| Run | https://github.com/lemma-silicon/lemma-gate/actions/runs/52149465754 |

## Install

| Result | Check | Seen |
| --- | --- | --- |
| holds | no network | interfaces beside loopback: none |
| holds | tool versions are those of the manifest | 8 tools |
| holds | tool binaries have the SHA-256 of the manifest | 10 binaries |
| holds | the pinned components are those of sbom.cdx.json | 511 components, 0 of the unpinned ones have another version |

## First report

| Result | Check | Seen |
| --- | --- | --- |
| holds | the reference project is graded, and --mode enforce gives 1 | exit code 1, mode enforce: exit code 1 |
| holds | time from the config to both reports | 70 s with 2 workers |
| holds | the result has the digest of the manifest | 8b387519be62338e6e57211d5e4bebcd6a3e29f57ded136e12aa146fc5c0f87e |
| holds | JUnit, SARIF, UCIS and the kit are written | 11 files |
| holds | the portfolio shows an assessed and a planned module | exit code 0, /out/portfolio_report.html |

## Offline viewing

| Result | Check | Seen |
| --- | --- | --- |
| holds | report.html loads nothing: no font, style, script or picture from outside | 36 kB, 0 links, all inside the folder |
| holds | executive.html loads nothing: no font, style, script or picture from outside | 15 kB, 0 links, all inside the folder |
| holds | portfolio_report.html loads nothing: no font, style, script or picture from outside | 14 kB, 4 links, all inside the folder |
| holds | waveforms are drawn in the pages | 2 drawings |

## Upgrade

| Result | Check | Seen |
| --- | --- | --- |
| holds | the previous release grades the reference project | exit code 0, disposition        CRITERIA_MET: Every criterion of the policy is met, and no point is open. |
| holds | it is another release | 0.9.0, then 1.0.0 |
| holds | this release reads its record: report | exit code 0, /out/previous/report.html |
| holds | this release reads its record: report --executive | exit code 0, /out/previous/executive.html |
| holds | this release reads its record: export | exit code 0, commercial kit: ready for client-hosted verification; statically dual-parser verified |
| holds | compare asks for a new baseline, because the grading method is another | BASELINE_RESET_REQUIRED |
| holds | with the method of the previous release, both give the same result for every property and fault | all but the command of the run |

## Rollback

| Result | Check | Seen |
| --- | --- | --- |
| holds | the previous release reads a new record of its own method: report | exit code 0, /out/rollback/report.html |
| holds | the previous release reads a new record of its own method: export | exit code 0, commercial kit: ready for client-hosted verification; statically dual-parser verified |
| holds | known limit: it does not draw a record of the method certified | exit code 2, lemma-gate: error: witnesses.json shows e0319f84358b, which is not a survivor here |
| holds | it grades the project again with its own digest from before | c58fe8240d676ef6f97313d20100c44be933f6ed1acaebf05956da66c27b3abb |
| holds | known limit: it refuses a config with mutation.method, and says so | exit code 2, lemma-gate: error: 'mutation': unknown setting(s): method |

## Browser

| Result | Check | Seen |
| --- | --- | --- |
| holds | report.html opens in Chrome from the disk | rendered, drawings: 1, and its own script ran |
| holds | executive.html opens in Chrome from the disk | rendered, drawings: 1 |
| holds | portfolio_report.html opens in Chrome from the disk | rendered, drawings: 0 |

## What this does not show

- The reference project is small. The time to its first report says nothing about your module.
- Rollback works for records of the method `bounded`. 0.9.0 does not know the fault classes of `certified`. It refuses to draw such a record if `witnesses.json` is beside it. If not, it draws a page that leaves out the open faults. So read a certified record with 1.0 or later.
- A `lemma.yaml` with a setting that came with 1.0, such as `mutation.method`, has to lose it before 0.9.0 reads it.
- The archive is not signed. Compare its SHA-256 with one that you got another way.

## Tools

| Tool | Version |
| --- | --- |
| lemma-gate | 1.0.0 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab) |
| sby | SBY v0.71-7-gb21f778 |
| bitwuzla | 0.9.1 |
| z3 | Z3 version 4.15.5 - 64 bit |
| slang | slang version 12.1.0+42710c788 |
| rIC3 | rIC3 1.5.2 |
