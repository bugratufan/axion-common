--------------------------------------------------------------------------------
-- axion_apb_mux cocotb wrapper
--
-- Exposes the upstream port and 4 downstream ports of axion_apb_mux as flat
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

entity axion_apb_mux_wrap is
    generic (
        G_SUBTRACT_BASE : boolean := false
    );
    port (
        i_clk       : in  std_logic;
        i_rst_n     : in  std_logic;
        up_paddr    : in  std_logic_vector(31 downto 0);
        up_psel     : in  std_logic;
        up_penable  : in  std_logic;
        up_pwrite   : in  std_logic;
        up_pwdata   : in  std_logic_vector(31 downto 0);
        up_pstrb    : in  std_logic_vector(3 downto 0);
        up_pprot    : in  std_logic_vector(2 downto 0);
        up_prdata   : out std_logic_vector(31 downto 0);
        up_pready   : out std_logic;
        up_pslverr  : out std_logic;
        dn0_paddr   : out std_logic_vector(31 downto 0);
        dn0_psel    : out std_logic;
        dn0_penable : out std_logic;
        dn0_pwrite  : out std_logic;
        dn0_pwdata  : out std_logic_vector(31 downto 0);
        dn0_pstrb   : out std_logic_vector(3 downto 0);
        dn0_pprot   : out std_logic_vector(2 downto 0);
        dn0_prdata  : in  std_logic_vector(31 downto 0);
        dn0_pready  : in  std_logic;
        dn0_pslverr : in  std_logic;
        dn1_paddr   : out std_logic_vector(31 downto 0);
        dn1_psel    : out std_logic;
        dn1_penable : out std_logic;
        dn1_pwrite  : out std_logic;
        dn1_pwdata  : out std_logic_vector(31 downto 0);
        dn1_pstrb   : out std_logic_vector(3 downto 0);
        dn1_pprot   : out std_logic_vector(2 downto 0);
        dn1_prdata  : in  std_logic_vector(31 downto 0);
        dn1_pready  : in  std_logic;
        dn1_pslverr : in  std_logic;
        dn2_paddr   : out std_logic_vector(31 downto 0);
        dn2_psel    : out std_logic;
        dn2_penable : out std_logic;
        dn2_pwrite  : out std_logic;
        dn2_pwdata  : out std_logic_vector(31 downto 0);
        dn2_pstrb   : out std_logic_vector(3 downto 0);
        dn2_pprot   : out std_logic_vector(2 downto 0);
        dn2_prdata  : in  std_logic_vector(31 downto 0);
        dn2_pready  : in  std_logic;
        dn2_pslverr : in  std_logic;
        dn3_paddr   : out std_logic_vector(31 downto 0);
        dn3_psel    : out std_logic;
        dn3_penable : out std_logic;
        dn3_pwrite  : out std_logic;
        dn3_pwdata  : out std_logic_vector(31 downto 0);
        dn3_pstrb   : out std_logic_vector(3 downto 0);
        dn3_pprot   : out std_logic_vector(2 downto 0);
        dn3_prdata  : in  std_logic_vector(31 downto 0);
        dn3_pready  : in  std_logic;
        dn3_pslverr : in  std_logic
    );
end entity axion_apb_mux_wrap;

architecture rtl of axion_apb_mux_wrap is

    signal up_m2s : t_apb_m2s;
    signal up_s2m : t_apb_s2m;
    signal dn_m2s : t_apb_m2s_array(0 to 3);
    signal dn_s2m : t_apb_s2m_array(0 to 3);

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

    dn0_paddr <= dn_m2s(0).paddr;
    dn0_psel <= dn_m2s(0).psel;
    dn0_penable <= dn_m2s(0).penable;
    dn0_pwrite <= dn_m2s(0).pwrite;
    dn0_pwdata <= dn_m2s(0).pwdata;
    dn0_pstrb <= dn_m2s(0).pstrb;
    dn0_pprot <= dn_m2s(0).pprot;
    dn_s2m(0).prdata <= dn0_prdata;
    dn_s2m(0).pready <= dn0_pready;
    dn_s2m(0).pslverr <= dn0_pslverr;

    dn1_paddr <= dn_m2s(1).paddr;
    dn1_psel <= dn_m2s(1).psel;
    dn1_penable <= dn_m2s(1).penable;
    dn1_pwrite <= dn_m2s(1).pwrite;
    dn1_pwdata <= dn_m2s(1).pwdata;
    dn1_pstrb <= dn_m2s(1).pstrb;
    dn1_pprot <= dn_m2s(1).pprot;
    dn_s2m(1).prdata <= dn1_prdata;
    dn_s2m(1).pready <= dn1_pready;
    dn_s2m(1).pslverr <= dn1_pslverr;

    dn2_paddr <= dn_m2s(2).paddr;
    dn2_psel <= dn_m2s(2).psel;
    dn2_penable <= dn_m2s(2).penable;
    dn2_pwrite <= dn_m2s(2).pwrite;
    dn2_pwdata <= dn_m2s(2).pwdata;
    dn2_pstrb <= dn_m2s(2).pstrb;
    dn2_pprot <= dn_m2s(2).pprot;
    dn_s2m(2).prdata <= dn2_prdata;
    dn_s2m(2).pready <= dn2_pready;
    dn_s2m(2).pslverr <= dn2_pslverr;

    dn3_paddr <= dn_m2s(3).paddr;
    dn3_psel <= dn_m2s(3).psel;
    dn3_penable <= dn_m2s(3).penable;
    dn3_pwrite <= dn_m2s(3).pwrite;
    dn3_pwdata <= dn_m2s(3).pwdata;
    dn3_pstrb <= dn_m2s(3).pstrb;
    dn3_pprot <= dn_m2s(3).pprot;
    dn_s2m(3).prdata <= dn3_prdata;
    dn_s2m(3).pready <= dn3_pready;
    dn_s2m(3).pslverr <= dn3_pslverr;

    u_dut : entity axion_common.axion_apb_mux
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
            UP_M2S     => up_m2s,
            UP_S2M     => up_s2m,
            DN_ARR_M2S => dn_m2s,
            DN_ARR_S2M => dn_s2m
        );

end architecture rtl;
