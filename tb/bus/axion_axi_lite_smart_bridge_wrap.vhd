--------------------------------------------------------------------------------
-- axion_axi_lite_smart_bridge cocotb wrapper
--
-- Exposes the master port and 4 slave ports of axion_axi_lite_smart_bridge as flat signals
-- (up_*, dn0_* .. dn3_*). See the generic map for the address map.
--
-- GENERATED FILE - do not edit. Source: tb/bus/gen_wrappers.py
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axion_axi_lite_smart_bridge_wrap is
    generic (
        G_SLAVE_TIMEOUT : positive := 64
    );
    port (
        i_clk       : in  std_logic;
        i_rst_n     : in  std_logic;
        up_awaddr   : in  std_logic_vector(31 downto 0);
        up_awvalid  : in  std_logic;
        up_awprot   : in  std_logic_vector(2 downto 0);
        up_wdata    : in  std_logic_vector(31 downto 0);
        up_wstrb    : in  std_logic_vector(3 downto 0);
        up_wvalid   : in  std_logic;
        up_bready   : in  std_logic;
        up_araddr   : in  std_logic_vector(31 downto 0);
        up_arvalid  : in  std_logic;
        up_arprot   : in  std_logic_vector(2 downto 0);
        up_rready   : in  std_logic;
        up_awready  : out std_logic;
        up_wready   : out std_logic;
        up_bresp    : out std_logic_vector(1 downto 0);
        up_bvalid   : out std_logic;
        up_arready  : out std_logic;
        up_rdata    : out std_logic_vector(31 downto 0);
        up_rresp    : out std_logic_vector(1 downto 0);
        up_rvalid   : out std_logic;
        dn0_awaddr  : out std_logic_vector(31 downto 0);
        dn0_awvalid : out std_logic;
        dn0_awprot  : out std_logic_vector(2 downto 0);
        dn0_wdata   : out std_logic_vector(31 downto 0);
        dn0_wstrb   : out std_logic_vector(3 downto 0);
        dn0_wvalid  : out std_logic;
        dn0_bready  : out std_logic;
        dn0_araddr  : out std_logic_vector(31 downto 0);
        dn0_arvalid : out std_logic;
        dn0_arprot  : out std_logic_vector(2 downto 0);
        dn0_rready  : out std_logic;
        dn0_awready : in  std_logic;
        dn0_wready  : in  std_logic;
        dn0_bresp   : in  std_logic_vector(1 downto 0);
        dn0_bvalid  : in  std_logic;
        dn0_arready : in  std_logic;
        dn0_rdata   : in  std_logic_vector(31 downto 0);
        dn0_rresp   : in  std_logic_vector(1 downto 0);
        dn0_rvalid  : in  std_logic;
        dn1_awaddr  : out std_logic_vector(31 downto 0);
        dn1_awvalid : out std_logic;
        dn1_awprot  : out std_logic_vector(2 downto 0);
        dn1_wdata   : out std_logic_vector(31 downto 0);
        dn1_wstrb   : out std_logic_vector(3 downto 0);
        dn1_wvalid  : out std_logic;
        dn1_bready  : out std_logic;
        dn1_araddr  : out std_logic_vector(31 downto 0);
        dn1_arvalid : out std_logic;
        dn1_arprot  : out std_logic_vector(2 downto 0);
        dn1_rready  : out std_logic;
        dn1_awready : in  std_logic;
        dn1_wready  : in  std_logic;
        dn1_bresp   : in  std_logic_vector(1 downto 0);
        dn1_bvalid  : in  std_logic;
        dn1_arready : in  std_logic;
        dn1_rdata   : in  std_logic_vector(31 downto 0);
        dn1_rresp   : in  std_logic_vector(1 downto 0);
        dn1_rvalid  : in  std_logic;
        dn2_awaddr  : out std_logic_vector(31 downto 0);
        dn2_awvalid : out std_logic;
        dn2_awprot  : out std_logic_vector(2 downto 0);
        dn2_wdata   : out std_logic_vector(31 downto 0);
        dn2_wstrb   : out std_logic_vector(3 downto 0);
        dn2_wvalid  : out std_logic;
        dn2_bready  : out std_logic;
        dn2_araddr  : out std_logic_vector(31 downto 0);
        dn2_arvalid : out std_logic;
        dn2_arprot  : out std_logic_vector(2 downto 0);
        dn2_rready  : out std_logic;
        dn2_awready : in  std_logic;
        dn2_wready  : in  std_logic;
        dn2_bresp   : in  std_logic_vector(1 downto 0);
        dn2_bvalid  : in  std_logic;
        dn2_arready : in  std_logic;
        dn2_rdata   : in  std_logic_vector(31 downto 0);
        dn2_rresp   : in  std_logic_vector(1 downto 0);
        dn2_rvalid  : in  std_logic;
        dn3_awaddr  : out std_logic_vector(31 downto 0);
        dn3_awvalid : out std_logic;
        dn3_awprot  : out std_logic_vector(2 downto 0);
        dn3_wdata   : out std_logic_vector(31 downto 0);
        dn3_wstrb   : out std_logic_vector(3 downto 0);
        dn3_wvalid  : out std_logic;
        dn3_bready  : out std_logic;
        dn3_araddr  : out std_logic_vector(31 downto 0);
        dn3_arvalid : out std_logic;
        dn3_arprot  : out std_logic_vector(2 downto 0);
        dn3_rready  : out std_logic;
        dn3_awready : in  std_logic;
        dn3_wready  : in  std_logic;
        dn3_bresp   : in  std_logic_vector(1 downto 0);
        dn3_bvalid  : in  std_logic;
        dn3_arready : in  std_logic;
        dn3_rdata   : in  std_logic_vector(31 downto 0);
        dn3_rresp   : in  std_logic_vector(1 downto 0);
        dn3_rvalid  : in  std_logic
    );
