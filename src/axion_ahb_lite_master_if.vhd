--------------------------------------------------------------------------------
-- AHB-Lite Master Adapter
--
-- Executes requests from the protocol-neutral request/response bus
-- (t_axion_req / t_axion_rsp) as AHB-Lite single transfers.
--
-- Behaviour:
--   - Every transfer is NONSEQ / SINGLE.
--   - Reads are word transfers.
--   - Writes use the byte lanes of the request. AHB-Lite can only express
--     aligned byte, halfword and word transfers, so a write is split into the
--     smallest number of such transfers:
--         1111        -> one word
--         0011 / 1100 -> one halfword
--         other       -> a halfword and/or single bytes, lowest lane first
--     The transfers of a split write are pipelined: the address phase of one
--     overlaps the data phase of the one before.
--     A write without any byte lane completes OKAY with no bus activity.
--   - An ERROR response completes the request with err = '1'; the remaining
--     transfers of a split write are cancelled.
--   - The next request is taken in the last cycle of the data phase.
--   - AHB_M2S.hsel is constant '1' and AHB_M2S.hready mirrors
--     AHB_S2M.hreadyout, so the port can be wired straight to one AHB-Lite
--     slave or to the upstream port of axion_ahb_lite_mux. Every other output
--     of the AHB-Lite port is registered.
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library work;
use work.axion_common_pkg.all;

entity axion_ahb_lite_master_if is
    port (
        i_clk   : in  std_logic;
        i_rst_n : in  std_logic;

        -- Request/response bus
        REQ     : in  t_axion_req;
        RSP     : out t_axion_rsp;

        -- AHB-Lite master port (an AHB-Lite slave connects here)
        AHB_M2S : out t_ahb_lite_m2s;
        AHB_S2M : in  t_ahb_lite_s2m
    );
end entity axion_ahb_lite_master_if;

architecture rtl of axion_ahb_lite_master_if is

    -- ST_ADDR: first address phase of a request, no data phase in progress
    -- ST_DATA: data phase in progress (with the next address phase, if any)
    -- ST_SKIP: answering a write without byte lanes
    type t_state is (ST_IDLE, ST_ADDR, ST_DATA, ST_SKIP);

    signal state     : t_state;
    signal done      : std_logic;

    -- An address phase (NONSEQ) is on the bus
    signal nonseq_r  : std_logic;
    signal write_r   : std_logic;
    signal addr_r    : std_logic_vector(31 downto 2);
    signal wdata_r   : std_logic_vector(31 downto 0);
    signal hprot_r   : std_logic_vector(3 downto 0);
    signal hsize_r   : std_logic_vector(2 downto 0);
    signal offs_r    : std_logic_vector(1 downto 0);
    -- Byte lanes that still need an address phase
    signal strb_left : std_logic_vector(3 downto 0);

    type t_chunk is record
        hsize : std_logic_vector(2 downto 0);
        offs  : std_logic_vector(1 downto 0);
        mask  : std_logic_vector(3 downto 0);
    end record;

    -- Next aligned transfer that writes lanes out of strb (strb /= "0000")
    function f_next_chunk(strb : std_logic_vector(3 downto 0)) return t_chunk is
    begin
        if strb = "1111" then
            return (C_AHB_HSIZE_WORD, "00", "1111");
        elsif strb(1 downto 0) = "11" then
            return (C_AHB_HSIZE_HALF, "00", "0011");
        elsif strb(0) = '1' then
            return (C_AHB_HSIZE_BYTE, "00", "0001");
        elsif strb(1) = '1' then
            return (C_AHB_HSIZE_BYTE, "01", "0010");
        elsif strb(3 downto 2) = "11" then
            return (C_AHB_HSIZE_HALF, "10", "1100");
        elsif strb(2) = '1' then
            return (C_AHB_HSIZE_BYTE, "10", "0100");
        else
            return (C_AHB_HSIZE_BYTE, "11", "1000");
        end if;
    end function;

