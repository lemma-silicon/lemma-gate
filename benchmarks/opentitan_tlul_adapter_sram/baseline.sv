// SPDX-License-Identifier: MIT
//
// The minimal baseline: the generic TL-UL response rules that a first review asks for.

module tlul_baseline_sva
  import tlul_pkg::*;
(
    input logic    clk_i,
    input logic    rst_ni,
    input tl_h2d_t tl_i,
    input tl_d2h_t tl_o
);

  a_base_reset: assert property (@(posedge clk_i) !rst_ni |-> !tl_o.d_valid);

  a_base_d_valid_hold: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !tl_i.d_ready |=> tl_o.d_valid);

  a_base_d_stable: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !tl_i.d_ready |=>
      $stable(tl_o.d_opcode) && $stable(tl_o.d_source) && $stable(tl_o.d_size));

  a_base_d_param: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> tl_o.d_param == 3'd0);

  a_base_d_opcode: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> tl_o.d_opcode == AccessAck || tl_o.d_opcode == AccessAckData);

  c_base_backpressure: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !tl_i.d_ready);

endmodule

bind tlul_adapter_sram tlul_baseline_sva u_tlul_baseline_sva (
    .clk_i (clk_i),
    .rst_ni(rst_ni),
    .tl_i  (tl_i),
    .tl_o  (tl_o)
);
