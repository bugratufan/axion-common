--------------------------------------------------------------------------------
-- Self-checking testbench of axion_common_pkg (VHDL)
--
-- Checks the constants and every function of the package for every input
-- (or, for f_addr_in_range, at every boundary). One [PASS]/[FAIL] line per
-- requirement PKG-001 .. PKG-012.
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

entity axion_common_pkg_tb is
end entity axion_common_pkg_tb;

architecture sim of axion_common_pkg_tb is
begin

    p_test : process
        variable v_failed : natural := 0;
        variable v_ok     : boolean;
        variable v_strb   : std_logic_vector(3 downto 0);
        variable v_hprot  : std_logic_vector(3 downto 0);
        variable v_prot   : std_logic_vector(2 downto 0);

        procedure result(id : string; text : string; ok : boolean) is
            variable l : line;
        begin
            if ok then
                write(l, "[PASS] " & id & " - " & text);
            else
                write(l, "[FAIL] " & id & " - " & text);
                v_failed := v_failed + 1;
            end if;
            writeline(output, l);
        end procedure;
    begin
        -----------------------------------------------------------------------
        result("PKG-001", "Bus widths",
               C_AXI_DATA_WIDTH = 32 and C_AXI_ADDR_WIDTH = 32 and C_AXI_STRB_WIDTH = 4 and
               C_APB_DATA_WIDTH = 32 and C_APB_ADDR_WIDTH = 32 and C_APB_STRB_WIDTH = 4 and
               C_AHB_DATA_WIDTH = 32 and C_AHB_ADDR_WIDTH = 32);

        result("PKG-002", "AXI response encodings",
               C_AXI_RESP_OKAY = "00" and C_AXI_RESP_EXOKAY = "01" and
               C_AXI_RESP_SLVERR = "10" and C_AXI_RESP_DECERR = "11");

        result("PKG-003", "AHB-Lite encodings",
               C_AHB_HTRANS_IDLE = "00" and C_AHB_HTRANS_BUSY = "01" and
               C_AHB_HTRANS_NONSEQ = "10" and C_AHB_HTRANS_SEQ = "11" and
               C_AHB_HSIZE_BYTE = "000" and C_AHB_HSIZE_HALF = "001" and C_AHB_HSIZE_WORD = "010" and
               C_AHB_HBURST_SINGLE = "000" and C_AHB_HBURST_INCR = "001" and
               C_AHB_HBURST_WRAP4 = "010" and C_AHB_HBURST_INCR4 = "011" and
               C_AHB_HBURST_WRAP8 = "100" and C_AHB_HBURST_INCR8 = "101" and
               C_AHB_HBURST_WRAP16 = "110" and C_AHB_HBURST_INCR16 = "111" and
               C_AHB_HRESP_OKAY = '0' and C_AHB_HRESP_ERROR = '1' and C_AHB_HPROT_DEFAULT = "0011");

        result("PKG-004", "AXI4-Lite idle records",
               C_AXI_LITE_M2S_INIT.awvalid = '0' and C_AXI_LITE_M2S_INIT.wvalid = '0' and
               C_AXI_LITE_M2S_INIT.arvalid = '0' and C_AXI_LITE_M2S_INIT.bready = '0' and
               C_AXI_LITE_M2S_INIT.rready = '0' and
               C_AXI_LITE_M2S_INIT.awaddr = x"00000000" and C_AXI_LITE_M2S_INIT.araddr = x"00000000" and
               C_AXI_LITE_M2S_INIT.wdata = x"00000000" and C_AXI_LITE_M2S_INIT.wstrb = "0000" and
               C_AXI_LITE_M2S_INIT.awprot = "000" and C_AXI_LITE_M2S_INIT.arprot = "000" and
               C_AXI_LITE_S2M_INIT.awready = '0' and C_AXI_LITE_S2M_INIT.wready = '0' and
               C_AXI_LITE_S2M_INIT.arready = '0' and C_AXI_LITE_S2M_INIT.bvalid = '0' and
               C_AXI_LITE_S2M_INIT.rvalid = '0' and C_AXI_LITE_S2M_INIT.bresp = C_AXI_RESP_OKAY and
               C_AXI_LITE_S2M_INIT.rresp = C_AXI_RESP_OKAY and C_AXI_LITE_S2M_INIT.rdata = x"00000000");

        result("PKG-005", "APB idle records",
               C_APB_M2S_INIT.psel = '0' and C_APB_M2S_INIT.penable = '0' and C_APB_M2S_INIT.pwrite = '0' and
               C_APB_M2S_INIT.paddr = x"00000000" and C_APB_M2S_INIT.pwdata = x"00000000" and
               C_APB_M2S_INIT.pstrb = "0000" and C_APB_M2S_INIT.pprot = "000" and
               C_APB_S2M_INIT.pready = '1' and C_APB_S2M_INIT.pslverr = '0' and
               C_APB_S2M_INIT.prdata = x"00000000");

        result("PKG-006", "AHB-Lite idle records",
               C_AHB_LITE_M2S_INIT.htrans = C_AHB_HTRANS_IDLE and C_AHB_LITE_M2S_INIT.hsel = '0' and
               C_AHB_LITE_M2S_INIT.hwrite = '0' and C_AHB_LITE_M2S_INIT.hsize = C_AHB_HSIZE_WORD and
               C_AHB_LITE_M2S_INIT.hburst = C_AHB_HBURST_SINGLE and C_AHB_LITE_M2S_INIT.hmastlock = '0' and
               C_AHB_LITE_M2S_INIT.hready = '1' and C_AHB_LITE_M2S_INIT.hprot = C_AHB_HPROT_DEFAULT and
               C_AHB_LITE_M2S_INIT.haddr = x"00000000" and C_AHB_LITE_M2S_INIT.hwdata = x"00000000" and
               C_AHB_LITE_S2M_INIT.hreadyout = '1' and C_AHB_LITE_S2M_INIT.hresp = C_AHB_HRESP_OKAY and
               C_AHB_LITE_S2M_INIT.hrdata = x"00000000");

        result("PKG-007", "Request/response idle records",
               C_AXION_REQ_INIT.valid = '0' and C_AXION_REQ_INIT.write = '0' and
               C_AXION_REQ_INIT.addr = x"00000000" and C_AXION_REQ_INIT.wdata = x"00000000" and
               C_AXION_REQ_INIT.strb = "0000" and C_AXION_REQ_INIT.prot = "000" and
               C_AXION_RSP_INIT.rdata = x"00000000" and
               C_AXION_RSP_INIT.ready = '0' and C_AXION_RSP_INIT.done = '0' and
               C_AXION_RSP_INIT.err = '0' and C_AXION_RSP_INIT.decerr = '0');

        result("PKG-013", "Avalon-MM, Wishbone and OBI idle records",
               C_AVALON_M2S_INIT.read = '0' and C_AVALON_M2S_INIT.write = '0' and
               C_AVALON_M2S_INIT.address = x"00000000" and C_AVALON_M2S_INIT.writedata = x"00000000" and
               C_AVALON_M2S_INIT.byteenable = "0000" and
               C_AVALON_S2M_INIT.waitrequest = '1' and C_AVALON_S2M_INIT.response = C_AVALON_RESP_OKAY and
               C_AVALON_S2M_INIT.readdata = x"00000000" and
               C_AVALON_RESP_SLVERR = "10" and C_AVALON_RESP_DECODEERR = "11" and
               C_WB_M2S_INIT.cyc = '0' and C_WB_M2S_INIT.stb = '0' and C_WB_M2S_INIT.we = '0' and
               C_WB_M2S_INIT.adr = x"00000000" and C_WB_M2S_INIT.wdat = x"00000000" and
               C_WB_M2S_INIT.sel = "0000" and
               C_WB_S2M_INIT.ack = '0' and C_WB_S2M_INIT.err = '0' and C_WB_S2M_INIT.stall = '0' and
               C_WB_S2M_INIT.rdat = x"00000000" and
               C_OBI_M2S_INIT.req = '0' and C_OBI_M2S_INIT.we = '0' and C_OBI_M2S_INIT.addr = x"00000000" and
               C_OBI_M2S_INIT.be = "0000" and C_OBI_M2S_INIT.wdata = x"00000000" and
               C_OBI_S2M_INIT.gnt = '0' and C_OBI_S2M_INIT.rvalid = '0' and C_OBI_S2M_INIT.err = '0' and
               C_OBI_S2M_INIT.rdata = x"00000000");

        result("PKG-008", "f_axi_resp_is_ok and f_axi_resp_is_error for every response code",
               f_axi_resp_is_ok("00") and f_axi_resp_is_ok("01") and
               not f_axi_resp_is_ok("10") and not f_axi_resp_is_ok("11") and
               not f_axi_resp_is_error("00") and not f_axi_resp_is_error("01") and
               f_axi_resp_is_error("10") and f_axi_resp_is_error("11"));

        -- f_ahb_size_to_strb: every HSIZE and offset
        v_ok := true;
        for size in 0 to 7 loop
            for offs in 0 to 3 loop
                v_strb := f_ahb_size_to_strb(std_logic_vector(to_unsigned(size, 3)),
                                             std_logic_vector(to_unsigned(offs, 2)));
                case size is
                    when 0 =>
                        v_ok := v_ok and unsigned(v_strb) = shift_left(to_unsigned(1, 4), offs);
                    when 1 =>
                        if offs >= 2 then
                            v_ok := v_ok and v_strb = "1100";
                        else
                            v_ok := v_ok and v_strb = "0011";
                        end if;
                    when others =>
                        v_ok := v_ok and v_strb = "1111";
                end case;
            end loop;
        end loop;
        result("PKG-009", "f_ahb_size_to_strb for every HSIZE and address offset", v_ok);

        -- protection bits: every input
        v_ok := true;
        for p in 0 to 7 loop
            v_prot  := std_logic_vector(to_unsigned(p, 3));
            v_hprot := f_prot_to_hprot(v_prot);
            v_ok := v_ok and v_hprot(0) = not v_prot(2) and v_hprot(1) = v_prot(0) and
                    v_hprot(3 downto 2) = "00";
        end loop;
        result("PKG-010", "f_prot_to_hprot for every input", v_ok);

        v_ok := true;
        for h in 0 to 15 loop
            v_hprot := std_logic_vector(to_unsigned(h, 4));
            v_prot  := f_hprot_to_prot(v_hprot);
            v_ok := v_ok and v_prot(0) = v_hprot(1) and v_prot(2) = not v_hprot(0) and v_prot(1) = '0';
        end loop;
        -- privileged and instruction bits survive the way there and back
        for p in 0 to 7 loop
            v_prot := std_logic_vector(to_unsigned(p, 3));
            v_ok := v_ok and f_hprot_to_prot(f_prot_to_hprot(v_prot)) = (v_prot(2) & '0' & v_prot(0));
        end loop;
        result("PKG-011", "f_hprot_to_prot for every input, and the round trip", v_ok);

        result("PKG-012", "f_addr_in_range at every boundary",
               f_addr_in_range(x"00001000", x"00001000", x"00000FFF") and
               f_addr_in_range(x"00001FFF", x"00001000", x"00000FFF") and
               f_addr_in_range(x"00001800", x"00001000", x"00000FFF") and
               not f_addr_in_range(x"00000FFF", x"00001000", x"00000FFF") and
               not f_addr_in_range(x"00002000", x"00001000", x"00000FFF") and
               not f_addr_in_range(x"00000000", x"00001000", x"00000FFF") and
               not f_addr_in_range(x"FFFFFFFF", x"00001000", x"00000FFF") and
               -- a range of one byte
               f_addr_in_range(x"00000040", x"00000040", x"00000000") and
               not f_addr_in_range(x"00000041", x"00000040", x"00000000") and
               -- a range that ends at the top of the address space
               f_addr_in_range(x"FFFFFFFF", x"80000000", x"7FFFFFFF") and
               f_addr_in_range(x"80000000", x"80000000", x"7FFFFFFF") and
               not f_addr_in_range(x"7FFFFFFF", x"80000000", x"7FFFFFFF") and
               f_addr_in_range(x"FFFFFFFF", x"FFFFF000", x"00000FFF") and
               not f_addr_in_range(x"00000000", x"FFFFF000", x"00000FFF") and
               -- base + size_m1 beyond the top of the address space does not wrap
               f_addr_in_range(x"FFFFFFFF", x"FFFFF000", x"FFFFFFFF") and
               f_addr_in_range(x"FFFFF000", x"FFFFF000", x"FFFFFFFF") and
               not f_addr_in_range(x"00000000", x"FFFFF000", x"FFFFFFFF") and
               not f_addr_in_range(x"FFFFEFFF", x"FFFFF000", x"FFFFFFFF") and
               -- the whole address space
               f_addr_in_range(x"00000000", x"00000000", x"FFFFFFFF") and
               f_addr_in_range(x"FFFFFFFF", x"00000000", x"FFFFFFFF"));

        if v_failed = 0 then
            report "RESULT: ALL TESTS PASSED" severity note;
        else
            report "RESULT: SOME TESTS FAILED" severity failure;
        end if;
        wait;
    end process p_test;

end architecture sim;
