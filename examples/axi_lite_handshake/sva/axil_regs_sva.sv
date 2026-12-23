// SPDX-License-Identifier: MIT
//
// Interface-level checker for axil_regs, attached with bind.
//
// The checker sees only the AXI4-Lite port. It keeps its own scoreboard of the
// accepted transactions and never reads an internal signal of the design, so
// the same file works on another implementation of the register map above.
// There are no assumptions: the manager and the reset are unconstrained.

module axil_regs_sva (
    input logic        aclk,
    input logic        aresetn,
    input logic        awvalid,
    input logic        awready,
    input logic [3:0]  awaddr,
    input logic        wvalid,
    input logic        wready,
    input logic [31:0] wdata,
    input logic [3:0]  wstrb,
    input logic        bvalid,
    input logic        bready,
    input logic [1:0]  bresp,
    input logic        arvalid,
    input logic        arready,
    input logic [3:0]  araddr,
    input logic        rvalid,
    input logic        rready,
    input logic [31:0] rdata,
    input logic [1:0]  rresp
);

  localparam logic [1:0] OKAY   = 2'b00;
  localparam logic [1:0] SLVERR = 2'b10;

  // ---------------------------------------------------------------- Scoreboard
  logic        aw_open;      // an accepted AW has no response yet
  logic        w_open;       // an accepted W has no response yet
  logic [3:0]  aw_q;
  logic [31:0] wd_q;
  logic [3:0]  ws_q;
  logic        bvalid_q;
  logic        b_new;        // first cycle of a write response
  logic [31:0] model_q [4];  // register contents before this cycle's response
  logic [31:0] model   [4];  // register contents including it

  assign b_new = bvalid && !bvalid_q;

  always_comb begin
    for (int i = 0; i < 4; i++) begin
      model[i] = model_q[i];
      for (int b = 0; b < 4; b++) begin
        if (b_new && aw_q == {i[1:0], 2'b00} && ws_q[b]) model[i][8*b+:8] = wd_q[8*b+:8];
      end
    end
  end

  always_ff @(posedge aclk or negedge aresetn) begin
    if (!aresetn) begin
      aw_open  <= 1'b0;
      w_open   <= 1'b0;
      aw_q     <= 4'h0;
      wd_q     <= 32'h0;
      ws_q     <= 4'h0;
      bvalid_q <= 1'b0;
      for (int i = 0; i < 4; i++) model_q[i] <= 32'h0;
    end else begin
      bvalid_q <= bvalid;
      for (int i = 0; i < 4; i++) model_q[i] <= model[i];
      if (awvalid && awready) begin
        aw_open <= 1'b1;
        aw_q    <= awaddr;
      end else if (b_new) begin
        aw_open <= 1'b0;
      end
      if (wvalid && wready) begin
        w_open <= 1'b1;
        wd_q   <= wdata;
        ws_q   <= wstrb;
      end else if (b_new) begin
        w_open <= 1'b0;
      end
    end
  end

  // --------------------------------------------------------------------- Reset
  a_reset_quiet: assert property (@(posedge aclk)
      !aresetn |-> !bvalid && !rvalid);

  // ------------------------------------------------------------- Write channel
  a_b_hold: assert property (@(posedge aclk) disable iff (!aresetn)
      bvalid && !bready |=> bvalid && $stable(bresp));

  a_b_done: assert property (@(posedge aclk) disable iff (!aresetn)
      bvalid && bready |=> !bvalid);

  a_b_has_cause: assert property (@(posedge aclk) disable iff (!aresetn)
      b_new |-> aw_open && w_open);

  a_b_resp: assert property (@(posedge aclk) disable iff (!aresetn)
      b_new |-> bresp == (aw_q[1:0] == 2'b00 ? OKAY : SLVERR));

  a_b_arrives: assert property (@(posedge aclk) disable iff (!aresetn)
      aw_open && w_open && !bvalid |=> bvalid);

  a_aw_one_open: assert property (@(posedge aclk) disable iff (!aresetn)
      aw_open && !b_new |-> !awready);

  a_w_one_open: assert property (@(posedge aclk) disable iff (!aresetn)
      w_open && !b_new |-> !wready);

  a_aw_ready_idle: assert property (@(posedge aclk) disable iff (!aresetn)
      !aw_open || b_new |-> awready);

  a_w_ready_idle: assert property (@(posedge aclk) disable iff (!aresetn)
      !w_open || b_new |-> wready);

  // -------------------------------------------------------------- Read channel
  a_r_hold: assert property (@(posedge aclk) disable iff (!aresetn)
      rvalid && !rready |=> rvalid && $stable(rdata) && $stable(rresp));

  a_r_done: assert property (@(posedge aclk) disable iff (!aresetn)
      rvalid && rready && !arready |=> !rvalid);

  a_r_has_cause: assert property (@(posedge aclk) disable iff (!aresetn)
      !rvalid && !arvalid |=> !rvalid);

  a_r_arrives: assert property (@(posedge aclk) disable iff (!aresetn)
      arvalid && arready |=> rvalid);

  a_r_ready_idle: assert property (@(posedge aclk) disable iff (!aresetn)
      !rvalid |-> arready);

  a_r_data: assert property (@(posedge aclk) disable iff (!aresetn)
      arvalid && arready && araddr[1:0] == 2'b00 |=>
      rresp == OKAY && rdata == $past(model[araddr[3:2]]));

  a_r_misaligned: assert property (@(posedge aclk) disable iff (!aresetn)
      arvalid && arready && araddr[1:0] != 2'b00 |=>
      rresp == SLVERR && rdata == 32'h0);

  // ------------------------------------------------------------- Reachability
  c_write_okay: cover property (@(posedge aclk) disable iff (!aresetn)
      b_new && bresp == OKAY && ws_q == 4'hF);

  c_write_slverr: cover property (@(posedge aclk) disable iff (!aresetn)
      b_new && bresp == SLVERR);

  c_write_backpressure: cover property (@(posedge aclk) disable iff (!aresetn)
      bvalid && !bready && !awready && !wready);

  c_w_before_aw: cover property (@(posedge aclk) disable iff (!aresetn)
      w_open && !aw_open && awvalid && awready);

  c_read_written_data: cover property (@(posedge aclk) disable iff (!aresetn)
      rvalid && rready && rresp == OKAY && rdata == 32'hC0DE_CAFE);

endmodule

bind axil_regs axil_regs_sva u_axil_regs_sva (
    .aclk    (aclk),
    .aresetn (aresetn),
    .awvalid (s_awvalid),
    .awready (s_awready),
    .awaddr  (s_awaddr),
    .wvalid  (s_wvalid),
    .wready  (s_wready),
    .wdata   (s_wdata),
    .wstrb   (s_wstrb),
    .bvalid  (s_bvalid),
    .bready  (s_bready),
    .bresp   (s_bresp),
    .arvalid (s_arvalid),
    .arready (s_arready),
    .araddr  (s_araddr),
    .rvalid  (s_rvalid),
    .rready  (s_rready),
    .rdata   (s_rdata),
    .rresp   (s_rresp)
);
