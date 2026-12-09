--------------------------------------------------------------------------------
-- Avalon-MM to AXI4-Lite Bridge
--
-- Connects an Avalon-MM master to an AXI4-Lite slave.
--
--   Avalon-MM master -> [UP] axion_avalon_to_axi_lite [DN] -> AXI4-Lite slave
--
--   - byteenable becomes WSTRB; AxPROT is "000".
--   - A failed read is answered with SLVERROR (also for a DECERR). A failed
--     write completes without an error code (Avalon-MM has no write response).
--   - The downstream address is word aligned.
--   - Requests are executed one at a time. Every output is registered; there
--     is one register stage in each direction.
--
-- Built from axion_avalon_slave_if and axion_axi_lite_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_avalon_to_axi_lite is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port - master connects here
        UP_M2S  : in  t_avalon_m2s;
        UP_S2M  : out t_avalon_s2m;

        -- Downstream port - slave connects here
        DN_M2S  : out t_axi_lite_m2s;
        DN_S2M  : in  t_axi_lite_s2m
    );
end entity axion_avalon_to_axi_lite;

architecture rtl of axion_avalon_to_axi_lite is

    signal req : t_axion_req;
    signal rsp : t_axion_rsp;

begin

    u_slave_if : entity work.axion_avalon_slave_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            AVS_M2S => UP_M2S,
            AVS_S2M => UP_S2M,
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
