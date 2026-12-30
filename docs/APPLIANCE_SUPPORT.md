# The offline appliance: what is pinned, how to check it, who maintains it

The appliance is one container image. It holds lemma-gate and every tool that it calls, at one
tested release. It runs inside your network, on Linux x64 or arm64, without an account, a license
server or a connection to anything.

## What is pinned

[`APPLIANCE_MANIFEST.json`](../appliance/APPLIANCE_MANIFEST.json) is the list for this release.

| Part | Pinned by |
| --- | --- |
| Verilator, Yosys with yosys-slang and ABC, SymbiYosys, Bitwuzla, Z3, slang, rIC3 | the SHA-256 of the OSS CAD Suite archive for each platform, and the SHA-256 of each binary |
| Ubuntu 24.04 | the digest of the base image |
| lemma-gate | the release tag |
| Python 3.12 and the other Ubuntu packages | the minor version, and the SHA-256 of the packed image. The Dockerfile takes the current patch release of Ubuntu, so two builds on two days can differ there. The image that you were given does not change |

## How to install and check it

On a machine with a network, in a checkout of the release:

```sh
templates/ci/run_airgapped.sh pack lemma-gate.tar.gz
```

Carry the archive, its `.sha256` and the folder `appliance/` over. Then, on the machine without a
network:

```sh
appliance/verify_appliance.sh lemma-gate.tar.gz
```

It loads the image and starts it with `--network none`, a read-only file system, no capabilities
and your own user. Inside, it checks that no network is there, compares each tool version and each
tool binary with the manifest, and grades the reference example. The digest of that grade covers
the outcome for every property and every mutant. It must be the one in the manifest. Exit code 0
means that all of it holds. The same check runs in the CI of lemma-gate for each commit.

The archive of OSS CAD Suite 2026-12-09 for arm64 Linux has a Verilator that is one commit newer than
the one for x64. The manifest names both, under `differs_on`, with a digest for each. The results for
every property and every mutant are the same. The manifest of 0.8.0 names only the version for x64, so
its check fails on an arm64 image.

### The whole offline life, tested

```sh
appliance/test_offline_lifecycle.sh lemma-gate.tar.gz lifecycle/
```

This goes further than the check above. In a container without a network it

1. installs from the archive and grades the reference project, which gives the time to the first report,
2. opens every page and looks for anything that would load from outside: no font, no script, no
   image, no address. If Chrome is on the host, it opens the pages too, behind a proxy that does
   not exist,
3. lets the previous release grade the project, reads its record with this one, and checks that
   both give the same result for every property and every fault if this one uses the method of the
   previous release, `--method bounded` (upgrade),
4. lets the previous release read a new record of its own method and grade the project again
   (rollback). It also shows two known limits of a release before 1.0. It refuses a config with
   `mutation.method`. And it does not know the fault classes of the method `certified`: it refuses
   to draw such a record if `witnesses.json` is beside it, and if not, it draws a page that leaves
   out the open faults. Read a certified record with 1.0 or later.

It writes a dated `OFFLINE_VALIDATION_RECORD.md` with each check and what was seen. The latest
record is [here](../appliance/OFFLINE_VALIDATION_RECORD.md). The CI of lemma-gate runs the
same test on x64 for each commit and keeps its record with the run.

`verify_appliance.sh --local` checks the tools of a machine without a container. On macOS it runs
in a sandbox that refuses every connection.

### Who made the archive

Since 1.1.1 the CI of lemma-gate signs the archive for x64 and the manifest, with the identity of its
workflow and the commit. It signs exactly the file that passed the offline lifecycle in the same job.
On the machine with a network, before you carry them over:

```sh
gh release download v1.1.1 --repo lemma-silicon/lemma-gate --pattern 'lemma-gate-1.1.1-linux-x64.tar.gz*' \
  --pattern APPLIANCE_MANIFEST.json
gh attestation verify lemma-gate-1.1.1-linux-x64.tar.gz --repo lemma-silicon/lemma-gate
gh attestation verify APPLIANCE_MANIFEST.json --repo lemma-silicon/lemma-gate
```

