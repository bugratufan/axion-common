#!/usr/bin/env python3
"""
Mutation test of the test suites of the bus modules and the AXI4-Lite bridges.

Each mutant is a copy of src/ with one deliberate bug. The cocotb suites that
exercise the mutated file are run against it; the mutant is "killed" when at
least one test fails or a simulation does not finish. A surviving mutant
means the test suites have a hole.

    scripts/mutation_test.py                 # all mutants, 4 in parallel
    scripts/mutation_test.py -j 8
    scripts/mutation_test.py -m M07 -m M21   # selected mutants
    scripts/mutation_test.py --list

Result: build/mutation/summary.json and a non-zero exit code if a mutant
survives.
"""

import argparse
import concurrent.futures
import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / 'build' / 'mutation'
# Seconds a simulation of a mutant may take. A mutant that makes the bus hang
# is stopped after this time and counts as killed (the suites take well under
# a minute on the unmodified RTL).
SIM_TIMEOUT = 300

AXI_UP = ['axi_lite_to_apb', 'axi_lite_to_ahb_lite']
AXI_DN = ['apb_to_axi_lite', 'ahb_lite_to_axi_lite']
APB_UP = ['apb_to_axi_lite', 'apb_to_ahb_lite']
APB_DN = ['axi_lite_to_apb', 'ahb_lite_to_apb']
AHB_UP = ['ahb_lite_to_apb', 'ahb_lite_to_axi_lite']
AHB_DN = ['axi_lite_to_ahb_lite', 'apb_to_ahb_lite']
AVALON_UP = ['avalon_to_axi_lite']
AVALON_DN = ['axi_lite_to_avalon']
WB_UP = ['wishbone_to_axi_lite', 'wishbone_to_axi_lite.pipelined']
WB_DN = ['axi_lite_to_wishbone', 'axi_lite_to_wishbone.pipelined']
OBI_UP = ['obi_to_axi_lite']
OBI_DN = ['axi_lite_to_obi']
SMART = ['axi_lite_smart_bridge']
# the cocotb suite with three slaves and with one, and the VHDL testbench
BCAST = ['axi_lite_bridge']
# the port-level suites (two windows) and the suite with a register block
FILTER = ['axi_lite_filter']
ROUTER = ['axi_lite_router']

