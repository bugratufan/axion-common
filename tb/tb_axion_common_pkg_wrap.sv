////////////////////////////////////////////////////////////////////////////////
// tb_axion_common_pkg_wrap.sv
//
// Thin combinational wrapper that exposes axion_common_pkg constants,
// function outputs and struct metadata on ports so the cocotb testbench
// can inspect them without needing to read internal symbols.
//
// DUT for: tb_axion_common_pkg_cocotb.py
//
// Copyright (c) 2024 Bugra Tufan
// MIT License
////////////////////////////////////////////////////////////////////////////////

module tb_axion_common_pkg_wrap
    import axion_common_pkg::*;
(
    // Simulation heartbeat (required by cocotb/Verilator)
    input  logic        clk,

    // ------------------------------------------------------------------
    // Input: response code under test (for function verification)
    // ------------------------------------------------------------------
    input  logic [1:0]  i_resp,

    // ------------------------------------------------------------------
    // Outputs: AXI4-Lite constants
    // ------------------------------------------------------------------
    output logic [31:0] o_data_width,
    output logic [31:0] o_addr_width,
    output logic [31:0] o_strb_width,

    output logic [1:0]  o_resp_okay,
    output logic [1:0]  o_resp_exokay,
    output logic [1:0]  o_resp_slverr,
    output logic [1:0]  o_resp_decerr,

    // ------------------------------------------------------------------
    // Outputs: utility function results (combinational, driven by i_resp)
    // ------------------------------------------------------------------
    output logic        o_resp_is_ok,
    output logic        o_resp_is_error,

    // ------------------------------------------------------------------
    // Outputs: sampled fields from C_AXI_LITE_M2S_INIT
    // ------------------------------------------------------------------
    output logic        o_m2s_awvalid_init,
    output logic        o_m2s_rready_init,
    output logic [110:0] o_m2s_init,           // the whole constant

    // ------------------------------------------------------------------
    // Outputs: sampled fields from C_AXI_LITE_S2M_INIT
    // ------------------------------------------------------------------
    output logic        o_s2m_bvalid_init,
    output logic        o_s2m_rvalid_init,
    output logic [1:0]  o_s2m_bresp_init,
    output logic [1:0]  o_s2m_rresp_init,
    output logic        o_s2m_awready_init,
    output logic        o_s2m_wready_init,
    output logic        o_s2m_arready_init,
    output logic [31:0] o_s2m_rdata_init,

    // ------------------------------------------------------------------
    // Outputs: packed struct bit widths
    // ------------------------------------------------------------------
    output logic [31:0] o_m2s_width,
    output logic [31:0] o_s2m_width,

    // ---- APB / AHB-Lite additions -----------------------------------------
    input  logic [2:0]  i_hsize,
    input  logic [1:0]  i_addr_lsb,
    input  logic [2:0]  i_prot,
    input  logic [3:0]  i_hprot,
    input  logic [31:0] i_addr,
    input  logic [31:0] i_base,
    input  logic [31:0] i_size_m1,

    output logic [3:0]  o_size_strb,
    output logic [3:0]  o_prot_to_hprot,
    output logic [2:0]  o_hprot_to_prot,
    output logic        o_addr_in_range,

    output logic [31:0] o_apb_widths,          // {8'd0, data, addr, strb widths}
    output logic [7:0]  o_htrans_codes,        // {SEQ, NONSEQ, BUSY, IDLE}
    output logic [8:0]  o_hsize_codes,         // {WORD, HALF, BYTE}
    output logic [23:0] o_hburst_codes,        // {INCR16 ... SINGLE}
    output logic [1:0]  o_hresp_codes,         // {ERROR, OKAY}
    output logic [3:0]  o_hprot_default,
    output logic [15:0] o_ahb_widths,          // {data, addr widths}

    output logic [73:0] o_apb_m2s_init,
    output logic        o_apb_s2m_pready_init,
    output logic        o_apb_s2m_pslverr_init,
    output logic [31:0] o_apb_s2m_prdata_init,

    output logic        o_ahb_m2s_hsel_init,
    output logic [1:0]  o_ahb_m2s_htrans_init,
    output logic [2:0]  o_ahb_m2s_hsize_init,
    output logic [3:0]  o_ahb_m2s_hprot_init,
    output logic        o_ahb_m2s_hready_init,
    output logic        o_ahb_m2s_hwrite_init,
    output logic [2:0]  o_ahb_m2s_hburst_init,
    output logic        o_ahb_m2s_hmastlock_init,
    output logic [31:0] o_ahb_m2s_haddr_init,
    output logic [31:0] o_ahb_m2s_hwdata_init,
    output logic        o_ahb_s2m_hreadyout_init,
    output logic        o_ahb_s2m_hresp_init,
    output logic [31:0] o_ahb_s2m_hrdata_init,

    output logic [31:0] o_apb_m2s_width,
    output logic [31:0] o_apb_s2m_width,
    output logic [31:0] o_ahb_m2s_width,
    output logic [31:0] o_ahb_s2m_width,
    output logic [31:0] o_req_width,
    output logic [31:0] o_rsp_width,
    output logic [72:0] o_req_init,
    output logic [35:0] o_rsp_init,

    // Avalon-MM / Wishbone / OBI
    output logic [31:0] o_avalon_m2s_width,
    output logic [31:0] o_avalon_s2m_width,
    output logic [31:0] o_wb_m2s_width,
    output logic [31:0] o_wb_s2m_width,
    output logic [31:0] o_obi_m2s_width,
    output logic [31:0] o_obi_s2m_width,
    output logic [5:0]  o_avalon_resp_codes,   // {DECODEERR, SLVERR, OKAY}
    output logic [70:0] o_avalon_m2s_init,
    output logic [34:0] o_avalon_s2m_init,
    output logic [70:0] o_wb_m2s_init,
    output logic [34:0] o_wb_s2m_init,
    output logic [69:0] o_obi_m2s_init,
    output logic [34:0] o_obi_s2m_init
);

    // ------------------------------------------------------------------
    // Constants
    // ------------------------------------------------------------------
    assign o_data_width  = C_AXI_DATA_WIDTH;
    assign o_addr_width  = C_AXI_ADDR_WIDTH;
    assign o_strb_width  = C_AXI_STRB_WIDTH;

    assign o_resp_okay   = C_AXI_RESP_OKAY;
    assign o_resp_exokay = C_AXI_RESP_EXOKAY;
    assign o_resp_slverr = C_AXI_RESP_SLVERR;
    assign o_resp_decerr = C_AXI_RESP_DECERR;

    // ------------------------------------------------------------------
    // Utility functions (purely combinational)
    // ------------------------------------------------------------------
    assign o_resp_is_ok    = f_axi_resp_is_ok(i_resp);
    assign o_resp_is_error = f_axi_resp_is_error(i_resp);

    // ------------------------------------------------------------------
    // Init constant fields
    // ------------------------------------------------------------------
    assign o_m2s_awvalid_init = C_AXI_LITE_M2S_INIT.awvalid;
    assign o_m2s_rready_init  = C_AXI_LITE_M2S_INIT.rready;
    assign o_m2s_init         = C_AXI_LITE_M2S_INIT;

    assign o_s2m_bvalid_init  = C_AXI_LITE_S2M_INIT.bvalid;
    assign o_s2m_rvalid_init  = C_AXI_LITE_S2M_INIT.rvalid;
    assign o_s2m_bresp_init   = C_AXI_LITE_S2M_INIT.bresp;
    assign o_s2m_rresp_init   = C_AXI_LITE_S2M_INIT.rresp;
    assign o_s2m_awready_init = C_AXI_LITE_S2M_INIT.awready;
    assign o_s2m_wready_init  = C_AXI_LITE_S2M_INIT.wready;
    assign o_s2m_arready_init = C_AXI_LITE_S2M_INIT.arready;
    assign o_s2m_rdata_init   = C_AXI_LITE_S2M_INIT.rdata;

    // ------------------------------------------------------------------
    // Struct bit widths
    // awaddr(32)+awvalid(1)+awprot(3)+wdata(32)+wstrb(4)+wvalid(1)
    // +bready(1)+araddr(32)+arvalid(1)+arprot(3)+rready(1) = 111
    //
    // awready(1)+wready(1)+bresp(2)+bvalid(1)+arready(1)
    // +rdata(32)+rresp(2)+rvalid(1) = 41
    // ------------------------------------------------------------------
    assign o_m2s_width = $bits(t_axi_lite_m2s);
    assign o_s2m_width = $bits(t_axi_lite_s2m);

    // ---- APB / AHB-Lite additions -------------------------------------------
    assign o_size_strb     = f_ahb_size_to_strb(i_hsize, i_addr_lsb);
    assign o_prot_to_hprot = f_prot_to_hprot(i_prot);
    assign o_hprot_to_prot = f_hprot_to_prot(i_hprot);
    assign o_addr_in_range = f_addr_in_range(i_addr, i_base, i_size_m1);

    assign o_apb_widths    = {8'd0, 8'(C_APB_DATA_WIDTH), 8'(C_APB_ADDR_WIDTH), 8'(C_APB_STRB_WIDTH)};
    assign o_htrans_codes  = {C_AHB_HTRANS_SEQ, C_AHB_HTRANS_NONSEQ, C_AHB_HTRANS_BUSY, C_AHB_HTRANS_IDLE};
    assign o_hsize_codes   = {C_AHB_HSIZE_WORD, C_AHB_HSIZE_HALF, C_AHB_HSIZE_BYTE};
    assign o_hburst_codes  = {C_AHB_HBURST_INCR16, C_AHB_HBURST_WRAP16, C_AHB_HBURST_INCR8,
                              C_AHB_HBURST_WRAP8, C_AHB_HBURST_INCR4, C_AHB_HBURST_WRAP4,
                              C_AHB_HBURST_INCR, C_AHB_HBURST_SINGLE};
    assign o_hresp_codes   = {C_AHB_HRESP_ERROR, C_AHB_HRESP_OKAY};
    assign o_hprot_default = C_AHB_HPROT_DEFAULT;
    assign o_ahb_widths    = {8'(C_AHB_DATA_WIDTH), 8'(C_AHB_ADDR_WIDTH)};

    assign o_apb_m2s_init         = C_APB_M2S_INIT;
    assign o_apb_s2m_pready_init  = C_APB_S2M_INIT.pready;
    assign o_apb_s2m_pslverr_init = C_APB_S2M_INIT.pslverr;
    assign o_apb_s2m_prdata_init  = C_APB_S2M_INIT.prdata;

    assign o_ahb_m2s_hsel_init      = C_AHB_LITE_M2S_INIT.hsel;
    assign o_ahb_m2s_htrans_init    = C_AHB_LITE_M2S_INIT.htrans;
    assign o_ahb_m2s_hsize_init     = C_AHB_LITE_M2S_INIT.hsize;
    assign o_ahb_m2s_hprot_init     = C_AHB_LITE_M2S_INIT.hprot;
    assign o_ahb_m2s_hready_init    = C_AHB_LITE_M2S_INIT.hready;
    assign o_ahb_m2s_hwrite_init    = C_AHB_LITE_M2S_INIT.hwrite;
    assign o_ahb_m2s_hburst_init    = C_AHB_LITE_M2S_INIT.hburst;
    assign o_ahb_m2s_hmastlock_init = C_AHB_LITE_M2S_INIT.hmastlock;
    assign o_ahb_m2s_haddr_init     = C_AHB_LITE_M2S_INIT.haddr;
    assign o_ahb_m2s_hwdata_init    = C_AHB_LITE_M2S_INIT.hwdata;
    assign o_ahb_s2m_hreadyout_init = C_AHB_LITE_S2M_INIT.hreadyout;
    assign o_ahb_s2m_hresp_init     = C_AHB_LITE_S2M_INIT.hresp;
    assign o_ahb_s2m_hrdata_init    = C_AHB_LITE_S2M_INIT.hrdata;

    assign o_avalon_m2s_width  = $bits(t_avalon_m2s);
    assign o_avalon_s2m_width  = $bits(t_avalon_s2m);
    assign o_wb_m2s_width      = $bits(t_wb_m2s);
    assign o_wb_s2m_width      = $bits(t_wb_s2m);
    assign o_obi_m2s_width     = $bits(t_obi_m2s);
    assign o_obi_s2m_width     = $bits(t_obi_s2m);
    assign o_avalon_resp_codes = {C_AVALON_RESP_DECODEERR, C_AVALON_RESP_SLVERR, C_AVALON_RESP_OKAY};
    assign o_avalon_m2s_init   = C_AVALON_M2S_INIT;
    assign o_avalon_s2m_init   = C_AVALON_S2M_INIT;
    assign o_wb_m2s_init       = C_WB_M2S_INIT;
    assign o_wb_s2m_init       = C_WB_S2M_INIT;
    assign o_obi_m2s_init      = C_OBI_M2S_INIT;
    assign o_obi_s2m_init      = C_OBI_S2M_INIT;

    assign o_apb_m2s_width = $bits(t_apb_m2s);
    assign o_apb_s2m_width = $bits(t_apb_s2m);
    assign o_ahb_m2s_width = $bits(t_ahb_lite_m2s);
    assign o_ahb_s2m_width = $bits(t_ahb_lite_s2m);
    assign o_req_width     = $bits(t_axion_req);
    assign o_rsp_width     = $bits(t_axion_rsp);
    assign o_req_init      = C_AXION_REQ_INIT;
    assign o_rsp_init      = C_AXION_RSP_INIT;

endmodule : tb_axion_common_pkg_wrap
