// SPDX-License-Identifier: MIT
//
// Checker for cc_stream_throttle, at the ports only. The module lets a request through while fewer
// transfers are outstanding than credit_i allows.
//
// One assumption, which the text above the module states: responses belong to requests.

module cc_stream_throttle_sva (
    input logic       clk_i,
    input logic       rst_ni,
    input logic       clr_i,
    input logic       req_valid_i,
    input logic       req_valid_o,
    input logic       req_ready_i,
    input logic       req_ready_o,
    input logic       rsp_valid_i,
    input logic       rsp_ready_i,
    input logic [1:0] credit_i
);

  // ------------------------------------------------------------------ Outstanding transfers
  logic [2:0] open;
  logic       allowed;

  assign allowed = open < {1'b0, credit_i};

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) open <= '0;
    else if (clr_i) open <= '0;
    else open <= open + 3'(req_valid_o && req_ready_o) - 3'(rsp_valid_i && rsp_ready_i);
  end

  m_response_has_request: assume property (@(posedge clk_i) disable iff (!rst_ni)
      rsp_valid_i |-> open != '0);

  // ------------------------------------------------------------------------------- Checks
  a_valid_limit: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_valid_o |-> req_valid_i && allowed);

  a_ready_limit: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_ready_o |-> req_ready_i && allowed);

  a_valid_passes: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_valid_i && allowed |-> req_valid_o);

  a_ready_passes: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_ready_i && allowed |-> req_ready_o);

  a_never_more: assert property (@(posedge clk_i) disable iff (!rst_ni)
      open <= 3'd3);

  // ------------------------------------------------------------------------------- Covers
  c_at_limit: cover property (@(posedge clk_i) disable iff (!rst_ni) open == 3'd3 && req_valid_i);
  c_both:     cover property (@(posedge clk_i) disable iff (!rst_ni)
      req_valid_o && req_ready_o && rsp_valid_i && rsp_ready_i);
  c_lowered:  cover property (@(posedge clk_i) disable iff (!rst_ni) open > {1'b0, credit_i});
  c_clear:    cover property (@(posedge clk_i) disable iff (!rst_ni) clr_i && open != '0);

endmodule

bind cc_stream_throttle cc_stream_throttle_sva u_cc_stream_throttle_sva (.*);
