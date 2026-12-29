// Written from SPEC.txt and the AXI4-Lite rules only, before the module or the defect was looked at.
// See ../PROTOCOL.md. Four masters are on the s_axil side and four slaves on the m_axil side. Slave j
// has the 24 bits of addresses that begin at j << 24.
module axil_interconnect_sva (
  input logic clk, rst,
  input logic [127:0] s_axil_awaddr, input logic [11:0] s_axil_awprot, input logic [3:0] s_axil_awvalid, s_axil_awready,
  input logic [127:0] s_axil_wdata, input logic [15:0] s_axil_wstrb, input logic [3:0] s_axil_wvalid, s_axil_wready,
  input logic [7:0] s_axil_bresp, input logic [3:0] s_axil_bvalid, s_axil_bready,
  input logic [127:0] s_axil_araddr, input logic [11:0] s_axil_arprot, input logic [3:0] s_axil_arvalid, s_axil_arready,
  input logic [127:0] s_axil_rdata, input logic [7:0] s_axil_rresp, input logic [3:0] s_axil_rvalid, s_axil_rready,
  input logic [127:0] m_axil_awaddr, input logic [11:0] m_axil_awprot, input logic [3:0] m_axil_awvalid, m_axil_awready,
  input logic [127:0] m_axil_wdata, input logic [15:0] m_axil_wstrb, input logic [3:0] m_axil_wvalid, m_axil_wready,
  input logic [7:0] m_axil_bresp, input logic [3:0] m_axil_bvalid, m_axil_bready,
  input logic [127:0] m_axil_araddr, input logic [11:0] m_axil_arprot, input logic [3:0] m_axil_arvalid, m_axil_arready,
  input logic [127:0] m_axil_rdata, input logic [7:0] m_axil_rresp, input logic [3:0] m_axil_rvalid, m_axil_rready
);
  wire [3:0] s_aw = s_axil_awvalid & s_axil_awready, s_w = s_axil_wvalid & s_axil_wready;
  wire [3:0] s_b = s_axil_bvalid & s_axil_bready, s_ar = s_axil_arvalid & s_axil_arready;
  wire [3:0] s_r = s_axil_rvalid & s_axil_rready;
  wire [3:0] m_aw = m_axil_awvalid & m_axil_awready, m_w = m_axil_wvalid & m_axil_wready;
  wire [3:0] m_b = m_axil_bvalid & m_axil_bready, m_ar = m_axil_arvalid & m_axil_arready;
  wire [3:0] m_r = m_axil_rvalid & m_axil_rready;

  // What each side has open. One transaction of a kind for each port.
  logic [3:0] aw_open, w_open, ar_open;      // accepted from master i, no response yet
  logic [3:0] maw_open, mw_open, mar_open;   // accepted by slave j, no response yet
  logic [31:0] aw_a, ar_a, w_d;              // of each master: address bits 31..24, and one byte of data
  logic [31:0] aw_l, ar_l;                   // address bits 7..0
  logic [11:0] aw_p, ar_p;
  logic [15:0] w_s;
  logic [31:0] r_last;                       // what a slave gave last
  logic [1:0] r_resp, b_resp;
  logic r_from, b_from;                      // and that a slave gave something for this request
  always_ff @(posedge clk)
    if (rst) begin
      aw_open <= '0; w_open <= '0; ar_open <= '0; maw_open <= '0; mw_open <= '0; mar_open <= '0;
      aw_a <= '0; ar_a <= '0; w_d <= '0; aw_l <= '0; ar_l <= '0; aw_p <= '0; ar_p <= '0; w_s <= '0;
      r_last <= '0; r_resp <= '0; b_resp <= '0; r_from <= 1'b0; b_from <= 1'b0;
    end else begin
      aw_open <= (aw_open | s_aw) & ~s_b;
      w_open <= (w_open | s_w) & ~s_b;
      ar_open <= (ar_open | s_ar) & ~s_r;
      maw_open <= (maw_open | m_aw) & ~m_b;
      mw_open <= (mw_open | m_w) & ~m_b;
      mar_open <= (mar_open | m_ar) & ~m_r;
      for (int i = 0; i < 4; i++) begin
        if (s_aw[i]) begin
          aw_a[8*i +: 8] <= s_axil_awaddr[32*i+24 +: 8];
          aw_l[8*i +: 8] <= s_axil_awaddr[32*i +: 8];
          aw_p[3*i +: 3] <= s_axil_awprot[3*i +: 3];
        end
        if (s_ar[i]) begin
          ar_a[8*i +: 8] <= s_axil_araddr[32*i+24 +: 8];
          ar_l[8*i +: 8] <= s_axil_araddr[32*i +: 8];
          ar_p[3*i +: 3] <= s_axil_arprot[3*i +: 3];
        end
        if (s_w[i]) begin
          w_d[8*i +: 8] <= s_axil_wdata[32*i +: 8];
          w_s[4*i +: 4] <= s_axil_wstrb[4*i +: 4];
        end
        if (m_r[i]) begin r_last <= m_axil_rdata[32*i +: 32]; r_resp <= m_axil_rresp[2*i +: 2]; end
        if (m_b[i]) b_resp <= m_axil_bresp[2*i +: 2];
      end
      if (|m_r) r_from <= 1'b1; else if (|s_r) r_from <= 1'b0;
      if (|m_b) b_from <= 1'b1; else if (|s_b) b_from <= 1'b0;
    end

  // Properties of single ports as vectors: a bit is 1 if the rule is broken for that port.
  logic [3:0] aw_route, ar_route, aw_source, ar_source, w_source, b_wrong, r_wrong, r_data, b_decerr, r_decerr;
  always_comb begin
    aw_route = '0; ar_route = '0; aw_source = m_axil_awvalid; ar_source = m_axil_arvalid; w_source = m_axil_wvalid;
    b_wrong = '0; r_wrong = '0; r_data = '0; b_decerr = '0; r_decerr = '0;
    for (int j = 0; j < 4; j++) begin
      aw_route[j] = m_axil_awvalid[j] && m_axil_awaddr[32*j+24 +: 8] != 8'(j);
      ar_route[j] = m_axil_arvalid[j] && m_axil_araddr[32*j+24 +: 8] != 8'(j);
      for (int i = 0; i < 4; i++) begin
        if (aw_open[i] && aw_a[8*i +: 8] == m_axil_awaddr[32*j+24 +: 8] && aw_l[8*i +: 8] == m_axil_awaddr[32*j +: 8]
            && aw_p[3*i +: 3] == m_axil_awprot[3*j +: 3]) aw_source[j] = 1'b0;
        if (s_axil_awvalid[i] && s_axil_awaddr[32*i +: 32] == m_axil_awaddr[32*j +: 32]
            && s_axil_awprot[3*i +: 3] == m_axil_awprot[3*j +: 3]) aw_source[j] = 1'b0;
        if (ar_open[i] && ar_a[8*i +: 8] == m_axil_araddr[32*j+24 +: 8] && ar_l[8*i +: 8] == m_axil_araddr[32*j +: 8]
            && ar_p[3*i +: 3] == m_axil_arprot[3*j +: 3]) ar_source[j] = 1'b0;
        if (s_axil_arvalid[i] && s_axil_araddr[32*i +: 32] == m_axil_araddr[32*j +: 32]
            && s_axil_arprot[3*i +: 3] == m_axil_arprot[3*j +: 3]) ar_source[j] = 1'b0;
        if (w_open[i] && w_d[8*i +: 8] == m_axil_wdata[32*j +: 8] && w_s[4*i +: 4] == m_axil_wstrb[4*j +: 4]) w_source[j] = 1'b0;
        if (s_axil_wvalid[i] && s_axil_wdata[32*i +: 32] == m_axil_wdata[32*j +: 32]
            && s_axil_wstrb[4*i +: 4] == m_axil_wstrb[4*j +: 4]) w_source[j] = 1'b0;
      end
      b_wrong[j] = s_axil_bvalid[j] && b_from && s_axil_bresp[2*j +: 2] != b_resp;
      r_wrong[j] = s_axil_rvalid[j] && r_from && s_axil_rresp[2*j +: 2] != r_resp;
      r_data[j] = s_axil_rvalid[j] && r_from && s_axil_rdata[32*j +: 32] != r_last;
      b_decerr[j] = s_axil_bvalid[j] && !b_from && s_axil_bresp[2*j +: 2] != 2'b11;
      r_decerr[j] = s_axil_rvalid[j] && !r_from && s_axil_rresp[2*j +: 2] != 2'b11;
    end
  end

  // Both sides hold what they offer. The masters and the slaves outside do so too.
  m_s_valid: assume property (@(posedge clk) disable iff (rst)
               ({s_axil_awvalid, s_axil_wvalid, s_axil_arvalid} & ~{s_axil_awready, s_axil_wready, s_axil_arready}) != 12'd0 |=>
               ($past({s_axil_awvalid, s_axil_wvalid, s_axil_arvalid} & ~{s_axil_awready, s_axil_wready, s_axil_arready})
                & ~{s_axil_awvalid, s_axil_wvalid, s_axil_arvalid}) == 12'd0);
  logic [3:0] aw_wait, w_wait, ar_wait, mb_wait, mr_wait, s_moved, m_moved;
  logic [127:0] awaddr_q, wdata_q, araddr_q, mrdata_q;
  logic [11:0] awprot_q, arprot_q;
  logic [15:0] wstrb_q;
  logic [7:0] mbresp_q, mrresp_q;
  always_ff @(posedge clk) begin
    aw_wait <= rst ? 4'd0 : s_axil_awvalid & ~s_axil_awready;
    w_wait <= rst ? 4'd0 : s_axil_wvalid & ~s_axil_wready;
    ar_wait <= rst ? 4'd0 : s_axil_arvalid & ~s_axil_arready;
    mb_wait <= rst ? 4'd0 : m_axil_bvalid & ~m_axil_bready;
    mr_wait <= rst ? 4'd0 : m_axil_rvalid & ~m_axil_rready;
    awaddr_q <= s_axil_awaddr; wdata_q <= s_axil_wdata; araddr_q <= s_axil_araddr; mrdata_q <= m_axil_rdata;
    awprot_q <= s_axil_awprot; arprot_q <= s_axil_arprot; wstrb_q <= s_axil_wstrb;
    mbresp_q <= m_axil_bresp; mrresp_q <= m_axil_rresp;
  end
  always_comb
    for (int i = 0; i < 4; i++) begin
      s_moved[i] = (aw_wait[i] && {s_axil_awaddr[32*i +: 32], s_axil_awprot[3*i +: 3]} != {awaddr_q[32*i +: 32], awprot_q[3*i +: 3]})
        || (w_wait[i] && {s_axil_wdata[32*i +: 32], s_axil_wstrb[4*i +: 4]} != {wdata_q[32*i +: 32], wstrb_q[4*i +: 4]})
        || (ar_wait[i] && {s_axil_araddr[32*i +: 32], s_axil_arprot[3*i +: 3]} != {araddr_q[32*i +: 32], arprot_q[3*i +: 3]});
      m_moved[i] = (mb_wait[i] && (!m_axil_bvalid[i] || m_axil_bresp[2*i +: 2] != mbresp_q[2*i +: 2]))
        || (mr_wait[i] && (!m_axil_rvalid[i] || {m_axil_rdata[32*i +: 32], m_axil_rresp[2*i +: 2]} != {mrdata_q[32*i +: 32], mrresp_q[2*i +: 2]}));
    end
  m_s_held:  assume property (@(posedge clk) disable iff (rst) s_moved == 4'd0);
  m_m_held:  assume property (@(posedge clk) disable iff (rst) m_moved == 4'd0);
  m_b_after: assume property (@(posedge clk) disable iff (rst) (m_axil_bvalid & ~(maw_open & mw_open)) == 4'd0);
  m_r_after: assume property (@(posedge clk) disable iff (rst) (m_axil_rvalid & ~mar_open) == 4'd0);
  // One open request of a kind for each master, which AXI4-Lite does not ask for.
  m_one_aw:  assume property (@(posedge clk) disable iff (rst) (s_axil_awvalid & aw_open) == 4'd0);
  m_one_w:   assume property (@(posedge clk) disable iff (rst) (s_axil_wvalid & w_open) == 4'd0);
  m_one_ar:  assume property (@(posedge clk) disable iff (rst) (s_axil_arvalid & ar_open) == 4'd0);

  a_reset:    assert property (@(posedge clk) rst |=> {s_axil_bvalid, s_axil_rvalid, m_axil_awvalid, m_axil_wvalid, m_axil_arvalid} == 20'd0);
  a_s_valid:  assert property (@(posedge clk) disable iff (rst) 1'b1 |=>
                ($past({s_axil_bvalid, s_axil_rvalid} & ~{s_axil_bready, s_axil_rready}) & ~{s_axil_bvalid, s_axil_rvalid}) == 8'd0);
  a_m_valid:  assert property (@(posedge clk) disable iff (rst) 1'b1 |=>
                ($past({m_axil_awvalid, m_axil_wvalid, m_axil_arvalid} & ~{m_axil_awready, m_axil_wready, m_axil_arready})
                 & ~{m_axil_awvalid, m_axil_wvalid, m_axil_arvalid}) == 12'd0);
  a_aw_held:  assert property (@(posedge clk) disable iff (rst) (m_axil_awvalid & ~m_axil_awready) != 4'd0 |=> $stable(m_axil_awaddr) && $stable(m_axil_awprot));
  a_w_held:   assert property (@(posedge clk) disable iff (rst) (m_axil_wvalid & ~m_axil_wready) != 4'd0 |=> $stable(m_axil_wdata) && $stable(m_axil_wstrb));
  a_ar_held:  assert property (@(posedge clk) disable iff (rst) (m_axil_arvalid & ~m_axil_arready) != 4'd0 |=> $stable(m_axil_araddr) && $stable(m_axil_arprot));
  a_b_held:   assert property (@(posedge clk) disable iff (rst) (s_axil_bvalid & ~s_axil_bready) != 4'd0 |=> $stable(s_axil_bresp));
  a_r_held:   assert property (@(posedge clk) disable iff (rst) (s_axil_rvalid & ~s_axil_rready) != 4'd0 |=> $stable(s_axil_rresp) && $stable(s_axil_rdata));
  a_aw_route: assert property (@(posedge clk) disable iff (rst) aw_route == 4'd0);
  a_ar_route: assert property (@(posedge clk) disable iff (rst) ar_route == 4'd0);
  a_aw_from:  assert property (@(posedge clk) disable iff (rst) aw_source == 4'd0);
  a_ar_from:  assert property (@(posedge clk) disable iff (rst) ar_source == 4'd0);
  a_w_from:   assert property (@(posedge clk) disable iff (rst) w_source == 4'd0);
  a_aw_one:   assert property (@(posedge clk) disable iff (rst) $onehot0(m_axil_awvalid));
  a_ar_one:   assert property (@(posedge clk) disable iff (rst) $onehot0(m_axil_arvalid));
  a_b_after:  assert property (@(posedge clk) disable iff (rst) (s_axil_bvalid & ~((aw_open | s_aw) & (w_open | s_w))) == 4'd0);
  a_r_after:  assert property (@(posedge clk) disable iff (rst) (s_axil_rvalid & ~(ar_open | s_ar)) == 4'd0);
  a_b_resp:   assert property (@(posedge clk) disable iff (rst) b_wrong == 4'd0);
  a_r_resp:   assert property (@(posedge clk) disable iff (rst) r_wrong == 4'd0);
  a_r_data:   assert property (@(posedge clk) disable iff (rst) r_data == 4'd0);
  a_b_decerr: assert property (@(posedge clk) disable iff (rst) b_decerr == 4'd0);
  a_r_decerr: assert property (@(posedge clk) disable iff (rst) r_decerr == 4'd0);
  a_r_nobody: assert property (@(posedge clk) disable iff (rst)
                $past(s_ar[0] && s_axil_araddr[31:26] != 6'd0) |-> m_axil_arvalid == 4'd0);
  a_m_b_taken: assert property (@(posedge clk) disable iff (rst) (m_axil_bready & ~m_axil_bvalid) == 4'd0 || $onehot0(m_axil_bready));

  c_write: cover property (@(posedge clk) disable iff (rst) s_b[2] && b_from);
  c_read:  cover property (@(posedge clk) disable iff (rst) s_r[1] && r_from);
  c_none:  cover property (@(posedge clk) disable iff (rst) s_r[0] && !r_from);
endmodule

bind axil_interconnect axil_interconnect_sva u_sva (.*);
