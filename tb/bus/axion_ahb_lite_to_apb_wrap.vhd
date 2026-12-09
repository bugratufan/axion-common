--------------------------------------------------------------------------------
-- axion_ahb_lite_to_apb cocotb wrapper
--
-- Exposes the upstream (AHB) and downstream (APB) record ports of
-- axion_ahb_lite_to_apb as flat signals.
-- The upstream HREADY is the looped-back HREADYOUT gated with up_hready_in.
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

entity axion_ahb_lite_to_apb_wrap is
    generic (
        G_REJECT_PARTIAL_WRITES : boolean := false
    );
    port (
        i_clk        : in  std_logic;
        i_rst_n      : in  std_logic;
        up_hsel      : in  std_logic;
        up_haddr     : in  std_logic_vector(31 downto 0);
        up_htrans    : in  std_logic_vector(1 downto 0);
        up_hwrite    : in  std_logic;
        up_hsize     : in  std_logic_vector(2 downto 0);
        up_hburst    : in  std_logic_vector(2 downto 0);
        up_hprot     : in  std_logic_vector(3 downto 0);
        up_hmastlock : in  std_logic;
        up_hwdata    : in  std_logic_vector(31 downto 0);
        up_hready_in : in  std_logic;
        up_hrdata    : out std_logic_vector(31 downto 0);
        up_hreadyout : out std_logic;
        up_hresp     : out std_logic;
        dn_paddr     : out std_logic_vector(31 downto 0);
        dn_psel      : out std_logic;
        dn_penable   : out std_logic;
        dn_pwrite    : out std_logic;
        dn_pwdata    : out std_logic_vector(31 downto 0);
        dn_pstrb     : out std_logic_vector(3 downto 0);
        dn_pprot     : out std_logic_vector(2 downto 0);
        dn_prdata    : in  std_logic_vector(31 downto 0);
        dn_pready    : in  std_logic;
        dn_pslverr   : in  std_logic
    );
end entity axion_ahb_lite_to_apb_wrap;

architecture rtl of axion_ahb_lite_to_apb_wrap is

    signal up_m2s : t_ahb_lite_m2s;
    signal up_s2m : t_ahb_lite_s2m;
    signal dn_m2s : t_apb_m2s;
    signal dn_s2m : t_apb_s2m;

begin

    up_m2s.hsel <= up_hsel;
    up_m2s.haddr <= up_haddr;
    up_m2s.htrans <= up_htrans;
    up_m2s.hwrite <= up_hwrite;
    up_m2s.hsize <= up_hsize;
    up_m2s.hburst <= up_hburst;
    up_m2s.hprot <= up_hprot;
    up_m2s.hmastlock <= up_hmastlock;
    up_m2s.hwdata <= up_hwdata;
    up_m2s.hready <= up_s2m.hreadyout and up_hready_in;
    up_hrdata <= up_s2m.hrdata;
    up_hreadyout <= up_s2m.hreadyout;
    up_hresp <= up_s2m.hresp;

    dn_paddr <= dn_m2s.paddr;
    dn_psel <= dn_m2s.psel;
    dn_penable <= dn_m2s.penable;
    dn_pwrite <= dn_m2s.pwrite;
    dn_pwdata <= dn_m2s.pwdata;
    dn_pstrb <= dn_m2s.pstrb;
    dn_pprot <= dn_m2s.pprot;
    dn_s2m.prdata <= dn_prdata;
    dn_s2m.pready <= dn_pready;
    dn_s2m.pslverr <= dn_pslverr;

    u_dut : entity axion_common.axion_ahb_lite_to_apb
        generic map (
            G_REJECT_PARTIAL_WRITES => G_REJECT_PARTIAL_WRITES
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
