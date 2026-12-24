// Supplementary port-level verification checker for tlul_adapter_sram.
// Configuration: Outstanding = 2, ByteAccess = 1, CmdIntgCheck = 1,
// EnableRspIntgGen = 1, EnableDataIntgGen = 0, EnableDataIntgPt = 1,
// EnableReadback = 0, EnableRmwIntgChk = 1, SecFifoPtr = 1.

module tlul_adapter_sram_plan_sva
  import tlul_pkg::*;
  import prim_mubi_pkg::*;
(
    input logic                 clk_i,
    input logic                 rst_ni,
    input tl_h2d_t              tl_i,
    input tl_d2h_t              tl_o,
    input mubi4_t               en_ifetch_i,
    input logic                 req_o,
    input mubi4_t               req_type_o,
    input logic                 gnt_i,
    input logic                 we_o,
    input logic [11:0]          addr_o,
    input logic [38:0]          wdata_o,
    input logic [38:0]          wmask_o,
    input logic                 intg_error_o,
    input logic [RsvdWidth-1:0] user_rsvd_o,
    input logic [38:0]          rdata_i,
    input logic                 rvalid_i,
    input logic [1:0]           rerror_i,
    input logic                 compound_txn_in_progress_o,
    input mubi4_t               rmw_intg_chk_en_i,
    input logic                 rmw_intg_error_o,
    input logic                 readback_error_o
);

  // --------------------------------------------------- Request classification
  logic       is_get, is_full, is_part, is_write, is_fetch;
  logic [3:0] lanes;
  logic       bad_form, bad_cmd_intg, bad_data_intg, bad_type, bad;
  logic       word_write, rmw_write;

  assign is_get   = (tl_i.a_opcode == Get);
  assign is_full  = (tl_i.a_opcode == PutFullData);
  assign is_part  = (tl_i.a_opcode == PutPartialData);
  assign is_write = is_full || is_part;
  assign is_fetch = (tl_i.a_user.instr_type == MuBi4True);

  always_comb begin
    unique case (tl_i.a_size)
      2'd0:    lanes = 4'b0001 << tl_i.a_address[1:0];
      2'd1:    lanes = tl_i.a_address[1] ? 4'b1100 : 4'b0011;
      default: lanes = 4'b1111;
    endcase
  end

  assign bad_form = !(is_get || is_write)
      || (tl_i.a_size == 2'd3)
      || (tl_i.a_size == 2'd1 && tl_i.a_address[0])
      || (tl_i.a_size == 2'd2 && tl_i.a_address[1:0] != 2'd0)
      || ((tl_i.a_mask & ~lanes) != 4'd0)
      || (is_full && tl_i.a_mask != lanes);
  assign bad_cmd_intg  = (tl_i.a_user.cmd_intg != get_cmd_intg(tl_i));
  assign bad_data_intg = (tl_i.a_user.data_intg != get_data_intg(tl_i.a_data));
  assign bad_type = !(tl_i.a_user.instr_type inside {MuBi4True, MuBi4False})
      || (is_fetch && (is_write || en_ifetch_i != MuBi4True));
  assign bad = bad_form || bad_cmd_intg || bad_data_intg || bad_type;

  assign word_write = is_write && (tl_i.a_mask == 4'hF);
  assign rmw_write  = is_write && (tl_i.a_mask != 4'hF);

  function automatic logic [31:0] lanes_of(logic [3:0] mask);
    return {{8{mask[3]}}, {8{mask[2]}}, {8{mask[1]}}, {8{mask[0]}}};
  endfunction

  // ------------------------------------------------ In-flight request tracker
  typedef struct packed {
    logic        get;
    logic        fetch;
    logic        fetch_denied;
    logic        fetch_bad_mubi;
    logic        bad_cmd;
    logic        bad_data;
    logic        err;
    logic        rmw;
    logic        ungranted;
    logic        done;
    logic        got;
    logic        mem_err;
    logic        corr_err;
    logic [1:0]  size;
    logic [7:0]  source;
    logic [3:0]  mask;
    logic [38:0] data;
  } req_entry_t;

  req_entry_t q0, q1;
  req_entry_t n0, n1, incoming;
  logic [1:0] open;
  logic [2:0] open_cnt;
  logic [2:0] reads_in_flight;
  logic       a_ack, d_ack;
  logic       awake;

  assign a_ack = tl_i.a_valid && tl_o.a_ready;
  assign d_ack = tl_o.d_valid && tl_i.d_ready;

  logic        q0_waits, q1_waits;
  assign q0_waits = (open != 2'd0) && !q0.err && (q0.get || q0.rmw) && !q0.got;
  assign q1_waits = (open == 2'd2) && !q1.err && (q1.get || q1.rmw) && !q1.got;

  logic        got, mem_err, corr_err_now;
  logic [38:0] data;
  assign got          = q0.got || (q0_waits && rvalid_i);
  assign mem_err      = q0.got ? q0.mem_err : rerror_i[1];
  assign corr_err_now = q0.got ? q0.corr_err : (rerror_i == 2'b01);
  assign data         = q0.got ? q0.data : rdata_i;

  logic        rmw_open, rmw_merge, rmw_write_phase, rmw_mem_err, rmw_corr_err;
  logic [31:0] rmw_data, rmw_read, merged_word;
  assign rmw_open  = (open == 2'd1 && q0.rmw && !q0.done)
                  || (open == 2'd2 && q1.rmw && !q1.done);
  assign rmw_merge = (open == 2'd1) && q0.rmw && !q0.done && !rmw_write_phase && got;
  assign merged_word = (rmw_data & lanes_of(q0.mask)) | (rmw_read & ~lanes_of(q0.mask));

  always_comb begin
    incoming                = '0;
    incoming.get            = is_get;
    incoming.fetch          = is_fetch;
    incoming.fetch_denied   = is_fetch && (is_write || en_ifetch_i != MuBi4True);
    incoming.fetch_bad_mubi = is_fetch && !(en_ifetch_i inside {MuBi4True, MuBi4False});
    incoming.bad_cmd        = bad_cmd_intg;
    incoming.bad_data       = bad_data_intg;
    incoming.err            = bad || (!gnt_i && !rmw_write);
    incoming.rmw            = rmw_write && !bad;
    incoming.ungranted      = incoming.rmw && !gnt_i;
    incoming.got            = incoming.ungranted;
    incoming.mem_err        = incoming.ungranted;
    incoming.done           = incoming.err || word_write;
    incoming.size           = tl_i.a_size;
    incoming.source         = tl_i.a_source;
    incoming.mask           = tl_i.a_mask;

    n0 = q0;
    n1 = q1;
    if (rvalid_i && q0_waits) begin
      n0.got      = 1'b1;
      n0.data     = rdata_i;
      n0.mem_err  = rerror_i[1];
      n0.corr_err = (rerror_i == 2'b01);
    end else if (rvalid_i && q1_waits) begin
      n1.got      = 1'b1;
      n1.data     = rdata_i;
      n1.mem_err  = rerror_i[1];
      n1.corr_err = (rerror_i == 2'b01);
    end
    if (rmw_write_phase && req_o && gnt_i) begin
      n0.done = 1'b1;
    end
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      open            <= 2'd0;
      open_cnt        <= 3'd0;
      reads_in_flight <= 3'd0;
      q0              <= '0;
      q1              <= '0;
      awake           <= 1'b0;
      rmw_write_phase <= 1'b0;
      rmw_mem_err     <= 1'b0;
      rmw_corr_err    <= 1'b0;
      rmw_data        <= '0;
      rmw_read        <= '0;
    end else begin
      awake           <= 1'b1;
      open            <= open + 2'(a_ack) - 2'(d_ack);
      open_cnt        <= open_cnt + 3'(a_ack) - 3'(d_ack);
      reads_in_flight <= reads_in_flight + 3'(req_o && gnt_i && !we_o) - 3'(rvalid_i);

      if (d_ack) begin
        q0 <= (open == 2'd1) ? incoming : n1;
        q1 <= incoming;
      end else begin
        q0 <= (open == 2'd0) ? incoming : n0;
        q1 <= (open == 2'd2) ? n1 : incoming;
      end

      if (a_ack) begin
        rmw_data <= tl_i.a_data;
      end

      if (rmw_merge) begin
        rmw_write_phase <= 1'b1;
        rmw_mem_err     <= mem_err;
        rmw_corr_err    <= corr_err_now;
        rmw_read        <= data[31:0];
      end else if (req_o && gnt_i) begin
        rmw_write_phase <= 1'b0;
      end
    end
  end

  // ------------------------------------------------------- R1: RMW mem error
  a_rmw_mem_err_d_valid_ack: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.rmw && !q0.err && rmw_mem_err && !q0.ungranted |->
      (tl_o.d_opcode == AccessAck) && (tl_o.d_source == q0.source)
      && (tl_o.d_size == q0.size) && (tl_o.d_user.rsp_intg == get_rsp_intg(tl_o))
      && (tl_o.d_user.data_intg == get_data_intg(tl_o.d_data)));

  c_rmw_mem_err_resp: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.rmw && !q0.err && rmw_mem_err && !q0.ungranted);

  // ------------------------------------------ R2/R3: RMW integrity check alert
  a_rmw_intg_error_latched: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_intg_error_o |=> rmw_intg_error_o);

  c_rmw_intg_err_triggered: cover property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_merge && (rmw_intg_chk_en_i == MuBi4True) && !mem_err
      && (data[38:32] != get_data_intg(data[31:0])));

  c_rmw_intg_bad_data_while_disabled: cover property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_merge && (rmw_intg_chk_en_i == MuBi4False) && !mem_err
      && (data[38:32] != get_data_intg(data[31:0])));

  // ------------------------------------------------- R4: Ungranted RMW write
  a_rmw_ungranted_d_valid_ack: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.rmw && !q0.err && q0.ungranted |->
      (tl_o.d_opcode == AccessAck) && (tl_o.d_source == q0.source)
      && (tl_o.d_size == q0.size) && (tl_o.d_user.rsp_intg == get_rsp_intg(tl_o))
      && (tl_o.d_user.data_intg == get_data_intg(tl_o.d_data)));

  c_rmw_ungranted_resp: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.rmw && !q0.err && q0.ungranted);

  // ---------------------------------------------------------------- R5: Reset
  a_reset_outputs_low: assert property (@(posedge clk_i)
      !rst_ni |-> !compound_txn_in_progress_o && !rmw_intg_error_o && !readback_error_o);

  a_post_reset_idle: assert property (@(posedge clk_i) disable iff (!rst_ni)
      !awake |-> !tl_o.d_valid && !compound_txn_in_progress_o
      && !rmw_intg_error_o && !readback_error_o);

  // ------------------------------------------------ R6: Correctable ECC error
  a_corr_err_no_d_error_get: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.get && !q0.err && !mem_err && corr_err_now |-> !tl_o.d_error);

  a_corr_err_no_d_error_rmw: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.rmw && !q0.err && !rmw_mem_err && rmw_corr_err |-> !tl_o.d_error);

  c_corr_err_get_ok: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.get && !q0.err && !mem_err && corr_err_now && !tl_o.d_error);

  c_corr_err_rmw_ok: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.rmw && !q0.err && !rmw_mem_err && rmw_corr_err && !tl_o.d_error);

  // ----------------------------------------- R7: Strict instruction fetch gate
  a_ifetch_strict_enable: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_i.a_valid && is_fetch && (en_ifetch_i != MuBi4True) && !rmw_open |-> !req_o);

  a_ifetch_denied_resp: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.fetch_denied |->
      tl_o.d_error && (tl_o.d_opcode == (q0.get ? AccessAckData : AccessAck))
      && (!q0.get || ((tl_o.d_data == DataWhenInstrError)
                      && (tl_o.d_user.data_intg == get_data_intg(DataWhenInstrError)))));

  c_ifetch_invalid_mubi_denied: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.fetch_bad_mubi && tl_o.d_error);

  // ---------------------------------------------- R8: Handshake & stability
  a_outstanding_bounds: assert property (@(posedge clk_i) disable iff (!rst_ni)
      open_cnt <= 3'd2);

  a_d_valid_legal_opcode: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> (tl_o.d_opcode inside {AccessAck, AccessAckData}));

  a_d_hold_all_fields: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !tl_i.d_ready |=>
      tl_o.d_valid && $stable(tl_o.d_opcode) && $stable(tl_o.d_param)
      && $stable(tl_o.d_size) && $stable(tl_o.d_source) && $stable(tl_o.d_sink)
      && $stable(tl_o.d_data) && $stable(tl_o.d_error) && $stable(tl_o.d_user));

  c_sim_a_and_d_ack: cover property (@(posedge clk_i) disable iff (!rst_ni)
      a_ack && d_ack);

  // ----------------------------------------------- R9: RMW compound lifecycle
  a_rmw_phase_transition: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_merge |=> compound_txn_in_progress_o);

  a_rmw_phase_clears_after_gnt: assert property (@(posedge clk_i) disable iff (!rst_ni)
      compound_txn_in_progress_o && req_o && gnt_i |=> !compound_txn_in_progress_o);

  c_rmw_write_stalled: cover property (@(posedge clk_i) disable iff (!rst_ni)
      compound_txn_in_progress_o && !gnt_i);

  // --------------------------------------- R10: Read pipeline under stall
  a_mem_read_count_bounded: assert property (@(posedge clk_i) disable iff (!rst_ni)
      reads_in_flight <= 3'd2);

  c_read_stall_second_rvalid: cover property (@(posedge clk_i) disable iff (!rst_ni)
      (open == 2'd2) && q0.get && !q0.err && q0.got && tl_o.d_valid && !tl_i.d_ready
      && q1_waits && q1.get && !q1.err && rvalid_i);

  // --------------------------------------------- R11: RMW merged write word
  a_rmw_merged_word_exact: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_write_phase && !rmw_mem_err |->
      wdata_o == {get_data_intg(merged_word), merged_word});

  a_write_wmask_full: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && we_o |-> wmask_o == '1);

  // ------------------------------- R12: Response integrity & read passthrough
  a_d_rsp_and_data_intg_exact: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |->
      (tl_o.d_user.rsp_intg == get_rsp_intg(tl_o))
      && ((q0.get && !q0.err && !mem_err)
          || (tl_o.d_user.data_intg == get_data_intg(tl_o.d_data))));

  // ------------------------------------------------- R13: Transaction covers
  c_rmw_byte_lane: cover property (@(posedge clk_i) disable iff (!rst_ni)
      a_ack && !bad && is_part && (tl_i.a_size == 2'd0) && ($countones(tl_i.a_mask) == 1));

  c_rmw_halfword_lane: cover property (@(posedge clk_i) disable iff (!rst_ni)
      a_ack && !bad && is_part && (tl_i.a_size == 2'd1) && ($countones(tl_i.a_mask) == 2));

  c_rmw_zero_mask: cover property (@(posedge clk_i) disable iff (!rst_ni)
      a_ack && !bad && is_part && (tl_i.a_mask == 4'd0));

  c_get_zero_mask: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.get && !q0.err && !mem_err && (q0.mask == 4'd0));

  c_full_write_then_read_two_open: cover property (@(posedge clk_i) disable iff (!rst_ni)
      (open == 2'd2) && !q0.get && !q0.rmw && !q0.err && q1.get && !q1.err);

  c_bad_cmd_intg_resp: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.bad_cmd && tl_o.d_error);

  c_bad_data_intg_resp: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.bad_data && tl_o.d_error);

endmodule

bind tlul_adapter_sram tlul_adapter_sram_plan_sva u_tlul_adapter_sram_plan_sva (
    .clk_i                     (clk_i),
    .rst_ni                    (rst_ni),
    .tl_i                      (tl_i),
    .tl_o                      (tl_o),
    .en_ifetch_i               (en_ifetch_i),
    .req_o                     (req_o),
    .req_type_o                (req_type_o),
    .gnt_i                     (gnt_i),
    .we_o                      (we_o),
    .addr_o                    (addr_o),
    .wdata_o                   (wdata_o),
    .wmask_o                   (wmask_o),
    .intg_error_o              (intg_error_o),
    .user_rsvd_o               (user_rsvd_o),
    .rdata_i                   (rdata_i),
    .rvalid_i                  (rvalid_i),
    .rerror_i                  (rerror_i),
    .compound_txn_in_progress_o(compound_txn_in_progress_o),
    .rmw_intg_chk_en_i         (rmw_intg_chk_en_i),
    .rmw_intg_error_o          (rmw_intg_error_o),
    .readback_error_o          (readback_error_o)
);
