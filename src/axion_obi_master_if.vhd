--------------------------------------------------------------------------------
-- OBI Master (Manager) Adapter
--
-- Executes requests from the protocol-neutral request/response bus
-- (t_axion_req / t_axion_rsp) as OBI 1.x transfers.
--
-- Behaviour:
--   - addr is word aligned; be carries the byte lanes of a write and is
--     "1111" for reads.
--   - req and the address-phase signals stay high and stable until gnt; the
--     response is taken in the cycle in which rvalid is high. One transfer
--     is outstanding at a time.
--   - err completes the request with err = '1'.
--   - The next request is taken in the cycle of rvalid, so consecutive
--     transfers follow each other without an idle cycle.
--   - All outputs of the OBI port are registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_obi_master_if is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Request/response bus
        REQ     : in  t_axion_req;
        RSP     : out t_axion_rsp;

        -- OBI manager port (an OBI subordinate connects here)
        OBI_M2S : out t_obi_m2s;
        OBI_S2M : in  t_obi_s2m
    );
end entity axion_obi_master_if;

architecture rtl of axion_obi_master_if is

    -- ST_ADDR: address phase on the bus, waiting for gnt
    -- ST_RESP: granted, waiting for rvalid
    type t_state is (ST_IDLE, ST_ADDR, ST_RESP);

    signal state : t_state;
    signal m2s_r : t_obi_m2s;
    signal done  : std_logic;

begin

    OBI_M2S <= m2s_r;

    done <= '1' when state = ST_RESP and OBI_S2M.rvalid = '1' else '0';

    RSP.ready  <= '1' when state = ST_IDLE else done;
    RSP.done   <= done;
    RSP.err    <= OBI_S2M.err;
    RSP.decerr <= '0';
    RSP.rdata  <= OBI_S2M.rdata;

    p_main : process(i_clk)
        variable v_take : boolean;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state <= ST_IDLE;
                m2s_r <= C_OBI_M2S_INIT;
            else
                v_take := false;
                case state is
                    when ST_IDLE =>
                        v_take := true;
                    when ST_ADDR =>
                        if OBI_S2M.gnt = '1' then
                            m2s_r.req <= '0';
                            state     <= ST_RESP;
                        end if;
                    when ST_RESP =>
                        if OBI_S2M.rvalid = '1' then
                            state  <= ST_IDLE;
                            v_take := true;
                        end if;
                end case;

                if v_take and REQ.valid = '1' then
                    m2s_r.req  <= '1';
                    m2s_r.we   <= REQ.write;
                    m2s_r.addr <= REQ.addr(31 downto 2) & "00";
                    if REQ.write = '1' then
                        m2s_r.wdata <= REQ.wdata;
                        m2s_r.be    <= REQ.strb;
                    else
                        m2s_r.be    <= "1111";
                    end if;
                    state <= ST_ADDR;
                end if;
            end if;
        end if;
    end process p_main;

end architecture rtl;
