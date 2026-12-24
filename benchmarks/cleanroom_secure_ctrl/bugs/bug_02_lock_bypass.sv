// SPDX-License-Identifier: MIT
//
// DEFECTIVE on purpose, for the bug hunt of this benchmark.
// A write to THRESH_HI is refused with an error while REGWEN is 0, but it still takes effect.

module secure_reg_alert_ctrl (
    // Clock and asynchronous reset, active low
    input  logic        clk_i,
    input  logic        rst_ni,

    // Register bus: request
    input  logic        req_valid_i,
    output logic        req_ready_o,
    input  logic        req_write_i,
    input  logic [7:0]  req_addr_i,
    input  logic [31:0] req_wdata_i,
    input  logic        req_parity_i,

    // Register bus: response
    output logic        rsp_valid_o,
    input  logic        rsp_ready_i,
    output logic [31:0] rsp_rdata_o,
    output logic        rsp_error_o,

    // Samples for the range monitor
    input  logic        sample_valid_i,
    input  logic [15:0] sample_i,

    // Interrupt and alerts
    output logic        irq_o,
    output logic        recov_alert_o,
    output logic        fatal_alert_o
);

  // ---------------------------------------------------------------------------
  // Address map
  // ---------------------------------------------------------------------------

  localparam logic [7:0] AddrCtrl       = 8'h00;
  localparam logic [7:0] AddrThreshLo   = 8'h04;
  localparam logic [7:0] AddrThreshHi   = 8'h08;
  localparam logic [7:0] AddrRegwen     = 8'h0C;
  localparam logic [7:0] AddrIntrState  = 8'h10;
  localparam logic [7:0] AddrEventCount = 8'h14;
  localparam logic [7:0] AddrFaultCause = 8'h18;
  localparam logic [7:0] AddrScratch    = 8'h1C;
  localparam logic [7:0] AddrEnd        = 8'h20;

  localparam logic [15:0] ThreshLoReset = 16'h0000;
  localparam logic [15:0] ThreshHiReset = 16'hFFFF;

  localparam logic [2:0] EventCountMax = 3'd7;

  // ---------------------------------------------------------------------------
  // State
  // ---------------------------------------------------------------------------

  // Configuration
  logic        enable_q;
  logic        irq_en_q;
  logic [15:0] thresh_lo_q;
  logic [15:0] thresh_hi_q;
  logic        regwen_q;
  logic [31:0] scratch_q;

  // Status
  logic        intr_state_q;
  logic [2:0]  event_count_q;
  logic [1:0]  fault_cause_q;

  // Response
  logic        rsp_valid_q;
  logic [31:0] rsp_rdata_q;
  logic        rsp_error_q;

  // Bus monitor
  logic        waiting_q;
  logic [41:0] payload_q;

  // Alerts
  logic        event_q;
  logic        recov_alert_q;
  logic        fatal_alert_q;

  // ---------------------------------------------------------------------------
  // Request checks
  // ---------------------------------------------------------------------------

  logic        accept;
  logic [41:0] payload;
  logic        parity_err;
  logic        addr_err;
  logic        read_only;
  logic        lockable;
  logic        write_err;
  logic        access_err;
  logic        reg_we;
  logic        reg_re;
  logic        thresh_hi_we;

  assign accept  = req_valid_i && req_ready_o;
  assign payload = {req_write_i, req_addr_i, req_wdata_i, req_parity_i};

  // Even parity over the whole payload.
  assign parity_err = ^payload;

  // Word aligned and inside of the map.
  assign addr_err = (req_addr_i[1:0] != 2'b00) || (req_addr_i >= AddrEnd);

  assign read_only = (req_addr_i == AddrEventCount) || (req_addr_i == AddrFaultCause);

  assign lockable = (req_addr_i == AddrCtrl) ||
                    (req_addr_i == AddrThreshLo) ||
                    (req_addr_i == AddrThreshHi);

  // After a fatal alert nothing can be written.
  assign write_err = req_write_i && (read_only || (lockable && !regwen_q) || fatal_alert_q);

  assign access_err = parity_err || addr_err || write_err;

  assign reg_we = accept && req_write_i && !access_err;
  assign reg_re = accept && !req_write_i && !access_err;

  // The lock is missing here. The error response still looks at it.
  assign thresh_hi_we = accept && req_write_i && (req_addr_i == AddrThreshHi) &&
                        !parity_err && !fatal_alert_q;

  // ---------------------------------------------------------------------------
  // Range monitor
  // ---------------------------------------------------------------------------

  logic below_range;
  logic above_range;
  logic range_event;

  assign below_range = sample_i < thresh_lo_q;
  assign above_range = sample_i > thresh_hi_q;
  assign range_event = sample_valid_i && enable_q && (below_range || above_range);

  // ---------------------------------------------------------------------------
  // Registers
  // ---------------------------------------------------------------------------

  // Configuration that REGWEN protects
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      enable_q    <= 1'b0;
      irq_en_q    <= 1'b0;
      thresh_lo_q <= ThreshLoReset;
    end else if (reg_we) begin
      if (req_addr_i == AddrCtrl) begin
        enable_q <= req_wdata_i[0];
        irq_en_q <= req_wdata_i[1];
      end
      if (req_addr_i == AddrThreshLo) thresh_lo_q <= req_wdata_i[15:0];
    end
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      thresh_hi_q <= ThreshHiReset;
    end else if (thresh_hi_we) begin
      thresh_hi_q <= req_wdata_i[15:0];
    end
  end

  // The lock closes when a 0 is written. Only a reset opens it.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      regwen_q <= 1'b1;
    end else if (reg_we && (req_addr_i == AddrRegwen)) begin
      regwen_q <= regwen_q && req_wdata_i[0];
    end
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      scratch_q <= 32'h0;
    end else if (reg_we && (req_addr_i == AddrScratch)) begin
      scratch_q <= req_wdata_i;
    end
  end

  // A new event wins over a write that clears the bit.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      intr_state_q <= 1'b0;
    end else if (range_event) begin
      intr_state_q <= 1'b1;
    end else if (reg_we && (req_addr_i == AddrIntrState) && req_wdata_i[0]) begin
      intr_state_q <= 1'b0;
    end
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      event_count_q <= 3'd0;
    end else if (range_event && (event_count_q != EventCountMax)) begin
      event_count_q <= event_count_q + 3'd1;
    end
  end

  // ---------------------------------------------------------------------------
  // Response
  // ---------------------------------------------------------------------------

  logic [31:0] read_data;

  always_comb begin
    read_data = 32'h0;
    case (req_addr_i)
      AddrCtrl:       read_data[1:0]  = {irq_en_q, enable_q};
      AddrThreshLo:   read_data[15:0] = thresh_lo_q;
      AddrThreshHi:   read_data[15:0] = thresh_hi_q;
      AddrRegwen:     read_data[0]    = regwen_q;
      AddrIntrState:  read_data[0]    = intr_state_q;
      AddrEventCount: read_data[2:0]  = event_count_q;
      AddrFaultCause: read_data[1:0]  = fault_cause_q;
      AddrScratch:    read_data       = scratch_q;
      default:        read_data       = 32'h0;
    endcase
  end

  // Data and error go back to zero with the response, so nothing stale is visible.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      rsp_valid_q <= 1'b0;
      rsp_rdata_q <= 32'h0;
      rsp_error_q <= 1'b0;
    end else if (accept) begin
      rsp_valid_q <= 1'b1;
      rsp_rdata_q <= reg_re ? read_data : 32'h0;
      rsp_error_q <= access_err;
    end else if (rsp_ready_i) begin
      rsp_valid_q <= 1'b0;
      rsp_rdata_q <= 32'h0;
      rsp_error_q <= 1'b0;
    end
  end

  assign req_ready_o = !rsp_valid_q || rsp_ready_i;
  assign rsp_valid_o = rsp_valid_q;
  assign rsp_rdata_o = rsp_rdata_q;
  assign rsp_error_o = rsp_error_q;

  // ---------------------------------------------------------------------------
  // Bus monitor: a request that waits must stay as it is
  // ---------------------------------------------------------------------------

  logic protocol_err;
  logic violation;

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      waiting_q <= 1'b0;
      payload_q <= '0;
    end else begin
      waiting_q <= req_valid_i && !req_ready_o;
      payload_q <= payload;
    end
  end

  assign protocol_err = waiting_q && (!req_valid_i || (payload != payload_q));
  assign violation    = (accept && parity_err) || protocol_err;

  // ---------------------------------------------------------------------------
  // Alerts and interrupt
  // ---------------------------------------------------------------------------

  // The fatal alert follows a violation by one cycle and stays until reset.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      fatal_alert_q <= 1'b0;
      fault_cause_q <= 2'b00;
    end else if (violation && !fatal_alert_q) begin
      fatal_alert_q <= 1'b1;
      fault_cause_q <= {protocol_err, accept && parity_err};
    end
  end

  // The recoverable alert follows an event by two cycles.
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      event_q       <= 1'b0;
      recov_alert_q <= 1'b0;
    end else begin
      event_q       <= range_event;
      recov_alert_q <= event_q;
    end
  end

  assign irq_o         = intr_state_q && irq_en_q;
  assign recov_alert_o = recov_alert_q;
  assign fatal_alert_o = fatal_alert_q;

endmodule
