--------------------------------------------------------------------------------
-- AXI4-Lite Address Router
--
-- Lets AXI4-Lite transactions pass only if their address is inside the window
-- [G_BASE_ADDR, G_BASE_ADDR + G_ADDR_RANGE] (both ends inclusive) and subtracts
-- G_BASE_ADDR from the address, so that the downstream slave sees addresses
-- starting at 0. A transaction outside the window is answered with SLVERR by
-- the router itself; the downstream slave never sees it.
--
-- Example: G_BASE_ADDR = 0x0000_0100, G_ADDR_RANGE = 0x0000_00FF
--   -> upstream 0x100..0x1FF  maps to  downstream 0x000..0x0FF
--
-- Operation:
--   - One transaction at a time. The router looks at the address of the next
--     request, then connects the channels of that transaction through until
--     its response handshake (B or R).
--   - Only the channels of the transaction in progress are connected, and
--     each request channel only until its handshake. A request the master
--     presents early (a read during a write, or the next write) waits
--     upstream until it has been checked itself.
--   - A read and a write that wait together take turns.
--   - The pass-through is combinational: no register stage is added to any
--     channel. Checking the address costs one clock cycle per transaction.
--   - A transaction outside the window: SLVERR, read data zero. The response
--     is held until the master takes it.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_axi_lite_router is
    generic (
        -- Inclusive lower bound of the mapped upstream address range
        G_BASE_ADDR  : std_logic_vector(C_AXI_ADDR_WIDTH-1 downto 0) := (others => '0');
        -- Range size: inclusive upper bound is G_BASE_ADDR + G_ADDR_RANGE
        G_ADDR_RANGE : std_logic_vector(C_AXI_ADDR_WIDTH-1 downto 0) := (others => '1')
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Upstream port — master connects here
        UP_M2S  : in  t_axi_lite_m2s;
        UP_S2M  : out t_axi_lite_s2m;

        -- Downstream port — slave connects here (sees addresses offset to 0)
        DN_M2S  : out t_axi_lite_m2s;
        DN_S2M  : in  t_axi_lite_s2m
    );
end entity axion_axi_lite_router;

architecture rtl of axion_axi_lite_router is

    type t_state is (
        ST_IDLE,
        ST_WRITE_PASS,      -- write inside the window: write channels connected through
        ST_WRITE_ERR_DATA,  -- write outside the window: AW taken, waiting for W
        ST_WRITE_ERR_RESP,  -- write outside the window: SLVERR on the B channel
        ST_READ_PASS,       -- read inside the window: read channels connected through
        ST_READ_ERR_RESP    -- read outside the window: SLVERR on the R channel
    );

    signal state       : t_state;

    -- Handshakes of the transaction that is passed through. Each request
    -- channel is connected until its handshake, so that the next request of
    -- the master waits upstream until it has been checked itself.
    signal aw_done     : std_logic;
    signal w_done      : std_logic;
    signal ar_done     : std_logic;

    -- The last transaction was a write: a waiting read goes first
    signal last_write  : std_logic;

    -- Local responses to a request outside the window
    signal err_awready : std_logic;
    signal err_wready  : std_logic;
    signal err_arready : std_logic;
    signal err_bvalid  : std_logic;
    signal err_rvalid  : std_logic;

