// Written from SPEC.txt only, before the module or the defect was looked at. See ../PROTOCOL.md.
// An Ethernet frame begins with 6 bytes of the destination, 6 of the source and 2 of the type, each
// with the most significant byte first (IEEE 802.3). The rest is payload.
module eth_axis_rx_sva (
  input logic clk, rst,
  input logic [7:0] input_axis_tdata,
  input logic input_axis_tvalid, input_axis_tready, input_axis_tlast, input_axis_tuser,
  input logic output_eth_hdr_valid, output_eth_hdr_ready,
  input logic [47:0] output_eth_dest_mac, output_eth_src_mac,
  input logic [15:0] output_eth_type,
  input logic [7:0] output_eth_payload_tdata,
  input logic output_eth_payload_tvalid, output_eth_payload_tready,
  input logic output_eth_payload_tlast, output_eth_payload_tuser,
  input logic busy, error_header_early_termination
);
  wire take = input_axis_tvalid && input_axis_tready;
  wire give = output_eth_payload_tvalid && output_eth_payload_tready;

  logic [3:0] at;           // the place of the next byte; 14 is the payload
  logic [103:0] bytes;      // the header bytes so far
  logic [111:0] header;     // the last complete header
  logic owed;               // it was not handed over yet
  wire done = take && at == 4'd13;
  always_ff @(posedge clk)
    if (rst) begin at <= 4'd0; bytes <= 104'd0; header <= 112'd0; owed <= 1'b0; end
    else begin
      if (take) at <= input_axis_tlast ? 4'd0 : (at == 4'd14 ? 4'd14 : at + 4'd1);
      if (take && at < 4'd13) bytes <= {bytes[95:0], input_axis_tdata};
      if (done) header <= {bytes, input_axis_tdata};
      if (done && !input_axis_tlast) owed <= 1'b1;
      else if (output_eth_hdr_valid && output_eth_hdr_ready) owed <= 1'b0;
    end

  // Payload bytes that are inside, in order: {user, last, data}.
  logic [9:0] q0, q1, q2, q3;
  logic [2:0] n;
  wire put = take && at == 4'd14;
  wire [9:0] fresh = {input_axis_tuser, input_axis_tlast, input_axis_tdata};
  wire [2:0] left = (give && n != 3'd0) ? n - 3'd1 : n;
  always_ff @(posedge clk)
    if (rst) begin n <= 3'd0; q0 <= '0; q1 <= '0; q2 <= '0; q3 <= '0; end
    else begin
      if (give) begin q0 <= q1; q1 <= q2; q2 <= q3; end
      n <= left + {2'd0, put && left < 3'd4};
      if (put) case (left)
        3'd0: q0 <= fresh;
        3'd1: q1 <= fresh;
        3'd2: q2 <= fresh;
        3'd3: q3 <= fresh;
        default: ;
      endcase
    end

  m_valid: assume property (@(posedge clk) disable iff (rst) input_axis_tvalid && !input_axis_tready |=> input_axis_tvalid);
  m_byte:  assume property (@(posedge clk) disable iff (rst) input_axis_tvalid && !input_axis_tready |=>
             $stable(input_axis_tdata) && $stable(input_axis_tlast) && $stable(input_axis_tuser));
  m_hdr_ready: assume property (@(posedge clk) disable iff (rst) s_eventually output_eth_hdr_ready);
  m_pay_ready: assume property (@(posedge clk) disable iff (rst) s_eventually output_eth_payload_tready);

  a_reset:     assert property (@(posedge clk) rst |=> !output_eth_hdr_valid && !output_eth_payload_tvalid);
  a_reset_status: assert property (@(posedge clk) rst |=> !busy && !error_header_early_termination);
  a_hdr_valid: assert property (@(posedge clk) disable iff (rst)
                 output_eth_hdr_valid && !output_eth_hdr_ready |=> output_eth_hdr_valid);
  a_hdr_held:  assert property (@(posedge clk) disable iff (rst) output_eth_hdr_valid && !output_eth_hdr_ready |=>
                 $stable(output_eth_dest_mac) && $stable(output_eth_src_mac) && $stable(output_eth_type));
  a_dest:      assert property (@(posedge clk) disable iff (rst) output_eth_hdr_valid |-> output_eth_dest_mac == header[111:64]);
  a_src:       assert property (@(posedge clk) disable iff (rst) output_eth_hdr_valid |-> output_eth_src_mac == header[63:16]);
  a_type:      assert property (@(posedge clk) disable iff (rst) output_eth_hdr_valid |-> output_eth_type == header[15:0]);
  a_hdr_comes: assert property (@(posedge clk) disable iff (rst) done && !input_axis_tlast |=> output_eth_hdr_valid);
  a_hdr_once:  assert property (@(posedge clk) disable iff (rst) output_eth_hdr_valid |-> owed);
  a_hdr_waits: assert property (@(posedge clk) disable iff (rst) output_eth_hdr_valid && !output_eth_hdr_ready |-> !done);

  a_pay_valid: assert property (@(posedge clk) disable iff (rst)
                 output_eth_payload_tvalid && !output_eth_payload_tready |=> output_eth_payload_tvalid);
  a_pay_held:  assert property (@(posedge clk) disable iff (rst) output_eth_payload_tvalid && !output_eth_payload_tready |=>
                 $stable(output_eth_payload_tdata) && $stable(output_eth_payload_tlast) && $stable(output_eth_payload_tuser));
  a_pay_known: assert property (@(posedge clk) disable iff (rst) output_eth_payload_tvalid |-> n != 3'd0);
  a_pay_data:  assert property (@(posedge clk) disable iff (rst) output_eth_payload_tvalid |-> output_eth_payload_tdata == q0[7:0]);
  a_pay_last:  assert property (@(posedge clk) disable iff (rst) output_eth_payload_tvalid |-> output_eth_payload_tlast == q0[8]);
  a_pay_user:  assert property (@(posedge clk) disable iff (rst)
                 output_eth_payload_tvalid && output_eth_payload_tlast |-> output_eth_payload_tuser == q0[9]);
  a_pay_room:  assert property (@(posedge clk) disable iff (rst) put |-> left < 3'd4);
  a_pay_comes: assert property (@(posedge clk) disable iff (rst) n != 3'd0 |-> ##[0:2] output_eth_payload_tvalid);

  a_early:     assert property (@(posedge clk) disable iff (rst)
                 take && input_axis_tlast && at < 4'd13 |=> error_header_early_termination);
  a_early_13:  assert property (@(posedge clk) disable iff (rst)
                 take && input_axis_tlast && at == 4'd13 |=> error_header_early_termination);
  a_no_false_error: assert property (@(posedge clk) disable iff (rst)
                 !(take && input_axis_tlast && at < 4'd14) |=> !error_header_early_termination);
  a_early_no_hdr: assert property (@(posedge clk) disable iff (rst) error_header_early_termination |-> !$rose(output_eth_hdr_valid));
  a_busy:      assert property (@(posedge clk) disable iff (rst) at != 4'd0 |-> busy);
  a_idle:      assert property (@(posedge clk) disable iff (rst) !busy |-> at == 4'd0);
  a_accepts:   assert property (@(posedge clk) disable iff (rst) input_axis_tvalid |-> s_eventually input_axis_tready);

  c_header:  cover property (@(posedge clk) disable iff (rst) output_eth_hdr_valid && output_eth_hdr_ready);
  c_payload: cover property (@(posedge clk) disable iff (rst) give && output_eth_payload_tlast);
endmodule

bind eth_axis_rx eth_axis_rx_sva u_sva (.*);
