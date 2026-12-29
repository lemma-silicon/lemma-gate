// Written from SPEC.txt only, before the module or the defect was looked at. See ../PROTOCOL.md.
module cc_lfsr_16bit_sva (
  input logic        clk_i, rst_ni, clr_i, en_i,
  input logic [15:0] refill_way_oh_o,
  input logic [3:0]  refill_way_bin_o
);
  // How many enabled steps in a row have left the output as it is.
  logic [4:0] same;
  logic [3:0] prior;
  always_ff @(posedge clk_i or negedge rst_ni)
    if (!rst_ni) begin same <= 5'd0; prior <= 4'd0; end
    else begin
      prior <= refill_way_bin_o;
      if (clr_i) same <= 5'd0;
      else if (en_i) same <= (refill_way_bin_o == prior) ? same + 5'd1 : 5'd0;
    end

  a_onehot:   assert property (@(posedge clk_i) disable iff (!rst_ni) $onehot(refill_way_oh_o));
  a_same_way: assert property (@(posedge clk_i) disable iff (!rst_ni)
                refill_way_oh_o == (16'd1 << refill_way_bin_o));
  a_hold:     assert property (@(posedge clk_i) disable iff (!rst_ni)
                !en_i && !clr_i |=> $stable(refill_way_bin_o));
  a_hold_oh:  assert property (@(posedge clk_i) disable iff (!rst_ni)
                !en_i && !clr_i |=> $stable(refill_way_oh_o));
  // The seed is 0, and a clear gives the state of a reset.
  a_clear:    assert property (@(posedge clk_i) disable iff (!rst_ni) clr_i |=> refill_way_bin_o == 4'd0);
  a_reset:    assert property (@(posedge clk_i) $rose(rst_ni) |-> refill_way_bin_o == 4'd0);
  // A shift register moves its bits by one place, in one of the two directions.
  a_shift_up:   assert property (@(posedge clk_i) disable iff (!rst_ni)
                  en_i && !clr_i |=> refill_way_bin_o[3:1] == $past(refill_way_bin_o[2:0]));
  a_shift_down: assert property (@(posedge clk_i) disable iff (!rst_ni)
                  en_i && !clr_i |=> refill_way_bin_o[2:0] == $past(refill_way_bin_o[3:1]));
  // No state of a working LFSR repeats itself for ever.
  a_not_stuck:  assert property (@(posedge clk_i) disable iff (!rst_ni) same < 5'd20);
  a_from_zero:  assert property (@(posedge clk_i) disable iff (!rst_ni)
                  clr_i ##1 (en_i && !clr_i) [*4] |=> refill_way_bin_o != 4'd0);

  c_moves: cover property (@(posedge clk_i) disable iff (!rst_ni) refill_way_bin_o != 4'd0);
endmodule

bind cc_lfsr_16bit cc_lfsr_16bit_sva u_sva (.*);
