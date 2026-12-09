--------------------------------------------------------------------------------
-- AXI4-Lite to Avalon-MM Bridge
--
-- Connects an AXI4-Lite master to an Avalon-MM slave.
--
--   AXI4-Lite master -> [UP] axion_axi_lite_to_avalon [DN] -> Avalon-MM slave
--
--   - WSTRB becomes byteenable; AxPROT is dropped (Avalon-MM has none).
--   - A read answered with SLVERROR or DECODEERROR becomes SLVERR. Avalon-MM has
--     no write response, so writes always complete with OKAY.
--   - The downstream address is word aligned.
--   - Requests are executed one at a time. Every output is registered; there
--     is one register stage in each direction.
--
-- Built from axion_axi_lite_slave_if and axion_avalon_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_axi_lite_to_avalon is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port - master connects here
        UP_M2S  : in  t_axi_lite_m2s;
        UP_S2M  : out t_axi_lite_s2m;

        -- Downstream port - slave connects here
        DN_M2S  : out t_avalon_m2s;
        DN_S2M  : in  t_avalon_s2m
    );
end entity axion_axi_lite_to_avalon;

architecture rtl of axion_axi_lite_to_avalon is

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

    u_master_if : entity work.axion_avalon_master_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            REQ     => req,
            RSP     => rsp,
            AVM_M2S => DN_M2S,
            AVM_S2M => DN_S2M
        );

end architecture rtl;
