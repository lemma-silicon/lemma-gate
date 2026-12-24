// SPDX-License-Identifier: MIT
//
// The integrity alert of a partial write must be raised, and a change of the enable must
// wait until the bus is idle. The sealed suite does not state this.
//
// NOT BLIND, AND NOT PART OF ANY SCORE. Written after the last round of lemma-agent, by
// Claude Opus 5.6, which had read the RTL and the surviving mutants. It uses only ports, and the rule is in the specification:
//   sram_ctrl/doc/theory_of_operation.md: "If the check is enabled and the read data has an
//   integrity error, STATUS.RMW_INTG_ERROR is set", and "Changes to RMW_INTG_CHECK only
//   take effect once no transaction is in flight."
//
// The rule is stated for a partial write that is accepted while nothing else is open.
module rmw_alert
  import tlul_pkg::*;
  import prim_mubi_pkg::*;
(
    input logic        clk_i,
    input logic        rst_ni,
    input tl_h2d_t     tl_i,
    input tl_d2h_t     tl_o,
    input logic        req_o,
    input logic        gnt_i,
    input logic        we_o,
    input logic [38:0] rdata_i,
    input logic        rvalid_i,
    input logic [1:0]  rerror_i,
    input mubi4_t      rmw_intg_chk_en_i,
    input logic        rmw_intg_error_o
);
  logic a_ack, d_ack, idle, rmw_read, bad_word;
  assign a_ack = tl_i.a_valid && tl_o.a_ready;
  assign d_ack = tl_o.d_valid && tl_i.d_ready;

  logic [1:0] open;       // accepted requests without a response
  logic       enabled;    // the enable that the bus took over when it was idle last
  logic       reading;    // the memory owes the old word of a partial write, and nothing else
  assign idle     = open == 2'd0 && !tl_i.a_valid && !tl_o.d_valid;
  assign rmw_read = a_ack && tl_i.a_opcode != Get && req_o && gnt_i && !we_o;
  assign bad_word = rdata_i[38:32] != get_data_intg(rdata_i[31:0]);

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      open    <= 2'd0;
      enabled <= 1'b0;
      reading <= 1'b0;
    end else begin
      open <= open + 2'(a_ack) - 2'(d_ack);
      // Without a request or a response in this cycle, the change may take effect or not.
      if (idle) enabled <= rmw_intg_chk_en_i == MuBi4True;
      else if (!tl_o.d_valid && !rmw_read && rmw_intg_chk_en_i != MuBi4True) enabled <= 1'b0;
      if (rmw_read && open == 2'd0) reading <= 1'b1;
      else if (rvalid_i) reading <= 1'b0;
    end
  end

  a_rmw_alert_raised: assert property (@(posedge clk_i) disable iff (!rst_ni)
      reading && rvalid_i && !rerror_i[1] && bad_word && enabled |=> rmw_intg_error_o);

  // The enable was withdrawn in the cycle of the request. That must not hide the error.
  c_enable_withdrawn: cover property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_read && open == 2'd0 && enabled && rmw_intg_chk_en_i == MuBi4False);
endmodule

bind tlul_adapter_sram rmw_alert u_rmw_alert (.*);
