// Written from SPEC.txt only, before the module or the defect was looked at. See ../PROTOCOL.md.
module cc_passthrough_stream_fifo_sva (
  input logic clk_i, rst_ni, clr_i, flush_i,
  input logic data_i, valid_i, ready_o,
  input logic data_o, valid_o, ready_i
);
  // A queue of 8 as the comments describe it. Bit 0 is the head.
  logic [7:0] q;
  logic [3:0] n;
  wire push = valid_i && ready_o;
  wire pop = valid_o && ready_i;
  wire [7:0] shifted = pop ? {1'b0, q[7:1]} : q;
  wire [3:0] left = (pop && n != 4'd0) ? n - 4'd1 : n;
  always_ff @(posedge clk_i or negedge rst_ni)
    if (!rst_ni) begin q <= 8'd0; n <= 4'd0; end
    else if (clr_i || flush_i) begin q <= 8'd0; n <= 4'd0; end
    else begin
      q <= shifted;
      n <= left;
      if (push && left < 4'd8) begin
        q[left[2:0]] <= data_i;
        n <= left + 4'd1;
      end
    end

  a_valid:      assert property (@(posedge clk_i) disable iff (!rst_ni) valid_o == (n != 4'd0));
  a_head:       assert property (@(posedge clk_i) disable iff (!rst_ni) valid_o |-> data_o == q[0]);
  a_ready_room: assert property (@(posedge clk_i) disable iff (!rst_ni) n < 4'd8 |-> ready_o);
  a_full_pop:   assert property (@(posedge clk_i) disable iff (!rst_ni) n == 4'd8 && ready_i |-> ready_o);
  a_full_stop:  assert property (@(posedge clk_i) disable iff (!rst_ni) n == 4'd8 && !ready_i |-> !ready_o);
  a_held:       assert property (@(posedge clk_i) disable iff (!rst_ni || clr_i || flush_i)
                  valid_o && !ready_i |=> valid_o && $stable(data_o));
  a_flush:      assert property (@(posedge clk_i) disable iff (!rst_ni) flush_i |=> !valid_o);
  a_clear:      assert property (@(posedge clk_i) disable iff (!rst_ni) clr_i |=> !valid_o);
  a_after_flush: assert property (@(posedge clk_i) disable iff (!rst_ni) flush_i || clr_i |=> ready_o);
  a_one_cycle:  assert property (@(posedge clk_i) disable iff (!rst_ni || clr_i || flush_i) push |=> valid_o);
  a_reset:      assert property (@(posedge clk_i) $rose(rst_ni) |-> !valid_o && ready_o);

  c_full:      cover property (@(posedge clk_i) disable iff (!rst_ni) n == 4'd8);
  c_full_both: cover property (@(posedge clk_i) disable iff (!rst_ni) n == 4'd8 && push && pop);
endmodule

bind cc_passthrough_stream_fifo cc_passthrough_stream_fifo_sva u_sva (.*);
