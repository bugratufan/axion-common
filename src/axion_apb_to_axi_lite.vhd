--------------------------------------------------------------------------------
-- APB to AXI4-Lite Bridge
--
-- Connects an APB3/APB4 master to an AXI4-Lite slave.
--
--   APB master -> [UP] axion_apb_to_axi_lite [DN] -> AXI4-Lite slave
--
--   - PSTRB becomes WSTRB, PPROT becomes AxPROT, SLVERR/DECERR become PSLVERR.
--   - PREADY is low until the AXI4-Lite response has arrived.
--   - AWADDR/ARADDR are word aligned.
--   - Every output is registered; there is one register stage in each
--     direction. With a zero wait-state slave
--     PREADY is raised in the 3rd cycle of the access phase.
--
-- Built from axion_apb_slave_if and axion_axi_lite_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_apb_to_axi_lite is
    generic (
        -- true : PSTRB of the upstream APB4 master selects the written byte lanes
        -- false: upstream is APB3, writes always cover the whole word
        G_USE_PSTRB : boolean := true
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port — master connects here
        UP_M2S  : in  t_apb_m2s;
        UP_S2M  : out t_apb_s2m;

        -- Downstream port — slave connects here
        DN_M2S  : out t_axi_lite_m2s;
        DN_S2M  : in  t_axi_lite_s2m
    );
end entity axion_apb_to_axi_lite;

architecture rtl of axion_apb_to_axi_lite is

    signal req : t_axion_req;
    signal rsp : t_axion_rsp;

begin

    u_slave_if : entity work.axion_apb_slave_if
        generic map (
            G_USE_PSTRB => G_USE_PSTRB
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            APB_M2S => UP_M2S,
            APB_S2M => UP_S2M,
            REQ     => req,
            RSP     => rsp
        );

    u_master_if : entity work.axion_axi_lite_master_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            REQ     => req,
            RSP     => rsp,
            AXI_M2S => DN_M2S,
            AXI_S2M => DN_S2M
        );

end architecture rtl;
