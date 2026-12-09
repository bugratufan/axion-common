--------------------------------------------------------------------------------
-- Wishbone Master Adapter
--
-- Executes requests from the protocol-neutral request/response bus
-- (t_axion_req / t_axion_rsp) as Wishbone B4 single transfers, classic or
-- pipelined.
--
-- Behaviour:
--   - ADR is word aligned; SEL carries the byte lanes of a write and is
--     "1111" for reads.
--   - Classic (G_PIPELINED = false): CYC and STB stay high until ACK or ERR.
--   - Pipelined (G_PIPELINED = true): STB is high until the slave takes the
--     request (STALL low), CYC stays high until ACK or ERR.
--   - ERR completes the request with err = '1'.
--   - The next request is taken in the cycle of the acknowledge, so
--     consecutive transfers follow each other without an idle cycle; CYC
--     then stays high.
--   - All outputs of the Wishbone port are registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_wb_master_if is
    generic (
        G_PIPELINED : boolean := false
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Request/response bus
        REQ     : in  t_axion_req;
        RSP     : out t_axion_rsp;

        -- Wishbone master port (a Wishbone slave connects here)
        WB_M2S  : out t_wb_m2s;
        WB_S2M  : in  t_wb_s2m
    );
end entity axion_wb_master_if;

architecture rtl of axion_wb_master_if is

    -- ST_IDLE: no cycle on the bus
    -- ST_XFER: cycle in progress, waiting for ACK or ERR
    type t_state is (ST_IDLE, ST_XFER);

    signal state : t_state;
    signal m2s_r : t_wb_m2s;
    signal done  : std_logic;

begin

    WB_M2S <= m2s_r;

    done <= '1' when state = ST_XFER and (WB_S2M.ack = '1' or WB_S2M.err = '1') else '0';

    RSP.ready  <= '1' when state = ST_IDLE else done;
    RSP.done   <= done;
    RSP.err    <= WB_S2M.err;
    RSP.decerr <= '0';
    RSP.rdata  <= WB_S2M.rdat;

    p_main : process(i_clk)
        variable v_take : boolean;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state <= ST_IDLE;
                m2s_r <= C_WB_M2S_INIT;
            else
                v_take := state = ST_IDLE;
                if state = ST_XFER and G_PIPELINED and WB_S2M.stall = '0' then
                    -- the slave has taken the request
                    m2s_r.stb <= '0';
                end if;
                if done = '1' then
                    m2s_r.cyc <= '0';
                    m2s_r.stb <= '0';
                    state     <= ST_IDLE;
                    v_take    := true;
                end if;

                if v_take and REQ.valid = '1' then
                    m2s_r.cyc <= '1';
                    m2s_r.stb <= '1';
                    m2s_r.we  <= REQ.write;
                    m2s_r.adr <= REQ.addr(31 downto 2) & "00";
                    if REQ.write = '1' then
                        m2s_r.wdat <= REQ.wdata;
                        m2s_r.sel  <= REQ.strb;
                    else
                        m2s_r.sel  <= "1111";
                    end if;
                    state <= ST_XFER;
                end if;
            end if;
        end if;
    end process p_main;

end architecture rtl;