# (id, file, original text, mutated text, suites, description)
MUTANTS = [
    # --- axion_axi_lite_slave_if -------------------------------------------
    ('M01', 'axion_axi_lite_slave_if.vhd', "sel_write <= v_write and not (v_read and last_write);",
     "sel_write <= v_write;", AXI_UP, 'writes always win over reads (no alternation)'),
    ('M02', 'axion_axi_lite_slave_if.vhd', "bresp <= C_AXI_RESP_SLVERR;", "bresp <= C_AXI_RESP_OKAY;", AXI_UP,
     'write errors are reported as OKAY'),
    ('M03', 'axion_axi_lite_slave_if.vhd', "                            rdata <= (others => '0');",
     "                            rdata <= RSP.rdata;", AXI_UP, 'read data of a failed read is not zeroed'),
    ('M04', 'axion_axi_lite_slave_if.vhd', "b_free <= (not bvalid or AXI_M2S.bready) and not (RSP.done and last_write);",
     "b_free <= '1';", AXI_UP, 'a write starts while the previous B response is still pending'),
    ('M05', 'axion_axi_lite_slave_if.vhd', "REQ.strb  <= AXI_M2S.wstrb;", 'REQ.strb  <= "1111";', AXI_UP,
     'WSTRB ignored (request taken straight from the channel)'),
    ('M06', 'axion_axi_lite_slave_if.vhd', "REQ.prot <= AXI_M2S.awprot;", "REQ.prot <= AXI_M2S.arprot;", AXI_UP,
     'write uses the protection bits of the read channel'),
    ('M07', 'axion_axi_lite_slave_if.vhd', "(w_full or AXI_M2S.wvalid) and b_free;", "b_free;", AXI_UP,
     'a write starts before its data arrived'),
    ('M08', 'axion_axi_lite_slave_if.vhd', "r_free <= (not rvalid or AXI_M2S.rready) and not (RSP.done and not last_write);",
     "r_free <= '1';", AXI_UP, 'a read starts while the previous R response is still pending'),
    ('M09', 'axion_axi_lite_slave_if.vhd', "b_free <= (not bvalid or AXI_M2S.bready) and not (RSP.done and last_write);",
     "b_free <= (not bvalid or AXI_M2S.bready);", AXI_UP,
     'a write starts in the cycle its predecessor fills the B channel'),
    ('M0A', 'axion_axi_lite_slave_if.vhd', "r_free <= (not rvalid or AXI_M2S.rready) and not (RSP.done and not last_write);",
     "r_free <= (not rvalid or AXI_M2S.rready);", AXI_UP,
     'a read starts in the cycle its predecessor fills the R channel'),
    ('M0B', 'axion_axi_lite_slave_if.vhd', "REQ.strb  <= w_strb;", 'REQ.strb  <= "1111";', AXI_UP,
     'WSTRB ignored (request taken from the holding register)'),
    ('M0C', 'axion_axi_lite_slave_if.vhd', "aw_addr <= AXI_M2S.awaddr;", "aw_addr <= aw_addr;", AXI_UP,
     'AW holding register does not capture the address'),
    ('M0D', 'axion_axi_lite_slave_if.vhd', "last_write <= '1';", "last_write <= '0';", AXI_UP,
     'write response delivered on the R channel'),
    ('M0E', 'axion_axi_lite_slave_if.vhd', "if RSP.err = '1' and RSP.decerr = '1' then", "if false then",
     ['axi_lite_smart_bridge'], 'DECERR of a write reported as SLVERR'),
    ('M0F', 'axion_axi_lite_slave_if.vhd', "if AXI_M2S.arvalid = '1' and ar_full = '0' then",
     "if AXI_M2S.arvalid = '1' then", AXI_UP, 'AR holding register overwritten while full'),
    # --- axion_axi_lite_master_if ------------------------------------------
    ('M10', 'axion_axi_lite_master_if.vhd', 'm2s_r.awaddr  <= REQ.addr(31 downto 2) & "00";',
     'm2s_r.awaddr  <= REQ.addr;', ['apb_to_axi_lite'], 'AWADDR not word aligned'),
    ('M11', 'axion_axi_lite_master_if.vhd', "(state = ST_WRITE and f_axi_resp_is_error(AXI_S2M.bresp))",
     "(state = ST_WRITE and AXI_S2M.bresp = C_AXI_RESP_SLVERR)", AXI_DN, 'DECERR on B is not an error'),
    ('M12', 'axion_axi_lite_master_if.vhd', "if AXI_S2M.wready = '1' then\n                            m2s_r.wvalid <= '0';",
     "if AXI_S2M.awready = '1' then\n                            m2s_r.wvalid <= '0';", AXI_DN,
     'WVALID dropped on the AW handshake'),
    ('M13', 'axion_axi_lite_master_if.vhd', "m2s_r.wstrb   <= REQ.strb;", 'm2s_r.wstrb   <= "1111";', AXI_DN,
     'WSTRB always 1111'),
    ('M14', 'axion_axi_lite_master_if.vhd', "m2s_r.bready  <= '0';\n                            state         <= ST_IDLE;",
     "state         <= ST_IDLE;", AXI_DN, 'BREADY stays high after the response'),
    ('M15', 'axion_axi_lite_master_if.vhd', "RSP.rdata <= AXI_S2M.rdata;", "RSP.rdata <= m2s_r.araddr;", AXI_DN,
     'read data replaced'),
    ('M16', 'axion_axi_lite_master_if.vhd', "m2s_r.arprot  <= REQ.prot;", 'm2s_r.arprot  <= "000";', AXI_DN,
     'ARPROT constant'),
    # (RSP.ready high during a transaction is not a mutant here: the APB and
    #  AHB-Lite slave adapters, the only ones in front of this adapter, never
    #  offer a request while one is in flight)
    ('M18', 'axion_axi_lite_master_if.vhd', "(state = ST_READ and f_axi_resp_is_error(AXI_S2M.rresp))",
     "(state = ST_READ and AXI_S2M.rresp = C_AXI_RESP_DECERR)", AXI_DN, 'SLVERR on R is not an error'),
    ('M19', 'axion_axi_lite_master_if.vhd', "if AXI_S2M.arready = '1' then\n                            m2s_r.arvalid <= '0';\n                        end if;",
     "null;", AXI_DN, 'ARVALID not dropped on its handshake'),
    # --- axion_apb_slave_if ------------------------------------------------
    ('M20', 'axion_apb_slave_if.vhd', "APB_M2S.pstrb when G_USE_PSTRB else", "APB_M2S.pstrb when true else",
     ['apb_to_axi_lite.apb3'], 'G_USE_PSTRB = false still uses PSTRB'),
    ('M21', 'axion_apb_slave_if.vhd', "s2m_r.pslverr <= '0';\n                        s2m_r.prdata  <= (others => '0');",
     "s2m_r.pslverr <= '0';", APB_UP, 'PRDATA keeps stale data after the transfer'),
    ('M22', 'axion_apb_slave_if.vhd', "s2m_r.pslverr <= RSP.err;", "s2m_r.pslverr <= '0';", APB_UP,
     'errors are not reported on PSLVERR'),
    ('M23', 'axion_apb_slave_if.vhd', "REQ.valid <= APB_M2S.psel when state = ST_IDLE else '0';",
     "REQ.valid <= '1' when state = ST_IDLE else '0';", APB_UP, 'transfer starts without PSEL'),
    ('M24', 'axion_apb_slave_if.vhd', "if write_r = '0' and RSP.err = '0' then",
     'if true then', APB_UP, 'PRDATA not zero for writes / failed reads'),
    ('M25', 'axion_apb_slave_if.vhd', "REQ.valid <= APB_M2S.psel when state = ST_IDLE else '0';",
     "REQ.valid <= APB_M2S.psel when state /= ST_BUSY else '0';", APB_UP,
     'request issued again in the response cycle'),
    # (forwarding PSTRB of a read is not a mutant: every master adapter ignores
    #  the byte lanes of a read request, so the bridges behave identically)
    # --- axion_apb_master_if -----------------------------------------------
    ('M30', 'axion_apb_master_if.vhd', "state <= ST_SETUP;", "m2s_r.penable <= '1';\n                        state <= ST_ACCESS;",
     APB_DN, 'no setup phase'),
    ('M31', 'axion_apb_master_if.vhd', "(state = ST_ACCESS and APB_S2M.pready = '1') or", "(state = ST_ACCESS) or", APB_DN,
     'PREADY ignored'),
    ('M32', 'axion_apb_master_if.vhd', "RSP.err   <= '1' when state = ST_REJECT else APB_S2M.pslverr;",
     "RSP.err   <= '1' when state = ST_REJECT else '0';", APB_DN, 'PSLVERR ignored'),
    ('M33', 'axion_apb_master_if.vhd', "if G_REJECT_PARTIAL_WRITES and REQ.write = '1' and REQ.strb /= \"1111\" then",
     "if false then", ['axi_lite_to_apb.apb3'], 'partial writes reach an APB3 slave'),
    ('M34', 'axion_apb_master_if.vhd', 'm2s_r.paddr  <= REQ.addr(31 downto 2) & "00";', 'm2s_r.paddr  <= REQ.addr;',
     ['axi_lite_to_apb'], 'PADDR not word aligned'),
    ('M35', 'axion_apb_master_if.vhd', "m2s_r.psel    <= '0';\n                            m2s_r.penable <= '0';",
     "m2s_r.penable <= '0';", APB_DN, 'PSEL stays high after the transfer'),
    ('M36', 'axion_apb_master_if.vhd', "m2s_r.pstrb  <= REQ.strb;", 'm2s_r.pstrb  <= "1111";', APB_DN,
     'PSTRB always 1111'),
    ('M37', 'axion_apb_master_if.vhd', "RSP.ready <= '1' when state = ST_IDLE else done;", "RSP.ready <= '1';",
     APB_DN, 'requests accepted while a transfer is in progress'),
    ('M38', 'axion_apb_master_if.vhd', "m2s_r.psel    <= '0';\n                            m2s_r.penable <= '0';",
     "m2s_r.psel    <= '0';", APB_DN, 'PENABLE stays high: the next transfer has no setup phase'),
    ('M39', 'axion_apb_master_if.vhd', "RSP.err   <= '1' when state = ST_REJECT else APB_S2M.pslverr;",
     "RSP.err   <= APB_S2M.pslverr;", ['axi_lite_to_apb.apb3'], 'a rejected partial write is reported OKAY'),
    # --- axion_ahb_lite_slave_if -------------------------------------------
    ('M40', 'axion_ahb_lite_slave_if.vhd', "sel <= AHB_M2S.hsel and AHB_M2S.hready and AHB_M2S.htrans(1) when",
     "sel <= AHB_M2S.hsel and AHB_M2S.htrans(1) when", AHB_UP, 'address phase taken with HREADY low'),
    ('M41', 'axion_ahb_lite_slave_if.vhd', "sel <= AHB_M2S.hsel and AHB_M2S.hready and AHB_M2S.htrans(1) when",
     "sel <= AHB_M2S.hready and AHB_M2S.htrans(1) when", AHB_UP, 'HSEL ignored'),
    ('M42', 'axion_ahb_lite_slave_if.vhd', "strb_r <= f_ahb_size_to_strb(AHB_M2S.hsize, AHB_M2S.haddr(1 downto 0));",
     'strb_r <= "1111";', AHB_UP, 'HSIZE ignored'),
    ('M43', 'axion_ahb_lite_slave_if.vhd', "s2m_r.hresp <= C_AHB_HRESP_ERROR;\n                                state       <= ST_ERROR;",
     "s2m_r.hresp <= C_AHB_HRESP_ERROR;\n                                s2m_r.hreadyout <= '1';\n                                state       <= ST_IDLE;",
     AHB_UP, 'single-cycle ERROR response'),
    ('M44', 'axion_ahb_lite_slave_if.vhd', "REQ.valid <= sel and not AHB_M2S.hwrite;", "REQ.valid <= sel;", AHB_UP,
     'a write is issued in its address phase, before HWDATA'),
    ('M45', 'axion_ahb_lite_slave_if.vhd', "sel <= AHB_M2S.hsel and AHB_M2S.hready and AHB_M2S.htrans(1) when",
     "sel <= AHB_M2S.hsel and AHB_M2S.hready and (AHB_M2S.htrans(1) or AHB_M2S.htrans(0)) when", AHB_UP,
     'BUSY transfers are executed'),
    ('M46', 'axion_ahb_lite_slave_if.vhd', "when ST_IDLE =>\n                        s2m_r.hresp <= C_AHB_HRESP_OKAY;", "when ST_IDLE =>",
     AHB_UP, 'HRESP stays high after an ERROR'),
    ('M47', 'axion_ahb_lite_slave_if.vhd', "REQ.prot  <= f_hprot_to_prot(AHB_M2S.hprot);", 'REQ.prot  <= "000";',
     AHB_UP, 'HPROT of a read ignored'),
    ('M48', 'axion_ahb_lite_slave_if.vhd', "s2m_r.hreadyout <= '0';\n                            s2m_r.hrdata    <= (others => '0');",
     "s2m_r.hreadyout <= '0';", AHB_UP, 'HRDATA keeps stale data'),
    ('M49', 'axion_ahb_lite_slave_if.vhd', "prot_r          <= f_hprot_to_prot(AHB_M2S.hprot);", 'prot_r          <= "000";',
     AHB_UP, 'HPROT of a write ignored'),
    ('M4A', 'axion_ahb_lite_slave_if.vhd', "REQ.wdata <= AHB_M2S.hwdata;", "REQ.wdata <= AHB_M2S.haddr;", AHB_UP,
     'write data replaced'),
    ('M4B', 'axion_ahb_lite_slave_if.vhd', "if AHB_M2S.hwrite = '0' and RSP.ready = '1' then", "if RSP.ready = '1' then", AHB_UP,
     'a write is never put on the request bus'),
    # --- axion_ahb_lite_master_if ------------------------------------------
    ('M50', 'axion_ahb_lite_master_if.vhd', 'return (C_AHB_HSIZE_BYTE, "01", "0010");', 'return (C_AHB_HSIZE_BYTE, "00", "0010");',
     AHB_DN, 'byte lane 1 written at offset 0'),
    ('M51', 'axion_ahb_lite_master_if.vhd', "elsif AHB_S2M.hresp = C_AHB_HRESP_ERROR then", "elsif false then",
     AHB_DN, 'an ERROR does not cancel the pipelined transfer of a split write'),
    ('M52', 'axion_ahb_lite_master_if.vhd', "if REQ.write = '1' and REQ.strb = \"0000\" then", "if false then", AHB_DN,
     'a write without lanes becomes a byte write'),
    ('M53', 'axion_ahb_lite_master_if.vhd', "hprot_r  <= f_prot_to_hprot(REQ.prot);", "hprot_r  <= C_AHB_HPROT_DEFAULT;", AHB_DN,
     'HPROT constant'),
    ('M54', 'axion_ahb_lite_master_if.vhd', "when ST_ADDR =>\n                        if AHB_S2M.hreadyout = '1' then", "when ST_ADDR =>\n                        if true then",
     AHB_DN, 'address phase not held while HREADY is low'),
    ('M55', 'axion_ahb_lite_master_if.vhd', 'elsif strb(3 downto 2) = "11" then\n            return (C_AHB_HSIZE_HALF, "10", "1100");',
     'elsif false then\n            return (C_AHB_HSIZE_HALF, "10", "1100");', AHB_DN,
     'upper halfword written as two bytes'),
    ('M56', 'axion_ahb_lite_master_if.vhd', "RSP.rdata <= AHB_S2M.hrdata;", "RSP.rdata <= wdata_r;", AHB_DN,
     'read data replaced'),
    ('M57', 'axion_ahb_lite_master_if.vhd', "AHB_M2S.hready    <= AHB_S2M.hreadyout;", "AHB_M2S.hready    <= '1';", AHB_DN,
     'HREADY not looped back'),
    ('M58', 'axion_ahb_lite_master_if.vhd', "            else\n                nonseq_r <= '0';\n            end if;\n        end procedure;",
     "            end if;\n        end procedure;", AHB_DN, 'NONSEQ repeated during the data phase'),
    ('M59', 'axion_ahb_lite_master_if.vhd', "RSP.err   <= AHB_S2M.hresp when state = ST_DATA else '0';", "RSP.err   <= '0';", AHB_DN,
     'ERROR response ignored'),
    ('M5A', 'axion_ahb_lite_master_if.vhd', "(nonseq_r = '0' or AHB_S2M.hresp = C_AHB_HRESP_ERROR)) or", "true) or", AHB_DN,
     'a split write is reported done after its first transfer'),
    ('M5B', 'axion_ahb_lite_master_if.vhd', "RSP.ready <= '1' when state = ST_IDLE else done;", "RSP.ready <= '1';", AHB_DN,
     'requests accepted while a transfer is in progress'),
    # (clearing strb_left after the second transfer is not a mutant: no
    #  byte-lane pattern needs a third one)
    # --- axion_axi_lite_smart_bridge ---------------------------------------
    ('S01', 'axion_axi_lite_smart_bridge.vhd', "if not v_match and\n", "if\n", SMART, 'no priority on overlapping ranges'),
    ('S02', 'axion_axi_lite_smart_bridge.vhd', "expired <= '1' when timeout_cnt = g_SLAVE_TIMEOUT - 1 else '0';",
     "expired <= '1' when timeout_cnt = g_SLAVE_TIMEOUT - 2 else '0';", SMART, 'timeout one cycle early'),
    ('S03', 'axion_axi_lite_smart_bridge.vhd', '                    timeout_cnt <= 0;\n                    if not v_match or',
     '                    if not v_match or', SMART, 'timeout counter not restarted for a new transaction'),
    ('S04', 'axion_axi_lite_smart_bridge.vhd', "state <= ST_WRITE_DRAIN;", "state <= ST_IDLE;", SMART,
     'no drain after a write timeout'),
    ('S05', 'axion_axi_lite_smart_bridge.vhd', "state <= ST_READ_DRAIN;", "state <= ST_IDLE;", SMART,
     'no drain after a read timeout'),
    ('S06', 'axion_axi_lite_smart_bridge.vhd', '                -- after giving up, the port is idle for one cycle\n                rsp.ready <= resp_valid;',
     "                rsp.ready <= '1';", SMART, 'requests accepted during the drain'),
    ('S07', 'axion_axi_lite_smart_bridge.vhd', "rsp.err    <= '1';", "rsp.err    <= '0';", SMART,
     'unmapped addresses and timeouts answered OKAY'),
    ('S08', 'axion_axi_lite_smart_bridge.vhd', "resp_decerr <= sel_s2m.bresp(1) and sel_s2m.bresp(0);", "resp_decerr <= '0';", SMART,
     'DECERR of a write becomes SLVERR'),
    ('S09', 'axion_axi_lite_smart_bridge.vhd', "resp_decerr <= sel_s2m.rresp(1) and sel_s2m.rresp(0);", "resp_decerr <= '0';", SMART,
     'DECERR of a read becomes SLVERR'),
    ('S10', 'axion_axi_lite_smart_bridge.vhd', "s_axi_out(v_idx).awaddr  <= req.addr;",
     's_axi_out(v_idx).awaddr  <= req.addr(31 downto 2) & "00";', SMART, 'write address word aligned'),
    ('S11', 'axion_axi_lite_smart_bridge.vhd', "elsif expired = '1' and state = ST_WRITE_DRAIN then",
     'elsif false then', SMART, 'a silent slave is never given up (write)'),
    ('S12', 'axion_axi_lite_smart_bridge.vhd', "rsp.done  <= resp_valid or expired;", "rsp.done  <= resp_valid;", SMART,
     'no timeout'),
    ('S13', 'axion_axi_lite_smart_bridge.vhd', 'if not v_match or\n',
     'if (false and not v_match) or\n', SMART, 'unmapped addresses go to slave 0'),
    ('S14', 'axion_axi_lite_smart_bridge.vhd', "s_axi_out(sel_slave).bready  <= '0';", "null;", SMART,
     'BREADY stays high after the response'),
    ('S15', 'axion_axi_lite_smart_bridge.vhd', "resp_error  <= sel_s2m.rresp(1);", "resp_error  <= '0';", SMART,
     'read errors of a slave are reported OKAY'),
    ('S16', 'axion_axi_lite_smart_bridge.vhd', "elsif expired = '1' and state = ST_READ_DRAIN then",
     "elsif expired = '1' then", SMART, 'read port given up at the first timeout'),
    ('S17', 'axion_axi_lite_smart_bridge.vhd', "s_axi_out(v_idx).araddr  <= req.addr;",
     's_axi_out(v_idx).araddr  <= req.addr(31 downto 2) & "00";', SMART, 'read address word aligned'),
    # --- axion_axi_lite_bridge ---------------------------------------------
    ('B01', 'axion_axi_lite_bridge.vhd', "expired <= '1' when timeout_cnt = (timeout_cnt'range => '1') else '0';",
     "expired <= '1' when timeout_cnt = 2**G_TIMEOUT_WIDTH - 2 else '0';", BCAST, 'timeout one cycle early'),
    ('B02', 'axion_axi_lite_bridge.vhd', "                    timeout_cnt <= (others => '0');\n                    -- a slave that still owes a response is left out\n",
     '                    -- a slave that still owes a response is left out\n', BCAST, 'timeout counter not restarted for a new transaction'),
    ('B03', 'axion_axi_lite_bridge.vhd', 'state       <= ST_WRITE_DRAIN;',
     'state       <= ST_IDLE;', BCAST, 'no drain after an early write response'),
    ('B04', 'axion_axi_lite_bridge.vhd', 'state       <= ST_READ_DRAIN;',
     'state       <= ST_IDLE;', BCAST, 'no drain after an early read response'),
    ('B05', 'axion_axi_lite_bridge.vhd', '                -- after giving up, the ports are idle for one cycle\n                rsp.ready <= all_done;',
     "                rsp.ready <= '1';", BCAST, 'requests accepted during the drain'),
    ('B06', 'axion_axi_lite_bridge.vhd', 'rsp.err    <= not any_ok;',
     "rsp.err    <= '0';", BCAST, 'errors and timeouts answered OKAY'),
    ('B07', 'axion_axi_lite_bridge.vhd', 'v_error   := S_AXI_ARR_S2M(i).bresp(1);',
     "v_error   := '0';", BCAST, 'write error responses of the slaves count as OKAY'),
    ('B08', 'axion_axi_lite_bridge.vhd', 'v_error   := S_AXI_ARR_S2M(i).rresp(1);',
     "v_error   := '0';", BCAST, 'read error responses of the slaves count as OKAY'),
    ('B09', 'axion_axi_lite_bridge.vhd', 'rsp.done  <= any_ok or all_done or expired;',
     'rsp.done  <= any_ok or all_done;', BCAST, 'no timeout'),
    ('B10', 'axion_axi_lite_bridge.vhd', 'rsp.done  <= any_ok or all_done or expired;',
     'rsp.done  <= any_ok or expired;', BCAST, 'all-error case waits for the timeout'),
    ('B11', 'axion_axi_lite_bridge.vhd', 'rsp.done  <= any_ok or all_done or expired;',
     'rsp.done  <= all_done or expired;', BCAST, 'OKAY is not returned before every slave has responded'),
    ('B12', 'axion_axi_lite_bridge.vhd', "if S_AXI_ARR_S2M(i).awready = '1' then\n                                s_axi_out(i).awvalid <= '0';\n                            end if;",
     'null;', BCAST, 'AWVALID not released after its handshake'),
    ('B13', 'axion_axi_lite_bridge.vhd', "if S_AXI_ARR_S2M(i).wready = '1' then\n                                s_axi_out(i).wvalid <= '0';\n                            end if;",
     'null;', BCAST, 'WVALID not released after its handshake'),
    ('B14', 'axion_axi_lite_bridge.vhd', "if S_AXI_ARR_S2M(i).arready = '1' then\n                                s_axi_out(i).arvalid <= '0';\n                            end if;",
     'null;', BCAST, 'ARVALID not released after its handshake'),
    ('B15', 'axion_axi_lite_bridge.vhd', "if S_AXI_ARR_S2M(i).bvalid = '1' then\n                                s_axi_out(i).bready <= '0';\n                            end if;",
     'null;', BCAST, 'BREADY stays high after the response of a slave'),
    ('B16', 'axion_axi_lite_bridge.vhd', "if S_AXI_ARR_S2M(i).rvalid = '1' then\n                                s_axi_out(i).rready <= '0';\n                            end if;",
     'null;', BCAST, 'RREADY stays high after the response of a slave'),
    ('B17', 'axion_axi_lite_bridge.vhd', "elsif expired = '1' and state = ST_WRITE_DRAIN then",
     'elsif false then', BCAST, 'a silent slave is never given up (write)'),
    ('B18', 'axion_axi_lite_bridge.vhd', "elsif expired = '1' and state = ST_READ_DRAIN then",
     "elsif expired = '1' then", BCAST, 'read ports given up at the first timeout'),
    ('B19', 'axion_axi_lite_bridge.vhd', "v_error = '0' and v_any_ok = '0' then",
     "v_error = '0' then", BCAST, 'highest index wins when several slaves answer OKAY together'),
    ('B20', 'axion_axi_lite_bridge.vhd', 'v_rdata  := S_AXI_ARR_S2M(i).rdata;',
     'v_rdata  := S_AXI_ARR_S2M(0).rdata;', BCAST, 'read data always taken from slave 0'),
    ('B21', 'axion_axi_lite_bridge.vhd', '                rsp.ready <= all_done;\n                rsp.done  <= any_ok or all_done or expired;',
     "                rsp.ready <= '1';\n                rsp.done  <= any_ok or all_done or expired;", BCAST, 'requests accepted while a transaction is in progress'),
    ('B22', 'axion_axi_lite_bridge.vhd', 's_axi_out(i).awprot  <= req.prot;',
     's_axi_out(i).awprot  <= "000";', BCAST, 'AWPROT constant'),
    ('B23', 'axion_axi_lite_bridge.vhd', 's_axi_out(i).wstrb   <= req.strb;',
     's_axi_out(i).wstrb   <= "1111";', BCAST, 'WSTRB always 1111'),
    ('B24', 'axion_axi_lite_bridge.vhd', 's_axi_out(i).araddr  <= req.addr;',
     's_axi_out(i).araddr  <= req.addr(31 downto 2) & "00";', BCAST, 'read address word aligned'),
    ('B25', 'axion_axi_lite_bridge.vhd', "for i in 0 to G_NUM_SLAVES-1 loop\n                        if req.write = '1' and stale_w(i) = '0' then",
     "for i in 0 to 0 loop\n                        if req.write = '1' and stale_w(i) = '0' then", BCAST, 'requests reach slave 0 only'),
    ('B26', 'axion_axi_lite_bridge.vhd', "state       <= ST_WRITE_DRAIN;\n                            timeout_cnt <= (others => '0');",
     'state       <= ST_WRITE_DRAIN;', BCAST, 'write drain has no timeout period of its own'),
    ('B27', 'axion_axi_lite_bridge.vhd', "state       <= ST_READ_DRAIN;\n                            timeout_cnt <= (others => '0');",
     'state       <= ST_READ_DRAIN;', BCAST, 'read drain has no timeout period of its own'),
    ('B28', 'axion_axi_lite_bridge.vhd', "                                s_axi_out(i).awvalid <= '0';\n                                s_axi_out(i).wvalid  <= '0';\n                            end loop;\n                            state <= ST_IDLE;",
     "                                s_axi_out(i).wvalid  <= '0';\n                            end loop;\n                            state <= ST_IDLE;", BCAST, 'AWVALID of a given-up slave stays on its port'),
    ('B29', 'axion_axi_lite_bridge.vhd', "                                s_axi_out(i).arvalid <= '0';\n                            end loop;\n                            state <= ST_IDLE;\n                        elsif state = ST_READ",
     '                            end loop;\n                            state <= ST_IDLE;\n                        elsif state = ST_READ', BCAST, 'ARVALID of a given-up slave stays on its port'),
    ('B30', 'axion_axi_lite_bridge.vhd', 's_axi_out(i).awaddr  <= req.addr;',
     's_axi_out(i).awaddr  <= req.addr(31 downto 2) & "00";', BCAST, 'write address word aligned'),
    ('B31', 'axion_axi_lite_bridge.vhd', 's_axi_out(i).wdata   <= req.wdata;',
     's_axi_out(i).wdata   <= req.addr;', BCAST, 'write data replaced'),
    # --- axion_axi_lite_filter / axion_axi_lite_router ----------------------
    ('F01', 'axion_axi_lite_filter.vhd', "if err_bvalid = '1' and UP_M2S.bready = '1' then",
     "if UP_M2S.bready = '1' then", FILTER, 'local write response lost when BREADY is high early'),
    ('F02', 'axion_axi_lite_filter.vhd', "if err_rvalid = '1' and UP_M2S.rready = '1' then",
     "if UP_M2S.rready = '1' then", FILTER, 'local read response lost when RREADY is high early'),
    ('F03', 'axion_axi_lite_filter.vhd', 'v_m2s.awvalid := UP_M2S.awvalid and not aw_done;',
     'v_m2s.awvalid := UP_M2S.awvalid;', FILTER, 'the next AW passes without being checked'),
    ('F04', 'axion_axi_lite_filter.vhd', 'v_m2s.wvalid  := UP_M2S.wvalid and not w_done;',
     'v_m2s.wvalid  := UP_M2S.wvalid;', FILTER, 'the next W passes with the current write'),
    ('F05', 'axion_axi_lite_filter.vhd', 'v_m2s.arvalid := UP_M2S.arvalid and not ar_done;',
     'v_m2s.arvalid := UP_M2S.arvalid;', FILTER, 'the next AR passes without being checked'),
    ('F06', 'axion_axi_lite_filter.vhd', "if UP_M2S.awvalid = '1' and not (UP_M2S.arvalid = '1' and last_write = '1') then",
     "if UP_M2S.awvalid = '1' then", FILTER, 'writes always go first'),
    ('F07', 'axion_axi_lite_filter.vhd', 'unsigned(UP_M2S.awaddr) <= unsigned(G_ADDR_END)',
     'unsigned(UP_M2S.awaddr) < unsigned(G_ADDR_END)', FILTER, 'last address of the window blocked for writes'),
    ('F08', 'axion_axi_lite_filter.vhd', 'unsigned(UP_M2S.araddr) >= unsigned(G_ADDR_BEGIN)',
     'unsigned(UP_M2S.araddr) > unsigned(G_ADDR_BEGIN)', FILTER, 'first address of the window blocked for reads'),
    ('F09', 'axion_axi_lite_filter.vhd', 'v_s2m.bresp := C_AXI_RESP_SLVERR;',
     'v_s2m.bresp := C_AXI_RESP_OKAY;', FILTER, 'blocked writes answered OKAY'),
    ('F10', 'axion_axi_lite_filter.vhd', 'v_s2m.rdata   := DN_S2M.rdata;',
     'v_s2m.rdata   := UP_M2S.araddr;', FILTER, 'read data replaced'),
    ('F11', 'axion_axi_lite_filter.vhd', 'v_s2m.awready := DN_S2M.awready and not aw_done;',
     'v_s2m.awready := DN_S2M.awready;', FILTER, 'the next AW is accepted upstream but not forwarded'),
    ('F12', 'axion_axi_lite_filter.vhd', 'v_m2s.bready  := UP_M2S.bready;',
     "v_m2s.bready  := '1';", FILTER, 'BREADY of the master ignored'),
    ('F13', 'axion_axi_lite_filter.vhd', '                v_s2m.bresp   := DN_S2M.bresp;\n',
     '', FILTER, 'write response code of the slave replaced'),
    ('F14', 'axion_axi_lite_filter.vhd', "last_write <= '0';\n                            if",
     "last_write <= '1';\n                            if", FILTER, 'reads always go first after a read'),
    ('F15', 'axion_axi_lite_filter.vhd', 'v_m2s.wstrb   := UP_M2S.wstrb;',
     'v_m2s.wstrb   := "1111";', FILTER, 'WSTRB always 1111'),
    ('F16', 'axion_axi_lite_filter.vhd', 'v_s2m.wready  := DN_S2M.wready and not w_done;',
     'v_s2m.wready  := DN_S2M.wready;', FILTER, 'the next W is accepted upstream but not forwarded'),
    ('F17', 'axion_axi_lite_filter.vhd', 'unsigned(UP_M2S.araddr) <= unsigned(G_ADDR_END)',
     'true', FILTER, 'no upper bound for reads'),
    ('R01', 'axion_axi_lite_router.vhd', 'v_m2s.awaddr  := std_logic_vector(unsigned(UP_M2S.awaddr) - unsigned(G_BASE_ADDR));',
     'v_m2s.awaddr  := UP_M2S.awaddr;', ROUTER, 'base address not subtracted from AWADDR'),
    ('R02', 'axion_axi_lite_router.vhd', 'v_m2s.araddr  := std_logic_vector(unsigned(UP_M2S.araddr) - unsigned(G_BASE_ADDR));',
     'v_m2s.araddr  := UP_M2S.araddr;', ROUTER, 'base address not subtracted from ARADDR'),
    ('R03', 'axion_axi_lite_router.vhd', 'if f_addr_in_range(UP_M2S.awaddr, G_BASE_ADDR, G_ADDR_RANGE) then',
     'if unsigned(UP_M2S.awaddr) >= unsigned(G_BASE_ADDR) then', ROUTER, 'no upper bound for writes'),
    ('R04', 'axion_axi_lite_router.vhd', "if err_rvalid = '1' and UP_M2S.rready = '1' then",
     "if UP_M2S.rready = '1' then", ROUTER, 'local read response lost when RREADY is high early'),
    ('R05', 'axion_axi_lite_router.vhd', 'v_m2s.arvalid := UP_M2S.arvalid and not ar_done;',
     'v_m2s.arvalid := UP_M2S.arvalid;', ROUTER, 'the next AR passes without being checked'),
    ('R06', 'axion_axi_lite_router.vhd', '                v_s2m.rresp   := DN_S2M.rresp;\n',
     '', ROUTER, 'read response code of the slave replaced'),
    ('R07', 'axion_axi_lite_router.vhd', "if UP_M2S.awvalid = '1' and not (UP_M2S.arvalid = '1' and last_write = '1') then",
     "if UP_M2S.awvalid = '1' and UP_M2S.arvalid = '0' then", ROUTER, 'reads always go first'),
    ('R08', 'axion_axi_lite_router.vhd', 'v_m2s.rready  := UP_M2S.rready;',
     "v_m2s.rready  := '1';", ROUTER, 'RREADY of the master ignored'),
    ('R09', 'axion_axi_lite_router.vhd', 'v_m2s.awprot  := UP_M2S.awprot;',
     'v_m2s.awprot  := "000";', ROUTER, 'AWPROT constant'),
    ('R10', 'axion_axi_lite_router.vhd', 'if f_addr_in_range(UP_M2S.araddr, G_BASE_ADDR, G_ADDR_RANGE) then',
     'if unsigned(UP_M2S.araddr) <= unsigned(G_BASE_ADDR) + unsigned(G_ADDR_RANGE) then', ROUTER, 'no lower bound for reads'),
    ('M26', 'axion_apb_slave_if.vhd', 'write_r <= APB_M2S.pwrite;',
     "write_r <= '0';", APB_UP, 'direction of the transfer not taken from the setup phase'),
    ('M27', 'axion_apb_slave_if.vhd', "if dropped = '1' or APB_M2S.psel = '0' then",
     'if false then', APB_UP, 'PREADY pulse for a transfer the master has abandoned'),
    ('M28', 'axion_apb_slave_if.vhd', "if APB_M2S.psel = '0' then\n                            dropped <= '1';\n                        end if;",
     'null;', APB_UP, 'a transfer started during an abandoned one gets the response of the abandoned one'),
    ('S18', 'axion_axi_lite_smart_bridge.vhd', "(req.write = '1' and stale_w(v_idx) = '1') or",
     'false or', SMART, 'writes still sent to a slave that owes a write response'),
    ('S19', 'axion_axi_lite_smart_bridge.vhd', "(req.write = '0' and stale_r(v_idx) = '1')",
     'false', SMART, 'reads still sent to a slave that owes a read response'),
    ('S20', 'axion_axi_lite_smart_bridge.vhd', "if stale_w(i) = '1' and S_AXI_ARR_S2M(i).bvalid = '1' then\n                        stale_w(i)          <= '0';",
     "if stale_w(i) = '1' and S_AXI_ARR_S2M(i).bvalid = '1' then", SMART, 'a slave is never taken back into service (write)'),
    ('S21', 'axion_axi_lite_smart_bridge.vhd', "                                stale_r(sel_slave) <= '1';\n                            else\n                                s_axi_out(sel_slave).rready <= '0';",
     "                                s_axi_out(sel_slave).rready <= '0';\n                            else\n                                s_axi_out(sel_slave).rready <= '0';", SMART, 'a given-up slave that accepted the read address is not remembered'),
    ('S22', 'axion_axi_lite_smart_bridge.vhd', "if s_axi_out(sel_slave).awvalid = '0' or sel_s2m.awready = '1' or",
     "if true or s_axi_out(sel_slave).awvalid = '0' or sel_s2m.awready = '1' or", SMART, 'a slave that accepted nothing is treated as owing a response'),
    ('S23', 'axion_axi_lite_smart_bridge.vhd', "                            s_axi_out(sel_slave).arvalid <= '0';\n                            state <= ST_IDLE;\n                        elsif expired = '1' then",
     "                            s_axi_out(sel_slave).arvalid <= '0';\n                            state <= ST_IDLE;\n                            v_take := true;\n                        elsif expired = '1' then", SMART, 'no idle cycle after a read is given up'),
    ('B32', 'axion_axi_lite_bridge.vhd', "if req.write = '1' and stale_w(i) = '0' then",
     "if req.write = '1' then", BCAST, 'writes still sent to a slave that owes a write response'),
    ('B33', 'axion_axi_lite_bridge.vhd', "elsif req.write = '0' and stale_r(i) = '0' then",
     "elsif req.write = '0' then", BCAST, 'reads still sent to a slave that owes a read response'),
    ('B34', 'axion_axi_lite_bridge.vhd', 'v_waiting := s_axi_out(i).bready and not stale_w(i);',
     'v_waiting := s_axi_out(i).bready;', BCAST, 'a slave that owes a write response is still waited for'),
    ('B35', 'axion_axi_lite_bridge.vhd', 'v_waiting := s_axi_out(i).rready and not stale_r(i);',
     'v_waiting := s_axi_out(i).rready;', BCAST, 'a late read response is taken as the answer to a later read'),
    ('B36', 'axion_axi_lite_bridge.vhd', "if stale_r(i) = '1' and S_AXI_ARR_S2M(i).rvalid = '1' then\n                        stale_r(i)          <= '0';",
     "if stale_r(i) = '1' and S_AXI_ARR_S2M(i).rvalid = '1' then", BCAST, 'a slave is never taken back into service (read)'),
    ('B37', 'axion_axi_lite_bridge.vhd', "                                        stale_w(i) <= '1';\n                                    else\n                                        s_axi_out(i).bready <= '0';",
     "                                        s_axi_out(i).bready <= '0';\n                                    else\n                                        s_axi_out(i).bready <= '0';", BCAST, 'a given-up slave that accepted the write is not remembered'),
    ('B38', 'axion_axi_lite_bridge.vhd', "if s_axi_out(i).arvalid = '0' or S_AXI_ARR_S2M(i).arready = '1' then",
     'if true then', BCAST, 'a slave that accepted nothing is treated as owing a response'),
    ('B39', 'axion_axi_lite_bridge.vhd', '                            state <= ST_IDLE;\n                        elsif state = ST_WRITE and',
     '                            state <= ST_IDLE;\n                            v_take := true;\n                        elsif state = ST_WRITE and', BCAST, 'no idle cycle after a write is given up'),
    ('M66', 'axion_apb_mux.vhd', "                if UP_M2S.psel = '1' then\n                    UP_S2M <= DN_ARR_S2M(i);\n                end if;",
     '                UP_S2M <= DN_ARR_S2M(i);', ['apb_mux'], 'slave outputs reach the master without PSEL'),
    # --- axion_apb_mux -----------------------------------------------------
    ('M60', 'axion_apb_mux.vhd', "if not v_hit and\n               f_addr_in_range(UP_M2S.paddr",
     "if f_addr_in_range(UP_M2S.paddr", ['apb_mux'], 'no priority on overlapping ranges'),
    ('M61', 'axion_apb_mux.vhd', "UP_S2M.pslverr <= UP_M2S.psel and UP_M2S.penable;", "UP_S2M.pslverr <= '0';", ['apb_mux'],
     'no error for unmapped addresses'),
    ('M62', 'axion_apb_mux.vhd', "if G_SUBTRACT_BASE then", "if false then", ['apb_mux.offset'], 'G_SUBTRACT_BASE ignored'),
    ('M63', 'axion_apb_mux.vhd', "v_m2s.penable := UP_M2S.penable and UP_M2S.psel;", "v_m2s.penable := UP_M2S.penable;", ['apb_mux'],
     'PENABLE forwarded without PSEL'),
    ('M64', 'axion_apb_mux.vhd', 'UP_S2M <= DN_ARR_S2M(i);',
     "UP_S2M <= DN_ARR_S2M(G_BASE_ADDRS'low);", ['apb_mux'], 'response always taken from slave 0'),
    ('M65', 'axion_apb_mux.vhd', "UP_S2M.pslverr <= UP_M2S.psel and UP_M2S.penable;", "UP_S2M.pslverr <= UP_M2S.psel;", ['apb_mux'],
     'default PSLVERR already high in the setup phase'),
    # --- axion_ahb_lite_mux ------------------------------------------------
    ('M70', 'axion_ahb_lite_mux.vhd', "if UP_M2S.hready = '1' then\n                    if UP_M2S.hsel = '1' and", "if true then\n                    if UP_M2S.hsel = '1' and",
     ['ahb_lite_mux'], 'data-phase selection changes while HREADY is low'),
    ('M71', 'axion_ahb_lite_mux.vhd', "when ST_ERROR_1 => dflt_state <= ST_ERROR_2;", "when ST_ERROR_1 => dflt_state <= ST_OKAY;", ['ahb_lite_mux'],
     'default slave gives a single-cycle ERROR'),
    ('M72', 'axion_ahb_lite_mux.vhd', "v_m2s.hsel := UP_M2S.hsel and sel_addr(n);", "v_m2s.hsel := sel_addr(n);", ['ahb_lite_mux'],
     'upstream HSEL not applied to the slaves'),
    ('M73', 'axion_ahb_lite_mux.vhd', "if UP_M2S.hsel = '1' and UP_M2S.htrans(1) = '1' then", "if UP_M2S.hsel = '1' and UP_M2S.htrans /= \"00\" then", ['ahb_lite_mux'],
     'BUSY transfers are handed to a slave / get ERROR when unmapped'),
    ('M78', 'axion_ahb_lite_mux.vhd', "if UP_M2S.hsel = '1' and UP_M2S.htrans(1) = '1' then\n                        sel_data <= sel_addr;\n                        if unsigned(sel_addr) = 0 then",
     "if UP_M2S.hsel = '1' then\n                        sel_data <= sel_addr;\n                        if UP_M2S.htrans(1) = '1' and unsigned(sel_addr) = 0 then", ['ahb_lite_mux'],
     'an idle slave keeps driving the upstream response after its transfer'),
    ('M74', 'axion_ahb_lite_mux.vhd', "if not v_hit and\n               f_addr_in_range(UP_M2S.haddr", "if f_addr_in_range(UP_M2S.haddr", ['ahb_lite_mux'],
     'no priority on overlapping ranges'),
    ('M75', 'axion_ahb_lite_mux.vhd', "if G_SUBTRACT_BASE then", "if false then", ['ahb_lite_mux.offset'], 'G_SUBTRACT_BASE ignored'),
    ('M76', 'axion_ahb_lite_mux.vhd', "if sel_data(n) = '1' then", "if sel_addr(n) = '1' then", ['ahb_lite_mux'],
     'response multiplexer follows the address phase'),
    ('M77', 'axion_ahb_lite_mux.vhd', "else\n                        sel_data <= (others => '0');", "else\n                        null;", ['ahb_lite_mux'],
     'data-phase selection kept after the transfer'),
    # --- axion_avalon_slave_if ---------------------------------------------
    ('M90', 'axion_avalon_slave_if.vhd', "REQ.valid <= request when state = ST_IDLE else '0';",
     "REQ.valid <= request;", AVALON_UP, 'a request is issued again while it is executed'),
    ('M91', 'axion_avalon_slave_if.vhd', "REQ.strb  <= AVS_M2S.byteenable when AVS_M2S.write = '1' else \"0000\";",
     "REQ.strb  <= \"1111\";", AVALON_UP, 'byteenable ignored'),
    ('M92', 'axion_avalon_slave_if.vhd', "                                s2m_r.waitrequest <= '0';\n",
     "", AVALON_UP, 'waitrequest never drops'),
    ('M93', 'axion_avalon_slave_if.vhd', "                                        s2m_r.response <= C_AVALON_RESP_SLVERR;",
     "                                        null;", AVALON_UP, 'read errors are reported as OKAY'),
    ('M94', 'axion_avalon_slave_if.vhd', "                    when ST_RESP =>\n                        s2m_r <= C_AVALON_S2M_INIT;",
     "                    when ST_RESP =>\n                        s2m_r.waitrequest <= '1';", AVALON_UP,
     'readdata and response kept after the transfer'),
    ('M95', 'axion_avalon_slave_if.vhd', "if dropped = '1' or request = '0' then", "if false then", AVALON_UP,
     'response to a withdrawn request is still given'),
    # --- axion_avalon_master_if --------------------------------------------
    ('M96', 'axion_avalon_master_if.vhd', "done <= '1' when state = ST_XFER and AVM_S2M.waitrequest = '0' else '0';",
     "done <= '1' when state = ST_XFER else '0';", AVALON_DN, 'waitrequest ignored'),
    ('M97', 'axion_avalon_master_if.vhd', "RSP.err    <= m2s_r.read and AVM_S2M.response(1);",
     "RSP.err    <= '0';", AVALON_DN, 'read errors not reported'),
    ('M98', 'axion_avalon_master_if.vhd', "m2s_r.address <= REQ.addr(31 downto 2) & \"00\";",
     "m2s_r.address <= REQ.addr;", AVALON_DN, 'address not word aligned'),
    ('M99', 'axion_avalon_master_if.vhd', "                        m2s_r.byteenable <= \"1111\";",
     "                        null;", AVALON_DN, 'byteenable of a read is the previous write strobe'),
    ('M100', 'axion_avalon_master_if.vhd', "                    m2s_r.read  <= '0';\n                    m2s_r.write <= '0';",
     "                    null;", AVALON_DN, 'request kept on the bus after the transfer'),
    # --- axion_wb_slave_if -------------------------------------------------
    ('M101', 'axion_wb_slave_if.vhd', "REQ.valid <= WB_M2S.cyc and WB_M2S.stb when state = ST_IDLE else '0';",
     "REQ.valid <= WB_M2S.stb when state = ST_IDLE else '0';", WB_UP, 'STB without CYC starts a transfer'),
    ('M102', 'axion_wb_slave_if.vhd', "ack_r <= not RSP.err;", "ack_r <= '1';", WB_UP, 'ACK together with ERR'),
    ('M103', 'axion_wb_slave_if.vhd', "REQ.strb  <= WB_M2S.sel when WB_M2S.we = '1' else \"0000\";",
     "REQ.strb  <= \"1111\";", WB_UP, 'SEL ignored'),
    ('M104', 'axion_wb_slave_if.vhd', "'0' when state = ST_IDLE and RSP.ready = '1' else",
     "'0' when RSP.ready = '1' else", ['wishbone_to_axi_lite.pipelined'], 'STALL low while a request is executed'),
    ('M105', 'axion_wb_slave_if.vhd', "if dropped = '1' or WB_M2S.cyc = '0' then", "if false then", WB_UP,
     'response to an aborted cycle'),
    ('M106', 'axion_wb_slave_if.vhd', "                        rdat_r <= (others => '0');\n                        state  <= ST_IDLE;",
     "                        state  <= ST_IDLE;", WB_UP, 'RDAT kept after the acknowledge'),
    # --- axion_wb_master_if ------------------------------------------------
    ('M107', 'axion_wb_master_if.vhd', "done <= '1' when state = ST_XFER and (WB_S2M.ack = '1' or WB_S2M.err = '1') else '0';",
     "done <= '1' when state = ST_XFER and WB_S2M.ack = '1' else '0';", WB_DN, 'ERR does not end the transfer'),
    ('M108', 'axion_wb_master_if.vhd', "if state = ST_XFER and G_PIPELINED and WB_S2M.stall = '0' then",
     "if state = ST_XFER and G_PIPELINED then", ['axi_lite_to_wishbone.pipelined'], 'STALL ignored'),
    ('M109', 'axion_wb_master_if.vhd', "                    m2s_r.cyc <= '0';\n                    m2s_r.stb <= '0';\n                    state     <= ST_IDLE;",
     "                    m2s_r.stb <= '0';\n                    state     <= ST_IDLE;", WB_DN, 'CYC kept after the transfer'),
    ('M110', 'axion_wb_master_if.vhd', "                        m2s_r.sel  <= \"1111\";", "                        null;", WB_DN,
     'SEL of a read is the previous write strobe'),
    ('M111', 'axion_wb_master_if.vhd', "RSP.err    <= WB_S2M.err;", "RSP.err    <= '0';", WB_DN, 'ERR not reported'),
    # --- axion_obi_slave_if ------------------------------------------------
    ('M112', 'axion_obi_slave_if.vhd', "gnt <= RSP.ready when state = ST_IDLE else '0';", "gnt <= RSP.ready;", OBI_UP,
     'gnt while a request is executed'),
    ('M113', 'axion_obi_slave_if.vhd', "err_r    <= RSP.err;", "err_r    <= '0';", OBI_UP, 'err not reported'),
    ('M114', 'axion_obi_slave_if.vhd', "REQ.strb  <= OBI_M2S.be when OBI_M2S.we = '1' else \"0000\";",
     "REQ.strb  <= \"1111\";", OBI_UP, 'be ignored'),
    ('M115', 'axion_obi_slave_if.vhd', "                        rvalid_r <= '0';\n                        err_r    <= '0';",
     "                        err_r    <= '0';", OBI_UP, 'rvalid held for more than one cycle'),
    ('M116', 'axion_obi_slave_if.vhd', "REQ.valid <= OBI_M2S.req when state = ST_IDLE else '0';",
     "REQ.valid <= OBI_M2S.req;", OBI_UP, 'a request is issued again while it is executed'),
    # --- axion_obi_master_if -----------------------------------------------
    ('M117', 'axion_obi_master_if.vhd', "                        if OBI_S2M.gnt = '1' then\n                            m2s_r.req <= '0';",
     "                        if true then\n                            m2s_r.req <= '0';", OBI_DN, 'gnt ignored'),
    ('M118', 'axion_obi_master_if.vhd', "done <= '1' when state = ST_RESP and OBI_S2M.rvalid = '1' else '0';",
     "done <= '1' when state /= ST_IDLE and OBI_S2M.rvalid = '1' else '0';", OBI_DN, 'rvalid before gnt accepted'),
    ('M119', 'axion_obi_master_if.vhd', "RSP.err    <= OBI_S2M.err;", "RSP.err    <= '0';", OBI_DN, 'err not reported'),
    ('M120', 'axion_obi_master_if.vhd', "m2s_r.addr <= REQ.addr(31 downto 2) & \"00\";", "m2s_r.addr <= REQ.addr;", OBI_DN,
     'address not word aligned'),
    ('M121', 'axion_obi_master_if.vhd', "                        m2s_r.be    <= \"1111\";", "                        null;", OBI_DN,
     'be of a read is the previous write strobe'),
    # --- axion_common_pkg --------------------------------------------------
    ('M80', 'axion_common_pkg.vhd', "(unsigned(addr) - unsigned(base)) <= unsigned(size_m1);", "(unsigned(addr) - unsigned(base)) < unsigned(size_m1);",
     ['apb_mux', 'ahb_lite_mux'], 'last address of a range not mapped'),
    ('M81', 'axion_common_pkg.vhd', "if addr_lsb(1) = '1' then\n                v_strb := \"1100\";", "if addr_lsb(0) = '1' then\n                v_strb := \"1100\";",
     AHB_UP, 'halfword lane selected by HADDR[0]'),
    ('M82', 'axion_common_pkg.vhd', "v_prot(0) := hprot(1);      -- privileged", "v_prot(0) := hprot(0);      -- privileged", AHB_UP,
     'HPROT to PROT mapping wrong'),
    ('M83', 'axion_common_pkg.vhd', "v_hprot(0) := not prot(2);  -- data access unless instruction", "v_hprot(0) := prot(2);  -- data access unless instruction",
     AHB_DN, 'PROT to HPROT mapping wrong'),
    ('M84', 'axion_common_pkg.vhd', "return unsigned(addr) >= unsigned(base) and", "return unsigned(addr) > unsigned(base) and",
     ['apb_mux', 'ahb_lite_mux'], 'first address of a range not mapped'),
]


