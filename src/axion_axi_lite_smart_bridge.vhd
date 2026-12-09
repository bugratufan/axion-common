--------------------------------------------------------------------------------
-- AXI4-Lite Smart Bridge
--
-- Routes a single AXI4-Lite master to exactly one of N AXI4-Lite slaves,
-- selected by the address of each transaction.
--
-- Features:
--   - Address-based routing: only the matching slave sees the transaction
--   - Per-slave base address and range configured via generic arrays
--   - Number of slaves inferred from the length of the generic arrays
--   - Priority encoding: the lowest-index slave wins on overlapping ranges
--   - The address is forwarded unchanged (no base subtraction, no alignment)
--   - SLVERR, without any downstream activity, if no range covers the address
--   - Timeout: SLVERR if the selected slave has not responded after
--     g_SLAVE_TIMEOUT clock cycles
--   - Post-timeout drain: the request stays on the slave port (AXI does not
--     allow withdrawing it) until the late response arrives and is discarded.
--     If the slave stays silent for another g_SLAVE_TIMEOUT cycles it is
--     given up: the request is withdrawn and the next transaction starts one
--     cycle later.
--   - A slave that was given up after it had accepted address or data still
--     owes a response. Until that response has arrived (it is discarded),
--     requests of that direction for this slave are answered with SLVERR at
--     once. A slave that never answers stays out until reset.
--   - AW, W and AR are accepted in any order; simultaneous reads and writes
--     are executed one after the other, alternating
--   - Every output is registered. There is one register stage in each
--     direction: with a slave that answers in the cycle after the request,
--     BVALID/RVALID is on the bus in the 3rd clock cycle after the request
--     handshake.
--   - The response code of the slave (OKAY, SLVERR, DECERR) is passed on;
--     EXOKAY, which AXI4-Lite does not have, becomes OKAY
--
-- Address match condition (inclusive both ends):
--   addr >= G_BASE_ADDRS(i)  AND  addr <= G_BASE_ADDRS(i) + G_ADDR_RANGES(i)
--
-- Example instantiation (3 slaves):
--   G_BASE_ADDRS  => (0 => x"0000_0000", 1 => x"0000_0100", 2 => x"0000_0200")
--   G_ADDR_RANGES => (0 => x"0000_00FF", 1 => x"0000_00FF", 2 => x"0000_00FF")
--
-- Built from axion_axi_lite_slave_if (upstream port) and a routing AXI4-Lite
-- master (this file).
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_axi_lite_smart_bridge is
    generic (
        -- Per-slave base addresses; array length sets the number of slaves
        G_BASE_ADDRS    : t_addr_array;
        -- Per-slave address ranges (inclusive upper bound = base + range)
        G_ADDR_RANGES   : t_addr_array;
        -- Slave timeout in clock cycles (SLVERR returned if slave takes longer)
        g_SLAVE_TIMEOUT : positive := 256
    );
    port (
        i_clk         : in  std_logic;
        i_rst_n       : in  std_logic;

        -- Upstream: connects to AXI4-Lite master
        M_AXI_M2S     : in  t_axi_lite_m2s;
        M_AXI_S2M     : out t_axi_lite_s2m;

        -- Downstream: connects to AXI4-Lite slaves
        S_AXI_ARR_M2S : out t_axi_lite_m2s_array(G_BASE_ADDRS'range);
        S_AXI_ARR_S2M : in  t_axi_lite_s2m_array(G_BASE_ADDRS'range)
    );
end entity axion_axi_lite_smart_bridge;

architecture rtl of axion_axi_lite_smart_bridge is

    -- ST_UNMAPPED   : answering a request no slave is mapped to
    -- ST_WRITE/READ : request is on the port of the selected slave
    -- ST_*_DRAIN    : timed out and already answered upstream; waiting for the
    --                 late response of the slave
    type t_state is (ST_IDLE, ST_UNMAPPED, ST_WRITE, ST_WRITE_DRAIN, ST_READ, ST_READ_DRAIN);

    signal state       : t_state;

    -- Request/response bus between the upstream adapter and the router
    signal req         : t_axion_req;
    signal rsp         : t_axion_rsp;

    signal s_axi_out   : t_axi_lite_m2s_array(G_BASE_ADDRS'range);

    -- Slave selected for the transaction in progress
    signal sel_slave   : integer range G_BASE_ADDRS'low to G_BASE_ADDRS'high;
    signal sel_s2m     : t_axi_lite_s2m;

    -- Cycles the selected slave has been given so far
    signal timeout_cnt : natural range 0 to g_SLAVE_TIMEOUT - 1;
    -- Last cycle the slave is given
    signal expired     : std_logic;

    -- Slaves that were given up after they had accepted (part of) a request.
    -- Such a slave still owes a response: requests of that direction for it
    -- are answered with SLVERR until the response has arrived and has been
    -- discarded.
    signal stale_w     : std_logic_vector(G_BASE_ADDRS'range);
    signal stale_r     : std_logic_vector(G_BASE_ADDRS'range);

    -- The selected slave responds in this cycle
    signal resp_valid  : std_logic;
    signal resp_error  : std_logic;
    signal resp_decerr : std_logic;

begin

    assert G_BASE_ADDRS'length = G_ADDR_RANGES'length
        report "axion_axi_lite_smart_bridge: G_BASE_ADDRS and G_ADDR_RANGES must have equal length"
        severity failure;

    ---------------------------------------------------------------------------
    -- Upstream port
    ---------------------------------------------------------------------------
    u_slave_if : entity work.axion_axi_lite_slave_if
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            AXI_M2S => M_AXI_M2S,
            AXI_S2M => M_AXI_S2M,
            REQ     => req,
            RSP     => rsp
        );

    ---------------------------------------------------------------------------
    -- Response of the selected slave
    ---------------------------------------------------------------------------
    S_AXI_ARR_M2S <= s_axi_out;
    sel_s2m       <= S_AXI_ARR_S2M(sel_slave);

    expired <= '1' when timeout_cnt = g_SLAVE_TIMEOUT - 1 else '0';

    p_resp : process(state, sel_s2m)
    begin
        resp_valid  <= '0';
        resp_error  <= '0';
        resp_decerr <= '0';
        case state is
            when ST_WRITE | ST_WRITE_DRAIN =>
                resp_valid  <= sel_s2m.bvalid;
                resp_error  <= sel_s2m.bresp(1);
                resp_decerr <= sel_s2m.bresp(1) and sel_s2m.bresp(0);
            when ST_READ | ST_READ_DRAIN =>
                resp_valid  <= sel_s2m.rvalid;
                resp_error  <= sel_s2m.rresp(1);
                resp_decerr <= sel_s2m.rresp(1) and sel_s2m.rresp(0);
            when others =>
                null;
        end case;
    end process p_resp;

    p_rsp : process(state, resp_valid, resp_error, resp_decerr, expired, sel_s2m)
    begin
        rsp.ready <= '0';
        rsp.done  <= '0';
        rsp.err    <= '1';
        rsp.decerr <= '0';
        rsp.rdata  <= sel_s2m.rdata;
        case state is
            when ST_IDLE =>
                rsp.ready <= '1';
            when ST_UNMAPPED =>
                rsp.ready <= '1';
                rsp.done  <= '1';
            when ST_WRITE | ST_READ =>
                -- The response, or SLVERR when the time is up. After a timeout
                -- the port is not free yet.
                rsp.ready <= resp_valid;
                rsp.done  <= resp_valid or expired;
                if resp_valid = '1' then
                    rsp.err    <= resp_error;
                    rsp.decerr <= resp_decerr;
                end if;
            when ST_WRITE_DRAIN | ST_READ_DRAIN =>
                -- after giving up, the port is idle for one cycle
                rsp.ready <= resp_valid;
        end case;
    end process p_rsp;

    ---------------------------------------------------------------------------
    -- Routing AXI4-Lite master
    ---------------------------------------------------------------------------
    p_main : process(i_clk)
        variable v_take  : boolean;
        variable v_match : boolean;
        variable v_idx   : integer range G_BASE_ADDRS'low to G_BASE_ADDRS'high;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state       <= ST_IDLE;
                sel_slave   <= G_BASE_ADDRS'low;
                timeout_cnt <= 0;
                stale_w     <= (others => '0');
                stale_r     <= (others => '0');
                for i in G_BASE_ADDRS'range loop
                    s_axi_out(i) <= C_AXI_LITE_M2S_INIT;
                end loop;
            else
                v_take := false;

                -- The response a given-up slave still owed: discard it
                for i in G_BASE_ADDRS'range loop
                    if stale_w(i) = '1' and S_AXI_ARR_S2M(i).bvalid = '1' then
                        stale_w(i)          <= '0';
                        s_axi_out(i).bready <= '0';
                    end if;
                    if stale_r(i) = '1' and S_AXI_ARR_S2M(i).rvalid = '1' then
                        stale_r(i)          <= '0';
                        s_axi_out(i).rready <= '0';
                    end if;
                end loop;

                if expired = '1' then
                    timeout_cnt <= 0;
                else
                    timeout_cnt <= timeout_cnt + 1;
                end if;

                case state is
                    when ST_IDLE | ST_UNMAPPED =>
                        state  <= ST_IDLE;
                        v_take := true;

                    when ST_WRITE | ST_WRITE_DRAIN =>
                        if sel_s2m.awready = '1' then
                            s_axi_out(sel_slave).awvalid <= '0';
                        end if;
                        if sel_s2m.wready = '1' then
                            s_axi_out(sel_slave).wvalid <= '0';
                        end if;
                        if resp_valid = '1' then
                            s_axi_out(sel_slave).awvalid <= '0';
                            s_axi_out(sel_slave).wvalid  <= '0';
                            s_axi_out(sel_slave).bready  <= '0';
                            state  <= ST_IDLE;
                            v_take := true;
                        elsif expired = '1' and state = ST_WRITE_DRAIN then
                            -- The slave is given up: the request is withdrawn.
                            -- If it has accepted address or data it still
                            -- owes a response.
                            if s_axi_out(sel_slave).awvalid = '0' or sel_s2m.awready = '1' or
                               s_axi_out(sel_slave).wvalid = '0' or sel_s2m.wready = '1'
                            then
                                stale_w(sel_slave) <= '1';
                            else
                                s_axi_out(sel_slave).bready <= '0';
                            end if;
                            s_axi_out(sel_slave).awvalid <= '0';
                            s_axi_out(sel_slave).wvalid  <= '0';
                            state <= ST_IDLE;
                        elsif expired = '1' then
                            state <= ST_WRITE_DRAIN;
                        end if;

                    when ST_READ | ST_READ_DRAIN =>
                        if sel_s2m.arready = '1' then
                            s_axi_out(sel_slave).arvalid <= '0';
                        end if;
                        if resp_valid = '1' then
                            s_axi_out(sel_slave).arvalid <= '0';
                            s_axi_out(sel_slave).rready  <= '0';
                            state  <= ST_IDLE;
                            v_take := true;
                        elsif expired = '1' and state = ST_READ_DRAIN then
                            if s_axi_out(sel_slave).arvalid = '0' or sel_s2m.arready = '1' then
                                stale_r(sel_slave) <= '1';
                            else
                                s_axi_out(sel_slave).rready <= '0';
                            end if;
                            s_axi_out(sel_slave).arvalid <= '0';
                            state <= ST_IDLE;
                        elsif expired = '1' then
                            state <= ST_READ_DRAIN;
                        end if;
                end case;

                if v_take and req.valid = '1' then
                    -- Priority-encoded address decode
                    v_match := false;
                    v_idx   := G_BASE_ADDRS'low;
                    for i in G_BASE_ADDRS'range loop
                        if not v_match and
                           f_addr_in_range(req.addr, G_BASE_ADDRS(i), G_ADDR_RANGES(G_ADDR_RANGES'low + i - G_BASE_ADDRS'low))
                        then
                            v_match := true;
                            v_idx   := i;
                        end if;
                    end loop;

                    timeout_cnt <= 0;
                    if not v_match or
                       (req.write = '1' and stale_w(v_idx) = '1') or
                       (req.write = '0' and stale_r(v_idx) = '1')
                    then
                        -- no slave, or a slave that still owes a response
                        state <= ST_UNMAPPED;
                    elsif req.write = '1' then
                        sel_slave                <= v_idx;
                        s_axi_out(v_idx).awaddr  <= req.addr;
                        s_axi_out(v_idx).awprot  <= req.prot;
                        s_axi_out(v_idx).awvalid <= '1';
                        s_axi_out(v_idx).wdata   <= req.wdata;
                        s_axi_out(v_idx).wstrb   <= req.strb;
                        s_axi_out(v_idx).wvalid  <= '1';
                        s_axi_out(v_idx).bready  <= '1';
                        state                    <= ST_WRITE;
                    else
                        sel_slave                <= v_idx;
                        s_axi_out(v_idx).araddr  <= req.addr;
                        s_axi_out(v_idx).arprot  <= req.prot;
                        s_axi_out(v_idx).arvalid <= '1';
                        s_axi_out(v_idx).rready  <= '1';
                        state                    <= ST_READ;
                    end if;
                end if;
            end if;
        end if;
    end process p_main;

end architecture rtl;
