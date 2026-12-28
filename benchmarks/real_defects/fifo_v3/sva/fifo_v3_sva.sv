// SPDX-License-Identifier: MIT
//
// Checker for fifo_v3 in fall-through mode, at the ports only. It follows the comments at the
// ports of the module: a queue, status flags, a flush, and data that falls through an empty queue.
// There are no assumptions. A push while full and a pop while empty have no effect.

module fifo_v3_sva #(
    parameter int unsigned DEPTH = 4,
    parameter int unsigned WIDTH = 2
) (
    input logic             clk_i,
    input logic             rst_ni,
    input logic             flush_i,
    input logic             full_o,
    input logic             empty_o,
    input logic [1:0]       usage_o,
    input logic [WIDTH-1:0] data_i,
    input logic             push_i,
    input logic [WIDTH-1:0] data_o,
    input logic             pop_i
);

  // ------------------------------------------------------------------ A model of the queue
  logic [WIDTH-1:0] queue [DEPTH];
  logic [1:0]       head;
  logic [2:0]       held;
  logic             taken;
  logic             given;

  assign taken = push_i && held != 3'(DEPTH);
  assign given = pop_i && (held != '0 || push_i);

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      head <= '0;
      held <= '0;
      for (int i = 0; i < DEPTH; i++) queue[i] <= '0;
    end else if (flush_i) begin
      head <= '0;
      held <= '0;
    end else begin
      if (taken && !(given && held == '0)) queue[head + held[1:0]] <= data_i;
      if (given && held != '0) head <= head + 2'd1;
      held <= held + 3'(taken) - 3'(given);
    end
  end

  // ------------------------------------------------------------------------------- Checks
  a_reset: assert property (@(posedge clk_i)
      !rst_ni |-> usage_o == '0 && !full_o);

  a_usage: assert property (@(posedge clk_i) disable iff (!rst_ni)
      usage_o == held[1:0]);

  a_full: assert property (@(posedge clk_i) disable iff (!rst_ni)
      full_o == (held == 3'(DEPTH)));

  a_empty: assert property (@(posedge clk_i) disable iff (!rst_ni)
      empty_o == (held == '0 && !push_i));

  a_head: assert property (@(posedge clk_i) disable iff (!rst_ni)
      held != '0 |-> data_o == queue[head]);

  a_falls_through: assert property (@(posedge clk_i) disable iff (!rst_ni)
      held == '0 && push_i |-> data_o == data_i);

  // ------------------------------------------------------------------------------- Covers
  c_full:         cover property (@(posedge clk_i) disable iff (!rst_ni) full_o);
  c_push_pop:     cover property (@(posedge clk_i) disable iff (!rst_ni) held == 3'd2 && taken && given);
  c_fall_through: cover property (@(posedge clk_i) disable iff (!rst_ni) held == '0 && push_i && pop_i);
  c_wrap:         cover property (@(posedge clk_i) disable iff (!rst_ni) head == 2'd3 && given ##1 held != '0);
  c_flush:        cover property (@(posedge clk_i) disable iff (!rst_ni) held == 3'd2 && flush_i);

endmodule

bind fifo_v3 fifo_v3_sva #(.DEPTH(DEPTH), .WIDTH(DATA_WIDTH)) u_fifo_v3_sva (.*);
