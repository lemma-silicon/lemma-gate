// Port-level checker for tlul_adapter_sram, written from the TL-UL README, the
// protocol checker document, the port list and the interface packages.
//
// Configuration: Outstanding = 2, integrity is stored in the memory
// (EnableDataIntgPt), partial writes are read-modify-write.
//
// Every rule holds for every host, also for one that changes or withdraws a request
// before it is accepted (scenarios a to e in the header comment of the adapter).
//
// WHAT IT LEAVES OPEN. Three requirements are not stated here:
//   - Partial writes that are accepted without a grant. This needs a host that replaces a
//     request which was refused in the cycle before. TL-UL permits that. OpenTitan hosts
//     do not do it, so reachability/ checks this case under that constraint.
//   - The response to a partial write whose read had an uncorrectable error. It needs
//     rerror_i[1], which stays low with the EccCorrection = 0 that OpenTitan uses.
//   - That rmw_intg_error_o is raised. Only that it is never raised without a cause.

module tlul_adapter_sram_sva
  import tlul_pkg::*;
  import prim_mubi_pkg::*;
(
    input logic        clk_i,
    input logic        rst_ni,
    input tl_h2d_t     tl_i,
    input tl_d2h_t     tl_o,
    input mubi4_t      en_ifetch_i,
    input logic        req_o,
    input mubi4_t      req_type_o,
    input logic        gnt_i,
    input logic        we_o,
    input logic [11:0] addr_o,
    input logic [38:0] wdata_o,
    input logic [38:0] wmask_o,
    input logic        intg_error_o,
    input logic [RsvdWidth-1:0] user_rsvd_o,
    input logic [38:0] rdata_i,
    input logic        rvalid_i,
    input logic [1:0]  rerror_i,
    input logic        compound_txn_in_progress_o,
    input mubi4_t      rmw_intg_chk_en_i,
    input logic        rmw_intg_error_o,
    input logic        readback_error_o
);

  // ------------------------------------------------------- What a request means
  logic       is_get, is_full, is_part, is_write, is_fetch;
  logic [3:0] lanes;
  logic       bad_form, bad_cmd_intg, bad_data_intg, bad_type, bad;
  logic       word_write, rmw_write;

  assign is_get   = tl_i.a_opcode == Get;
  assign is_full  = tl_i.a_opcode == PutFullData;
  assign is_part  = tl_i.a_opcode == PutPartialData;
  assign is_write = is_full || is_part;
  assign is_fetch = tl_i.a_user.instr_type == MuBi4True;

  always_comb begin
    unique case (tl_i.a_size)
      2'd0:    lanes = 4'b0001 << tl_i.a_address[1:0];
      2'd1:    lanes = tl_i.a_address[1] ? 4'b1100 : 4'b0011;
      default: lanes = 4'b1111;
    endcase
  end

  assign bad_form = !(is_get || is_write)
      || tl_i.a_size == 2'd3
      || (tl_i.a_size == 2'd1 && tl_i.a_address[0])
      || (tl_i.a_size == 2'd2 && tl_i.a_address[1:0] != 2'd0)
      || (tl_i.a_mask & ~lanes) != 4'd0
      || (is_full && tl_i.a_mask != lanes);
  assign bad_cmd_intg  = tl_i.a_user.cmd_intg != get_cmd_intg(tl_i);
  // Checked on every request: a read carries data and integrity bits as well.
  assign bad_data_intg = tl_i.a_user.data_intg != get_data_intg(tl_i.a_data);
  assign bad_type = !(tl_i.a_user.instr_type inside {MuBi4True, MuBi4False})
      || (is_fetch && (is_write || en_ifetch_i != MuBi4True));
  assign bad = bad_form || bad_cmd_intg || bad_data_intg || bad_type;

  assign word_write = is_write && tl_i.a_mask == 4'hF;
  assign rmw_write  = is_write && tl_i.a_mask != 4'hF;

  function automatic logic [31:0] lanes_of(logic [3:0] mask);
    return {{8{mask[3]}}, {8{mask[2]}}, {8{mask[1]}}, {8{mask[0]}}};
  endfunction

  // ------------------------------------------------------- Open requests, in order
  typedef struct packed {
    logic        get;
    logic        fetch;
    logic        err;      // answered with an error, never sent to the memory
    logic        rmw;
    logic        done;     // a write that has reached the memory, or an error
    logic        got;      // the memory has answered the read
    logic        mem_err;  // with an uncorrectable error
    logic [1:0]  size;
    logic [7:0]  source;
    logic [3:0]  mask;
    logic [38:0] data;
  } entry_t;

  entry_t     q0, q1;      // q0 is the oldest
  entry_t     n0, n1, incoming;
  logic [1:0] open;
  logic       a_ack, d_ack;
  logic       awake;       // at least one full cycle after reset
  logic       missed_q;    // a wrong request was refused in the last cycle

  assign a_ack = tl_i.a_valid && tl_o.a_ready;
  assign d_ack = tl_o.d_valid && tl_i.d_ready;

  // Which open request the memory answers now.
  logic        q0_waits, q1_waits;
  assign q0_waits = open != 2'd0 && !q0.err && (q0.get || q0.rmw) && !q0.got;
  assign q1_waits = open == 2'd2 && !q1.err && (q1.get || q1.rmw) && !q1.got;

  // The oldest request, with an answer that arrives in this cycle.
  logic        got, mem_err;
  logic [38:0] data;
  assign got     = q0.got || (q0_waits && rvalid_i);
  assign mem_err = q0.got ? q0.mem_err : rerror_i[1];
  assign data    = q0.got ? q0.data : rdata_i;

  // A read-modify-write is always the youngest request. It writes when it is also
  // the oldest one and its read is answered.
  logic        rmw_open, rmw_merge, rmw_write_phase, rmw_mem_err;
  logic [11:0] rmw_addr;
  logic [31:0] rmw_data, rmw_read;
  assign rmw_open  = (open == 2'd1 && q0.rmw && !q0.done) || (open == 2'd2 && q1.rmw && !q1.done);
  assign rmw_merge = open == 2'd1 && q0.rmw && !q0.done && !rmw_write_phase && got;

  always_comb begin
    incoming        = '0;
    incoming.get    = is_get;
    incoming.fetch  = is_fetch;
    // Scenario c: accepted, but the memory is not ready. A partial write goes on as if
    // its read had failed. No OpenTitan host causes this, see the header.
    incoming.err     = bad || (!gnt_i && !rmw_write);
    incoming.rmw     = rmw_write && !bad;
    incoming.got     = incoming.rmw && !gnt_i;
    incoming.mem_err = incoming.got;
    incoming.done   = incoming.err || word_write;
    incoming.size   = tl_i.a_size;
    incoming.source = tl_i.a_source;
    incoming.mask   = tl_i.a_mask;

    n0 = q0;
    n1 = q1;
    if (rvalid_i && q0_waits) begin
      n0.got     = 1'b1;
      n0.data    = rdata_i;
      n0.mem_err = rerror_i[1];
    end else if (rvalid_i && q1_waits) begin
      n1.got     = 1'b1;
      n1.data    = rdata_i;
      n1.mem_err = rerror_i[1];
    end
    if (rmw_write_phase && req_o && gnt_i) n0.done = 1'b1;
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      open            <= 2'd0;
      q0              <= '0;
      q1              <= '0;
      awake           <= 1'b0;
      missed_q        <= 1'b0;
      rmw_write_phase <= 1'b0;
      rmw_mem_err     <= 1'b0;
      rmw_addr        <= '0;
      rmw_data        <= '0;
      rmw_read        <= '0;
    end else begin
      awake    <= 1'b1;
      missed_q <= tl_i.a_valid && bad && !tl_o.a_ready;
      open     <= open + 2'(a_ack) - 2'(d_ack);
      if (d_ack) begin
        q0 <= (open == 2'd1) ? incoming : n1;
        q1 <= incoming;
      end else begin
        q0 <= (open == 2'd0) ? incoming : n0;
        q1 <= (open == 2'd2) ? n1 : incoming;
      end
      if (a_ack) begin
        rmw_addr <= tl_i.a_address[13:2];
        rmw_data <= tl_i.a_data;
      end
      if (rmw_merge) begin
        rmw_write_phase <= 1'b1;
        rmw_mem_err     <= mem_err;
        rmw_read        <= data[31:0];
      end else if (req_o && gnt_i) begin
        rmw_write_phase <= 1'b0;
      end
    end
  end

  logic q0_done, read_ok;
  assign q0_done = q0.done || (q0.get && got);
  assign read_ok = q0.get && !q0.err && !mem_err;

  // ------------------------------------------------------------- Integrity alerts
  logic bad_intg_now, bad_intg_seen, rmw_bad_now, rmw_bad_seen;
  assign bad_intg_now = tl_i.a_valid && (bad_cmd_intg || bad_data_intg);
  assign rmw_bad_now  = rmw_merge && !mem_err && data[38:32] != get_data_intg(data[31:0]);
  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni) begin
      bad_intg_seen <= 1'b0;
      rmw_bad_seen  <= 1'b0;
    end else begin
      bad_intg_seen <= bad_intg_seen || bad_intg_now;
      rmw_bad_seen  <= rmw_bad_seen || rmw_bad_now;
    end
  end

  // ----------------------------------------------------------------------- Reset
  a_reset_no_response: assert property (@(posedge clk_i) !rst_ni |-> !tl_o.d_valid);

  // ------------------------------------------------------------ Response channel
  a_d_hold: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !tl_i.d_ready |=>
      tl_o.d_valid && $stable(tl_o.d_opcode) && $stable(tl_o.d_size) && $stable(tl_o.d_source)
      && $stable(tl_o.d_data) && $stable(tl_o.d_error) && $stable(tl_o.d_user));

  a_d_has_request: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> open != 2'd0);

  a_d_source: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> tl_o.d_source == q0.source);

  a_d_size: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> tl_o.d_size == q0.size);

  a_d_opcode: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> tl_o.d_opcode == (q0.get ? AccessAckData : AccessAck));

  a_d_reserved_zero: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> tl_o.d_param == 3'd0 && tl_o.d_sink == 1'b0);

  a_response_when_done: assert property (@(posedge clk_i) disable iff (!rst_ni)
      open != 2'd0 && q0_done |-> tl_o.d_valid);

  a_no_early_response: assert property (@(posedge clk_i) disable iff (!rst_ni)
      open != 2'd0 && !q0_done |-> !tl_o.d_valid);

  a_d_error_request: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.err |-> tl_o.d_error);

  a_d_error_read: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.get && !q0.err && mem_err |-> tl_o.d_error);

  a_no_false_error: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !q0.err && (q0.get ? !mem_err : !rmw_mem_err) |-> !tl_o.d_error);

  a_rsp_intg: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid |-> tl_o.d_user.rsp_intg == get_rsp_intg(tl_o));

  a_d_data_intg: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !q0.get |-> tl_o.d_user.data_intg == get_data_intg(tl_o.d_data));

  // A read passes the whole stored word and its integrity bits on, also a partial one.
  a_read_data: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && read_ok && q0.mask != 4'd0 |->
      {tl_o.d_user.data_intg, tl_o.d_data} == data);

  a_empty_read: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && read_ok && q0.mask == 4'd0 |->
      tl_o.d_data == 32'd0 && tl_o.d_user.data_intg == get_data_intg(32'd0));

  a_error_data: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.get && !read_ok |->
      tl_o.d_data == (q0.fetch ? DataWhenInstrError : DataWhenError));

  a_error_intg: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.get && !read_ok |->
      tl_o.d_user.data_intg == get_data_intg(q0.fetch ? DataWhenInstrError : DataWhenError));

  // ------------------------------------------------------------- Request channel
  a_outstanding_limit: assert property (@(posedge clk_i) disable iff (!rst_ni)
      open == 2'd2 |-> !tl_o.a_ready);

  a_ready_when_free: assert property (@(posedge clk_i) disable iff (!rst_ni)
      awake && gnt_i && open != 2'd2 && !rmw_open |-> tl_o.a_ready);

  // A wrong request is accepted without the memory, one cycle later.
  a_bad_request_not_stuck: assert property (@(posedge clk_i) disable iff (!rst_ni)
      missed_q && open == 2'd0 |-> tl_o.a_ready);

  a_ready_has_cause: assert property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.a_ready |-> gnt_i || missed_q);

  a_accept_is_granted: assert property (@(posedge clk_i) disable iff (!rst_ni)
      a_ack && gnt_i && !bad |-> req_o);

  a_grant_is_accepted: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && gnt_i && !rmw_open |-> a_ack);

  a_req_has_cause: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && !rmw_open |-> tl_i.a_valid && !bad);

  a_legal_request_forwarded: assert property (@(posedge clk_i) disable iff (!rst_ni)
      awake && tl_i.a_valid && !bad && !missed_q && open != 2'd2 && !rmw_open |-> req_o);

  a_read_command: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && !rmw_open && is_get |->
      !we_o && addr_o == tl_i.a_address[13:2] && req_type_o == tl_i.a_user.instr_type);

  a_full_write_command: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && !rmw_open && word_write |->
      we_o && addr_o == tl_i.a_address[13:2] && wmask_o == '1
      && wdata_o == {tl_i.a_user.data_intg, tl_i.a_data});

  a_write_type: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && !rmw_open && is_write |-> req_type_o == MuBi4False);

  a_we_is_write: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && !rmw_open |-> we_o == word_write);

  a_user_rsvd: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && !rmw_open |-> user_rsvd_o == tl_i.a_user.rsvd);

  // ----------------------------------------------------------- Read-modify-write
  a_rmw_read_command: assert property (@(posedge clk_i) disable iff (!rst_ni)
      req_o && !rmw_open && rmw_write |-> !we_o && addr_o == tl_i.a_address[13:2]);

  a_rmw_blocks_requests: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_open |-> !tl_o.a_ready);

  a_rmw_write_after_read: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_open && !rmw_write_phase |-> !req_o);

  a_rmw_write_requested: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_write_phase |-> req_o && we_o);

  a_rmw_write_address: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_write_phase |-> addr_o == rmw_addr && wmask_o == '1);

  a_rmw_write_type: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_write_phase |-> req_type_o == MuBi4False);

  // The new bytes come from the host, the others from the memory.
  a_rmw_write_command: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_write_phase |->
      (wdata_o[31:0] & lanes_of(q0.mask)) == (rmw_data & lanes_of(q0.mask)));

  a_rmw_write_keeps: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_write_phase && !rmw_mem_err |->
      (wdata_o[31:0] & ~lanes_of(q0.mask)) == (rmw_read & ~lanes_of(q0.mask)));

  a_rmw_write_intg: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_write_phase |-> wdata_o[38:32] == get_data_intg(wdata_o[31:0]));

  a_compound_flag: assert property (@(posedge clk_i) disable iff (!rst_ni)
      compound_txn_in_progress_o == rmw_write_phase);

  // ---------------------------------------------------------------------- Alerts
  a_intg_alert: assert property (@(posedge clk_i) disable iff (!rst_ni)
      a_ack && (bad_cmd_intg || bad_data_intg) |-> intg_error_o);

  a_intg_alert_stays: assert property (@(posedge clk_i) disable iff (!rst_ni)
      intg_error_o |=> intg_error_o);

  a_intg_no_false_alert: assert property (@(posedge clk_i) disable iff (!rst_ni)
      !bad_intg_now && !bad_intg_seen |-> !intg_error_o);

  a_rmw_no_false_alert: assert property (@(posedge clk_i) disable iff (!rst_ni)
      !rmw_bad_now && !rmw_bad_seen |-> !rmw_intg_error_o);

  a_rmw_alert_stays: assert property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_intg_error_o |=> rmw_intg_error_o);

  // The readback feature is off in this configuration.
  a_no_readback_error: assert property (@(posedge clk_i) disable iff (!rst_ni)
      !readback_error_o);

  // ---------------------------------------------------------------- Reachability
  c_backpressure: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && !tl_i.d_ready && open == 2'd2);
  c_two_open: cover property (@(posedge clk_i) disable iff (!rst_ni)
      open == 2'd2 && q0.get && q1.get && !q0.err && !q1.err);
  c_error_response: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && tl_i.d_ready && q0.err);
  c_fetch_ok: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.fetch && !tl_o.d_error);
  c_fetch_denied: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.fetch && tl_o.d_error);
  c_memory_error: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.get && !q0.err && tl_o.d_error);
  c_rmw_done: cover property (@(posedge clk_i) disable iff (!rst_ni)
      tl_o.d_valid && q0.rmw && !tl_o.d_error);
  c_intg_alert: cover property (@(posedge clk_i) disable iff (!rst_ni) intg_error_o);
  c_rmw_with_read_open: cover property (@(posedge clk_i) disable iff (!rst_ni)
      open == 2'd2 && q0.get && !q0.err && q1.rmw && !q0.got);
  c_rmw_mem_error: cover property (@(posedge clk_i) disable iff (!rst_ni)
      rmw_write_phase && rmw_mem_err);
  c_rmw_without_read: cover property (@(posedge clk_i) disable iff (!rst_ni)
      a_ack && !gnt_i && !bad && rmw_write);
  c_accept_without_grant: cover property (@(posedge clk_i) disable iff (!rst_ni)
      a_ack && !gnt_i && !bad);
  c_rmw_alert: cover property (@(posedge clk_i) disable iff (!rst_ni) rmw_intg_error_o);

endmodule

bind tlul_adapter_sram tlul_adapter_sram_sva u_tlul_adapter_sram_sva (
    .clk_i(clk_i), .rst_ni(rst_ni), .tl_i(tl_i), .tl_o(tl_o), .en_ifetch_i(en_ifetch_i),
    .req_o(req_o), .req_type_o(req_type_o), .gnt_i(gnt_i), .we_o(we_o), .addr_o(addr_o),
    .wdata_o(wdata_o), .wmask_o(wmask_o), .intg_error_o(intg_error_o),
    .user_rsvd_o(user_rsvd_o), .rdata_i(rdata_i), .rvalid_i(rvalid_i), .rerror_i(rerror_i),
    .compound_txn_in_progress_o(compound_txn_in_progress_o),
    .rmw_intg_chk_en_i(rmw_intg_chk_en_i), .rmw_intg_error_o(rmw_intg_error_o),
    .readback_error_o(readback_error_o)
);
