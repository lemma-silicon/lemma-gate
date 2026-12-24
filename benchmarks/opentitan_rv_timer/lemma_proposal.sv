// Checker for rv_timer. Observes ports only.
//
// Small models, each with only the state its assertions need:
//  - register model : fields that software writes
//  - s_* : mtime while no tick can change it (inactive, or step = 0), and the
//          interrupt status that follows from it
//  - y_*, l_*, u_* : running timer with a prescaler of 0 to 3, as low byte,
//          "bits 31:8 are all zero / all one" and upper half
//  - o_* : last value read from mtime while the timer is inactive
//  - m_time, m_cnt, m_is : complete model for every prescaler and value
//
// Where the specification leaves a result open, nothing is compared:
//  - m_reg_ok  : cleared by a sub-word write or a write marked as instruction fetch
//  - m_time_ok : cleared by a write to CFG0 while the timer is active
//  - m_is_x, s_isk : status open while a software clear races an expiry
module rv_timer_checker (
  input logic                            clk_i,
  input logic                            rst_ni,
  input tlul_pkg::tl_h2d_t               tl_i,
  input tlul_pkg::tl_d2h_t               tl_o,
  input prim_alert_pkg::alert_rx_t [0:0] alert_rx_i,
  input prim_alert_pkg::alert_tx_t [0:0] alert_tx_o,
  input top_racl_pkg::racl_error_log_t   racl_error_o,
  input logic                            intr_timer_expired_hart0_timer0_o
);

  // Word offsets (byte offset / 4)
  localparam logic [6:0] W_ALERT = 7'h00;
  localparam logic [6:0] W_CTRL  = 7'h01;
  localparam logic [6:0] W_IE    = 7'h40;
  localparam logic [6:0] W_IS    = 7'h41;
  localparam logic [6:0] W_IT    = 7'h42;
  localparam logic [6:0] W_CFG   = 7'h43;
  localparam logic [6:0] W_TVL   = 7'h44;
  localparam logic [6:0] W_TVU   = 7'h45;
  localparam logic [6:0] W_CMPL  = 7'h46;
  localparam logic [6:0] W_CMPU  = 7'h47;

  // Last event that decided the interrupt status
  localparam logic [2:0] C_NONE = 3'd0;
  localparam logic [2:0] C_EXP  = 3'd1;
  localparam logic [2:0] C_TEST = 3'd2;
  localparam logic [2:0] C_W1C  = 3'd3;
  localparam logic [2:0] C_CMPL = 3'd4;
  localparam logic [2:0] C_CMPU = 3'd5;

  ////////////////////////////
  // Request classification //
  ////////////////////////////

  logic        w_ack, w_dack, w_get, w_putf, w_putp, w_put, w_mapped;
  logic [6:0]  w_word;
  logic [1:0]  w_lo;
  logic [3:0]  w_need, w_lanes;
  logic [6:0]  w_cmd_intg, w_data_intg;
  logic        w_e_op, w_e_size, w_e_align, w_e_lane, w_e_full, w_e_waln;
  logic        w_e_part, w_e_addr, w_e_instr, w_e_cmd, w_e_data, w_e_wdata;
  logic        w_err, w_instr_no, w_ok_rd, w_ok_wr, w_amb_wr, w_wr, w_time_word;

  assign w_ack  = tl_i.a_valid & tl_o.a_ready;
  assign w_dack = tl_o.d_valid & tl_i.d_ready;
  assign w_get  = (tl_i.a_opcode == tlul_pkg::Get);
  assign w_putf = (tl_i.a_opcode == tlul_pkg::PutFullData);
  assign w_putp = (tl_i.a_opcode == tlul_pkg::PutPartialData);
  assign w_put  = w_putf | w_putp;
  // rv_timer has no base address parameter, so only the offset is decoded
  assign w_word = tl_i.a_address[8:2];
  assign w_lo   = tl_i.a_address[1:0];
  assign w_time_word = (w_word == W_TVL) | (w_word == W_TVU);

  // Bytes of the register, from byte 0 up to the byte of its highest field.
  // ALERT_TEST has a field in bit 31, so it is four bytes wide
  always_comb begin
    w_mapped = 1'b1;
    w_need   = 4'b1111;
    case (w_word)
      W_ALERT:                        w_need = 4'b1111;
      W_CTRL, W_IE, W_IS, W_IT:       w_need = 4'b0001;
      W_CFG:                          w_need = 4'b0111;
      W_TVL, W_TVU, W_CMPL, W_CMPU:   w_need = 4'b1111;
      default: begin
        w_mapped = 1'b0;
        w_need   = 4'b0000;
      end
    endcase
  end

  always_comb begin
    case (tl_i.a_size)
      2'd0:    w_lanes = 4'b0001 << w_lo;
      2'd1:    w_lanes = w_lo[1] ? 4'b1100 : 4'b0011;
      default: w_lanes = 4'b1111;
    endcase
  end

  assign w_cmd_intg  = tlul_pkg::get_cmd_intg(tl_i);
  assign w_data_intg = tlul_pkg::get_data_intg(tl_i.a_data);

  assign w_e_op    = !(w_get | w_put);
  assign w_e_size  = (tl_i.a_size == 2'd3);
  assign w_e_align = ((tl_i.a_size == 2'd1) & w_lo[0]) |
                     ((tl_i.a_size == 2'd2) & (w_lo != 2'd0));
  assign w_e_lane  = !w_e_size & (|(tl_i.a_mask & ~w_lanes));
  assign w_e_full  = w_putf & !w_e_size & (|(w_lanes & ~tl_i.a_mask));
  assign w_e_waln  = w_put & (w_lo != 2'd0);
  assign w_e_part  = w_put & w_mapped & (|(w_need & ~tl_i.a_mask));
  assign w_e_addr  = (w_get | w_put) & !w_mapped;
  assign w_e_instr = (tl_i.a_user.instr_type != prim_mubi_pkg::MuBi4True) &
                     (tl_i.a_user.instr_type != prim_mubi_pkg::MuBi4False);
  assign w_e_cmd   = (tl_i.a_user.cmd_intg != w_cmd_intg);
  assign w_e_data  = (tl_i.a_user.data_intg != w_data_intg);
  assign w_e_wdata = w_put & w_e_data;

  assign w_err = w_e_op | w_e_size | w_e_align | w_e_lane | w_e_full | w_e_waln |
                 w_e_part | w_e_addr | w_e_instr | w_e_cmd | w_e_wdata;

  assign w_instr_no = (tl_i.a_user.instr_type == prim_mubi_pkg::MuBi4False);
  assign w_ok_rd    = w_get & (tl_i.a_size == 2'd2) & (w_lo == 2'd0) &
                      (tl_i.a_mask == 4'hF) & w_instr_no & !w_e_cmd & !w_e_data & w_mapped;
  // Legal word write: the mask covers every byte of the register
  assign w_ok_wr    = w_put & !w_err & w_instr_no & (tl_i.a_size == 2'd2);
  assign w_amb_wr   = w_put & !w_err & !w_ok_wr;
  assign w_wr       = w_ack & w_put & !w_err & w_instr_no;

  ////////////////////
  // Register model //
  ////////////////////

  logic        m_reg_ok, m_regwen, m_active, m_ie;
  logic [11:0] m_presc;
  logic [7:0]  m_step;
  logic [63:0] m_cmp;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      m_reg_ok <= 1'b1;
      m_regwen <= 1'b1;
      m_active <= 1'b0;
      m_ie     <= 1'b0;
      m_presc  <= 12'd0;
      m_step   <= 8'd1;
      m_cmp    <= 64'hFFFF_FFFF_FFFF_FFFF;
    end else begin
      if (w_ack && w_amb_wr) m_reg_ok <= 1'b0;
      if (w_wr) begin
        case (w_word)
          W_ALERT: m_regwen <= m_regwen & tl_i.a_data[31];
          W_CTRL:  m_active <= tl_i.a_data[0];
          W_IE:    m_ie     <= tl_i.a_data[0];
          W_CFG: begin
            m_presc <= tl_i.a_data[11:0];
            m_step  <= tl_i.a_data[23:16];
          end
          W_CMPL:  m_cmp[31:0]  <= tl_i.a_data;
          W_CMPU:  m_cmp[63:32] <= tl_i.a_data;
          default: ;
        endcase
      end
    end
  end

  /////////////////////////////
  // Complete model of mtime //
  /////////////////////////////

  logic        m_time_ok;
  logic [11:0] m_cnt;
  logic [63:0] m_time;
  logic        w_tick, w_reached, w_expired, w_wrap;
  logic [64:0] w_time_n;
  logic [32:0] w_lo_sum;

  assign w_tick    = m_active & (m_cnt >= m_presc);
  assign w_time_n  = {1'b0, m_time} + {57'd0, m_step};
  assign w_lo_sum  = {1'b0, m_time[31:0]} + {25'd0, m_step};
  assign w_wrap    = w_tick & w_time_n[64];
  assign w_reached = (m_time >= m_cmp);
  assign w_expired = m_active & w_reached;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      m_time_ok <= 1'b1;
      m_cnt     <= 12'd0;
      m_time    <= 64'd0;
    end else begin
      if (w_wr && m_active && w_word == W_CFG) m_time_ok <= 1'b0;
      if (!m_active || m_cnt == m_presc) m_cnt <= 12'd0;
      else                               m_cnt <= m_cnt + 12'd1;
      // A write decides its own half, a tick in the same cycle the other one
      if (w_wr && w_word == W_TVL) m_time[31:0] <= tl_i.a_data;
      else if (w_tick)             m_time[31:0] <= w_time_n[31:0];
      if (w_wr && w_word == W_TVU) m_time[63:32] <= tl_i.a_data;
      else if (w_tick)             m_time[63:32] <= w_time_n[63:32];
    end
  end

  /////////////////////////////////////////
  // Running timer, prescaler of 0 to 3  //
  /////////////////////////////////////////

  logic        y_ok, y_tick, y_carry;
  logic [1:0]  y_cnt;
  logic [7:0]  y_lo;
  logic [8:0]  y_sum;
  logic        l_z, l_o, u_k;
  logic [31:0] u_val;

  assign y_tick  = m_active & (y_cnt == m_presc[1:0]);
  assign y_sum   = {1'b0, y_lo} + {1'b0, m_step};
  assign y_carry = y_tick & y_sum[8];

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      y_ok  <= 1'b1;
      y_cnt <= 2'd0;
      y_lo  <= 8'd0;
      l_z   <= 1'b1;
      l_o   <= 1'b0;
      u_k   <= 1'b1;
      u_val <= 32'd0;
    end else begin
      if (w_wr && w_word == W_CFG && (m_active || tl_i.a_data[11:2] != 10'd0)) y_ok <= 1'b0;
      if (!m_active || y_tick) y_cnt <= 2'd0;
      else                     y_cnt <= y_cnt + 2'd1;

      // mtime[7:0], and whether mtime[31:8] is all zero or all one
      if (w_wr && w_word == W_TVL) begin
        y_lo <= tl_i.a_data[7:0];
        l_z  <= (tl_i.a_data[31:8] == 24'd0);
        l_o  <= (tl_i.a_data[31:8] == 24'hFF_FFFF);
      end else if (y_tick) begin
        y_lo <= y_sum[7:0];
        if (y_carry) begin
          l_z <= l_o;
          l_o <= 1'b0;
        end
      end

      // mtime[63:32]: known until a carry that cannot be decided
      if (w_wr && w_word == W_TVU) begin
        u_val <= tl_i.a_data;
        u_k   <= 1'b1;
      end else if (y_carry && l_o) begin
        u_val <= u_val + 32'd1;
      end else if (y_carry && !l_z) begin
        u_k   <= 1'b0;
      end
    end
  end

  ////////////////////////////////////
  // mtime while no tick changes it //
  ////////////////////////////////////

  logic        s_k_lo, s_k_hi, s_tk, s_reach, s_exp, s_quiet, w_moving;
  logic [63:0] s_time;

  assign w_moving = m_active & (m_step != 8'd0);
  assign s_tk     = s_k_lo & s_k_hi;
  assign s_reach  = (s_time >= m_cmp);
  assign s_exp    = m_active & s_tk & s_reach;
  assign s_quiet  = !m_active | (s_tk & !s_reach);

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      s_k_lo <= 1'b1;
      s_k_hi <= 1'b1;
      s_time <= 64'd0;
    end else begin
      if (w_wr && w_word == W_TVL) s_time[31:0]  <= tl_i.a_data;
      if (w_wr && w_word == W_TVU) s_time[63:32] <= tl_i.a_data;
      if (w_moving)                     s_k_lo <= 1'b0;
      else if (w_wr && w_word == W_TVL) s_k_lo <= 1'b1;
      if (w_moving)                     s_k_hi <= 1'b0;
      else if (w_wr && w_word == W_TVU) s_k_hi <= 1'b1;
    end
  end

  //////////////////////
  // Interrupt status //
  //////////////////////

  logic       m_is, m_is_x, m_upd, m_upd_hi, s_is, s_isk;
  logic [2:0] m_cause;
  logic       w_w1c, w_w0, w_test1, w_test0, w_wr_cmp;

  assign w_w1c    = w_wr & (w_word == W_IS) & tl_i.a_data[0];
  assign w_w0     = w_wr & (w_word == W_IS) & !tl_i.a_data[0];
  assign w_test1  = w_wr & (w_word == W_IT) & tl_i.a_data[0];
  assign w_test0  = w_wr & (w_word == W_IT) & !tl_i.a_data[0];
  assign w_wr_cmp = w_wr & ((w_word == W_CMPL) | (w_word == W_CMPU));

  // From the complete model of mtime
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      m_is     <= 1'b0;
      m_is_x   <= 1'b0;
      m_upd    <= 1'b0;
      m_upd_hi <= 1'b0;
      m_cause  <= C_NONE;
    end else begin
      m_upd    <= w_wr_cmp;
      m_upd_hi <= (w_word == W_CMPU);
      if (w_w1c) begin
        m_is    <= 1'b0;
        m_is_x  <= w_expired;
        m_cause <= C_W1C;
      end else if (m_upd) begin
        m_is    <= 1'b0;
        m_is_x  <= w_expired;
        if (m_is || m_is_x) m_cause <= m_upd_hi ? C_CMPU : C_CMPL;
      end else if (w_test1 || w_expired) begin
        m_is    <= 1'b1;
        m_is_x  <= 1'b0;
        if (w_test1)              m_cause <= C_TEST;
        else if (!m_is || m_is_x) m_cause <= C_EXP;
      end
    end
  end

  // From the unchanged mtime. A status of 1 stays known when the timer runs
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      s_is  <= 1'b0;
      s_isk <= 1'b1;
    end else if (w_w1c || m_upd) begin
      s_is  <= 1'b0;
      s_isk <= s_quiet;
    end else if (w_test1 || s_exp) begin
      s_is  <= 1'b1;
      s_isk <= 1'b1;
    end else if (!s_quiet && !s_is) begin
      s_isk <= 1'b0;
    end
  end

  // History flags
  logic       m_first, m_put_seen, m_errwr, m_ie_may;
  logic       m_ticked, m_carried, m_wrapped, m_skip, m_safe, m_w0, m_t0;
  logic [1:0] m_seqc, m_seqt;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      m_first    <= 1'b1;
      m_put_seen <= 1'b0;
      m_errwr    <= 1'b0;
      m_ie_may   <= 1'b0;
      m_ticked   <= 1'b0;
      m_carried  <= 1'b0;
      m_wrapped  <= 1'b0;
      m_skip     <= 1'b0;
      m_safe     <= 1'b0;
      m_w0       <= 1'b0;
      m_t0       <= 1'b0;
      m_seqc     <= 2'd0;
      m_seqt     <= 2'd0;
    end else begin
      m_first <= 1'b0;
      if (w_ack && w_put) m_put_seen <= 1'b1;
      if (w_ack && w_put && w_err) m_errwr <= 1'b1;
      if (w_ack && w_put && !w_err && w_word == W_IE && tl_i.a_data[0]) m_ie_may <= 1'b1;
      if (w_tick) m_ticked <= 1'b1;
      if (w_tick && w_lo_sum[32]) m_carried <= 1'b1;
      if (w_wrap) m_wrapped <= 1'b1;
      if (w_wrap && !w_reached) m_skip <= 1'b1;

      // Wrap with mtimecmp = 2^64 - step: the expiry must have been recorded
      if (w_w1c || w_wr_cmp) m_safe <= 1'b0;
      else if (y_ok && y_carry && l_o && u_k && u_val == 32'hFFFF_FFFF && !m_upd &&
               m_cmp[63:8] == 56'hFF_FFFF_FFFF_FFFF && m_cmp[7:0] == (8'd0 - m_step)) begin
        m_safe <= 1'b1;
      end

      if (w_w1c || w_wr_cmp) m_w0 <= 1'b0;
      else if (w_w0 && s_is) m_w0 <= 1'b1;
      if (w_test1) m_t0 <= 1'b0;
      else if (w_test0) m_t0 <= 1'b1;

      // Documented three-write sequences while the timer is active
      if (w_wr) begin
        if (m_seqc == 2'd2 && w_word == W_CMPL)      m_seqc <= 2'd3;
        else if (m_seqc == 2'd1 && w_word == W_CMPU) m_seqc <= 2'd2;
        else if (m_active && w_word == W_CMPL && tl_i.a_data == 32'hFFFF_FFFF) m_seqc <= 2'd1;
        else                                         m_seqc <= 2'd0;
        if (m_seqt == 2'd2 && w_word == W_TVL)       m_seqt <= 2'd3;
        else if (m_seqt == 2'd1 && w_word == W_TVU)  m_seqt <= 2'd2;
        else if (m_active && w_word == W_TVL && tl_i.a_data == 32'd0) m_seqt <= 2'd1;
        else                                         m_seqt <= 2'd0;
      end
    end
  end

  // Expected read data in the cycle of acceptance
  logic [31:0] w_exp_data;
  logic        w_plain;

  always_comb begin
    w_exp_data = 32'd0;
    w_plain    = 1'b1;
    case (w_word)
      W_ALERT: w_exp_data = {m_regwen, 31'd0};
      W_CTRL:  w_exp_data = {31'd0, m_active};
      W_IE:    w_exp_data = {31'd0, m_ie};
      W_CFG:   w_exp_data = {8'd0, m_step, 4'd0, m_presc};
      W_CMPL:  w_exp_data = m_cmp[31:0];
      W_CMPU:  w_exp_data = m_cmp[63:32];
      W_TVL: begin
        w_exp_data = s_time[31:0];
        w_plain    = 1'b0;
      end
      W_TVU: begin
        w_exp_data = s_time[63:32];
        w_plain    = 1'b0;
      end
      default: begin
        w_exp_data = 32'd0;
        w_plain    = 1'b0;
      end
    endcase
  end

  /////////////////////////
  // Outstanding request //
  /////////////////////////

  logic        w_rd_ok;
  logic        p_valid, p_get, p_ok_rd, p_ok_wr, p_blank;
  logic [2:0]  p_age;
  logic [7:0]  p_src;
  logic [1:0]  p_size;
  logic [6:0]  p_word;
  logic [31:0] p_exp, p_time, p_uval;
  logic [7:0]  p_ylo;
  logic        p_e_op, p_e_size, p_e_align, p_e_lane, p_e_full, p_e_waln;
  logic        p_e_part, p_e_addr, p_e_instr, p_e_cmd, p_e_wdata;
  logic        p_put_seen, p_errwr, p_active, p_sreach, p_presc0, p_step0, p_stepgt1;
  logic        p_ticked, p_carried, p_wrapped, p_skip, p_w0, p_t0;
  logic [2:0]  p_cause;
  // What may be compared for this read
  logic        p_plain, p_st_lo, p_st_hi, p_yl, p_u, p_tl, p_tu;
  logic        p_k0, p_k1, p_mi, p_mis, p_safe;

  assign w_rd_ok = w_ok_rd & m_reg_ok;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      p_valid    <= 1'b0;
      p_age      <= 3'd0;
      p_get      <= 1'b0;
      p_ok_rd    <= 1'b0;
      p_ok_wr    <= 1'b0;
      p_blank    <= 1'b0;
      p_src      <= 8'd0;
      p_size     <= 2'd0;
      p_word     <= 7'd0;
      p_exp      <= 32'd0;
      p_time     <= 32'd0;
      p_uval     <= 32'd0;
      p_ylo      <= 8'd0;
      p_e_op     <= 1'b0;
      p_e_size   <= 1'b0;
      p_e_align  <= 1'b0;
      p_e_lane   <= 1'b0;
      p_e_full   <= 1'b0;
      p_e_waln   <= 1'b0;
      p_e_part   <= 1'b0;
      p_e_addr   <= 1'b0;
      p_e_instr  <= 1'b0;
      p_e_cmd    <= 1'b0;
      p_e_wdata  <= 1'b0;
      p_put_seen <= 1'b0;
      p_errwr    <= 1'b0;
      p_active   <= 1'b0;
      p_sreach   <= 1'b0;
      p_presc0   <= 1'b0;
      p_step0    <= 1'b0;
      p_stepgt1  <= 1'b0;
      p_ticked   <= 1'b0;
      p_carried  <= 1'b0;
      p_wrapped  <= 1'b0;
      p_skip     <= 1'b0;
      p_w0       <= 1'b0;
      p_t0       <= 1'b0;
      p_cause    <= C_NONE;
      p_plain    <= 1'b0;
      p_st_lo    <= 1'b0;
      p_st_hi    <= 1'b0;
      p_yl       <= 1'b0;
      p_u        <= 1'b0;
      p_tl       <= 1'b0;
      p_tu       <= 1'b0;
      p_k0       <= 1'b0;
      p_k1       <= 1'b0;
      p_mi       <= 1'b0;
      p_mis      <= 1'b0;
      p_safe     <= 1'b0;
    end else if (w_ack) begin
      p_valid    <= 1'b1;
      p_age      <= 3'd0;
      p_get      <= w_get;
      p_ok_rd    <= w_ok_rd;
      p_ok_wr    <= w_ok_wr;
      // Reads with an integrity fault are left out: the specification fixes
      // d_error for them, but not that the data is blanked
      p_blank    <= w_get & w_err & w_instr_no & !w_e_cmd & !w_e_data;
      p_src      <= tl_i.a_source;
      p_size     <= tl_i.a_size;
      p_word     <= w_word;
      p_exp      <= w_exp_data;
      p_time     <= (w_word == W_TVU) ? m_time[63:32] : m_time[31:0];
      p_uval     <= u_val;
      p_ylo      <= y_lo;
      p_e_op     <= w_e_op;
      p_e_size   <= w_e_size;
      p_e_align  <= w_e_align;
      p_e_lane   <= w_e_lane;
      p_e_full   <= w_e_full;
      p_e_waln   <= w_e_waln;
      p_e_part   <= w_e_part;
      p_e_addr   <= w_e_addr;
      p_e_instr  <= w_e_instr;
      p_e_cmd    <= w_e_cmd;
      p_e_wdata  <= w_e_wdata;
      p_put_seen <= m_put_seen;
      p_errwr    <= m_errwr;
      p_active   <= m_active;
      p_sreach   <= s_reach;
      p_presc0   <= (m_presc == 12'd0);
      p_step0    <= (m_step == 8'd0);
      p_stepgt1  <= (m_step > 8'd1);
      p_ticked   <= m_ticked;
      p_carried  <= m_carried;
      p_wrapped  <= m_wrapped;
      p_skip     <= m_skip;
      p_w0       <= m_w0;
      p_t0       <= m_t0;
      p_cause    <= m_cause;
      p_plain    <= w_rd_ok & w_plain;
      p_st_lo    <= w_rd_ok & (w_word == W_TVL) & s_k_lo;
      p_st_hi    <= w_rd_ok & (w_word == W_TVU) & s_k_hi;
      p_yl       <= w_rd_ok & (w_word == W_TVL) & y_ok;
      p_u        <= w_rd_ok & (w_word == W_TVU) & y_ok & u_k;
      p_tl       <= w_rd_ok & (w_word == W_TVL) & m_time_ok;
      p_tu       <= w_rd_ok & (w_word == W_TVU) & m_time_ok;
      p_k0       <= w_rd_ok & (w_word == W_IS) & s_isk & !s_is;
      p_k1       <= w_rd_ok & (w_word == W_IS) & s_isk & s_is;
      p_mi       <= w_rd_ok & (w_word == W_IS) & m_time_ok & !m_is_x;
      p_mis      <= m_is;
      p_safe     <= w_rd_ok & (w_word == W_IS) & m_safe;
    end else begin
      if (w_dack) p_valid <= 1'b0;
      if (p_valid && p_age != 3'd7) p_age <= p_age + 3'd1;
    end
  end

  // Last value read from a half of mtime while the timer is inactive
  logic        o_ok, o_hi, p_ob, p_ob_hi, p_ob_chk, w_ob;
  logic [31:0] o_val;

  assign w_ob = w_rd_ok & w_time_word & !m_active;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      o_ok     <= 1'b0;
      o_hi     <= 1'b0;
      o_val    <= 32'd0;
      p_ob     <= 1'b0;
      p_ob_hi  <= 1'b0;
      p_ob_chk <= 1'b0;
    end else begin
      if (w_ack) begin
        p_ob     <= w_ob;
        p_ob_hi  <= (w_word == W_TVU);
        p_ob_chk <= w_ob & o_ok & (o_hi == (w_word == W_TVU)) & !w_dack;
      end else if (m_active) begin
        p_ob     <= 1'b0;
      end
      if (m_active || (w_wr && w_time_word)) begin
        o_ok  <= 1'b0;
      end else if (w_dack && p_valid && p_ob) begin
        o_ok  <= 1'b1;
        o_hi  <= p_ob_hi;
        o_val <= tl_o.d_data;
      end
    end
  end

  // Response decode
  logic        w_rsp, w_rd;
  logic [31:0] w_rsvd;

  assign w_rsp = tl_o.d_valid & p_valid;
  assign w_rd  = w_rsp & p_ok_rd;

  always_comb begin
    case (p_word)
      W_ALERT:                  w_rsvd = 32'h7FFF_FFFE;
      W_CTRL, W_IE, W_IS, W_IT: w_rsvd = 32'hFFFF_FFFE;
      W_CFG:                    w_rsvd = 32'hFF00_F000;
      default:                  w_rsvd = 32'h0000_0000;
    endcase
  end

  // Handshake helpers
  logic [17:0] w_dctl, m_dctl;
  logic [31:0] m_ddata;
  logic        m_stall, m_rsp_seen, w_dctl_par;
  logic [1:0]  m_aw;
  logic [2:0]  m_ackh;
  logic [6:0]  w_rsp_intg, w_rdata_intg;

  assign w_dctl = {tl_o.d_opcode, tl_o.d_param, tl_o.d_size, tl_o.d_source, tl_o.d_sink,
                   tl_o.d_error};
  assign w_dctl_par   = ^w_dctl;
  assign w_rsp_intg   = tlul_pkg::get_rsp_intg(tl_o);
  assign w_rdata_intg = tlul_pkg::get_data_intg(tl_o.d_data);

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      m_dctl     <= 18'd0;
      m_ddata    <= 32'd0;
      m_stall    <= 1'b0;
      m_rsp_seen <= 1'b0;
      m_aw       <= 2'd0;
      m_ackh     <= 3'd0;
    end else begin
      m_dctl  <= w_dctl;
      m_ddata <= tl_o.d_data;
      m_stall <= tl_o.d_valid & !tl_i.d_ready;
      if (w_dack) m_rsp_seen <= 1'b1;
      if (!(tl_i.a_valid && tl_i.d_ready)) m_aw <= 2'd0;
      else if (m_aw != 2'd3)               m_aw <= m_aw + 2'd1;
      m_ackh <= {m_ackh[1:0], w_ack};
    end
  end

  // Interrupt output: compared when the prediction is equal in two cycles
  logic w_on, w_off_en, w_off_st;
  logic m_on, m_off_en, m_off_st, m_intr;

  assign w_on     = m_reg_ok & m_ie & s_isk & s_is;
  assign w_off_en = m_reg_ok & !m_ie;
  assign w_off_st = m_reg_ok & s_isk & !s_is;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      m_on     <= 1'b0;
      m_off_en <= 1'b0;
      m_off_st <= 1'b0;
      m_intr   <= 1'b0;
    end else begin
      m_on     <= w_on;
      m_off_en <= w_off_en;
      m_off_st <= w_off_st;
      m_intr   <= intr_timer_expired_hart0_timer0_o;
    end
  end

  // Alerts
  logic       w_rx_idle, w_rx_diff, w_fault, w_tst_wr, w_locked, w_tx_idle, w_tx_on;
  logic       m_rx_idle, m_rx_diff, m_no_ping, m_may_alert, m_bad_intg, m_lock_tst, m_hs_done;
  logic [2:0] m_fault_cnt, m_test_cnt, m_ack_low;

  assign w_rx_idle = !alert_rx_i[0].ping_p & alert_rx_i[0].ping_n &
                     !alert_rx_i[0].ack_p & alert_rx_i[0].ack_n;
  assign w_rx_diff = (alert_rx_i[0].ping_p != alert_rx_i[0].ping_n) &
                     (alert_rx_i[0].ack_p != alert_rx_i[0].ack_n);
  assign w_tx_idle = !alert_tx_o[0].alert_p & alert_tx_o[0].alert_n;
  assign w_tx_on   = alert_tx_o[0].alert_p & !alert_tx_o[0].alert_n;
  assign w_fault   = w_ack & (w_e_cmd | w_e_wdata);
  assign w_tst_wr  = w_ack & w_put & !w_err & (w_word == W_ALERT) & tl_i.a_data[0];
  assign w_locked  = m_reg_ok & !m_regwen;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      m_rx_idle   <= 1'b1;
      m_rx_diff   <= 1'b1;
      m_no_ping   <= 1'b1;
      m_may_alert <= 1'b0;
      m_bad_intg  <= 1'b0;
      m_lock_tst  <= 1'b0;
      m_hs_done   <= 1'b0;
      m_fault_cnt <= 3'd0;
      m_test_cnt  <= 3'd0;
      m_ack_low   <= 3'd0;
    end else begin
      if (!w_rx_idle) m_rx_idle <= 1'b0;
      if (!w_rx_diff) m_rx_diff <= 1'b0;
      if (alert_rx_i[0].ping_p) m_no_ping <= 1'b0;
      if (tl_i.a_valid && (w_e_cmd || w_e_data)) begin
        m_may_alert <= 1'b1;
        m_bad_intg  <= 1'b1;
      end
      if (w_tst_wr && !w_locked) m_may_alert <= 1'b1;
      if (w_tst_wr && w_ok_wr && w_locked) m_lock_tst <= 1'b1;
      if ((w_fault || m_fault_cnt != 3'd0) && m_fault_cnt != 3'd7) begin
        m_fault_cnt <= m_fault_cnt + 3'd1;
      end
      // regwen counts as it is before the write, which may also clear it
      if (((w_tst_wr && w_ok_wr && m_regwen && m_reg_ok) || m_test_cnt != 3'd0) &&
          m_test_cnt != 3'd7) begin
        m_test_cnt <= m_test_cnt + 3'd1;
      end
      if (m_fault_cnt != 3'd0 && alert_tx_o[0].alert_p && alert_rx_i[0].ack_p) begin
        m_hs_done <= 1'b1;
      end
      if (alert_rx_i[0].ack_p)     m_ack_low <= 3'd0;
      else if (m_ack_low != 3'd7)  m_ack_low <= m_ack_low + 3'd1;
    end
  end

  ///////////
  // Reset //
  ///////////

  a_reset_no_d_valid: assert property (@(posedge clk_i) disable iff (!rst_ni)
    m_first |-> !tl_o.d_valid);
  a_reset_intr_low: assert property (@(posedge clk_i) disable iff (!rst_ni)
    m_first |-> !intr_timer_expired_hart0_timer0_o);
  a_intr_low_until_enabled: assert property (@(posedge clk_i) disable iff (!rst_ni)
    !m_ie_may |-> !intr_timer_expired_hart0_timer0_o);
  a_reset_alert_idle: assert property (@(posedge clk_i) disable iff (!rst_ni)
    m_first |-> w_tx_idle);

  a_reset_val_alert_test: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_ALERT) |-> (tl_o.d_data == 32'h8000_0000));
  a_reset_val_ctrl: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_CTRL) |-> (tl_o.d_data == 32'h0));
  a_reset_val_intr_enable: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_IE) |-> (tl_o.d_data == 32'h0));
  a_reset_val_intr_state: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_IS) |-> (tl_o.d_data == 32'h0));
  a_reset_val_intr_test: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_IT) |-> (tl_o.d_data == 32'h0));
  a_reset_val_cfg0: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_CFG) |-> (tl_o.d_data == 32'h0001_0000));
  a_reset_val_timer_v_lower: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_TVL) |-> (tl_o.d_data == 32'h0));
  a_reset_val_timer_v_upper: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_TVU) |-> (tl_o.d_data == 32'h0));
  a_reset_val_compare_lower: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_CMPL) |-> (tl_o.d_data == 32'hFFFF_FFFF));
  a_reset_val_compare_upper: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && !p_put_seen && p_word == W_CMPU) |-> (tl_o.d_data == 32'hFFFF_FFFF));

  ///////////////
  // Handshake //
  ///////////////

  a_d_valid_held: assert property (@(posedge clk_i) disable iff (!rst_ni)
    m_stall |-> tl_o.d_valid);
  a_d_payload_stable: assert property (@(posedge clk_i) disable iff (!rst_ni)
    m_stall |-> (w_dctl == m_dctl));
  a_d_data_stable: assert property (@(posedge clk_i) disable iff (!rst_ni)
    m_stall |-> (tl_o.d_data == m_ddata));
  // d_user is a function of the fields above, so it is stable with them
  a_d_user_stable: assert property (@(posedge clk_i) disable iff (!rst_ni)
    m_stall |-> ((tl_o.d_user.rsp_intg == w_rsp_intg) &&
                 (tl_o.d_user.data_intg == w_rdata_intg)));
  a_rsp_has_req: assert property (@(posedge clk_i) disable iff (!rst_ni)
    tl_o.d_valid |-> p_valid);
  a_rsp_source_match: assert property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp |-> (tl_o.d_source == p_src));
  a_rsp_size_match: assert property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp |-> (tl_o.d_size == p_size));
  a_rsp_opcode_get: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_get) |-> (tl_o.d_opcode == tlul_pkg::AccessAckData));
  a_rsp_opcode_put: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && !p_get) |-> (tl_o.d_opcode == tlul_pkg::AccessAck));
  a_d_param_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
    tl_o.d_valid |-> (tl_o.d_param == 3'd0));
  // An X makes both comparisons X, and the property fails in 4-state tools
  a_ready_valid_known: assert property (@(posedge clk_i) disable iff (!rst_ni)
    ((tl_o.a_ready == 1'b0) || (tl_o.a_ready == 1'b1)) &&
    ((tl_o.d_valid == 1'b0) || (tl_o.d_valid == 1'b1)));
  a_d_payload_known: assert property (@(posedge clk_i) disable iff (!rst_ni)
    tl_o.d_valid |-> ((w_dctl_par == 1'b0) || (w_dctl_par == 1'b1)));

  ///////////////////////
  // Errors, integrity //
  ///////////////////////

  a_err_bad_opcode: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_op) |-> tl_o.d_error);
  a_err_size_too_big: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_size) |-> tl_o.d_error);
  a_err_addr_misaligned: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_align) |-> tl_o.d_error);
  a_err_mask_inactive_lane: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_lane) |-> tl_o.d_error);
  a_err_putfull_mask_incomplete: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_full) |-> tl_o.d_error);
  a_err_write_not_word_aligned: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_waln) |-> tl_o.d_error);
  a_err_write_partial_reg: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_part) |-> tl_o.d_error);
  a_err_unmapped_addr: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_addr) |-> tl_o.d_error);
  a_err_bad_instr_type: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_instr) |-> tl_o.d_error);
  a_err_cmd_intg: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_cmd) |-> tl_o.d_error);
  a_err_data_intg: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_e_wdata) |-> tl_o.d_error);
  a_no_err_legal_read: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_ok_rd) |-> !tl_o.d_error);
  // Includes partial writes whose mask covers every byte of the register
  a_no_err_legal_write: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_ok_wr) |-> !tl_o.d_error);
  a_err_write_no_effect: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_errwr && (p_plain || p_st_lo || p_st_hi)) |-> (tl_o.d_data == p_exp));
  a_err_read_data_blanked: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_blank) |-> (tl_o.d_data == tlul_pkg::DataWhenError));
  a_rsp_intg_correct: assert property (@(posedge clk_i) disable iff (!rst_ni)
    tl_o.d_valid |-> (tl_o.d_user.rsp_intg == w_rsp_intg));
  a_rsp_data_intg_correct: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_get) |-> (tl_o.d_user.data_intg == w_rdata_intg));

  a_intg_fault_raises_alert: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (m_rx_idle && m_fault_cnt >= 3'd3) |-> w_tx_on);
  a_fatal_alert_persists: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (m_rx_diff && m_no_ping && m_hs_done && m_ack_low == 3'd7) |-> w_tx_on);
  a_no_spurious_alert: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (m_rx_idle && !m_may_alert) |-> w_tx_idle);
  a_alert_tx_differential: assert property (@(posedge clk_i) disable iff (!rst_ni)
    m_rx_diff |-> (alert_tx_o[0].alert_p != alert_tx_o[0].alert_n));
  a_alert_test_raises_alert: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (m_rx_idle && m_test_cnt >= 3'd4) |-> w_tx_on);
  a_alert_regwen_sticky_low: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_plain && p_put_seen && p_word == W_ALERT) |->
    (tl_o.d_data[31] == p_exp[31]));
  a_alert_test_locked: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (m_rx_idle && m_lock_tst && !m_may_alert) |-> w_tx_idle);

  // These hold for the default parameter EnableRacl = 0: no access is denied,
  // so there is no error, no overflow and no logged requester
  a_racl_disabled_no_error: assert property (@(posedge clk_i) disable iff (!rst_ni)
    !racl_error_o.valid);
  a_racl_disabled_no_overflow: assert property (@(posedge clk_i) disable iff (!rst_ni)
    !racl_error_o.overflow);
  a_racl_disabled_role_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
    racl_error_o.racl_role == '0);
  a_racl_disabled_requester_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (racl_error_o.ctn_uid == '0) && !racl_error_o.read_access);

  ///////////////////
  // Register data //
  ///////////////////

  a_rw_ctrl: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_plain && p_put_seen && p_word == W_CTRL) |-> (tl_o.d_data == p_exp));
  a_rw_intr_enable: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_plain && p_put_seen && p_word == W_IE) |-> (tl_o.d_data == p_exp));
  a_rw_cfg0: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_plain && p_put_seen && p_word == W_CFG) |-> (tl_o.d_data == p_exp));
  a_rw_compare_lower: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_plain && p_put_seen && p_word == W_CMPL) |-> (tl_o.d_data == p_exp));
  a_rw_compare_upper: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_plain && p_put_seen && p_word == W_CMPU) |-> (tl_o.d_data == p_exp));
  a_reserved_bits_read_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
    w_rd |-> ((tl_o.d_data & w_rsvd) == 32'd0));
  a_wo_fields_read_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rd && (p_word == W_ALERT || p_word == W_IT)) |-> !tl_o.d_data[0]);

  ///////////
  // mtime //
  ///////////

  // No tick can have changed the value since software wrote it
  a_mtime_write_lower: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_st_lo) |-> (tl_o.d_data == p_exp));
  a_mtime_write_upper: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_st_hi) |-> (tl_o.d_data == p_exp));
  a_mtime_step_zero_holds: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && (p_st_lo || p_st_hi) && p_active && p_step0) |-> (tl_o.d_data == p_exp));
  // Two reads of the same half, timer inactive and no write in between
  a_mtime_hold_inactive: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_ob_chk) |-> (tl_o.d_data == o_val));

  // Running timer with a prescaler of 0 to 3
  a_tick_every_cycle_prescale0: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_yl && p_active && p_presc0) |-> (tl_o.d_data[7:0] == p_ylo));
  a_tick_period: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_yl && p_active && !p_presc0) |-> (tl_o.d_data[7:0] == p_ylo));
  a_mtime_carry_to_upper: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_u) |-> (tl_o.d_data == p_uval));

  // Every prescaler and every value
  a_mtime_step_add: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_tl) |-> (tl_o.d_data[7:0] == p_time[7:0]));
  a_mtime_lower_all: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_tl) |-> (tl_o.d_data == p_time));
  a_mtime_upper_all: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_tu) |-> (tl_o.d_data == p_time));

  ///////////////
  // Interrupt //
  ///////////////

  a_expiry_sets_intr_state: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k1 && p_cause == C_EXP) |-> tl_o.d_data[0]);
  a_intr_state_only_on_cause: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k0) |-> !tl_o.d_data[0]);
  a_inactive_no_expiry: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k0 && !p_active && p_sreach) |-> !tl_o.d_data[0]);
  a_intr_state_sticky: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k1) |-> tl_o.d_data[0]);
  a_intr_state_w0_no_effect: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k1 && p_w0) |-> tl_o.d_data[0]);
  a_intr_state_w1c: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k0 && p_cause == C_W1C) |-> !tl_o.d_data[0]);
  a_compare_lower_write_clears: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k0 && p_cause == C_CMPL) |-> !tl_o.d_data[0]);
  a_compare_upper_write_clears: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k0 && p_cause == C_CMPU) |-> !tl_o.d_data[0]);
  a_intr_test_sets_state: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k1 && p_cause == C_TEST) |-> tl_o.d_data[0]);
  a_intr_test_zero_no_effect: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_k0 && p_t0) |-> !tl_o.d_data[0]);
  a_wrap_safe_compare_expires: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_safe) |-> tl_o.d_data[0]);
  // Every running timer
  a_intr_state_all: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_rsp && p_mi) |-> (tl_o.d_data[0] == p_mis));

  a_intr_out_when_enabled: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_on && m_on) |-> intr_timer_expired_hart0_timer0_o);
  a_intr_out_low_when_disabled: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_off_en && m_off_en) |-> !intr_timer_expired_hart0_timer0_o);
  a_intr_out_low_when_no_state: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (w_off_st && m_off_st) |-> !intr_timer_expired_hart0_timer0_o);

  //////////////
  // Progress //
  //////////////

  a_req_eventually_rsp: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (p_valid && p_age >= 3'd2) |-> tl_o.d_valid);
  a_req_eventually_accepted: assert property (@(posedge clk_i) disable iff (!rst_ni)
    (m_aw == 2'd3 && tl_i.a_valid && tl_i.d_ready) |-> (tl_o.a_ready || (m_ackh != 3'd0)));

  ////////////
  // Covers //
  ////////////

  c_read_ok: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rd && w_dack && !tl_o.d_error);
  c_write_ok: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_ok_wr && w_dack && !tl_o.d_error);
  c_error_rsp: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && w_dack && tl_o.d_error);
  c_rsp_backpressure: cover property (@(posedge clk_i) disable iff (!rst_ni)
    m_stall && w_dack);
  c_two_transactions: cover property (@(posedge clk_i) disable iff (!rst_ni)
    m_rsp_seen && w_dack);

  c_tick_prescaled: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_tl && p_active && !p_presc0 && p_ticked && tl_o.d_data != 32'd0);
  c_tick_step_gt1: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_tl && p_ticked && p_stepgt1 && tl_o.d_data != 32'd0);
  c_mtime_carry: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_tu && p_carried && tl_o.d_data != 32'd0);
  c_mtime_wrap: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_tu && p_wrapped && tl_o.d_data == 32'd0);

  c_intr_from_expiry: cover property (@(posedge clk_i) disable iff (!rst_ni)
    intr_timer_expired_hart0_timer0_o && !m_intr && w_on && m_cause == C_EXP);
  c_intr_from_test: cover property (@(posedge clk_i) disable iff (!rst_ni)
    intr_timer_expired_hart0_timer0_o && !m_intr && w_on && m_cause == C_TEST);
  c_intr_cleared_w1c: cover property (@(posedge clk_i) disable iff (!rst_ni)
    !intr_timer_expired_hart0_timer0_o && m_intr && w_off_st && m_ie && m_cause == C_W1C);
  c_intr_cleared_compare: cover property (@(posedge clk_i) disable iff (!rst_ni)
    !intr_timer_expired_hart0_timer0_o && m_intr && w_off_st && m_ie &&
    (m_cause == C_CMPL || m_cause == C_CMPU));
  c_wrap_skips_compare: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_mi && p_skip && p_stepgt1 && p_cause == C_NONE && !tl_o.d_data[0]);

  c_compare_update_sequence: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_ok_wr && !tl_o.d_error && m_active && m_seqc == 2'd3);
  c_mtime_set_sequence: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_ok_wr && !tl_o.d_error && m_active && m_seqt == 2'd3);

  c_alert_from_intg_fault: cover property (@(posedge clk_i) disable iff (!rst_ni)
    m_rx_idle && m_fault_cnt != 3'd0 && m_test_cnt == 3'd0 && w_tx_on);
  c_alert_from_test: cover property (@(posedge clk_i) disable iff (!rst_ni)
    m_rx_idle && m_test_cnt != 3'd0 && !m_bad_intg && w_tx_on);
  c_alert_test_locked: cover property (@(posedge clk_i) disable iff (!rst_ni)
    w_rsp && p_plain && p_word == W_ALERT && !tl_o.d_error && !tl_o.d_data[31]);

endmodule

bind rv_timer rv_timer_checker u_rv_timer_checker (
  .clk_i                             (clk_i),
  .rst_ni                            (rst_ni),
  .tl_i                              (tl_i),
  .tl_o                              (tl_o),
  .alert_rx_i                        (alert_rx_i),
  .alert_tx_o                        (alert_tx_o),
  .racl_error_o                      (racl_error_o),
  .intr_timer_expired_hart0_timer0_o (intr_timer_expired_hart0_timer0_o)
);
