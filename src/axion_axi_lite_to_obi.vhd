--------------------------------------------------------------------------------
-- AXI4-Lite to OBI Bridge
--
-- Connects an AXI4-Lite master to an OBI slave.
--
--   AXI4-Lite master -> [UP] axion_axi_lite_to_obi [DN] -> OBI slave
--
--   - WSTRB becomes be; AxPROT is dropped (OBI 1.x has none).
--   - err becomes SLVERR.
--   - The downstream address is word aligned.
--   - Requests are executed one at a time. Every output is registered; there
--     is one register stage in each direction.
--
-- Built from axion_axi_lite_slave_if and axion_obi_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_axi_lite_to_obi is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port - master connects here
        UP_M2S  : in  t_axi_lite_m2s;
        UP_S2M  : out t_axi_lite_s2m;

        -- Downstream port - slave connects here
        DN_M2S  : out t_obi_m2s;
        DN_S2M  : in  t_obi_s2m
    );
end entity axion_axi_lite_to_obi;

architecture rtl of axion_axi_lite_to_obi is

    signal req : t_axion_req;
    signal rsp : t_axion_rsp;

begin

    u_slave_if : entity work.axion_axi_lite_slave_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            AXI_M2S => UP_M2S,
            AXI_S2M => UP_S2M,
            REQ     => req,
            RSP     => rsp
        );

    u_master_if : entity work.axion_obi_master_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            REQ     => req,
            RSP     => rsp,
            OBI_M2S => DN_M2S,
            OBI_S2M => DN_S2M
        );

end architecture rtl;
