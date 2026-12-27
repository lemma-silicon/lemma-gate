Records for the unit tests, written by lemma-gate and not by hand.

- `lvef_2_0/axil_regs.json`: the grade of `examples/axi_lite_handshake` with the method `certified`.
  To write it again: `lemma-gate check --config examples/axi_lite_handshake/lemma.yaml --out OUT`,
  then copy `OUT/attestation.json`. The folder of the example was a copy outside of git.
