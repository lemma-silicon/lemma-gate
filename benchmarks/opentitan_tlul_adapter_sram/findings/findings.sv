// Two findings in tlul_adapter_sram, shown for the first request after reset. The f_*
// rules are expected to FAIL, the g_* rule is a control that holds.
module findings_sva
  import tlul_pkg::*;
(
    input logic        clk_i,
    input logic        rst_ni,
    input tl_h2d_t     tl_i,
    input tl_d2h_t     tl_o,
    input logic        req_o,
    input logic        gnt_i,
    input logic        we_o,
    input logic        rvalid_i,
    input logic [1:0]  rerror_i
);
  logic a_ack, accepted, answered, read_granted, read_failed;
  logic partial, no_grant;   // of the first accepted request
  assign a_ack = tl_i.a_valid && tl_o.a_ready;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      {accepted, answered, read_granted, read_failed, partial, no_grant} <= '0;
    end else begin
      if (a_ack && !accepted) begin
        accepted <= 1'b1;
        partial  <= tl_i.a_opcode != Get && tl_i.a_mask != '1;
        no_grant <= !gnt_i;
      end
      if (tl_o.d_valid && tl_i.d_ready) answered <= 1'b1;
      if (req_o && gnt_i && !we_o) read_granted <= 1'b1;
      if (rvalid_i && rerror_i[1]) read_failed <= 1'b1;
    end
  end

  // A. Scenario c of the header comment: a request accepted while the memory is not
  // ready gets the registered error.
  f_a_partial_write_without_grant: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !answered && no_grant && partial |-> tl_o.d_error);
  g_a_other_without_grant: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !answered && no_grant && !partial |-> tl_o.d_error);

  // A. A partial write reaches the memory only after a read of the old word. The write of
  // a read-modify-write is the one that is made while the adapter accepts no request.
  f_a_write_without_read: assert property (@(posedge clk_i) disable iff (!rst_ni)
      partial && !answered && req_o && gnt_i && we_o && !tl_o.a_ready |-> read_granted);

  // B. An uncorrectable error of the read inside a partial write is reported. The adapter
  // documentation does not state this rule. sram_ctrl.sv says that such errors "are passed
  // through to the requester", and the adapter does so for plain reads.
  f_b_partial_write_read_error: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !answered && partial && read_failed |-> tl_o.d_error);
endmodule

bind tlul_adapter_sram findings_sva u_findings (
    .clk_i(clk_i), .rst_ni(rst_ni), .tl_i(tl_i), .tl_o(tl_o), .req_o(req_o), .gnt_i(gnt_i),
    .we_o(we_o), .rvalid_i(rvalid_i), .rerror_i(rerror_i)
);
