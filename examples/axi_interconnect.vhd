--------------------------------------------------------------------------------
-- Example: AXI4-Lite interconnect with the smart bridge, a router and a filter
--
--   AXI4-Lite master --> axion_axi_lite_smart_bridge
--        |-- 0x0000_0000 .. 0x0000_0FFF  slave 0, sees the full address
--        |-- 0x0000_1000 .. 0x0000_1FFF  axion_axi_lite_router --> slave 1, sees 0x000 .. 0xFFF
--        `-- 0x0001_0000 .. 0x0001_FFFF  axion_axi_lite_filter --> slave 2, only 0x0001_0000 .. 0x0001_00FF
--                                                                   of its 64 KiB range is reachable
--
-- A slave that does not answer within 1024 clock cycles gets SLVERR from the
-- smart bridge and cannot block the bus for the others.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axi_interconnect is
    port (
        i_clk     : in  std_logic;
        i_rst_n   : in  std_logic;

        S_AXI_M2S : in  t_axi_lite_m2s;
        S_AXI_S2M : out t_axi_lite_s2m;

        M_AXI_M2S : out t_axi_lite_m2s_array(0 to 2);
        M_AXI_S2M : in  t_axi_lite_s2m_array(0 to 2)
    );
end entity axi_interconnect;

architecture rtl of axi_interconnect is

    signal arr_m2s : t_axi_lite_m2s_array(0 to 2);
    signal arr_s2m : t_axi_lite_s2m_array(0 to 2);

begin

    u_bridge : entity axion_common.axion_axi_lite_smart_bridge
        generic map (
            G_BASE_ADDRS    => (0 => x"00000000", 1 => x"00001000", 2 => x"00010000"),
            G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"00000FFF", 2 => x"0000FFFF"),
            g_SLAVE_TIMEOUT => 1024
        )
        port map (
            i_clk         => i_clk,
            i_rst_n       => i_rst_n,
            M_AXI_M2S     => S_AXI_M2S,
            M_AXI_S2M     => S_AXI_S2M,
            S_AXI_ARR_M2S => arr_m2s,
            S_AXI_ARR_S2M => arr_s2m
        );

    -- slave 0: connected directly
    M_AXI_M2S(0) <= arr_m2s(0);
    arr_s2m(0)   <= M_AXI_S2M(0);

    -- slave 1: the base address is removed
    u_router : entity axion_common.axion_axi_lite_router
        generic map (
            G_BASE_ADDR  => x"00001000",
            G_ADDR_RANGE => x"00000FFF"
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => arr_m2s(1),
            UP_S2M  => arr_s2m(1),
            DN_M2S  => M_AXI_M2S(1),
            DN_S2M  => M_AXI_S2M(1)
        );

    -- slave 2: only the first 256 bytes may be accessed
    u_filter : entity axion_common.axion_axi_lite_filter
        generic map (
            G_ADDR_BEGIN => x"00010000",
            G_ADDR_END   => x"000100FF"
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => arr_m2s(2),
            UP_S2M  => arr_s2m(2),
            DN_M2S  => M_AXI_M2S(2),
            DN_S2M  => M_AXI_S2M(2)
        );

end architecture rtl;