end entity axion_axi_lite_smart_bridge_wrap;

architecture rtl of axion_axi_lite_smart_bridge_wrap is

    signal up_m2s : t_axi_lite_m2s;
    signal up_s2m : t_axi_lite_s2m;
    signal dn_m2s : t_axi_lite_m2s_array(0 to 3);
    signal dn_s2m : t_axi_lite_s2m_array(0 to 3);

begin

    up_m2s.awaddr <= up_awaddr;
    up_m2s.awvalid <= up_awvalid;
    up_m2s.awprot <= up_awprot;
    up_m2s.wdata <= up_wdata;
    up_m2s.wstrb <= up_wstrb;
    up_m2s.wvalid <= up_wvalid;
    up_m2s.bready <= up_bready;
    up_m2s.araddr <= up_araddr;
    up_m2s.arvalid <= up_arvalid;
    up_m2s.arprot <= up_arprot;
    up_m2s.rready <= up_rready;
    up_awready <= up_s2m.awready;
    up_wready <= up_s2m.wready;
    up_bresp <= up_s2m.bresp;
    up_bvalid <= up_s2m.bvalid;
    up_arready <= up_s2m.arready;
    up_rdata <= up_s2m.rdata;
    up_rresp <= up_s2m.rresp;
    up_rvalid <= up_s2m.rvalid;

    dn0_awaddr <= dn_m2s(0).awaddr;
    dn0_awvalid <= dn_m2s(0).awvalid;
    dn0_awprot <= dn_m2s(0).awprot;
    dn0_wdata <= dn_m2s(0).wdata;
    dn0_wstrb <= dn_m2s(0).wstrb;
    dn0_wvalid <= dn_m2s(0).wvalid;
    dn0_bready <= dn_m2s(0).bready;
    dn0_araddr <= dn_m2s(0).araddr;
    dn0_arvalid <= dn_m2s(0).arvalid;
    dn0_arprot <= dn_m2s(0).arprot;
    dn0_rready <= dn_m2s(0).rready;
    dn_s2m(0).awready <= dn0_awready;
    dn_s2m(0).wready <= dn0_wready;
    dn_s2m(0).bresp <= dn0_bresp;
    dn_s2m(0).bvalid <= dn0_bvalid;
    dn_s2m(0).arready <= dn0_arready;
    dn_s2m(0).rdata <= dn0_rdata;
    dn_s2m(0).rresp <= dn0_rresp;
    dn_s2m(0).rvalid <= dn0_rvalid;

    dn1_awaddr <= dn_m2s(1).awaddr;
    dn1_awvalid <= dn_m2s(1).awvalid;
    dn1_awprot <= dn_m2s(1).awprot;
    dn1_wdata <= dn_m2s(1).wdata;
    dn1_wstrb <= dn_m2s(1).wstrb;
    dn1_wvalid <= dn_m2s(1).wvalid;
    dn1_bready <= dn_m2s(1).bready;
    dn1_araddr <= dn_m2s(1).araddr;
    dn1_arvalid <= dn_m2s(1).arvalid;
    dn1_arprot <= dn_m2s(1).arprot;
    dn1_rready <= dn_m2s(1).rready;
    dn_s2m(1).awready <= dn1_awready;
    dn_s2m(1).wready <= dn1_wready;
    dn_s2m(1).bresp <= dn1_bresp;
    dn_s2m(1).bvalid <= dn1_bvalid;
    dn_s2m(1).arready <= dn1_arready;
    dn_s2m(1).rdata <= dn1_rdata;
    dn_s2m(1).rresp <= dn1_rresp;
    dn_s2m(1).rvalid <= dn1_rvalid;

    dn2_awaddr <= dn_m2s(2).awaddr;
    dn2_awvalid <= dn_m2s(2).awvalid;
    dn2_awprot <= dn_m2s(2).awprot;
    dn2_wdata <= dn_m2s(2).wdata;
    dn2_wstrb <= dn_m2s(2).wstrb;
    dn2_wvalid <= dn_m2s(2).wvalid;
    dn2_bready <= dn_m2s(2).bready;
    dn2_araddr <= dn_m2s(2).araddr;
    dn2_arvalid <= dn_m2s(2).arvalid;
    dn2_arprot <= dn_m2s(2).arprot;
    dn2_rready <= dn_m2s(2).rready;
    dn_s2m(2).awready <= dn2_awready;
    dn_s2m(2).wready <= dn2_wready;
    dn_s2m(2).bresp <= dn2_bresp;
    dn_s2m(2).bvalid <= dn2_bvalid;
    dn_s2m(2).arready <= dn2_arready;
    dn_s2m(2).rdata <= dn2_rdata;
    dn_s2m(2).rresp <= dn2_rresp;
    dn_s2m(2).rvalid <= dn2_rvalid;

    dn3_awaddr <= dn_m2s(3).awaddr;
    dn3_awvalid <= dn_m2s(3).awvalid;
    dn3_awprot <= dn_m2s(3).awprot;
    dn3_wdata <= dn_m2s(3).wdata;
    dn3_wstrb <= dn_m2s(3).wstrb;
    dn3_wvalid <= dn_m2s(3).wvalid;
    dn3_bready <= dn_m2s(3).bready;
    dn3_araddr <= dn_m2s(3).araddr;
    dn3_arvalid <= dn_m2s(3).arvalid;
    dn3_arprot <= dn_m2s(3).arprot;
    dn3_rready <= dn_m2s(3).rready;
    dn_s2m(3).awready <= dn3_awready;
    dn_s2m(3).wready <= dn3_wready;
    dn_s2m(3).bresp <= dn3_bresp;
    dn_s2m(3).bvalid <= dn3_bvalid;
    dn_s2m(3).arready <= dn3_arready;
    dn_s2m(3).rdata <= dn3_rdata;
    dn_s2m(3).rresp <= dn3_rresp;
    dn_s2m(3).rvalid <= dn3_rvalid;

    u_dut : entity axion_common.axion_axi_lite_smart_bridge
        generic map (
            -- slave 0: 0x0000_1000 .. 0x0000_1FFF
            -- slave 1: 0x0000_2000 .. 0x0000_20FF
            -- slave 2: 0x8000_0000 .. 0xFFFF_FFFF, overlapped by slave 3
            -- slave 3: 0x8000_0000 .. 0x8000_000F (never wins: slave 2 has priority)
            G_BASE_ADDRS    => (0 => x"00001000", 1 => x"00002000", 2 => x"80000000", 3 => x"80000000"),
            G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"000000FF", 2 => x"7FFFFFFF", 3 => x"0000000F"),
            g_SLAVE_TIMEOUT => G_SLAVE_TIMEOUT
        )
        port map (
            i_clk         => i_clk,
            i_rst_n       => i_rst_n,
            M_AXI_M2S     => up_m2s,
            M_AXI_S2M     => up_s2m,
            S_AXI_ARR_M2S => dn_m2s,
            S_AXI_ARR_S2M => dn_s2m
        );

end architecture rtl;
