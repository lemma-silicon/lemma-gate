// Written from SPEC.txt only, before the module or the defect was looked at. See ../PROTOCOL.md.
// A 96-bit PTP time has 48 bits of seconds, 2 bits of 0, 30 bits of nanoseconds and 16 bits of
// fractions. The output is high from start + k * period for the time of width.
module ptp_perout_sva (
  input logic clk, rst,
  input logic [95:0] input_ts_96, input logic input_ts_step, enable,
  input logic [95:0] input_start, input logic input_start_valid,
  input logic [95:0] input_period, input logic input_period_valid,
  input logic [95:0] input_width, input logic input_width_valid,
  input logic locked, error, output_pulse
);
  function automatic logic [95:0] plus(input logic [95:0] a, input logic [95:0] b);
    logic [46:0] low;
    logic over;
    low = {1'b0, a[45:0]} + {1'b0, b[45:0]};
    over = low[46:16] >= 31'd1000000000;
    if (over) low[46:16] = low[46:16] - 31'd1000000000;
    plus = {a[95:48] + b[95:48] + {47'd0, over}, 2'b00, low[45:0]};
  endfunction
  function automatic logic proper(input logic [95:0] t);
    proper = t[47:46] == 2'b00 && t[45:16] < 30'd1000000000;
  endfunction

  wire change = input_start_valid || input_period_valid || input_width_valid || input_ts_step;
  logic [95:0] start, period, width, now;
  logic settled;             // nothing was changed since the start was set, and it was in the future
  logic [1:0] crossed;       // the start is behind us, and then the end of the first pulse
  always_ff @(posedge clk)
    if (rst) begin
      start <= 96'd0; period <= {48'd1, 48'd0}; width <= {48'd0, 2'd0, 30'd1000, 16'd0};
      now <= 96'd0; settled <= 1'b0; crossed <= 2'd0;
    end else begin
      now <= input_ts_96;
      if (input_start_valid) start <= input_start;
      if (input_period_valid) period <= input_period;
      if (input_width_valid) width <= input_width;
      if (change || !enable) begin
        settled <= input_start_valid && enable && !input_ts_step && input_start > input_ts_96;
        crossed <= 2'd0;
      end else if (settled && locked) begin
        if (crossed == 2'd0 && input_ts_96 >= start) crossed <= 2'd1;
        if (crossed == 2'd1 && input_ts_96 >= plus(start, width)) crossed <= 2'd2;
      end
    end
  wire begins = settled && locked && !change && enable && crossed == 2'd0 && input_ts_96 >= start && now < start;
  wire ends = settled && locked && !change && enable && crossed == 2'd1 && input_ts_96 >= plus(start, width);

  // The clock goes forward, and at most 16 ns in a cycle, unless it says that it steps.
  m_time:    assume property (@(posedge clk) disable iff (rst) proper(input_ts_96));
  m_forward: assume property (@(posedge clk) disable iff (rst)
               !input_ts_step |=> input_ts_step || (input_ts_96 >= $past(input_ts_96)
                 && input_ts_96 <= plus($past(input_ts_96), {48'd0, 2'd0, 30'd16, 16'd0})));
  m_start:   assume property (@(posedge clk) disable iff (rst) input_start_valid |-> proper(input_start));
  m_period:  assume property (@(posedge clk) disable iff (rst)
               input_period_valid |-> proper(input_period) && input_period >= {48'd0, 2'd0, 30'd512, 16'd0});
  m_width:   assume property (@(posedge clk) disable iff (rst) input_width_valid |-> proper(input_width)
               && input_width >= {48'd0, 2'd0, 30'd128, 16'd0} && input_width <= {48'd0, 2'd0, 30'd256, 16'd0});

  a_reset:     assert property (@(posedge clk) rst |=> !output_pulse);
  a_reset_status: assert property (@(posedge clk) rst |=> !locked && !error);
  a_disabled:  assert property (@(posedge clk) disable iff (rst) !enable |=> !output_pulse);
  a_disabled_soon: assert property (@(posedge clk) disable iff (rst) !enable [*3] |=> !output_pulse);
  a_needs_lock: assert property (@(posedge clk) disable iff (rst) $rose(output_pulse) |-> $past(locked));
  a_new_start: assert property (@(posedge clk) disable iff (rst) input_start_valid |=> !locked);
  a_new_period: assert property (@(posedge clk) disable iff (rst) input_period_valid |=> !locked);
  a_step:      assert property (@(posedge clk) disable iff (rst) input_ts_step |=> !locked);
  a_step_error: assert property (@(posedge clk) disable iff (rst) input_ts_step |=> error);
  a_no_error_locked: assert property (@(posedge clk) disable iff (rst) locked |-> !error);
  a_not_before: assert property (@(posedge clk) disable iff (rst) settled && enable && input_ts_96 < start ##1 !change |-> !$rose(output_pulse) || input_ts_96 >= start);
  a_begins:    assert property (@(posedge clk) disable iff (rst || change || !enable) begins |-> ##[0:3] output_pulse);
  a_ends:      assert property (@(posedge clk) disable iff (rst || change || !enable) ends |-> ##[0:3] !output_pulse);
  a_stays:     assert property (@(posedge clk) disable iff (rst || change || !enable)
                 crossed == 2'd1 && output_pulse && !ends |=> output_pulse || crossed != 2'd1 || input_ts_96 >= plus(start, width));
  a_low_between: assert property (@(posedge clk) disable iff (rst || change || !enable)
                 crossed == 2'd2 && !output_pulse && input_ts_96 < plus(start, period) |=>
                 !output_pulse || input_ts_96 >= plus(start, period));

  c_pulse:  cover property (@(posedge clk) disable iff (rst) output_pulse);
  c_locked: cover property (@(posedge clk) disable iff (rst) locked);
endmodule

bind ptp_perout ptp_perout_sva u_sva (.*);
