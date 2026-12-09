--------------------------------------------------------------------------------
-- AXI4-Lite memory model (testbench only)
--
-- Small word memory with byte strobes used as the slave at the end of the
-- VHDL bus testbench.
--   - G_WAIT_CYCLES clock cycles pass before a request is accepted and again
--     before its response is given.
--   - Addresses with bits [11:8] = 0xE are answered with SLVERR and are not
--     written.
--   - Unwritten words read as the bitwise inverse of their address.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library axion_common;
use axion_common.axion_common_pkg.all;

entity axion_tb_axi_lite_mem is
    generic (
        G_WAIT_CYCLES : natural := 0;
        -- memory size: 2**G_WORD_BITS words, indexed by address bits [G_WORD_BITS+1:2]
        G_WORD_BITS   : positive := 8
    );
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;
        AXI_M2S : in  t_axi_lite_m2s;
        AXI_S2M : out t_axi_lite_s2m
    );
end entity axion_tb_axi_lite_mem;

architecture sim of axion_tb_axi_lite_mem is

    type t_mem is array (0 to 2**G_WORD_BITS - 1) of std_logic_vector(31 downto 0);
    type t_state is (ST_IDLE, ST_WRITE_ACCEPT, ST_WRITE_RESP, ST_READ_ACCEPT, ST_READ_RESP);

    signal mem     : t_mem;
    signal written : std_logic_vector(0 to 2**G_WORD_BITS - 1);
    signal state   : t_state;
    signal count   : natural;
    signal s2m     : t_axi_lite_s2m;

    function f_index(addr : std_logic_vector(31 downto 0)) return natural is
    begin
        return to_integer(unsigned(addr(G_WORD_BITS + 1 downto 2)));
    end function;

    function f_is_error(addr : std_logic_vector(31 downto 0)) return boolean is
    begin
        return addr(11 downto 8) = x"E";
    end function;

begin

    AXI_S2M <= s2m;

    p_main : process(i_clk)
        variable v_idx : natural;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state   <= ST_IDLE;
                count   <= 0;
                written <= (others => '0');
                s2m     <= C_AXI_LITE_S2M_INIT;
            else
                s2m.awready <= '0';
                s2m.wready  <= '0';
                s2m.arready <= '0';

                case state is
                    when ST_IDLE =>
                        if AXI_M2S.awvalid = '1' and AXI_M2S.wvalid = '1' then
                            if count = G_WAIT_CYCLES then
                                count       <= 0;
                                s2m.awready <= '1';
                                s2m.wready  <= '1';
                                state       <= ST_WRITE_ACCEPT;
                            else
                                count <= count + 1;
                            end if;
                        elsif AXI_M2S.arvalid = '1' then
                            if count = G_WAIT_CYCLES then
                                count       <= 0;
                                s2m.arready <= '1';
                                state       <= ST_READ_ACCEPT;
                            else
                                count <= count + 1;
                            end if;
                        end if;

                    -- the handshake happens in this cycle
                    when ST_WRITE_ACCEPT =>
                        v_idx := f_index(AXI_M2S.awaddr);
                        if f_is_error(AXI_M2S.awaddr) then
                            s2m.bresp <= C_AXI_RESP_SLVERR;
                        else
                            s2m.bresp <= C_AXI_RESP_OKAY;
                            if written(v_idx) = '0' then
                                mem(v_idx) <= not (AXI_M2S.awaddr(31 downto 2) & "00");
                            end if;
                            for b in 0 to 3 loop
                                if AXI_M2S.wstrb(b) = '1' then
                                    mem(v_idx)(8*b + 7 downto 8*b) <= AXI_M2S.wdata(8*b + 7 downto 8*b);
                                end if;
                            end loop;
                            written(v_idx) <= '1';
                        end if;
                        state <= ST_WRITE_RESP;

                    when ST_WRITE_RESP =>
                        if s2m.bvalid = '1' then
                            if AXI_M2S.bready = '1' then
                                s2m.bvalid <= '0';
                                state      <= ST_IDLE;
                            end if;
                        elsif count = G_WAIT_CYCLES then
                            count      <= 0;
                            s2m.bvalid <= '1';
                        else
                            count <= count + 1;
                        end if;

                    when ST_READ_ACCEPT =>
                        v_idx := f_index(AXI_M2S.araddr);
                        if f_is_error(AXI_M2S.araddr) then
                            s2m.rresp <= C_AXI_RESP_SLVERR;
                            s2m.rdata <= x"BADBAD00";
                        elsif written(v_idx) = '1' then
                            s2m.rresp <= C_AXI_RESP_OKAY;
                            s2m.rdata <= mem(v_idx);
                        else
                            s2m.rresp <= C_AXI_RESP_OKAY;
                            s2m.rdata <= not (AXI_M2S.araddr(31 downto 2) & "00");
                        end if;
                        state <= ST_READ_RESP;

                    when ST_READ_RESP =>
                        if s2m.rvalid = '1' then
                            if AXI_M2S.rready = '1' then
                                s2m.rvalid <= '0';
                                state      <= ST_IDLE;
                            end if;
                        elsif count = G_WAIT_CYCLES then
                            count      <= 0;
                            s2m.rvalid <= '1';
                        else
                            count <= count + 1;
                        end if;
                end case;
            end if;
        end if;
    end process p_main;

end architecture sim;
