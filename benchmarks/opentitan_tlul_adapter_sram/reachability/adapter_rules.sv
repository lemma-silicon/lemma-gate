// When does tlul_adapter_sram accept a partial write without a grant of the memory?
//
// Verification only, with the parameters of sram_ctrl.sv. The rule looks at the ports.
// check.py proves p_partial_write_has_grant with the assumption m_not_replaced, and
// shows with a counterexample that the rule needs it.
module adapter_rules
  import tlul_pkg::*;
(
    input logic    clk_i,
    input logic    rst_ni,
    input tl_h2d_t tl_i,
    input tl_d2h_t tl_o,
    input logic    gnt_i,
    input logic    error_det  // the request is wrong: protocol, integrity, address or fetch
);
  tl_h2d_t last_q;
  logic    refused_q, same;
  always_ff @(posedge clk_i) last_q <= tl_i;
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) refused_q <= 1'b0;
    else refused_q <= tl_i.a_valid && !tl_o.a_ready;
  end
  assign same = last_q.a_opcode == tl_i.a_opcode && last_q.a_param == tl_i.a_param
      && last_q.a_size == tl_i.a_size && last_q.a_source == tl_i.a_source
      && last_q.a_address == tl_i.a_address && last_q.a_mask == tl_i.a_mask
      && last_q.a_data == tl_i.a_data && last_q.a_user == tl_i.a_user;

  // THE CONSTRAINT. A request that was refused is held or withdrawn. It is not replaced
  // by another request in the next cycle.
  m_not_replaced: assume property (@(posedge clk_i) refused_q && tl_i.a_valid |-> same);

  p_partial_write_has_grant: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_i.a_valid && tl_o.a_ready && tl_i.a_opcode != Get && tl_i.a_mask != '1 && !error_det
      |-> gnt_i);
  c_partial_write: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_i.a_valid && tl_o.a_ready && tl_i.a_opcode == PutPartialData && !error_det && gnt_i);
endmodule

bind tlul_adapter_sram adapter_rules u_adapter_rules (.*);
