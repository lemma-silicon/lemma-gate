// SPDX-License-Identifier: MIT
//
// Checker for axis_frame_len, at the ports only. The module watches an AXI stream and gives the
// length of each frame, in words, in the cycle after its last transfer.
//
// One assumption, a rule of the library: tkeep has no holes.

module axis_frame_len_sva #(
    parameter int unsigned LEN_WIDTH = 4
) (
    input logic                 clk,
    input logic                 rst,
    input logic [1:0]           monitor_axis_tkeep,
    input logic                 monitor_axis_tvalid,
    input logic                 monitor_axis_tready,
    input logic                 monitor_axis_tlast,
    input logic [LEN_WIDTH-1:0] frame_len,
    input logic                 frame_len_valid
);

  logic                 moved;
  logic [LEN_WIDTH-1:0] words;    // in this transfer
  logic [LEN_WIDTH-1:0] so_far;   // in the transfers of this frame before it
  logic [LEN_WIDTH-1:0] whole;    // the frame that ended last

  assign moved = monitor_axis_tvalid && monitor_axis_tready;
  assign words = LEN_WIDTH'(monitor_axis_tkeep[0]) + LEN_WIDTH'(monitor_axis_tkeep[1]);

  always_ff @(posedge clk) begin
    if (rst) begin
      so_far <= '0;
      whole  <= '0;
    end else if (moved) begin
      so_far <= monitor_axis_tlast ? '0 : so_far + words;
      if (monitor_axis_tlast) whole <= so_far + words;
    end
  end

  m_keep_has_no_holes: assume property (@(posedge clk) monitor_axis_tkeep != 2'b10);

  // ------------------------------------------------------------------------------- Checks
  a_reset: assert property (@(posedge clk)
      rst |=> !frame_len_valid && frame_len == '0);

  a_valid_after_last: assert property (@(posedge clk) disable iff (rst)
      moved && monitor_axis_tlast |=> frame_len_valid);

  a_valid_has_cause: assert property (@(posedge clk) disable iff (rst)
      !(moved && monitor_axis_tlast) |=> !frame_len_valid);

  a_length: assert property (@(posedge clk) disable iff (rst)
      frame_len_valid |-> frame_len == whole);

  // ------------------------------------------------------------------------------- Covers
  c_long_frame:  cover property (@(posedge clk) disable iff (rst) frame_len_valid && frame_len == 4'd5);
  c_two_frames:  cover property (@(posedge clk) disable iff (rst)
      frame_len_valid && frame_len == 4'd3 ##2 frame_len_valid);
  c_stalled:     cover property (@(posedge clk) disable iff (rst) monitor_axis_tvalid && !monitor_axis_tready);

endmodule

bind axis_frame_len axis_frame_len_sva #(.LEN_WIDTH(LEN_WIDTH)) u_axis_frame_len_sva (.*);
