--------------------------------------------------------------------------------
-- AXI4-Lite Slave Adapter
--
-- Terminates an AXI4-Lite master and turns every transaction into a request on
-- the protocol-neutral request/response bus (t_axion_req / t_axion_rsp).
--
-- Behaviour:
--   - AW, W and AR are accepted independently and in any order. Each channel
--     has a one-entry holding register (xREADY is high while it is empty).
--     A request that can be executed at once goes straight from the channel to
--     the request bus and never enters the holding register.
--   - Transactions are issued one at a time. When a write and a read are both
--     pending they alternate, so neither direction can starve the other.
--   - A request is only issued when its response channel will be free, so B
--     and R responses are never overwritten and stay stable until accepted.
--   - A request error becomes SLVERR (DECERR when the request bus says so);
--     read data of a failed read is zero.
--   - Every output of the AXI4-Lite port is registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_axi_lite_slave_if is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- AXI4-Lite slave port (an AXI4-Lite master connects here)
        AXI_M2S : in  t_axi_lite_m2s;
        AXI_S2M : out t_axi_lite_s2m;

        -- Request/response bus
        REQ     : out t_axion_req;
        RSP     : in  t_axion_rsp
    );
end entity axion_axi_lite_slave_if;

architecture rtl of axion_axi_lite_slave_if is

    -- Channel holding registers
    signal aw_full    : std_logic;
    signal aw_addr    : std_logic_vector(31 downto 0);
    signal aw_prot    : std_logic_vector(2 downto 0);
    signal w_full     : std_logic;
    signal w_data     : std_logic_vector(31 downto 0);
    signal w_strb     : std_logic_vector(3 downto 0);
    signal ar_full    : std_logic;
    signal ar_addr    : std_logic_vector(31 downto 0);
    signal ar_prot    : std_logic_vector(2 downto 0);

    -- Response registers
    signal bvalid     : std_logic;
    signal bresp      : std_logic_vector(1 downto 0);
    signal rvalid     : std_logic;
    signal rresp      : std_logic_vector(1 downto 0);
    signal rdata      : std_logic_vector(31 downto 0);

    -- '1' when the last issued request was a write. It tells which response
    -- channel the next done belongs to. When a read and a write wait
    -- together, the direction that did not run last goes first (after reset:
    -- the write).
    signal last_write : std_logic;

    -- Response channel is free after the next clock edge
    signal b_free     : std_logic;
    signal r_free     : std_logic;

    signal sel_write  : std_logic;
    signal sel_read   : std_logic;

begin

    AXI_S2M.awready <= not aw_full;
    AXI_S2M.wready  <= not w_full;
    AXI_S2M.arready <= not ar_full;
    AXI_S2M.bvalid  <= bvalid;
    AXI_S2M.bresp   <= bresp;
    AXI_S2M.rvalid  <= rvalid;
    AXI_S2M.rresp   <= rresp;
    AXI_S2M.rdata   <= rdata;

    b_free <= (not bvalid or AXI_M2S.bready) and not (RSP.done and last_write);
    r_free <= (not rvalid or AXI_M2S.rready) and not (RSP.done and not last_write);

    p_select : process(AXI_M2S, aw_full, w_full, ar_full, b_free, r_free, last_write)
        variable v_write : std_logic;
        variable v_read  : std_logic;
    begin
        v_write := (aw_full or AXI_M2S.awvalid) and (w_full or AXI_M2S.wvalid) and b_free;
        v_read  := (ar_full or AXI_M2S.arvalid) and r_free;
        -- Both possible: the direction that did not run last goes first
        sel_write <= v_write and not (v_read and last_write);
        sel_read  <= v_read and not (v_write and not last_write);
    end process p_select;

    p_req : process(AXI_M2S, sel_write, sel_read, aw_full, aw_addr, aw_prot, w_full, w_data, w_strb,
                    ar_full, ar_addr, ar_prot)
    begin
        REQ.valid <= sel_write or sel_read;
        REQ.write <= sel_write;
        REQ.wdata <= (others => '0');
        REQ.strb  <= (others => '0');
        if sel_write = '1' then
            if aw_full = '1' then
                REQ.addr <= aw_addr;
                REQ.prot <= aw_prot;
            else
                REQ.addr <= AXI_M2S.awaddr;
                REQ.prot <= AXI_M2S.awprot;
            end if;
            if w_full = '1' then
                REQ.wdata <= w_data;
                REQ.strb  <= w_strb;
            else
                REQ.wdata <= AXI_M2S.wdata;
                REQ.strb  <= AXI_M2S.wstrb;
            end if;
        elsif ar_full = '1' then
            REQ.addr <= ar_addr;
            REQ.prot <= ar_prot;
        else
            REQ.addr <= AXI_M2S.araddr;
            REQ.prot <= AXI_M2S.arprot;
        end if;
    end process p_req;

    p_main : process(i_clk)
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                aw_full    <= '0';
                aw_addr    <= (others => '0');
                aw_prot    <= (others => '0');
                w_full     <= '0';
                w_data     <= (others => '0');
                w_strb     <= (others => '0');
                ar_full    <= '0';
                ar_addr    <= (others => '0');
                ar_prot    <= (others => '0');
                bvalid     <= '0';
                bresp      <= C_AXI_RESP_OKAY;
                rvalid     <= '0';
                rresp      <= C_AXI_RESP_OKAY;
                rdata      <= (others => '0');
                last_write <= '0';
            else
                -- Write request: issued now, or kept in the holding registers
                if sel_write = '1' and RSP.ready = '1' then
                    aw_full    <= '0';
                    w_full     <= '0';
                    last_write <= '1';
                else
                    if AXI_M2S.awvalid = '1' and aw_full = '0' then
                        aw_full <= '1';
                        aw_addr <= AXI_M2S.awaddr;
                        aw_prot <= AXI_M2S.awprot;
                    end if;
                    if AXI_M2S.wvalid = '1' and w_full = '0' then
                        w_full <= '1';
                        w_data <= AXI_M2S.wdata;
                        w_strb <= AXI_M2S.wstrb;
                    end if;
                end if;

                -- Read request
                if sel_read = '1' and RSP.ready = '1' then
                    ar_full    <= '0';
                    last_write <= '0';
                elsif AXI_M2S.arvalid = '1' and ar_full = '0' then
                    ar_full <= '1';
                    ar_addr <= AXI_M2S.araddr;
                    ar_prot <= AXI_M2S.arprot;
                end if;

                -- Response handshakes
                if AXI_M2S.bready = '1' then
                    bvalid <= '0';
                end if;
                if AXI_M2S.rready = '1' then
                    rvalid <= '0';
                end if;

                -- Response of the request in flight
                if RSP.done = '1' then
                    if last_write = '1' then
                        bvalid <= '1';
                        if RSP.err = '1' and RSP.decerr = '1' then
                            bresp <= C_AXI_RESP_DECERR;
                        elsif RSP.err = '1' then
                            bresp <= C_AXI_RESP_SLVERR;
                        else
                            bresp <= C_AXI_RESP_OKAY;
                        end if;
                    else
                        rvalid <= '1';
                        if RSP.err = '1' then
                            if RSP.decerr = '1' then
                                rresp <= C_AXI_RESP_DECERR;
                            else
                                rresp <= C_AXI_RESP_SLVERR;
                            end if;
                            rdata <= (others => '0');
                        else
                            rresp <= C_AXI_RESP_OKAY;
                            rdata <= RSP.rdata;
                        end if;
                    end if;
                end if;
            end if;
        end if;
    end process p_main;

end architecture rtl;
