// Written from SPEC.txt only, before the module or the defect was looked at. See ../PROTOCOL.md.
module axis_pipeline_fifo_sva (
  input logic clk, rst,
  input logic [7:0] s_axis_tdata, input logic [0:0] s_axis_tkeep,
  input logic s_axis_tvalid, s_axis_tready, s_axis_tlast,
  input logic [7:0] s_axis_tid, s_axis_tdest, input logic [0:0] s_axis_tuser,
  input logic [7:0] m_axis_tdata, input logic [0:0] m_axis_tkeep,
  input logic m_axis_tvalid, m_axis_tready, m_axis_tlast,
  input logic [7:0] m_axis_tid, m_axis_tdest, input logic [0:0] m_axis_tuser
);
  wire push = s_axis_tvalid && s_axis_tready;
  wire pop = m_axis_tvalid && m_axis_tready;

  // How many beats are inside, and one beat that is followed. ID_ENABLE is 0, so tid is an input
  // that means nothing here, and its bit 0 may choose any beat.
  logic [5:0] n, ahead;
  logic following;
  logic [9:0] beat;
  always_ff @(posedge clk)
    if (rst) begin n <= 6'd0; ahead <= 6'd0; following <= 1'b0; beat <= 10'd0; end
    else begin
      n <= n + {5'd0, push} - {5'd0, pop};
      if (!following) begin
        if (push && s_axis_tid[0]) begin
          following <= 1'b1;
          ahead <= n - {5'd0, pop};
          beat <= {s_axis_tuser, s_axis_tlast, s_axis_tdata};
        end
      end else if (pop) begin
        if (ahead == 6'd0) following <= 1'b0;
        else ahead <= ahead - 6'd1;
      end
    end

  // The other side holds its beat until it is taken, as AXI4-Stream says.
  m_valid: assume property (@(posedge clk) disable iff (rst) s_axis_tvalid && !s_axis_tready |=> s_axis_tvalid);
  m_beat:  assume property (@(posedge clk) disable iff (rst) s_axis_tvalid && !s_axis_tready |=>
             $stable(s_axis_tdata) && $stable(s_axis_tlast) && $stable(s_axis_tuser));
  m_ready: assume property (@(posedge clk) disable iff (rst) s_eventually m_axis_tready);

  a_reset:   assert property (@(posedge clk) rst |=> !m_axis_tvalid);
  a_valid:   assert property (@(posedge clk) disable iff (rst) m_axis_tvalid && !m_axis_tready |=> m_axis_tvalid);
  a_held:    assert property (@(posedge clk) disable iff (rst) m_axis_tvalid && !m_axis_tready |=>
               $stable(m_axis_tdata) && $stable(m_axis_tlast) && $stable(m_axis_tuser));
  a_nothing_invented: assert property (@(posedge clk) disable iff (rst) m_axis_tvalid |-> n != 6'd0);
  a_bounded: assert property (@(posedge clk) disable iff (rst) n <= 6'd32);
  a_data:    assert property (@(posedge clk) disable iff (rst)
               following && ahead == 6'd0 && m_axis_tvalid |-> m_axis_tdata == beat[7:0]);
  a_last:    assert property (@(posedge clk) disable iff (rst)
               following && ahead == 6'd0 && m_axis_tvalid |-> m_axis_tlast == beat[8]);
  a_user:    assert property (@(posedge clk) disable iff (rst)
               following && ahead == 6'd0 && m_axis_tvalid |-> m_axis_tuser == beat[9]);
  // Two registers, so a beat needs some cycles, and it needs no other beat behind it.
  a_arrives: assert property (@(posedge clk) disable iff (rst) push |-> s_eventually m_axis_tvalid);
  a_not_empty: assert property (@(posedge clk) disable iff (rst) n != 6'd0 |-> ##[0:4] m_axis_tvalid);
  a_accepts: assert property (@(posedge clk) disable iff (rst) s_axis_tvalid |-> s_eventually s_axis_tready);
  a_empty_ready: assert property (@(posedge clk) disable iff (rst) n == 6'd0 |-> ##[0:2] s_axis_tready);
  a_keep:    assert property (@(posedge clk) disable iff (rst) m_axis_tkeep == 1'b1);
  a_no_id:   assert property (@(posedge clk) disable iff (rst) m_axis_tid == 8'd0 && m_axis_tdest == 8'd0);

  c_through: cover property (@(posedge clk) disable iff (rst) pop && m_axis_tlast);
  c_stall:   cover property (@(posedge clk) disable iff (rst) s_axis_tvalid && !s_axis_tready);
endmodule

bind axis_pipeline_fifo axis_pipeline_fifo_sva u_sva (.*);
