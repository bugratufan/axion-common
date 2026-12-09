--------------------------------------------------------------------------------
-- axion_axi_lite_to_wishbone cocotb wrapper
--
-- Exposes the upstream (AXI) and downstream (WB) record ports of
-- axion_axi_lite_to_wishbone as flat signals.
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

entity axion_axi_lite_to_wishbone_wrap is
    generic (
        G_PIPELINED : boolean := false
    );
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
        dn_cyc     : out std_logic;
        dn_stb     : out std_logic;
        dn_we      : out std_logic;
        dn_adr     : out std_logic_vector(31 downto 0);
        dn_wdat    : out std_logic_vector(31 downto 0);
        dn_sel     : out std_logic_vector(3 downto 0);
        dn_rdat    : in  std_logic_vector(31 downto 0);
        dn_ack     : in  std_logic;
        dn_err     : in  std_logic;
        dn_stall   : in  std_logic
    );
end entity axion_axi_lite_to_wishbone_wrap;

architecture rtl of axion_axi_lite_to_wishbone_wrap is

    signal up_m2s : t_axi_lite_m2s;
    signal up_s2m : t_axi_lite_s2m;
    signal dn_m2s : t_wb_m2s;
    signal dn_s2m : t_wb_s2m;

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

    dn_cyc <= dn_m2s.cyc;
    dn_stb <= dn_m2s.stb;
    dn_we <= dn_m2s.we;
    dn_adr <= dn_m2s.adr;
    dn_wdat <= dn_m2s.wdat;
    dn_sel <= dn_m2s.sel;
    dn_s2m.rdat <= dn_rdat;
    dn_s2m.ack <= dn_ack;
    dn_s2m.err <= dn_err;
    dn_s2m.stall <= dn_stall;

    u_dut : entity axion_common.axion_axi_lite_to_wishbone
        generic map (
            G_PIPELINED => G_PIPELINED
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => up_m2s,
            UP_S2M  => up_s2m,
            DN_M2S  => dn_m2s,
            DN_S2M  => dn_s2m
        );

end architecture rtl;