begin

    ---------------------------------------------------------------------------
    -- State machine
    ---------------------------------------------------------------------------
    p_fsm : process(i_clk)
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state       <= ST_IDLE;
                aw_done     <= '0';
                w_done      <= '0';
                ar_done     <= '0';
                last_write  <= '0';
                err_awready <= '0';
                err_wready  <= '0';
                err_arready <= '0';
                err_bvalid  <= '0';
                err_rvalid  <= '0';
            else
                -- single-cycle ready pulses
                err_awready <= '0';
                err_wready  <= '0';
                err_arready <= '0';

                case state is
                    -- Check the address of the next request. A read and a
                    -- write that wait together take turns.
                    when ST_IDLE =>
                        aw_done <= '0';
                        w_done  <= '0';
                        ar_done <= '0';
                        if UP_M2S.awvalid = '1' and not (UP_M2S.arvalid = '1' and last_write = '1') then
                            last_write <= '1';
                            if f_addr_in_range(UP_M2S.awaddr, G_BASE_ADDR, G_ADDR_RANGE) then
                                state <= ST_WRITE_PASS;
                            else
                                -- take AW, and W if it is already there
                                err_awready <= '1';
                                if UP_M2S.wvalid = '1' then
                                    err_wready <= '1';
                                    state      <= ST_WRITE_ERR_RESP;
                                else
                                    state      <= ST_WRITE_ERR_DATA;
                                end if;
                            end if;
                        elsif UP_M2S.arvalid = '1' then
                            last_write <= '0';
                            if f_addr_in_range(UP_M2S.araddr, G_BASE_ADDR, G_ADDR_RANGE) then
                                state <= ST_READ_PASS;
                            else
                                err_arready <= '1';
                                state       <= ST_READ_ERR_RESP;
                            end if;
                        end if;

                    -- Until the B handshake
                    when ST_WRITE_PASS =>
                        if UP_M2S.awvalid = '1' and DN_S2M.awready = '1' then
                            aw_done <= '1';
                        end if;
                        if UP_M2S.wvalid = '1' and DN_S2M.wready = '1' then
                            w_done <= '1';
                        end if;
                        if DN_S2M.bvalid = '1' and UP_M2S.bready = '1' then
                            state <= ST_IDLE;
                        end if;

                    when ST_WRITE_ERR_DATA =>
                        if UP_M2S.wvalid = '1' then
                            err_wready <= '1';
                            state      <= ST_WRITE_ERR_RESP;
                        end if;

                    -- BVALID is held until the master takes it
                    when ST_WRITE_ERR_RESP =>
                        if err_bvalid = '1' and UP_M2S.bready = '1' then
                            err_bvalid <= '0';
                            state      <= ST_IDLE;
                        else
                            err_bvalid <= '1';
                        end if;

                    -- Until the R handshake
                    when ST_READ_PASS =>
                        if UP_M2S.arvalid = '1' and DN_S2M.arready = '1' then
                            ar_done <= '1';
                        end if;
                        if DN_S2M.rvalid = '1' and UP_M2S.rready = '1' then
                            state <= ST_IDLE;
                        end if;

                    -- RVALID is held until the master takes it
                    when ST_READ_ERR_RESP =>
                        if err_rvalid = '1' and UP_M2S.rready = '1' then
                            err_rvalid <= '0';
                            state      <= ST_IDLE;
                        else
                            err_rvalid <= '1';
                        end if;
                end case;
            end if;
        end if;
    end process p_fsm;

    ---------------------------------------------------------------------------
    -- Output multiplexer (combinational)
    -- Pass states: the channels of the transaction in progress are connected
    -- through,
    -- with G_BASE_ADDR subtracted from the address, each request channel until its handshake. The other
    -- direction stays blocked on both sides.
    -- Other states: the downstream port is idle and the local responses are
    -- driven upstream.
    ---------------------------------------------------------------------------
    p_out : process(state, UP_M2S, DN_S2M, aw_done, w_done, ar_done,
                    err_awready, err_wready, err_arready, err_bvalid, err_rvalid)
        variable v_m2s : t_axi_lite_m2s;
        variable v_s2m : t_axi_lite_s2m;
    begin
        v_m2s       := C_AXI_LITE_M2S_INIT;
        v_s2m       := C_AXI_LITE_S2M_INIT;
        v_s2m.bresp := C_AXI_RESP_SLVERR;
        v_s2m.rresp := C_AXI_RESP_SLVERR;
        case state is
            when ST_WRITE_PASS =>
                v_m2s.awaddr  := std_logic_vector(unsigned(UP_M2S.awaddr) - unsigned(G_BASE_ADDR));
                v_m2s.awprot  := UP_M2S.awprot;
                v_m2s.awvalid := UP_M2S.awvalid and not aw_done;
                v_m2s.wdata   := UP_M2S.wdata;
                v_m2s.wstrb   := UP_M2S.wstrb;
                v_m2s.wvalid  := UP_M2S.wvalid and not w_done;
                v_m2s.bready  := UP_M2S.bready;
                v_s2m.awready := DN_S2M.awready and not aw_done;
                v_s2m.wready  := DN_S2M.wready and not w_done;
                v_s2m.bvalid  := DN_S2M.bvalid;
                v_s2m.bresp   := DN_S2M.bresp;
            when ST_READ_PASS =>
                v_m2s.araddr  := std_logic_vector(unsigned(UP_M2S.araddr) - unsigned(G_BASE_ADDR));
                v_m2s.arprot  := UP_M2S.arprot;
                v_m2s.arvalid := UP_M2S.arvalid and not ar_done;
                v_m2s.rready  := UP_M2S.rready;
                v_s2m.arready := DN_S2M.arready and not ar_done;
                v_s2m.rvalid  := DN_S2M.rvalid;
                v_s2m.rresp   := DN_S2M.rresp;
                v_s2m.rdata   := DN_S2M.rdata;
            when others =>
                v_s2m.awready := err_awready;
                v_s2m.wready  := err_wready;
                v_s2m.arready := err_arready;
                v_s2m.bvalid  := err_bvalid;
                v_s2m.rvalid  := err_rvalid;
        end case;
        DN_M2S <= v_m2s;
        UP_S2M <= v_s2m;
    end process p_out;

end architecture rtl;
