--------------------------------------------------------------------------------
-- APB Slave Adapter
--
-- Terminates an APB3/APB4 master and turns every transfer into a request on the
-- protocol-neutral request/response bus (t_axion_req / t_axion_rsp).
--
-- Behaviour:
--   - The request is issued straight from the bus in the setup phase; APB
--     keeps it stable for the whole transfer, so nothing is stored here.
--   - PREADY is low while the request is executed and high for exactly one
--     cycle to complete the transfer. PSLVERR is only ever high in that cycle.
--   - PRDATA is zero for writes and for failed reads.
--   - G_USE_PSTRB = false is for APB3 masters, which have no PSTRB: every write
--     then covers the whole word.
--   - Every output of the APB port is registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_apb_slave_if is
    generic (
        -- true : PSTRB selects the written byte lanes (APB4 master)
        -- false: PSTRB is ignored, writes cover the whole word (APB3 master)
        G_USE_PSTRB : boolean := true
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- APB slave port (an APB master connects here)
        APB_M2S : in  t_apb_m2s;
        APB_S2M : out t_apb_s2m;

        -- Request/response bus
        REQ     : out t_axion_req;
        RSP     : in  t_axion_rsp
    );
end entity axion_apb_slave_if;

architecture rtl of axion_apb_slave_if is

    -- ST_IDLE: no transfer, or its request has not been taken yet
    -- ST_BUSY: request is being executed
    -- ST_RESP: PREADY is high, the transfer ends in this cycle
    type t_state is (ST_IDLE, ST_BUSY, ST_RESP);

    signal state   : t_state;
    signal s2m_r   : t_apb_s2m;
    -- Direction of the transfer in progress, from its setup phase
    signal write_r : std_logic;
    -- The master dropped PSEL before the response (a protocol violation):
    -- the response of that transfer is discarded
    signal dropped : std_logic;

begin

    APB_S2M <= s2m_r;

    REQ.valid <= APB_M2S.psel when state = ST_IDLE else '0';
    REQ.write <= APB_M2S.pwrite;
    REQ.addr  <= APB_M2S.paddr;
    REQ.wdata <= APB_M2S.pwdata;
    REQ.prot  <= APB_M2S.pprot;
    REQ.strb  <= "0000"        when APB_M2S.pwrite = '0' else
                 APB_M2S.pstrb when G_USE_PSTRB else
                 "1111";

    p_main : process(i_clk)
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state         <= ST_IDLE;
                write_r       <= '0';
                dropped       <= '0';
                s2m_r.prdata  <= (others => '0');
                s2m_r.pready  <= '0';
                s2m_r.pslverr <= '0';
            else
                case state is
                    when ST_IDLE =>
                        dropped <= '0';
                        if APB_M2S.psel = '1' and RSP.ready = '1' then
                            write_r <= APB_M2S.pwrite;
                            state   <= ST_BUSY;
                        end if;

                    when ST_BUSY =>
                        if APB_M2S.psel = '0' then
                            dropped <= '1';
                        end if;
                        if RSP.done = '1' then
                            if dropped = '1' or APB_M2S.psel = '0' then
                                -- nobody is waiting for this response; a
                                -- transfer the master has started meanwhile
                                -- is taken from the idle state
                                state <= ST_IDLE;
                            else
                                s2m_r.pready  <= '1';
                                s2m_r.pslverr <= RSP.err;
                                if write_r = '0' and RSP.err = '0' then
                                    s2m_r.prdata <= RSP.rdata;
                                end if;
                                state <= ST_RESP;
                            end if;
                        end if;

                    when ST_RESP =>
                        s2m_r.pready  <= '0';
                        s2m_r.pslverr <= '0';
                        s2m_r.prdata  <= (others => '0');
                        state         <= ST_IDLE;
                end case;
            end if;
        end if;
    end process p_main;

end architecture rtl;
