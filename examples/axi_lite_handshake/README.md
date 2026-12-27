# AXI4-Lite register block

Four 32-bit registers behind an AXI4-Lite subordinate port, with a portable `bind` checker.

```sh
lemma-gate check --config lemma.yaml
```

- `rtl/axil_regs.sv`: the design. AW and W arrive in either order, and no output depends combinationally on an input. `AWPROT` and `ARPROT` are left out.
- `sva/axil_regs_sva.sv`: 17 assertions and 5 covers. The checker sees only the ports and keeps its own model of the registers. It has no assumptions.

With the seed in `lemma.yaml`, the gate kills 33 of 36 tuning mutants (raw 91.7 %, certified 97.1 %) and 21 of 23 held-out mutants (raw 91.3 %, certified 100 %).

## The five survivors

The gate proves that four of them are equal to the design, with no assumption, so no assertion can kill them. The fifth, at line 112, can be seen at the ports and is a `CERTIFIED_GAP`: no assertion of this suite notices it at any depth. It is harmless, because the outputs differ only while `RVALID` is low. `output_qualifiers` in `lemma.yaml` can say so.

| Location | Mutant | Why nothing changes |
| --- | --- | --- |
| `axil_regs.sv:67`, `:68` | `s_awready`, `s_wready` dropped from the guard that sets the held flag | If the port is not ready, the flag is already set. In the cycle that clears it, the clear comes later in the block and wins. |
| `axil_regs.sv:81`, `:82` | `s_awvalid`, `s_wvalid` dropped from the payload capture | The register loads values that nobody reads, and loads the right one at the handshake. |
| `axil_regs.sv:112` | `s_arvalid` dropped from the read-data capture | `RDATA` and `RRESP` change only while `RVALID` is low, when they have no meaning. |

This is why the tuning threshold is not 1.0.
