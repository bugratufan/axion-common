"""
tb_axion_common_pkg_cocotb.py

cocotb testbench for the axion_common_pkg SystemVerilog package.

Verifies all 27 requirement items:
  AXION-SV-PKG-001 … AXION-SV-PKG-027

DUT top  : tb_axion_common_pkg_wrap
Simulator: Verilator (via cocotb Makefile.sim)

Copyright (c) 2024 Bugra Tufan
MIT License
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

# ---------------------------------------------------------------------------
# Expected values (mirror of axion_common_pkg.sv)
# ---------------------------------------------------------------------------
C_AXI_DATA_WIDTH = 32
C_AXI_ADDR_WIDTH = 32
C_AXI_STRB_WIDTH = C_AXI_DATA_WIDTH // 8   # 4

C_AXI_RESP_OKAY   = 0b00
C_AXI_RESP_EXOKAY = 0b01
C_AXI_RESP_SLVERR = 0b10
C_AXI_RESP_DECERR = 0b11

# t_axi_lite_m2s packed width
#   awaddr(32) + awvalid(1) + awprot(3) + wdata(32) + wstrb(4) + wvalid(1)
#   + bready(1) + araddr(32) + arvalid(1) + arprot(3) + rready(1) = 111
M2S_WIDTH = 32 + 1 + 3 + 32 + 4 + 1 + 1 + 32 + 1 + 3 + 1   # 111

# t_axi_lite_s2m packed width
#   awready(1) + wready(1) + bresp(2) + bvalid(1) + arready(1)
#   + rdata(32) + rresp(2) + rvalid(1) = 41
S2M_WIDTH = 1 + 1 + 2 + 1 + 1 + 32 + 2 + 1   # 41


# ---------------------------------------------------------------------------
# Shared fixture
# ---------------------------------------------------------------------------
async def _init(dut):
    """Start 100 MHz clock, drive i_resp=0 and wait 2 edges to settle."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.i_resp.value = 0
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)


# ===========================================================================
# Constants
# ===========================================================================

@cocotb.test()
async def test_data_width(dut):
    """AXION-SV-PKG-001: C_AXI_DATA_WIDTH == 32"""
    await _init(dut)
    got = int(dut.o_data_width.value)
    assert got == C_AXI_DATA_WIDTH, \
        f"[FAIL] AXION-SV-PKG-001: expected {C_AXI_DATA_WIDTH}, got {got}"
    dut._log.info("[PASS] AXION-SV-PKG-001: C_AXI_DATA_WIDTH == 32")


@cocotb.test()
async def test_addr_width(dut):
    """AXION-SV-PKG-002: C_AXI_ADDR_WIDTH == 32"""
    await _init(dut)
    got = int(dut.o_addr_width.value)
    assert got == C_AXI_ADDR_WIDTH, \
        f"[FAIL] AXION-SV-PKG-002: expected {C_AXI_ADDR_WIDTH}, got {got}"
    dut._log.info("[PASS] AXION-SV-PKG-002: C_AXI_ADDR_WIDTH == 32")


@cocotb.test()
async def test_strb_width(dut):
    """AXION-SV-PKG-003: C_AXI_STRB_WIDTH == 4"""
    await _init(dut)
    got = int(dut.o_strb_width.value)
    assert got == C_AXI_STRB_WIDTH, \
        f"[FAIL] AXION-SV-PKG-003: expected {C_AXI_STRB_WIDTH}, got {got}"
    dut._log.info("[PASS] AXION-SV-PKG-003: C_AXI_STRB_WIDTH == 4")


@cocotb.test()
async def test_resp_okay(dut):
    """AXION-SV-PKG-004: C_AXI_RESP_OKAY == 2'b00"""
    await _init(dut)
    got = int(dut.o_resp_okay.value)
    assert got == C_AXI_RESP_OKAY, \
        f"[FAIL] AXION-SV-PKG-004: expected {C_AXI_RESP_OKAY}, got {got}"
    dut._log.info("[PASS] AXION-SV-PKG-004: C_AXI_RESP_OKAY == 2'b00")


