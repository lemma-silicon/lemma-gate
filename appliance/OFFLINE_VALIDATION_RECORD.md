# Offline validation record

**PASS**, lemma-gate 1.1.1, 2026-12-30

27 checks hold, 0 fail, 0 not made. `appliance/test_offline_lifecycle.sh` made this file. It is a record of one run on one host, and no promise for another one. Run the script on your own host for that.

| | |
| --- | --- |
| Date | 2026-12-30 |
| Host | Linux x86_64 |
| Where | container of lemma-gate:airgapped, sha256:044d6ba2a007, --network none --read-only --cap-drop ALL --pull never |
| Archive SHA-256 | `729b3b2a72b0994200c66d7e69046f647ca958112ea812d6455be0887bc931c5` |
| Run | https://github.com/lemma-silicon/lemma-gate/actions/runs/52742884983 |

## Install

| Result | Check | Seen |
| --- | --- | --- |
| holds | no network | interfaces beside loopback: none |
| holds | tool versions are those of the manifest | 8 tools |
| holds | tool binaries have the SHA-256 of the manifest | 10 binaries |
| holds | the pinned components are those of sbom.cdx.json | 511 components, 1 of the unpinned ones have another version |

## First report

| Result | Check | Seen |
| --- | --- | --- |
| holds | the reference project is graded, and --mode enforce gives 1 | exit code 1, mode enforce: exit code 1 |
| holds | time from the config to both reports | 71 s with 2 workers |
| holds | the result has the digest of the manifest | b3d25b80e0e7c2e001979503ae737053b398ff9fb1b6aaa22cf59ffb5fea9891 |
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
| holds | the previous release grades the reference project | exit code 0, disposition        Conditional (0 blocking, 1 advisory): Every criterion of the policy is met. The open points need a person who accepts or  |
| holds | it is another release | 1.1.0, then 1.1.1 |
| holds | this release reads its record: report | exit code 0, /out/previous/report.html |
| holds | this release reads its record: report --executive | exit code 0, /out/previous/executive.html |
| holds | this release reads its record: export | exit code 0, commercial kit: ready for client-hosted verification; statically dual-parser verified |
| holds | compare accepts the record of the previous release as a baseline | CONDITIONALLY_COMPARABLE |
| holds | both releases give every property and fault the same result | c345d2f1bfb2ccf1ebaae6955c34ef5c6e3d348ca2103465211a5f8aec7c7282 |

## Rollback

| Result | Check | Seen |
| --- | --- | --- |
| holds | it grades the project again with its own digest from before | c345d2f1bfb2ccf1ebaae6955c34ef5c6e3d348ca2103465211a5f8aec7c7282 |
| holds | the previous release reads a new record: report | exit code 0, /out/rollback/report.html |
| holds | the previous release reads a new record: report --executive | exit code 0, /out/rollback/executive.html |
| holds | the previous release reads a new record: export | exit code 0, commercial kit: ready for client-hosted verification; statically dual-parser verified |

## Browser

| Result | Check | Seen |
| --- | --- | --- |
| holds | report.html opens in Chrome from the disk | rendered, drawings: 1, and its own script ran |
| holds | executive.html opens in Chrome from the disk | rendered, drawings: 1 |
| holds | portfolio_report.html opens in Chrome from the disk | rendered, drawings: 0 |

## What this does not show

- The reference project is small. The time to its first report says nothing about your module.
- The test does not check who made the archive. The archive of a release is signed: `gh attestation verify ARCHIVE --repo lemma-silicon/lemma-gate`, on a host with a network. For any other one, compare the SHA-256 with one that you got another way.

## Tools

| Tool | Version |
| --- | --- |
| lemma-gate | 1.1.1 |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) |
| yosys | Yosys 0.71+220 (git sha1 0717fcbab) |
| sby | SBY v0.71-7-gb21f778 |
| bitwuzla | 0.9.1 |
| z3 | Z3 version 4.15.5 - 64 bit |
| slang | slang version 12.1.0+42710c788 |
| rIC3 | rIC3 1.5.2 |
