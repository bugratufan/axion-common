--------------------------------------------------------------------------------
-- Wishbone Slave Adapter
--
-- Terminates a Wishbone B4 master (classic or pipelined) and turns every
-- transfer into a request on the protocol-neutral request/response bus
-- (t_axion_req / t_axion_rsp).
--
-- Behaviour:
--   - Classic (G_PIPELINED = false): a transfer starts when CYC and STB are
--     high; the request is issued straight from the bus (the master keeps it
--     stable until the acknowledge). STALL is driven low.
--   - Pipelined (G_PIPELINED = true): STALL is low only while the adapter can
--     take a request; a request is taken when CYC and STB are high and STALL
--     is low. The adapter executes one request at a time.
--   - ACK (or ERR for a failed request) is high for exactly one cycle; RDAT
--     is valid in that cycle and zero otherwise, for writes and failed reads.
--   - If the master drops CYC before the response (an aborted cycle), the
--     response is discarded.
--   - Wishbone has no protection bits: requests carry prot = "000".
--   - ACK, ERR and RDAT are registered; STALL is combinational from the
--     adapter state and the request/response bus (never from the master).
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_wb_slave_if is
    generic (
        G_PIPELINED : boolean := false
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Wishbone slave port (a Wishbone master connects here)
        WB_M2S  : in  t_wb_m2s;
        WB_S2M  : out t_wb_s2m;

        -- Request/response bus
        REQ     : out t_axion_req;
        RSP     : in  t_axion_rsp
    );
end entity axion_wb_slave_if;

architecture rtl of axion_wb_slave_if is

    type t_state is (ST_IDLE, ST_BUSY, ST_RESP);

    signal state   : t_state;
    signal rdat_r  : std_logic_vector(31 downto 0);
    signal ack_r   : std_logic;
    signal err_r   : std_logic;
    signal stall   : std_logic;
    signal take    : std_logic;
    signal write_r : std_logic;
    signal dropped : std_logic;

begin

    stall <= '0' when not G_PIPELINED else
             '0' when state = ST_IDLE and RSP.ready = '1' else
             '1';

    WB_S2M.rdat  <= rdat_r;
    WB_S2M.ack   <= ack_r;
    WB_S2M.err   <= err_r;
    WB_S2M.stall <= stall;

    REQ.valid <= WB_M2S.cyc and WB_M2S.stb when state = ST_IDLE else '0';
    REQ.write <= WB_M2S.we;
    REQ.addr  <= WB_M2S.adr;
    REQ.wdata <= WB_M2S.wdat;
    REQ.prot  <= "000";
    REQ.strb  <= WB_M2S.sel when WB_M2S.we = '1' else "0000";

    take <= '1' when state = ST_IDLE and WB_M2S.cyc = '1' and WB_M2S.stb = '1'
                     and RSP.ready = '1' else '0';

    p_main : process(i_clk)
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state   <= ST_IDLE;
                write_r <= '0';
                dropped <= '0';
                rdat_r  <= (others => '0');
                ack_r   <= '0';
                err_r   <= '0';
            else
                case state is
                    when ST_IDLE =>
                        dropped <= '0';
                        if take = '1' then
                            write_r <= WB_M2S.we;
                            state   <= ST_BUSY;
                        end if;

                    when ST_BUSY =>
                        if WB_M2S.cyc = '0' then
                            dropped <= '1';
                        end if;
                        if RSP.done = '1' then
                            if dropped = '1' or WB_M2S.cyc = '0' then
                                state <= ST_IDLE;
                            else
                                ack_r <= not RSP.err;
                                err_r <= RSP.err;
                                if write_r = '0' and RSP.err = '0' then
                                    rdat_r <= RSP.rdata;
                                end if;
                                state <= ST_RESP;
                            end if;
                        end if;

                    when ST_RESP =>
                        ack_r  <= '0';
                        err_r  <= '0';
                        rdat_r <= (others => '0');
                        state  <= ST_IDLE;
                end case;
            end if;
        end if;
    end process p_main;

end architecture rtl;
