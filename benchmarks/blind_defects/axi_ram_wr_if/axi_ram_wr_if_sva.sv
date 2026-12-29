// Written from SPEC.txt and the AXI4 rules only, before the module or the defect was looked at. See
// ../PROTOCOL.md.
module axi_ram_wr_if_sva (
  input logic clk, rst,
  input logic [7:0] s_axi_awid, input logic [15:0] s_axi_awaddr, input logic [7:0] s_axi_awlen,
  input logic [2:0] s_axi_awsize, input logic [1:0] s_axi_awburst, input logic s_axi_awlock,
  input logic [3:0] s_axi_awcache, input logic [2:0] s_axi_awprot,
  input logic [3:0] s_axi_awqos, s_axi_awregion, input logic [0:0] s_axi_awuser,
  input logic s_axi_awvalid, s_axi_awready,
  input logic [31:0] s_axi_wdata, input logic [3:0] s_axi_wstrb, input logic s_axi_wlast,
  input logic [0:0] s_axi_wuser, input logic s_axi_wvalid, s_axi_wready,
  input logic [7:0] s_axi_bid, input logic [1:0] s_axi_bresp, input logic [0:0] s_axi_buser,
  input logic s_axi_bvalid, s_axi_bready,
  input logic [7:0] ram_wr_cmd_id, input logic [15:0] ram_wr_cmd_addr, input logic ram_wr_cmd_lock,
  input logic [3:0] ram_wr_cmd_cache, input logic [2:0] ram_wr_cmd_prot,
  input logic [3:0] ram_wr_cmd_qos, ram_wr_cmd_region, input logic [0:0] ram_wr_cmd_auser,
  input logic [31:0] ram_wr_cmd_data, input logic [3:0] ram_wr_cmd_strb, input logic [0:0] ram_wr_cmd_user,
  input logic ram_wr_cmd_en, ram_wr_cmd_last, ram_wr_cmd_ready
);
  wire aw = s_axi_awvalid && s_axi_awready;
  wire w = s_axi_wvalid && s_axi_wready;
  wire b = s_axi_bvalid && s_axi_bready;
  wire cmd = ram_wr_cmd_en && ram_wr_cmd_ready;

  // ---- The master: it sends the data of a burst with or after its address, as many beats as awlen
  // says, and the last one has wlast.
  logic [7:0] len0, len1, len2, len3, beat;
  logic [2:0] open;  // bursts with an address and without their last beat
  wire [7:0] len_now = open == 3'd0 ? s_axi_awlen : len0;
  wire end_w = w && s_axi_wlast;
  wire [2:0] stay = (end_w && open != 3'd0) ? open - 3'd1 : open;
  always_ff @(posedge clk)
    if (rst) begin open <= 3'd0; beat <= 8'd0; len0 <= '0; len1 <= '0; len2 <= '0; len3 <= '0; end
    else begin
      if (w) beat <= s_axi_wlast ? 8'd0 : beat + 8'd1;
      if (end_w && open != 3'd0) begin len0 <= len1; len1 <= len2; len2 <= len3; end
      if (aw && !(open == 3'd0 && end_w)) begin
        open <= stay + 3'd1;
        case (stay)
          3'd0: len0 <= s_axi_awlen;
          3'd1: len1 <= s_axi_awlen;
          3'd2: len2 <= s_axi_awlen;
          default: len3 <= s_axi_awlen;
        endcase
      end else open <= stay;
    end
  m_aw:   assume property (@(posedge clk) disable iff (rst) s_axi_awvalid && !s_axi_awready |=> s_axi_awvalid);
  m_aw_held: assume property (@(posedge clk) disable iff (rst) s_axi_awvalid && !s_axi_awready |=>
            $stable(s_axi_awid) && $stable(s_axi_awaddr) && $stable(s_axi_awlen) && $stable(s_axi_awsize)
            && $stable(s_axi_awburst) && $stable(s_axi_awlock) && $stable(s_axi_awcache)
            && $stable(s_axi_awprot) && $stable(s_axi_awqos) && $stable(s_axi_awregion));
  m_w:    assume property (@(posedge clk) disable iff (rst) s_axi_wvalid && !s_axi_wready |=> s_axi_wvalid);
  m_w_held: assume property (@(posedge clk) disable iff (rst) s_axi_wvalid && !s_axi_wready |=>
            $stable(s_axi_wdata) && $stable(s_axi_wstrb) && $stable(s_axi_wlast));
  m_w_after: assume property (@(posedge clk) disable iff (rst) s_axi_wvalid |-> open != 3'd0 || s_axi_awvalid);
  m_wlast: assume property (@(posedge clk) disable iff (rst) s_axi_wvalid |-> s_axi_wlast == (beat == len_now));
  m_size: assume property (@(posedge clk) disable iff (rst) s_axi_awvalid |-> s_axi_awsize <= 3'd2);
  m_burst: assume property (@(posedge clk) disable iff (rst) s_axi_awvalid |-> s_axi_awburst != 2'd3);
  m_bready: assume property (@(posedge clk) disable iff (rst) s_eventually s_axi_bready);
  m_ram:  assume property (@(posedge clk) disable iff (rst) s_eventually ram_wr_cmd_ready);

  // ---- One beat of the data channel. WUSER_ENABLE is 0, so wuser is a free input that may choose it.
  logic [5:0] beats, ahead;
  logic following;
  logic [36:0] seen;
  wire [5:0] beats_left = beats - {5'd0, cmd && beats != 6'd0};
  wire now = w && beats == 6'd0;  // a beat may pass in the same cycle
  always_ff @(posedge clk)
    if (rst) begin beats <= 6'd0; ahead <= 6'd0; following <= 1'b0; seen <= '0; end
    else begin
      beats <= beats + {5'd0, w} - {5'd0, cmd};
      if (!following) begin
        if (w && s_axi_wuser[0] && !(beats == 6'd0 && cmd)) begin
          following <= 1'b1;
          ahead <= beats_left;
          seen <= {s_axi_wlast, s_axi_wstrb, s_axi_wdata};
        end
      end else if (cmd) begin
        if (ahead == 6'd0) following <= 1'b0; else ahead <= ahead - 6'd1;
      end
    end
  wire check_now = cmd && now;
  wire check_seen = cmd && following && ahead == 6'd0;

  // ---- One burst, chosen by awuser in the same way.
  logic [3:0] bursts, prior;       // with an address, and with commands to come
  logic tracked;
  logic [7:0] t_id, t_len, t_beat;
  logic [15:0] t_addr;
  logic [2:0] t_size;
  logic [1:0] t_burst;
  logic [15:0] t_rest;
  wire end_cmd = cmd && ram_wr_cmd_last;
  wire my_cmd = cmd && tracked && prior == 4'd0;
  always_ff @(posedge clk)
    if (rst) begin
      bursts <= 4'd0; prior <= 4'd0; tracked <= 1'b0; t_beat <= 8'd0;
      {t_id, t_len, t_addr, t_size, t_burst, t_rest} <= '0;
    end else begin
      bursts <= bursts + {3'd0, aw} - {3'd0, end_cmd};
      if (!tracked) begin
        if (aw && s_axi_awuser[0] && !(bursts == 4'd0 && cmd)) begin
          tracked <= 1'b1;
          prior <= bursts - {3'd0, end_cmd};
          t_beat <= 8'd0;
          {t_id, t_len, t_addr, t_size, t_burst} <= {s_axi_awid, s_axi_awlen, s_axi_awaddr, s_axi_awsize, s_axi_awburst};
          t_rest <= {s_axi_awlock, s_axi_awcache, s_axi_awprot, s_axi_awqos, s_axi_awregion};
        end
      end else if (my_cmd) begin
        t_beat <= t_beat + 8'd1;
        if (ram_wr_cmd_last) tracked <= 1'b0;
      end else if (end_cmd) prior <= prior - 4'd1;
    end
  wire [15:0] t_unit = t_addr >> t_size;
  wire [15:0] t_want = t_burst == 2'd1 ? t_unit + {8'd0, t_beat} : t_unit;

  // ---- Responses: how many bursts have all their data in the RAM, and no response yet.
  logic [3:0] ready_for_b;
  always_ff @(posedge clk)
    if (rst) ready_for_b <= 4'd0;
    else ready_for_b <= ready_for_b + {3'd0, end_cmd} - {3'd0, b};
  logic [3:0] unanswered, b_before;  // bursts without a response; those before the one that is followed
  logic b_tracked;
  logic [7:0] b_id;
  always_ff @(posedge clk)
    if (rst) begin unanswered <= 4'd0; b_before <= 4'd0; b_tracked <= 1'b0; b_id <= 8'd0; end
    else begin
      unanswered <= unanswered + {3'd0, aw} - {3'd0, b};
      if (!b_tracked) begin
        if (aw && s_axi_awuser[0]) begin
          b_tracked <= 1'b1; b_id <= s_axi_awid; b_before <= unanswered - {3'd0, b};
        end
      end else if (b) begin
        if (b_before == 4'd0) b_tracked <= 1'b0; else b_before <= b_before - 4'd1;
      end
    end

  a_reset:   assert property (@(posedge clk) rst |=> !s_axi_bvalid && !ram_wr_cmd_en);
  a_bvalid:  assert property (@(posedge clk) disable iff (rst) s_axi_bvalid && !s_axi_bready |=> s_axi_bvalid);
  a_bheld:   assert property (@(posedge clk) disable iff (rst) s_axi_bvalid && !s_axi_bready |=> $stable(s_axi_bid) && $stable(s_axi_bresp));
  a_okay:    assert property (@(posedge clk) disable iff (rst) s_axi_bvalid |-> s_axi_bresp == 2'b00);
  a_buser:   assert property (@(posedge clk) disable iff (rst) s_axi_buser == 1'b0);
  a_cmd_en:  assert property (@(posedge clk) disable iff (rst) ram_wr_cmd_en && !ram_wr_cmd_ready |=> ram_wr_cmd_en);
  a_cmd_held: assert property (@(posedge clk) disable iff (rst) ram_wr_cmd_en && !ram_wr_cmd_ready |=>
               $stable(ram_wr_cmd_addr) && $stable(ram_wr_cmd_data) && $stable(ram_wr_cmd_strb)
               && $stable(ram_wr_cmd_id) && $stable(ram_wr_cmd_last));
  a_cmd_has_beat: assert property (@(posedge clk) disable iff (rst) cmd |-> beats != 6'd0 || w);
  a_cmd_has_burst: assert property (@(posedge clk) disable iff (rst) ram_wr_cmd_en |-> bursts != 4'd0);
  a_data_now:  assert property (@(posedge clk) disable iff (rst)
                 check_now |-> ram_wr_cmd_data == s_axi_wdata && ram_wr_cmd_strb == s_axi_wstrb);
  a_last_now:  assert property (@(posedge clk) disable iff (rst) check_now |-> ram_wr_cmd_last == s_axi_wlast);
  a_data:      assert property (@(posedge clk) disable iff (rst)
                 check_seen |-> ram_wr_cmd_data == seen[31:0] && ram_wr_cmd_strb == seen[35:32]);
  a_last:      assert property (@(posedge clk) disable iff (rst) check_seen |-> ram_wr_cmd_last == seen[36]);
  a_id:        assert property (@(posedge clk) disable iff (rst) my_cmd |-> ram_wr_cmd_id == t_id);
  a_first_addr: assert property (@(posedge clk) disable iff (rst) my_cmd && t_beat == 8'd0 |-> ram_wr_cmd_addr == t_addr);
  a_addr:      assert property (@(posedge clk) disable iff (rst)
                 my_cmd && t_burst != 2'd2 |-> (ram_wr_cmd_addr >> t_size) == t_want);
  a_attributes: assert property (@(posedge clk) disable iff (rst) my_cmd |->
                 {ram_wr_cmd_lock, ram_wr_cmd_cache, ram_wr_cmd_prot, ram_wr_cmd_qos, ram_wr_cmd_region} == t_rest);
  a_length:    assert property (@(posedge clk) disable iff (rst) my_cmd |-> ram_wr_cmd_last == (t_beat == t_len));
  a_user:      assert property (@(posedge clk) disable iff (rst) ram_wr_cmd_auser == 1'b0 && ram_wr_cmd_user == 1'b0);
  a_b_after:   assert property (@(posedge clk) disable iff (rst) s_axi_bvalid |-> ready_for_b != 4'd0);
  a_b_known:   assert property (@(posedge clk) disable iff (rst) s_axi_bvalid |-> unanswered != 4'd0);
  a_bid:       assert property (@(posedge clk) disable iff (rst) s_axi_bvalid && b_tracked && b_before == 4'd0 |-> s_axi_bid == b_id);
  a_b_comes:   assert property (@(posedge clk) disable iff (rst) end_cmd |-> s_eventually s_axi_bvalid);
  a_w_accepts: assert property (@(posedge clk) disable iff (rst) s_axi_wvalid |-> s_eventually s_axi_wready);
  a_few_bursts: assert property (@(posedge clk) disable iff (rst) open <= 3'd4 && unanswered <= 4'd8);

  c_burst:    cover property (@(posedge clk) disable iff (rst) my_cmd && t_beat == 8'd1 && ram_wr_cmd_last);
  c_response: cover property (@(posedge clk) disable iff (rst) b);
endmodule

bind axi_ram_wr_if axi_ram_wr_if_sva u_sva (.*);
