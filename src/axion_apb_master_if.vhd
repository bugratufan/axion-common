--------------------------------------------------------------------------------
-- APB Master Adapter
--
-- Executes requests from the protocol-neutral request/response bus
-- (t_axion_req / t_axion_rsp) as APB4 transfers (setup phase, access phase,
-- PREADY wait states, PSLVERR).
--
-- Behaviour:
--   - PADDR is word aligned; PSTRB carries the byte lanes of a write and is
--     zero for reads.
--   - PSLVERR completes the request with err = '1'.
--   - The next request is taken in the last cycle of the access phase, so
--     consecutive transfers follow each other without an idle cycle (PSEL
--     stays high).
--   - G_REJECT_PARTIAL_WRITES = true is for APB3 slaves, which have no PSTRB
--     and would write the whole word: a write that does not cover all four
--     byte lanes is then completed with err = '1' without any bus activity.
--   - All outputs of the APB port are registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_apb_master_if is
    generic (
        G_REJECT_PARTIAL_WRITES : boolean := false
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Request/response bus
        REQ     : in  t_axion_req;
        RSP     : out t_axion_rsp;

        -- APB master port (an APB slave connects here)
        APB_M2S : out t_apb_m2s;
        APB_S2M : in  t_apb_s2m
    );
end entity axion_apb_master_if;

architecture rtl of axion_apb_master_if is

    -- ST_SETUP : setup phase is on the bus
    -- ST_ACCESS: access phase is on the bus
    -- ST_REJECT: answering a rejected write
    type t_state is (ST_IDLE, ST_SETUP, ST_ACCESS, ST_REJECT);

    signal state : t_state;
    signal m2s_r : t_apb_m2s;
    signal done  : std_logic;

begin

    APB_M2S <= m2s_r;

    done <= '1' when (state = ST_ACCESS and APB_S2M.pready = '1') or state = ST_REJECT else '0';

    RSP.ready <= '1' when state = ST_IDLE else done;
    RSP.done  <= done;
    RSP.err   <= '1' when state = ST_REJECT else APB_S2M.pslverr;
    RSP.decerr <= '0';
    RSP.rdata <= APB_S2M.prdata;

    p_main : process(i_clk)
        variable v_take : boolean;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state <= ST_IDLE;
                m2s_r <= C_APB_M2S_INIT;
            else
                v_take := false;

                case state is
                    when ST_IDLE =>
                        v_take := true;

                    when ST_SETUP =>
                        m2s_r.penable <= '1';
                        state         <= ST_ACCESS;

                    when ST_ACCESS =>
                        if APB_S2M.pready = '1' then
                            m2s_r.psel    <= '0';
                            m2s_r.penable <= '0';
                            state         <= ST_IDLE;
                            v_take        := true;
                        end if;

                    when ST_REJECT =>
                        state  <= ST_IDLE;
                        v_take := true;
                end case;

                if v_take and REQ.valid = '1' then
                    if G_REJECT_PARTIAL_WRITES and REQ.write = '1' and REQ.strb /= "1111" then
                        state <= ST_REJECT;
                    else
                        m2s_r.paddr  <= REQ.addr(31 downto 2) & "00";
                        m2s_r.pwrite <= REQ.write;
                        m2s_r.pprot  <= REQ.prot;
                        m2s_r.psel   <= '1';
                        if REQ.write = '1' then
                            m2s_r.pwdata <= REQ.wdata;
                            m2s_r.pstrb  <= REQ.strb;
                        else
                            m2s_r.pstrb  <= "0000";
                        end if;
                        state <= ST_SETUP;
                    end if;
                end if;
            end if;
        end if;
    end process p_main;

end architecture rtl;
