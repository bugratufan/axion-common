////////////////////////////////////////////////////////////////////////////////
// Axion Common Package - SystemVerilog
//
// AXI4-Lite, APB and AHB-Lite bus type definitions and utility functions
//
// Copyright (c) 2024 Bugra Tufan
// MIT License
////////////////////////////////////////////////////////////////////////////////

package axion_common_pkg;

    ////////////////////////////////////////////////////////////////////////////
    // AXI4-Lite Constants
    ////////////////////////////////////////////////////////////////////////////
    localparam int C_AXI_DATA_WIDTH = 32;
    localparam int C_AXI_ADDR_WIDTH = 32;
    localparam int C_AXI_STRB_WIDTH = C_AXI_DATA_WIDTH / 8;

    // AXI Response codes
    localparam logic [1:0] C_AXI_RESP_OKAY   = 2'b00;
    localparam logic [1:0] C_AXI_RESP_EXOKAY = 2'b01;
    localparam logic [1:0] C_AXI_RESP_SLVERR = 2'b10;
    localparam logic [1:0] C_AXI_RESP_DECERR = 2'b11;

    ////////////////////////////////////////////////////////////////////////////
    // AXI4-Lite Master to Slave signals (M2S)
    // Signals driven by master, received by slave
    ////////////////////////////////////////////////////////////////////////////
    typedef struct packed {
        // Write Address Channel
        logic [C_AXI_ADDR_WIDTH-1:0] awaddr;
        logic                        awvalid;
        logic [2:0]                  awprot;

        // Write Data Channel
        logic [C_AXI_DATA_WIDTH-1:0] wdata;
        logic [C_AXI_STRB_WIDTH-1:0] wstrb;
        logic                        wvalid;

        // Write Response Channel
        logic                        bready;

        // Read Address Channel
        logic [C_AXI_ADDR_WIDTH-1:0] araddr;
        logic                        arvalid;
        logic [2:0]                  arprot;

        // Read Data Channel
        logic                        rready;
    } t_axi_lite_m2s;

    ////////////////////////////////////////////////////////////////////////////
    // AXI4-Lite Slave to Master signals (S2M)
    // Signals driven by slave, received by master
    ////////////////////////////////////////////////////////////////////////////
    typedef struct packed {
        // Write Address Channel
        logic                        awready;

        // Write Data Channel
        logic                        wready;

        // Write Response Channel
        logic [1:0]                  bresp;
        logic                        bvalid;

        // Read Address Channel
        logic                        arready;

        // Read Data Channel
        logic [C_AXI_DATA_WIDTH-1:0] rdata;
        logic [1:0]                  rresp;
        logic                        rvalid;
    } t_axi_lite_s2m;

    ////////////////////////////////////////////////////////////////////////////
    // Array types for multiple slaves/masters
    ////////////////////////////////////////////////////////////////////////////
    typedef t_axi_lite_m2s t_axi_lite_m2s_array[];
    typedef t_axi_lite_s2m t_axi_lite_s2m_array[];

    ////////////////////////////////////////////////////////////////////////////
    // Initial/Default values
    // All fields default to 0; bresp/rresp default to C_AXI_RESP_OKAY (2'b00)
    ////////////////////////////////////////////////////////////////////////////
    localparam t_axi_lite_m2s C_AXI_LITE_M2S_INIT = '0;
    localparam t_axi_lite_s2m C_AXI_LITE_S2M_INIT = '0;

    ////////////////////////////////////////////////////////////////////////////
    // APB (AMBA 3 APB / APB4)
    // pstrb and pprot are APB4 signals; an APB3 master leaves them at their
    // initial values and an APB3 slave ignores them.
    ////////////////////////////////////////////////////////////////////////////
    localparam int C_APB_DATA_WIDTH = 32;
    localparam int C_APB_ADDR_WIDTH = 32;
    localparam int C_APB_STRB_WIDTH = C_APB_DATA_WIDTH / 8;

    typedef struct packed {
        logic [C_APB_ADDR_WIDTH-1:0] paddr;
        logic                        psel;
        logic                        penable;
        logic                        pwrite;
        logic [C_APB_DATA_WIDTH-1:0] pwdata;
        logic [C_APB_STRB_WIDTH-1:0] pstrb;
        logic [2:0]                  pprot;
    } t_apb_m2s;

    typedef struct packed {
        logic [C_APB_DATA_WIDTH-1:0] prdata;
        logic                        pready;
        logic                        pslverr;
    } t_apb_s2m;

    typedef t_apb_m2s t_apb_m2s_array[];
    typedef t_apb_s2m t_apb_s2m_array[];

    localparam t_apb_m2s C_APB_M2S_INIT = '0;
    // An idle APB slave is ready and reports no error
    localparam t_apb_s2m C_APB_S2M_INIT = '{prdata: '0, pready: 1'b1, pslverr: 1'b0};

    ////////////////////////////////////////////////////////////////////////////
    // AHB-Lite (AMBA 3 AHB-Lite)
    ////////////////////////////////////////////////////////////////////////////
    localparam int C_AHB_DATA_WIDTH = 32;
    localparam int C_AHB_ADDR_WIDTH = 32;

    // HTRANS encodings
    localparam logic [1:0] C_AHB_HTRANS_IDLE   = 2'b00;
    localparam logic [1:0] C_AHB_HTRANS_BUSY   = 2'b01;
    localparam logic [1:0] C_AHB_HTRANS_NONSEQ = 2'b10;
    localparam logic [1:0] C_AHB_HTRANS_SEQ    = 2'b11;

    // HSIZE encodings supported on a 32-bit data bus
    localparam logic [2:0] C_AHB_HSIZE_BYTE = 3'b000;
    localparam logic [2:0] C_AHB_HSIZE_HALF = 3'b001;
    localparam logic [2:0] C_AHB_HSIZE_WORD = 3'b010;

    // HBURST encodings
    localparam logic [2:0] C_AHB_HBURST_SINGLE = 3'b000;
    localparam logic [2:0] C_AHB_HBURST_INCR   = 3'b001;
    localparam logic [2:0] C_AHB_HBURST_WRAP4  = 3'b010;
    localparam logic [2:0] C_AHB_HBURST_INCR4  = 3'b011;
    localparam logic [2:0] C_AHB_HBURST_WRAP8  = 3'b100;
    localparam logic [2:0] C_AHB_HBURST_INCR8  = 3'b101;
    localparam logic [2:0] C_AHB_HBURST_WRAP16 = 3'b110;
    localparam logic [2:0] C_AHB_HBURST_INCR16 = 3'b111;

    // HRESP encodings
    localparam logic C_AHB_HRESP_OKAY  = 1'b0;
    localparam logic C_AHB_HRESP_ERROR = 1'b1;

    // Default HPROT: privileged data access, not bufferable, not cacheable
    localparam logic [3:0] C_AHB_HPROT_DEFAULT = 4'b0011;

    // Master to Slave signals as seen by a slave:
    //   hsel   : slave select from the decoder
    //   hready : bus-wide HREADY
    typedef struct packed {
        logic                        hsel;
        logic [C_AHB_ADDR_WIDTH-1:0] haddr;
        logic [1:0]                  htrans;
        logic                        hwrite;
        logic [2:0]                  hsize;
        logic [2:0]                  hburst;
        logic [3:0]                  hprot;
        logic                        hmastlock;
        logic [C_AHB_DATA_WIDTH-1:0] hwdata;
        logic                        hready;
    } t_ahb_lite_m2s;

    typedef struct packed {
        logic [C_AHB_DATA_WIDTH-1:0] hrdata;
        logic                        hreadyout;
        logic                        hresp;
    } t_ahb_lite_s2m;

    typedef t_ahb_lite_m2s t_ahb_lite_m2s_array[];
    typedef t_ahb_lite_s2m t_ahb_lite_s2m_array[];

    localparam t_ahb_lite_m2s C_AHB_LITE_M2S_INIT = '{
        hsel:      1'b0,
        haddr:     '0,
        htrans:    C_AHB_HTRANS_IDLE,
        hwrite:    1'b0,
        hsize:     C_AHB_HSIZE_WORD,
        hburst:    C_AHB_HBURST_SINGLE,
        hprot:     C_AHB_HPROT_DEFAULT,
        hmastlock: 1'b0,
        hwdata:    '0,
        hready:    1'b1
    };

    // An idle AHB-Lite slave is ready and responds OKAY
    localparam t_ahb_lite_s2m C_AHB_LITE_S2M_INIT = '{
        hrdata:    '0,
        hreadyout: 1'b1,
        hresp:     C_AHB_HRESP_OKAY
    };

    ////////////////////////////////////////////////////////////////////////////
    // Avalon-MM (waitrequest, no readdatavalid; see axion_common_pkg.vhd)
    ////////////////////////////////////////////////////////////////////////////
    localparam logic [1:0] C_AVALON_RESP_OKAY      = 2'b00;
    localparam logic [1:0] C_AVALON_RESP_SLVERR    = 2'b10;
    localparam logic [1:0] C_AVALON_RESP_DECODEERR = 2'b11;

    typedef struct packed {
        logic [31:0] address;
        logic        read;
        logic        write;
        logic [31:0] writedata;
        logic [3:0]  byteenable;
    } t_avalon_m2s;

    typedef struct packed {
        logic [31:0] readdata;
        logic        waitrequest;
        logic [1:0]  response;
    } t_avalon_s2m;

    localparam t_avalon_m2s C_AVALON_M2S_INIT = '0;
    // an idle Avalon-MM agent holds waitrequest high until it answers
    localparam t_avalon_s2m C_AVALON_S2M_INIT = '{readdata: '0, waitrequest: 1'b1, response: C_AVALON_RESP_OKAY};

    ////////////////////////////////////////////////////////////////////////////
    // Wishbone B4 (wdat: master to slave, rdat: slave to master)
    ////////////////////////////////////////////////////////////////////////////
    typedef struct packed {
        logic        cyc;
        logic        stb;
        logic        we;
        logic [31:0] adr;
        logic [31:0] wdat;
        logic [3:0]  sel;
    } t_wb_m2s;

    typedef struct packed {
        logic [31:0] rdat;
        logic        ack;
        logic        err;
        logic        stall;
    } t_wb_s2m;

    localparam t_wb_m2s C_WB_M2S_INIT = '0;
    localparam t_wb_s2m C_WB_S2M_INIT = '0;

    ////////////////////////////////////////////////////////////////////////////
    // OBI 1.x
    ////////////////////////////////////////////////////////////////////////////
    typedef struct packed {
        logic        req;
        logic [31:0] addr;
        logic        we;
        logic [3:0]  be;
        logic [31:0] wdata;
    } t_obi_m2s;

    typedef struct packed {
        logic        gnt;
        logic        rvalid;
        logic [31:0] rdata;
        logic        err;
    } t_obi_s2m;

    localparam t_obi_m2s C_OBI_M2S_INIT = '0;
    localparam t_obi_s2m C_OBI_S2M_INIT = '0;

    ////////////////////////////////////////////////////////////////////////////
    // Protocol-neutral request/response bus (see axion_common_pkg.vhd)
    ////////////////////////////////////////////////////////////////////////////
    typedef struct packed {
        logic        valid;
        logic        write;
        logic [31:0] addr;
        logic [31:0] wdata;
        logic [3:0]  strb;
        logic [2:0]  prot;
    } t_axion_req;

    typedef struct packed {
        logic        ready;
        logic        done;
        logic        err;
        logic        decerr;
        logic [31:0] rdata;
    } t_axion_rsp;

    localparam t_axion_req C_AXION_REQ_INIT = '0;
    localparam t_axion_rsp C_AXION_RSP_INIT = '0;

    ////////////////////////////////////////////////////////////////////////////
    // Utility Functions
    ////////////////////////////////////////////////////////////////////////////

    // Check if AXI response is OK
    function automatic logic f_axi_resp_is_ok(input logic [1:0] resp);
        return (resp == C_AXI_RESP_OKAY) || (resp == C_AXI_RESP_EXOKAY);
    endfunction : f_axi_resp_is_ok

    // Check if AXI response is error
    function automatic logic f_axi_resp_is_error(input logic [1:0] resp);
        return (resp == C_AXI_RESP_SLVERR) || (resp == C_AXI_RESP_DECERR);
    endfunction : f_axi_resp_is_error

    // Byte lanes selected by an AHB transfer of size hsize at address offset
    // addr_lsb (little-endian, 32-bit bus). Sizes above a word select the
    // whole word; a halfword always occupies an aligned lane pair.
    function automatic logic [3:0] f_ahb_size_to_strb(input logic [2:0] hsize,
                                                      input logic [1:0] addr_lsb);
        if (hsize == C_AHB_HSIZE_BYTE)
            return 4'b0001 << addr_lsb;
        else if (hsize == C_AHB_HSIZE_HALF)
            return addr_lsb[1] ? 4'b1100 : 4'b0011;
        else
            return 4'b1111;
    endfunction : f_ahb_size_to_strb

    // AHB HPROT from AXI/APB protection bits
    function automatic logic [3:0] f_prot_to_hprot(input logic [2:0] prot);
        return {2'b00, prot[0], ~prot[2]};
    endfunction : f_prot_to_hprot

    // AXI/APB protection bits from AHB HPROT
    function automatic logic [2:0] f_hprot_to_prot(input logic [3:0] hprot);
        return {~hprot[0], 1'b0, hprot[1]};
    endfunction : f_hprot_to_prot

    // True when addr is inside [base, base + size_m1] (both ends inclusive)
    function automatic logic f_addr_in_range(input logic [31:0] addr,
                                             input logic [31:0] base,
                                             input logic [31:0] size_m1);
        return (addr >= base) && ((addr - base) <= size_m1);
    endfunction : f_addr_in_range

endpackage : axion_common_pkg
