--------------------------------------------------------------------------------
-- Avalon-MM Slave Adapter
--
-- Terminates an Avalon-MM host and turns every transfer into a request on the
-- protocol-neutral request/response bus (t_axion_req / t_axion_rsp).
--
-- Behaviour:
--   - waitrequest is high while the adapter is idle or busy and low for
--     exactly one cycle, the cycle that completes the transfer. readdata and
--     response belong to that cycle. (Avalon-MM allows waitrequest to be
--     high while no transfer is requested.)
--   - The request is issued straight from the bus; Avalon-MM keeps it stable
--     while waitrequest is high, so nothing is stored here.
--   - response: OKAY, or SLVERROR for a failed read (like every bridge between
--     protocols, every error is reported as a slave error). There is no
--     write response: a failed write completes like a successful one.
--   - If the host withdraws read/write before waitrequest drops (a protocol
--     violation), the request still completes once downstream and its
--     response is discarded.
--   - readdata is zero for writes and for failed reads.
--   - Avalon-MM has no protection bits: requests carry prot = "000".
--   - Every output of the Avalon port is registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_avalon_slave_if is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Avalon-MM agent port (an Avalon-MM host connects here)
        AVS_M2S : in  t_avalon_m2s;
        AVS_S2M : out t_avalon_s2m;

        -- Request/response bus
        REQ     : out t_axion_req;
        RSP     : in  t_axion_rsp
    );
end entity axion_avalon_slave_if;

architecture rtl of axion_avalon_slave_if is

    -- ST_IDLE: no transfer, or its request has not been taken yet
    -- ST_BUSY: request is being executed
    -- ST_RESP: waitrequest is low, the transfer ends in this cycle
    type t_state is (ST_IDLE, ST_BUSY, ST_RESP);

    signal state   : t_state;
    signal s2m_r   : t_avalon_s2m;
    signal request : std_logic;
    signal write_r : std_logic;
    -- The host dropped read/write before the response (a protocol
    -- violation): the response of that transfer is discarded
    signal dropped : std_logic;

begin

    AVS_S2M <= s2m_r;

    -- a write wins if a host (illegally) asserts read and write together
    request   <= AVS_M2S.read or AVS_M2S.write;
    REQ.valid <= request when state = ST_IDLE else '0';
    REQ.write <= AVS_M2S.write;
    REQ.addr  <= AVS_M2S.address;
    REQ.wdata <= AVS_M2S.writedata;
    REQ.prot  <= "000";
    REQ.strb  <= AVS_M2S.byteenable when AVS_M2S.write = '1' else "0000";

    p_main : process(i_clk)
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state   <= ST_IDLE;
                write_r <= '0';
                dropped <= '0';
                s2m_r   <= C_AVALON_S2M_INIT;
            else
                case state is
                    when ST_IDLE =>
                        dropped <= '0';
                        if request = '1' and RSP.ready = '1' then
                            write_r <= AVS_M2S.write;
                            state   <= ST_BUSY;
                        end if;

                    when ST_BUSY =>
                        if request = '0' then
                            dropped <= '1';
                        end if;
                        if RSP.done = '1' then
                            if dropped = '1' or request = '0' then
                                state <= ST_IDLE;
                            else
                                s2m_r.waitrequest <= '0';
                                if write_r = '0' then
                                    if RSP.err = '1' then
                                        s2m_r.response <= C_AVALON_RESP_SLVERR;
                                    else
                                        s2m_r.readdata <= RSP.rdata;
                                    end if;
                                end if;
                                state <= ST_RESP;
                            end if;
                        end if;

                    when ST_RESP =>
                        s2m_r <= C_AVALON_S2M_INIT;
                        state <= ST_IDLE;
                end case;
            end if;
        end if;
    end process p_main;

end architecture rtl;
