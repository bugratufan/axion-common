--------------------------------------------------------------------------------
-- Example: a small APB slave built with the protocol adapter axion_apb_slave_if
--
-- The adapter handles the APB protocol (setup and access phase, PREADY,
-- PSLVERR, PRDATA) and hands the logic a plain request:
--
--   req.valid / rsp.ready   a request is taken in the cycle both are high
--   req.write, addr, wdata, strb
--   rsp.done                one cycle, at least one cycle after the request,
--                           together with rsp.err and rsp.rdata
--
-- Four 32-bit registers at 0x0, 0x4, 0x8 and 0xC; anything else is an error.
-- Replacing axion_apb_slave_if with axion_axi_lite_slave_if or
-- axion_ahb_lite_slave_if puts the same logic on another bus.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity custom_apb_slave is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        APB_M2S : in  t_apb_m2s;
        APB_S2M : out t_apb_s2m
    );
end entity custom_apb_slave;

architecture rtl of custom_apb_slave is

    type t_regs is array (0 to 3) of std_logic_vector(31 downto 0);

    signal req    : t_axion_req;
    signal rsp    : t_axion_rsp;
    signal regs   : t_regs;
    signal done_r : std_logic;
    signal err_r  : std_logic;
    signal data_r : std_logic_vector(31 downto 0);

begin

    u_apb : entity axion_common.axion_apb_slave_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            APB_M2S => APB_M2S,
            APB_S2M => APB_S2M,
            REQ     => req,
            RSP     => rsp
        );

    -- Always ready: every request is answered in the next cycle
    rsp.ready  <= '1';
    rsp.done   <= done_r;
    rsp.err    <= err_r;
    rsp.decerr <= '0';
    rsp.rdata  <= data_r;

    p_regs : process(i_clk)
        variable v_index : integer range 0 to 3;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                regs   <= (others => (others => '0'));
                done_r <= '0';
                err_r  <= '0';
                data_r <= (others => '0');
            else
                done_r <= req.valid;
                if req.valid = '1' then
                    v_index := to_integer(unsigned(req.addr(3 downto 2)));
                    if unsigned(req.addr(31 downto 4)) /= 0 then
                        err_r <= '1';
                    else
                        err_r  <= '0';
                        data_r <= regs(v_index);
                        if req.write = '1' then
                            for lane in 0 to 3 loop
                                if req.strb(lane) = '1' then
                                    regs(v_index)(8 * lane + 7 downto 8 * lane) <= req.wdata(8 * lane + 7 downto 8 * lane);
                                end if;
                            end loop;
                        end if;
                    end if;
                end if;
            end if;
        end if;
    end process p_regs;

end architecture rtl;
