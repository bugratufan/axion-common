--------------------------------------------------------------------------------
-- APB Mux (address decoder and slave multiplexer)
--
-- Connects one APB master to N APB slaves, selected by address.
--
-- Features:
--   - Per-slave base address and range configured via generic arrays; the
--     number of slaves is the length of the arrays
--   - Purely combinational: no added latency, PSEL of exactly one slave is
--     raised for a mapped address
--   - A transfer to an unmapped address is completed locally with PREADY and
--     PSLVERR (no slave is selected, PRDATA is zero)
--   - Lowest-index slave wins on overlapping address ranges
--   - G_SUBTRACT_BASE = true presents each slave with addresses relative to
--     its base address
--
-- Address match condition (inclusive both ends):
--   addr >= G_BASE_ADDRS(i)  AND  addr <= G_BASE_ADDRS(i) + G_ADDR_RANGES(i)
--
-- Example instantiation (2 slaves):
--   G_BASE_ADDRS  => (0 => x"0000_0000", 1 => x"0000_1000")
--   G_ADDR_RANGES => (0 => x"0000_0FFF", 1 => x"0000_0FFF")
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_apb_mux is
    generic (
        -- Per-slave base addresses; array length sets the number of slaves
        G_BASE_ADDRS    : t_addr_array;
        -- Per-slave address ranges (inclusive upper bound = base + range)
        G_ADDR_RANGES   : t_addr_array;
        -- true: PADDR seen by a slave is relative to its base address
        G_SUBTRACT_BASE : boolean := false
    );
    port (
        -- Upstream: connects to the APB master
        UP_M2S     : in  t_apb_m2s;
        UP_S2M     : out t_apb_s2m;

        -- Downstream: connects to the APB slaves
        DN_ARR_M2S : out t_apb_m2s_array(G_BASE_ADDRS'range);
        DN_ARR_S2M : in  t_apb_s2m_array(G_BASE_ADDRS'range)
    );
end entity axion_apb_mux;

architecture rtl of axion_apb_mux is
begin

    assert G_BASE_ADDRS'length = G_ADDR_RANGES'length
        report "axion_apb_mux: G_BASE_ADDRS and G_ADDR_RANGES must have the same length"
        severity failure;

    p_mux : process(UP_M2S, DN_ARR_S2M)
        variable v_hit : boolean;
        variable v_m2s : t_apb_m2s;
    begin
        -- No transfer: ready, no error. Unmapped address: complete the access
        -- phase with an error.
        UP_S2M.prdata  <= (others => '0');
        UP_S2M.pready  <= '1';
        UP_S2M.pslverr <= UP_M2S.psel and UP_M2S.penable;

        v_hit := false;
        for i in G_BASE_ADDRS'range loop
            v_m2s         := UP_M2S;
            v_m2s.psel    := '0';
            v_m2s.penable := '0';
            if not v_hit and
               f_addr_in_range(UP_M2S.paddr, G_BASE_ADDRS(i),
                               G_ADDR_RANGES(G_ADDR_RANGES'low + (i - G_BASE_ADDRS'low)))
            then
                v_hit         := true;
                v_m2s.psel    := UP_M2S.psel;
                -- never pass PENABLE on without PSEL
                v_m2s.penable := UP_M2S.penable and UP_M2S.psel;
                -- the response of a slave only counts while it is selected
                if UP_M2S.psel = '1' then
                    UP_S2M <= DN_ARR_S2M(i);
                end if;
            end if;
            if G_SUBTRACT_BASE then
                v_m2s.paddr := std_logic_vector(unsigned(UP_M2S.paddr) - unsigned(G_BASE_ADDRS(i)));
            end if;
            DN_ARR_M2S(i) <= v_m2s;
        end loop;
    end process p_mux;

end architecture rtl;
