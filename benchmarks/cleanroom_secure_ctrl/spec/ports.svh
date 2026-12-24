// The ports of secure_reg_alert_ctrl. SPEC.md says what they do.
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
