// SPDX-License-Identifier: MIT
//
// Checker for axis_fifo with FRAME_FIFO, DROP_BAD_FRAME and DROP_WHEN_FULL, at the ports only. It
// follows the comments at the parameters: the FIFO works on whole frames, it drops a frame that is
// marked bad or does not fit, s_axis_tready is always high, and m_axis_tvalid does not fall within
// a frame.
//
// Two assumptions. TVALID is low during reset, a rule of AXI4-Stream. And a reset lasts for two
// cycles or more: this version of the FIFO needs the second one to bring its write address back.

module axis_fifo_sva #(
    parameter int unsigned DEPTH = 2  // words in the memory, a power of 2
) (
    input logic       clk,
    input logic       rst,
    input logic [1:0] s_axis_tdata,
    input logic       s_axis_tvalid,
    input logic       s_axis_tready,
    input logic       s_axis_tlast,
    input logic       s_axis_tuser,
    input logic [1:0] m_axis_tdata,
    input logic       m_axis_tvalid,
    input logic       m_axis_tready,
    input logic       m_axis_tlast,
    input logic       m_axis_tuser,
    input logic       status_overflow,
    input logic       status_bad_frame,
    input logic       status_good_frame
);

  logic moved_in, moved_out;
  assign moved_in  = s_axis_tvalid && s_axis_tready;
  assign moved_out = m_axis_tvalid && m_axis_tready;

  m_quiet_in_reset: assume property (@(posedge clk) rst |-> !s_axis_tvalid);
  m_long_reset:     assume property (@(posedge clk) $rose(rst) |=> rst);

  // -------------------------------------------- Every word of a frame, until its status is known
  // The FIFO holds DEPTH words in its memory and 2 behind it, so twice DEPTH places are enough for
  // the frames that it may accept. A frame of more than DEPTH words has to be dropped.
  localparam int unsigned A = $clog2(2 * DEPTH);
  localparam logic [A:0] Most = '1;

  logic [3:0]   words [2 * DEPTH];  // {last, user, data}
  logic [A-1:0] rd;        // the next word that comes out
  logic [A-1:0] first;     // where the current frame begins
  logic [A:0]   length;    // the words of the current frame so far; it stops at Most
  logic [A:0]   kept;      // words of good frames that have not come out
  logic       ended;       // the last transfer ended a frame
  logic       ended_bad;   // and its last word was marked
  logic [A:0] ended_length;
  logic       from_empty;  // nothing was stored when the current frame began
  logic       ended_from_empty;
  logic       good;

  assign good = ended && status_good_frame;

  logic [A-1:0] begins;      // the same as first, once the status is taken into account
  assign begins = good ? first + ended_length[A-1:0] : first;

  logic [A:0] now_kept;
  assign now_kept = kept + (good ? ended_length : '0);

  logic [A:0] longer;
  assign longer = length == Most ? Most : length + 1'b1;

  always_ff @(posedge clk) begin
    if (rst) begin
      rd           <= '0;
      first        <= '0;
      length       <= '0;
      kept         <= '0;
      ended        <= 1'b0;
      ended_bad    <= 1'b0;
      ended_length <= '0;
      from_empty   <= 1'b0;
      ended_from_empty <= 1'b0;
    end else begin
      first <= begins;
      kept  <= now_kept - (A + 1)'(moved_out);
      if (moved_out) rd <= rd + 1'b1;
      ended <= moved_in && s_axis_tlast;
      if (moved_in) begin
        if (length == '0) from_empty <= now_kept == '0;
        length <= s_axis_tlast ? '0 : longer;
        if (s_axis_tlast) begin
          ended_bad    <= s_axis_tuser;
          ended_from_empty <= length == '0 ? now_kept == '0 : from_empty;
          ended_length <= longer;
        end
      end
    end
    if (moved_in && length < (A + 1)'(DEPTH) && now_kept + length < (A + 1)'(2 * DEPTH)) begin
      words[begins + length[A-1:0]] <= {s_axis_tlast, s_axis_tuser, s_axis_tdata};
    end
  end

  logic [3:0] expected;
  assign expected = words[rd];

  // ------------------------------------------------------------------------------- Checks
  a_reset: assert property (@(posedge clk)
      rst |=> !m_axis_tvalid && !status_overflow && !status_bad_frame && !status_good_frame);

  a_always_ready: assert property (@(posedge clk) disable iff (rst)
      s_axis_tready);

  a_one_status: assert property (@(posedge clk) disable iff (rst)
      ended |-> $onehot({status_overflow, status_bad_frame, status_good_frame}));

  a_status_has_cause: assert property (@(posedge clk) disable iff (rst)
      !ended |-> !status_overflow && !status_bad_frame && !status_good_frame);

  a_bad_is_marked: assert property (@(posedge clk) disable iff (rst)
      status_bad_frame |-> ended_bad);

  a_marked_is_not_good: assert property (@(posedge clk) disable iff (rst)
      status_good_frame |-> !ended_bad);

  a_long_frame_dropped: assert property (@(posedge clk) disable iff (rst)
      ended && ended_length > (A + 1)'(DEPTH) |-> status_overflow);

  a_short_frame_fits: assert property (@(posedge clk) disable iff (rst)
      ended && ended_from_empty && ended_length <= (A + 1)'(DEPTH) |-> !status_overflow);

  a_stable: assert property (@(posedge clk) disable iff (rst)
      m_axis_tvalid && !m_axis_tready |=>
      m_axis_tvalid && $stable({m_axis_tdata, m_axis_tlast, m_axis_tuser}));

  a_no_gap_in_frame: assert property (@(posedge clk) disable iff (rst)
      moved_out && !m_axis_tlast |=> m_axis_tvalid);

  a_word_exists: assert property (@(posedge clk) disable iff (rst)
      m_axis_tvalid |-> now_kept != '0);

  a_word: assert property (@(posedge clk) disable iff (rst)
      m_axis_tvalid |-> {m_axis_tlast, m_axis_tuser, m_axis_tdata} == expected);

  a_comes_out: assert property (@(posedge clk) disable iff (rst)
      kept != '0 && !m_axis_tvalid |=> m_axis_tvalid);

  // ------------------------------------------------------------------------------- Covers
  c_long_frame_out: cover property (@(posedge clk) disable iff (rst) good && ended_length == (A + 1)'(DEPTH));
  c_overflow:       cover property (@(posedge clk) disable iff (rst) status_overflow);
  c_bad:            cover property (@(posedge clk) disable iff (rst) status_bad_frame);
  c_two_frames:     cover property (@(posedge clk) disable iff (rst)
      moved_out && m_axis_tlast ##1 moved_out && m_axis_tlast);

endmodule

bind axis_fifo axis_fifo_sva #(.DEPTH(DEPTH)) u_axis_fifo_sva (.*);
