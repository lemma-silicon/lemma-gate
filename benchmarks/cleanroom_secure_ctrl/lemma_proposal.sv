// Checker for secure_reg_alert_ctrl. It observes only the ports.
//   m_*  reference model, value in the current cycle
//   q_*  facts about the previous cycle, so q_acc marks the first response cycle
//   p_*  facts about the cycle before that
//   d1_* / d2_*  sample and register situations one / two cycles ago
module secure_reg_alert_ctrl_checker (
    input logic        clk_i,
    input logic        rst_ni,
    input logic        req_valid_i,
    input logic        req_ready_o,
    input logic        req_write_i,
    input logic [7:0]  req_addr_i,
    input logic [31:0] req_wdata_i,
    input logic        req_parity_i,
    input logic        rsp_valid_o,
    input logic        rsp_ready_i,
    input logic [31:0] rsp_rdata_o,
    input logic        rsp_error_o,
    input logic        sample_valid_i,
    input logic [15:0] sample_i,
    input logic        irq_o,
    input logic        recov_alert_o,
    input logic        fatal_alert_o
);

    localparam logic [7:0] ADDR_CTRL        = 8'h00;
    localparam logic [7:0] ADDR_THRESH_LO   = 8'h04;
    localparam logic [7:0] ADDR_THRESH_HI   = 8'h08;
    localparam logic [7:0] ADDR_REGWEN      = 8'h0C;
    localparam logic [7:0] ADDR_INTR_STATE  = 8'h10;
    localparam logic [7:0] ADDR_EVENT_COUNT = 8'h14;
    localparam logic [7:0] ADDR_FAULT_CAUSE = 8'h18;
    localparam logic [7:0] ADDR_SCRATCH     = 8'h1C;

    // ------------------------------------------------------------------
    // Reference model state
    // ------------------------------------------------------------------
    logic        m_enable, m_irq_en, m_regwen, m_intr, m_fatal;
    logic [15:0] m_lo, m_hi;
    logic [2:0]  m_count;
    logic [1:0]  m_cause;
    logic [31:0] m_scratch;
    logic        m_ev1, m_ev2;      // range event one / two cycles ago
    logic        m_second;          // a later violation of another kind happened
    logic        m_first;           // first cycle after reset

    // Request of the previous cycle, and whether it had to wait
    logic        m_wait;
    logic        w_write, w_parity;
    logic [7:0]  w_addr;
    logic [31:0] w_wdata;

    // ------------------------------------------------------------------
    // Decoding of the current cycle
    // ------------------------------------------------------------------
    logic        acc, bad_par, refused, ok_wr, ok_rd;
    logic [5:0]  why;               // one bit for each refusal rule, rule 1 is bit 0
    logic        wr_ctrl, wr_intr, wr_intr_clr;
    logic        viol_proto;
    logic [1:0]  viol_kind;         // bit 0 parity, bit 1 protocol
    logic        ev_lo, ev_hi, rng_ev;
    logic [31:0] rd_val;

    assign acc     = rst_ni && req_valid_i && req_ready_o;
    assign bad_par = ^{req_write_i, req_addr_i, req_wdata_i, req_parity_i};

    assign why[0] = bad_par;
    assign why[1] = (req_addr_i[1:0] != 2'b00);
    assign why[2] = (req_addr_i >= 8'h20);
    assign why[3] = req_write_i && ((req_addr_i == ADDR_EVENT_COUNT) ||
                                    (req_addr_i == ADDR_FAULT_CAUSE));
    assign why[4] = req_write_i && !m_regwen && ((req_addr_i == ADDR_CTRL) ||
                                                 (req_addr_i == ADDR_THRESH_LO) ||
                                                 (req_addr_i == ADDR_THRESH_HI));
    assign why[5] = req_write_i && m_fatal;

    assign refused     = (why != 6'd0);
    assign ok_wr       = acc && !refused && req_write_i;
    assign ok_rd       = acc && !refused && !req_write_i;
    assign wr_ctrl     = ok_wr && (req_addr_i == ADDR_CTRL);
    assign wr_intr     = ok_wr && (req_addr_i == ADDR_INTR_STATE);
    assign wr_intr_clr = wr_intr && req_wdata_i[0];

    assign viol_proto = m_wait && (!req_valid_i ||
                                   (req_write_i  != w_write) ||
                                   (req_addr_i   != w_addr)  ||
                                   (req_wdata_i  != w_wdata) ||
                                   (req_parity_i != w_parity));
    assign viol_kind  = {viol_proto, acc && bad_par};

    assign ev_lo  = rst_ni && sample_valid_i && m_enable && (sample_i < m_lo);
    assign ev_hi  = rst_ni && sample_valid_i && m_enable && (sample_i > m_hi);
    assign rng_ev = ev_lo || ev_hi;

    always_comb begin
        case (req_addr_i)
            ADDR_CTRL:        rd_val = {30'd0, m_irq_en, m_enable};
            ADDR_THRESH_LO:   rd_val = {16'd0, m_lo};
            ADDR_THRESH_HI:   rd_val = {16'd0, m_hi};
            ADDR_REGWEN:      rd_val = {31'd0, m_regwen};
            ADDR_INTR_STATE:  rd_val = {31'd0, m_intr};
            ADDR_EVENT_COUNT: rd_val = {29'd0, m_count};
            ADDR_FAULT_CAUSE: rd_val = {30'd0, m_cause};
            ADDR_SCRATCH:     rd_val = m_scratch;
            default:          rd_val = 32'd0;
        endcase
    end

    // ------------------------------------------------------------------
    // Reference model update
    // ------------------------------------------------------------------
    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            m_enable  <= 1'b0;
            m_irq_en  <= 1'b0;
            m_lo      <= 16'h0000;
            m_hi      <= 16'hFFFF;
            m_regwen  <= 1'b1;
            m_intr    <= 1'b0;
            m_count   <= 3'd0;
            m_cause   <= 2'b00;
            m_scratch <= 32'd0;
            m_fatal   <= 1'b0;
            m_ev1     <= 1'b0;
            m_ev2     <= 1'b0;
            m_second  <= 1'b0;
            m_first   <= 1'b1;
            m_wait    <= 1'b0;
            w_write   <= 1'b0;
            w_addr    <= 8'd0;
            w_wdata   <= 32'd0;
            w_parity  <= 1'b0;
        end else begin
            m_first  <= 1'b0;

            m_wait   <= req_valid_i && !req_ready_o;
            w_write  <= req_write_i;
            w_addr   <= req_addr_i;
            w_wdata  <= req_wdata_i;
            w_parity <= req_parity_i;

            if (wr_ctrl) begin
                m_enable <= req_wdata_i[0];
                m_irq_en <= req_wdata_i[1];
            end
            if (ok_wr && (req_addr_i == ADDR_THRESH_LO)) m_lo <= req_wdata_i[15:0];
            if (ok_wr && (req_addr_i == ADDR_THRESH_HI)) m_hi <= req_wdata_i[15:0];
            if (ok_wr && (req_addr_i == ADDR_SCRATCH))   m_scratch <= req_wdata_i;
            if (ok_wr && (req_addr_i == ADDR_REGWEN) && !req_wdata_i[0]) m_regwen <= 1'b0;

            if (rng_ev)           m_intr <= 1'b1;
            else if (wr_intr_clr) m_intr <= 1'b0;

            if (rng_ev && (m_count != 3'd7)) m_count <= m_count + 3'd1;

            m_ev1 <= rng_ev;
            m_ev2 <= m_ev1;

            if (viol_kind != 2'b00) begin
                m_fatal <= 1'b1;
                if (!m_fatal) m_cause <= viol_kind;
            end
            if (m_fatal && ((viol_kind & ~m_cause) != 2'b00)) m_second <= 1'b1;
        end
    end

    // ------------------------------------------------------------------
    // Facts about the request accepted in the previous cycle
    // ------------------------------------------------------------------
    logic        q_acc, q_write, q_regwen, q_fatal, q_proto, q_second, q_first;
    logic [7:0]  q_addr;
    logic [31:0] q_wdata, q_rdata;
    logic [5:0]  q_why;
    logic [1:0]  q_cause;
    logic        p_ok_wr, p_ref;
    logic [7:0]  p_addr;
    logic [31:0] p_wdata;
    logic        q_par, q_ref, q_ok_rd, q_ok_wr;
    logic [31:0] q_mask;

    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            q_acc    <= 1'b0;
            q_write  <= 1'b0;
            q_addr   <= 8'd0;
            q_wdata  <= 32'd0;
            q_rdata  <= 32'd0;
            q_why    <= 6'd0;
            q_regwen <= 1'b1;
            q_fatal  <= 1'b0;
            q_cause  <= 2'b00;
            q_proto  <= 1'b0;
            q_second <= 1'b0;
            q_first  <= 1'b0;
            p_ok_wr  <= 1'b0;
            p_ref    <= 1'b0;
            p_addr   <= 8'd0;
            p_wdata  <= 32'd0;
        end else begin
            q_acc    <= acc;
            q_write  <= req_write_i;
            q_addr   <= req_addr_i;
            q_wdata  <= req_wdata_i;
            q_rdata  <= ok_rd ? rd_val : 32'd0;
            q_why    <= why;
            q_regwen <= m_regwen;
            q_fatal  <= m_fatal;
            q_cause  <= m_cause;
            q_proto  <= viol_proto;
            q_second <= m_second;
            q_first  <= m_first;
            p_ok_wr  <= q_ok_wr;
            p_ref    <= q_acc && q_ref;
            p_addr   <= q_addr;
            p_wdata  <= q_wdata;
        end
    end

    assign q_par   = q_why[0];
    assign q_ref   = (q_why != 6'd0);
    assign q_ok_rd = q_acc && !q_ref && !q_write;
    assign q_ok_wr = q_acc && !q_ref && q_write;

    // Listed bits of the register that was read
    always_comb begin
        case (q_addr)
            ADDR_CTRL:        q_mask = 32'h0000_0003;
            ADDR_THRESH_LO:   q_mask = 32'h0000_FFFF;
            ADDR_THRESH_HI:   q_mask = 32'h0000_FFFF;
            ADDR_REGWEN:      q_mask = 32'h0000_0001;
            ADDR_INTR_STATE:  q_mask = 32'h0000_0001;
            ADDR_EVENT_COUNT: q_mask = 32'h0000_0007;
            ADDR_FAULT_CAUSE: q_mask = 32'h0000_0003;
            default:          q_mask = 32'hFFFF_FFFF;
        endcase
    end

    // ------------------------------------------------------------------
    // Situations one and two cycles ago
    // ------------------------------------------------------------------
    logic       d1_lo, d2_lo, d1_hi, d2_hi;
    logic       d1_novalid, d2_novalid, d1_dis, d2_dis;
    logic       d1_eqlo, d2_eqlo, d1_eqhi, d2_eqhi;
    logic       d1_evctrl, d2_evctrl;   // event with a CTRL write in its cycle or the next
    logic       d1_evclr, d2_evclr;     // event and clearing write in the same cycle
    logic       d1_clr, d2_clr;         // clearing write of a set bit, no event
    logic       d1_wr0, d2_wr0;         // write of 0 to a set bit
    logic       d1_evfatal, d2_evfatal; // event while the fatal alert is on
    logic [2:0] d1_count, d2_count;

    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            d1_lo      <= 1'b0;
            d2_lo      <= 1'b0;
            d1_hi      <= 1'b0;
            d2_hi      <= 1'b0;
            d1_novalid <= 1'b0;
            d2_novalid <= 1'b0;
            d1_dis     <= 1'b0;
            d2_dis     <= 1'b0;
            d1_eqlo    <= 1'b0;
            d2_eqlo    <= 1'b0;
            d1_eqhi    <= 1'b0;
            d2_eqhi    <= 1'b0;
            d1_evctrl  <= 1'b0;
            d2_evctrl  <= 1'b0;
            d1_evclr   <= 1'b0;
            d2_evclr   <= 1'b0;
            d1_clr     <= 1'b0;
            d2_clr     <= 1'b0;
            d1_wr0     <= 1'b0;
            d2_wr0     <= 1'b0;
            d1_evfatal <= 1'b0;
            d2_evfatal <= 1'b0;
            d1_count   <= 3'd0;
            d2_count   <= 3'd0;
        end else begin
            d1_lo      <= ev_lo;
            d2_lo      <= d1_lo;
            d1_hi      <= ev_hi;
            d2_hi      <= d1_hi;
            d1_novalid <= !sample_valid_i;
            d2_novalid <= d1_novalid;
            d1_dis     <= sample_valid_i && !m_enable;
            d2_dis     <= d1_dis;
            d1_eqlo    <= sample_valid_i && m_enable && (sample_i == m_lo) && (m_lo <= m_hi);
            d2_eqlo    <= d1_eqlo;
            d1_eqhi    <= sample_valid_i && m_enable && (sample_i == m_hi) && (m_lo <= m_hi);
            d2_eqhi    <= d1_eqhi;
            d1_evctrl  <= rng_ev && wr_ctrl;
            d2_evctrl  <= d1_evctrl || (m_ev1 && wr_ctrl);
            d1_evclr   <= rng_ev && wr_intr_clr;
            d2_evclr   <= d1_evclr;
            d1_clr     <= !rng_ev && wr_intr_clr && m_intr;
            d2_clr     <= d1_clr;
            d1_wr0     <= wr_intr && !req_wdata_i[0] && m_intr;
            d2_wr0     <= d1_wr0;
            d1_evfatal <= rng_ev && m_fatal;
            d2_evfatal <= d1_evfatal;
            d1_count   <= m_count;
            d2_count   <= d1_count;
        end
    end

    // ==================================================================
    // Reset
    // ==================================================================
    // R1
    a_rst_rsp_valid:   assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |-> (!rsp_valid_o));
    a_rst_rsp_error:   assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |-> (!rsp_error_o));
    a_rst_rsp_rdata:   assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |-> (rsp_rdata_o == 32'd0));
    a_rst_irq:         assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |-> (!irq_o));
    a_rst_recov_alert: assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |-> (!recov_alert_o));
    a_rst_fatal_alert: assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |-> (!fatal_alert_o));

    // R2
    a_rst_val_ctrl:        assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_first && (q_addr == ADDR_CTRL)) |-> (rsp_rdata_o == 32'h0000_0000));
    a_rst_val_thresh_lo:   assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_first && (q_addr == ADDR_THRESH_LO)) |-> (rsp_rdata_o == 32'h0000_0000));
    a_rst_val_thresh_hi:   assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_first && (q_addr == ADDR_THRESH_HI)) |-> (rsp_rdata_o == 32'h0000_FFFF));
    a_rst_val_regwen:      assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_first && (q_addr == ADDR_REGWEN)) |-> (rsp_rdata_o == 32'h0000_0001));
    a_rst_val_intr_state:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_first && (q_addr == ADDR_INTR_STATE)) |-> (rsp_rdata_o == 32'h0000_0000));
    a_rst_val_event_count: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_first && (q_addr == ADDR_EVENT_COUNT)) |-> (rsp_rdata_o == 32'h0000_0000));
    a_rst_val_fault_cause: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_first && (q_addr == ADDR_FAULT_CAUSE)) |-> (rsp_rdata_o == 32'h0000_0000));
    a_rst_val_scratch:     assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_first && (q_addr == ADDR_SCRATCH)) |-> (rsp_rdata_o == 32'h0000_0000));

    // R3
    a_rst_no_accept:      assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |=> (!rsp_valid_o));
    a_rst_no_irq_after:   assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |=> (!irq_o));
    a_rst_no_recov_after: assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |-> ##2 (!recov_alert_o));
    a_rst_no_fatal_after: assert property (@(posedge clk_i) disable iff (1'b0) (!rst_ni) |=> (!fatal_alert_o));

    // ==================================================================
    // Handshake
    // ==================================================================
    // R4
    a_req_ready_def: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (req_ready_o == (!rsp_valid_o || rsp_ready_i)));

    // R5
    a_accept_rsp_next:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (acc) |=> (rsp_valid_o));
    a_back_to_back_rsp: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (acc && rsp_valid_o && rsp_ready_i) |=> (rsp_valid_o));

    // R6
    a_rsp_no_spurious: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (!rsp_valid_o && !acc) |=> (!rsp_valid_o));

    // R7
    a_rsp_valid_hold: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (rsp_valid_o && !rsp_ready_i) |=> (rsp_valid_o));
    a_rsp_rdata_hold: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (rsp_valid_o && !rsp_ready_i) |=> ($stable(rsp_rdata_o)));
    a_rsp_error_hold: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (rsp_valid_o && !rsp_ready_i) |=> ($stable(rsp_error_o)));

    // R8
    a_rsp_drop_after_take: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (rsp_valid_o && rsp_ready_i && !acc) |=> (!rsp_valid_o));

    // R9
    a_no_accept_while_stalled: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (rsp_valid_o && !rsp_ready_i && req_valid_i) |-> (!req_ready_o));

    // R10
    a_idle_rdata_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (!rsp_valid_o) |-> (rsp_rdata_o == 32'd0));
    a_idle_error_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (!rsp_valid_o) |-> (!rsp_error_o));

    // ==================================================================
    // Errors and integrity
    // ==================================================================
    // R11
    a_err_parity_write: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_par && q_write) |-> (rsp_error_o));
    a_err_parity_read:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_par && !q_write) |-> (rsp_error_o));

    // R12, R13
    a_err_misaligned:   assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && (q_addr[1:0] != 2'b00)) |-> (rsp_error_o));
    a_err_out_of_range: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && (q_addr >= 8'h20)) |-> (rsp_error_o));

    // R14
    a_err_write_event_count: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && (q_addr == ADDR_EVENT_COUNT)) |-> (rsp_error_o));
    a_err_write_fault_cause: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && (q_addr == ADDR_FAULT_CAUSE)) |-> (rsp_error_o));

    // R15
    a_err_locked_ctrl:      assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && !q_regwen && (q_addr == ADDR_CTRL)) |-> (rsp_error_o));
    a_err_locked_thresh_lo: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && !q_regwen && (q_addr == ADDR_THRESH_LO)) |-> (rsp_error_o));
    a_err_locked_thresh_hi: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && !q_regwen && (q_addr == ADDR_THRESH_HI)) |-> (rsp_error_o));

    // R16
    a_err_write_after_fatal: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && q_fatal) |-> (rsp_error_o));

    // R17
    a_ok_read_no_error:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd) |-> (rsp_valid_o && !rsp_error_o));
    a_ok_write_no_error: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_wr) |-> (rsp_valid_o && !rsp_error_o));

    // R18
    a_refused_rdata_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_ref) |-> (rsp_rdata_o == 32'd0));

    // R19
    a_refused_keeps_regs: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && p_ref) |-> (rsp_rdata_o == q_rdata));

    // R20
    a_fatal_parity: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (acc && bad_par) |=> (fatal_alert_o));

    // R21
    a_fatal_proto_valid_drop: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (m_wait && !req_valid_i) |=> (fatal_alert_o));

    // R22
    a_fatal_proto_write_change:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (m_wait && req_valid_i && (req_write_i != w_write)) |=> (fatal_alert_o));
    a_fatal_proto_addr_change:   assert property (@(posedge clk_i) disable iff (!rst_ni)
        (m_wait && req_valid_i && (req_addr_i != w_addr)) |=> (fatal_alert_o));
    a_fatal_proto_wdata_change:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (m_wait && req_valid_i && (req_wdata_i != w_wdata)) |=> (fatal_alert_o));
    a_fatal_proto_parity_change: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (m_wait && req_valid_i && (req_parity_i != w_parity)) |=> (fatal_alert_o));

    // R23
    a_fatal_no_spurious: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (!fatal_alert_o && (viol_kind == 2'b00)) |=> (!fatal_alert_o));
    a_fatal_not_on_waiting_bad_parity: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (!fatal_alert_o && req_valid_i && !req_ready_o && bad_par && !viol_proto) |=> (!fatal_alert_o));

    // R24
    a_fatal_sticky: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (fatal_alert_o) |=> (fatal_alert_o));

    // R25
    a_cause_parity_only:   assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_FAULT_CAUSE) && (q_cause == 2'b01)) |-> (rsp_rdata_o == 32'h0000_0001));
    a_cause_protocol_only: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_FAULT_CAUSE) && (q_cause == 2'b10)) |-> (rsp_rdata_o == 32'h0000_0002));
    a_cause_both:          assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_FAULT_CAUSE) && (q_cause == 2'b11)) |-> (rsp_rdata_o == 32'h0000_0003));

    // R26
    a_cause_frozen: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_FAULT_CAUSE) && q_second) |-> (rsp_rdata_o == {30'd0, q_cause}));

    // R27
    a_cause_zero_before_fatal: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_FAULT_CAUSE) && !q_fatal) |-> (rsp_rdata_o == 32'd0));

    // R28
    a_proto_req_normal_rsp: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_proto && !q_fatal) |-> (rsp_error_o == q_ref));

    // ==================================================================
    // Data
    // ==================================================================
    // R29
    a_write_rdata_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_wr) |-> (rsp_rdata_o == 32'd0));

    // R30
    a_rd_ctrl:      assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_CTRL)) |-> (rsp_rdata_o == q_rdata));
    a_rd_thresh_lo: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_THRESH_LO)) |-> (rsp_rdata_o == q_rdata));
    a_rd_thresh_hi: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_THRESH_HI)) |-> (rsp_rdata_o == q_rdata));
    a_rd_scratch:   assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_SCRATCH)) |-> (rsp_rdata_o == q_rdata));

    // R31
    a_rsvd_bits_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr != ADDR_SCRATCH)) |-> ((rsp_rdata_o & ~q_mask) == 32'd0));

    // R32
    a_regwen_clear: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_REGWEN) && p_ok_wr && (p_addr == ADDR_REGWEN) && !p_wdata[0])
        |-> (rsp_rdata_o == 32'd0));
    a_regwen_write1_no_effect: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_REGWEN) && p_ok_wr && (p_addr == ADDR_REGWEN) && p_wdata[0])
        |-> (rsp_rdata_o == {31'd0, q_regwen}));
    a_rd_regwen: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_REGWEN)) |-> (rsp_rdata_o == q_rdata));

    // R33
    a_regwen_sticky_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_REGWEN) && !q_regwen) |-> (rsp_rdata_o == 32'd0));

    // R34
    a_lock_scope_regwen:     assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && !q_par && !q_regwen && !q_fatal && (q_addr == ADDR_REGWEN)) |-> (!rsp_error_o));
    a_lock_scope_intr_state: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && !q_par && !q_regwen && !q_fatal && (q_addr == ADDR_INTR_STATE)) |-> (!rsp_error_o));
    a_lock_scope_scratch:    assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && q_write && !q_par && !q_regwen && !q_fatal && (q_addr == ADDR_SCRATCH)) |-> (!rsp_error_o));

    // R35
    a_recov_below_lo: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_lo) |-> (recov_alert_o));
    a_recov_above_hi: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_hi) |-> (recov_alert_o));

    // R36
    a_recov_no_spurious:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (!m_ev2) |-> (!recov_alert_o));
    a_no_event_not_valid: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_novalid) |-> (!recov_alert_o));
    a_no_event_disabled:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_dis) |-> (!recov_alert_o));
    a_no_event_equal_lo:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_eqlo) |-> (!recov_alert_o));
    a_no_event_equal_hi:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_eqhi) |-> (!recov_alert_o));

    // R37
    a_recov_survives_ctrl_write: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_evctrl) |-> (recov_alert_o));

    // R38
    a_intr_set_on_event: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_INTR_STATE) && m_ev2) |-> (rsp_rdata_o == 32'd1));
    a_intr_event_wins:   assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_INTR_STATE) && d2_evclr) |-> (rsp_rdata_o == 32'd1));

    // R39
    a_intr_w1c:              assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_INTR_STATE) && d2_clr) |-> (rsp_rdata_o == 32'd0));
    a_intr_write0_no_effect: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_INTR_STATE) && d2_wr0) |-> (rsp_rdata_o == 32'd1));
    a_rd_intr_state:         assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_INTR_STATE)) |-> (rsp_rdata_o == q_rdata));

    // R40
    a_rd_event_count:  assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_EVENT_COUNT)) |-> (rsp_rdata_o == q_rdata));
    a_count_increment: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_EVENT_COUNT) && m_ev2 && (d2_count != 3'd7))
        |-> (rsp_rdata_o == ({29'd0, d2_count} + 32'd1)));

    // R41
    a_count_saturates: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_EVENT_COUNT) && (d2_count == 3'd7)) |-> (rsp_rdata_o == 32'd7));

    // R42
    a_irq_def: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (irq_o == (m_intr && m_irq_en)));

    // R43
    a_fatal_read_data:            assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_fatal) |-> (!rsp_error_o && (rsp_rdata_o == q_rdata)));
    a_fatal_recov_still_works:    assert property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_evfatal) |-> (recov_alert_o));
    a_fatal_event_still_recorded: assert property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && d2_evfatal && ((q_addr == ADDR_INTR_STATE) || (q_addr == ADDR_EVENT_COUNT)))
        |-> ((rsp_rdata_o == q_rdata) && (rsp_rdata_o != 32'd0)));

    // ==================================================================
    // Covers
    // ==================================================================
    // R44
    c_read_ok_nonzero: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && rsp_valid_o && !rsp_error_o && (rsp_rdata_o != 32'd0)));
    c_write_ok: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_wr && rsp_valid_o && !rsp_error_o));
    c_rsp_stalled_then_taken: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (rsp_valid_o && !rsp_ready_i) ##1 (rsp_valid_o && !rsp_ready_i) ##1 (rsp_valid_o && rsp_ready_i));
    c_back_to_back_accept: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (acc) ##1 (acc));

    // R45
    c_err_parity_only:       cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && rsp_error_o && (q_why == 6'b000001)));
    c_err_misaligned_only:   cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && rsp_error_o && (q_why == 6'b000010)));
    c_err_out_of_range_only: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && rsp_error_o && (q_why == 6'b000100)));
    c_err_read_only_only:    cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && rsp_error_o && (q_why == 6'b001000)));
    c_err_locked_only:       cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && rsp_error_o && (q_why == 6'b010000)));
    c_err_fatal_only:        cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_acc && rsp_error_o && (q_why == 6'b100000)));

    // R46
    c_write_then_read_next_cycle: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_SCRATCH) && p_ok_wr && (p_addr == ADDR_SCRATCH) &&
         (p_wdata != 32'd0) && (rsp_rdata_o == p_wdata)));

    // R47
    c_event_below_lo: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (ev_lo) ##2 (recov_alert_o));
    c_event_above_hi: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (ev_hi) ##2 (recov_alert_o));
    c_event_unsigned_msb: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (ev_hi && sample_i[15] && !m_hi[15]));
    c_sample_equal_lo: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (sample_valid_i && m_enable && (sample_i == m_lo) && (m_lo <= m_hi) && (m_lo != 16'h0000)));
    c_sample_equal_hi: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (sample_valid_i && m_enable && (sample_i == m_hi) && (m_lo <= m_hi) && (m_hi != 16'hFFFF)));

    // R48
    c_recov_single_pulse: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (!recov_alert_o) ##1 (recov_alert_o) ##1 (!recov_alert_o));
    c_recov_long_pulse: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (!recov_alert_o) ##1 (recov_alert_o) ##1 (recov_alert_o));
    c_recov_after_disable: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (rng_ev) ##1 (wr_ctrl && !req_wdata_i[0]) ##1 (recov_alert_o));

    // R49
    c_irq_rise: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (!irq_o) ##1 (irq_o));
    c_irq_cleared_by_w1c: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (irq_o && wr_intr_clr) ##1 (!irq_o));
    c_event_and_clear_same_cycle: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (rng_ev && wr_intr_clr && m_intr));

    // R50
    c_count_reads_seven: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_EVENT_COUNT) && (rsp_rdata_o == 32'd7)));
    c_event_when_saturated: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (rng_ev && (m_count == 3'd7)));
    c_count_read_with_event: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (rng_ev && ok_rd && (req_addr_i == ADDR_EVENT_COUNT)));

    // R51
    c_regwen_locked: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_REGWEN) && !rsp_error_o && (rsp_rdata_o == 32'd0)));
    c_regwen_write1_after_lock: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && (q_addr == ADDR_REGWEN) && p_ok_wr && (p_addr == ADDR_REGWEN) && p_wdata[0] &&
         (rsp_rdata_o == 32'd0)));

    // R52
    c_fatal_parity_only: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (fatal_alert_o && (m_cause == 2'b01)));
    c_fatal_protocol_only: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (fatal_alert_o && (m_cause == 2'b10)));
    c_fatal_both_same_cycle: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (fatal_alert_o && (m_cause == 2'b11)));
    c_second_violation_other_kind: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (fatal_alert_o && m_fatal && ((viol_kind & ~m_cause) != 2'b00)));

    // R53
    c_write_ok_in_violation_cycle: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_wr && q_proto && !rsp_error_o));
    c_read_ok_after_fatal: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (q_ok_rd && q_fatal && !rsp_error_o));
    c_recov_after_fatal: cover property (@(posedge clk_i) disable iff (!rst_ni)
        (d2_evfatal && recov_alert_o));

endmodule

bind secure_reg_alert_ctrl secure_reg_alert_ctrl_checker u_secure_reg_alert_ctrl_checker (
    .clk_i          (clk_i),
    .rst_ni         (rst_ni),
    .req_valid_i    (req_valid_i),
    .req_ready_o    (req_ready_o),
    .req_write_i    (req_write_i),
    .req_addr_i     (req_addr_i),
    .req_wdata_i    (req_wdata_i),
    .req_parity_i   (req_parity_i),
    .rsp_valid_o    (rsp_valid_o),
    .rsp_ready_i    (rsp_ready_i),
    .rsp_rdata_o    (rsp_rdata_o),
    .rsp_error_o    (rsp_error_o),
    .sample_valid_i (sample_valid_i),
    .sample_i       (sample_i),
    .irq_o          (irq_o),
    .recov_alert_o  (recov_alert_o),
    .fatal_alert_o  (fatal_alert_o)
);
