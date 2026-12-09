--------------------------------------------------------------------------------
-- axion_apb_to_ahb_lite cocotb wrapper
--
-- Exposes the upstream (APB) and downstream (AHB) record ports of
-- axion_apb_to_ahb_lite as flat signals.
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

entity axion_apb_to_ahb_lite_wrap is
    generic (
        G_USE_PSTRB : boolean := true
    );
    port (
        i_clk        : in  std_logic;
        i_rst_n      : in  std_logic;
        up_paddr     : in  std_logic_vector(31 downto 0);
        up_psel      : in  std_logic;
        up_penable   : in  std_logic;
        up_pwrite    : in  std_logic;
        up_pwdata    : in  std_logic_vector(31 downto 0);
        up_pstrb     : in  std_logic_vector(3 downto 0);
        up_pprot     : in  std_logic_vector(2 downto 0);
        up_prdata    : out std_logic_vector(31 downto 0);
        up_pready    : out std_logic;
        up_pslverr   : out std_logic;
        dn_hsel      : out std_logic;
        dn_haddr     : out std_logic_vector(31 downto 0);
        dn_htrans    : out std_logic_vector(1 downto 0);
        dn_hwrite    : out std_logic;
        dn_hsize     : out std_logic_vector(2 downto 0);
        dn_hburst    : out std_logic_vector(2 downto 0);
        dn_hprot     : out std_logic_vector(3 downto 0);
        dn_hmastlock : out std_logic;
        dn_hwdata    : out std_logic_vector(31 downto 0);
        dn_hready    : out std_logic;
        dn_hrdata    : in  std_logic_vector(31 downto 0);
        dn_hreadyout : in  std_logic;
        dn_hresp     : in  std_logic
    );
end entity axion_apb_to_ahb_lite_wrap;

architecture rtl of axion_apb_to_ahb_lite_wrap is

    signal up_m2s : t_apb_m2s;
    signal up_s2m : t_apb_s2m;
    signal dn_m2s : t_ahb_lite_m2s;
    signal dn_s2m : t_ahb_lite_s2m;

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

    dn_hsel <= dn_m2s.hsel;
    dn_haddr <= dn_m2s.haddr;
    dn_htrans <= dn_m2s.htrans;
    dn_hwrite <= dn_m2s.hwrite;
    dn_hsize <= dn_m2s.hsize;
    dn_hburst <= dn_m2s.hburst;
    dn_hprot <= dn_m2s.hprot;
    dn_hmastlock <= dn_m2s.hmastlock;
    dn_hwdata <= dn_m2s.hwdata;
    dn_hready <= dn_m2s.hready;
    dn_s2m.hrdata <= dn_hrdata;
    dn_s2m.hreadyout <= dn_hreadyout;
    dn_s2m.hresp <= dn_hresp;

    u_dut : entity axion_common.axion_apb_to_ahb_lite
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