@cocotb.test()
async def test_resp_exokay(dut):
    """AXION-SV-PKG-005: C_AXI_RESP_EXOKAY == 2'b01"""
    await _init(dut)
    got = int(dut.o_resp_exokay.value)
    assert got == C_AXI_RESP_EXOKAY, \
        f"[FAIL] AXION-SV-PKG-005: expected {C_AXI_RESP_EXOKAY}, got {got}"
    dut._log.info("[PASS] AXION-SV-PKG-005: C_AXI_RESP_EXOKAY == 2'b01")


@cocotb.test()
async def test_resp_slverr(dut):
    """AXION-SV-PKG-006: C_AXI_RESP_SLVERR == 2'b10"""
    await _init(dut)
    got = int(dut.o_resp_slverr.value)
    assert got == C_AXI_RESP_SLVERR, \
        f"[FAIL] AXION-SV-PKG-006: expected {C_AXI_RESP_SLVERR}, got {got}"
    dut._log.info("[PASS] AXION-SV-PKG-006: C_AXI_RESP_SLVERR == 2'b10")


@cocotb.test()
async def test_resp_decerr(dut):
    """AXION-SV-PKG-007: C_AXI_RESP_DECERR == 2'b11"""
    await _init(dut)
    got = int(dut.o_resp_decerr.value)
    assert got == C_AXI_RESP_DECERR, \
        f"[FAIL] AXION-SV-PKG-007: expected {C_AXI_RESP_DECERR}, got {got}"
    dut._log.info("[PASS] AXION-SV-PKG-007: C_AXI_RESP_DECERR == 2'b11")


# ===========================================================================
# Utility functions — f_axi_resp_is_ok
# ===========================================================================

@cocotb.test()
async def test_resp_is_ok_okay(dut):
    """AXION-SV-PKG-008: f_axi_resp_is_ok(OKAY) == 1"""
    await _init(dut)
    dut.i_resp.value = C_AXI_RESP_OKAY
    await RisingEdge(dut.clk)
    assert int(dut.o_resp_is_ok.value) == 1, \
        "[FAIL] AXION-SV-PKG-008: f_axi_resp_is_ok(OKAY) should be 1"
    dut._log.info("[PASS] AXION-SV-PKG-008: f_axi_resp_is_ok(OKAY) == 1")


@cocotb.test()
async def test_resp_is_ok_exokay(dut):
    """AXION-SV-PKG-009: f_axi_resp_is_ok(EXOKAY) == 1"""
    await _init(dut)
    dut.i_resp.value = C_AXI_RESP_EXOKAY
    await RisingEdge(dut.clk)
    assert int(dut.o_resp_is_ok.value) == 1, \
        "[FAIL] AXION-SV-PKG-009: f_axi_resp_is_ok(EXOKAY) should be 1"
    dut._log.info("[PASS] AXION-SV-PKG-009: f_axi_resp_is_ok(EXOKAY) == 1")


@cocotb.test()
async def test_resp_is_ok_slverr(dut):
    """AXION-SV-PKG-010: f_axi_resp_is_ok(SLVERR) == 0"""
    await _init(dut)
    dut.i_resp.value = C_AXI_RESP_SLVERR
    await RisingEdge(dut.clk)
    assert int(dut.o_resp_is_ok.value) == 0, \
        "[FAIL] AXION-SV-PKG-010: f_axi_resp_is_ok(SLVERR) should be 0"
    dut._log.info("[PASS] AXION-SV-PKG-010: f_axi_resp_is_ok(SLVERR) == 0")


