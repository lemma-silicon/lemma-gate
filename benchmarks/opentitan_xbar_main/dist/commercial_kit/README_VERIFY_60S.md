# Check the SVA for `xbar_main` in your own tools

**Status: ready for client-hosted verification; statically dual-parser verified.**

Lemma Silicon has not run VCS, Xcelium, Questa Formal or JasperGold on these files. This kit lets
you do it on your own machine, with your own licence. Nothing leaves your network.

What was checked before you got it: two independent open-source front ends read the RTL together
with `bind_sva.sv`, exactly as it is here.

| Front end | Version | Result |
| --- | --- | --- |
| slang | slang version 12.1.0+42710c788 | PASS |
| verilator | Verilator 5.055 devel rev v5.054-582-g3b026d650 (mod) | PASS |

## Run it

```sh
export LEMMA_RTL_ROOT=/path/to/rtl      # if the RTL is not in ../..
./vcs_check.sh                          # Synopsys VCS: compile and elaborate
./xcelium_check.sh                      # Cadence Xcelium: compile and elaborate
qverify -c -do "do questa_formal.do; exit"   # Siemens Questa Formal: prove
jg -batch jasper_check.tcl              # Cadence JasperGold: prove
```

The two shell scripts only compile and elaborate. For a block this small that is meant to take
about a minute. We could not measure it. The formal tools also start their proofs, which take
as long as they take.

## Read the receipt

Each script writes `lemma_receipt_<tool>.json` with the version of the tool, the result, the
SHA-256 of `bind_sva.sv` and that of the attestation. The two hashes tie it to one run:

- `bind_sva.sv`: `9b3774a98e064f1d9400f47e3a5b322ae5ce37530f4333a8b855fe3c148d20d7`
- attestation: `cf0050fd0657078612b909b29a89517f90a0c6d1f7419a7869897030c89b5292`

If a tool rejects something, send us the receipt and the message, without your RTL. That is a
portability bug in lemma-gate.

## What a PASS means

- **VCS, Xcelium:** the checker compiles and binds to your RTL. No property was proven.
- **Questa Formal, JasperGold:** the script ran to its end. The status of each property is in the
  report of the tool.
- lemma-gate assumes that the reset is active in the first cycle. The formal scripts set up
  the same reset with the commands of the tool.
