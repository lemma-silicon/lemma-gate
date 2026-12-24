// Checker for xbar_main. It observes the ports only.
//
// Host index:   0 corei, 1 cored, 2 tbre, 3 sba
// Device index: position in the connection list of cheriot_mem_sys.cored; 31 = no device
//
// Models in this file:
//  - a small count of outstanding requests per host (0, 1, 2, 3 = not known any more)
//  - one tracker that follows one transaction from the host to the device and back
//  - a few history flags for the inputs
module xbar_main_checker (
  input logic clk_main_i,
  input logic rst_main_ni,
  input tlul_pkg::tl_h2d_t tl_rv_core_ibex__corei_i,
  input tlul_pkg::tl_d2h_t tl_rv_core_ibex__corei_o,
  input tlul_pkg::tl_h2d_t tl_cheriot_mem_sys__cored_i,
  input tlul_pkg::tl_d2h_t tl_cheriot_mem_sys__cored_o,
  input tlul_pkg::tl_h2d_t tl_cheriot_mem_sys__tbre_i,
  input tlul_pkg::tl_d2h_t tl_cheriot_mem_sys__tbre_o,
  input tlul_pkg::tl_h2d_t tl_rv_dm__sba_i,
  input tlul_pkg::tl_d2h_t tl_rv_dm__sba_o,
  input tlul_pkg::tl_h2d_t tl_rv_dm__regs_o,
  input tlul_pkg::tl_d2h_t tl_rv_dm__regs_i,
  input tlul_pkg::tl_h2d_t tl_rv_dm__mem_o,
  input tlul_pkg::tl_d2h_t tl_rv_dm__mem_i,
  input tlul_pkg::tl_h2d_t tl_rom_ctrl__rom_o,
  input tlul_pkg::tl_d2h_t tl_rom_ctrl__rom_i,
  input tlul_pkg::tl_h2d_t tl_rom_ctrl__regs_o,
  input tlul_pkg::tl_d2h_t tl_rom_ctrl__regs_i,
  input tlul_pkg::tl_h2d_t tl_peri_o,
  input tlul_pkg::tl_d2h_t tl_peri_i,
  input tlul_pkg::tl_h2d_t tl_spi_host0_o,
  input tlul_pkg::tl_d2h_t tl_spi_host0_i,
  input tlul_pkg::tl_h2d_t tl_spi_host1_o,
  input tlul_pkg::tl_d2h_t tl_spi_host1_i,
  input tlul_pkg::tl_h2d_t tl_i3c0_o,
  input tlul_pkg::tl_d2h_t tl_i3c0_i,
  input tlul_pkg::tl_h2d_t tl_i3c1_o,
  input tlul_pkg::tl_d2h_t tl_i3c1_i,
  input tlul_pkg::tl_h2d_t tl_usbdev_o,
  input tlul_pkg::tl_d2h_t tl_usbdev_i,
  input tlul_pkg::tl_h2d_t tl_rram_ctrl__core_o,
  input tlul_pkg::tl_d2h_t tl_rram_ctrl__core_i,
  input tlul_pkg::tl_h2d_t tl_rram_macro__prim_o,
  input tlul_pkg::tl_d2h_t tl_rram_macro__prim_i,
  input tlul_pkg::tl_h2d_t tl_rram_ctrl__host_o,
  input tlul_pkg::tl_d2h_t tl_rram_ctrl__host_i,
  input tlul_pkg::tl_h2d_t tl_hmac_o,
  input tlul_pkg::tl_d2h_t tl_hmac_i,
  input tlul_pkg::tl_h2d_t tl_kmac_o,
  input tlul_pkg::tl_d2h_t tl_kmac_i,
  input tlul_pkg::tl_h2d_t tl_aes_o,
  input tlul_pkg::tl_d2h_t tl_aes_i,
  input tlul_pkg::tl_h2d_t tl_entropy_src_o,
  input tlul_pkg::tl_d2h_t tl_entropy_src_i,
  input tlul_pkg::tl_h2d_t tl_csrng_o,
  input tlul_pkg::tl_d2h_t tl_csrng_i,
  input tlul_pkg::tl_h2d_t tl_edn0_o,
  input tlul_pkg::tl_d2h_t tl_edn0_i,
  input tlul_pkg::tl_h2d_t tl_edn1_o,
  input tlul_pkg::tl_d2h_t tl_edn1_i,
  input tlul_pkg::tl_h2d_t tl_rv_plic_o,
  input tlul_pkg::tl_d2h_t tl_rv_plic_i,
  input tlul_pkg::tl_h2d_t tl_otbn_o,
  input tlul_pkg::tl_d2h_t tl_otbn_i,
  input tlul_pkg::tl_h2d_t tl_keymgr_dpe_o,
  input tlul_pkg::tl_d2h_t tl_keymgr_dpe_i,
  input tlul_pkg::tl_h2d_t tl_rv_core_ibex__cfg_o,
  input tlul_pkg::tl_d2h_t tl_rv_core_ibex__cfg_i,
  input tlul_pkg::tl_h2d_t tl_sram_ctrl_main__regs_o,
  input tlul_pkg::tl_d2h_t tl_sram_ctrl_main__regs_i,
  input tlul_pkg::tl_h2d_t tl_sram_ctrl_main__ram_o,
  input tlul_pkg::tl_d2h_t tl_sram_ctrl_main__ram_i,
  input tlul_pkg::tl_h2d_t tl_sram_ctrl_sec__regs_o,
  input tlul_pkg::tl_d2h_t tl_sram_ctrl_sec__regs_i,
  input tlul_pkg::tl_h2d_t tl_sram_ctrl_meta__regs_o,
  input tlul_pkg::tl_d2h_t tl_sram_ctrl_meta__regs_i,
  input tlul_pkg::tl_h2d_t tl_sram_ctrl_sec__ram_o,
  input tlul_pkg::tl_d2h_t tl_sram_ctrl_sec__ram_i,
  input tlul_pkg::tl_h2d_t tl_cheriot_mem_sys__regs_o,
  input tlul_pkg::tl_d2h_t tl_cheriot_mem_sys__regs_i,
  input tlul_pkg::tl_h2d_t tl_cheriot_mem_sys__revbm_o,
  input tlul_pkg::tl_d2h_t tl_cheriot_mem_sys__revbm_i
);
  import tl_main_pkg::*;

  // ------------------------------------------------------------------
  // Device numbers, groups and connections (xbar_main.hjson)
  // ------------------------------------------------------------------
  localparam int I_ROM       = 0;
  localparam int I_ROM_REGS  = 1;
  localparam int I_DM_MEM    = 2;
  localparam int I_DM_REGS   = 3;
  localparam int I_SM        = 4;   // sram_ctrl_main.ram
  localparam int I_SS        = 5;   // sram_ctrl_sec.ram
  localparam int I_PERI      = 6;
  localparam int I_SPI0      = 7;
  localparam int I_SPI1      = 8;
  localparam int I_USB       = 9;
  localparam int I_I3C0      = 10;
  localparam int I_I3C1      = 11;
  localparam int I_RRAM_CORE = 12;
  localparam int I_RRAM_HOST = 13;
  localparam int I_RRAM_PRIM = 14;
  localparam int I_AES       = 15;
  localparam int I_ENTROPY   = 16;
  localparam int I_CSRNG     = 17;
  localparam int I_EDN0      = 18;
  localparam int I_EDN1      = 19;
  localparam int I_HMAC      = 20;
  localparam int I_PLIC      = 21;
  localparam int I_OTBN      = 22;
  localparam int I_KEYMGR    = 23;
  localparam int I_KMAC      = 24;
  localparam int I_SM_REGS   = 25;
  localparam int I_SS_REGS   = 26;
  localparam int I_META_REGS = 27;
  localparam int I_IBEX_CFG  = 28;
  localparam int I_CH_REGS   = 29;
  localparam int I_REVBM     = 30;
  localparam logic [4:0] MISS = 5'd31;

  localparam logic [30:0] ONE     = 31'd1;
  localparam logic [30:0] D_SRAM  = (ONE << I_SM) | (ONE << I_SS);
  localparam logic [30:0] D_ROM   = (ONE << I_ROM);
  localparam logic [30:0] D_ASYNC = (ONE << I_PERI) | (ONE << I_SPI0) | (ONE << I_SPI1) |
                                    (ONE << I_USB) | (ONE << I_I3C0) | (ONE << I_I3C1);
  localparam logic [30:0] D_MAIN  = ~(D_SRAM | D_ROM | D_ASYNC);
  // Devices with three or four hosts have two sub-source bits, all others have one.
  localparam logic [30:0] D_SUB2  = D_SRAM | D_ROM | (ONE << I_DM_MEM) | (ONE << I_RRAM_HOST);

  localparam logic [30:0] C_COREI = D_SRAM | D_ROM | (ONE << I_DM_MEM) | (ONE << I_RRAM_HOST);
  localparam logic [30:0] C_TBRE  = D_SRAM | (ONE << I_RRAM_HOST);
  localparam logic [30:0] C_ALL   = 31'h7fffffff;
  localparam logic [3:0][30:0] CONN = {C_ALL, C_TBRE, C_ALL, C_COREI};

  // Groups for the address checks
  localparam logic [30:0] G_MEM = D_SRAM | D_ROM | (ONE << I_DM_MEM) | (ONE << I_RRAM_HOST) |
                                  (ONE << I_REVBM) | (ONE << I_PLIC);
  localparam logic [30:0] G_SEC = (ONE << I_AES) | (ONE << I_ENTROPY) | (ONE << I_CSRNG) |
                                  (ONE << I_EDN0) | (ONE << I_EDN1) | (ONE << I_HMAC) |
                                  (ONE << I_OTBN) | (ONE << I_KEYMGR) | (ONE << I_KMAC);
  localparam logic [30:0] G_CFG = ~(G_MEM | G_SEC | D_ASYNC);

  localparam logic [31:0] ROM_END   = ADDR_SPACE_ROM_CTRL__ROM + ADDR_SIZE_ROM_CTRL__ROM;
  localparam logic [31:0] REVBM_END = ADDR_SPACE_CHERIOT_MEM_SYS__REVBM +
                                      ADDR_SIZE_CHERIOT_MEM_SYS__REVBM;

  // Index 30 first. The mask of rom_ctrl.rom and revbm is not used, they have a size.
  localparam logic [30:0][31:0] BASE = {
    ADDR_SPACE_CHERIOT_MEM_SYS__REVBM,
    ADDR_SPACE_CHERIOT_MEM_SYS__REGS,
    ADDR_SPACE_RV_CORE_IBEX__CFG,
    ADDR_SPACE_SRAM_CTRL_META__REGS,
    ADDR_SPACE_SRAM_CTRL_SEC__REGS,
    ADDR_SPACE_SRAM_CTRL_MAIN__REGS,
    ADDR_SPACE_KMAC,
    ADDR_SPACE_KEYMGR_DPE,
    ADDR_SPACE_OTBN,
    ADDR_SPACE_RV_PLIC,
    ADDR_SPACE_HMAC,
    ADDR_SPACE_EDN1,
    ADDR_SPACE_EDN0,
    ADDR_SPACE_CSRNG,
    ADDR_SPACE_ENTROPY_SRC,
    ADDR_SPACE_AES,
    ADDR_SPACE_RRAM_MACRO__PRIM,
    ADDR_SPACE_RRAM_CTRL__HOST,
    ADDR_SPACE_RRAM_CTRL__CORE,
    ADDR_SPACE_I3C1,
    ADDR_SPACE_I3C0,
    ADDR_SPACE_USBDEV,
    ADDR_SPACE_SPI_HOST1,
    ADDR_SPACE_SPI_HOST0,
    ADDR_SPACE_PERI[0],
    ADDR_SPACE_SRAM_CTRL_SEC__RAM,
    ADDR_SPACE_SRAM_CTRL_MAIN__RAM,
    ADDR_SPACE_RV_DM__REGS,
    ADDR_SPACE_RV_DM__MEM,
    ADDR_SPACE_ROM_CTRL__REGS,
    ADDR_SPACE_ROM_CTRL__ROM
  };
  localparam logic [30:0][31:0] MASK = {
    32'd0,
    ADDR_MASK_CHERIOT_MEM_SYS__REGS,
    ADDR_MASK_RV_CORE_IBEX__CFG,
    ADDR_MASK_SRAM_CTRL_META__REGS,
    ADDR_MASK_SRAM_CTRL_SEC__REGS,
    ADDR_MASK_SRAM_CTRL_MAIN__REGS,
    ADDR_MASK_KMAC,
    ADDR_MASK_KEYMGR_DPE,
    ADDR_MASK_OTBN,
    ADDR_MASK_RV_PLIC,
    ADDR_MASK_HMAC,
    ADDR_MASK_EDN1,
    ADDR_MASK_EDN0,
    ADDR_MASK_CSRNG,
    ADDR_MASK_ENTROPY_SRC,
    ADDR_MASK_AES,
    ADDR_MASK_RRAM_MACRO__PRIM,
    ADDR_MASK_RRAM_CTRL__HOST,
    ADDR_MASK_RRAM_CTRL__CORE,
    ADDR_MASK_I3C1,
    ADDR_MASK_I3C0,
    ADDR_MASK_USBDEV,
    ADDR_MASK_SPI_HOST1,
    ADDR_MASK_SPI_HOST0,
    ADDR_MASK_PERI[0],
    ADDR_MASK_SRAM_CTRL_SEC__RAM,
    ADDR_MASK_SRAM_CTRL_MAIN__RAM,
    ADDR_MASK_RV_DM__REGS,
    ADDR_MASK_RV_DM__MEM,
    ADDR_MASK_ROM_CTRL__REGS,
    32'd0
  };

  // Progress limits, in cycles after the start of the phase
  localparam logic [2:0] LIM_REQ_ASYNC     = 3'd5;
  localparam logic [2:0] LIM_RSP_ASYNC     = 3'd4;
  localparam logic [2:0] LIM_SBA_REQ       = 3'd3;
  localparam logic [2:0] LIM_SBA_REQ_ASYNC = 3'd6;
  localparam logic [2:0] LIM_SBA_RSP       = 3'd3;
  localparam logic [2:0] LIM_SBA_RSP_ASYNC = 3'd7;
  localparam logic [2:0] LIM_SBA_ERR       = 3'd4;

  // ------------------------------------------------------------------
  // Functions
  // ------------------------------------------------------------------
  function automatic logic hit1(input int d, input logic [31:0] a);
    logic r;
    r = (a & ~MASK[d]) == BASE[d];
    if (d == I_ROM)   r = (a >= ADDR_SPACE_ROM_CTRL__ROM) && (a < ROM_END);
    if (d == I_REVBM) r = (a >= ADDR_SPACE_CHERIOT_MEM_SYS__REVBM) && (a < REVBM_END);
    if (d == I_PERI)  r = ((a & ~ADDR_MASK_PERI[0]) == ADDR_SPACE_PERI[0]) ||
                          ((a & ~ADDR_MASK_PERI[1]) == ADDR_SPACE_PERI[1]);
    return r;
  endfunction

  function automatic logic [30:0] addr_hit(input logic [31:0] a);
    logic [30:0] m;
    m = 31'd0;
    for (int i = 0; i < 31; i++) m[i] = hit1(i, a);
    return m;
  endfunction

  function automatic logic [4:0] enc(input logic [30:0] s);
    logic [4:0] r;
    r = (s == 31'd0) ? MISS : 5'd0;
    for (int i = 0; i < 31; i++) if (s[i]) r = r | 5'(i);
    return r;
  endfunction

  // What must pass unchanged, without a_source. a_data does not count for a Get.
  function automatic logic [98:0] a_body(input tlul_pkg::tl_h2d_t t);
    return {t.a_opcode, t.a_param, t.a_size, t.a_address, t.a_mask, t.a_user,
            (t.a_opcode == tlul_pkg::Get) ? 32'd0 : t.a_data};
  endfunction

  // What must pass unchanged, without d_source. d_data only counts for AccessAckData.
  function automatic logic [55:0] d_body(input tlul_pkg::tl_d2h_t t);
    return {t.d_opcode, t.d_param, t.d_size, t.d_sink, t.d_user, t.d_error,
            (t.d_opcode == tlul_pkg::AccessAckData) ? t.d_data : 32'd0};
  endfunction

  function automatic logic [63:0] d_pay(input tlul_pkg::tl_d2h_t t);
    return {t.d_opcode, t.d_param, t.d_size, t.d_source, t.d_sink, t.d_data, t.d_user, t.d_error};
  endfunction

  // Request d on a device port is request h of a host, with the source shifted left
  function automatic logic req_same(input tlul_pkg::tl_h2d_t d, input tlul_pkg::tl_h2d_t h,
                                    input logic sub2);
    logic src;
    src = sub2 ? (d.a_source[7:2] == h.a_source[5:0]) : (d.a_source[7:1] == h.a_source[6:0]);
    return src && (a_body(d) == a_body(h));
  endfunction

  // Response h on a host port is response d of a device, with the source shifted right
  function automatic logic rsp_same(input tlul_pkg::tl_d2h_t h, input tlul_pkg::tl_d2h_t d,
                                    input logic sub2);
    logic src;
    src = h.d_source == (sub2 ? {2'b00, d.d_source[7:2]} : {1'b0, d.d_source[7:1]});
    return src && (d_body(h) == d_body(d));
  endfunction

  // Response p is the correct error response of the crossbar to request r
  function automatic logic err_ok(input tlul_pkg::tl_h2d_t r, input tlul_pkg::tl_d2h_t p);
    logic ok;
    ok = p.d_error && (p.d_source == r.a_source) && (p.d_size == r.a_size) &&
         (p.d_param == 3'd0) && (p.d_user.rsp_intg == tlul_pkg::get_rsp_intg(p));
    if (r.a_opcode == tlul_pkg::Get) begin
      ok = ok && (p.d_opcode == tlul_pkg::AccessAckData);
      if (r.a_user.instr_type == prim_mubi_pkg::MuBi4True) begin
        ok = ok && (p.d_data == tlul_pkg::DataWhenInstrError) &&
             (p.d_user.data_intg == tlul_pkg::get_data_intg(tlul_pkg::DataWhenInstrError));
      end
      if (r.a_user.instr_type == prim_mubi_pkg::MuBi4False) begin
        ok = ok && (p.d_data == tlul_pkg::DataWhenError) &&
             (p.d_user.data_intg == tlul_pkg::get_data_intg(tlul_pkg::DataWhenError));
      end
    end
    if ((r.a_opcode == tlul_pkg::PutFullData) || (r.a_opcode == tlul_pkg::PutPartialData)) begin
      ok = ok && (p.d_opcode == tlul_pkg::AccessAck);
    end
    return ok;
  endfunction

  // ------------------------------------------------------------------
  // Ports as arrays
  // ------------------------------------------------------------------
  tlul_pkg::tl_h2d_t [3:0]  hq;  // host requests
  tlul_pkg::tl_d2h_t [3:0]  hp;  // host responses
  tlul_pkg::tl_h2d_t [30:0] dq;  // device requests
  tlul_pkg::tl_d2h_t [30:0] dp;  // device responses

  assign hq[0] = tl_rv_core_ibex__corei_i;
  assign hq[1] = tl_cheriot_mem_sys__cored_i;
  assign hq[2] = tl_cheriot_mem_sys__tbre_i;
  assign hq[3] = tl_rv_dm__sba_i;
  assign hp[0] = tl_rv_core_ibex__corei_o;
  assign hp[1] = tl_cheriot_mem_sys__cored_o;
  assign hp[2] = tl_cheriot_mem_sys__tbre_o;
  assign hp[3] = tl_rv_dm__sba_o;

  assign dq[I_ROM]       = tl_rom_ctrl__rom_o;
  assign dq[I_ROM_REGS]  = tl_rom_ctrl__regs_o;
  assign dq[I_DM_MEM]    = tl_rv_dm__mem_o;
  assign dq[I_DM_REGS]   = tl_rv_dm__regs_o;
  assign dq[I_SM]        = tl_sram_ctrl_main__ram_o;
  assign dq[I_SS]        = tl_sram_ctrl_sec__ram_o;
  assign dq[I_PERI]      = tl_peri_o;
  assign dq[I_SPI0]      = tl_spi_host0_o;
  assign dq[I_SPI1]      = tl_spi_host1_o;
  assign dq[I_USB]       = tl_usbdev_o;
  assign dq[I_I3C0]      = tl_i3c0_o;
  assign dq[I_I3C1]      = tl_i3c1_o;
  assign dq[I_RRAM_CORE] = tl_rram_ctrl__core_o;
  assign dq[I_RRAM_HOST] = tl_rram_ctrl__host_o;
  assign dq[I_RRAM_PRIM] = tl_rram_macro__prim_o;
  assign dq[I_AES]       = tl_aes_o;
  assign dq[I_ENTROPY]   = tl_entropy_src_o;
  assign dq[I_CSRNG]     = tl_csrng_o;
  assign dq[I_EDN0]      = tl_edn0_o;
  assign dq[I_EDN1]      = tl_edn1_o;
  assign dq[I_HMAC]      = tl_hmac_o;
  assign dq[I_PLIC]      = tl_rv_plic_o;
  assign dq[I_OTBN]      = tl_otbn_o;
  assign dq[I_KEYMGR]    = tl_keymgr_dpe_o;
  assign dq[I_KMAC]      = tl_kmac_o;
  assign dq[I_SM_REGS]   = tl_sram_ctrl_main__regs_o;
  assign dq[I_SS_REGS]   = tl_sram_ctrl_sec__regs_o;
  assign dq[I_META_REGS] = tl_sram_ctrl_meta__regs_o;
  assign dq[I_IBEX_CFG]  = tl_rv_core_ibex__cfg_o;
  assign dq[I_CH_REGS]   = tl_cheriot_mem_sys__regs_o;
  assign dq[I_REVBM]     = tl_cheriot_mem_sys__revbm_o;

  assign dp[I_ROM]       = tl_rom_ctrl__rom_i;
  assign dp[I_ROM_REGS]  = tl_rom_ctrl__regs_i;
  assign dp[I_DM_MEM]    = tl_rv_dm__mem_i;
  assign dp[I_DM_REGS]   = tl_rv_dm__regs_i;
  assign dp[I_SM]        = tl_sram_ctrl_main__ram_i;
  assign dp[I_SS]        = tl_sram_ctrl_sec__ram_i;
  assign dp[I_PERI]      = tl_peri_i;
  assign dp[I_SPI0]      = tl_spi_host0_i;
  assign dp[I_SPI1]      = tl_spi_host1_i;
  assign dp[I_USB]       = tl_usbdev_i;
  assign dp[I_I3C0]      = tl_i3c0_i;
  assign dp[I_I3C1]      = tl_i3c1_i;
  assign dp[I_RRAM_CORE] = tl_rram_ctrl__core_i;
  assign dp[I_RRAM_HOST] = tl_rram_ctrl__host_i;
  assign dp[I_RRAM_PRIM] = tl_rram_macro__prim_i;
  assign dp[I_AES]       = tl_aes_i;
  assign dp[I_ENTROPY]   = tl_entropy_src_i;
  assign dp[I_CSRNG]     = tl_csrng_i;
  assign dp[I_EDN0]      = tl_edn0_i;
  assign dp[I_EDN1]      = tl_edn1_i;
  assign dp[I_HMAC]      = tl_hmac_i;
  assign dp[I_PLIC]      = tl_rv_plic_i;
  assign dp[I_OTBN]      = tl_otbn_i;
  assign dp[I_KEYMGR]    = tl_keymgr_dpe_i;
  assign dp[I_KMAC]      = tl_kmac_i;
  assign dp[I_SM_REGS]   = tl_sram_ctrl_main__regs_i;
  assign dp[I_SS_REGS]   = tl_sram_ctrl_sec__regs_i;
  assign dp[I_META_REGS] = tl_sram_ctrl_meta__regs_i;
  assign dp[I_IBEX_CFG]  = tl_rv_core_ibex__cfg_i;
  assign dp[I_CH_REGS]   = tl_cheriot_mem_sys__regs_i;
  assign dp[I_REVBM]     = tl_cheriot_mem_sys__revbm_i;

  // ------------------------------------------------------------------
  // Handshakes and address decoding
  // ------------------------------------------------------------------
  logic [3:0]       av, hacc, hdv, hdr, hrsp, herr, miss;
  logic [3:0][30:0] sel;
  logic [3:0][4:0]  ix;
  always_comb begin
    for (int h = 0; h < 4; h++) begin
      av[h]   = hq[h].a_valid;
      hacc[h] = hq[h].a_valid && hp[h].a_ready;
      hdv[h]  = hp[h].d_valid;
      hdr[h]  = hq[h].d_ready;
      hrsp[h] = hp[h].d_valid && hq[h].d_ready;
      herr[h] = hp[h].d_error;
      sel[h]  = addr_hit(hq[h].a_address) & CONN[h];
      miss[h] = sel[h] == 31'd0;
      ix[h]   = enc(sel[h]);
    end
  end

  logic [30:0] dav, dar, dhs, ddv, ddr, drs, derr, dhit;
  always_comb begin
    for (int i = 0; i < 31; i++) begin
      dav[i]  = dq[i].a_valid;
      dar[i]  = dp[i].a_ready;
      dhs[i]  = dq[i].a_valid && dp[i].a_ready;
      ddv[i]  = dp[i].d_valid;
      ddr[i]  = dq[i].d_ready;
      drs[i]  = dp[i].d_valid && dq[i].d_ready;
      derr[i] = dp[i].d_error;
      dhit[i] = hit1(i, dq[i].a_address);
    end
  end

  // ------------------------------------------------------------------
  // History since reset
  // ------------------------------------------------------------------
  logic        after_rst;            // first cycle after reset
  logic [3:0]  seen_q, seen;         // hosts that have driven a_valid
  logic [3:0]  hmis_q;               // host had a request without a device accepted
  logic        sbacc_q;              // sba had a request accepted
  logic [30:0] asent_q;              // asynchronous devices for which a request was accepted
  logic        rsp_q, arsp_q;        // a response was accepted from a device / asynchronous device
  logic        derr_q, derr_b;       // a device has driven d_error
  logic [30:0] dav_q, w_q, accd, accd_q;
  logic        rw3_q;
  logic [63:0] rpay3_q;
  logic        solo_s;               // the other hosts have been silent
  always_comb begin
    seen   = seen_q | av;
    solo_s = seen[2:0] == 3'd0;
    derr_b = derr_q || (|(ddv & derr));
    accd   = 31'd0;
    for (int h = 0; h < 3; h++) if (hacc[h]) accd = accd | sel[h];
  end
  always_ff @(posedge clk_main_i or negedge rst_main_ni) begin
    if (!rst_main_ni) begin
      after_rst <= 1'b1;
      seen_q    <= 4'd0;
      hmis_q    <= 4'd0;
      sbacc_q   <= 1'b0;
      asent_q   <= 31'd0;
      rsp_q     <= 1'b0;
      arsp_q    <= 1'b0;
      derr_q    <= 1'b0;
      dav_q     <= 31'd0;
      w_q       <= 31'd0;
      accd_q    <= 31'd0;
      rw3_q     <= 1'b0;
      rpay3_q   <= 64'd0;
    end else begin
      after_rst <= 1'b0;
      seen_q    <= seen;
      hmis_q    <= hmis_q | (hacc & miss);
      sbacc_q   <= sbacc_q || hacc[3];
      asent_q   <= asent_q | (D_ASYNC & (accd | (hacc[3] ? sel[3] : 31'd0)));
      rsp_q     <= rsp_q || (|drs);
      arsp_q    <= arsp_q || (|(drs & D_ASYNC));
      derr_q    <= derr_b;
      dav_q     <= dav;
      w_q       <= dav & ~dar;
      accd_q    <= accd;
      rw3_q     <= hdv[3] && !hdr[3];
      rpay3_q   <= d_pay(hp[3]);
    end
  end

  // ------------------------------------------------------------------
  // Outstanding requests per host: 0, 1, 2 are exact, 3 means not known until reset
  // ------------------------------------------------------------------
  logic [3:0][1:0] cnt;
  logic [2:0][4:0] tq;               // device of the last accepted request
  logic [3:0]      cnz, kn;
  logic [2:0]      go, ostall, os_q, oth, ireq;
  logic [2:0]      errw;             // the crossbar itself owes this host an error response
  always_comb begin
    for (int h = 0; h < 4; h++) begin
      cnz[h] = cnt[h] != 2'd0;
      kn[h]  = (cnt[h] == 2'd1) || (cnt[h] == 2'd2);
    end
    for (int h = 0; h < 3; h++) begin
      go[h]     = av[h] && ((cnt[h] == 2'd0) || (kn[h] && (ix[h] == tq[h])));
      ostall[h] = av[h] && kn[h] && (ix[h] != tq[h]) && !((cnt[h] == 2'd1) && hrsp[h]);
      errw[h]   = kn[h] && (tq[h] == MISS);
      oth[h] = 1'b0;
      for (int k = 0; k < 3; k++) begin
        if ((k != h) && av[k] && (|(sel[h] & sel[k]))) oth[h] = 1'b1;
      end
      // Nothing is in the way of this request
      ireq[h] = go[h] &&
                ((miss[h] && (cnt[h] == 2'd0)) ||
                 (!seen_q[3] && !oth[h] &&
                  ((|(sel[h] & D_MAIN & ~dav)) || (sel[h][I_ROM] && !dav_q[I_ROM]) ||
                   ((|(sel[h] & D_ASYNC)) && (asent_q == 31'd0)))));
    end
  end
  always_ff @(posedge clk_main_i or negedge rst_main_ni) begin
    if (!rst_main_ni) begin
      cnt  <= '0;
      tq   <= '0;
      os_q <= 3'd0;
    end else begin
      for (int h = 0; h < 4; h++) begin
        if (cnt[h] != 2'd3) begin
          if (hrsp[h] && (cnt[h] == 2'd0)) cnt[h] <= 2'd3;
          else if (hacc[h] && !hrsp[h]) cnt[h] <= cnt[h] + 2'd1;
          else if (!hacc[h] && hrsp[h]) cnt[h] <= cnt[h] - 2'd1;
        end
      end
      for (int h = 0; h < 3; h++) begin
        if (hacc[h]) tq[h] <= ix[h];
        os_q[h] <= ostall[h];
      end
    end
  end

  // ------------------------------------------------------------------
  // SRAM ram ports (index 0 main, 1 sec): everything passes in the same cycle
  // ------------------------------------------------------------------
  tlul_pkg::tl_h2d_t [1:0] sq;
  tlul_pkg::tl_d2h_t [1:0] sp;
  tlul_pkg::tl_h2d_t [2:0] sqh;
  tlul_pkg::tl_d2h_t [2:0] sph;
  logic [1:0]           sav, shs, sdv, st_q, sone, ssok, sany, rrdue, rrok;
  logic [1:0][1:0]      subq;
  logic [1:0][2:0]      sreq, sreq_q, sacc, sgo, sout;
  logic [1:0][2:0][1:0] rr;
  logic [2:0][1:0]      stg;         // sub-source of the last SRAM request of a host
  logic [2:0]           spay, sown, sret;
  logic                 nolost;
  assign sq[0] = dq[I_SM];
  assign sq[1] = dq[I_SS];
  assign sp[0] = dp[I_SM];
  assign sp[1] = dp[I_SS];
  assign sav = {dav[I_SS], dav[I_SM]};
  assign shs = {dhs[I_SS], dhs[I_SM]};
  assign sdv = {ddv[I_SS], ddv[I_SM]};
  always_comb begin
    nolost = (cnt[0] != 2'd3) && (cnt[1] != 2'd3) && (cnt[2] != 2'd3);
    for (int h = 0; h < 3; h++) begin
      sreq[0][h] = av[h] && sel[h][I_SM];
      sreq[1][h] = av[h] && sel[h][I_SS];
      sacc[0][h] = hacc[h] && sel[h][I_SM];
      sacc[1][h] = hacc[h] && sel[h][I_SS];
      sgo[0][h]  = go[h] && sel[h][I_SM];
      sgo[1][h]  = go[h] && sel[h][I_SS];
      sout[0][h] = kn[h] && (tq[h] == 5'(I_SM));
      sout[1][h] = kn[h] && (tq[h] == 5'(I_SS));
      sqh[h]     = sel[h][I_SM] ? sq[0] : sq[1];
      spay[h]    = sqh[h].a_valid && req_same(sqh[h], hq[h], 1'b1);
      sph[h]     = sout[0][h] ? sp[0] : sp[1];
      sown[h]    = (sout[0][h] || sout[1][h]) && sph[h].d_valid &&
                   (sph[h].d_source[1:0] == stg[h]);
      sret[h]    = hdv[h] && rsp_same(hp[h], sph[h], 1'b1) &&
                   ((sout[0][h] ? ddr[I_SM] : ddr[I_SS]) == hdr[h]);
    end
    for (int s = 0; s < 2; s++) begin
      sone[s]  = (sacc[s] & (sacc[s] - 3'd1)) == 3'd0;
      sany[s]  = (|sacc[s]) && (|sout[s]);
      ssok[s]  = 1'b1;
      rrdue[s] = 1'b0;
      rrok[s]  = 1'b1;
      for (int h = 0; h < 3; h++) begin
        for (int k = 0; k < 3; k++) begin
          if (sacc[s][h] && sout[s][k] &&
              ((sq[s].a_source[1:0] == stg[k]) != (h == k))) ssok[s] = 1'b0;
        end
        if (sgo[s][h] && (rr[s][h] == 2'd3) && shs[s]) begin
          rrdue[s] = 1'b1;
          if (!hacc[h]) rrok[s] = 1'b0;
        end
      end
    end
  end
  always_ff @(posedge clk_main_i or negedge rst_main_ni) begin
    if (!rst_main_ni) begin
      st_q   <= 2'd0;
      subq   <= '0;
      sreq_q <= '0;
      rr     <= '0;
      stg    <= '0;
    end else begin
      for (int s = 0; s < 2; s++) begin
        st_q[s]   <= sav[s] && !shs[s];
        subq[s]   <= sq[s].a_source[1:0];
        sreq_q[s] <= sreq[s];
        for (int h = 0; h < 3; h++) begin
          if (!sgo[s][h] || hacc[h]) rr[s][h] <= 2'd0;
          else if (shs[s] && (rr[s][h] != 2'd3)) rr[s][h] <= rr[s][h] + 2'd1;
        end
      end
      for (int h = 0; h < 3; h++) begin
        if (sacc[0][h] || sacc[1][h]) stg[h] <= sqh[h].a_source[1:0];
      end
    end
  end

  // rom_ctrl.rom: a request passes in the same cycle if the request FIFO is empty
  logic [1:0] rpass;
  logic       rpass_ok;
  always_comb begin
    rpass_ok = dav[I_ROM];
    for (int h = 0; h < 2; h++) begin
      rpass[h] = hacc[h] && sel[h][I_ROM] && !dav_q[I_ROM];
      if (rpass[h] && !req_same(dq[I_ROM], hq[h], 1'b1)) rpass_ok = 1'b0;
    end
  end

  // ------------------------------------------------------------------
  // Tracker of one transaction.
  // corei, cored, tbre: any request that finds the host without an outstanding request and the
  // request FIFO of the device empty. The FIFO of the device has it when the host sees a_ready.
  // sba: its first request since reset, while the other hosts are silent.
  // ------------------------------------------------------------------
  logic              t_on, t_snt, t_got, t_q, rdn, sb_snt;
  logic [1:0]        t_h, n_h;
  logic [4:0]        fx;
  logic [2:0]        t_age;
  logic [7:0]        tag, rtag;
  tlul_pkg::tl_h2d_t rw, dqf;
  tlul_pkg::tl_d2h_t gw, dpf, hpt;
  logic [$bits(tlul_pkg::tl_h2d_t)-1:0] dqf_v;
  logic [$bits(tlul_pkg::tl_d2h_t)-1:0] dpf_v;
  logic [3:0]        cap;
  logic [30:0]       fxo;
  logic              t_start, t_dir, f_miss, f_async, f_sync, f_sram, f_sub2;
  logic              fav, fhs, frs, r_cap, t_hdv, q_ok, p_ok, e_ok;
  always_comb begin
    fxo   = ONE << fx;
    dqf_v = '0;
    dpf_v = '0;
    for (int i = 0; i < 31; i++) begin
      if (fxo[i]) dqf_v = dqf_v | dq[i];
      if (fxo[i]) dpf_v = dpf_v | dp[i];
    end
  end
  assign dqf = dqf_v;
  assign dpf = dpf_v;
  always_comb begin
    for (int h = 0; h < 3; h++) begin
      cap[h] = hacc[h] && (cnt[h] == 2'd0) && !hrsp[h] &&
               (miss[h] || (sel[h][I_ROM] && !dav_q[I_ROM]) || (|(sel[h] & D_MAIN & ~dav)) ||
                ((|(sel[h] & D_ASYNC)) && (asent_q == 31'd0)));
    end
    cap[3]  = hacc[3] && !sbacc_q && solo_s;
    n_h     = cap[0] ? 2'd0 : (cap[1] ? 2'd1 : (cap[2] ? 2'd2 : 2'd3));
    t_start = !t_on && (|cap);

    t_dir   = t_h != 2'd3;
    f_miss  = fx == MISS;
    f_async = |(fxo & D_ASYNC);
    f_sync  = !f_miss && !f_async;
    f_sram  = |(fxo & D_SRAM);
    f_sub2  = |(fxo & D_SUB2);
    fav     = |(dav & fxo);
    fhs     = |(dhs & fxo);
    frs     = |(drs & fxo);
    hpt     = hp[t_h];
    t_hdv   = hpt.d_valid;
    // The response of the device to the tracked request, also in the cycle in which the device
    // accepts the request. Only an SRAM ram port has to answer in a later cycle: the crossbar
    // takes an SRAM response to sba in the cycle of the request, but does not deliver it.
    rtag    = t_snt ? tag : dqf.a_source;
    r_cap   = t_on && !t_got && frs && (t_snt || (fhs && !f_sram)) && (dpf.d_source == rtag) &&
              (t_dir ? (!t_hdv && (!f_async || !arsp_q)) : !rsp_q);
    q_ok    = req_same(dqf, rw, f_sub2);
    p_ok    = rsp_same(hpt, gw, f_sub2);
    e_ok    = err_ok(rw, hpt);
  end
  always_ff @(posedge clk_main_i or negedge rst_main_ni) begin
    if (!rst_main_ni) begin
      t_on   <= 1'b0;
      t_snt  <= 1'b0;
      t_got  <= 1'b0;
      t_q    <= 1'b0;
      rdn    <= 1'b0;
      sb_snt <= 1'b0;
      t_h    <= 2'd0;
      fx     <= 5'd0;
      t_age  <= 3'd0;
      tag    <= 8'd0;
      rw     <= '0;
      gw     <= '0;
    end else begin
      rdn <= t_on && t_dir && f_sync && t_got && t_q && !frs && hrsp[t_h];
      if (t_on && !t_dir && solo_s && !t_snt && fhs) sb_snt <= 1'b1;
      if (t_start) begin
        t_on  <= 1'b1;
        t_h   <= n_h;
        fx    <= ix[n_h];
        rw    <= hq[n_h];
        t_snt <= (n_h != 2'd3) && sel[n_h][I_ROM] && dhs[I_ROM];
        tag   <= dq[I_ROM].a_source;
        t_got <= 1'b0;
        t_q   <= 1'b0;
        t_age <= 3'd1;
      end else begin
        // The end: the host has its answer, sends more, or the inputs are not clear any more.
        // A request without a device stays tracked when corei, cored or tbre sends more: its
        // error response comes first and must not change while the host lets it wait.
        if (hrsp[t_h] || (hacc[t_h] && !(t_dir && f_miss)) || (frs && !t_got && !r_cap) ||
            (!t_dir && !solo_s)) begin
          t_on <= 1'b0;
        end
        if (t_on && !t_snt && fhs) begin
          t_snt <= 1'b1;
          tag   <= dqf.a_source;
        end
        if (r_cap) begin
          t_got <= 1'b1;
          t_q   <= 1'b1;
          gw    <= dpf;
          t_age <= 3'd1;
        end else begin
          if (frs) t_q <= 1'b0;
          if (t_age != 3'd7) t_age <= t_age + 3'd1;
        end
      end
    end
  end

  // ==================================================================
  // Reset
  // ==================================================================
  a_rst_main_dev_idle: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) after_rst |-> (dav & D_MAIN) == 31'd0);
  a_rst_async_dev_idle: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) after_rst |-> (dav & D_ASYNC) == 31'd0);
  a_rst_pass_dev_idle: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) after_rst && (av[2:0] == 3'd0) |-> (dav & (D_ROM | D_SRAM)) == 31'd0);
  a_rst_sba_rsp_idle: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) after_rst |-> !hdv[3]);
  a_rst_host_rsp_idle: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) after_rst && (sdv == 2'd0) |-> hdv[2:0] == 3'd0);
  a_rst_clears_outstanding: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) after_rst && ((|sreq[0]) || (|sreq[1])) |-> (sav[0] || !(|sreq[0])) && (sav[1] || !(|sreq[1])));
  c_rst_with_outstanding: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) after_rst && (|sreq[0]) && $past(|kn, 2));

  // ==================================================================
  // Handshake
  // ==================================================================
  // A waiting request stays valid. Its payload is compared in every waiting cycle by
  // a_req_payload_direct, a_req_payload_async and a_req_payload_first_sba.
  a_req_hold_main_dev: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|(w_q & D_MAIN)) |-> (w_q & D_MAIN & ~dav) == 31'd0);
  a_req_hold_async_dev: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|(w_q & D_ASYNC)) |-> (w_q & D_ASYNC & ~dav) == 31'd0);
  a_req_hold_rom: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) w_q[I_ROM] |-> dav[I_ROM]);
  // A stalled SRAM port keeps showing the same host, if no host withdraws its request
  a_req_hold_sram_main: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) st_q[0] && !seen_q[3] && nolost && ((sreq_q[0] & ~sreq[0]) == 3'd0) |-> sav[0] && (sq[0].a_source[1:0] == subq[0]));
  a_req_hold_sram_sec: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) st_q[1] && !seen_q[3] && nolost && ((sreq_q[1] & ~sreq[1]) == 3'd0) |-> sav[1] && (sq[1].a_source[1:0] == subq[1]));
  a_rsp_hold_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) rw3_q |-> hdv[3] && (d_pay(hp[3]) == rpay3_q));

  a_sram_main_accept: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|sacc[0]) |-> shs[0] && sone[0]);
  a_sram_sec_accept: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|sacc[1]) |-> shs[1] && sone[1]);
  a_sram_req_same_cycle_corei: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) go[0] && (|(sel[0] & D_SRAM)) |-> |(dav & sel[0]));
  a_sram_req_same_cycle_cored: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) go[1] && (|(sel[1] & D_SRAM)) |-> |(dav & sel[1]));
  a_sram_req_same_cycle_tbre: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) go[2] && (|(sel[2] & D_SRAM)) |-> |(dav & sel[2]));

  a_req_registered_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (seen_q == 4'd0) && (av == 4'b1000) |-> dav == 31'd0);
  // Before the first response of a device, only the crossbar itself can have answered
  a_no_spurious_rsp: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !rsp_q && (sdv == 2'd0) && (|hdv[2:0]) |-> (hdv[2:0] & ~(hmis_q[2:0] & cnz[2:0])) == 3'd0);
  a_rsp_registered_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !rsp_q && hdv[3] |-> hmis_q[3] && cnz[3]);

  a_order_stall_corei: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) ostall[0] |-> !hacc[0]);
  a_order_stall_cored: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) ostall[1] |-> !hacc[1]);
  a_order_stall_tbre: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) ostall[2] |-> !hacc[2]);
  a_order_one_device_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) solo_s && sb_snt && !rsp_q && (cnt[3] != 2'd3) && (|dav) |-> (dav & ~fxo) == 31'd0);

  a_rr_sram_main: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) rrdue[0] |-> rrok[0]);
  a_rr_sram_sec: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) rrdue[1] |-> rrok[1]);

  a_no_spurious_req_main_dev: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !seen_q[3] && (|(dav & D_MAIN & ~dav_q)) |-> (dav & D_MAIN & ~dav_q & ~accd_q) == 31'd0);
  a_no_spurious_req_async_dev: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|(dav & D_ASYNC)) |-> (dav & D_ASYNC & ~asent_q) == 31'd0);
  a_no_spurious_req_rom: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !seen_q[3] && dav[I_ROM] && !dav_q[I_ROM] |-> (av[0] && sel[0][I_ROM]) || (av[1] && sel[1][I_ROM]));
  a_no_spurious_req_sram: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !seen_q[3] && (|sav) |-> (!sav[0] || (|sreq[0])) && (!sav[1] || (|sreq[1])) && (!shs[0] || (|sacc[0])) && (!shs[1] || (|sacc[1])));
  // While a request is pending, its a_source does not appear again on the device port
  a_src_unique: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_sync && t_snt && fav && !av[t_h] |-> dqf.a_source != tag);
  // After the only response was taken, the host does not see it again
  a_rsp_once: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) rdn |-> !t_hdv);

  // ==================================================================
  // Data
  // ==================================================================
  a_addr_mem: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|(dav & G_MEM)) |-> (dav & G_MEM & ~dhit) == 31'd0);
  a_addr_async: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|(dav & D_ASYNC)) |-> (dav & D_ASYNC & ~dhit) == 31'd0);
  a_addr_sec: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|(dav & G_SEC)) |-> (dav & G_SEC & ~dhit) == 31'd0);
  a_addr_cfg: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|(dav & G_CFG)) |-> (dav & G_CFG & ~dhit) == 31'd0);
  a_connect_corei: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (seen[3:1] == 3'd0) && (|dav) |-> (dav & ~C_COREI) == 31'd0);
  a_connect_tbre: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !seen[3] && (seen[1:0] == 2'd0) && (|dav) |-> (dav & ~C_TBRE) == 31'd0);

  a_req_payload_sram_corei: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) hacc[0] && (|(sel[0] & D_SRAM)) |-> spay[0]);
  a_req_payload_sram_cored: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) hacc[1] && (|(sel[1] & D_SRAM)) |-> spay[1]);
  a_req_payload_sram_tbre: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) hacc[2] && (|(sel[2] & D_SRAM)) |-> spay[2]);
  a_req_payload_rom_pass: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|rpass) |-> rpass_ok);
  a_req_payload_direct: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_sync && !t_snt && fav |-> q_ok);
  a_req_payload_async: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_async && !t_snt && fav |-> q_ok);
  a_req_payload_first_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && !t_dir && solo_s && (|dav) |-> !t_snt && (dav == fxo) && (f_async || q_ok));

  a_subsrc_range_rom: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) dav[I_ROM] |-> dq[I_ROM].a_source[1:0] != 2'd3);
  a_subsrc_range_rv_dm_mem: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) dav[I_DM_MEM] |-> dq[I_DM_MEM].a_source[1:0] != 2'd3);
  a_subsrc_unique_sram_main: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) sany[0] |-> ssok[0]);
  a_subsrc_unique_sram_sec: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) sany[1] |-> ssok[1]);

  a_rsp_payload_sram_corei: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) sown[0] |-> sret[0]);
  a_rsp_payload_sram_cored: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) sown[1] |-> sret[1]);
  a_rsp_payload_sram_tbre: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) sown[2] |-> sret[2]);
  a_rsp_payload_direct: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_sync && t_got && t_hdv |-> p_ok);
  a_rsp_payload_async: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_async && t_got && t_hdv |-> p_ok);
  

  // ==================================================================
  // Errors and integrity
  // ==================================================================
  // Checked in every cycle in which the error response waits, also if the host sends more
  a_err_rsp_direct: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_miss && t_hdv |-> e_ok);
  a_err_rsp_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && !t_dir && f_miss && !rsp_q && t_hdv |-> e_ok);
  a_no_false_err: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !derr_b && (|hdv) |-> (hdv & herr & ~hmis_q) == 4'd0);
  // Every accepted request without a device gets a response, not only the first one
  a_err_answer_direct: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) (|errw) |-> (errw & ~hdv[2:0]) == 3'd0);

  // ==================================================================
  // Progress
  // For sba, !rsp_q means that no device has sent a response before it had a request.
  // ==================================================================
  a_req_accept_idle: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !after_rst && (|ireq) |-> (ireq & ~hacc[2:0]) == 3'd0);
  a_rsp_accept_idle: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) !after_rst && !rsp_q && (|(ddv & ~D_SRAM)) |-> (ddv & ~D_SRAM & ~ddr) == 31'd0);
  a_fwd_bounded_direct: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_sync && !t_snt |-> fav);
  a_fwd_bounded_async: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_async && !t_snt && (t_age >= LIM_REQ_ASYNC) |-> fav);
  a_fwd_bounded_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && !t_dir && solo_s && !rsp_q && !f_miss && !t_snt && (t_age >= (f_async ? LIM_SBA_REQ_ASYNC : LIM_SBA_REQ)) |-> fav);
  a_rsp_bounded_direct: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_sync && t_got |-> t_hdv);
  a_rsp_bounded_async: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_async && t_got && (t_age >= LIM_RSP_ASYNC) |-> t_hdv);
  a_rsp_bounded_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && !t_dir && solo_s && t_got && (t_age >= (f_async ? LIM_SBA_RSP_ASYNC : LIM_SBA_RSP)) |-> t_hdv);
  a_err_bounded_direct: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && t_dir && f_miss |-> t_hdv);
  a_err_bounded_sba: assert property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && !t_dir && f_miss && !rsp_q && (t_age >= LIM_SBA_ERR) |-> t_hdv);

  // ==================================================================
  // Covers
  // ==================================================================
  c_trip_corei_rom: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && (t_h == 2'd0) && fxo[I_ROM] && t_got && hrsp[0]);
  c_trip_corei_sram_main: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) sown[0] && sout[0][0] && hrsp[0]);
  c_trip_cored_hmac: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && (t_h == 2'd1) && fxo[I_HMAC] && t_got && hrsp[1]);
  c_trip_cored_spi_host0: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && (t_h == 2'd1) && fxo[I_SPI0] && t_got && hrsp[1]);
  c_trip_tbre_rram_host: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && (t_h == 2'd2) && fxo[I_RRAM_HOST] && t_got && hrsp[2]);
  c_trip_sba_rv_dm_regs: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && (t_h == 2'd3) && fxo[I_DM_REGS] && t_got && hrsp[3]);
  c_sba_write_sram_main: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) solo_s && dhs[I_SM] && (sq[0].a_opcode == tlul_pkg::PutFullData));
  c_sba_write_sram_sec: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) solo_s && dhs[I_SS] && (sq[1].a_opcode == tlul_pkg::PutFullData));
  c_peri_high_range: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) dhs[I_PERI] && ((dq[I_PERI].a_address & ~ADDR_MASK_PERI[1]) == ADDR_SPACE_PERI[1]));
  c_rom_last_word: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) dhs[I_ROM] && (dq[I_ROM].a_address == (ROM_END - 32'd4)));
  c_revbm_last_word: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) dhs[I_REVBM] && (dq[I_REVBM].a_address == (REVBM_END - 32'd4)));
  c_err_after_rom: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && f_miss && t_hdv && (rw.a_address == ROM_END));
  c_err_after_revbm: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && f_miss && t_hdv && (rw.a_address == REVBM_END));
  c_err_corei_unconnected: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && (t_h == 2'd0) && f_miss && t_hdv && (rw.a_address == ADDR_SPACE_HMAC));
  // An error response waits while the host already asks for the next address without a device
  c_err_rsp_waits: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) |(errw & hdv[2:0] & ~hdr[2:0] & av[2:0] & miss[2:0]));
  c_rom_req_same_cycle: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) (seen_q == 4'd0) && (|av) && dav[I_ROM]);
  c_contend_sram_main: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) (&sreq[0]) && (|sacc[0]));
  c_dev_stalls_req: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) |(w_q & dhs));
  c_host_stalls_rsp: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) rw3_q && hrsp[3]);
  c_two_outstanding: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) (cnt[1] == 2'd2) && (tq[1] != MISS));
  c_order_stall_released: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) |(os_q & hacc[2:0]));
  c_dev_error_sram: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) sown[1] && hdv[1] && herr[1]);
  c_dev_error_async: cover property (@(posedge clk_main_i) disable iff (!rst_main_ni) t_on && f_async && t_got && t_hdv && hpt.d_error);
