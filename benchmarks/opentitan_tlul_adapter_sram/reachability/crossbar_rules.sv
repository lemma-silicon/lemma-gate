// Does the OpenTitan crossbar keep the constraint of adapter_rules.sv?
//
// tlul_socket_m1 merges the hosts in front of sram_ctrl. xbar_main.sv of Earl Grey uses it
// there with four hosts and no FIFO, so a request goes through in the same cycle. If each
// host holds a refused request, the merged request is held too: the arbiter does not
// change its choice before the device is ready.
module crossbar_rules
  import tlul_pkg::*;
#(
    parameter int M = 4
) (
    input  logic            clk_i,
    input  logic            rst_ni,
    input  tl_h2d_t [M-1:0] host_i,
    output tl_d2h_t [M-1:0] host_o,
    output tl_h2d_t         dev_o,
    input  tl_d2h_t         dev_i
);
  tl_h2d_t h2d[M];
  tl_d2h_t d2h[M];
  for (genvar i = 0; i < M; i++) begin : gen_hosts
    assign h2d[i]    = host_i[i];
    assign host_o[i] = d2h[i];
  end
  tlul_socket_m1 #(
      .HReqDepth({M{4'h0}}), .HRspDepth({M{4'h0}}), .DReqDepth(4'h0), .DRspDepth(4'h0), .M(M)
  ) dut (
      .clk_i, .rst_ni, .tl_h_i(h2d), .tl_h_o(d2h), .tl_d_o(dev_o), .tl_d_i(dev_i)
  );

  function automatic logic same(tl_h2d_t a, tl_h2d_t b);
    a.d_ready = 1'b0;
    b.d_ready = 1'b0;
    return a == b;
  endfunction

  logic            first = 1'b1;
  tl_h2d_t [M-1:0] host_q;
  tl_h2d_t         dev_q;
  logic    [M-1:0] host_refused_q;
  logic            dev_refused_q;
  always_ff @(posedge clk_i) begin
    first  <= 1'b0;
    host_q <= host_i;
    dev_q  <= dev_o;
    for (int i = 0; i < M; i++) host_refused_q[i] <= host_i[i].a_valid && !host_o[i].a_ready;
    dev_refused_q <= dev_o.a_valid && !dev_i.a_ready;
  end
  logic running_q;
  always_ff @(posedge clk_i) running_q <= rst_ni;

  always_comb begin
    m_reset: assume (rst_ni == !first);
    for (int i = 0; i < M; i++)
      if (!first && running_q && host_refused_q[i]) assume (same(host_i[i], host_q[i]));
  end
  always_comb if (!first && running_q && dev_refused_q) p_request_held: assert (same(dev_o, dev_q));
  always_comb if (!first && running_q)
    c_refused_with_competitor: cover (dev_refused_q && host_i[0].a_valid && host_i[1].a_valid);
endmodule
