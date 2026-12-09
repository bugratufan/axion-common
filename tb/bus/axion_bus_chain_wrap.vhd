--------------------------------------------------------------------------------
-- Bus bridge chain cocotb wrapper
--
-- All six bus bridges in series between an AXI4-Lite master and an AXI4-Lite
-- slave:
--
--   up (AXI4-Lite) -> axion_axi_lite_to_apb
--                  -> axion_apb_to_ahb_lite
--                  -> axion_ahb_lite_to_axi_lite
--                  -> axion_axi_lite_to_ahb_lite
--                  -> axion_ahb_lite_to_apb
--                  -> axion_apb_to_axi_lite -> dn (AXI4-Lite)
--
-- Whatever the testbench does on the upstream port has to arrive unchanged on the
-- downstream port.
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

entity axion_bus_chain_wrap is
    port (
        i_clk      : in  std_logic;
        i_rst_n    : in  std_logic;
        up_awaddr  : in  std_logic_vector(31 downto 0);
        up_awvalid : in  std_logic;
        up_awprot  : in  std_logic_vector(2 downto 0);
        up_wdata   : in  std_logic_vector(31 downto 0);
        up_wstrb   : in  std_logic_vector(3 downto 0);
        up_wvalid  : in  std_logic;
        up_bready  : in  std_logic;
        up_araddr  : in  std_logic_vector(31 downto 0);
        up_arvalid : in  std_logic;
        up_arprot  : in  std_logic_vector(2 downto 0);
        up_rready  : in  std_logic;
        up_awready : out std_logic;
        up_wready  : out std_logic;
        up_bresp   : out std_logic_vector(1 downto 0);
        up_bvalid  : out std_logic;
        up_arready : out std_logic;
        up_rdata   : out std_logic_vector(31 downto 0);
        up_rresp   : out std_logic_vector(1 downto 0);
        up_rvalid  : out std_logic;
        dn_awaddr  : out std_logic_vector(31 downto 0);
        dn_awvalid : out std_logic;
        dn_awprot  : out std_logic_vector(2 downto 0);
        dn_wdata   : out std_logic_vector(31 downto 0);
        dn_wstrb   : out std_logic_vector(3 downto 0);
        dn_wvalid  : out std_logic;
        dn_bready  : out std_logic;
        dn_araddr  : out std_logic_vector(31 downto 0);
        dn_arvalid : out std_logic;
        dn_arprot  : out std_logic_vector(2 downto 0);
        dn_rready  : out std_logic;
        dn_awready : in  std_logic;
        dn_wready  : in  std_logic;
        dn_bresp   : in  std_logic_vector(1 downto 0);
        dn_bvalid  : in  std_logic;
        dn_arready : in  std_logic;
        dn_rdata   : in  std_logic_vector(31 downto 0);
        dn_rresp   : in  std_logic_vector(1 downto 0);
        dn_rvalid  : in  std_logic
    );
end entity axion_bus_chain_wrap;

architecture rtl of axion_bus_chain_wrap is

    signal s0_m2s : t_axi_lite_m2s;
    signal s0_s2m : t_axi_lite_s2m;
    signal s1_m2s : t_apb_m2s;
    signal s1_s2m : t_apb_s2m;
    signal s2_m2s : t_ahb_lite_m2s;
    signal s2_s2m : t_ahb_lite_s2m;
    signal s3_m2s : t_axi_lite_m2s;
    signal s3_s2m : t_axi_lite_s2m;
    signal s4_m2s : t_ahb_lite_m2s;
    signal s4_s2m : t_ahb_lite_s2m;
    signal s5_m2s : t_apb_m2s;
    signal s5_s2m : t_apb_s2m;
    signal s6_m2s : t_axi_lite_m2s;
    signal s6_s2m : t_axi_lite_s2m;

begin

    s0_m2s.awaddr <= up_awaddr;
    s0_m2s.awvalid <= up_awvalid;
    s0_m2s.awprot <= up_awprot;
    s0_m2s.wdata <= up_wdata;
    s0_m2s.wstrb <= up_wstrb;
    s0_m2s.wvalid <= up_wvalid;
    s0_m2s.bready <= up_bready;
    s0_m2s.araddr <= up_araddr;
    s0_m2s.arvalid <= up_arvalid;
    s0_m2s.arprot <= up_arprot;
    s0_m2s.rready <= up_rready;
    up_awready <= s0_s2m.awready;
    up_wready <= s0_s2m.wready;
    up_bresp <= s0_s2m.bresp;
    up_bvalid <= s0_s2m.bvalid;
    up_arready <= s0_s2m.arready;
    up_rdata <= s0_s2m.rdata;
    up_rresp <= s0_s2m.rresp;
    up_rvalid <= s0_s2m.rvalid;

    dn_awaddr <= s6_m2s.awaddr;
    dn_awvalid <= s6_m2s.awvalid;
    dn_awprot <= s6_m2s.awprot;
    dn_wdata <= s6_m2s.wdata;
    dn_wstrb <= s6_m2s.wstrb;
    dn_wvalid <= s6_m2s.wvalid;
    dn_bready <= s6_m2s.bready;
    dn_araddr <= s6_m2s.araddr;
    dn_arvalid <= s6_m2s.arvalid;
    dn_arprot <= s6_m2s.arprot;
    dn_rready <= s6_m2s.rready;
    s6_s2m.awready <= dn_awready;
    s6_s2m.wready <= dn_wready;
    s6_s2m.bresp <= dn_bresp;
    s6_s2m.bvalid <= dn_bvalid;
    s6_s2m.arready <= dn_arready;
    s6_s2m.rdata <= dn_rdata;
    s6_s2m.rresp <= dn_rresp;
    s6_s2m.rvalid <= dn_rvalid;

    u_bridge_0 : entity axion_common.axion_axi_lite_to_apb
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => s0_m2s,
            UP_S2M  => s0_s2m,
            DN_M2S  => s1_m2s,
            DN_S2M  => s1_s2m
        );

    u_bridge_1 : entity axion_common.axion_apb_to_ahb_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => s1_m2s,
            UP_S2M  => s1_s2m,
            DN_M2S  => s2_m2s,
            DN_S2M  => s2_s2m
        );

    u_bridge_2 : entity axion_common.axion_ahb_lite_to_axi_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => s2_m2s,
            UP_S2M  => s2_s2m,
            DN_M2S  => s3_m2s,
            DN_S2M  => s3_s2m
        );

    u_bridge_3 : entity axion_common.axion_axi_lite_to_ahb_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => s3_m2s,
            UP_S2M  => s3_s2m,
            DN_M2S  => s4_m2s,
            DN_S2M  => s4_s2m
        );

    u_bridge_4 : entity axion_common.axion_ahb_lite_to_apb
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => s4_m2s,
            UP_S2M  => s4_s2m,
            DN_M2S  => s5_m2s,
            DN_S2M  => s5_s2m
        );

    u_bridge_5 : entity axion_common.axion_apb_to_axi_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => s5_m2s,
            UP_S2M  => s5_s2m,
            DN_M2S  => s6_m2s,
            DN_S2M  => s6_s2m
        );

end architecture rtl;