begin

    AHB_M2S.hsel      <= '1';
    AHB_M2S.hready    <= AHB_S2M.hreadyout;
    AHB_M2S.haddr     <= addr_r & offs_r;
    AHB_M2S.htrans    <= C_AHB_HTRANS_NONSEQ when nonseq_r = '1' else C_AHB_HTRANS_IDLE;
    AHB_M2S.hwrite    <= write_r;
    AHB_M2S.hsize     <= hsize_r;
    AHB_M2S.hburst    <= C_AHB_HBURST_SINGLE;
    AHB_M2S.hprot     <= hprot_r;
    AHB_M2S.hmastlock <= '0';
    AHB_M2S.hwdata    <= wdata_r;

    -- The request ends with the data phase after which no address phase is
    -- left, or with an ERROR response
    done <= '1' when (state = ST_DATA and AHB_S2M.hreadyout = '1' and
                      (nonseq_r = '0' or AHB_S2M.hresp = C_AHB_HRESP_ERROR)) or
                     state = ST_SKIP else '0';

    RSP.ready <= '1' when state = ST_IDLE else done;
    RSP.done  <= done;
    RSP.err   <= AHB_S2M.hresp when state = ST_DATA else '0';
    RSP.decerr <= '0';
    RSP.rdata <= AHB_S2M.hrdata;

    p_main : process(i_clk)
        variable v_take  : boolean;
        variable v_chunk : t_chunk;

        -- The address phase on the bus has been accepted: put the next one on
        -- the bus, if the request needs another transfer
        procedure next_address_phase is
        begin
            if strb_left /= "0000" then
                v_chunk   := f_next_chunk(strb_left);
                hsize_r   <= v_chunk.hsize;
                offs_r    <= v_chunk.offs;
                strb_left <= strb_left and not v_chunk.mask;
            else
                nonseq_r <= '0';
            end if;
        end procedure;
    begin
        if rising_edge(i_clk) then
            if i_rst_n = '0' then
                state     <= ST_IDLE;
                nonseq_r  <= '0';
                write_r   <= '0';
                addr_r    <= (others => '0');
                wdata_r   <= (others => '0');
                hprot_r   <= C_AHB_HPROT_DEFAULT;
                hsize_r   <= C_AHB_HSIZE_WORD;
                offs_r    <= "00";
                strb_left <= "0000";
            else
                v_take := false;

                case state is
                    when ST_IDLE =>
                        v_take := true;

                    when ST_ADDR =>
                        if AHB_S2M.hreadyout = '1' then
                            next_address_phase;
                            state <= ST_DATA;
                        end if;

                    when ST_DATA =>
                        if done = '1' then
                            nonseq_r <= '0';
                            state    <= ST_IDLE;
                            v_take   := true;
                        elsif AHB_S2M.hreadyout = '1' then
                            -- Data phase of the next transfer starts
                            next_address_phase;
                        elsif AHB_S2M.hresp = C_AHB_HRESP_ERROR then
                            -- First cycle of an ERROR response: cancel the
                            -- address phase that is waiting on the bus
                            nonseq_r <= '0';
                        end if;

                    when ST_SKIP =>
                        state  <= ST_IDLE;
                        v_take := true;
                end case;

                if v_take and REQ.valid = '1' then
                    if REQ.write = '1' and REQ.strb = "0000" then
                        state <= ST_SKIP;
                    else
                        write_r  <= REQ.write;
                        addr_r   <= REQ.addr(31 downto 2);
                        hprot_r  <= f_prot_to_hprot(REQ.prot);
                        nonseq_r <= '1';
                        if REQ.write = '1' then
                            v_chunk   := f_next_chunk(REQ.strb);
                            wdata_r   <= REQ.wdata;
                            hsize_r   <= v_chunk.hsize;
                            offs_r    <= v_chunk.offs;
                            strb_left <= REQ.strb and not v_chunk.mask;
                        else
                            hsize_r   <= C_AHB_HSIZE_WORD;
                            offs_r    <= "00";
                            strb_left <= "0000";
                        end if;
                        state <= ST_ADDR;
                    end if;
                end if;
            end if;
        end if;
    end process p_main;

end architecture rtl;
