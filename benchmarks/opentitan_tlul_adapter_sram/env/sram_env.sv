// SPDX-License-Identifier: MIT
//
// The memory side of tlul_adapter_sram, as assumptions. Written by hand from the
// interface table in hw/ip/tlul/README.md. The TL-UL host side has no assumption:
// opcodes, sizes, masks, integrity bits and the timing of the host are all free.
//
// This is wider than OpenTitan. There a host holds a refused request or withdraws it, and
// rerror_i[1] stays low, because every top uses EccCorrection = 0 in sram_ctrl.sv. A
// behaviour that needs more than that is not a defect of OpenTitan. See reachability/.

module sram_env (
    input logic clk_i,
    input logic rst_ni,
    input logic req_o,
    input logic gnt_i,
    input logic we_o,
    input logic rvalid_i
);

  // Granted reads that the memory has not answered yet.
  logic [3:0] reads_open;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) reads_open <= 4'd0;
    else reads_open <= reads_open + 4'(req_o && gnt_i && !we_o) - 4'(rvalid_i);
  end

  // The memory answers only granted reads, one or more cycles after the grant. The
  // latency is not limited. Data and error bits are free.
  m_rvalid_has_read: assume property (@(posedge clk_i) reads_open == 4'd0 |-> !rvalid_i);
  m_rvalid_reset: assume property (@(posedge clk_i) !rst_ni |-> !rvalid_i);

  c_env_read_granted: cover property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && gnt_i && !we_o);
  c_env_write_granted: cover property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && gnt_i && we_o);
  c_env_two_reads_open: cover property (@(posedge clk_i) disable iff (!rst_ni)
      reads_open == 4'd2);

endmodule

bind tlul_adapter_sram sram_env u_sram_env (
    .clk_i   (clk_i),
    .rst_ni  (rst_ni),
    .req_o   (req_o),
    .gnt_i   (gnt_i),
    .we_o    (we_o),
    .rvalid_i(rvalid_i)
);
