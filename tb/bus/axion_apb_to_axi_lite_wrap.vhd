--------------------------------------------------------------------------------
-- axion_apb_to_axi_lite cocotb wrapper
--
-- Exposes the upstream (APB) and downstream (AXI) record ports of
-- axion_apb_to_axi_lite as flat signals.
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

entity axion_apb_to_axi_lite_wrap is
    generic (
        G_USE_PSTRB : boolean := true
    );
    port (
        i_clk      : in  std_logic;
        i_rst_n    : in  std_logic;
        up_paddr   : in  std_logic_vector(31 downto 0);
        up_psel    : in  std_logic;
        up_penable : in  std_logic;
        up_pwrite  : in  std_logic;
        up_pwdata  : in  std_logic_vector(31 downto 0);
        up_pstrb   : in  std_logic_vector(3 downto 0);
        up_pprot   : in  std_logic_vector(2 downto 0);
        up_prdata  : out std_logic_vector(31 downto 0);
        up_pready  : out std_logic;
        up_pslverr : out std_logic;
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
end entity axion_apb_to_axi_lite_wrap;

architecture rtl of axion_apb_to_axi_lite_wrap is

    signal up_m2s : t_apb_m2s;
    signal up_s2m : t_apb_s2m;
    signal dn_m2s : t_axi_lite_m2s;
    signal dn_s2m : t_axi_lite_s2m;

begin

    up_m2s.paddr <= up_paddr;
    up_m2s.psel <= up_psel;
    up_m2s.penable <= up_penable;
    up_m2s.pwrite <= up_pwrite;
    up_m2s.pwdata <= up_pwdata;
    up_m2s.pstrb <= up_pstrb;
    up_m2s.pprot <= up_pprot;
    up_prdata <= up_s2m.prdata;
    up_pready <= up_s2m.pready;
    up_pslverr <= up_s2m.pslverr;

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

    u_dut : entity axion_common.axion_apb_to_axi_lite
        generic map (
            G_USE_PSTRB => G_USE_PSTRB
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