Exit code 0 means that this workflow made the file. For a check on the machine without a network, get
the bundle with `gh attestation download` and the keys with `gh attestation trusted-root`, and give
both to `gh attestation verify` with `--bundle` and `--custom-trusted-root`.

An archive that you pack yourself with `run_airgapped.sh pack` has no signature of ours, and neither
has an image for arm64. Compare its SHA-256 with one that you got another way.

## What is in the image, and under which licence

lemma-gate itself is MIT. The image also holds tools and Ubuntu packages of other authors, each
under its own licence. Two files list them:

- [`sbom.cdx.json`](../appliance/sbom.cdx.json), a CycloneDX 1.6 bill of materials that a scanner
  can read,
- [`THIRD_PARTY_LICENSES.md`](../appliance/THIRD_PARTY_LICENSES.md), for a person, with what
  lemma-gate calls first and the rest of the image after it.

`appliance/sbom.py` reads both from the image itself: the package database of Ubuntu, the metadata
of Python and the files of OSS CAD Suite. A licence that the image does not name is listed as not
named, and is not guessed. The list is no legal advice.

## What the CAD team has to do

Load an image and run the check. There is nothing to compile, and no tool version to choose. The
appliance does not touch the tools that are installed on the machine.

An upgrade is a second image beside the first one. Set `LEMMA_GATE_IMAGE` to choose between them,
and keep the old one for as long as its attestations matter.

## What Lemma Silicon maintains

With the paid support of the appliance, Lemma Silicon does this work:

1. **Toolchain updates.** We follow the releases of OSS CAD Suite. A new one goes into the
   appliance only if every test passes and the published benchmarks give the same verdict for
   every mutant. If a verdict changes, the release notes name the mutant and the reason.
2. **Repeatable results.** An attestation names every tool release. Each appliance release says
   whether it gives the same results as the one before, or what is different.
3. **Fixes.** If the appliance fails on your RTL, a small example that shows it is enough. It does
   not have to be your design. The fix comes as a new image with a new manifest.
4. **Your front end.** We help to write the config for a new block, and we say so if the
   open-source front end cannot read a construct.

The free version is the same software. It has no support agreement: questions and defects go to
the public issue tracker.

## Limits

- The appliance does not replace your simulator or your formal tool. It grades assertions with
  open-source engines. The [commercial bridge](COMMERCIAL_BRIDGE.md) writes a kit for Questa, VCS
  and Jasper. No commercial tool was run by us.
- SVA that the [open-source engines can check](MULTI_CYCLE_SVA.md). Designs can have several clocks,
  and metastability is not modelled.
- The CI builds and tests the image on x64 and, since 1.1.0, on arm64 Linux runners of GitHub. On
  arm64 it runs the tests with the engines and the offline lifecycle. The SBOM, the licence list, the
  signed records and the validation record in this folder are those of the x64 image. The same tool
  releases are tested on macOS without a container.
- No text here is a promise about response times. Those stand in the order.

## Assertions from a language model, without a cloud

Grading needs no model. If you also want one to write assertions, `lemma-agent` can use an
open-weight model on a machine of your own. vLLM and Ollama both have the interface that it needs:

```sh
lemma-agent run --config lemma.yaml --spec spec.md --out sealed \
  --provider openai_compat --base-url http://localhost:11434/v1 --model qwen2.5-coder:32b
```

The prompt holds the specification, the port list, and traces of the ports. It never holds the body
of the RTL. This provider sends it to the named server only:

- Each address of the host must be a loopback or a private one. A public one is refused.
- Proxy settings are ignored, and a redirect is an error.
- No key is sent but `LEMMA_AGENT_API_KEY`. A key for a cloud provider stays where it is.

[`tests/test_local_model.py`](../tests/test_local_model.py) runs the whole loop against a server on
the same machine and records every connection: there is none to another address. We have not measured
how well a given open-weight model writes assertions. The gate judges them in the same way.
