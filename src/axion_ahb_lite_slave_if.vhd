--------------------------------------------------------------------------------
-- AHB-Lite Slave Adapter
--
-- Terminates an AHB-Lite master and turns every transfer into a request on the
-- protocol-neutral request/response bus (t_axion_req / t_axion_rsp).
--
-- Behaviour:
--   - An address phase is accepted when HSEL, HREADY and HTRANS[1] are high.
--     IDLE and BUSY transfers get a zero wait-state OKAY response.
--   - A read is issued straight from its address phase. A write is issued in
--     the first cycle of its data phase, when HWDATA is valid.
--   - HREADYOUT is low while the request is executed, so the next (pipelined)
--     address phase is held on the bus until the adapter accepts it.
--   - HSIZE and HADDR[1:0] are converted to byte lanes; the request address is
--     word aligned. Reads always return the whole word.
--   - A request error gives the two-cycle ERROR response; HRDATA is then zero.
--   - Every beat of a burst (NONSEQ or SEQ) is handled as a single transfer.
--     HBURST and HMASTLOCK are ignored.
--   - Every output of the AHB-Lite port is registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_ahb_lite_slave_if is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- AHB-Lite slave port (an AHB-Lite master or decoder connects here)
        AHB_M2S : in  t_ahb_lite_m2s;
        AHB_S2M : out t_ahb_lite_s2m;

        -- Request/response bus
        REQ     : out t_axion_req;
        RSP     : in  t_axion_rsp
    );
end entity axion_ahb_lite_slave_if;

architecture rtl of axion_ahb_lite_slave_if is

    -- ST_IDLE : HREADYOUT is high (idle, or last cycle of a response)
    -- ST_PEND : the captured transfer is on the request bus
    -- ST_BUSY : request is being executed
    -- ST_ERROR: first ERROR cycle is on the bus (HRESP = 1, HREADYOUT = 0)
    type t_state is (ST_IDLE, ST_PEND, ST_BUSY, ST_ERROR);

    signal state   : t_state;
    signal s2m_r   : t_ahb_lite_s2m;

    -- Address phase of the transfer in progress
    signal write_r : std_logic;
    signal addr_r  : std_logic_vector(31 downto 2);
    signal strb_r  : std_logic_vector(3 downto 0);
    signal prot_r  : std_logic_vector(2 downto 0);

    -- An address phase is being accepted in this cycle
    signal sel     : std_logic;

begin

    AHB_S2M <= s2m_r;

    sel <= AHB_M2S.hsel and AHB_M2S.hready and AHB_M2S.htrans(1) when state = ST_IDLE else '0';

    p_req : process(AHB_M2S, state, sel, write_r, addr_r, strb_r, prot_r)
    begin
        if state = ST_IDLE then
            -- Read: straight from the address phase
            REQ.valid <= sel and not AHB_M2S.hwrite;
            REQ.write <= '0';
            REQ.addr  <= AHB_M2S.haddr(31 downto 2) & "00";
            REQ.strb  <= "0000";
            REQ.prot  <= f_hprot_to_prot(AHB_M2S.hprot);
            REQ.wdata <= (others => '0');
        else
            if state = ST_PEND then
                REQ.valid <= '1';
            else
                REQ.valid <= '0';
            end if;
            REQ.write <= write_r;
            REQ.addr  <= addr_r & "00";
            REQ.strb  <= strb_r;
            REQ.prot  <= prot_r;
            if write_r = '1' then
                REQ.wdata <= AHB_M2S.hwdata;
            else
                REQ.wdata <= (others => '0');
            end if;
        end if;
    end process p_req;

    p_main : process(i_clk)
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state   <= ST_IDLE;
                s2m_r   <= C_AHB_LITE_S2M_INIT;
                write_r <= '0';
                addr_r  <= (others => '0');
                strb_r  <= (others => '0');
                prot_r  <= (others => '0');
            else
                case state is
                    when ST_IDLE =>
                        s2m_r.hresp <= C_AHB_HRESP_OKAY;
                        if sel = '1' then
                            write_r         <= AHB_M2S.hwrite;
                            addr_r          <= AHB_M2S.haddr(31 downto 2);
                            prot_r          <= f_hprot_to_prot(AHB_M2S.hprot);
                            s2m_r.hreadyout <= '0';
                            s2m_r.hrdata    <= (others => '0');
                            if AHB_M2S.hwrite = '1' then
                                strb_r <= f_ahb_size_to_strb(AHB_M2S.hsize, AHB_M2S.haddr(1 downto 0));
                            else
                                strb_r <= "0000";
                            end if;
                            -- A read that is taken at once is already on its way
                            if AHB_M2S.hwrite = '0' and RSP.ready = '1' then
                                state <= ST_BUSY;
                            else
                                state <= ST_PEND;
                            end if;
                        end if;

                    when ST_PEND =>
                        if RSP.ready = '1' then
                            state <= ST_BUSY;
                        end if;

                    when ST_BUSY =>
                        if RSP.done = '1' then
                            if RSP.err = '1' then
                                s2m_r.hresp <= C_AHB_HRESP_ERROR;
                                state       <= ST_ERROR;
                            else
                                if write_r = '0' then
                                    s2m_r.hrdata <= RSP.rdata;
                                end if;
                                s2m_r.hreadyout <= '1';
                                state           <= ST_IDLE;
                            end if;
                        end if;

                    when ST_ERROR =>
                        s2m_r.hreadyout <= '1';
                        state           <= ST_IDLE;
                end case;
            end if;
        end if;
    end process p_main;

end architecture rtl;
