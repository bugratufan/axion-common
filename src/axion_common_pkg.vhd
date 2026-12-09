--------------------------------------------------------------------------------
-- Axion Common Package
-- 
-- AXI4-Lite, APB and AHB-Lite bus type definitions and utility functions
-- 
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

package axion_common_pkg is

    ---------------------------------------------------------------------------
    -- AXI4-Lite Constants
    ---------------------------------------------------------------------------
    constant C_AXI_DATA_WIDTH : integer := 32;
    constant C_AXI_ADDR_WIDTH : integer := 32;
    constant C_AXI_STRB_WIDTH : integer := C_AXI_DATA_WIDTH / 8;

    -- AXI Response codes
    constant C_AXI_RESP_OKAY   : std_logic_vector(1 downto 0) := "00";
    constant C_AXI_RESP_EXOKAY : std_logic_vector(1 downto 0) := "01";
    constant C_AXI_RESP_SLVERR : std_logic_vector(1 downto 0) := "10";
    constant C_AXI_RESP_DECERR : std_logic_vector(1 downto 0) := "11";

    ---------------------------------------------------------------------------
    -- AXI4-Lite Master to Slave signals (M2S)
    -- Signals driven by master, received by slave
    ---------------------------------------------------------------------------
    type t_axi_lite_m2s is record
        -- Write Address Channel
        awaddr  : std_logic_vector(C_AXI_ADDR_WIDTH-1 downto 0);
        awvalid : std_logic;
        awprot  : std_logic_vector(2 downto 0);
        
        -- Write Data Channel
        wdata   : std_logic_vector(C_AXI_DATA_WIDTH-1 downto 0);
        wstrb   : std_logic_vector(C_AXI_STRB_WIDTH-1 downto 0);
        wvalid  : std_logic;
        
        -- Write Response Channel
        bready  : std_logic;
        
        -- Read Address Channel
        araddr  : std_logic_vector(C_AXI_ADDR_WIDTH-1 downto 0);
        arvalid : std_logic;
        arprot  : std_logic_vector(2 downto 0);
        
        -- Read Data Channel
        rready  : std_logic;
    end record t_axi_lite_m2s;

    ---------------------------------------------------------------------------
    -- AXI4-Lite Slave to Master signals (S2M)
    -- Signals driven by slave, received by master
    ---------------------------------------------------------------------------
    type t_axi_lite_s2m is record
        -- Write Address Channel
        awready : std_logic;
        
        -- Write Data Channel
        wready  : std_logic;
        
        -- Write Response Channel
        bresp   : std_logic_vector(1 downto 0);
        bvalid  : std_logic;
        
        -- Read Address Channel
        arready : std_logic;
        
        -- Read Data Channel
        rdata   : std_logic_vector(C_AXI_DATA_WIDTH-1 downto 0);
        rresp   : std_logic_vector(1 downto 0);
        rvalid  : std_logic;
    end record t_axi_lite_s2m;

    ---------------------------------------------------------------------------
    -- Array types for multiple slaves/masters
    ---------------------------------------------------------------------------
    type t_axi_lite_m2s_array is array (natural range <>) of t_axi_lite_m2s;
    type t_axi_lite_s2m_array is array (natural range <>) of t_axi_lite_s2m;

    -- Unconstrained array of AXI address-width words; used for per-slave
    -- base address and range generics of axion_axi_lite_smart_bridge,
    -- axion_apb_mux and axion_ahb_lite_mux.
    type t_addr_array is array (natural range <>) of std_logic_vector(C_AXI_ADDR_WIDTH-1 downto 0);

    ---------------------------------------------------------------------------
    -- Initial/Default values
    ---------------------------------------------------------------------------
    constant C_AXI_LITE_M2S_INIT : t_axi_lite_m2s := (
        awaddr  => (others => '0'),
        awvalid => '0',
        awprot  => (others => '0'),
        wdata   => (others => '0'),
        wstrb   => (others => '0'),
        wvalid  => '0',
        bready  => '0',
        araddr  => (others => '0'),
        arvalid => '0',
        arprot  => (others => '0'),
        rready  => '0'
    );

    constant C_AXI_LITE_S2M_INIT : t_axi_lite_s2m := (
        awready => '0',
        wready  => '0',
        bresp   => C_AXI_RESP_OKAY,
        bvalid  => '0',
        arready => '0',
        rdata   => (others => '0'),
        rresp   => C_AXI_RESP_OKAY,
        rvalid  => '0'
    );

    ---------------------------------------------------------------------------
    -- APB (AMBA 3 APB / APB4) Constants
    ---------------------------------------------------------------------------
    constant C_APB_DATA_WIDTH : integer := 32;
    constant C_APB_ADDR_WIDTH : integer := 32;
    constant C_APB_STRB_WIDTH : integer := C_APB_DATA_WIDTH / 8;

    ---------------------------------------------------------------------------
    -- APB Master to Slave signals (M2S)
    -- pstrb and pprot are APB4 signals; an APB3 master leaves them at their
    -- initial values and an APB3 slave ignores them.
    ---------------------------------------------------------------------------
    type t_apb_m2s is record
        paddr   : std_logic_vector(C_APB_ADDR_WIDTH-1 downto 0);
        psel    : std_logic;
        penable : std_logic;
        pwrite  : std_logic;
        pwdata  : std_logic_vector(C_APB_DATA_WIDTH-1 downto 0);
        pstrb   : std_logic_vector(C_APB_STRB_WIDTH-1 downto 0);
        pprot   : std_logic_vector(2 downto 0);
    end record t_apb_m2s;

    ---------------------------------------------------------------------------
    -- APB Slave to Master signals (S2M)
    ---------------------------------------------------------------------------
    type t_apb_s2m is record
        prdata  : std_logic_vector(C_APB_DATA_WIDTH-1 downto 0);
        pready  : std_logic;
        pslverr : std_logic;
    end record t_apb_s2m;

    type t_apb_m2s_array is array (natural range <>) of t_apb_m2s;
    type t_apb_s2m_array is array (natural range <>) of t_apb_s2m;

    constant C_APB_M2S_INIT : t_apb_m2s := (
        paddr   => (others => '0'),
        psel    => '0',
        penable => '0',
        pwrite  => '0',
        pwdata  => (others => '0'),
        pstrb   => (others => '0'),
        pprot   => (others => '0')
    );

    -- An idle APB slave is ready and reports no error
    constant C_APB_S2M_INIT : t_apb_s2m := (
        prdata  => (others => '0'),
        pready  => '1',
        pslverr => '0'
    );

    ---------------------------------------------------------------------------
    -- AHB-Lite (AMBA 3 AHB-Lite) Constants
    ---------------------------------------------------------------------------
    constant C_AHB_DATA_WIDTH : integer := 32;
    constant C_AHB_ADDR_WIDTH : integer := 32;

    -- HTRANS encodings
    constant C_AHB_HTRANS_IDLE   : std_logic_vector(1 downto 0) := "00";
    constant C_AHB_HTRANS_BUSY   : std_logic_vector(1 downto 0) := "01";
    constant C_AHB_HTRANS_NONSEQ : std_logic_vector(1 downto 0) := "10";
    constant C_AHB_HTRANS_SEQ    : std_logic_vector(1 downto 0) := "11";

    -- HSIZE encodings supported on a 32-bit data bus
    constant C_AHB_HSIZE_BYTE : std_logic_vector(2 downto 0) := "000";
    constant C_AHB_HSIZE_HALF : std_logic_vector(2 downto 0) := "001";
    constant C_AHB_HSIZE_WORD : std_logic_vector(2 downto 0) := "010";

    -- HBURST encodings
    constant C_AHB_HBURST_SINGLE : std_logic_vector(2 downto 0) := "000";
    constant C_AHB_HBURST_INCR   : std_logic_vector(2 downto 0) := "001";
    constant C_AHB_HBURST_WRAP4  : std_logic_vector(2 downto 0) := "010";
    constant C_AHB_HBURST_INCR4  : std_logic_vector(2 downto 0) := "011";
    constant C_AHB_HBURST_WRAP8  : std_logic_vector(2 downto 0) := "100";
    constant C_AHB_HBURST_INCR8  : std_logic_vector(2 downto 0) := "101";
    constant C_AHB_HBURST_WRAP16 : std_logic_vector(2 downto 0) := "110";
    constant C_AHB_HBURST_INCR16 : std_logic_vector(2 downto 0) := "111";

    -- HRESP encodings
    constant C_AHB_HRESP_OKAY  : std_logic := '0';
    constant C_AHB_HRESP_ERROR : std_logic := '1';

    -- Default HPROT: privileged data access, not bufferable, not cacheable
    constant C_AHB_HPROT_DEFAULT : std_logic_vector(3 downto 0) := "0011";

    ---------------------------------------------------------------------------
    -- AHB-Lite Master to Slave signals (M2S), as seen by a slave
    --   hsel   : slave select from the decoder
    --   hready : bus-wide HREADY (the HREADYOUT of the slave that owns the
    --            current data phase)
    -- A master that is wired straight to a single slave drives hsel = '1'
    -- and loops the slave's hreadyout back into hready.
    ---------------------------------------------------------------------------
    type t_ahb_lite_m2s is record
        hsel      : std_logic;
        haddr     : std_logic_vector(C_AHB_ADDR_WIDTH-1 downto 0);
        htrans    : std_logic_vector(1 downto 0);
        hwrite    : std_logic;
        hsize     : std_logic_vector(2 downto 0);
        hburst    : std_logic_vector(2 downto 0);
        hprot     : std_logic_vector(3 downto 0);
        hmastlock : std_logic;
        hwdata    : std_logic_vector(C_AHB_DATA_WIDTH-1 downto 0);
        hready    : std_logic;
    end record t_ahb_lite_m2s;

    ---------------------------------------------------------------------------
    -- AHB-Lite Slave to Master signals (S2M)
    ---------------------------------------------------------------------------
    type t_ahb_lite_s2m is record
        hrdata    : std_logic_vector(C_AHB_DATA_WIDTH-1 downto 0);
        hreadyout : std_logic;
        hresp     : std_logic;
    end record t_ahb_lite_s2m;

    type t_ahb_lite_m2s_array is array (natural range <>) of t_ahb_lite_m2s;
    type t_ahb_lite_s2m_array is array (natural range <>) of t_ahb_lite_s2m;

    constant C_AHB_LITE_M2S_INIT : t_ahb_lite_m2s := (
        hsel      => '0',
        haddr     => (others => '0'),
        htrans    => C_AHB_HTRANS_IDLE,
        hwrite    => '0',
        hsize     => C_AHB_HSIZE_WORD,
        hburst    => C_AHB_HBURST_SINGLE,
        hprot     => C_AHB_HPROT_DEFAULT,
        hmastlock => '0',
        hwdata    => (others => '0'),
        hready    => '1'
    );

    -- An idle AHB-Lite slave is ready and responds OKAY
    constant C_AHB_LITE_S2M_INIT : t_ahb_lite_s2m := (
        hrdata    => (others => '0'),
        hreadyout => '1',
        hresp     => C_AHB_HRESP_OKAY
    );

    ---------------------------------------------------------------------------
    -- Avalon-MM (Intel) - 32-bit, byte addresses
    --
    -- The interface uses waitrequest and no readdatavalid: a transfer ends in
    -- the cycle in which waitrequest is low, and readdata and response belong
    -- to that cycle. There is no write response (no writeresponsevalid).
    --   response: "00" OKAY, "10" SLVERROR, "11" DECODEERROR (reads only)
    ---------------------------------------------------------------------------
    constant C_AVALON_RESP_OKAY     : std_logic_vector(1 downto 0) := "00";
    constant C_AVALON_RESP_SLVERR   : std_logic_vector(1 downto 0) := "10";
    constant C_AVALON_RESP_DECODEERR: std_logic_vector(1 downto 0) := "11";

    type t_avalon_m2s is record
        address    : std_logic_vector(31 downto 0);
        read       : std_logic;
        write      : std_logic;
        writedata  : std_logic_vector(31 downto 0);
        byteenable : std_logic_vector(3 downto 0);
    end record t_avalon_m2s;

    type t_avalon_s2m is record
        readdata    : std_logic_vector(31 downto 0);
        waitrequest : std_logic;
        response    : std_logic_vector(1 downto 0);
    end record t_avalon_s2m;

    type t_avalon_m2s_array is array (natural range <>) of t_avalon_m2s;
    type t_avalon_s2m_array is array (natural range <>) of t_avalon_s2m;

    constant C_AVALON_M2S_INIT : t_avalon_m2s := (
        address    => (others => '0'),
        read       => '0',
        write      => '0',
        writedata  => (others => '0'),
        byteenable => (others => '0')
    );

    -- An idle Avalon-MM agent holds waitrequest high until it answers
    constant C_AVALON_S2M_INIT : t_avalon_s2m := (
        readdata    => (others => '0'),
        waitrequest => '1',
        response    => C_AVALON_RESP_OKAY
    );

    ---------------------------------------------------------------------------
    -- Wishbone B4 - 32-bit port, 8-bit granularity, byte addresses
    --
    -- Field names follow the specification without the _i/_o suffixes; the
    -- two data buses are wdat (master to slave) and rdat (slave to master).
    -- stall is only used in pipelined mode; a classic slave drives it low.
    ---------------------------------------------------------------------------
    type t_wb_m2s is record
        cyc  : std_logic;
        stb  : std_logic;
        we   : std_logic;
        adr  : std_logic_vector(31 downto 0);
        wdat : std_logic_vector(31 downto 0);
        sel  : std_logic_vector(3 downto 0);
    end record t_wb_m2s;

    type t_wb_s2m is record
        rdat  : std_logic_vector(31 downto 0);
        ack   : std_logic;
        err   : std_logic;
        stall : std_logic;
    end record t_wb_s2m;

    type t_wb_m2s_array is array (natural range <>) of t_wb_m2s;
    type t_wb_s2m_array is array (natural range <>) of t_wb_s2m;

    constant C_WB_M2S_INIT : t_wb_m2s := (
        cyc  => '0',
        stb  => '0',
        we   => '0',
        adr  => (others => '0'),
        wdat => (others => '0'),
        sel  => (others => '0')
    );

    constant C_WB_S2M_INIT : t_wb_s2m := (
        rdat  => (others => '0'),
        ack   => '0',
        err   => '0',
        stall => '0'
    );

    ---------------------------------------------------------------------------
    -- OBI 1.x - 32-bit, byte addresses
    --
    -- Address phase: req/gnt handshake. Response phase: rvalid, with rdata
    -- and err, for reads and writes, in request order. There is no rready:
    -- the manager always accepts a response.
    ---------------------------------------------------------------------------
    type t_obi_m2s is record
        req   : std_logic;
        addr  : std_logic_vector(31 downto 0);
        we    : std_logic;
        be    : std_logic_vector(3 downto 0);
        wdata : std_logic_vector(31 downto 0);
    end record t_obi_m2s;

    type t_obi_s2m is record
        gnt    : std_logic;
        rvalid : std_logic;
        rdata  : std_logic_vector(31 downto 0);
        err    : std_logic;
    end record t_obi_s2m;

    type t_obi_m2s_array is array (natural range <>) of t_obi_m2s;
    type t_obi_s2m_array is array (natural range <>) of t_obi_s2m;

    constant C_OBI_M2S_INIT : t_obi_m2s := (
        req   => '0',
        addr  => (others => '0'),
        we    => '0',
        be    => (others => '0'),
        wdata => (others => '0')
    );

    constant C_OBI_S2M_INIT : t_obi_s2m := (
        gnt    => '0',
        rvalid => '0',
        rdata  => (others => '0'),
        err    => '0'
    );

    ---------------------------------------------------------------------------
    -- Protocol-neutral request/response bus
    --
    -- Internal interface between the protocol adapters (axion_*_slave_if and
    -- axion_*_master_if) from which every bus bridge is built.
    --
    --   Request : a request is transferred in the cycle in which valid and
    --             ready are both high. The request fields are combinational
    --             (they may come straight from the upstream bus), so a master
    --             adapter registers what it needs in that cycle.
    --   Response: done is high for one cycle, at least one cycle after the
    --             request was transferred; err and rdata are valid with it.
    --             Requests are executed one at a time; ready may be high in
    --             the done cycle, so the next request can follow without an
    --             idle cycle.
    --
    --   Both directions are combinational on this bus and registered on the
    --   bus ports of the adapters: a bridge has exactly one register stage
    --   between its upstream and its downstream port in each direction.
    --
    --   addr  : byte address. The two low bits are passed on as they come
    --           from the bus; the bus master adapters of the bridges drop them
    --           or turn them into byte lanes
    --   strb  : byte lanes written by a write (ignored for reads)
    --   prot  : AXI/APB encoding ([0] privileged, [1] non-secure, [2] instruction)
    --   decerr: with err, report the error as AXI4-Lite DECERR instead of
    --           SLVERR. Only axion_axi_lite_smart_bridge sets it; the bridges
    --           between protocols report every error as a slave error.
    ---------------------------------------------------------------------------
    type t_axion_req is record
        valid : std_logic;
        write : std_logic;
        addr  : std_logic_vector(31 downto 0);
        wdata : std_logic_vector(31 downto 0);
        strb  : std_logic_vector(3 downto 0);
        prot  : std_logic_vector(2 downto 0);
    end record t_axion_req;

    type t_axion_rsp is record
        ready : std_logic;
        done  : std_logic;
        err   : std_logic;
        decerr: std_logic;
        rdata : std_logic_vector(31 downto 0);
    end record t_axion_rsp;

    constant C_AXION_REQ_INIT : t_axion_req := (
        valid => '0',
        write => '0',
        addr  => (others => '0'),
        wdata => (others => '0'),
        strb  => (others => '0'),
        prot  => (others => '0')
    );

    constant C_AXION_RSP_INIT : t_axion_rsp := (
        ready => '0',
        done  => '0',
        err   => '0',
        decerr=> '0',
        rdata => (others => '0')
    );

    ---------------------------------------------------------------------------
    -- Utility Functions
    ---------------------------------------------------------------------------
    
    -- Check if AXI response is OK
    function f_axi_resp_is_ok(resp : std_logic_vector(1 downto 0)) return boolean;
    
    -- Check if AXI response is error
    function f_axi_resp_is_error(resp : std_logic_vector(1 downto 0)) return boolean;

    -- Byte lanes selected by an AHB transfer of size hsize at address offset
    -- addr_lsb (little-endian, 32-bit bus). Sizes above a word select the
    -- whole word; a halfword always occupies an aligned lane pair.
    function f_ahb_size_to_strb(hsize    : std_logic_vector(2 downto 0);
                                addr_lsb : std_logic_vector(1 downto 0))
        return std_logic_vector;

    -- AHB HPROT from AXI/APB protection bits
    function f_prot_to_hprot(prot : std_logic_vector(2 downto 0)) return std_logic_vector;

    -- AXI/APB protection bits from AHB HPROT
    function f_hprot_to_prot(hprot : std_logic_vector(3 downto 0)) return std_logic_vector;

    -- True when addr is inside [base, base + size_m1] (both ends inclusive)
    function f_addr_in_range(addr    : std_logic_vector(31 downto 0);
                             base    : std_logic_vector(31 downto 0);
                             size_m1 : std_logic_vector(31 downto 0)) return boolean;

