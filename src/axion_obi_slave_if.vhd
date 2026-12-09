--------------------------------------------------------------------------------
-- OBI Slave (Subordinate) Adapter
--
-- Terminates an OBI 1.x manager and turns every transfer into a request on
-- the protocol-neutral request/response bus (t_axion_req / t_axion_rsp).
--
-- Behaviour:
--   - gnt is high while the adapter can take a request; it does not depend on
--     req. A request is taken in the cycle in which req and gnt are high.
--   - Every request, read or write, gets one response: rvalid is high for
--     exactly one cycle, with rdata (reads) and err. rdata is zero for writes
--     and failed reads.
--   - One request is executed at a time; gnt is low until its response has
--     been given.
--   - OBI 1.x has no protection bits: requests carry prot = "000".
--   - rvalid, rdata and err are registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_obi_slave_if is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- OBI subordinate port (an OBI manager connects here)
        OBI_M2S : in  t_obi_m2s;
        OBI_S2M : out t_obi_s2m;

        -- Request/response bus
        REQ     : out t_axion_req;
        RSP     : in  t_axion_rsp
    );
end entity axion_obi_slave_if;

architecture rtl of axion_obi_slave_if is

    type t_state is (ST_IDLE, ST_BUSY, ST_RESP);

    signal state    : t_state;
    signal gnt      : std_logic;
    signal write_r  : std_logic;
    signal rvalid_r : std_logic;
    signal rdata_r  : std_logic_vector(31 downto 0);
    signal err_r    : std_logic;

begin

    gnt <= RSP.ready when state = ST_IDLE else '0';

    OBI_S2M.gnt    <= gnt;
    OBI_S2M.rvalid <= rvalid_r;
    OBI_S2M.rdata  <= rdata_r;
    OBI_S2M.err    <= err_r;

    REQ.valid <= OBI_M2S.req when state = ST_IDLE else '0';
    REQ.write <= OBI_M2S.we;
    REQ.addr  <= OBI_M2S.addr;
    REQ.wdata <= OBI_M2S.wdata;
    REQ.prot  <= "000";
    REQ.strb  <= OBI_M2S.be when OBI_M2S.we = '1' else "0000";

    p_main : process(i_clk)
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state    <= ST_IDLE;
                write_r  <= '0';
                rvalid_r <= '0';
                rdata_r  <= (others => '0');
                err_r    <= '0';
            else
                case state is
                    when ST_IDLE =>
                        if OBI_M2S.req = '1' and gnt = '1' then
                            write_r <= OBI_M2S.we;
                            state   <= ST_BUSY;
                        end if;

                    when ST_BUSY =>
                        if RSP.done = '1' then
                            rvalid_r <= '1';
                            err_r    <= RSP.err;
                            if write_r = '0' and RSP.err = '0' then
                                rdata_r <= RSP.rdata;
                            end if;
                            state <= ST_RESP;
                        end if;

                    when ST_RESP =>
                        rvalid_r <= '0';
                        err_r    <= '0';
                        rdata_r  <= (others => '0');
                        state    <= ST_IDLE;
                end case;
            end if;
        end if;
    end process p_main;

end architecture rtl;
