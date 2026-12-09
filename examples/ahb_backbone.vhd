--------------------------------------------------------------------------------
-- Example: AHB-Lite backbone with an APB subsystem and an AXI4-Lite IP
--
--   AXI4-Lite master
--        |
--   axion_axi_lite_to_ahb_lite
--        |
--   axion_ahb_lite_mux
--        |-- 0x0000_0000 .. 0x0000_FFFF  AHB-Lite slave (port M_AHB)
--        |-- 0x0001_0000 .. 0x0001_FFFF  axion_ahb_lite_to_apb      --> APB slave  (port M_APB)
--        `-- 0x8000_0000 .. 0x8000_FFFF  axion_ahb_lite_to_axi_lite --> AXI4-Lite  (port M_AXI)
--
-- The mux hands the bus-wide HREADY to every slave in its m2s record, so an
-- AHB-Lite slave connects to M_AHB_M2S / M_AHB_S2M directly.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity ahb_backbone is
    port (
        i_clk     : in  std_logic;
        i_rst_n   : in  std_logic;

        S_AXI_M2S : in  t_axi_lite_m2s;
        S_AXI_S2M : out t_axi_lite_s2m;

        M_AHB_M2S : out t_ahb_lite_m2s;
        M_AHB_S2M : in  t_ahb_lite_s2m;

        M_APB_M2S : out t_apb_m2s;
        M_APB_S2M : in  t_apb_s2m;

        M_AXI_M2S : out t_axi_lite_m2s;
        M_AXI_S2M : in  t_axi_lite_s2m
    );
end entity ahb_backbone;

architecture rtl of ahb_backbone is

    signal ahb_m2s     : t_ahb_lite_m2s;
    signal ahb_s2m     : t_ahb_lite_s2m;
    signal ahb_arr_m2s : t_ahb_lite_m2s_array(0 to 2);
    signal ahb_arr_s2m : t_ahb_lite_s2m_array(0 to 2);

begin

    u_axi_to_ahb : entity axion_common.axion_axi_lite_to_ahb_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => S_AXI_M2S,
            UP_S2M  => S_AXI_S2M,
            DN_M2S  => ahb_m2s,
            DN_S2M  => ahb_s2m
        );

    u_ahb_mux : entity axion_common.axion_ahb_lite_mux
        generic map (
            G_BASE_ADDRS  => (0 => x"00000000", 1 => x"00010000", 2 => x"80000000"),
            G_ADDR_RANGES => (0 => x"0000FFFF", 1 => x"0000FFFF", 2 => x"0000FFFF")
        )
        port map (
            i_clk      => i_clk,
            i_rst_n    => i_rst_n,
            UP_M2S     => ahb_m2s,
            UP_S2M     => ahb_s2m,
            DN_ARR_M2S => ahb_arr_m2s,
            DN_ARR_S2M => ahb_arr_s2m
        );

    -- slave 0: an AHB-Lite slave, connected directly
    M_AHB_M2S      <= ahb_arr_m2s(0);
    ahb_arr_s2m(0) <= M_AHB_S2M;

    -- slave 1: APB
    u_ahb_to_apb : entity axion_common.axion_ahb_lite_to_apb
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => ahb_arr_m2s(1),
            UP_S2M  => ahb_arr_s2m(1),
            DN_M2S  => M_APB_M2S,
            DN_S2M  => M_APB_S2M
        );

    -- slave 2: AXI4-Lite
    u_ahb_to_axi : entity axion_common.axion_ahb_lite_to_axi_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => ahb_arr_m2s(2),
            UP_S2M  => ahb_arr_s2m(2),
            DN_M2S  => M_AXI_M2S,
            DN_S2M  => M_AXI_S2M
        );

end architecture rtl;
