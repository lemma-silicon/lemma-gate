# Offline validation record

**PASS**, lemma-gate 0.9.0, 2026-12-26

26 checks hold, 0 fail, 1 not made. `appliance/test_offline_lifecycle.sh` made this file. It is a record of one run on one host, and no promise for another one. Run the script on your own host for that.

| | |
| --- | --- |
| Date | 2026-12-26 |
| Host | Darwin arm64 |
| Where | container of lemma-gate:airgapped, sha256:89a562b577ad, --network none --read-only --cap-drop ALL --pull never |
| Archive SHA-256 | `b15b584da91d6a0ebc6e18481081112fa070f191d1e75e1d186458c2f8aaedec` |

## Install

| Result | Check | Seen |
| --- | --- | --- |
| holds | no network | interfaces beside loopback: none |
| holds | tool versions are those of the manifest | 6 tools |
| holds | tool binaries have the SHA-256 of the manifest | 8 binaries |
| not made | the SBOM | not compared: the SBOM is that of the image for linux-x64, and this is another place |

## First report

| Result | Check | Seen |
| --- | --- | --- |
| holds | the reference project is graded, --mode enforce | exit code 0, mode enforce: exit code 0 |
| holds | time from the config to both reports | 129 s with 2 workers |
| holds | the result has the digest of the manifest | 4dcc71d80086f12c52486a8824aa9c3f94ba20941ae93e83447b38dbfb8186e6 |
| holds | JUnit, SARIF, UCIS and the kit are written | 11 files |
| holds | the portfolio shows an assessed and a planned module | exit code 0, /out/portfolio_report.html |

## Offline viewing

| Result | Check | Seen |
| --- | --- | --- |
| holds | report.html loads nothing: no font, style, script or picture from outside | 32 kB, 0 links, all inside the folder |
| holds | executive.html loads nothing: no font, style, script or picture from outside | 14 kB, 0 links, all inside the folder |
| holds | portfolio_report.html loads nothing: no font, style, script or picture from outside | 13 kB, 4 links, all inside the folder |
| holds | waveforms are drawn in the pages | 2 drawings |

## Upgrade

| Result | Check | Seen |
| --- | --- | --- |
| holds | the previous release grades the reference project | exit code 0, cross-host sha256  59867b8d5966a50ae5bd314a3bc355f23921ddff77cd4ceba73921b35cfde8f5 |
| holds | it is another release | 0.8.0, then 0.9.0 |
| holds | this release reads its record: report | exit code 0, /out/previous/report.html |
| holds | this release reads its record: report --executive | exit code 0, /out/previous/executive.html |
| holds | this release reads its record: export | exit code 0, commercial kit: ready for client-hosted verification; statically dual-parser verified |
| holds | compare refuses to trend a record without LVEF fields | INSUFFICIENT_INFO |
| holds | both releases give the same result for every property and fault | digests for all hosts, without the new fields |

## Rollback

| Result | Check | Seen |
| --- | --- | --- |
| holds | the previous release reads the new record: report | exit code 0, /out/rollback/report.html |
| holds | the previous release reads the new record: export | exit code 0, commercial kit: ready for client-hosted verification; statically dual-parser verified |
| holds | it grades the project again with its own digest from before | 1dd0cba1dff93a534786d4959e87b858783cfdfc5bd679ea322c9f7a59e5b690 |
| holds | known limit: it refuses a config with the section policy, and says so | exit code 2, lemma-gate: error: with_policy.yaml: unknown setting(s): policy |

## Browser

| Result | Check | Seen |
| --- | --- | --- |
| holds | report.html opens in Chrome from the disk | rendered, drawings: 1, and its own script ran |
| holds | executive.html opens in Chrome from the disk | rendered, drawings: 1 |
| holds | portfolio_report.html opens in Chrome from the disk | rendered, drawings: 0 |

## What this does not show

- The reference project is small. The time to its first report says nothing about your module.
- Rollback works for records. A `lemma.yaml` with the section `policy` has to lose that section before 0.8.0 reads it.
- The archive is not signed. Compare its SHA-256 with one that you got another way.

## Tools

| Tool | Version |
| --- | --- |
| lemma-gate | 0.9.0 |
| verilator | Verilator 5.055 devel rev v5.054-583-g482cec57a (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab) |
| sby | SBY v0.71-7-gb21f778 |
| bitwuzla | 0.9.1 |
| z3 | Z3 version 4.15.5 - 64 bit |
