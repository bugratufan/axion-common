--------------------------------------------------------------------------------
-- Wishbone to AXI4-Lite Bridge
--
-- Connects a Wishbone master to an AXI4-Lite slave.
--
--   Wishbone master -> [UP] axion_wishbone_to_axi_lite [DN] -> AXI4-Lite slave
--
--   - SEL becomes WSTRB; AxPROT is "000".
--   - SLVERR and DECERR become ERR.
--   - G_PIPELINED selects a Wishbone B4 pipelined master (STALL).
--   - The downstream address is word aligned.
--   - Requests are executed one at a time. Every output except STALL is
--     registered; there is one register stage in each direction.
--
-- Built from axion_wb_slave_if and axion_axi_lite_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_wishbone_to_axi_lite is
    generic (
        -- true: the Wishbone side uses B4 pipelined mode (STALL), false: classic
        G_PIPELINED : boolean := false
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port - master connects here
        UP_M2S  : in  t_wb_m2s;
        UP_S2M  : out t_wb_s2m;

        -- Downstream port - slave connects here
        DN_M2S  : out t_axi_lite_m2s;
        DN_S2M  : in  t_axi_lite_s2m
    );
end entity axion_wishbone_to_axi_lite;

architecture rtl of axion_wishbone_to_axi_lite is

    signal req : t_axion_req;
    signal rsp : t_axion_rsp;

begin

    u_slave_if : entity work.axion_wb_slave_if
        generic map (
            G_PIPELINED => G_PIPELINED
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            WB_M2S => UP_M2S,
            WB_S2M => UP_S2M,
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
