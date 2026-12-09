--------------------------------------------------------------------------------
-- Bus Bridge and Mux Testbench (VHDL, self-checking)
--
-- Exercises all six bus bridges and both muxes in one bus system, driven by
-- an AXI4-Lite master and terminated by two AXI4-Lite memory models:
--
--   AXI4-Lite master (this testbench)
--     -> axion_axi_lite_to_ahb_lite
--     -> axion_ahb_lite_mux
--          0x0000_0000 .. 0x0000_FFFF   path A
--               axion_ahb_lite_to_apb -> axion_apb_mux
--                    0x0000_0000 .. 0x0000_7FFF  axion_apb_to_axi_lite -> memory A
--          0x1000_0000 .. 0x1000_FFFF   path B
--               axion_ahb_lite_to_axi_lite -> axion_axi_lite_to_apb
--               -> axion_apb_to_ahb_lite -> axion_ahb_lite_to_axi_lite -> memory B
--                                                                         (3 wait cycles)
--
-- Requirements covered (see requirements.md):
--   BRIDGE-001..004, 007, 009..013, MUX-002, MUX-004, MUX-009, CHAIN-002
--
-- The cocotb suites in this directory test the same modules in far more
-- depth; this testbench is the simulator-only smoke test of `make test`.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axion_bus_bridges_tb is
end entity axion_bus_bridges_tb;

architecture tb of axion_bus_bridges_tb is

    constant C_CLK_PERIOD : time := 10 ns;
    constant C_TIMEOUT    : natural := 2000;   -- clock cycles per transaction

    constant C_BASE_A     : unsigned(31 downto 0) := x"00000000";
    constant C_BASE_B     : unsigned(31 downto 0) := x"10000000";

    signal clk      : std_logic := '0';
    signal rst_n    : std_logic := '0';
    signal sim_done : boolean   := false;

    -- AXI4-Lite master
    signal m_m2s : t_axi_lite_m2s := C_AXI_LITE_M2S_INIT;
    signal m_s2m : t_axi_lite_s2m;

    -- AHB-Lite backbone
    signal ahb_m2s     : t_ahb_lite_m2s;
    signal ahb_s2m     : t_ahb_lite_s2m;
    signal ahb_arr_m2s : t_ahb_lite_m2s_array(0 to 1);
    signal ahb_arr_s2m : t_ahb_lite_s2m_array(0 to 1);

    -- path A
    signal a_apb_m2s     : t_apb_m2s;
    signal a_apb_s2m     : t_apb_s2m;
    signal a_apb_arr_m2s : t_apb_m2s_array(0 to 0);
    signal a_apb_arr_s2m : t_apb_s2m_array(0 to 0);
    signal a_axi_m2s     : t_axi_lite_m2s;
    signal a_axi_s2m     : t_axi_lite_s2m;

    -- path B
    signal b_axi1_m2s : t_axi_lite_m2s;
    signal b_axi1_s2m : t_axi_lite_s2m;
    signal b_apb_m2s  : t_apb_m2s;
    signal b_apb_s2m  : t_apb_s2m;
    signal b_ahb_m2s  : t_ahb_lite_m2s;
    signal b_ahb_s2m  : t_ahb_lite_s2m;
    signal b_axi2_m2s : t_axi_lite_m2s;
    signal b_axi2_s2m : t_axi_lite_s2m;

    -- transfers seen by the memories (to prove that errors do not reach them)
    signal a_writes : natural := 0;
    signal b_writes : natural := 0;

    function f_strb_mask(strb : std_logic_vector(3 downto 0)) return std_logic_vector is
        variable v : std_logic_vector(31 downto 0) := (others => '0');
    begin
        for b in 0 to 3 loop
            if strb(b) = '1' then
                v(8*b + 7 downto 8*b) := x"FF";
            end if;
        end loop;
        return v;
    end function;

    function f_hex(v : std_logic_vector) return string is
    begin
        return to_hstring(v);
    end function;

