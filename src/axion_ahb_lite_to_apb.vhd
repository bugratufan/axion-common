--------------------------------------------------------------------------------
-- AHB-Lite to APB Bridge
--
-- Connects an AHB-Lite master to an APB3/APB4 slave.
--
--   AHB-Lite master -> [UP] axion_ahb_lite_to_apb [DN] -> APB slave
--
--   - HSIZE/HADDR[1:0] become PSTRB, HPROT becomes PPROT, PSLVERR becomes the
--     two-cycle ERROR response.
--   - HREADYOUT is low while the APB transfer runs; pipelined address phases
--     are held on the bus and served in order.
--   - PADDR is word aligned.
--   - Every output is registered; there is one register stage in each
--     direction. With a zero wait-state slave
--     a read has 2 wait states and a write 3.
--
-- Built from axion_ahb_lite_slave_if and axion_apb_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_ahb_lite_to_apb is
    generic (
        -- true : downstream is an APB3 slave (no PSTRB); writes that do not cover
        --        the whole word are answered with an error and never reach it
        G_REJECT_PARTIAL_WRITES : boolean := false
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port — master connects here
        UP_M2S  : in  t_ahb_lite_m2s;
        UP_S2M  : out t_ahb_lite_s2m;

        -- Downstream port — slave connects here
        DN_M2S  : out t_apb_m2s;
        DN_S2M  : in  t_apb_s2m
    );
end entity axion_ahb_lite_to_apb;

architecture rtl of axion_ahb_lite_to_apb is

    signal req : t_axion_req;
    signal rsp : t_axion_rsp;

begin

    u_slave_if : entity work.axion_ahb_lite_slave_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            AHB_M2S => UP_M2S,
            AHB_S2M => UP_S2M,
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
