// Checker for cc_cdc_fifo_gray at its ports, written for this benchmark. It is not from upstream.
//
// The two domains share no clock. So the checker counts what goes in on the source clock and what
// comes out on the destination clock, and keeps a copy of each item.
module cc_cdc_fifo_gray_sva #(
  parameter int unsigned Width = 1,
  parameter int unsigned LogDepth = 1
) (
  input logic             src_rst_ni,
  input logic             src_clk_i,
  input logic [Width-1:0] src_data_i,
  input logic             src_valid_i,
  input logic             src_ready_o,
  input logic             dst_rst_ni,
  input logic             dst_clk_i,
  input logic [Width-1:0] dst_data_o,
  input logic             dst_valid_o,
  input logic             dst_ready_i
);
  // The FIFO and the spill register behind it hold this many items at most.
  localparam int unsigned Room = 2 ** LogDepth + 2;

  logic [2:0] pushed, popped, inside_now;
  logic [7:0][Width-1:0] sent;
  logic src_running = 1'b0, dst_running = 1'b0;

  always_ff @(posedge src_clk_i or negedge src_rst_ni) begin
    if (!src_rst_ni) pushed <= '0;
    else if (src_valid_i && src_ready_o) pushed <= pushed + 3'd1;
  end
  always_ff @(posedge src_clk_i) begin
    if (src_valid_i && src_ready_o) sent[pushed] <= src_data_i;
    if (src_rst_ni) src_running <= 1'b1;
  end
  always_ff @(posedge dst_clk_i or negedge dst_rst_ni) begin
    if (!dst_rst_ni) popped <= '0;
    else if (dst_valid_o && dst_ready_i) popped <= popped + 3'd1;
  end
  always_ff @(posedge dst_clk_i) if (dst_rst_ni) dst_running <= 1'b1;
  assign inside_now = pushed - popped;

  // From the header of the RTL: both resets are asserted together at power-on, and the module
  // "must not be used if warm reset capability is a requirement". Each release is free.
  m_no_warm_reset_src: assume property (@($global_clock) src_running |-> src_rst_ni);
  m_no_warm_reset_dst: assume property (@($global_clock) dst_running |-> dst_rst_ni);

  // Nothing is lost, made up, changed or out of order.
  a_no_underflow: assert property (@(posedge dst_clk_i) disable iff (!dst_rst_ni)
    dst_valid_o |-> inside_now != 3'd0);
  a_no_overflow: assert property (@(posedge src_clk_i) disable iff (!src_rst_ni)
    inside_now <= 3'(Room));
  a_data: assert property (@(posedge dst_clk_i) disable iff (!dst_rst_ni)
    dst_valid_o |-> dst_data_o == sent[popped]);

  // The handshakes: an offer stays until it is taken.
  a_dst_hold: assert property (@(posedge dst_clk_i) disable iff (!dst_rst_ni)
    dst_valid_o && !dst_ready_i |=> dst_valid_o && $stable(dst_data_o));
  a_src_ready_hold: assert property (@(posedge src_clk_i) disable iff (!src_rst_ni)
    src_ready_o && !src_valid_i |=> src_ready_o);

  // Reset.
  a_dst_reset: assert property (@(posedge dst_clk_i) !dst_rst_ni |-> !dst_valid_o);
  a_src_reset: assert property (@(posedge src_clk_i) !src_rst_ni |-> src_ready_o);

  // An item reaches the other side, and room is seen again, after a few edges of the clock there:
  // two for the synchronizer, one for the pointer or the spill register.
  a_dst_sees_item: assert property (@(posedge dst_clk_i) disable iff (!dst_rst_ni)
    (inside_now != 3'd0 && !dst_valid_o) [*3] |=> dst_valid_o);
  a_src_sees_room: assert property (@(posedge src_clk_i) disable iff (!src_rst_ni)
    (inside_now == 3'd0 && !src_ready_o) [*2] |=> src_ready_o);

  c_full: cover property (@(posedge src_clk_i) disable iff (!src_rst_ni) !src_ready_o);
  c_two_items: cover property (@(posedge dst_clk_i) disable iff (!dst_rst_ni)
    dst_valid_o && dst_ready_i ##1 dst_valid_o && dst_ready_i);
endmodule

bind cc_cdc_fifo_gray cc_cdc_fifo_gray_sva #(.Width(Width), .LogDepth(LogDepth)) u_sva (.*);
