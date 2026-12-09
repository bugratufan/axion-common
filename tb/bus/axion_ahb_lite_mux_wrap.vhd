--------------------------------------------------------------------------------
-- axion_ahb_lite_mux cocotb wrapper
--
-- Exposes the upstream port and 4 downstream ports of axion_ahb_lite_mux as flat
-- signals (up_*, dn0_* .. dn3_*). See the generic map for the address map.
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

entity axion_ahb_lite_mux_wrap is
    generic (
        G_SUBTRACT_BASE : boolean := false
    );
    port (
        i_clk         : in  std_logic;
        i_rst_n       : in  std_logic;
        up_hsel       : in  std_logic;
        up_haddr      : in  std_logic_vector(31 downto 0);
        up_htrans     : in  std_logic_vector(1 downto 0);
        up_hwrite     : in  std_logic;
        up_hsize      : in  std_logic_vector(2 downto 0);
        up_hburst     : in  std_logic_vector(2 downto 0);
        up_hprot      : in  std_logic_vector(3 downto 0);
        up_hmastlock  : in  std_logic;
        up_hwdata     : in  std_logic_vector(31 downto 0);
        up_hready_in  : in  std_logic;
        up_hrdata     : out std_logic_vector(31 downto 0);
        up_hreadyout  : out std_logic;
        up_hresp      : out std_logic;
        dn0_hsel      : out std_logic;
        dn0_haddr     : out std_logic_vector(31 downto 0);
        dn0_htrans    : out std_logic_vector(1 downto 0);
        dn0_hwrite    : out std_logic;
        dn0_hsize     : out std_logic_vector(2 downto 0);
        dn0_hburst    : out std_logic_vector(2 downto 0);
        dn0_hprot     : out std_logic_vector(3 downto 0);
        dn0_hmastlock : out std_logic;
        dn0_hwdata    : out std_logic_vector(31 downto 0);
        dn0_hready    : out std_logic;
        dn0_hrdata    : in  std_logic_vector(31 downto 0);
        dn0_hreadyout : in  std_logic;
        dn0_hresp     : in  std_logic;
        dn1_hsel      : out std_logic;
        dn1_haddr     : out std_logic_vector(31 downto 0);
        dn1_htrans    : out std_logic_vector(1 downto 0);
        dn1_hwrite    : out std_logic;
        dn1_hsize     : out std_logic_vector(2 downto 0);
        dn1_hburst    : out std_logic_vector(2 downto 0);
        dn1_hprot     : out std_logic_vector(3 downto 0);
        dn1_hmastlock : out std_logic;
        dn1_hwdata    : out std_logic_vector(31 downto 0);
        dn1_hready    : out std_logic;
        dn1_hrdata    : in  std_logic_vector(31 downto 0);
        dn1_hreadyout : in  std_logic;
        dn1_hresp     : in  std_logic;
        dn2_hsel      : out std_logic;
        dn2_haddr     : out std_logic_vector(31 downto 0);
        dn2_htrans    : out std_logic_vector(1 downto 0);
        dn2_hwrite    : out std_logic;
        dn2_hsize     : out std_logic_vector(2 downto 0);
        dn2_hburst    : out std_logic_vector(2 downto 0);
        dn2_hprot     : out std_logic_vector(3 downto 0);
        dn2_hmastlock : out std_logic;
        dn2_hwdata    : out std_logic_vector(31 downto 0);
        dn2_hready    : out std_logic;
        dn2_hrdata    : in  std_logic_vector(31 downto 0);
        dn2_hreadyout : in  std_logic;
        dn2_hresp     : in  std_logic;
        dn3_hsel      : out std_logic;
        dn3_haddr     : out std_logic_vector(31 downto 0);
        dn3_htrans    : out std_logic_vector(1 downto 0);
        dn3_hwrite    : out std_logic;
        dn3_hsize     : out std_logic_vector(2 downto 0);
        dn3_hburst    : out std_logic_vector(2 downto 0);
        dn3_hprot     : out std_logic_vector(3 downto 0);
        dn3_hmastlock : out std_logic;
        dn3_hwdata    : out std_logic_vector(31 downto 0);
        dn3_hready    : out std_logic;
        dn3_hrdata    : in  std_logic_vector(31 downto 0);
        dn3_hreadyout : in  std_logic;
        dn3_hresp     : in  std_logic
    );
end entity axion_ahb_lite_mux_wrap;

