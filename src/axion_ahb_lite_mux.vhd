--------------------------------------------------------------------------------
-- AHB-Lite Mux (address decoder, slave multiplexer and default slave)
--
-- Connects one AHB-Lite master to N AHB-Lite slaves, selected by address.
--
-- Features:
--   - Per-slave base address and range configured via generic arrays; the
--     number of slaves is the length of the arrays
--   - Address-phase decode is combinational (HSEL per slave); the data-phase
--     multiplexer follows the registered selection, as the pipelined protocol
--     requires
--   - Built-in default slave: a NONSEQ/SEQ transfer to an unmapped address
--     gets the two-cycle ERROR response
--   - IDLE/BUSY transfers are answered by the mux itself (zero wait-state
--     OKAY), whatever the address: a slave drives the upstream response
--     only while it owns the data phase of a real transfer
--   - Every slave receives the bus-wide HREADY in DN_ARR_M2S(i).hready
--   - Lowest-index slave wins on overlapping address ranges
--   - G_SUBTRACT_BASE = true presents each slave with addresses relative to
--     its base address
--
-- The upstream port is a slave-style port: transfers are only decoded while
-- UP_M2S.hsel is high, and UP_M2S.hready is taken as the bus-wide HREADY. When
-- the mux is the only thing connected to the master (for example the
-- downstream port of an axion_*_to_ahb_lite bridge) hsel is '1' and hready is
-- UP_S2M.hreadyout looped back by the master.
--
-- Address match condition (inclusive both ends):
--   addr >= G_BASE_ADDRS(i)  AND  addr <= G_BASE_ADDRS(i) + G_ADDR_RANGES(i)
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_ahb_lite_mux is
    generic (
        -- Per-slave base addresses; array length sets the number of slaves
        G_BASE_ADDRS    : t_addr_array;
        -- Per-slave address ranges (inclusive upper bound = base + range)
        G_ADDR_RANGES   : t_addr_array;
        -- true: HADDR seen by a slave is relative to its base address
        G_SUBTRACT_BASE : boolean := false
    );
    port (
        i_clk      : in  std_logic;
        i_rst_n    : in  std_logic;

        -- Upstream: connects to the AHB-Lite master
        UP_M2S     : in  t_ahb_lite_m2s;
        UP_S2M     : out t_ahb_lite_s2m;

        -- Downstream: connects to the AHB-Lite slaves
        DN_ARR_M2S : out t_ahb_lite_m2s_array(G_BASE_ADDRS'range);
        DN_ARR_S2M : in  t_ahb_lite_s2m_array(G_BASE_ADDRS'range)
    );
end entity axion_ahb_lite_mux;

architecture rtl of axion_ahb_lite_mux is

    constant C_NUM : natural := G_BASE_ADDRS'length;

    -- Address-phase decode (one-hot, or all zero for an unmapped address)
    signal sel_addr  : std_logic_vector(C_NUM-1 downto 0);
    -- Slave that owns the current data phase
    signal sel_data  : std_logic_vector(C_NUM-1 downto 0);

    -- Default slave
    type t_dflt_state is (ST_OKAY, ST_ERROR_1, ST_ERROR_2);
    signal dflt_state : t_dflt_state;

begin

    assert G_BASE_ADDRS'length = G_ADDR_RANGES'length
        report "axion_ahb_lite_mux: G_BASE_ADDRS and G_ADDR_RANGES must have the same length"
        severity failure;

    ---------------------------------------------------------------------------
    -- Address-phase decoder
    ---------------------------------------------------------------------------
    p_decode : process(UP_M2S)
        variable v_hit : boolean;
    begin
        v_hit    := false;
        sel_addr <= (others => '0');
        for n in 0 to C_NUM-1 loop
            if not v_hit and
               f_addr_in_range(UP_M2S.haddr, G_BASE_ADDRS(G_BASE_ADDRS'low + n),
                               G_ADDR_RANGES(G_ADDR_RANGES'low + n))
            then
                v_hit       := true;
                sel_addr(n) <= '1';
            end if;
        end loop;
    end process p_decode;

    ---------------------------------------------------------------------------
    -- Data-phase selection and default slave
    ---------------------------------------------------------------------------
    p_sel : process(i_clk)
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                sel_data   <= (others => '0');
                dflt_state <= ST_OKAY;
            else
                case dflt_state is
                    when ST_ERROR_1 => dflt_state <= ST_ERROR_2;
                    when others     => dflt_state <= ST_OKAY;
                end case;

                -- A new address phase is taken whenever the bus is ready. Only a
                -- real transfer (NONSEQ/SEQ) hands the data phase to a slave;
                -- IDLE and BUSY are answered here with a zero wait-state OKAY,
                -- so a slave can only hold the bus while it owns a transfer.
                if UP_M2S.hready = '1' then
                    if UP_M2S.hsel = '1' and UP_M2S.htrans(1) = '1' then
                        sel_data <= sel_addr;
                        if unsigned(sel_addr) = 0 then
                            dflt_state <= ST_ERROR_1;
                        end if;
                    else
                        sel_data <= (others => '0');
                    end if;
                end if;
            end if;
        end if;
    end process p_sel;

    ---------------------------------------------------------------------------
    -- Downstream requests
    ---------------------------------------------------------------------------
    p_dn : process(UP_M2S, sel_addr)
        variable v_m2s : t_ahb_lite_m2s;
    begin
        for n in 0 to C_NUM-1 loop
            v_m2s      := UP_M2S;
            v_m2s.hsel := UP_M2S.hsel and sel_addr(n);
            if G_SUBTRACT_BASE then
                v_m2s.haddr := std_logic_vector(unsigned(UP_M2S.haddr) -
                                                unsigned(G_BASE_ADDRS(G_BASE_ADDRS'low + n)));
            end if;
            DN_ARR_M2S(G_BASE_ADDRS'low + n) <= v_m2s;
        end loop;
    end process p_dn;

    ---------------------------------------------------------------------------
    -- Upstream response multiplexer
    ---------------------------------------------------------------------------
    p_up : process(DN_ARR_S2M, sel_data, dflt_state)
    begin
        -- Default slave / no data phase
        UP_S2M.hrdata <= (others => '0');
        case dflt_state is
            when ST_ERROR_1 =>
                UP_S2M.hreadyout <= '0';
                UP_S2M.hresp     <= C_AHB_HRESP_ERROR;
            when ST_ERROR_2 =>
                UP_S2M.hreadyout <= '1';
                UP_S2M.hresp     <= C_AHB_HRESP_ERROR;
            when others =>
                UP_S2M.hreadyout <= '1';
                UP_S2M.hresp     <= C_AHB_HRESP_OKAY;
        end case;

        for n in 0 to C_NUM-1 loop
            if sel_data(n) = '1' then
                UP_S2M <= DN_ARR_S2M(G_BASE_ADDRS'low + n);
            end if;
        end loop;
    end process p_up;

end architecture rtl;
