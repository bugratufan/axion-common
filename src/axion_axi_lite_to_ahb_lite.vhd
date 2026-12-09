--------------------------------------------------------------------------------
-- AXI4-Lite to AHB-Lite Bridge
--
-- Connects an AXI4-Lite master to an AHB-Lite slave.
--
--   AXI4-Lite master -> [UP] axion_axi_lite_to_ahb_lite [DN] -> AHB-Lite slave
--
--   - Reads are word transfers. Writes follow WSTRB: lanes that AHB-Lite
--     cannot express in one transfer are split into halfword/byte transfers,
--     a write with WSTRB = 0000 completes OKAY without a transfer.
--   - AxPROT is mapped to HPROT, an ERROR response becomes SLVERR.
--   - DN_M2S.hsel is '1' and DN_M2S.hready mirrors DN_S2M.hreadyout.
--   - Every other output is registered; there is one register stage in each
--     direction and no combinational path from one port to the other. With
--     a zero wait-state slave
--     BVALID/RVALID is on the bus in the 3rd clock cycle after the request
--     handshake.
--
-- Built from axion_axi_lite_slave_if and axion_ahb_lite_master_if.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_axi_lite_to_ahb_lite is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port — master connects here
        UP_M2S  : in  t_axi_lite_m2s;
        UP_S2M  : out t_axi_lite_s2m;

        -- Downstream port — slave connects here
        DN_M2S  : out t_ahb_lite_m2s;
        DN_S2M  : in  t_ahb_lite_s2m
    );
end entity axion_axi_lite_to_ahb_lite;

architecture rtl of axion_axi_lite_to_ahb_lite is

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