@cocotb.test()
async def test_resp_is_ok_decerr(dut):
    """AXION-SV-PKG-011: f_axi_resp_is_ok(DECERR) == 0"""
    await _init(dut)
    dut.i_resp.value = C_AXI_RESP_DECERR
    await RisingEdge(dut.clk)
    assert int(dut.o_resp_is_ok.value) == 0, \
        "[FAIL] AXION-SV-PKG-011: f_axi_resp_is_ok(DECERR) should be 0"
    dut._log.info("[PASS] AXION-SV-PKG-011: f_axi_resp_is_ok(DECERR) == 0")


# ===========================================================================
# Utility functions — f_axi_resp_is_error
# ===========================================================================

@cocotb.test()
async def test_resp_is_error_okay(dut):
    """AXION-SV-PKG-012: f_axi_resp_is_error(OKAY) == 0"""
    await _init(dut)
    dut.i_resp.value = C_AXI_RESP_OKAY
    await RisingEdge(dut.clk)
    assert int(dut.o_resp_is_error.value) == 0, \
        "[FAIL] AXION-SV-PKG-012: f_axi_resp_is_error(OKAY) should be 0"
    dut._log.info("[PASS] AXION-SV-PKG-012: f_axi_resp_is_error(OKAY) == 0")


@cocotb.test()
async def test_resp_is_error_exokay(dut):
    """AXION-SV-PKG-013: f_axi_resp_is_error(EXOKAY) == 0"""
    await _init(dut)
    dut.i_resp.value = C_AXI_RESP_EXOKAY
    await RisingEdge(dut.clk)
    assert int(dut.o_resp_is_error.value) == 0, \
        "[FAIL] AXION-SV-PKG-013: f_axi_resp_is_error(EXOKAY) should be 0"
    dut._log.info("[PASS] AXION-SV-PKG-013: f_axi_resp_is_error(EXOKAY) == 0")


@cocotb.test()
async def test_resp_is_error_slverr(dut):
    """AXION-SV-PKG-014: f_axi_resp_is_error(SLVERR) == 1"""
    await _init(dut)
    dut.i_resp.value = C_AXI_RESP_SLVERR
    await RisingEdge(dut.clk)
    assert int(dut.o_resp_is_error.value) == 1, \
        "[FAIL] AXION-SV-PKG-014: f_axi_resp_is_error(SLVERR) should be 1"
    dut._log.info("[PASS] AXION-SV-PKG-014: f_axi_resp_is_error(SLVERR) == 1")


@cocotb.test()
async def test_resp_is_error_decerr(dut):
    """AXION-SV-PKG-015: f_axi_resp_is_error(DECERR) == 1"""
    await _init(dut)
    dut.i_resp.value = C_AXI_RESP_DECERR
    await RisingEdge(dut.clk)
    assert int(dut.o_resp_is_error.value) == 1, \
        "[FAIL] AXION-SV-PKG-015: f_axi_resp_is_error(DECERR) should be 1"
    dut._log.info("[PASS] AXION-SV-PKG-015: f_axi_resp_is_error(DECERR) == 1")


# ===========================================================================
# Struct metadata
# ===========================================================================

@cocotb.test()
async def test_m2s_struct_width(dut):
    """AXION-SV-PKG-016: $bits(t_axi_lite_m2s) == 111"""
    await _init(dut)
    got = int(dut.o_m2s_width.value)
    assert got == M2S_WIDTH, \
        f"[FAIL] AXION-SV-PKG-016: expected {M2S_WIDTH}, got {got}"
    dut._log.info(f"[PASS] AXION-SV-PKG-016: $bits(t_axi_lite_m2s) == {M2S_WIDTH}")


@cocotb.test()
async def test_s2m_struct_width(dut):
    """AXION-SV-PKG-017: $bits(t_axi_lite_s2m) == 41"""
    await _init(dut)
    got = int(dut.o_s2m_width.value)
    assert got == S2M_WIDTH, \
        f"[FAIL] AXION-SV-PKG-017: expected {S2M_WIDTH}, got {got}"
    dut._log.info(f"[PASS] AXION-SV-PKG-017: $bits(t_axi_lite_s2m) == {S2M_WIDTH}")


