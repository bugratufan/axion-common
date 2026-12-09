--------------------------------------------------------------------------------
-- Self-checking testbench of the examples
--
-- Elaborates every example and exercises custom_apb_slave: through the bus
-- chain AXI4-Lite -> APB of axi_to_apb_peripherals with three custom slaves.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library std;
use std.textio.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity examples_tb is
end entity examples_tb;

architecture sim of examples_tb is

    signal clk     : std_logic := '0';
    signal rst_n   : std_logic := '0';
    signal done    : boolean := false;

    signal axi_m2s : t_axi_lite_m2s := C_AXI_LITE_M2S_INIT;
    signal axi_s2m : t_axi_lite_s2m;
    signal apb_m2s : t_apb_m2s_array(0 to 2);
    signal apb_s2m : t_apb_s2m_array(0 to 2);

    -- the other examples are only elaborated; their inputs stay idle
    signal idle_axi_m2s : t_axi_lite_m2s := C_AXI_LITE_M2S_INIT;
    signal idle_axi_s2m : t_axi_lite_s2m_array(0 to 2) := (others => C_AXI_LITE_S2M_INIT);

begin

    clk <= not clk after 5 ns when not done;

    u_dut : entity work.axi_to_apb_peripherals
        port map (i_clk => clk, i_rst_n => rst_n, S_AXI_M2S => axi_m2s, S_AXI_S2M => axi_s2m,
                  M_APB_M2S => apb_m2s, M_APB_S2M => apb_s2m);

    g_slaves : for i in 0 to 2 generate
        u_slave : entity work.custom_apb_slave
            port map (i_clk => clk, i_rst_n => rst_n, APB_M2S => apb_m2s(i), APB_S2M => apb_s2m(i));
    end generate;

    u_backbone : entity work.ahb_backbone
        port map (i_clk => clk, i_rst_n => rst_n, S_AXI_M2S => idle_axi_m2s, S_AXI_S2M => open,
                  M_AHB_M2S => open, M_AHB_S2M => C_AHB_LITE_S2M_INIT,
                  M_APB_M2S => open, M_APB_S2M => C_APB_S2M_INIT,
                  M_AXI_M2S => open, M_AXI_S2M => C_AXI_LITE_S2M_INIT);

    u_interconnect : entity work.axi_interconnect
        port map (i_clk => clk, i_rst_n => rst_n, S_AXI_M2S => idle_axi_m2s, S_AXI_S2M => open,
                  M_AXI_M2S => open, M_AXI_S2M => idle_axi_s2m);

    u_register_blocks : entity work.axi_register_blocks
        port map (i_clk => clk, i_rst_n => rst_n, S_AXI_M2S => idle_axi_m2s, S_AXI_S2M => open,
                  M_AXI_M2S => open, M_AXI_S2M => idle_axi_s2m);

    p_test : process
        variable v_failed : natural := 0;

        procedure axi_write(addr, data : std_logic_vector(31 downto 0); strb : std_logic_vector(3 downto 0);
                            resp : out std_logic_vector(1 downto 0)) is
            variable v_aw, v_w : boolean := false;
        begin
            axi_m2s.awaddr <= addr; axi_m2s.awvalid <= '1';
            axi_m2s.wdata <= data; axi_m2s.wstrb <= strb; axi_m2s.wvalid <= '1';
            axi_m2s.bready <= '1';
            while not (v_aw and v_w) loop
                wait until rising_edge(clk);
                if axi_s2m.awready = '1' and not v_aw then
                    v_aw := true;
                    axi_m2s.awvalid <= '0';
                end if;
                if axi_s2m.wready = '1' and not v_w then
                    v_w := true;
                    axi_m2s.wvalid <= '0';
                end if;
            end loop;
            wait until rising_edge(clk) and axi_s2m.bvalid = '1';
            resp := axi_s2m.bresp;
            axi_m2s.bready <= '0';
        end procedure;

        procedure axi_read(addr : std_logic_vector(31 downto 0); data : out std_logic_vector(31 downto 0);
                           resp : out std_logic_vector(1 downto 0)) is
        begin
            axi_m2s.araddr <= addr; axi_m2s.arvalid <= '1'; axi_m2s.rready <= '1';
            wait until rising_edge(clk) and axi_s2m.arready = '1';
            axi_m2s.arvalid <= '0';
            wait until rising_edge(clk) and axi_s2m.rvalid = '1';
            data := axi_s2m.rdata;
            resp := axi_s2m.rresp;
            axi_m2s.rready <= '0';
        end procedure;

        procedure print(text : string) is
            variable l : line;
        begin
            write(l, text);
            writeline(output, l);
        end procedure;

        procedure check(ok : boolean; text : string) is
        begin
            if ok then
                print("[PASS] " & text);
            else
                print("[FAIL] " & text);
                v_failed := v_failed + 1;
            end if;
        end procedure;

        variable v_data : std_logic_vector(31 downto 0);
        variable v_resp : std_logic_vector(1 downto 0);
    begin
        wait for 42 ns;
        wait until rising_edge(clk);
        rst_n <= '1';
        wait until rising_edge(clk);

        -- one register in each peripheral
        axi_write(x"40000004", x"11111111", "1111", v_resp);
        check(v_resp = C_AXI_RESP_OKAY, "write to the timer");
        axi_write(x"40001008", x"22222222", "1111", v_resp);
        check(v_resp = C_AXI_RESP_OKAY, "write to the uart");
        axi_write(x"4000200C", x"33333333", "1111", v_resp);
        check(v_resp = C_AXI_RESP_OKAY, "write to the gpio");
        axi_read(x"40000004", v_data, v_resp);
        check(v_resp = C_AXI_RESP_OKAY and v_data = x"11111111", "read back from the timer");
        axi_read(x"40001008", v_data, v_resp);
        check(v_resp = C_AXI_RESP_OKAY and v_data = x"22222222", "read back from the uart");
        axi_read(x"4000200C", v_data, v_resp);
        check(v_resp = C_AXI_RESP_OKAY and v_data = x"33333333", "read back from the gpio");

        -- byte strobes
        axi_write(x"40000004", x"AABBCCDD", "0101", v_resp);
        axi_read(x"40000004", v_data, v_resp);
        check(v_data = x"11BB11DD", "write with WSTRB = 0101");

        -- an address the slave does not have, and one the mux does not map
        axi_read(x"40000010", v_data, v_resp);
        check(v_resp = C_AXI_RESP_SLVERR, "register that does not exist: SLVERR");
        axi_write(x"40003000", x"00000000", "1111", v_resp);
        check(v_resp = C_AXI_RESP_SLVERR, "unmapped address: SLVERR");
        axi_read(x"40002100", v_data, v_resp);
        check(v_resp = C_AXI_RESP_SLVERR, "first address after the gpio range: SLVERR");

        if v_failed = 0 then
            print("RESULT: ALL TESTS PASSED");
        else
            print("RESULT: " & integer'image(v_failed) & " TESTS FAILED");
            report "examples_tb failed" severity failure;
        end if;
        done <= true;
        wait;
    end process p_test;

end architecture sim;