begin

    clk <= not clk after C_CLK_PERIOD / 2 when not sim_done else '0';

    ---------------------------------------------------------------------------
    -- DUT system
    ---------------------------------------------------------------------------
    u_axi_to_ahb : entity axion_common.axion_axi_lite_to_ahb_lite
        port map (i_clk => clk, i_rst_n => rst_n,
                  UP_M2S => m_m2s, UP_S2M => m_s2m, DN_M2S => ahb_m2s, DN_S2M => ahb_s2m);

    u_ahb_mux : entity axion_common.axion_ahb_lite_mux
        generic map (
            G_BASE_ADDRS  => (0 => x"00000000", 1 => x"10000000"),
            G_ADDR_RANGES => (0 => x"0000FFFF", 1 => x"0000FFFF")
        )
        port map (i_clk => clk, i_rst_n => rst_n,
                  UP_M2S => ahb_m2s, UP_S2M => ahb_s2m,
                  DN_ARR_M2S => ahb_arr_m2s, DN_ARR_S2M => ahb_arr_s2m);

    -- path A
    u_a_ahb_to_apb : entity axion_common.axion_ahb_lite_to_apb
        port map (i_clk => clk, i_rst_n => rst_n,
                  UP_M2S => ahb_arr_m2s(0), UP_S2M => ahb_arr_s2m(0),
                  DN_M2S => a_apb_m2s, DN_S2M => a_apb_s2m);

    u_a_apb_mux : entity axion_common.axion_apb_mux
        generic map (
            G_BASE_ADDRS  => (0 => x"00000000"),
            G_ADDR_RANGES => (0 => x"00007FFF")
        )
        port map (UP_M2S => a_apb_m2s, UP_S2M => a_apb_s2m,
                  DN_ARR_M2S => a_apb_arr_m2s, DN_ARR_S2M => a_apb_arr_s2m);

    u_a_apb_to_axi : entity axion_common.axion_apb_to_axi_lite
        port map (i_clk => clk, i_rst_n => rst_n,
                  UP_M2S => a_apb_arr_m2s(0), UP_S2M => a_apb_arr_s2m(0),
                  DN_M2S => a_axi_m2s, DN_S2M => a_axi_s2m);

    u_mem_a : entity work.axion_tb_axi_lite_mem
        generic map (G_WAIT_CYCLES => 0)
        port map (i_clk => clk, i_rst_n => rst_n, AXI_M2S => a_axi_m2s, AXI_S2M => a_axi_s2m);

    -- path B
    u_b_ahb_to_axi : entity axion_common.axion_ahb_lite_to_axi_lite
        port map (i_clk => clk, i_rst_n => rst_n,
                  UP_M2S => ahb_arr_m2s(1), UP_S2M => ahb_arr_s2m(1),
                  DN_M2S => b_axi1_m2s, DN_S2M => b_axi1_s2m);

    u_b_axi_to_apb : entity axion_common.axion_axi_lite_to_apb
        port map (i_clk => clk, i_rst_n => rst_n,
                  UP_M2S => b_axi1_m2s, UP_S2M => b_axi1_s2m,
                  DN_M2S => b_apb_m2s, DN_S2M => b_apb_s2m);

    u_b_apb_to_ahb : entity axion_common.axion_apb_to_ahb_lite
        port map (i_clk => clk, i_rst_n => rst_n,
                  UP_M2S => b_apb_m2s, UP_S2M => b_apb_s2m,
                  DN_M2S => b_ahb_m2s, DN_S2M => b_ahb_s2m);

    u_b_ahb_to_axi2 : entity axion_common.axion_ahb_lite_to_axi_lite
        port map (i_clk => clk, i_rst_n => rst_n,
                  UP_M2S => b_ahb_m2s, UP_S2M => b_ahb_s2m,
                  DN_M2S => b_axi2_m2s, DN_S2M => b_axi2_s2m);

    u_mem_b : entity work.axion_tb_axi_lite_mem
        generic map (G_WAIT_CYCLES => 3)
        port map (i_clk => clk, i_rst_n => rst_n, AXI_M2S => b_axi2_m2s, AXI_S2M => b_axi2_s2m);

    p_count : process(clk)
    begin
        if rising_edge(clk) then
            if a_axi_m2s.wvalid = '1' and a_axi_s2m.wready = '1' then
                a_writes <= a_writes + 1;
            end if;
            if b_axi2_m2s.wvalid = '1' and b_axi2_s2m.wready = '1' then
                b_writes <= b_writes + 1;
            end if;
        end if;
    end process p_count;

    ---------------------------------------------------------------------------
    -- Stimulus
    ---------------------------------------------------------------------------
    p_main : process
        variable v_pass   : boolean;
        variable v_passed : natural := 0;
        variable v_failed : natural := 0;
        variable v_data   : std_logic_vector(31 downto 0);
        variable v_exp    : std_logic_vector(31 downto 0);
        variable v_err    : boolean;
        variable v_addr   : unsigned(31 downto 0);
        variable v_count  : natural;

        procedure check(cond : boolean; msg : string) is
        begin
            if not cond then
                v_pass := false;
                report "CHECK FAILED: " & msg severity warning;
            end if;
        end procedure;

        procedure report_test(req : string; name : string) is
            variable l : line;
        begin
            if v_pass then
                write(l, string'("[PASS] "));
                v_passed := v_passed + 1;
            else
                write(l, string'("[FAIL] "));
                v_failed := v_failed + 1;
            end if;
            write(l, req & " " & name);
            writeline(output, l);
            v_pass := true;
        end procedure;

        procedure axi_write(addr : unsigned(31 downto 0);
                            data : std_logic_vector(31 downto 0);
                            strb : std_logic_vector(3 downto 0);
                            err  : out boolean) is
            variable v_aw, v_w : boolean := false;
            variable v_n       : natural := 0;
        begin
            m_m2s.awaddr  <= std_logic_vector(addr);
            m_m2s.awvalid <= '1';
            m_m2s.wdata   <= data;
            m_m2s.wstrb   <= strb;
            m_m2s.wvalid  <= '1';
            m_m2s.bready  <= '1';
            loop
                wait until rising_edge(clk);
                if m_m2s.awvalid = '1' and m_s2m.awready = '1' then
                    v_aw := true;
                end if;
                if m_m2s.wvalid = '1' and m_s2m.wready = '1' then
                    v_w := true;
                end if;
                if m_s2m.bvalid = '1' then
                    err := m_s2m.bresp /= C_AXI_RESP_OKAY;
                    exit;
                end if;
                wait for 1 ns;
                if v_aw then
                    m_m2s.awvalid <= '0';
                end if;
                if v_w then
                    m_m2s.wvalid <= '0';
                end if;
                v_n := v_n + 1;
                assert v_n < C_TIMEOUT report "write timeout" severity failure;
            end loop;
            wait for 1 ns;
            m_m2s.awvalid <= '0';
            m_m2s.wvalid  <= '0';
            m_m2s.bready  <= '0';
        end procedure;

        procedure axi_read(addr : unsigned(31 downto 0);
                           data : out std_logic_vector(31 downto 0);
                           err  : out boolean) is
            variable v_n : natural := 0;
        begin
            m_m2s.araddr  <= std_logic_vector(addr);
            m_m2s.arvalid <= '1';
            m_m2s.rready  <= '1';
            loop
                wait until rising_edge(clk);
                if m_s2m.rvalid = '1' then
                    data := m_s2m.rdata;
                    err  := m_s2m.rresp /= C_AXI_RESP_OKAY;
                    exit;
                end if;
                if m_s2m.arready = '1' then
                    wait for 1 ns;
                    m_m2s.arvalid <= '0';
                end if;
                v_n := v_n + 1;
                assert v_n < C_TIMEOUT report "read timeout" severity failure;
            end loop;
            wait for 1 ns;
            m_m2s.arvalid <= '0';
            m_m2s.rready  <= '0';
        end procedure;

        procedure wait_cycles(n : natural) is
        begin
            for i in 1 to n loop
                wait until rising_edge(clk);
            end loop;
            wait for 1 ns;
        end procedure;

    begin
        v_pass := true;

        -----------------------------------------------------------------------
        -- BRIDGE-001: reset
        -----------------------------------------------------------------------
        rst_n <= '0';
        wait_cycles(5);
        check(m_s2m.bvalid = '0' and m_s2m.rvalid = '0', "responses during reset");
        check(a_axi_m2s.awvalid = '0' and a_axi_m2s.arvalid = '0', "path A active during reset");
        check(b_axi2_m2s.awvalid = '0' and b_axi2_m2s.arvalid = '0', "path B active during reset");
        rst_n <= '1';
        wait_cycles(20);
        check(m_s2m.bvalid = '0' and m_s2m.rvalid = '0', "responses after reset");
        check(a_writes = 0 and b_writes = 0, "memory written without a request");
        report_test("BRIDGE-001", "TC_BUS_RESET_IDLE");

        -----------------------------------------------------------------------
        -- BRIDGE-002/003/004: write and read through each path
        -----------------------------------------------------------------------
        for path in 0 to 1 loop
            for i in 0 to 15 loop
                if path = 0 then
                    v_addr := C_BASE_A + 16#100# + 4 * i;
                else
                    v_addr := C_BASE_B + 16#100# + 4 * i;
                end if;
                v_exp  := std_logic_vector(to_unsigned(16#1234# + 257 * i, 16)) &
                          std_logic_vector(to_unsigned(16#ABCD# - 513 * i, 16));
                axi_write(v_addr, v_exp, "1111", v_err);
                check(not v_err, "write error at " & f_hex(std_logic_vector(v_addr)));
                axi_read(v_addr, v_data, v_err);
                check(not v_err and v_data = v_exp,
                      "readback at " & f_hex(std_logic_vector(v_addr)) & ": " & f_hex(v_data));
            end loop;
            -- an unwritten word comes from the memory model, not from a bridge
            if path = 0 then
                v_addr := C_BASE_A + 16#3FC#;
            else
                v_addr := C_BASE_B + 16#3FC#;
            end if;
            axi_read(v_addr, v_data, v_err);
            check(not v_err and v_data = not std_logic_vector(v_addr), "unwritten word " & f_hex(v_data));
            if path = 0 then
                report_test("BRIDGE-002", "TC_BUS_PATH_A_WRITE_READ");
            else
                report_test("CHAIN-002", "TC_BUS_PATH_B_WRITE_READ");
            end if;
        end loop;
        check(a_writes = 16 and b_writes = 16, "each memory must have seen exactly 16 writes");
        report_test("MUX-002", "TC_BUS_ROUTING");

        -----------------------------------------------------------------------
        -- BRIDGE-004: data patterns
        -----------------------------------------------------------------------
        for b in 0 to 31 loop
            v_exp    := (others => '0');
            v_exp(b) := '1';
            axi_write(C_BASE_B + 16#200#, v_exp, "1111", v_err);
            axi_read(C_BASE_B + 16#200#, v_data, v_err);
            check(v_data = v_exp, "walking one bit " & integer'image(b));
            axi_write(C_BASE_A + 16#200#, not v_exp, "1111", v_err);
            axi_read(C_BASE_A + 16#200#, v_data, v_err);
            check(v_data = not v_exp, "walking zero bit " & integer'image(b));
        end loop;
        report_test("BRIDGE-004", "TC_BUS_DATA_PATTERNS");

        -----------------------------------------------------------------------
        -- BRIDGE-007: byte lanes (all 16 WSTRB patterns, both paths)
        -----------------------------------------------------------------------
        for path in 0 to 1 loop
            for s in 0 to 15 loop
                if path = 0 then
                    v_addr := C_BASE_A + 16#300# + 4 * s;
                else
                    v_addr := C_BASE_B + 16#300# + 4 * s;
                end if;
                axi_write(v_addr, x"FFFFFFFF", "1111", v_err);
                axi_write(v_addr, x"00000000", "1111", v_err);
                axi_write(v_addr, x"A1B2C3D4", std_logic_vector(to_unsigned(s, 4)), v_err);
                check(not v_err, "strobe write error");
                axi_read(v_addr, v_data, v_err);
                v_exp := x"A1B2C3D4" and f_strb_mask(std_logic_vector(to_unsigned(s, 4)));
                check(v_data = v_exp, "strb " & integer'image(s) & " path " & integer'image(path) &
                      ": " & f_hex(v_data) & " expected " & f_hex(v_exp));
            end loop;
        end loop;
        report_test("BRIDGE-007", "TC_BUS_BYTE_LANES");

        -----------------------------------------------------------------------
        -- BRIDGE-010/011/012: slave errors
        -----------------------------------------------------------------------
        for path in 0 to 1 loop
            if path = 0 then
                v_addr := C_BASE_A + 16#E00#;
            else
                v_addr := C_BASE_B + 16#E00#;
            end if;
            axi_write(v_addr, x"DEADDEAD", "1111", v_err);
            check(v_err, "write to the error region must fail");
            axi_read(v_addr, v_data, v_err);
            check(v_err and v_data = x"00000000", "read of the error region: " & f_hex(v_data));
            -- and the path still works
            if path = 0 then
                v_addr := C_BASE_A + 16#100#;
            else
                v_addr := C_BASE_B + 16#100#;
            end if;
            axi_read(v_addr, v_data, v_err);
            check(not v_err and v_data = x"1234ABCD", "path broken after an error: " & f_hex(v_data));
        end loop;
        report_test("BRIDGE-010", "TC_BUS_SLAVE_ERROR");

        -----------------------------------------------------------------------
        -- MUX-004/009: unmapped addresses at both mux levels
        -----------------------------------------------------------------------
        v_count := a_writes + b_writes;
        axi_write(x"00008000", x"11111111", "1111", v_err);     -- APB mux: outside 0..0x7FFF
        check(v_err, "APB mux must reject 0x00008000");
        axi_read(x"0000FFFC", v_data, v_err);
        check(v_err and v_data = x"00000000", "APB mux default read");
        axi_write(x"00007FFC", x"22222222", "1111", v_err);     -- last mapped word
        check(not v_err, "last word of the APB range");
        axi_write(x"20000000", x"33333333", "1111", v_err);     -- AHB mux: unmapped
        check(v_err, "AHB mux must reject 0x20000000");
        axi_read(x"0FFFFFFC", v_data, v_err);
        check(v_err and v_data = x"00000000", "AHB mux default read");
        axi_read(x"10010000", v_data, v_err);
        check(v_err, "first address after the path B range");
        check(a_writes + b_writes = v_count + 1, "an unmapped write reached a memory");
        report_test("MUX-009", "TC_BUS_UNMAPPED");

        -----------------------------------------------------------------------
        -- BRIDGE-013: back-to-back traffic alternating between the paths
        -----------------------------------------------------------------------
        for i in 0 to 31 loop
            axi_write(C_BASE_A + 16#400# + 4 * i, std_logic_vector(to_unsigned(16#A000# + i, 32)), "1111", v_err);
            check(not v_err, "burst write A");
            axi_write(C_BASE_B + 16#400# + 4 * i, std_logic_vector(to_unsigned(16#B000# + i, 32)), "1111", v_err);
            check(not v_err, "burst write B");
        end loop;
        for i in 0 to 31 loop
            axi_read(C_BASE_B + 16#400# + 4 * i, v_data, v_err);
            check(v_data = std_logic_vector(to_unsigned(16#B000# + i, 32)), "burst read B " & integer'image(i));
            axi_read(C_BASE_A + 16#400# + 4 * i, v_data, v_err);
            check(v_data = std_logic_vector(to_unsigned(16#A000# + i, 32)), "burst read A " & integer'image(i));
        end loop;
        report_test("BRIDGE-013", "TC_BUS_BACK_TO_BACK");

        -----------------------------------------------------------------------
        -- BRIDGE-016: reset in the middle of a transfer
        -----------------------------------------------------------------------
        m_m2s.awaddr  <= std_logic_vector(C_BASE_B + 16#500#);
        m_m2s.awvalid <= '1';
        m_m2s.wdata   <= x"0BADF00D";
        m_m2s.wstrb   <= "1111";
        m_m2s.wvalid  <= '1';
        wait_cycles(9);
        rst_n <= '0';
        m_m2s <= C_AXI_LITE_M2S_INIT;
        wait_cycles(3);
        check(m_s2m.bvalid = '0' and b_axi2_m2s.awvalid = '0' and b_apb_m2s.psel = '0',
              "bus not idle during reset");
        rst_n <= '1';
        wait_cycles(3);
        axi_write(C_BASE_B + 16#504#, x"600DF00D", "1111", v_err);
        axi_read(C_BASE_B + 16#504#, v_data, v_err);
        check(not v_err and v_data = x"600DF00D", "no recovery after reset: " & f_hex(v_data));
        axi_write(C_BASE_A + 16#504#, x"600DCAFE", "1111", v_err);
        axi_read(C_BASE_A + 16#504#, v_data, v_err);
        check(not v_err and v_data = x"600DCAFE", "path A after reset: " & f_hex(v_data));
        report_test("BRIDGE-016", "TC_BUS_RESET_DURING_TRANSFER");

        -----------------------------------------------------------------------
        report "TESTS PASSED: " & integer'image(v_passed) & "  FAILED: " & integer'image(v_failed);
        sim_done <= true;
        assert v_failed = 0 report "bus bridge testbench FAILED" severity failure;
        wait;
    end process p_main;

end architecture tb;
