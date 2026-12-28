// SPDX-License-Identifier: MIT
//
// Checker for delta_counter with STICKY_OVERFLOW, at the ports only: an up/down counter with a
// variable step, a synchronous clear, a load, and an overflow flag that stays until one of them.
// There are no assumptions.

module delta_counter_sva #(
    parameter int unsigned WIDTH = 4
) (
    input logic             clk_i,
    input logic             rst_ni,
    input logic             clear_i,
    input logic             en_i,
    input logic             load_i,
    input logic             down_i,
    input logic [WIDTH-1:0] delta_i,
    input logic [WIDTH-1:0] d_i,
    input logic [WIDTH-1:0] q_o,
    input logic             overflow_o
);

  logic step;
  assign step = en_i && !clear_i && !load_i;

  // The exact result, with one bit more than the counter has. The top bit is a carry or a borrow.
  logic [WIDTH:0] exact;
  assign exact = down_i ? {1'b0, q_o} - {1'b0, delta_i} : {1'b0, q_o} + {1'b0, delta_i};

  // ------------------------------------------------------------------------------- Checks
  a_reset: assert property (@(posedge clk_i)
      !rst_ni |-> q_o == '0 && !overflow_o);

  a_clear: assert property (@(posedge clk_i) disable iff (!rst_ni)
      clear_i |=> q_o == '0 && !overflow_o);

  a_load: assert property (@(posedge clk_i) disable iff (!rst_ni)
      load_i && !clear_i |=> q_o == $past(d_i) && !overflow_o);

  a_step: assert property (@(posedge clk_i) disable iff (!rst_ni)
      step |=> q_o == $past(exact[WIDTH-1:0]));

  a_hold: assert property (@(posedge clk_i) disable iff (!rst_ni)
      !clear_i && !load_i && !en_i |=> $stable(q_o) && $stable(overflow_o));

  a_overflow_set: assert property (@(posedge clk_i) disable iff (!rst_ni)
      step && exact[WIDTH] |=> overflow_o);

  a_overflow_sticky: assert property (@(posedge clk_i) disable iff (!rst_ni)
      step && overflow_o |=> overflow_o);

  a_overflow_cause: assert property (@(posedge clk_i) disable iff (!rst_ni)
      step && !overflow_o && !exact[WIDTH] |=> !overflow_o);

  // ------------------------------------------------------------------------------- Covers
  c_up:        cover property (@(posedge clk_i) disable iff (!rst_ni) step && !down_i && delta_i == 4'd3);
  c_down:      cover property (@(posedge clk_i) disable iff (!rst_ni) step && down_i && q_o > delta_i);
  c_overflow:  cover property (@(posedge clk_i) disable iff (!rst_ni) step && !down_i && exact[WIDTH]);
  c_underflow: cover property (@(posedge clk_i) disable iff (!rst_ni) step && down_i && exact[WIDTH]);

endmodule

bind delta_counter delta_counter_sva #(.WIDTH(WIDTH)) u_delta_counter_sva (.*);
