--------------------------------------------------------------------------------
-- AXI4-Lite Master Adapter
--
-- Executes requests from the protocol-neutral request/response bus
-- (t_axion_req / t_axion_rsp) as AXI4-Lite transactions.
--
-- Behaviour:
--   - Write: AWVALID, WVALID and BREADY are raised together. AWVALID and
--     WVALID are each dropped on their own handshake, so the slave may accept
--     them in any order; BREADY stays high until BVALID.
--   - Read: ARVALID and RREADY are raised together; ARVALID is dropped on its
--     handshake, RREADY stays high until RVALID.
--   - Addresses are word aligned; the byte lanes travel in WSTRB.
--   - SLVERR and DECERR responses complete the request with err = '1'.
--   - The next request is taken in the cycle of the response, so consecutive
--     transactions follow each other without an idle cycle.
--   - All outputs of the AXI4-Lite port are registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_axi_lite_master_if is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Request/response bus
        REQ     : in  t_axion_req;
        RSP     : out t_axion_rsp;

        -- AXI4-Lite master port (an AXI4-Lite slave connects here)
        AXI_M2S : out t_axi_lite_m2s;
        AXI_S2M : in  t_axi_lite_s2m
    );
end entity axion_axi_lite_master_if;

architecture rtl of axion_axi_lite_master_if is

    type t_state is (ST_IDLE, ST_WRITE, ST_READ);

    signal state : t_state;
    signal m2s_r : t_axi_lite_m2s;
    signal done  : std_logic;

begin

    AXI_M2S <= m2s_r;

    done <= '1' when (state = ST_WRITE and AXI_S2M.bvalid = '1') or
                     (state = ST_READ and AXI_S2M.rvalid = '1') else '0';

    RSP.ready <= '1' when state = ST_IDLE else done;
    RSP.done  <= done;
    RSP.err   <= '1' when (state = ST_WRITE and f_axi_resp_is_error(AXI_S2M.bresp)) or
                          (state = ST_READ and f_axi_resp_is_error(AXI_S2M.rresp)) else '0';
    RSP.decerr <= '0';
    RSP.rdata <= AXI_S2M.rdata;

    p_main : process(i_clk)
        variable v_take : boolean;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state <= ST_IDLE;
                m2s_r <= C_AXI_LITE_M2S_INIT;
            else
                v_take := false;

                case state is
                    when ST_IDLE =>
                        v_take := true;

                    when ST_WRITE =>
                        if AXI_S2M.awready = '1' then
                            m2s_r.awvalid <= '0';
                        end if;
                        if AXI_S2M.wready = '1' then
                            m2s_r.wvalid <= '0';
                        end if;
                        if AXI_S2M.bvalid = '1' then
                            m2s_r.awvalid <= '0';
                            m2s_r.wvalid  <= '0';
                            m2s_r.bready  <= '0';
                            state         <= ST_IDLE;
                            v_take        := true;
                        end if;

                    when ST_READ =>
                        if AXI_S2M.arready = '1' then
                            m2s_r.arvalid <= '0';
                        end if;
                        if AXI_S2M.rvalid = '1' then
                            m2s_r.arvalid <= '0';
                            m2s_r.rready  <= '0';
                            state         <= ST_IDLE;
                            v_take        := true;
                        end if;
                end case;

                if v_take and REQ.valid = '1' then
                    if REQ.write = '1' then
                        m2s_r.awaddr  <= REQ.addr(31 downto 2) & "00";
                        m2s_r.awprot  <= REQ.prot;
                        m2s_r.awvalid <= '1';
                        m2s_r.wdata   <= REQ.wdata;
                        m2s_r.wstrb   <= REQ.strb;
                        m2s_r.wvalid  <= '1';
                        m2s_r.bready  <= '1';
                        state         <= ST_WRITE;
                    else
                        m2s_r.araddr  <= REQ.addr(31 downto 2) & "00";
                        m2s_r.arprot  <= REQ.prot;
                        m2s_r.arvalid <= '1';
                        m2s_r.rready  <= '1';
                        state         <= ST_READ;
                    end if;
                end if;
            end if;
        end if;
    end process p_main;

end architecture rtl;