# ===========================================================================
# Init constants
# ===========================================================================

@cocotb.test()
async def test_m2s_init_all_zero(dut):
    """AXION-SV-PKG-018: every field of C_AXI_LITE_M2S_INIT is zero"""
    await _init(dut)
    assert len(dut.o_m2s_init) == M2S_WIDTH, \
        "[FAIL] AXION-SV-PKG-018: the wrapper does not expose the whole constant"
    assert int(dut.o_m2s_init.value) == 0, \
        f"[FAIL] AXION-SV-PKG-018: C_AXI_LITE_M2S_INIT = 0x{int(dut.o_m2s_init.value):X}, not zero"
    assert int(dut.o_m2s_awvalid_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-018: M2S_INIT.awvalid not zero"
    assert int(dut.o_m2s_rready_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-018: M2S_INIT.rready not zero"
    dut._log.info("[PASS] AXION-SV-PKG-018: C_AXI_LITE_M2S_INIT fields all zero")


@cocotb.test()
async def test_s2m_init_default(dut):
    """AXION-SV-PKG-019: C_AXI_LITE_S2M_INIT is an idle slave: no READY, no VALID, OKAY responses, zero read data"""
    await _init(dut)
    assert int(dut.o_s2m_awready_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-019: S2M_INIT.awready not zero"
    assert int(dut.o_s2m_wready_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-019: S2M_INIT.wready not zero"
    assert int(dut.o_s2m_arready_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-019: S2M_INIT.arready not zero"
    assert int(dut.o_s2m_rdata_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-019: S2M_INIT.rdata not zero"
    assert int(dut.o_s2m_bvalid_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-019: S2M_INIT.bvalid not zero"
    assert int(dut.o_s2m_rvalid_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-019: S2M_INIT.rvalid not zero"
    assert int(dut.o_s2m_bresp_init.value) == C_AXI_RESP_OKAY, \
        "[FAIL] AXION-SV-PKG-019: S2M_INIT.bresp not OKAY"
    assert int(dut.o_s2m_rresp_init.value) == C_AXI_RESP_OKAY, \
        "[FAIL] AXION-SV-PKG-019: S2M_INIT.rresp not OKAY"
    dut._log.info("[PASS] AXION-SV-PKG-019: C_AXI_LITE_S2M_INIT fields at default")


# ===========================================================================
# APB / AHB-Lite types, constants and helper functions
# ===========================================================================

async def _init_bus(dut):
    """_init plus defined values on the inputs of the APB/AHB helper functions."""
    for name in ('i_hsize', 'i_addr_lsb', 'i_prot', 'i_hprot', 'i_addr', 'i_base', 'i_size_m1'):
        getattr(dut, name).value = 0
    await _init(dut)


def _ref_size_strb(hsize, lsb):
    """Byte lanes of an AHB transfer, written independently of the package."""
    if hsize == 0:
        return 1 << lsb
    if hsize == 1:
        return 0b1100 if lsb >= 2 else 0b0011
    return 0b1111


@cocotb.test()
async def test_apb_constants(dut):
    """AXION-SV-PKG-020: APB data/address/strobe widths are 32/32/4"""
    await _init_bus(dut)
    widths = int(dut.o_apb_widths.value)
    assert (widths >> 16) & 0xFF == 32, "[FAIL] AXION-SV-PKG-020: C_APB_DATA_WIDTH"
    assert (widths >> 8) & 0xFF == 32, "[FAIL] AXION-SV-PKG-020: C_APB_ADDR_WIDTH"
    assert widths & 0xFF == 4, "[FAIL] AXION-SV-PKG-020: C_APB_STRB_WIDTH"
    dut._log.info("[PASS] AXION-SV-PKG-020: APB width constants")


@cocotb.test()
async def test_ahb_encodings(dut):
    """AXION-SV-PKG-021: HTRANS, HSIZE, HBURST, HRESP and default HPROT encodings; AHB data/address widths are 32/32"""
    await _init_bus(dut)
    widths = int(dut.o_ahb_widths.value)
    assert (widths >> 8) & 0xFF == 32, "[FAIL] AXION-SV-PKG-021: C_AHB_DATA_WIDTH"
    assert widths & 0xFF == 32, "[FAIL] AXION-SV-PKG-021: C_AHB_ADDR_WIDTH"
    assert int(dut.o_htrans_codes.value) == 0b11_10_01_00, "[FAIL] AXION-SV-PKG-021: HTRANS"
    assert int(dut.o_hsize_codes.value) == 0b010_001_000, "[FAIL] AXION-SV-PKG-021: HSIZE"
    expected = 0
    for code in range(8):                 # SINGLE=0 ... INCR16=7, each in its own 3 bits
        expected |= code << (3 * code)
    assert int(dut.o_hburst_codes.value) == expected, "[FAIL] AXION-SV-PKG-021: HBURST"
    assert int(dut.o_hresp_codes.value) == 0b10, "[FAIL] AXION-SV-PKG-021: HRESP"
    assert int(dut.o_hprot_default.value) == 0b0011, "[FAIL] AXION-SV-PKG-021: HPROT default"
    dut._log.info("[PASS] AXION-SV-PKG-021: AHB-Lite encodings")


@cocotb.test()
async def test_apb_init(dut):
    """AXION-SV-PKG-022: C_APB_M2S_INIT is idle, C_APB_S2M_INIT is ready without error"""
    await _init_bus(dut)
    assert int(dut.o_apb_m2s_init.value) == 0, "[FAIL] AXION-SV-PKG-022: C_APB_M2S_INIT"
    assert int(dut.o_apb_s2m_pready_init.value) == 1, "[FAIL] AXION-SV-PKG-022: pready"
    assert int(dut.o_apb_s2m_pslverr_init.value) == 0, "[FAIL] AXION-SV-PKG-022: pslverr"
    assert int(dut.o_apb_s2m_prdata_init.value) == 0, "[FAIL] AXION-SV-PKG-022: prdata"
    dut._log.info("[PASS] AXION-SV-PKG-022: APB init constants")


@cocotb.test()
async def test_ahb_init(dut):
    """AXION-SV-PKG-023: C_AHB_LITE_M2S_INIT is an IDLE word transfer, C_AHB_LITE_S2M_INIT is ready/OKAY"""
    await _init_bus(dut)
    assert int(dut.o_ahb_m2s_hsel_init.value) == 0, "[FAIL] AXION-SV-PKG-023: hsel"
    assert int(dut.o_ahb_m2s_htrans_init.value) == 0, "[FAIL] AXION-SV-PKG-023: htrans"
    assert int(dut.o_ahb_m2s_hsize_init.value) == 0b010, "[FAIL] AXION-SV-PKG-023: hsize"
    assert int(dut.o_ahb_m2s_hprot_init.value) == 0b0011, "[FAIL] AXION-SV-PKG-023: hprot"
    assert int(dut.o_ahb_m2s_hready_init.value) == 1, "[FAIL] AXION-SV-PKG-023: hready"
    assert int(dut.o_ahb_m2s_hwrite_init.value) == 0, "[FAIL] AXION-SV-PKG-023: hwrite"
    assert int(dut.o_ahb_m2s_hburst_init.value) == 0b000, "[FAIL] AXION-SV-PKG-023: hburst"
    assert int(dut.o_ahb_m2s_hmastlock_init.value) == 0, "[FAIL] AXION-SV-PKG-023: hmastlock"
    assert int(dut.o_ahb_m2s_haddr_init.value) == 0, "[FAIL] AXION-SV-PKG-023: haddr"
    assert int(dut.o_ahb_m2s_hwdata_init.value) == 0, "[FAIL] AXION-SV-PKG-023: hwdata"
    assert int(dut.o_ahb_s2m_hreadyout_init.value) == 1, "[FAIL] AXION-SV-PKG-023: hreadyout"
    assert int(dut.o_ahb_s2m_hresp_init.value) == 0, "[FAIL] AXION-SV-PKG-023: hresp"
    assert int(dut.o_ahb_s2m_hrdata_init.value) == 0, "[FAIL] AXION-SV-PKG-023: hrdata"
    dut._log.info("[PASS] AXION-SV-PKG-023: AHB-Lite init constants")


@cocotb.test()
async def test_bus_struct_widths(dut):
    """AXION-SV-PKG-024: packed widths of the APB, AHB-Lite and request/response structs"""
    await _init_bus(dut)
    expected = {
        'o_apb_m2s_width': 32 + 1 + 1 + 1 + 32 + 4 + 3,                 # 74
        'o_apb_s2m_width': 32 + 1 + 1,                                  # 34
        'o_ahb_m2s_width': 1 + 32 + 2 + 1 + 3 + 3 + 4 + 1 + 32 + 1,     # 80
        'o_ahb_s2m_width': 32 + 1 + 1,                                  # 34
        'o_req_width': 1 + 1 + 32 + 32 + 4 + 3,                         # 73
        'o_rsp_width': 1 + 1 + 1 + 1 + 32,                              # 36
    }
    for name, width in expected.items():
        got = int(getattr(dut, name).value)
        assert got == width, f"[FAIL] AXION-SV-PKG-024: {name} = {got}, expected {width}"
    assert int(dut.o_req_init.value) == 0 and int(dut.o_rsp_init.value) == 0, \
        "[FAIL] AXION-SV-PKG-024: request/response init constants not zero"
    dut._log.info("[PASS] AXION-SV-PKG-024: struct widths")


@cocotb.test()
async def test_ahb_size_to_strb(dut):
    """AXION-SV-PKG-025: f_ahb_size_to_strb for every HSIZE and address offset"""
    await _init_bus(dut)
    for hsize in range(8):
        for lsb in range(4):
            dut.i_hsize.value = hsize
            dut.i_addr_lsb.value = lsb
            await RisingEdge(dut.clk)
            await RisingEdge(dut.clk)
            got = int(dut.o_size_strb.value)
            assert got == _ref_size_strb(hsize, lsb), \
                f"[FAIL] AXION-SV-PKG-025: hsize={hsize} lsb={lsb}: {got:04b}"
    dut._log.info("[PASS] AXION-SV-PKG-025: f_ahb_size_to_strb")


@cocotb.test()
async def test_prot_conversion(dut):
    """AXION-SV-PKG-026: f_prot_to_hprot and f_hprot_to_prot for every input"""
    await _init_bus(dut)
    for prot in range(8):
        dut.i_prot.value = prot
        await RisingEdge(dut.clk)
        await RisingEdge(dut.clk)
        expected = ((prot & 1) << 1) | (0 if prot & 4 else 1)
        got = int(dut.o_prot_to_hprot.value)
        assert got == expected, f"[FAIL] AXION-SV-PKG-026: prot={prot:03b} -> {got:04b}"
    for hprot in range(16):
        dut.i_hprot.value = hprot
        await RisingEdge(dut.clk)
        await RisingEdge(dut.clk)
        expected = ((hprot >> 1) & 1) | (0 if hprot & 1 else 4)
        got = int(dut.o_hprot_to_prot.value)
        assert got == expected, f"[FAIL] AXION-SV-PKG-026: hprot={hprot:04b} -> {got:03b}"
    dut._log.info("[PASS] AXION-SV-PKG-026: protection conversion")


@cocotb.test()
async def test_addr_in_range(dut):
    """AXION-SV-PKG-027: f_addr_in_range is inclusive at both ends and safe at the top of the address space"""
    await _init_bus(dut)
    cases = [
        # addr,       base,       size-1,     expected
        (0x00001000, 0x00001000, 0x00000FFF, 1),
        (0x00001FFF, 0x00001000, 0x00000FFF, 1),
        (0x00002000, 0x00001000, 0x00000FFF, 0),
        (0x00000FFF, 0x00001000, 0x00000FFF, 0),
        (0x00000000, 0x00000000, 0x00000000, 1),
        (0x00000001, 0x00000000, 0x00000000, 0),
        (0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 1),
        (0x7FFFFFFF, 0x80000000, 0x7FFFFFFF, 0),
        (0xFFFFFFFF, 0xFFFFF000, 0x00000FFF, 1),
        (0x00000000, 0xFFFFF000, 0x00000FFF, 0),
        (0x12345678, 0x00000000, 0xFFFFFFFF, 1),
        # base + size-1 beyond the top of the address space does not wrap
        (0xFFFFFFFF, 0xFFFFF000, 0xFFFFFFFF, 1),
        (0xFFFFF000, 0xFFFFF000, 0xFFFFFFFF, 1),
        (0x00000000, 0xFFFFF000, 0xFFFFFFFF, 0),
        (0xFFFFEFFF, 0xFFFFF000, 0xFFFFFFFF, 0),
    ]
    for addr, base, size_m1, expected in cases:
        dut.i_addr.value = addr
        dut.i_base.value = base
        dut.i_size_m1.value = size_m1
        await RisingEdge(dut.clk)
        await RisingEdge(dut.clk)
        got = int(dut.o_addr_in_range.value)
        assert got == expected, \
            f"[FAIL] AXION-SV-PKG-027: addr=0x{addr:08X} base=0x{base:08X} size-1=0x{size_m1:08X}: {got}"
    dut._log.info("[PASS] AXION-SV-PKG-027: f_addr_in_range")


@cocotb.test()
async def test_avalon_wb_obi_struct_widths(dut):
    """AXION-SV-PKG-028: packed widths of the Avalon-MM, Wishbone and OBI structs and the Avalon-MM response codes"""
    await _init_bus(dut)
    expected = {
        'o_avalon_m2s_width': 32 + 1 + 1 + 32 + 4,          # 70
        'o_avalon_s2m_width': 32 + 1 + 2,                   # 35
        'o_wb_m2s_width': 1 + 1 + 1 + 32 + 32 + 4,          # 71
        'o_wb_s2m_width': 32 + 1 + 1 + 1,                   # 35
        'o_obi_m2s_width': 1 + 32 + 1 + 4 + 32,             # 70
        'o_obi_s2m_width': 1 + 1 + 32 + 1,                  # 35
    }
    for name, width in expected.items():
        got = int(getattr(dut, name).value)
        assert got == width, f"[FAIL] AXION-SV-PKG-028: {name} = {got}, expected {width}"
    assert int(dut.o_avalon_resp_codes.value) == (0b11 << 4) | (0b10 << 2) | 0b00, \
        "[FAIL] AXION-SV-PKG-028: Avalon-MM response codes"
    dut._log.info("[PASS] AXION-SV-PKG-028: Avalon-MM / Wishbone / OBI struct widths")


@cocotb.test()
async def test_avalon_wb_obi_init(dut):
    """AXION-SV-PKG-029: the Avalon-MM, Wishbone and OBI init constants are idle; an idle Avalon-MM agent holds waitrequest"""
    await _init_bus(dut)
    for name in ('o_avalon_m2s_init', 'o_wb_m2s_init', 'o_wb_s2m_init', 'o_obi_m2s_init', 'o_obi_s2m_init'):
        assert int(getattr(dut, name).value) == 0, f"[FAIL] AXION-SV-PKG-029: {name} not zero"
    # t_avalon_s2m = {readdata[31:0], waitrequest, response[1:0]}
    assert int(dut.o_avalon_s2m_init.value) == 0b1_00, "[FAIL] AXION-SV-PKG-029: C_AVALON_S2M_INIT"
    dut._log.info("[PASS] AXION-SV-PKG-029: Avalon-MM / Wishbone / OBI init constants")