def run_mutant(mutant, python):
    mid, fname, old, new, suites, desc = mutant
    work = OUT / mid
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(ROOT / 'src', work / 'src')
    path = work / 'src' / fname
    text = path.read_text()
    if text.count(old) != 1:
        return mid, 'invalid', f'original text found {text.count(old)} times in {fname}'
    path.write_text(text.replace(old, new))
    cmd = [python, str(ROOT / 'scripts' / 'run_bus_tests.py'), '--python', python, '--src', str(work / 'src'),
           '--build', str(work / 'build'), '--fail-fast', '--timeout', str(SIM_TIMEOUT)]
    for s in suites:
        cmd += ['-s', s]
    res = subprocess.run(cmd, capture_output=True, text=True)
    (work / 'run.log').write_text(res.stdout + res.stderr)
    if res.returncode == 0:
        return mid, 'survived', ''
    killers = [line.split()[1] for line in res.stdout.splitlines()
               if line.strip().startswith('x ') and len(line.split()) > 1]
    # without a failing test the suite itself failed: its reason is in brackets
    reasons = [line[line.index('[') + 1:line.rindex(']')] for line in res.stdout.splitlines()
               if line.startswith('FAIL') and '[' in line and line.rstrip().endswith(']')]
    detail = killers[0].rstrip(':') if killers else (reasons or res.stdout.strip().splitlines() or ['no output'])[-1][:80]
    shutil.rmtree(work / 'build', ignore_errors=True)
    return mid, 'killed', f'{len(killers)} tests, e.g. {detail}' if killers else detail


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-m', '--mutant', action='append', default=[])
    ap.add_argument('-j', '--jobs', type=int, default=4)
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--python', default=sys.executable)
    args = ap.parse_args()
    mutants = [m for m in MUTANTS if not args.mutant or m[0] in args.mutant]
    if args.list:
        for m in mutants:
            print(f'{m[0]}  {m[1]:32s} {m[5]}')
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = {pool.submit(run_mutant, m, args.python): m for m in mutants}
        for fut in concurrent.futures.as_completed(futures):
            m = futures[fut]
            mid, status, detail = fut.result()
            results[mid] = dict(status=status, file=m[1], description=m[5], detail=detail)
            print(f'{status.upper():9s} {mid}  {m[1]:32s} {m[5]}' + (f'   [{detail}]' if detail else ''), flush=True)
    killed = sum(1 for r in results.values() if r['status'] == 'killed')
    bad = sorted(k for k, r in results.items() if r['status'] != 'killed')
    summary = OUT / 'summary.json'
    if args.mutant and summary.exists():
        # a run of selected mutants updates their entries of the last complete run
        merged = json.loads(summary.read_text())['mutants']
        merged.update(results)
        merged = {k: v for k, v in merged.items() if k in {m[0] for m in MUTANTS}}
        summary.write_text(json.dumps(
            dict(total=len(merged), killed=sum(1 for r in merged.values() if r['status'] == 'killed'),
                 mutants=dict(sorted(merged.items()))), indent=1))
    elif not args.mutant:
        summary.write_text(json.dumps(
            dict(total=len(results), killed=killed, mutants=dict(sorted(results.items()))), indent=1))
    print(f'\nMUTANTS={len(results)} KILLED={killed} SURVIVED={len(bad)}' + (f'  ({", ".join(bad)})' if bad else ''))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
