--------------------------------------------------------------------------------
-- APB to AHB-Lite Bridge
--
-- Connects an APB3/APB4 master to an AHB-Lite slave.
--
--   APB master -> [UP] axion_apb_to_ahb_lite [DN] -> AHB-Lite slave
--
--   - Reads are word transfers. Writes follow PSTRB: lanes that AHB-Lite
--     cannot express in one transfer are split into halfword/byte transfers,
--     a write with PSTRB = 0000 completes without a transfer.
--   - PPROT is mapped to HPROT, an ERROR response becomes PSLVERR.
--   - DN_M2S.hsel is '1' and DN_M2S.hready mirrors DN_S2M.hreadyout.
--   - Every other output is registered; there is one register stage in each
--     direction and no combinational path from one port to the other. With
--     a zero wait-state slave
--     PREADY is raised in the 3rd cycle of the access phase.
--
-- Built from axion_apb_slave_if and axion_ahb_lite_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_apb_to_ahb_lite is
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
        DN_M2S  : out t_ahb_lite_m2s;
        DN_S2M  : in  t_ahb_lite_s2m
    );
end entity axion_apb_to_ahb_lite;

architecture rtl of axion_apb_to_ahb_lite is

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

    u_master_if : entity work.axion_ahb_lite_master_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            REQ     => req,
            RSP     => rsp,
            AHB_M2S => DN_M2S,
            AHB_S2M => DN_S2M
        );

end architecture rtl;
