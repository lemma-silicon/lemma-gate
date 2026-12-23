# AXI4-Lite register block

Four 32-bit registers behind an AXI4-Lite subordinate port, with a portable `bind` checker.

```sh
lemma-gate check --config lemma.yaml
```

- `rtl/axil_regs.sv`: the design. AW and W arrive in either order, and no output depends combinationally on an input. `AWPROT` and `ARPROT` are left out.
- `sva/axil_regs_sva.sv`: 17 assertions and 5 covers. The checker sees only the ports and keeps its own model of the registers. It has no assumptions.

With the seed in `lemma.yaml`, the gate kills 31 of 36 tuning mutants and 23 of 23 held-out mutants.

## The five survivors

All five are in the tuning set, and all five are equivalent to the design, so no assertion can kill them. This was shown with a separate proof that is not part of the gate: ABC PDR on a miter of the design and each mutant, comparing every output, and the payload outputs while they are valid.

| Location | Mutant | Why nothing changes |
| --- | --- | --- |
| `axil_regs.sv:67`, `:68` | `s_awready`, `s_wready` dropped from the guard that sets the held flag | If the port is not ready, the flag is already set. In the cycle that clears it, the clear comes later in the block and wins. |
| `axil_regs.sv:81`, `:82` | `s_awvalid`, `s_wvalid` dropped from the payload capture | The register loads values that nobody reads, and loads the right one at the handshake. |
| `axil_regs.sv:112` | `s_arvalid` dropped from the read-data capture | `RDATA` and `RRESP` change only while `RVALID` is low, when they have no meaning. |

This is why the thresholds are 0.85 and not 1.0.