architecture rtl of axion_ahb_lite_mux_wrap is

    signal up_m2s : t_ahb_lite_m2s;
    signal up_s2m : t_ahb_lite_s2m;
    signal dn_m2s : t_ahb_lite_m2s_array(0 to 3);
    signal dn_s2m : t_ahb_lite_s2m_array(0 to 3);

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

    dn0_hsel <= dn_m2s(0).hsel;
    dn0_haddr <= dn_m2s(0).haddr;
    dn0_htrans <= dn_m2s(0).htrans;
    dn0_hwrite <= dn_m2s(0).hwrite;
    dn0_hsize <= dn_m2s(0).hsize;
    dn0_hburst <= dn_m2s(0).hburst;
    dn0_hprot <= dn_m2s(0).hprot;
    dn0_hmastlock <= dn_m2s(0).hmastlock;
    dn0_hwdata <= dn_m2s(0).hwdata;
    dn0_hready <= dn_m2s(0).hready;
    dn_s2m(0).hrdata <= dn0_hrdata;
    dn_s2m(0).hreadyout <= dn0_hreadyout;
    dn_s2m(0).hresp <= dn0_hresp;

    dn1_hsel <= dn_m2s(1).hsel;
    dn1_haddr <= dn_m2s(1).haddr;
    dn1_htrans <= dn_m2s(1).htrans;
    dn1_hwrite <= dn_m2s(1).hwrite;
    dn1_hsize <= dn_m2s(1).hsize;
    dn1_hburst <= dn_m2s(1).hburst;
    dn1_hprot <= dn_m2s(1).hprot;
    dn1_hmastlock <= dn_m2s(1).hmastlock;
    dn1_hwdata <= dn_m2s(1).hwdata;
    dn1_hready <= dn_m2s(1).hready;
    dn_s2m(1).hrdata <= dn1_hrdata;
    dn_s2m(1).hreadyout <= dn1_hreadyout;
    dn_s2m(1).hresp <= dn1_hresp;

    dn2_hsel <= dn_m2s(2).hsel;
    dn2_haddr <= dn_m2s(2).haddr;
    dn2_htrans <= dn_m2s(2).htrans;
    dn2_hwrite <= dn_m2s(2).hwrite;
    dn2_hsize <= dn_m2s(2).hsize;
    dn2_hburst <= dn_m2s(2).hburst;
    dn2_hprot <= dn_m2s(2).hprot;
    dn2_hmastlock <= dn_m2s(2).hmastlock;
    dn2_hwdata <= dn_m2s(2).hwdata;
    dn2_hready <= dn_m2s(2).hready;
    dn_s2m(2).hrdata <= dn2_hrdata;
    dn_s2m(2).hreadyout <= dn2_hreadyout;
    dn_s2m(2).hresp <= dn2_hresp;

    dn3_hsel <= dn_m2s(3).hsel;
    dn3_haddr <= dn_m2s(3).haddr;
    dn3_htrans <= dn_m2s(3).htrans;
    dn3_hwrite <= dn_m2s(3).hwrite;
    dn3_hsize <= dn_m2s(3).hsize;
    dn3_hburst <= dn_m2s(3).hburst;
    dn3_hprot <= dn_m2s(3).hprot;
    dn3_hmastlock <= dn_m2s(3).hmastlock;
    dn3_hwdata <= dn_m2s(3).hwdata;
    dn3_hready <= dn_m2s(3).hready;
    dn_s2m(3).hrdata <= dn3_hrdata;
    dn_s2m(3).hreadyout <= dn3_hreadyout;
    dn_s2m(3).hresp <= dn3_hresp;

    u_dut : entity axion_common.axion_ahb_lite_mux
        generic map (
            -- slave 0: 0x0000_1000 .. 0x0000_1FFF
            -- slave 1: 0x0000_2000 .. 0x0000_20FF
            -- slave 2: 0x8000_0000 .. 0xFFFF_FFFF, overlapped by slave 3
            -- slave 3: 0x8000_0000 .. 0x8000_000F (never wins: slave 2 has priority)
            G_BASE_ADDRS    => (0 => x"00001000", 1 => x"00002000", 2 => x"80000000", 3 => x"80000000"),
            G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"000000FF", 2 => x"7FFFFFFF", 3 => x"0000000F"),
            G_SUBTRACT_BASE => G_SUBTRACT_BASE
        )
        port map (
            i_clk      => i_clk,
            i_rst_n    => i_rst_n,
            UP_M2S     => up_m2s,
            UP_S2M     => up_s2m,
            DN_ARR_M2S => dn_m2s,
            DN_ARR_S2M => dn_s2m
        );

end architecture rtl;
