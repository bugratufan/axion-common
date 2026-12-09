--------------------------------------------------------------------------------
-- Example: APB peripherals behind an AXI4-Lite master
--
--   AXI4-Lite master --> axion_axi_lite_to_apb --> axion_apb_mux --+--> timer   0x4000_0000 .. 0x4000_0FFF
--                                                                  +--> uart    0x4000_1000 .. 0x4000_1FFF
--                                                                  +--> gpio    0x4000_2000 .. 0x4000_20FF
--
-- G_SUBTRACT_BASE = true: every peripheral sees addresses starting at 0.
-- An address outside the three ranges is answered by the mux with PSLVERR,
-- which the bridge reports to the master as SLVERR.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axi_to_apb_peripherals is
    port (
        i_clk     : in  std_logic;
        i_rst_n   : in  std_logic;

        -- from the AXI4-Lite master (CPU, JTAG-to-AXI, ...)
        S_AXI_M2S : in  t_axi_lite_m2s;
        S_AXI_S2M : out t_axi_lite_s2m;

        -- to the APB peripherals: 0 = timer, 1 = uart, 2 = gpio
        M_APB_M2S : out t_apb_m2s_array(0 to 2);
        M_APB_S2M : in  t_apb_s2m_array(0 to 2)
    );
end entity axi_to_apb_peripherals;

architecture rtl of axi_to_apb_peripherals is

    signal apb_m2s : t_apb_m2s;
    signal apb_s2m : t_apb_s2m;

begin

    u_bridge : entity axion_common.axion_axi_lite_to_apb
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => S_AXI_M2S,
            UP_S2M  => S_AXI_S2M,
            DN_M2S  => apb_m2s,
            DN_S2M  => apb_s2m
        );

    u_mux : entity axion_common.axion_apb_mux
        generic map (
            G_BASE_ADDRS    => (0 => x"40000000", 1 => x"40001000", 2 => x"40002000"),
            G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"00000FFF", 2 => x"000000FF"),
            G_SUBTRACT_BASE => true
        )
        port map (
            UP_M2S     => apb_m2s,
            UP_S2M     => apb_s2m,
            DN_ARR_M2S => M_APB_M2S,
            DN_ARR_S2M => M_APB_S2M
        );

end architecture rtl;
