--------------------------------------------------------------------------------
-- AXI4-Lite to APB Bridge
--
-- Connects an AXI4-Lite master to an APB3/APB4 slave.
--
--   AXI4-Lite master -> [UP] axion_axi_lite_to_apb [DN] -> APB slave
--
--   - WSTRB becomes PSTRB, AxPROT becomes PPROT, PSLVERR becomes SLVERR.
--   - AW, W and AR are accepted in any order; simultaneous reads and writes
--     are executed one after the other, alternating.
--   - PADDR is word aligned.
--   - Every output is registered; there is one register stage in each
--     direction. With a zero wait-state slave
--     BVALID/RVALID is on the bus in the 3rd clock cycle after the request
--     handshake.
--
-- Built from axion_axi_lite_slave_if and axion_apb_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_axi_lite_to_apb is
    generic (
        -- true : downstream is an APB3 slave (no PSTRB); writes that do not cover
        --        the whole word are answered with an error and never reach it
        G_REJECT_PARTIAL_WRITES : boolean := false
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port — master connects here
        UP_M2S  : in  t_axi_lite_m2s;
        UP_S2M  : out t_axi_lite_s2m;

        -- Downstream port — slave connects here
        DN_M2S  : out t_apb_m2s;
        DN_S2M  : in  t_apb_s2m
    );
end entity axion_axi_lite_to_apb;

architecture rtl of axion_axi_lite_to_apb is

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

    u_master_if : entity work.axion_apb_master_if
        generic map (
            G_REJECT_PARTIAL_WRITES => G_REJECT_PARTIAL_WRITES
        )
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            REQ     => req,
            RSP     => rsp,
            APB_M2S => DN_M2S,
            APB_S2M => DN_S2M
        );

end architecture rtl;