end package axion_common_pkg;

package body axion_common_pkg is

    function f_axi_resp_is_ok(resp : std_logic_vector(1 downto 0)) return boolean is
    begin
        return (resp = C_AXI_RESP_OKAY) or (resp = C_AXI_RESP_EXOKAY);
    end function;

    function f_axi_resp_is_error(resp : std_logic_vector(1 downto 0)) return boolean is
    begin
        return (resp = C_AXI_RESP_SLVERR) or (resp = C_AXI_RESP_DECERR);
    end function;

    function f_ahb_size_to_strb(hsize    : std_logic_vector(2 downto 0);
                                addr_lsb : std_logic_vector(1 downto 0))
        return std_logic_vector is
        variable v_strb : std_logic_vector(3 downto 0);
    begin
        v_strb := "0000";
        if hsize = C_AHB_HSIZE_BYTE then
            v_strb(to_integer(unsigned(addr_lsb))) := '1';
        elsif hsize = C_AHB_HSIZE_HALF then
            if addr_lsb(1) = '1' then
                v_strb := "1100";
            else
                v_strb := "0011";
            end if;
        else
            v_strb := "1111";
        end if;
        return v_strb;
    end function;

    function f_prot_to_hprot(prot : std_logic_vector(2 downto 0)) return std_logic_vector is
        variable v_hprot : std_logic_vector(3 downto 0);
    begin
        v_hprot    := "0000";
        v_hprot(0) := not prot(2);  -- data access unless instruction
        v_hprot(1) := prot(0);      -- privileged
        return v_hprot;
    end function;

    function f_hprot_to_prot(hprot : std_logic_vector(3 downto 0)) return std_logic_vector is
        variable v_prot : std_logic_vector(2 downto 0);
    begin
        v_prot    := "000";
        v_prot(0) := hprot(1);      -- privileged
        v_prot(2) := not hprot(0);  -- instruction unless data access
        return v_prot;
    end function;

    function f_addr_in_range(addr    : std_logic_vector(31 downto 0);
                             base    : std_logic_vector(31 downto 0);
                             size_m1 : std_logic_vector(31 downto 0)) return boolean is
    begin
        return unsigned(addr) >= unsigned(base) and
               (unsigned(addr) - unsigned(base)) <= unsigned(size_m1);
    end function;

end package body axion_common_pkg;
