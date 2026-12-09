--------------------------------------------------------------------------------
-- axion_wishbone_to_axi_lite cocotb wrapper
--
-- Exposes the upstream (WB) and downstream (AXI) record ports of
-- axion_wishbone_to_axi_lite as flat signals.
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

entity axion_wishbone_to_axi_lite_wrap is
    generic (
        G_PIPELINED : boolean := false
    );
    port (
        i_clk      : in  std_logic;
        i_rst_n    : in  std_logic;
        up_cyc     : in  std_logic;
        up_stb     : in  std_logic;
        up_we      : in  std_logic;
        up_adr     : in  std_logic_vector(31 downto 0);
        up_wdat    : in  std_logic_vector(31 downto 0);
        up_sel     : in  std_logic_vector(3 downto 0);
        up_rdat    : out std_logic_vector(31 downto 0);
        up_ack     : out std_logic;
        up_err     : out std_logic;
        up_stall   : out std_logic;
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
end entity axion_wishbone_to_axi_lite_wrap;

architecture rtl of axion_wishbone_to_axi_lite_wrap is

    signal up_m2s : t_wb_m2s;
    signal up_s2m : t_wb_s2m;
    signal dn_m2s : t_axi_lite_m2s;
    signal dn_s2m : t_axi_lite_s2m;

begin

    up_m2s.cyc <= up_cyc;
    up_m2s.stb <= up_stb;
    up_m2s.we <= up_we;
    up_m2s.adr <= up_adr;
    up_m2s.wdat <= up_wdat;
    up_m2s.sel <= up_sel;
    up_rdat <= up_s2m.rdat;
    up_ack <= up_s2m.ack;
    up_err <= up_s2m.err;
    up_stall <= up_s2m.stall;

    dn_awaddr <= dn_m2s.awaddr;
    dn_awvalid <= dn_m2s.awvalid;
    dn_awprot <= dn_m2s.awprot;
    dn_wdata <= dn_m2s.wdata;
    dn_wstrb <= dn_m2s.wstrb;
    dn_wvalid <= dn_m2s.wvalid;
    dn_bready <= dn_m2s.bready;
    dn_araddr <= dn_m2s.araddr;
    dn_arvalid <= dn_m2s.arvalid;
    dn_arprot <= dn_m2s.arprot;
    dn_rready <= dn_m2s.rready;
    dn_s2m.awready <= dn_awready;
    dn_s2m.wready <= dn_wready;
    dn_s2m.bresp <= dn_bresp;
    dn_s2m.bvalid <= dn_bvalid;
    dn_s2m.arready <= dn_arready;
    dn_s2m.rdata <= dn_rdata;
    dn_s2m.rresp <= dn_rresp;
    dn_s2m.rvalid <= dn_rvalid;

    u_dut : entity axion_common.axion_wishbone_to_axi_lite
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
