// SPDX-License-Identifier: MIT
//
// Four 32-bit registers behind an AXI4-Lite subordinate port.
//
// - AW and W are accepted independently and in either order.
// - Every output is a function of registers only: there is no combinational
//   path from an input to an output.
// - An access that is not word aligned gets SLVERR. A misaligned write does not
//   change any register, and a misaligned read returns zero.
// - A write takes effect in the cycle in which BVALID rises.

module axil_regs (
    input  logic        aclk,
    input  logic        aresetn,

    input  logic        s_awvalid,
    output logic        s_awready,
    input  logic [3:0]  s_awaddr,

    input  logic        s_wvalid,
    output logic        s_wready,
    input  logic [31:0] s_wdata,
    input  logic [3:0]  s_wstrb,

    output logic        s_bvalid,
    input  logic        s_bready,
    output logic [1:0]  s_bresp,

    input  logic        s_arvalid,
    output logic        s_arready,
    input  logic [3:0]  s_araddr,

    output logic        s_rvalid,
    input  logic        s_rready,
    output logic [31:0] s_rdata,
    output logic [1:0]  s_rresp
);

  localparam logic [1:0] OKAY   = 2'b00;
  localparam logic [1:0] SLVERR = 2'b10;

  logic [31:0] regs [4];

  // Write channel: hold AW and W until both have arrived, then commit.
  logic        aw_held;
  logic        w_held;
  logic [3:0]  aw_addr;
  logic [31:0] w_data;
  logic [3:0]  w_strb;
  logic        commit;
  logic        aw_aligned;
  logic [31:0] w_mask;
  logic        ar_aligned;

  assign s_awready  = !aw_held;
  assign s_wready   = !w_held;
  assign commit     = aw_held && w_held && !s_bvalid;
  assign aw_aligned = aw_addr[1:0] == 2'b00;
  assign w_mask     = {{8{w_strb[3]}}, {8{w_strb[2]}}, {8{w_strb[1]}}, {8{w_strb[0]}}};

  always_ff @(posedge aclk or negedge aresetn) begin
    if (!aresetn) begin
      aw_held  <= 1'b0;
      w_held   <= 1'b0;
      s_bvalid <= 1'b0;
    end else begin
      if (s_awvalid && s_awready) aw_held <= 1'b1;
      if (s_wvalid && s_wready) w_held <= 1'b1;
      if (commit) begin
        aw_held  <= 1'b0;
        w_held   <= 1'b0;
        s_bvalid <= 1'b1;
      end else if (s_bready) begin
        s_bvalid <= 1'b0;
      end
    end
  end

  // Payload registers have no reset: they are read only when they are valid.
  always_ff @(posedge aclk) begin
    if (s_awvalid && s_awready) aw_addr <= s_awaddr;
    if (s_wvalid && s_wready) begin
      w_data <= s_wdata;
      w_strb <= s_wstrb;
    end
    if (commit) s_bresp <= aw_aligned ? OKAY : SLVERR;
  end

  always_ff @(posedge aclk or negedge aresetn) begin
    if (!aresetn) begin
      for (int i = 0; i < 4; i++) regs[i] <= 32'h0;
    end else if (commit && aw_aligned) begin
      regs[aw_addr[3:2]] <= (regs[aw_addr[3:2]] & ~w_mask) | (w_data & w_mask);
    end
  end

  // Read channel: one outstanding response.
  assign s_arready  = !s_rvalid;
  assign ar_aligned = s_araddr[1:0] == 2'b00;

  always_ff @(posedge aclk or negedge aresetn) begin
    if (!aresetn) begin
      s_rvalid <= 1'b0;
    end else if (s_arvalid && s_arready) begin
      s_rvalid <= 1'b1;
    end else if (s_rready) begin
      s_rvalid <= 1'b0;
    end
  end

  always_ff @(posedge aclk) begin
    if (s_arvalid && s_arready) begin
      s_rdata <= ar_aligned ? regs[s_araddr[3:2]] : 32'h0;
      s_rresp <= ar_aligned ? OKAY : SLVERR;
    end
  end

endmodule