endmodule

bind xbar_main xbar_main_checker u_xbar_main_checker (
  .clk_main_i(clk_main_i),
  .rst_main_ni(rst_main_ni),
  .tl_rv_core_ibex__corei_i(tl_rv_core_ibex__corei_i),
  .tl_rv_core_ibex__corei_o(tl_rv_core_ibex__corei_o),
  .tl_cheriot_mem_sys__cored_i(tl_cheriot_mem_sys__cored_i),
  .tl_cheriot_mem_sys__cored_o(tl_cheriot_mem_sys__cored_o),
  .tl_cheriot_mem_sys__tbre_i(tl_cheriot_mem_sys__tbre_i),
  .tl_cheriot_mem_sys__tbre_o(tl_cheriot_mem_sys__tbre_o),
  .tl_rv_dm__sba_i(tl_rv_dm__sba_i),
  .tl_rv_dm__sba_o(tl_rv_dm__sba_o),
  .tl_rv_dm__regs_o(tl_rv_dm__regs_o),
  .tl_rv_dm__regs_i(tl_rv_dm__regs_i),
  .tl_rv_dm__mem_o(tl_rv_dm__mem_o),
  .tl_rv_dm__mem_i(tl_rv_dm__mem_i),
  .tl_rom_ctrl__rom_o(tl_rom_ctrl__rom_o),
  .tl_rom_ctrl__rom_i(tl_rom_ctrl__rom_i),
  .tl_rom_ctrl__regs_o(tl_rom_ctrl__regs_o),
  .tl_rom_ctrl__regs_i(tl_rom_ctrl__regs_i),
  .tl_peri_o(tl_peri_o),
  .tl_peri_i(tl_peri_i),
  .tl_spi_host0_o(tl_spi_host0_o),
  .tl_spi_host0_i(tl_spi_host0_i),
  .tl_spi_host1_o(tl_spi_host1_o),
  .tl_spi_host1_i(tl_spi_host1_i),
  .tl_i3c0_o(tl_i3c0_o),
  .tl_i3c0_i(tl_i3c0_i),
  .tl_i3c1_o(tl_i3c1_o),
  .tl_i3c1_i(tl_i3c1_i),
  .tl_usbdev_o(tl_usbdev_o),
  .tl_usbdev_i(tl_usbdev_i),
  .tl_rram_ctrl__core_o(tl_rram_ctrl__core_o),
  .tl_rram_ctrl__core_i(tl_rram_ctrl__core_i),
  .tl_rram_macro__prim_o(tl_rram_macro__prim_o),
  .tl_rram_macro__prim_i(tl_rram_macro__prim_i),
  .tl_rram_ctrl__host_o(tl_rram_ctrl__host_o),
  .tl_rram_ctrl__host_i(tl_rram_ctrl__host_i),
  .tl_hmac_o(tl_hmac_o),
  .tl_hmac_i(tl_hmac_i),
  .tl_kmac_o(tl_kmac_o),
  .tl_kmac_i(tl_kmac_i),
  .tl_aes_o(tl_aes_o),
  .tl_aes_i(tl_aes_i),
  .tl_entropy_src_o(tl_entropy_src_o),
  .tl_entropy_src_i(tl_entropy_src_i),
  .tl_csrng_o(tl_csrng_o),
  .tl_csrng_i(tl_csrng_i),
  .tl_edn0_o(tl_edn0_o),
  .tl_edn0_i(tl_edn0_i),
  .tl_edn1_o(tl_edn1_o),
  .tl_edn1_i(tl_edn1_i),
  .tl_rv_plic_o(tl_rv_plic_o),
  .tl_rv_plic_i(tl_rv_plic_i),
  .tl_otbn_o(tl_otbn_o),
  .tl_otbn_i(tl_otbn_i),
  .tl_keymgr_dpe_o(tl_keymgr_dpe_o),
  .tl_keymgr_dpe_i(tl_keymgr_dpe_i),
  .tl_rv_core_ibex__cfg_o(tl_rv_core_ibex__cfg_o),
  .tl_rv_core_ibex__cfg_i(tl_rv_core_ibex__cfg_i),
  .tl_sram_ctrl_main__regs_o(tl_sram_ctrl_main__regs_o),
  .tl_sram_ctrl_main__regs_i(tl_sram_ctrl_main__regs_i),
  .tl_sram_ctrl_main__ram_o(tl_sram_ctrl_main__ram_o),
  .tl_sram_ctrl_main__ram_i(tl_sram_ctrl_main__ram_i),
  .tl_sram_ctrl_sec__regs_o(tl_sram_ctrl_sec__regs_o),
  .tl_sram_ctrl_sec__regs_i(tl_sram_ctrl_sec__regs_i),
  .tl_sram_ctrl_meta__regs_o(tl_sram_ctrl_meta__regs_o),
  .tl_sram_ctrl_meta__regs_i(tl_sram_ctrl_meta__regs_i),
  .tl_sram_ctrl_sec__ram_o(tl_sram_ctrl_sec__ram_o),
  .tl_sram_ctrl_sec__ram_i(tl_sram_ctrl_sec__ram_i),
  .tl_cheriot_mem_sys__regs_o(tl_cheriot_mem_sys__regs_o),
  .tl_cheriot_mem_sys__regs_i(tl_cheriot_mem_sys__regs_i),
  .tl_cheriot_mem_sys__revbm_o(tl_cheriot_mem_sys__revbm_o),
  .tl_cheriot_mem_sys__revbm_i(tl_cheriot_mem_sys__revbm_i)
);
