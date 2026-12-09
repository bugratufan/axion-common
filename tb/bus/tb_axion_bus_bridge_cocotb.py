"""
tb_axion_bus_bridge_cocotb.py

Common cocotb test suite for the twelve bus bridges:

    axion_axi_lite_to_apb       axion_axi_lite_to_ahb_lite
    axion_apb_to_axi_lite       axion_apb_to_ahb_lite
    axion_ahb_lite_to_apb       axion_ahb_lite_to_axi_lite
    axion_axi_lite_to_avalon    axion_avalon_to_axi_lite
    axion_axi_lite_to_wishbone  axion_wishbone_to_axi_lite
    axion_axi_lite_to_obi       axion_obi_to_axi_lite

The DUT is selected with $AXION_BRIDGE (e.g. "axi_lite_to_apb"); $AXION_VARIANT
= "apb3" runs the same suite against the APB3 configuration of the bridge
(G_REJECT_PARTIAL_WRITES = true for an APB downstream port, G_USE_PSTRB = false
for an APB upstream port).

Test bench structure:

    master BFM --> [up]  bridge  [dn] --> slave model (memory, wait states,
        |                  |                 errors, garbage on idle outputs)
     up monitor         dn monitor
        \\________ scoreboard ________/

Every upstream operation is checked three ways:
  1. the response seen by the master (error flag, read data),
  2. the exact transfer(s) the bridge produced downstream (address, data,
     byte lanes, protection, order, count),
  3. at the end of each test the slave memory must equal the reference
     memory and neither protocol monitor may have recorded a violation.

Tests are grouped:
  Group 1  - Reset and basic transfers
  Group 2  - Data, address, byte lane and protection transparency
  Group 3  - Slave wait states and error responses
  Group 4  - Back-to-back traffic, idle gaps, latency
  Group 5  - Reset during a transfer
  Group 6  - Upstream protocol specific scenarios (AXI4-Lite / APB / AHB-Lite)
  Group 7  - Downstream protocol specific scenarios
  Group 8  - Randomised stress
"""

import os
import random

import cocotb
from cocotb.triggers import FallingEdge, Timer

from axion_bus_tb import (
    AVALON_DECODEERR, AVALON_SLVERR, WB_PIPELINED, cycles_since,
    AHB_STRBS, ALL_STRBS, AXI_DECERR, AXI_OKAY, AXI_SLVERR, COV, HSIZE_BYTE, HSIZE_HALF, HSIZE_WORD,
    M32, MASTERS, MONITORS, SLAVES, T_SAMPLE_NS, AhbOp, ahb_chunks, default_err,
    hprot_to_prot, mem_default, merge, prot_to_hprot, reset, start_clock, strb_mask, val,
)

BRIDGE = os.environ.get('AXION_BRIDGE', 'axi_lite_to_apb')
VARIANT = os.environ.get('AXION_VARIANT', '')
SEED = int(os.environ.get('AXION_SEED', '1'))
BUS = {'axi_lite': 'axi', 'apb': 'apb', 'ahb_lite': 'ahb', 'avalon': 'avalon', 'wishbone': 'wb', 'obi': 'obi'}
UP, DN = (BUS[x] for x in BRIDGE.split('_to_'))
# protocols without protection bits: requests from them carry prot = 0,
# and prot is not checked on them downstream
NO_PROT = ('avalon', 'wb', 'obi')
# Avalon-MM has no write response: write errors are neither reported by an
# Avalon-MM slave nor to an Avalon-MM master
WRITE_ERRS = 'avalon' not in (UP, DN)
APB3 = VARIANT == 'apb3'
# APB3 downstream: partial writes are rejected by the bridge
REJECT_PARTIAL = APB3 and DN == 'apb'
# APB3 upstream: PSTRB is ignored
IGNORE_PSTRB = APB3 and UP == 'apb'

COV.declare('scenario.up_strb', [f'{s:04b}' for s in (AHB_STRBS if UP == 'ahb' else ALL_STRBS)])
COV.declare('scenario.result', ['w/ok', 'w/err', 'r/ok', 'r/err'] if WRITE_ERRS else ['w/ok', 'r/ok', 'r/err'])
COV.declare('scenario.prot', [str(p) for p in range(8)])
COV.declare('scenario.reset_during', ['idle', 'transfer'])
# byte-lane patterns that can appear downstream in this configuration
if REJECT_PARTIAL or IGNORE_PSTRB:
    _DN_STRBS = [0xF]
else:
    _DN_STRBS = list(AHB_STRBS) if UP == 'ahb' else ALL_STRBS
if DN == 'apb':
    COV.declare('dn.slave.apb_pstrb', [f'{s:04b}' for s in _DN_STRBS])
elif DN == 'axi':
    COV.declare('dn.slave.axi_wstrb', [f'{s:04b}' for s in _DN_STRBS])
elif DN in NO_PROT:
    pass        # the slave models declare their own byte-lane bins
else:
    COV.declare('dn.slave.ahb_size_offs',
                ['word@0'] if IGNORE_PSTRB else
                ['byte@0', 'byte@1', 'byte@2', 'byte@3', 'half@0', 'half@2', 'word@0'])


class Op:
    """An upstream operation and everything that is expected from it."""

    def __init__(self, kind, addr, data=0, strb=0xF, prot=0, **kw):
        self.kind, self.addr, self.data, self.strb, self.prot = kind, addr & M32, data & M32, strb, prot
        self.kw = kw              # BFM specific arguments (delays)
        self.exp_err = False
        self.exp_data = 0
        self.exp_dn = []


class BridgeTB:
    def __init__(self, dut):
        self.dut = dut
        start_clock(dut)
        self.m = MASTERS[UP](dut, 'up')
        self.sl = SLAVES[DN](dut, 'dn')
        self.up_mon = MONITORS[UP](dut, 'up', 'dut_slave')
        self.dn_mon = MONITORS[DN](dut, 'dn', 'dut_master')
        if not WRITE_ERRS:
            # Avalon-MM on one side: no write ever ends with an error
            for group, b in ((f'{self.up_mon.name}.axi.bresp', 'error'),
                             (f'{self.dn_mon.name}.axi.bresp', 'error')):
                COV.groups.get(group, {}).pop(b, None)
        self.ref = {}
        self.err_fn = default_err
        self.rng = random.Random(f'{BRIDGE}-{VARIANT}-{SEED}')

    async def start(self):
        await reset(self.dut)

    # -- reference model ------------------------------------------------------
    def ref_read(self, addr):
        return self.ref.get(addr & ~3 & M32, mem_default(addr))

    def expect(self, op):
        """Fill in the expected response and downstream transfers of `op`."""
        aligned = op.addr & ~3 & M32
        if UP == 'ahb':
            prot_dn = hprot_to_prot(prot_to_hprot(op.prot))   # HPROT carries 2 of the 3 bits
        elif UP in NO_PROT:
            prot_dn = 0
        else:
            prot_dn = op.prot
        if DN in NO_PROT:
            prot_dn = None                                    # not carried downstream
        hprot_dn = prot_to_hprot(prot_dn) if prot_dn is not None else None
        strb = 0xF if (IGNORE_PSTRB and op.kind == 'w') else op.strb
        op.exp_dn = []
        op.exp_err = False
        op.exp_data = 0
        if op.kind == 'r':
            err = self.err_fn(aligned, False)
            if DN == 'ahb':
                op.exp_dn.append(dict(kind='r', addr=aligned, size=HSIZE_WORD, hprot=hprot_dn, err=err))
            else:
                op.exp_dn.append(dict(kind='r', addr=aligned, prot=prot_dn, err=err))
            op.exp_err = err
            op.exp_data = 0 if err else self.ref_read(aligned)
            return
        if REJECT_PARTIAL and strb != 0xF:
            op.exp_err = True
            return
        if DN == 'ahb':
            for size, offs, lanes in ahb_chunks(strb):
                err = self.err_fn(aligned | offs, True)
                op.exp_dn.append(dict(kind='w', addr=aligned | offs, size=size, hprot=hprot_dn,
                                      err=err, data=op.data, lanes=lanes))
                if err:
                    op.exp_err = True
                    break
                self.ref[aligned] = merge(self.ref_read(aligned), op.data, lanes)
        else:
            # an Avalon-MM slave cannot refuse a write
            err = self.err_fn(aligned, True) and DN != 'avalon'
            op.exp_dn.append(dict(kind='w', addr=aligned, prot=prot_dn, err=err, data=op.data,
                                  lanes=strb, strb=strb))
            # an Avalon-MM master is not told about a failed write
            op.exp_err = err and UP != 'avalon'
            if not err:
                self.ref[aligned] = merge(self.ref_read(aligned), op.data, strb)

    def check_dn(self, ops):
        """The downstream log must hold exactly the expected transfers, in order."""
        log = self.sl.take_log()
        expected = [(op, e) for op in ops for e in op.exp_dn]
        assert len(log) == len(expected), \
            f'downstream saw {len(log)} transfers, expected {len(expected)}: ' \
            f'{[(e["kind"], hex(e["addr"])) for e in log]}'
        for got, (op, exp) in zip(log, expected):
            what = f'{exp["kind"]} 0x{exp["addr"]:08X} (upstream {op.kind} 0x{op.addr:08X} strb {op.strb:04b})'
            assert got['kind'] == exp['kind'], f'{what}: direction {got["kind"]}'
            assert got['addr'] == exp['addr'], f'{what}: downstream address 0x{got["addr"]:08X}'
            assert got['err'] == exp['err'], f'{what}: slave error flag {got["err"]}'
            if 'size' in exp:
                assert got['size'] == exp['size'], f'{what}: HSIZE {got["size"]}, expected {exp["size"]}'
                assert got['hprot'] == exp['hprot'], f'{what}: HPROT {got["hprot"]:04b}, expected {exp["hprot"]:04b}'
                assert got['burst'] == 0, f'{what}: HBURST {got["burst"]}'
            elif exp['prot'] is not None:
                assert got['prot'] == exp['prot'], f'{what}: PROT {got["prot"]:03b}, expected {exp["prot"]:03b}'
            if exp['kind'] == 'w':
                mask = strb_mask(exp['lanes'])
                assert got['data'] & mask == exp['data'] & mask, \
                    f'{what}: write data 0x{got["data"]:08X}, expected 0x{exp["data"]:08X} (lanes {exp["lanes"]:04b})'
                if 'strb' in exp:
                    assert got['strb'] == exp['strb'], f'{what}: strobe {got["strb"]:04b}, expected {exp["strb"]:04b}'
            elif 'strb' not in exp and 'size' not in exp and DN == 'apb':
                assert got['strb'] == 0, f'{what}: PSTRB {got["strb"]:04b} during a read'

    def check_result(self, op, data, err):
        what = f'{op.kind} 0x{op.addr:08X} strb {op.strb:04b}'
        assert err == op.exp_err, f'{what}: error response {err}, expected {op.exp_err}'
        if op.kind == 'r':
            assert data == op.exp_data, f'{what}: read 0x{data:08X}, expected 0x{op.exp_data:08X}'
        COV.hit('scenario.result', f'{op.kind}/{"err" if err else "ok"}')
        COV.hit('scenario.prot', op.prot)
        if op.kind == 'w':
            COV.hit('scenario.up_strb', f'{op.strb:04b}')

    def check_axi_resp(self, op):
        """
        AXI4-Lite upstream, after the BFM completed `op`: the response code is
        OKAY, or SLVERR for every error (also for a DECERR of the slave).
        """
        if UP != 'axi':
            return
        resp = self.m.last_bresp if op.kind == 'w' else self.m.last_rresp
        exp = AXI_SLVERR if op.exp_err else AXI_OKAY
        assert resp == exp, f'{op.kind} 0x{op.addr:08X}: {"B" if op.kind == "w" else "R"}RESP {resp}, expected {exp}'

    # -- operations -----------------------------------------------------------
    async def write(self, addr, data, strb=0xF, prot=0, **kw):
        op = Op('w', addr, data, strb, prot, **kw)
        self.expect(op)
        err = await self.m.write(addr, data, strb, prot, **kw)
        self.check_result(op, 0, err)
        self.check_axi_resp(op)
        self.check_dn([op])
        return err

    async def read(self, addr, prot=0, **kw):
        op = Op('r', addr, prot=prot, **kw)
        self.expect(op)
        data, err = await self.m.read(addr, prot, **kw)
        self.check_result(op, data, err)
        self.check_axi_resp(op)
        self.check_dn([op])
        return data, err

    async def sequence(self, ops):
        """
        Runs `ops` with no idle cycles in between (AHB-Lite: fully pipelined)
        and checks all responses and the downstream transfer order.
        """
        for op in ops:
            self.expect(op)
        if UP == 'ahb':
            ahb_ops = []
            for op in ops:
                size, offs = AHB_STRBS[op.strb] if op.kind == 'w' else (HSIZE_WORD, 0)
                ahb_ops.append(AhbOp(op.kind, (op.addr & ~3) | offs if op.kind == 'w' else op.addr,
                                     op.data, size, prot_to_hprot(op.prot)))
            results = await self.m.run(ahb_ops)
            for op, (data, err) in zip(ops, results):
                self.check_result(op, data, err)
        else:
            for op in ops:
                if op.kind == 'w':
                    err = await self.m.write(op.addr, op.data, op.strb, op.prot, **op.kw)
                    self.check_result(op, 0, err)
                else:
                    data, err = await self.m.read(op.addr, op.prot, **op.kw)
                    self.check_result(op, data, err)
                self.check_axi_resp(op)
        self.check_dn(ops)

    def random_op(self, addrs, p_write=0.5, strbs=None, errors=False):
        rng = self.rng
        addr = rng.choice(addrs)
        if errors and rng.random() < 0.15:
            addr = (addr & 0xFFFF0FFF) | (rng.choice([0xC, 0xD, 0xE]) << 12)
        if UP != 'ahb':
            addr |= rng.randrange(4)          # unaligned addresses must be word aligned
        if rng.random() < p_write:
            strb = rng.choice(strbs or self.legal_strbs)
            return Op('w', addr, rng.getrandbits(32), strb, rng.randrange(8))
        return Op('r', addr, prot=rng.randrange(8))

    @property
    def legal_strbs(self):
        return list(AHB_STRBS) if UP == 'ahb' else ALL_STRBS

    # -- end of test ----------------------------------------------------------
    def finish(self):
        violations = (self.up_mon.violations + self.dn_mon.violations + self.sl.violations)
        assert not violations, f'{len(violations)} protocol violation(s):\n  ' + '\n  '.join(violations[:20])
        assert self.sl.log == [], f'unchecked downstream transfers: {self.sl.log}'
        mem = {a: v for a, v in self.sl.mem.items() if v != mem_default(a)}
        ref = {a: v for a, v in self.ref.items() if v != mem_default(a)}
        assert mem == ref, 'slave memory differs from the reference model: ' \
            f'{sorted((hex(a), hex(mem.get(a, 0)), hex(ref.get(a, 0))) for a in set(mem) ^ set(ref) | {a for a in mem if mem[a] != ref.get(a)})[:8]}'
        COV.save()


async def setup(dut, waits=None):
    tb = BridgeTB(dut)
    if waits == 'random':
        tb.sl.random_waits()
    elif waits is not None:
        tb.sl.fixed_waits(waits)
    await tb.start()
    return tb


ADDRS = [0x00000000, 0x00000004, 0x00000100, 0x00001FFC, 0x00020000, 0x40000000,
         0x7FFFFFFC, 0x80000000, 0xDEAD0BEC, 0xFFFF0FFC]


def dn_idle(dut):
    """True when the bridge drives nothing on its downstream port."""
    if DN == 'axi':
        return not (val(dut.dn_awvalid) or val(dut.dn_wvalid) or val(dut.dn_arvalid)
                    or val(dut.dn_bready) or val(dut.dn_rready))
    if DN == 'apb':
        return not (val(dut.dn_psel) or val(dut.dn_penable))
    if DN == 'avalon':
        return not (val(dut.dn_read) or val(dut.dn_write))
    if DN == 'wb':
        return not (val(dut.dn_cyc) or val(dut.dn_stb))
    if DN == 'obi':
        return not val(dut.dn_req)
    return val(dut.dn_htrans) == 0


def up_idle(dut):
    """True when the bridge shows its idle response on the upstream port."""
    if UP == 'axi':
        return not (val(dut.up_bvalid) or val(dut.up_rvalid))
    if UP == 'apb':
        return not (val(dut.up_pready) or val(dut.up_pslverr))
    if UP == 'avalon':
        return val(dut.up_waitrequest) == 1 and val(dut.up_response) == 0
    if UP == 'wb':
        return not (val(dut.up_ack) or val(dut.up_err))
    if UP == 'obi':
        return not (val(dut.up_rvalid) or val(dut.up_err))
    return val(dut.up_hreadyout) == 1 and val(dut.up_hresp) == 0


# =============================================================================
# Group 1 - Reset and basic transfers
# =============================================================================
@cocotb.test()
async def test_bridge_001_reset_state(dut):
    """BRIDGE-001: after reset both ports are idle and stay idle without a request"""
    tb = await setup(dut)
    for _ in range(30):
        await Timer(T_SAMPLE_NS, 'ns')
        assert dn_idle(dut), 'downstream port active without a request'
        assert up_idle(dut), 'upstream port not idle after reset'
        if UP == 'axi':
            assert val(dut.up_awready) == 1 and val(dut.up_wready) == 1 and val(dut.up_arready) == 1
        await FallingEdge(dut.i_clk)
    COV.hit('scenario.reset_during', 'idle')
    tb.finish()


@cocotb.test()
async def test_bridge_002_outputs_idle_during_reset(dut):
    """BRIDGE-001: while reset is asserted no request and no response is driven"""
    tb = BridgeTB(dut)
    await FallingEdge(dut.i_clk)
    dut.i_rst_n.value = 0
    await FallingEdge(dut.i_clk)
    await FallingEdge(dut.i_clk)
    for _ in range(5):
        await Timer(T_SAMPLE_NS, 'ns')
        assert dn_idle(dut) and up_idle(dut)
        await FallingEdge(dut.i_clk)
    dut.i_rst_n.value = 1
    await FallingEdge(dut.i_clk)
    await tb.write(0x10, 0x12345678)
    tb.finish()


@cocotb.test()
async def test_bridge_003_single_write_read(dut):
    """BRIDGE-002/003: a write reaches the slave and reads back through the bridge"""
    tb = await setup(dut)
    assert not await tb.write(0x00000040, 0xCAFEF00D)
    data, err = await tb.read(0x00000040)
    assert (data, err) == (0xCAFEF00D, False)
    tb.finish()


@cocotb.test()
async def test_bridge_004_read_unwritten(dut):
    """BRIDGE-003: read data comes from the slave, not from bridge state"""
    tb = await setup(dut)
    for addr in ADDRS:
        data, _ = await tb.read(addr)
        assert data == mem_default(addr)
    tb.finish()


@cocotb.test()
async def test_bridge_005_clean_slave_outputs(dut):
    """BRIDGE-002/003: transfers also work with a slave that drives defined idle values"""
    tb = await setup(dut)
    tb.sl.garbage_idle = False
    for i, addr in enumerate(ADDRS):
        await tb.write(addr, 0x01010101 * (i + 1))
    for addr in ADDRS:
        await tb.read(addr)
    tb.finish()


# =============================================================================
# Group 2 - Transparency
# =============================================================================
@cocotb.test()
async def test_bridge_010_data_patterns(dut):
    """BRIDGE-004: every data bit is transported in both directions"""
    tb = await setup(dut)
    patterns = [0x00000000, 0xFFFFFFFF, 0xAAAAAAAA, 0x55555555, 0x0F0F0F0F, 0xF0F0F0F0,
                0x00FF00FF, 0xFF00FF00, 0x0000FFFF, 0xFFFF0000, 0x01234567, 0x89ABCDEF]
    patterns += [1 << b for b in range(32)] + [~(1 << b) & M32 for b in range(32)]
    for i, pat in enumerate(patterns):
        addr = 0x200 + 4 * (i % 8)
        await tb.write(addr, pat)
        data, _ = await tb.read(addr)
        assert data == pat
    tb.finish()


@cocotb.test()
async def test_bridge_011_address_bits(dut):
    """BRIDGE-005: every address bit reaches the slave"""
    tb = await setup(dut)
    for bit in range(2, 32):
        if bit in (12, 13, 14, 15):
            continue              # bits 12..15 select the error regions of the slave model
        addr = 1 << bit
        await tb.write(addr, 0xA0000000 | bit)
        await tb.write(~addr & 0xFFFF0FFC, 0xB0000000 | bit)
    for bit in range(2, 32):
        if bit in (12, 13, 14, 15):
            continue
        assert (await tb.read(1 << bit))[0] == 0xA0000000 | bit
    # the bits used by the error map, with errors switched off
    tb.err_fn = tb.sl.err_fn = lambda addr, write: False
    for bit in (12, 13, 14, 15):
        await tb.write(1 << bit, 0xC0000000 | bit)
        assert (await tb.read(1 << bit))[0] == 0xC0000000 | bit
    tb.finish()


@cocotb.test()
async def test_bridge_012_word_alignment(dut):
    """BRIDGE-006: the downstream address is word aligned (byte lanes carry the offset)"""
    tb = await setup(dut)
    if UP == 'ahb':
        # HADDR[1:0] select the lane together with HSIZE; reads at any offset return the word
        await tb.write(0x300, 0x11223344)
        for offs in range(4):
            ops = [AhbOp('r', 0x300 + offs, size=HSIZE_BYTE)]
            op = Op('r', 0x300 + offs)
            tb.expect(op)
            (data, err), = await tb.m.run(ops)
            tb.check_result(op, data, err)
            tb.check_dn([op])
    else:
        for offs in range(4):
            await tb.write(0x300 + offs, 0x11223300 + offs)
            data, _ = await tb.read(0x300 + (3 - offs))
            assert data == 0x11223300 + offs
    tb.finish()


@cocotb.test()
async def test_bridge_013_byte_lanes(dut):
    """BRIDGE-007: every byte-lane pattern writes exactly the selected bytes"""
    tb = await setup(dut)
    for n, strb in enumerate(tb.legal_strbs):
        addr = 0x400 + 4 * n
        await tb.write(addr, 0xFFFFFFFF)
        await tb.write(addr, 0x00000000)
        await tb.write(addr, 0xA1B2C3D4, strb=strb)
        data, _ = await tb.read(addr)
        if REJECT_PARTIAL and strb != 0xF:
            assert data == 0
        elif IGNORE_PSTRB:
            assert data == 0xA1B2C3D4
        else:
            assert data == 0xA1B2C3D4 & strb_mask(strb), f'strb {strb:04b}: 0x{data:08X}'
        # the neighbouring bytes of a set word must survive too
        await tb.write(addr, 0xFFFFFFFF)
        await tb.write(addr, 0x5A6B7C8D, strb=strb)
        await tb.read(addr)
    tb.finish()


@cocotb.test()
async def test_bridge_014_byte_lanes_with_waits(dut):
    """BRIDGE-007: byte-lane handling is independent of slave wait states"""
    tb = await setup(dut, waits='random')
    for _ in range(3):
        for strb in tb.legal_strbs:
            addr = 0x500 + 4 * tb.rng.randrange(8)
            await tb.write(addr, tb.rng.getrandbits(32), strb=strb)
            await tb.read(addr)
    tb.finish()


@cocotb.test()
async def test_bridge_015_protection_bits(dut):
    """BRIDGE-008: protection information is forwarded for reads and writes"""
    tb = await setup(dut)
    for prot in range(8):
        await tb.write(0x600, 0x600 + prot, prot=prot)
        await tb.read(0x600, prot=prot)
    if UP == 'ahb':
        # HPROT[1:0] are forwarded; HPROT[3:2] (bufferable, cacheable) have no
        # counterpart and AHB-Lite has no security bit: non-secure is 0
        for hprot in range(16):
            prot = (4 if not hprot & 1 else 0) | ((hprot >> 1) & 1)
            for kind in ('w', 'r'):
                op = Op(kind, 0x604, 0x60400000 + hprot, prot=prot)
                tb.expect(op)
                (data, err), = await tb.m.run([AhbOp(kind, op.addr, op.data, hprot=hprot)])
                tb.check_result(op, data, err)
                assert len(tb.sl.log) == 1, tb.sl.log
                got = tb.sl.log[0]['prot']
                assert got == prot, f'HPROT {hprot:04b}: downstream PROT {got:03b}, expected {prot:03b}'
                assert got & 2 == 0, f'HPROT {hprot:04b}: downstream non-secure bit is set'
                tb.check_dn([op])
    tb.finish()


# =============================================================================
# Group 3 - Wait states and errors
# =============================================================================
# Error codes the downstream slave answers with: an AXI4-Lite slave has two
DN_ERR_RESPS = ((AXI_SLVERR, AXI_DECERR) if DN == 'axi' else
                (AVALON_SLVERR, AVALON_DECODEERR) if DN == 'avalon' else (None,))


@cocotb.test()
async def test_bridge_020_slave_wait_states(dut):
    """BRIDGE-009: the bridge waits for the slave, for every number of wait states"""
    tb = await setup(dut)
    for waits in list(range(0, 13)) + [20, 33]:
        tb.sl.fixed_waits(waits)
        await tb.write(0x700, 0x70000000 + waits)
        data, _ = await tb.read(0x700)
        assert data == 0x70000000 + waits
    tb.finish()


@cocotb.test()
async def test_bridge_021_very_slow_slave(dut):
    """BRIDGE-009: there is no timeout - a transfer may take hundreds of cycles"""
    tb = await setup(dut, waits=400)
    await tb.write(0x704, 0x51075107)
    data, _ = await tb.read(0x704)
    assert data == 0x51075107
    tb.finish()


@cocotb.test()
async def test_bridge_022_write_error(dut):
    """BRIDGE-010: a slave write error is reported upstream and changes nothing"""
    tb = await setup(dut)
    for err_resp in DN_ERR_RESPS:
        if err_resp is not None:
            tb.sl.err_resp = err_resp
        for addr in (0x0000E000, 0x0000D010, 0x1234E0FC):
            assert await tb.write(addr, 0xBADBAD00) == WRITE_ERRS
            if UP == 'axi' and WRITE_ERRS:
                assert tb.m.last_bresp == AXI_SLVERR, f'BRESP {tb.m.last_bresp} for a failed write'
        # write-only error region still reads fine
        await tb.read(0x0000D010)
        assert not await tb.write(0x0000A000, 0x600D600D)
        if UP == 'axi':
            assert tb.m.last_bresp == AXI_OKAY, f'BRESP {tb.m.last_bresp} for a good write'
        assert (await tb.read(0x0000A000))[0] == 0x600D600D
    tb.finish()


@cocotb.test()
async def test_bridge_023_read_error(dut):
    """BRIDGE-011: a slave read error is reported upstream with zero read data"""
    tb = await setup(dut)
    for err_resp in DN_ERR_RESPS:
        if err_resp is not None:
            tb.sl.err_resp = err_resp
        for addr in (0x0000E000, 0x0000C020, 0xFFFFC0FC):
            data, err = await tb.read(addr)
            assert err and data == 0
            if UP == 'axi':
                assert tb.m.last_rresp == AXI_SLVERR, f'RRESP {tb.m.last_rresp} for a failed read'
        # read-only error region is writable
        assert not await tb.write(0x0000C020, 0x1)
        data, err = await tb.read(0x0000A000)
        assert not err
        if UP == 'axi':
            assert tb.m.last_rresp == AXI_OKAY, f'RRESP {tb.m.last_rresp} for a good read'
    tb.finish()


@cocotb.test()
async def test_bridge_024_errors_with_waits(dut):
    """BRIDGE-010/011: error responses after wait states"""
    tb = await setup(dut)
    for err_resp in DN_ERR_RESPS:
        if err_resp is not None:
            tb.sl.err_resp = err_resp
        for waits in (0, 1, 2, 5, 9):
            tb.sl.fixed_waits(waits)
            assert await tb.write(0x0000E000 + 4 * waits, waits) == WRITE_ERRS
            if UP == 'axi' and WRITE_ERRS:
                assert tb.m.last_bresp == AXI_SLVERR, f'BRESP {tb.m.last_bresp} for a failed write'
            data, err = await tb.read(0x0000E000 + 4 * waits)
            assert err and data == 0
            if UP == 'axi':
                assert tb.m.last_rresp == AXI_SLVERR, f'RRESP {tb.m.last_rresp} for a failed read'
            assert not await tb.write(0x800, waits)
            assert (await tb.read(0x800))[0] == waits
            if UP == 'axi':
                assert (tb.m.last_bresp, tb.m.last_rresp) == (AXI_OKAY, AXI_OKAY)
    tb.finish()


@cocotb.test()
async def test_bridge_025_error_does_not_stick(dut):
    """BRIDGE-012: an error has no effect on the following transfers"""
    tb = await setup(dut)
    ops = []
    for i in range(12):
        ops.append(Op('w', 0x0000E000 + 4 * i, i))
        ops.append(Op('w', 0x900 + 4 * i, 0x900 + i))
        ops.append(Op('r', 0x0000C000 + 4 * i))
        ops.append(Op('r', 0x900 + 4 * i))
    await tb.sequence(ops)
    tb.finish()


# =============================================================================
# Group 4 - Traffic shapes
# =============================================================================
@cocotb.test()
async def test_bridge_030_back_to_back(dut):
    """BRIDGE-013: back-to-back transfers are executed in order, none lost or repeated"""
    tb = await setup(dut)
    ops = [Op('w', 0xA00 + 4 * i, 0xA0A00000 + i) for i in range(16)]
    ops += [Op('r', 0xA00 + 4 * i) for i in range(16)]
    ops += [tb.random_op([0xA00 + 4 * i for i in range(16)]) for _ in range(60)]
    await tb.sequence(ops)
    tb.finish()


@cocotb.test()
async def test_bridge_031_back_to_back_with_waits(dut):
    """BRIDGE-013: back-to-back transfers with random slave wait states"""
    tb = await setup(dut, waits='random')
    await tb.sequence([tb.random_op([0xB00 + 4 * i for i in range(8)]) for _ in range(120)])
    tb.finish()


@cocotb.test()
async def test_bridge_032_write_then_read_same_address(dut):
    """BRIDGE-013: a read directly after a write returns the new value"""
    tb = await setup(dut)
    ops = []
    for i in range(24):
        ops += [Op('w', 0xC00, 0xC0000000 + i), Op('r', 0xC00)]
    await tb.sequence(ops)
    tb.finish()


@cocotb.test()
async def test_bridge_033_idle_gaps(dut):
    """BRIDGE-013: random idle time between transfers"""
    tb = await setup(dut, waits='random')
    for _ in range(60):
        await tb.sequence([tb.random_op([0xD00 + 4 * i for i in range(8)])])
        await tb.m.idle(tb.rng.choice([0, 0, 1, 2, 3, 7]))
    tb.finish()


@cocotb.test()
async def test_bridge_034_no_spurious_downstream_activity(dut):
    """BRIDGE-014: exactly one downstream transfer per upstream transfer, idle in between"""
    tb = await setup(dut)
    for i in range(10):
        before = tb.dn_mon.transfers
        await tb.write(0x100 + 4 * i, i)
        assert tb.dn_mon.transfers == before + 1
        before = tb.dn_mon.transfers
        await tb.read(0x100 + 4 * i)
        assert tb.dn_mon.transfers == before + 1
        for _ in range(6):
            await Timer(T_SAMPLE_NS, 'ns')
            assert dn_idle(dut), 'downstream port active after the transfer completed'
            await FallingEdge(dut.i_clk)
    tb.finish()


@cocotb.test()
async def test_bridge_035_latency_is_deterministic(dut):
    """BRIDGE-015: with a zero wait-state slave every transfer takes the same number of cycles"""
    tb = await setup(dut)
    durations = {'w': set(), 'r': set()}
    for i in range(8):
        await tb.m.idle(2)
        t0 = cocotb.utils.get_sim_time('ns')
        await tb.write(0x140 + 4 * i, i)
        durations['w'].add(cycles_since(t0))
        await tb.m.idle(2)
        t0 = cocotb.utils.get_sim_time('ns')
        await tb.read(0x140 + 4 * i)
        durations['r'].add(cycles_since(t0))
    dut._log.info(f'{BRIDGE}: write {sorted(durations["w"])} cycles, read {sorted(durations["r"])} cycles')
    assert len(durations['w']) == 1 and len(durations['r']) == 1, durations
    tb.finish()


# Clock cycles of one transfer as the upstream master sees it, with a zero
# wait-state slave: (write, read). A bridge registers the request once on its
# way down and the response once on its way up; the rest is the minimum of the
# two protocols. An AHB-Lite write is one cycle longer than a read because its
# data only arrives in the data phase.
#
# Avalon-MM and classic Wishbone are one cycle shorter than APB downstream:
# a zero wait-state slave answers in the first cycle of the transfer, APB
# always needs a setup and an access phase. Pipelined Wishbone and OBI need
# a request phase and a response phase.
LATENCY = {'axi_lite_to_apb': (4, 4), 'axi_lite_to_ahb_lite': (4, 4),
           'apb_to_axi_lite': (4, 4), 'apb_to_ahb_lite': (4, 4),
           'ahb_lite_to_apb': (5, 4), 'ahb_lite_to_axi_lite': (5, 4),
           'axi_lite_to_avalon': (3, 3), 'axi_lite_to_wishbone': (3, 3),
           'axi_lite_to_wishbone.pipelined': (4, 4), 'axi_lite_to_obi': (4, 4),
           'avalon_to_axi_lite': (4, 4), 'wishbone_to_axi_lite': (4, 4),
           'wishbone_to_axi_lite.pipelined': (4, 4), 'obi_to_axi_lite': (4, 4)}
# Clock cycles per transfer of a long back-to-back sequence: (writes, reads)
PERIOD = {'axi_lite_to_apb': (3, 3), 'axi_lite_to_ahb_lite': (3, 3),
          'apb_to_axi_lite': (4, 4), 'apb_to_ahb_lite': (4, 4),
          'ahb_lite_to_apb': (4, 3), 'ahb_lite_to_axi_lite': (4, 3),
          'axi_lite_to_avalon': (2, 2), 'axi_lite_to_wishbone': (2, 2),
          'axi_lite_to_wishbone.pipelined': (3, 3), 'axi_lite_to_obi': (3, 3),
          'avalon_to_axi_lite': (4, 4), 'wishbone_to_axi_lite': (4, 4),
          'wishbone_to_axi_lite.pipelined': (4, 4), 'obi_to_axi_lite': (4, 4)}
# key of the configuration in LATENCY / PERIOD
TIMING_KEY = BRIDGE + ('.pipelined' if VARIANT == 'pipelined' else '')


@cocotb.test()
async def test_bridge_036_latency(dut):
    """BRIDGE-019: a bridge adds one register stage per direction - a transfer takes the documented number of cycles"""
    tb = await setup(dut)
    for i in range(6):
        await tb.m.idle(i % 3)
        t0 = cocotb.utils.get_sim_time('ns')
        await tb.write(0x180 + 4 * i, ~i)
        w = cycles_since(t0)
        await tb.m.idle(i % 2)
        t0 = cocotb.utils.get_sim_time('ns')
        await tb.read(0x180 + 4 * i)
        r = cycles_since(t0)
        dut._log.info(f'{BRIDGE}: latency write {w} / read {r} cycles')
        assert (w, r) == LATENCY[TIMING_KEY], f'write {w} / read {r} cycles, expected {LATENCY[TIMING_KEY]}'
    tb.finish()


async def axi_saturate(tb, ops):
    """
    AXI4-Lite master at full speed: every request channel offers the next
    request as soon as the previous one was accepted, without waiting for the
    responses, and BREADY/RREADY are always high.
    """
    s = tb.m.s
    kind = ops[0].kind
    for op in ops:
        tb.expect(op)

    async def channel(valid, ready, payloads):
        for payload in payloads:
            await tb.m._send(0, valid, ready, payload)

    if kind == 'w':
        tasks = [cocotb.start_soon(channel(s.awvalid, s.awready, [[(s.awaddr, op.addr), (s.awprot, 0)] for op in ops])),
                 cocotb.start_soon(channel(s.wvalid, s.wready, [[(s.wdata, op.data), (s.wstrb, 0xF)] for op in ops]))]
        valid, ready = s.bvalid, s.bready
    else:
        tasks = [cocotb.start_soon(channel(s.arvalid, s.arready, [[(s.araddr, op.addr), (s.arprot, 0)] for op in ops]))]
        valid, ready = s.rvalid, s.rready
    ready.value = 1
    done = 0
    for _ in range(50 * len(ops)):
        if done == len(ops):
            break
        await Timer(T_SAMPLE_NS, 'ns')
        if val(valid):
            if kind == 'r':
                assert val(s.rdata) == ops[done].exp_data and val(s.rresp) == 0
            else:
                assert val(s.bresp) == 0
            done += 1
        await FallingEdge(tb.dut.i_clk)
    assert done == len(ops), f'only {done} of {len(ops)} responses arrived'
    ready.value = 0
    for task in tasks:
        await task
    tb.check_dn(ops)


@cocotb.test()
async def test_bridge_037_back_to_back_throughput(dut):
    """BRIDGE-020: back-to-back transfers follow each other at the documented rate, with no idle cycle downstream"""
    tb = await setup(dut)
    n = 32
    periods = []
    for kind in ('w', 'r'):
        ops = [Op(kind, 0x1C0 + 4 * (i % 8), 0x1C000000 + i) for i in range(n)]
        await tb.m.idle(2)
        t0 = cocotb.utils.get_sim_time('ns')
        if UP == 'axi':
            await axi_saturate(tb, ops)
        else:
            await tb.sequence(ops)
        cycles = cycles_since(t0)
        periods.append(cycles / n)
    dut._log.info(f'{BRIDGE}: {periods[0]} cycles per write, {periods[1]} cycles per read')
    for got, exp in zip(periods, PERIOD[TIMING_KEY]):
        assert exp <= got <= exp + 2 / n, f'{periods} cycles per transfer, expected {PERIOD[TIMING_KEY]}'
    tb.finish()


# =============================================================================
# Group 5 - Reset during a transfer
# =============================================================================
@cocotb.test()
async def test_bridge_040_reset_during_transfer(dut):
    """BRIDGE-016: reset at any point of a transfer returns the bridge to idle"""
    tb = await setup(dut)
    for kind in ('w', 'r'):
        for cycle in range(0, 14):
            tb.sl.fixed_waits(6)
            if kind == 'w':
                task = cocotb.start_soon(tb.m.write(0xE00, 0xDEAD0000 + cycle))
            else:
                task = cocotb.start_soon(tb.m.read(0xE00))
            for _ in range(cycle):
                await FallingEdge(dut.i_clk)
            dut.i_rst_n.value = 0
            task.cancel()
            tb.m.init()
            await FallingEdge(dut.i_clk)
            await FallingEdge(dut.i_clk)
            await Timer(T_SAMPLE_NS, 'ns')
            assert dn_idle(dut) and up_idle(dut), f'not idle in reset ({kind}, cycle {cycle})'
            dut.i_rst_n.value = 1
            await FallingEdge(dut.i_clk)
            COV.hit('scenario.reset_during', 'transfer')
            # the interrupted transfer may or may not have reached the slave
            tb.sl.take_log()
            tb.ref = dict(tb.sl.mem)
            tb.sl.fixed_waits(tb.rng.randrange(3))
            await tb.write(0xE04, 0x0E040000 + cycle)
            await tb.write(0xE00, 0x0E000000 + cycle)
            assert (await tb.read(0xE00))[0] == 0x0E000000 + cycle
            assert (await tb.read(0xE04))[0] == 0x0E040000 + cycle
    tb.finish()


@cocotb.test()
async def test_bridge_041_repeated_reset(dut):
    """BRIDGE-016: repeated and single-cycle resets"""
    tb = await setup(dut)
    for n in range(8):
        await tb.write(0xE10, n)
        await reset(dut, cycles=1 + n % 3)
        assert (await tb.read(0xE10))[0] == n
    tb.finish()


# =============================================================================
# Group 6 - Upstream protocol specific
# =============================================================================
if UP == 'axi':

    @cocotb.test()
    async def test_up_axi_100_aw_w_ordering(dut):
        """AXI-UP-001: AW before W, W before AW and simultaneous, with any gap"""
        tb = await setup(dut, waits='random')
        n = 0
        for aw_delay in range(0, 6):
            for w_delay in range(0, 6):
                n += 1
                await tb.write(0x1100 + 4 * (n % 4), 0x11000000 + n, aw_delay=aw_delay, w_delay=w_delay)
        for i in range(4):
            await tb.read(0x1100 + 4 * i)
        tb.finish()

    @cocotb.test()
    async def test_up_axi_101_response_backpressure(dut):
        """AXI-UP-002: BVALID/RVALID and their payload are held until BREADY/RREADY"""
        tb = await setup(dut)
        for delay in (1, 2, 3, 5, 9, 20):
            await tb.write(0x1200, 0x12000000 + delay, b_delay=delay)
            data, _ = await tb.read(0x1200, r_delay=delay)
            assert data == 0x12000000 + delay
            assert await tb.write(0x0000E000, 0, b_delay=delay) == WRITE_ERRS
            data, err = await tb.read(0x0000E000, r_delay=delay)
            assert err and data == 0
        tb.finish()

    @cocotb.test()
    async def test_up_axi_102_all_channel_delays(dut):
        """AXI-UP-001/002: every combination of request and response delays"""
        tb = await setup(dut, waits='random')
        n = 0
        for aw in (0, 1, 3):
            for w in (0, 2):
                for b in (0, 1, 4):
                    for ar in (0, 2):
                        for r in (0, 3):
                            n += 1
                            addr = 0x1300 + 4 * (n % 8)
                            await tb.write(addr, n * 0x01010101, aw_delay=aw, w_delay=w, b_delay=b)
                            await tb.read(addr, ar_delay=ar, r_delay=r)
        tb.finish()

    @cocotb.test()
    async def test_up_axi_103_simultaneous_read_write(dut):
        """AXI-UP-003: a read and a write presented together are both executed"""
        tb = await setup(dut)
        for i in range(20):
            wop = Op('w', 0x1400 + 4 * i, 0x14000000 + i)
            rop = Op('r', 0x1480 + 4 * i)
            tb.expect(wop)
            tb.expect(rop)
            tw = cocotb.start_soon(tb.m.write(wop.addr, wop.data))
            tr = cocotb.start_soon(tb.m.read(rop.addr))
            tb.check_result(wop, 0, await tw)
            data, err = await tr
            tb.check_result(rop, data, err)
            log = tb.sl.take_log()
            assert sorted(e['kind'] for e in log) == ['r', 'w'], log
            tb.sl.log = sorted(log, key=lambda e: e['kind'], reverse=True)
            tb.check_dn([wop, rop])
        tb.finish()

    @cocotb.test()
    async def test_up_axi_104_read_write_fairness(dut):
        """AXI-UP-004: continuous reads and writes alternate - neither direction starves"""
        tb = await setup(dut)
        count = 30
        results = {}

        async def writer():
            for i in range(count):
                results[('w', i)] = await tb.m.write(0x1500 + 4 * i, 0x15000000 + i)

        async def reader():
            for i in range(count):
                results[('r', i)] = await tb.m.read(0x1600 + 4 * i)

        tw = cocotb.start_soon(writer())
        tr = cocotb.start_soon(reader())
        await tw
        await tr
        log = tb.sl.take_log()
        kinds = ''.join(e['kind'] for e in log)
        assert kinds.count('w') == count and kinds.count('r') == count, kinds
        # while both directions are busy the bridge must alternate
        both = kinds[2:2 * count - 2]
        assert 'www' not in both and 'rrr' not in both, f'starvation: {kinds}'
        for i in range(count):
            assert results[('w', i)] is False
            assert results[('r', i)] == (mem_default(0x1600 + 4 * i), False)
            tb.ref[0x1500 + 4 * i] = 0x15000000 + i
        tb.finish()

    @cocotb.test()
    async def test_up_axi_105_fairness_with_slow_slave(dut):
        """AXI-UP-004: alternation also holds with slave wait states and slow responses"""
        tb = await setup(dut, waits='random')
        count = 20

        async def writer():
            for i in range(count):
                await tb.m.write(0x1700 + 4 * i, i, b_delay=i % 3)

        async def reader():
            for i in range(count):
                await tb.m.read(0x1700 + 4 * i, r_delay=(i + 1) % 3)

        tw = cocotb.start_soon(writer())
        tr = cocotb.start_soon(reader())
        await tw
        await tr
        kinds = ''.join(e['kind'] for e in tb.sl.take_log())
        assert kinds.count('w') == count and kinds.count('r') == count
        assert 'wwww' not in kinds[:2 * count - 4] and 'rrrr' not in kinds[:2 * count - 4], kinds
        for i in range(count):
            tb.ref[0x1700 + 4 * i] = i
        tb.finish()

    @cocotb.test()
    async def test_up_axi_106_write_waits_for_pending_b(dut):
        """AXI-UP-005: the next write is accepted but not executed while a B response is pending"""
        tb = await setup(dut)
        s = tb.m.s
        t1 = cocotb.start_soon(tb.m.write(0x1800, 0x11111111, b_delay=40))
        for _ in range(10):
            await FallingEdge(dut.i_clk)
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_bvalid) == 1 and val(dut.up_bready) == 0
        await FallingEdge(dut.i_clk)
        # write 2 is presented while B of write 1 is still pending
        t2 = cocotb.start_soon(tb.m._send(0, s.awvalid, s.awready, [(s.awaddr, 0x1804), (s.awprot, 0)]))
        t3 = cocotb.start_soon(tb.m._send(0, s.wvalid, s.wready, [(s.wdata, 0x22222222), (s.wstrb, 0xF)]))
        await t2
        await t3
        for _ in range(20):
            await Timer(T_SAMPLE_NS, 'ns')
            assert val(dut.up_bvalid) == 1 and val(dut.up_bresp) == 0, 'B of write 1 must stay untouched'
            assert dn_idle(dut), 'write 2 must not start while the B channel is occupied'
            await FallingEdge(dut.i_clk)
        assert [e['addr'] for e in tb.sl.take_log()] == [0x1800]
        # a read is not blocked by the pending write response
        data, err = await tb.m.read(0x1800)
        assert (data, err) == (0x11111111, False)
        assert [e['kind'] for e in tb.sl.take_log()] == ['r']
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_bvalid) == 1 and val(dut.up_bready) == 0
        assert not await t1
        # now write 2 runs and gets its own response
        (resp,) = await tb.m._recv(0, s.bvalid, s.bready, [s.bresp])
        assert resp == 0
        assert [(e['kind'], e['addr']) for e in tb.sl.take_log()] == [('w', 0x1804)]
        tb.ref[0x1800] = 0x11111111
        tb.ref[0x1804] = 0x22222222
        tb.finish()

    @cocotb.test()
    async def test_up_axi_108_read_waits_for_pending_r(dut):
        """AXI-UP-005: the next read is accepted but not executed while an R response is pending"""
        tb = await setup(dut)
        s = tb.m.s
        await tb.write(0x1810, 0x33333333)
        await tb.write(0x1814, 0x44444444)
        t1 = cocotb.start_soon(tb.m.read(0x1810, r_delay=40))
        for _ in range(10):
            await FallingEdge(dut.i_clk)
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_rvalid) == 1 and val(dut.up_rready) == 0
        await FallingEdge(dut.i_clk)
        await tb.m._send(0, s.arvalid, s.arready, [(s.araddr, 0x1814), (s.arprot, 0)])
        for _ in range(20):
            await Timer(T_SAMPLE_NS, 'ns')
            assert val(dut.up_rvalid) == 1 and val(dut.up_rdata) == 0x33333333, 'R of read 1 must stay untouched'
            assert dn_idle(dut), 'read 2 must not start while the R channel is occupied'
            await FallingEdge(dut.i_clk)
        assert [e['addr'] for e in tb.sl.take_log()] == [0x1810]
        # a write is not blocked by the pending read response
        assert not await tb.m.write(0x1818, 0x55555555)
        assert [e['kind'] for e in tb.sl.take_log()] == ['w']
        assert await t1 == (0x33333333, False)
        data, resp = await tb.m._recv(0, s.rvalid, s.rready, [s.rdata, s.rresp])
        assert (data, resp) == (0x44444444, 0)
        assert [(e['kind'], e['addr']) for e in tb.sl.take_log()] == [('r', 0x1814)]
        tb.ref[0x1818] = 0x55555555
        tb.finish()

    @cocotb.test()
    async def test_up_axi_109_fairness_under_saturation(dut):
        """AXI-UP-004: with both directions permanently pending the bridge alternates strictly"""
        tb = await setup(dut)
        s = tb.m.s
        count = 24

        # requests are queued as fast as the bridge accepts them, without
        # waiting for the responses
        async def aw_channel():
            for i in range(count):
                await tb.m._send(0, s.awvalid, s.awready, [(s.awaddr, 0x1A00 + 4 * i), (s.awprot, 0)])

        async def w_channel():
            for i in range(count):
                await tb.m._send(0, s.wvalid, s.wready, [(s.wdata, 0x1A000000 + i), (s.wstrb, 0xF)])

        async def ar_channel():
            for i in range(count):
                await tb.m._send(0, s.arvalid, s.arready, [(s.araddr, 0x1B00 + 4 * i), (s.arprot, 0)])

        async def responses(valid, ready, fields):
            out = []
            for _ in range(count):
                out.append(await tb.m._recv(0, valid, ready, fields))
            return out

        tasks = [cocotb.start_soon(c) for c in (aw_channel(), w_channel(), ar_channel())]
        tb_b = cocotb.start_soon(responses(s.bvalid, s.bready, [s.bresp]))
        tb_r = cocotb.start_soon(responses(s.rvalid, s.rready, [s.rdata, s.rresp]))
        for t in tasks:
            await t
        assert await tb_b == [[0]] * count
        assert await tb_r == [[mem_default(0x1B00 + 4 * i), 0] for i in range(count)]
        log = tb.sl.take_log()
        kinds = ''.join(e['kind'] for e in log)
        # the first and last few transfers run while only one direction is queued
        middle = kinds[2:2 * count - 2]
        assert 'ww' not in middle and 'rr' not in middle, f'not alternating: {kinds}'
        assert [e['addr'] for e in log if e['kind'] == 'w'] == [0x1A00 + 4 * i for i in range(count)]
        assert [e['addr'] for e in log if e['kind'] == 'r'] == [0x1B00 + 4 * i for i in range(count)]
        for i in range(count):
            tb.ref[0x1A00 + 4 * i] = 0x1A000000 + i
        tb.finish()

    @cocotb.test()
    async def test_up_axi_110_tie_break(dut):
        """AXI-UP-004: on a tie the direction that did not run last goes first"""
        tb = await setup(dut, waits='random')
        # after reset a write goes first, whatever ran before the reset
        for n, before in enumerate(('', 'w', 'r', 'wr', 'rw')):
            for kind in before:
                if kind == 'w':
                    await tb.write(0x1C10, n)
                else:
                    await tb.read(0x1C10)
            await reset(dut, cycles=1 + n % 3)
            wop = Op('w', 0x1C14, 0x1C140000 + n)
            rop = Op('r', 0x1C18)
            tb.expect(wop)
            tb.expect(rop)
            # a write and a read arrive in the first cycle after reset
            tw = cocotb.start_soon(tb.m.write(wop.addr, wop.data))
            tr = cocotb.start_soon(tb.m.read(rop.addr))
            tb.check_result(wop, 0, await tw)
            tb.check_result(rop, *(await tr))
            order = ''.join(e['kind'] for e in tb.sl.log)
            assert order == 'wr', f'after reset the write must go first, got {order} (before the reset: "{before}")'
            tb.check_dn([wop, rop])
        for n in range(12):
            last = 'w' if n % 2 else 'r'
            if last == 'w':
                await tb.write(0x1C00, n)
            else:
                await tb.read(0x1C00)
            await tb.m.idle(1 + n % 3)
            # a write and a read arrive in the same cycle
            tw = cocotb.start_soon(tb.m.write(0x1C04, 0x1C040000 + n))
            tr = cocotb.start_soon(tb.m.read(0x1C08))
            assert not await tw
            assert await tr == (mem_default(0x1C08), False)
            order = ''.join(e['kind'] for e in tb.sl.take_log())
            assert order == ('rw' if last == 'w' else 'wr'), \
                f'after a {last} the other direction must go first, got {order}'
            tb.ref[0x1C04] = 0x1C040000 + n
        tb.finish()

    @cocotb.test()
    async def test_up_axi_107_ready_valid_idle_levels(dut):
        """AXI-UP-006: xREADY is high when idle and low while the channel register is full"""
        tb = await setup(dut, waits=8)
        s = tb.m.s
        s.awaddr.value = 0x1900
        s.awvalid.value = 1
        await FallingEdge(dut.i_clk)
        s.awvalid.value = 0
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_awready) == 0, 'AWREADY must drop once an address is held'
        assert val(dut.up_wready) == 1 and val(dut.up_arready) == 1
        for _ in range(10):
            await FallingEdge(dut.i_clk)
            assert dn_idle(dut), 'a write must not start before its data arrived'
        await tb.m._send(0, s.wvalid, s.wready, [(s.wdata, 0x19191919), (s.wstrb, 0xF)])
        (resp,) = await tb.m._recv(0, s.bvalid, s.bready, [s.bresp])
        assert resp == 0
        tb.sl.take_log()
        tb.ref[0x1900] = 0x19191919
        await tb.read(0x1900)

        # WREADY: the data arrives first and is held until its address comes
        op = Op('w', 0x1904, 0x1A2B3C4D, strb=0xF if REJECT_PARTIAL else 0b0111)
        tb.expect(op)
        s.wdata.value = op.data
        s.wstrb.value = op.strb
        s.wvalid.value = 1
        await FallingEdge(dut.i_clk)
        s.wvalid.value = 0
        s.wdata.value = 0x0BAD0BAD
        s.wstrb.value = 0b1000
        for _ in range(10):
            await Timer(T_SAMPLE_NS, 'ns')
            assert val(dut.up_wready) == 0, 'WREADY must drop once the data is held'
            assert val(dut.up_awready) == 1 and val(dut.up_arready) == 1
            assert dn_idle(dut), 'a write must not start before its address arrived'
            await FallingEdge(dut.i_clk)
        await tb.m._send(0, s.awvalid, s.awready, [(s.awaddr, op.addr), (s.awprot, 0)])
        (resp,) = await tb.m._recv(0, s.bvalid, s.bready, [s.bresp])
        assert resp == AXI_OKAY
        tb.check_dn([op])
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_wready) == 1, 'WREADY must be high again after the write was issued'
        await FallingEdge(dut.i_clk)

        # ARREADY: read 1 is being executed, read 2 is held, read 3 has to wait
        ops = [Op('r', 0x1900), Op('r', 0x1904), Op('r', 0x1908)]
        for op in ops:
            tb.expect(op)

        async def responses():
            return [await tb.m._recv(0, s.rvalid, s.rready, [s.rdata, s.rresp]) for _ in ops]

        t_r = cocotb.start_soon(responses())
        await tb.m._send(0, s.arvalid, s.arready, [(s.araddr, ops[0].addr), (s.arprot, 0)])
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_arready) == 1, 'ARREADY must be high while the holding register is empty'
        await FallingEdge(dut.i_clk)
        await tb.m._send(0, s.arvalid, s.arready, [(s.araddr, ops[1].addr), (s.arprot, 0)])
        s.araddr.value = ops[2].addr
        s.arprot.value = 0
        s.arvalid.value = 1
        for _ in range(4):
            await Timer(T_SAMPLE_NS, 'ns')
            assert val(dut.up_arready) == 0, 'ARREADY must stay low while an address is held'
            assert val(dut.up_awready) == 1 and val(dut.up_wready) == 1
            assert val(dut.up_rvalid) == 0, 'read 1 should still be running (slow slave)'
            await FallingEdge(dut.i_clk)
        await tb.m._send(0, s.arvalid, s.arready, [(s.araddr, ops[2].addr), (s.arprot, 0)])
        for op, (data, resp) in zip(ops, await t_r):
            assert resp == AXI_OKAY
            tb.check_result(op, data, False)
        tb.check_dn(ops)
        tb.finish()


if UP == 'apb':

    @cocotb.test()
    async def test_up_apb_100_psel_low_is_ignored(dut):
        """APB-UP-001: bus activity without PSEL starts nothing"""
        tb = await setup(dut)
        s = tb.m.s
        tb.up_mon.relax_master = True
        for i in range(40):
            s.paddr.value = tb.rng.getrandbits(32)
            s.pwrite.value = tb.rng.getrandbits(1)
            s.pwdata.value = tb.rng.getrandbits(32)
            s.pstrb.value = tb.rng.getrandbits(4)
            s.penable.value = tb.rng.getrandbits(1)
            s.psel.value = 0
            await Timer(T_SAMPLE_NS, 'ns')
            assert dn_idle(dut) and val(dut.up_pready) == 0 and val(dut.up_pslverr) == 0
            await FallingEdge(dut.i_clk)
        tb.m.init()
        await FallingEdge(dut.i_clk)
        tb.up_mon.relax_master = False
        await tb.write(0x2100, 0x21002100)
        await tb.read(0x2100)
        tb.finish()

    @cocotb.test()
    async def test_up_apb_101_pready_timing(dut):
        """APB-UP-002: PREADY is low until the transfer completes and high for exactly one cycle"""
        tb = await setup(dut)
        for waits in (0, 1, 4):
            tb.sl.fixed_waits(waits)
            for write in (True, False):
                op = Op('w' if write else 'r', 0x2200, 0x22000000 + waits)
                tb.expect(op)
                task = cocotb.start_soon(tb.m.transfer(write, op.addr, op.data))
                highs = 0
                while not task.done():
                    await Timer(T_SAMPLE_NS, 'ns')
                    highs += val(dut.up_pready, 0)
                    await FallingEdge(dut.i_clk)
                assert highs == 1, f'PREADY high for {highs} cycles'
                rdata, err, _ = task.result()
                tb.check_result(op, rdata if not write else 0, err)
                tb.check_dn([op])
                await Timer(T_SAMPLE_NS, 'ns')
                assert val(dut.up_pready) == 0 and val(dut.up_prdata) == 0
                await FallingEdge(dut.i_clk)
        tb.finish()

    @cocotb.test()
    async def test_up_apb_102_prdata_zero_for_writes(dut):
        """APB-UP-003: PRDATA is zero for writes and failed reads"""
        tb = await setup(dut)
        await tb.write(0x2300, 0xFFFFFFFF)
        rdata, err, _ = await tb.m.transfer(True, 0x2300, 0x12345678)
        assert rdata == 0 and not err
        rdata, err, _ = await tb.m.transfer(False, 0x0000E000)
        assert rdata == 0 and err
        tb.sl.take_log()
        tb.ref[0x2300] = 0x12345678
        tb.finish()

    @cocotb.test()
    async def test_up_apb_103_aborted_transfer(dut):
        """APB-UP-004: a master that abandons a transfer (protocol violation) does not lock the bridge"""
        tb = await setup(dut)
        s = tb.m.s
        tb.up_mon.relax_master = True

        async def abandon(op, drop_after):
            """
            Setup phase of `op`, then at most `drop_after` access cycles, then
            PSEL low. Returns True when PREADY came first (nothing abandoned).
            """
            s.paddr.value = op.addr
            s.pwrite.value = 1 if op.kind == 'w' else 0
            s.pwdata.value = op.data
            s.pstrb.value = op.strb if op.kind == 'w' else 0
            s.pprot.value = op.prot
            s.psel.value = 1
            s.penable.value = 0
            await FallingEdge(dut.i_clk)
            s.penable.value = 1
            completed = False
            for _ in range(drop_after):
                await Timer(T_SAMPLE_NS, 'ns')
                completed = bool(val(dut.up_pready, 0))
                await FallingEdge(dut.i_clk)
                if completed:
                    break
            s.psel.value = 0
            s.penable.value = 0
            return completed

        # the response of an abandoned transfer is discarded: no PREADY, no
        # PSLVERR, however long the master stays away
        abandoned = 0
        for kind, addr in (('w', 0x2400), ('r', 0x2400), ('w', 0x0000E000), ('r', 0x0000E000)):
            for drop_after in range(0, 12):
                tb.sl.fixed_waits(5)
                op = Op(kind, addr, 0x24000000 + drop_after)
                tb.expect(op)
                completed = await abandon(op, drop_after)
                # the slave had answered before PSEL fell: the response may
                # already be on its way to the PREADY register
                answered = bool(tb.sl.log)
                abandoned += not completed and not answered
                # such a response shows with PSEL already low, which the
                # monitor would take for a response without a transfer
                tb.up_mon.strict_slave = not answered or completed
                for i in range(30):
                    await Timer(T_SAMPLE_NS, 'ns')
                    pready, pslverr = val(dut.up_pready), val(dut.up_pslverr)
                    what = f'{kind} 0x{addr:08X}, PSEL dropped after {drop_after} access cycles: cycle {i} after the drop'
                    if completed:
                        assert pready == 0 and pslverr == 0, f'{what}: second response'
                    else:
                        assert pready == 0 or (i == 0 and answered), f'{what}: PREADY for an abandoned transfer'
                        assert pslverr == 0 or (i == 0 and answered), f'{what}: PSLVERR for an abandoned transfer'
                    await FallingEdge(dut.i_clk)
                    tb.up_mon.strict_slave = True
                # the downstream transfer must still have completed cleanly, once
                tb.check_dn([op])
                tb.sl.fixed_waits(0)
                await tb.write(0x2404, drop_after)
                await tb.read(0x2400)
        assert abandoned >= 20, f'only {abandoned} transfers were abandoned before the slave answered'

        # a proper transfer that starts while the abandoned one is still being
        # executed runs after it, exactly once, and gets its own response
        n = 0
        for gap in range(1, 21):
            for first, second in (('w', 'r'), ('r', 'w'), ('w', 'w'), ('r', 'r')):
                n += 1
                tb.sl.fixed_waits(6)
                addr = 0x2410 + 4 * (n % 4)
                op1 = Op(first, addr, tb.rng.getrandbits(32), prot=n % 8)
                op2 = Op(second, addr, tb.rng.getrandbits(32), prot=(n + 3) % 8)
                tb.expect(op1)
                tb.expect(op2)
                assert not await abandon(op1, n % 3)
                what = f'{second} that starts {gap} cycles after an abandoned {first}'
                # PSEL is low for `gap` cycles
                for _ in range(gap):
                    await Timer(T_SAMPLE_NS, 'ns')
                    assert val(dut.up_pready) == 0, f'{what}: PREADY for the abandoned transfer'
                    await FallingEdge(dut.i_clk)
                task = cocotb.start_soon(tb.m.transfer(second == 'w', op2.addr, op2.data, prot=op2.prot))
                highs = 0
                while not task.done():
                    await Timer(T_SAMPLE_NS, 'ns')
                    highs += val(dut.up_pready, 0)
                    await FallingEdge(dut.i_clk)
                assert highs == 1, f'{what}: PREADY high for {highs} cycles'
                rdata, err, _ = task.result()
                if second == 'w':
                    assert rdata == 0, f'{what}: PRDATA 0x{rdata:08X} for a write'
                tb.check_result(op2, rdata, err)
                assert [e['kind'] for e in tb.sl.log] == [first, second], f'{what}: downstream {tb.sl.log}'
                tb.check_dn([op1, op2])
                for _ in range(n % 4):
                    await Timer(T_SAMPLE_NS, 'ns')
                    assert val(dut.up_pready) == 0 and dn_idle(dut), f'{what}: activity after the response'
                    await FallingEdge(dut.i_clk)
        tb.up_mon.relax_master = False
        await FallingEdge(dut.i_clk)
        tb.finish()

    @cocotb.test()
    async def test_up_apb_104_signals_change_after_setup_ignored(dut):
        """APB-UP-005: the transfer is defined by the setup phase"""
        tb = await setup(dut)
        s = tb.m.s
        tb.up_mon.relax_master = True
        await tb.write(0x2500, 0x25A1B2C3)
        await tb.write(0x2504, 0x25D4E5F6)
        names = ['paddr', 'pwdata', 'pwrite', 'pstrb', 'pprot']
        n = 0
        for waits in (0, 3):
            tb.sl.fixed_waits(waits)
            for kind in ('w', 'r'):
                # every signal on its own, then all of them together
                for changed in [[name] for name in names] + [names]:
                    n += 1
                    op = Op(kind, 0x2500, tb.rng.getrandbits(32), strb=(0xF, 0b0011, 0b0100)[n % 3], prot=n % 8)
                    tb.expect(op)
                    setup_phase = dict(paddr=op.addr, pwrite=1 if kind == 'w' else 0,
                                       pwdata=op.data if kind == 'w' else tb.rng.getrandbits(32),
                                       pstrb=op.strb if kind == 'w' else 0, pprot=op.prot)
                    access_phase = dict(paddr=0x2504, pwrite=setup_phase['pwrite'] ^ 1,
                                        pwdata=~setup_phase['pwdata'] & M32,
                                        pstrb=setup_phase['pstrb'] ^ 0xF, pprot=op.prot ^ 7)
                    for name in names:
                        getattr(s, name).value = setup_phase[name]
                    s.psel.value = 1
                    s.penable.value = 0
                    await FallingEdge(dut.i_clk)
                    s.penable.value = 1
                    # illegal: the transfer changes in the access phase
                    for name in changed:
                        getattr(s, name).value = access_phase[name]
                    while True:
                        await Timer(T_SAMPLE_NS, 'ns')
                        ready, rdata, err = val(dut.up_pready, 0), val(dut.up_prdata), bool(val(dut.up_pslverr, 0))
                        await FallingEdge(dut.i_clk)
                        if ready:
                            break
                    tb.m.init()
                    what = f'{kind} with {"/".join(changed)} changed in the access phase ({waits} wait states)'
                    assert not err, f'{what}: PSLVERR'
                    if kind == 'w':
                        assert rdata == 0, f'{what}: PRDATA 0x{rdata:08X} for a write'
                    else:
                        assert rdata == op.exp_data, f'{what}: PRDATA 0x{rdata:08X}, expected 0x{op.exp_data:08X}'
                    tb.check_result(op, rdata, err)
                    assert len(tb.sl.log) == 1 and tb.sl.log[0]['kind'] == kind and tb.sl.log[0]['addr'] & ~3 == 0x2500, \
                        f'{what}: downstream {tb.sl.log}'
                    tb.check_dn([op])
        tb.up_mon.relax_master = False
        await FallingEdge(dut.i_clk)
        tb.finish()

    @cocotb.test()
    async def test_up_apb_105_read_ignores_pstrb(dut):
        """APB-UP-006: PSTRB of a read is ignored and reads never write"""
        tb = await setup(dut)
        s = tb.m.s
        await tb.write(0x2600, 0x26262626)
        for strb in range(16):
            s.paddr.value = 0x2600
            s.pwrite.value = 0
            s.pwdata.value = 0xFFFFFFFF
            s.pstrb.value = strb
            s.psel.value = 1
            s.penable.value = 0
            await FallingEdge(dut.i_clk)
            s.penable.value = 1
            while True:
                await Timer(T_SAMPLE_NS, 'ns')
                ready, rdata = val(dut.up_pready, 0), val(dut.up_prdata)
                await FallingEdge(dut.i_clk)
                if ready:
                    break
            s.psel.value = 0
            s.penable.value = 0
            assert rdata == 0x26262626
            log = tb.sl.take_log()
            assert len(log) == 1 and log[0]['kind'] == 'r', log
        tb.finish()

    if IGNORE_PSTRB:

        @cocotb.test()
        async def test_up_apb_106_pstrb_unused(dut):
            """APB-UP-007: with G_USE_PSTRB = false PSTRB is ignored and every write covers the whole word"""
            tb = await setup(dut)
            for waits in (0, 2):
                tb.sl.fixed_waits(waits)
                for strb in ALL_STRBS:
                    addr = 0x2700 + 4 * (strb % 4)
                    # four different non-zero bytes; the word holds their complement
                    data = 0x41312111 + 0x01010101 * strb
                    await tb.write(addr, ~data & M32)
                    op = Op('w', addr, data, strb=strb, prot=strb % 8)
                    tb.expect(op)
                    rdata, err, _ = await tb.m.transfer(True, addr, data, strb, op.prot)
                    assert not err and rdata == 0, f'PSTRB {strb:04b}: PSLVERR {err}, PRDATA 0x{rdata:08X}'
                    tb.check_result(op, 0, err)
                    log = tb.sl.log
                    assert len(log) == 1, f'PSTRB {strb:04b}: {len(log)} downstream transfers'
                    assert (log[0]['kind'], log[0]['addr'], log[0]['data']) == ('w', addr, data), log
                    if DN == 'ahb':
                        assert log[0]['size'] == HSIZE_WORD, f'PSTRB {strb:04b}: downstream HSIZE {log[0]["size"]}'
                    else:
                        assert log[0]['strb'] == 0xF, f'PSTRB {strb:04b}: downstream byte lanes {log[0]["strb"]:04b}'
                    tb.check_dn([op])
                    assert tb.sl.read_word(addr) == data, f'PSTRB {strb:04b}: 0x{tb.sl.read_word(addr):08X}'
                    assert (await tb.read(addr))[0] == data
            tb.finish()


if UP == 'ahb':

    @cocotb.test()
    async def test_up_ahb_100_idle_and_busy_ignored(dut):
        """AHB-UP-001: IDLE and BUSY transfers get OKAY and start nothing"""
        tb = await setup(dut)
        ops = [AhbOp('idle'), AhbOp('busy', addr=0x3100), AhbOp('idle'), AhbOp('busy'), AhbOp('idle')] * 4
        s = tb.m.s
        s.haddr.value = 0x3100
        s.hwrite.value = 1
        assert await tb.m.run(ops) == []
        assert tb.sl.take_log() == []
        # interleaved with real transfers
        seq = []
        expect = []
        for i in range(8):
            op = Op('w', 0x3100 + 4 * i, 0x31000000 + i)
            tb.expect(op)
            expect.append(op)
            seq += [AhbOp('w', op.addr, op.data), AhbOp('idle'), AhbOp('busy'), AhbOp('idle')][:1 + i % 4]
        results = await tb.m.run(seq)
        assert results == [(0, False)] * 8, results
        tb.check_dn(expect)
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_101_hsel_low_ignored(dut):
        """AHB-UP-002: transfers without HSEL are not executed"""
        tb = await setup(dut)
        seq, expect = [], []
        for i in range(10):
            seq.append(AhbOp('w', 0x3200 + 4 * i, 0xBAD00000 + i, sel=False))
            seq.append(AhbOp('r', 0x3200 + 4 * i, sel=False))
            op = Op('w', 0x3280 + 4 * i, 0x32000000 + i)
            tb.expect(op)
            expect.append(op)
            seq.append(AhbOp('w', op.addr, op.data))
        results = await tb.m.run(seq)
        assert results == [(0, False)] * 10
        tb.check_dn(expect)
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_102_hready_low_blocks_address_phase(dut):
        """AHB-UP-003: an address phase is only taken when the bus-wide HREADY is high"""
        tb = await setup(dut)
        s = tb.m.s
        for stall in (1, 2, 5, 11):
            op = Op('w', 0x3300, 0x33000000 + stall)
            tb.expect(op)
            s.hready_in.value = 0          # another slave is stretching its data phase
            task = cocotb.start_soon(tb.m.run([AhbOp('w', op.addr, op.data)]))
            for _ in range(stall):
                await Timer(T_SAMPLE_NS, 'ns')
                assert dn_idle(dut) and val(dut.up_hreadyout) == 1
                await FallingEdge(dut.i_clk)
            assert tb.sl.log == []
            s.hready_in.value = 1
            (_, err), = await task
            tb.check_result(op, 0, err)
            tb.check_dn([op])
            op = Op('r', 0x3300)
            tb.expect(op)
            (data, err), = await tb.m.run([AhbOp('r', 0x3300)])
            tb.check_result(op, data, err)
            tb.check_dn([op])
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_103_pipelined_combinations(dut):
        """AHB-UP-004: every pipelined pair (w>w, w>r, r>w, r>r), also onto the same address"""
        tb = await setup(dut, waits='random')
        pairs = ['ww', 'wr', 'rw', 'rr']
        ops = []
        for n in range(40):
            for k in pairs[n % 4]:
                addr = 0x3400 + 4 * tb.rng.randrange(3)
                ops.append(Op('w', addr, tb.rng.getrandbits(32), tb.rng.choice(list(AHB_STRBS)))
                           if k == 'w' else Op('r', addr))
        await tb.sequence(ops)
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_104_bursts(dut):
        """AHB-UP-005: every beat of a burst (NONSEQ/SEQ, BUSY in between) is one transfer"""
        tb = await setup(dut, waits='random')
        for burst, beats, wrap in ((0b011, 4, False), (0b010, 4, True), (0b101, 8, False),
                                   (0b100, 8, True), (0b111, 16, False), (0b001, 5, False)):
            base = 0x3500 + (8 if wrap else 0)
            addrs = []
            for b in range(beats):
                a = base + 4 * b
                if wrap:
                    lo = base & ~(4 * beats - 1)
                    a = lo + ((a - lo) % (4 * beats))
                addrs.append(a)
            for kind in ('w', 'r'):
                seq, expect = [], []
                for b, a in enumerate(addrs):
                    op = Op(kind, a, 0x35000000 + (burst << 8) + b)
                    tb.expect(op)
                    expect.append(op)
                    seq.append(AhbOp(kind, a, op.data, burst=burst, seq=b > 0))
                    if b % 3 == 1:
                        seq.append(AhbOp('busy'))
                results = await tb.m.run(seq)
                for op, (data, err) in zip(expect, results):
                    tb.check_result(op, data, err)
                # HBURST is not forwarded: check_dn requires SINGLE downstream
                tb.check_dn(expect)
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_105_error_response_shape(dut):
        """AHB-UP-006: ERROR is a two-cycle response (HREADYOUT low, then high) with zero HRDATA"""
        tb = await setup(dut)
        for waits in (0, 3):
            tb.sl.fixed_waits(waits)
            for kind in ('w', 'r'):
                op = Op(kind, 0x0000E000)
                tb.expect(op)
                task = cocotb.start_soon(tb.m.run([AhbOp(kind, op.addr)]))
                trace = []
                while not task.done():
                    await Timer(T_SAMPLE_NS, 'ns')
                    trace.append((val(dut.up_hreadyout), val(dut.up_hresp), val(dut.up_hrdata)))
                    await FallingEdge(dut.i_clk)
                resp = [(r, e) for r, e, _ in trace]
                assert resp.count((0, 1)) == 1 and resp.count((1, 1)) == 1, resp
                assert resp.index((1, 1)) == resp.index((0, 1)) + 1, resp
                assert all(d == 0 for r, e, d in trace if e), 'HRDATA not zero during ERROR'
                (data, err), = task.result()
                tb.check_result(op, data, err)
                tb.check_dn([op])
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_106_error_then_cancel_or_continue(dut):
        """AHB-UP-007: after ERROR the master may withdraw or keep the next transfer; it runs exactly once"""
        tb = await setup(dut, waits='random')
        for on_error in ('cancel', 'continue'):
            for i in range(12):
                ops = [Op('w', 0x0000E000 + 4 * i, i), Op('w', 0x3600 + 4 * i, 0x36000000 + i),
                       Op('r', 0x0000C000 + 4 * i), Op('r', 0x3600 + 4 * i),
                       Op('r', 0x0000E000), Op('w', 0x0000D000, 1), Op('r', 0x3600 + 4 * i)]
                for op in ops:
                    tb.expect(op)
                results = await tb.m.run([AhbOp(op.kind, op.addr, op.data) for op in ops], on_error=on_error)
                for op, (data, err) in zip(ops, results):
                    tb.check_result(op, data, err)
                tb.check_dn(ops)
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_107_oversize_and_unaligned(dut):
        """AHB-UP-008: HSIZE above a word acts as a word; halfwords use the aligned lane pair"""
        tb = await setup(dut)
        # the downstream port is APB or AXI4-Lite: the log holds the byte lanes
        await tb.write(0x3700, 0)
        for size in (3, 4, 5, 6, 7):
            # four different non-zero bytes, none of them the same as in the
            # iteration before: a lane that is not written is visible
            data = ((0x90 + size) << 24) | ((0x70 + size) << 16) | ((0x50 + size) << 8) | (0x30 + size)
            (_, err), = await tb.m.run([AhbOp('w', 0x3700, data, size=size)])
            assert not err
            log = tb.sl.take_log()
            assert len(log) == 1, f'HSIZE {size}: {len(log)} downstream transfers'
            assert (log[0]['kind'], log[0]['addr'], log[0]['data']) == ('w', 0x3700, data), f'HSIZE {size}: {log}'
            assert log[0]['strb'] == 0xF, f'HSIZE {size}: downstream byte lanes {log[0]["strb"]:04b}'
            assert tb.sl.read_word(0x3700) == data, f'HSIZE {size}'
            tb.ref[0x3700] = data
        for offs, lanes in ((0, 0b0011), (1, 0b0011), (2, 0b1100), (3, 0b1100)):
            await tb.write(0x3704, 0)
            data = 0xAABBCCDD ^ (0x01010101 * offs)
            (_, err), = await tb.m.run([AhbOp('w', 0x3704 + offs, data, size=HSIZE_HALF)])
            if REJECT_PARTIAL:
                assert err and tb.sl.take_log() == []
                continue
            assert not err
            log = tb.sl.take_log()
            assert len(log) == 1 and (log[0]['kind'], log[0]['addr']) == ('w', 0x3704), log
            assert log[0]['strb'] == lanes, \
                f'halfword at offset {offs}: downstream byte lanes {log[0]["strb"]:04b}'
            assert tb.sl.read_word(0x3704) == data & strb_mask(lanes), f'halfword at offset {offs}'
            tb.ref[0x3704] = data & strb_mask(lanes)
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_108_control_signals_ignored(dut):
        """AHB-UP-009: HBURST and HMASTLOCK do not change the transfer"""
        tb = await setup(dut)
        s = tb.m.s
        for burst in range(8):
            for lock in (0, 1):
                s.hmastlock.value = lock
                op = Op('w', 0x3800 + 4 * burst, (burst << 4) | lock)
                tb.expect(op)
                (_, err), = await tb.m.run([AhbOp('w', op.addr, op.data, burst=burst)])
                tb.check_result(op, 0, err)
                tb.check_dn([op])
        s.hmastlock.value = 0
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_109_hwdata_sampled_in_first_data_cycle(dut):
        """AHB-UP-010: write data is taken from the data phase, not from the address phase"""
        tb = await setup(dut, waits=4)
        ops = []
        for i in range(10):
            ops.append(Op('w', 0x3900 + 4 * i, 0x39000000 + i))
        # the BFM drives garbage on HWDATA outside the data phase of a write
        await tb.sequence(ops)
        await tb.sequence([Op('r', 0x3900 + 4 * i) for i in range(10)])
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_110_hreadyout_low_during_transfer(dut):
        """AHB-UP-011: HREADYOUT is low from the first data-phase cycle until the response"""
        tb = await setup(dut)
        for waits in (0, 2, 6):
            tb.sl.fixed_waits(waits)
            for kind in ('w', 'r'):
                task = cocotb.start_soon(tb.m.run([AhbOp(kind, 0x3A00, 0x3A)]))
                await FallingEdge(dut.i_clk)             # address phase done
                trace = []
                while not task.done():
                    await Timer(T_SAMPLE_NS, 'ns')
                    trace.append(val(dut.up_hreadyout))
                    await FallingEdge(dut.i_clk)
                # low while the request is executed (one cycle down, the
                # downstream transfer with its wait states, a write also waits
                # one cycle for HWDATA), high in the response cycle
                low = 2 + waits + (1 if kind == 'w' else 0)
                assert 1 in trace and trace.index(1) >= low, f'HREADYOUT during the data phase: {trace}'
                if DN == 'apb':
                    assert trace.index(1) == low, f'HREADYOUT during the data phase: {trace}'
                tb.sl.take_log()
        tb.ref[0x3A00] = 0x3A
        tb.finish()

    @cocotb.test()
    async def test_up_ahb_111_read_is_whole_word(dut):
        """AHB-UP-012: a read is always a whole-word read downstream, whatever HSIZE and HADDR[1:0]"""
        tb = await setup(dut)
        words = {0x3B00: 0xC4D3E2F1, 0x3B04: 0x18273645, 0x3B08: 0x9A8B7C6D}
        for addr, word in words.items():
            await tb.write(addr, word)
        shapes = [(size, offs) for size in (HSIZE_BYTE, HSIZE_HALF, HSIZE_WORD) for offs in range(4)]
        # one read at a time
        for n, (size, offs) in enumerate(shapes):
            base = 0x3B00 + 4 * (n % 3)
            op = Op('r', base + offs)
            tb.expect(op)
            (data, err), = await tb.m.run([AhbOp('r', base + offs, size=size)])
            what = f'read HSIZE {size} at offset {offs}'
            assert not err and data == words[base], f'{what}: HRDATA 0x{data:08X}, expected 0x{words[base]:08X}'
            tb.check_result(op, data, err)
            assert [(e['kind'], e['addr']) for e in tb.sl.log] == [('r', base)], f'{what}: {tb.sl.log}'
            if DN == 'apb':
                assert tb.sl.log[0]['strb'] == 0, f'{what}: PSTRB {tb.sl.log[0]["strb"]:04b}'
            tb.check_dn([op])
        # the same reads pipelined, with wait states
        tb.sl.random_waits()
        ops = [Op('r', 0x3B00 + 4 * (n % 3) + offs) for n, (_, offs) in enumerate(shapes)]
        for op in ops:
            tb.expect(op)
        results = await tb.m.run([AhbOp('r', op.addr, size=size) for op, (size, _) in zip(ops, shapes)])
        for op, (data, err) in zip(ops, results):
            assert data == words[op.addr & ~3]
            tb.check_result(op, data, err)
        tb.check_dn(ops)
        tb.finish()



if UP == 'avalon':

    @cocotb.test()
    async def test_up_avalon_100_no_request_is_ignored(dut):
        """AVALON-UP-001: address, data and byteenable activity with read and write low starts nothing"""
        tb = await setup(dut)
        s = tb.m.s
        for _ in range(40):
            s.address.value = tb.rng.getrandbits(32)
            s.writedata.value = tb.rng.getrandbits(32)
            s.byteenable.value = tb.rng.getrandbits(4)
            s.read.value = 0
            s.write.value = 0
            await Timer(T_SAMPLE_NS, 'ns')
            assert dn_idle(dut) and val(dut.up_waitrequest) == 1 and val(dut.up_response) == 0
            await FallingEdge(dut.i_clk)
        tb.m.init()
        await tb.write(0x2100, 0x21002100)
        await tb.read(0x2100)
        tb.finish()

    @cocotb.test()
    async def test_up_avalon_101_waitrequest_timing(dut):
        """AVALON-UP-002: waitrequest is low for exactly one cycle per transfer, the cycle that completes it"""
        tb = await setup(dut)
        for waits in (0, 1, 3, 7):
            tb.sl.fixed_waits(waits)
            for kind in ('w', 'r'):
                op = Op(kind, 0x2200, 0x22000000 + waits)
                tb.expect(op)
                if kind == 'w':
                    _, err, w = await tb.m.transfer(True, op.addr, op.data)
                    tb.check_result(op, 0, err)
                else:
                    data, err, w = await tb.m.transfer(False, op.addr)
                    tb.check_result(op, data, err)
                tb.check_dn([op])
                # the bridge itself needs at least one cycle, then the slave's wait states
                assert w >= 1 + waits, f'{kind}: completed after {w} cycles with a {waits}-wait slave'
                await Timer(T_SAMPLE_NS, 'ns')
                assert val(dut.up_waitrequest) == 1, 'waitrequest must be high again after the transfer'
                await FallingEdge(dut.i_clk)
        tb.finish()

    @cocotb.test()
    async def test_up_avalon_102_read_error_codes(dut):
        """AVALON-UP-003: a failed read answers SLVERROR with zero readdata; a failed write completes normally"""
        tb = await setup(dut)
        data, err = await tb.read(0x0000E000)
        assert err and data == 0 and tb.m.last_response == AVALON_SLVERR, tb.m.last_response
        data, err = await tb.read(0x0000A000)
        assert not err and tb.m.last_response == 0
        assert not await tb.write(0x0000E000, 0x1)
        assert tb.m.last_response == 0, 'a write must not report a response code'
        tb.finish()

    @cocotb.test()
    async def test_up_avalon_103_withdrawn_request(dut):
        """AVALON-UP-004: a host that withdraws its request before waitrequest drops does not lock the bridge; the response is discarded"""
        tb = await setup(dut, waits=6)
        s = tb.m.s
        tb.up_mon.relax_master = True
        for kind in ('w', 'r'):
            s.address.value = 0x2900
            s.writedata.value = 0x29002900
            s.byteenable.value = 0xF
            s.write.value = 1 if kind == 'w' else 0
            s.read.value = 0 if kind == 'w' else 1
            await FallingEdge(dut.i_clk)
            await FallingEdge(dut.i_clk)
            tb.m.init()                       # withdrawn: a protocol violation
            for _ in range(20):
                await Timer(T_SAMPLE_NS, 'ns')
                assert val(dut.up_waitrequest) == 1, 'response to a withdrawn request'
                await FallingEdge(dut.i_clk)
            # the withdrawn request reached the slave exactly once
            log = tb.sl.take_log()
            assert [(e['kind'], e['addr']) for e in log] == [(kind, 0x2900)], log
            tb.ref = dict(tb.sl.mem)
        tb.up_mon.relax_master = False
        tb.sl.fixed_waits(0)
        await tb.write(0x2904, 0x29042904)
        assert (await tb.read(0x2904))[0] == 0x29042904
        tb.finish()


if UP == 'wb':

    @cocotb.test()
    async def test_up_wb_100_no_cycle_is_ignored(dut):
        """WB-UP-001: STB without CYC, and CYC without STB, start nothing"""
        tb = await setup(dut)
        s = tb.m.s
        tb.up_mon.relax_master = True
        for i in range(40):
            s.cyc.value = i % 2
            s.stb.value = 1 - i % 2
            s.we.value = tb.rng.getrandbits(1)
            s.adr.value = tb.rng.getrandbits(32)
            s.wdat.value = tb.rng.getrandbits(32)
            s.sel.value = tb.rng.getrandbits(4)
            await Timer(T_SAMPLE_NS, 'ns')
            assert dn_idle(dut) and val(dut.up_ack) == 0 and val(dut.up_err) == 0
            await FallingEdge(dut.i_clk)
        tb.m.init()
        await FallingEdge(dut.i_clk)
        tb.up_mon.relax_master = False
        await tb.write(0x2100, 0x21002100)
        await tb.read(0x2100)
        tb.finish()

    @cocotb.test()
    async def test_up_wb_101_termination(dut):
        """WB-UP-002: every transfer ends with exactly one ACK, or one ERR for a failed request, never both"""
        tb = await setup(dut, waits='random')
        for i in range(30):
            addr = 0x0000E000 + 4 * i if i % 3 == 0 else 0x2300 + 4 * (i % 8)
            await tb.write(addr, i)
            await tb.read(addr)
        tb.finish()

    @cocotb.test()
    async def test_up_wb_102_aborted_cycle(dut):
        """WB-UP-003: a cycle aborted by dropping CYC is forgotten; the next cycle works"""
        tb = await setup(dut, waits=8)
        s = tb.m.s
        tb.up_mon.relax_master = True
        for kind in ('w', 'r'):
            s.cyc.value = 1
            s.stb.value = 1
            s.we.value = 1 if kind == 'w' else 0
            s.adr.value = 0x2400
            s.wdat.value = 0x24002400
            s.sel.value = 0xF
            await FallingEdge(dut.i_clk)
            await FallingEdge(dut.i_clk)
            tb.m.init()                   # abort: CYC low before the acknowledge
            for _ in range(20):
                await Timer(T_SAMPLE_NS, 'ns')
                assert val(dut.up_ack) == 0 and val(dut.up_err) == 0, 'response to an aborted cycle'
                await FallingEdge(dut.i_clk)
            # the aborted transfer may have reached the slave
            tb.sl.take_log()
            tb.ref = dict(tb.sl.mem)
        tb.up_mon.relax_master = False
        tb.sl.fixed_waits(0)
        await tb.write(0x2404, 0x24042404)
        assert (await tb.read(0x2404))[0] == 0x24042404
        tb.finish()

    if WB_PIPELINED:

        @cocotb.test()
        async def test_up_wb_103_stall(dut):
            """WB-UP-004: (pipelined) STALL is low only when a request can be taken, high while one is executed"""
            tb = await setup(dut, waits=4)
            s = tb.m.s
            await Timer(T_SAMPLE_NS, 'ns')
            assert val(dut.up_stall) == 0, 'STALL must be low while idle'
            await FallingEdge(dut.i_clk)
            task = cocotb.start_soon(tb.write(0x2500, 0x25002500))
            stalled = 0
            while not task.done():
                await Timer(T_SAMPLE_NS, 'ns')
                if val(dut.up_stall):
                    stalled += 1
                await FallingEdge(dut.i_clk)
            await task
            assert stalled >= 4, f'STALL was high for {stalled} cycles while a slow request was executed'
            tb.finish()

        @cocotb.test()
        async def test_up_wb_105_requests_follow_stall(dut):
            """WB-UP-006: (pipelined) a master that issues the next request while one is outstanding gets each request executed exactly once, in order"""
            tb = await setup(dut, waits=3)
            s = tb.m.s
            ops = [Op('w', 0x2A00 + 4 * i, 0x2A000000 + i) for i in range(4)] + \
                  [Op('r', 0x2A00 + 4 * i) for i in range(4)]
            for op in ops:
                tb.expect(op)
            pending = list(ops)
            outstanding, results = [], []
            s.cyc.value = 1
            for _ in range(400):
                if pending:
                    op = pending[0]
                    s.stb.value = 1
                    s.we.value = 1 if op.kind == 'w' else 0
                    s.adr.value = op.addr
                    s.wdat.value = op.data
                    s.sel.value = 0xF
                else:
                    s.stb.value = 0
                await Timer(T_SAMPLE_NS, 'ns')
                stall, ack, err, rdat = val(dut.up_stall), val(dut.up_ack), val(dut.up_err), val(dut.up_rdat)
                if ack or err:
                    done = outstanding.pop(0)
                    results.append((done, rdat if (ack and done.kind == 'r') else 0, bool(err)))
                if pending and not stall:
                    outstanding.append(pending.pop(0))
                await FallingEdge(dut.i_clk)
                if not pending and not outstanding:
                    break
            tb.m.init()
            assert len(results) == len(ops), f'{len(results)} of {len(ops)} requests completed'
            for op, data, err in results:
                tb.check_result(op, data, err)
            tb.check_dn(ops)
            tb.finish()
    else:

        @cocotb.test()
        async def test_up_wb_104_classic_stall_low(dut):
            """WB-UP-005: (classic) STALL is driven low in every cycle"""
            tb = await setup(dut, waits='random')

            async def watch():
                while True:
                    await Timer(T_SAMPLE_NS, 'ns')
                    assert val(dut.up_stall) == 0, 'STALL high on a classic interface'
                    await FallingEdge(dut.i_clk)

            w = cocotb.start_soon(watch())
            await tb.sequence([tb.random_op([0x2600 + 4 * i for i in range(8)], errors=True) for _ in range(40)])
            w.cancel()
            tb.finish()


if UP == 'obi':

    @cocotb.test()
    async def test_up_obi_100_no_req_is_ignored(dut):
        """OBI-UP-001: address-phase activity with req low starts nothing and gets no response"""
        tb = await setup(dut)
        s = tb.m.s
        for _ in range(40):
            s.req.value = 0
            s.we.value = tb.rng.getrandbits(1)
            s.addr.value = tb.rng.getrandbits(32)
            s.wdata.value = tb.rng.getrandbits(32)
            s.be.value = tb.rng.getrandbits(4)
            await Timer(T_SAMPLE_NS, 'ns')
            assert dn_idle(dut) and val(dut.up_rvalid) == 0
            await FallingEdge(dut.i_clk)
        tb.m.init()
        await tb.write(0x2100, 0x21002100)
        await tb.read(0x2100)
        tb.finish()

    @cocotb.test()
    async def test_up_obi_101_gnt_and_rvalid(dut):
        """OBI-UP-002: gnt is high when idle and low while a request is executed; one rvalid per request"""
        tb = await setup(dut, waits=5)
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_gnt) == 1, 'gnt must be high while idle'
        await FallingEdge(dut.i_clk)
        task = cocotb.start_soon(tb.read(0x2700))
        busy_gnt, rvalids = [], 0
        await FallingEdge(dut.i_clk)          # the request was granted at this edge
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            busy_gnt.append(val(dut.up_gnt))
            rvalids += val(dut.up_rvalid)
            await FallingEdge(dut.i_clk)
        await task
        assert rvalids == 1, f'{rvalids} rvalid cycles for one request'
        assert not any(busy_gnt[:-1]), f'gnt high while the request was executed: {busy_gnt}'
        tb.finish()

    @cocotb.test()
    async def test_up_obi_103_next_request_waits_for_gnt(dut):
        """OBI-UP-004: a request presented while another one is outstanding waits for gnt and is executed exactly once, in order"""
        tb = await setup(dut, waits=3)
        s = tb.m.s
        ops = [Op('w', 0x2B00 + 4 * i, 0x2B000000 + i) for i in range(3)] + \
              [Op('r', 0x2B00 + 4 * i) for i in range(3)]
        for op in ops:
            tb.expect(op)
        pending = list(ops)
        outstanding, results = [], []
        for _ in range(400):
            if pending:
                op = pending[0]
                s.req.value = 1
                s.we.value = 1 if op.kind == 'w' else 0
                s.addr.value = op.addr
                s.wdata.value = op.data
                s.be.value = 0xF
            else:
                s.req.value = 0
            await Timer(T_SAMPLE_NS, 'ns')
            gnt, rvalid, err, rdata = val(dut.up_gnt), val(dut.up_rvalid), val(dut.up_err), val(dut.up_rdata)
            if rvalid:
                done = outstanding.pop(0)
                results.append((done, rdata if (done.kind == 'r' and not err) else 0, bool(err)))
            if pending and gnt:
                outstanding.append(pending.pop(0))
            await FallingEdge(dut.i_clk)
            if not pending and not outstanding:
                break
        tb.m.init()
        assert len(results) == len(ops), f'{len(results)} of {len(ops)} requests completed'
        for op, data, err in results:
            tb.check_result(op, data, err)
        tb.check_dn(ops)
        tb.finish()

    @cocotb.test()
    async def test_up_obi_102_write_response(dut):
        """OBI-UP-003: writes get a response too, with err for a failed write"""
        tb = await setup(dut)
        assert not await tb.write(0x2800, 1)
        assert await tb.write(0x0000E000, 2)
        assert await tb.write(0x0000D000, 3)
        assert not await tb.write(0x0000C000, 4)
        tb.finish()


# =============================================================================
# Group 7 - Downstream protocol specific
# =============================================================================
if DN == 'axi':

    @cocotb.test()
    async def test_dn_axi_200_channel_accept_order(dut):
        """AXI-DN-001: the slave may accept AW and W in any order and with any delay"""
        tb = await setup(dut)
        n = 0
        for aw in range(0, 5):
            for w in range(0, 5):
                n += 1
                tb.sl.delays_fn = lambda aw=aw, w=w: dict(aw=aw, w=w, b=0, ar=0, r=0)
                await tb.write(0x4100 + 4 * (n % 4), 0x41000000 + n)
        for i in range(4):
            await tb.read(0x4100 + 4 * i)
        tb.finish()

    @cocotb.test()
    async def test_dn_axi_201_response_delays(dut):
        """AXI-DN-002: BVALID/RVALID may come any time after the request"""
        tb = await setup(dut)
        for b in (0, 1, 2, 7, 25):
            for r in (0, 1, 3, 30):
                tb.sl.delays_fn = lambda b=b, r=r: dict(aw=1, w=0, b=b, ar=r % 3, r=r)
                await tb.write(0x4200, (b << 8) | r)
                assert (await tb.read(0x4200))[0] == (b << 8) | r
        tb.finish()

    @cocotb.test()
    async def test_dn_axi_202_decerr(dut):
        """AXI-DN-003: DECERR is reported upstream exactly like SLVERR"""
        tb = await setup(dut)
        tb.sl.err_resp = AXI_DECERR
        assert await tb.write(0x0000E000, 1) == WRITE_ERRS
        data, err = await tb.read(0x0000E004)
        assert err and data == 0
        assert not await tb.write(0x4300, 0x43)
        tb.finish()

    @cocotb.test()
    async def test_dn_axi_203_valid_held_until_ready(dut):
        """AXI-DN-004: AWVALID/WVALID/ARVALID drop one by one, each on its own handshake"""
        tb = await setup(dut)
        tb.sl.delays_fn = lambda: dict(aw=6, w=2, b=0, ar=5, r=0)
        task = cocotb.start_soon(tb.write(0x4400, 0x44004400))
        seen = set()
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            seen.add((val(dut.dn_awvalid), val(dut.dn_wvalid)))
            await FallingEdge(dut.i_clk)
        assert (1, 1) in seen and (1, 0) in seen, f'W must complete while AW still waits: {seen}'
        tb.sl.delays_fn = lambda: dict(aw=1, w=7, b=0, ar=5, r=0)
        task = cocotb.start_soon(tb.write(0x4404, 0x44044404))
        seen = set()
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            seen.add((val(dut.dn_awvalid), val(dut.dn_wvalid)))
            await FallingEdge(dut.i_clk)
        assert (0, 1) in seen, f'AW must complete while W still waits: {seen}'
        await tb.read(0x4400)
        tb.finish()


if DN == 'apb':

    @cocotb.test()
    async def test_dn_apb_200_setup_access_sequence(dut):
        """APB-DN-001: one setup cycle, then access until PREADY, then PSEL low"""
        tb = await setup(dut)

        async def phases_of(tasks):
            """(PSEL, PENABLE, PWRITE) of every cycle from the first to the last one with PSEL high."""
            phases = []
            while not all(task.done() for task in tasks):
                await Timer(T_SAMPLE_NS, 'ns')
                assert val(dut.dn_psel) == 1 or val(dut.dn_penable) == 0, 'PENABLE without PSEL'
                phases.append((val(dut.dn_psel), val(dut.dn_penable), val(dut.dn_pwrite)))
                await FallingEdge(dut.i_clk)
            while phases and phases[0][0] == 0:
                phases.pop(0)
            while phases and phases[-1][0] == 0:
                phases.pop()
            return phases

        def transfer(write, waits):
            return [(1, 0, int(write))] + [(1, 1, int(write))] * (waits + 1)

        for waits in (0, 1, 3):
            tb.sl.fixed_waits(waits)
            phases = await phases_of([cocotb.start_soon(tb.write(0x5100, 0x51000000 + waits))])
            assert phases == transfer(True, waits), f'write, {waits} wait states: {phases}'
            phases = await phases_of([cocotb.start_soon(tb.read(0x5100))])
            assert phases == transfer(False, waits), f'read, {waits} wait states: {phases}'
            if UP != 'axi':
                continue
            # A transfer of the other direction is already waiting upstream:
            # its setup phase follows the last access cycle, PSEL stays high
            for first in ('w', 'r'):
                # the direction that did not run last goes first
                if first == 'w':
                    await tb.read(0x5104)
                else:
                    await tb.write(0x5104, waits)
                wop = Op('w', 0x5108, 0x51080000 + waits)
                rop = Op('r', 0x510C)
                ops = [wop, rop] if first == 'w' else [rop, wop]
                for op in ops:
                    tb.expect(op)
                tw = cocotb.start_soon(tb.m.write(wop.addr, wop.data))
                tr = cocotb.start_soon(tb.m.read(rop.addr))
                phases = await phases_of([tw, tr])
                assert phases == transfer(first == 'w', waits) + transfer(first != 'w', waits), \
                    f'{first} with the other direction queued, {waits} wait states: {phases}'
                tb.check_result(wop, 0, tw.result())
                tb.check_result(rop, *tr.result())
                tb.check_dn(ops)
        tb.finish()

    @cocotb.test()
    async def test_dn_apb_201_pslverr_ignored_before_pready(dut):
        """APB-DN-002: PSLVERR/PRDATA/PREADY garbage outside the completing cycle is ignored"""
        tb = await setup(dut, waits=7)
        assert tb.sl.garbage_idle
        for i in range(20):
            assert not await tb.write(0x5200 + 4 * (i % 4), i)
            data, err = await tb.read(0x5200 + 4 * (i % 4))
            assert not err and data == i
        tb.finish()

    # an AHB-Lite master cannot express a write without byte lanes, and an
    # APB3 downstream port rejects it
    if not APB3 and UP != 'ahb':

        @cocotb.test()
        async def test_dn_apb_202_zero_strobe_write(dut):
            """APB-DN-003: a write without byte lanes is still a transfer, with PSTRB = 0000"""
            tb = await setup(dut)
            await tb.write(0x5300, 0x53005300)
            before = tb.dn_mon.transfers
            op = Op('w', 0x5300, 0xFFFFFFFF, strb=0)
            tb.expect(op)
            err = await tb.m.write(op.addr, op.data, 0)
            tb.check_result(op, 0, err)
            assert tb.dn_mon.transfers == before + 1, 'no APB transfer for the write without byte lanes'
            assert [(e['kind'], e['addr'], e['strb']) for e in tb.sl.log] == [('w', 0x5300, 0)], tb.sl.log
            tb.check_dn([op])
            assert (await tb.read(0x5300))[0] == 0x53005300
            tb.finish()

    if APB3:

        @cocotb.test()
        async def test_dn_apb_210_partial_write_rejected(dut):
            """APB-DN-004: with an APB3 slave a partial write is an error and never reaches the slave"""
            tb = await setup(dut)
            await tb.write(0x5400, 0x54005400)
            for strb in tb.legal_strbs:
                before = tb.dn_mon.transfers
                err = await tb.write(0x5400, 0xFFFFFFFF if strb != 0xF else 0x54005400, strb=strb)
                assert err == (strb != 0xF)
                assert tb.dn_mon.transfers == before + (1 if strb == 0xF else 0)
            assert (await tb.read(0x5400))[0] == 0x54005400
            tb.finish()


if DN == 'ahb':

    @cocotb.test()
    async def test_dn_ahb_200_single_nonseq_transfers(dut):
        """AHB-DN-001: every transfer is NONSEQ/SINGLE; only the transfers of one split write are pipelined"""
        tb = await setup(dut, waits='random')
        task = cocotb.start_soon(tb.sequence([tb.random_op([0x6100, 0x6104, 0x6108]) for _ in range(80)]))
        data_phase = None          # (address, write) of the transfer in its data phase
        pipelined = 0
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            htrans, hready = val(dut.dn_htrans), val(dut.dn_hreadyout)
            haddr, hwrite = val(dut.dn_haddr), val(dut.dn_hwrite)
            assert htrans in (0, 2) and val(dut.dn_hburst) == 0
            assert val(dut.dn_hsel) == 1 and val(dut.dn_hready) == hready
            if data_phase is not None and htrans == 2:
                # an address phase during a data phase: the next part of the same write
                assert UP != 'ahb', 'an AHB-Lite upstream write is never split'
                assert hwrite == 1 and data_phase[1] == 1, 'only writes are pipelined'
                assert haddr >> 2 == data_phase[0] >> 2 and haddr > data_phase[0], \
                    f'pipelined address phase 0x{haddr:08X} is not a later part of 0x{data_phase[0]:08X}'
                pipelined += 1
            if hready:
                data_phase = (haddr, hwrite) if htrans == 2 else None
            await FallingEdge(dut.i_clk)
        assert UP == 'ahb' or IGNORE_PSTRB or pipelined > 0
        tb.finish()

    if UP != 'ahb':

        @cocotb.test()
        async def test_dn_ahb_201_strobe_decomposition(dut):
            """AHB-DN-002: every byte-lane pattern becomes the minimal aligned transfer sequence"""
            tb = await setup(dut, waits='random')
            expected_count = {0b0000: 0, 0b1111: 1, 0b0011: 1, 0b1100: 1, 0b0110: 2, 0b0111: 2,
                              0b1110: 2, 0b1011: 2, 0b1101: 2, 0b1001: 2, 0b0101: 2, 0b1010: 2}
            for strb in ALL_STRBS:
                before = tb.dn_mon.transfers
                await tb.write(0x6200 + 4 * strb, 0x87654321, strb=strb)
                count = tb.dn_mon.transfers - before
                if not IGNORE_PSTRB:
                    assert count == expected_count.get(strb, 1), f'strb {strb:04b}: {count} transfers'
                    assert (await tb.read(0x6200 + 4 * strb))[0] == \
                        merge(mem_default(0x6200 + 4 * strb), 0x87654321, strb)
            tb.finish()

        @cocotb.test()
        async def test_dn_ahb_202_error_in_split_write(dut):
            """AHB-DN-003: an ERROR in a split write stops it; earlier parts stay written"""
            tb = await setup(dut)
            if IGNORE_PSTRB:
                tb.finish()
                return
            # lane 2 of every word at 0x63xx fails
            fn = lambda addr, write: write and (addr & 0xFF03) == 0x6302
            tb.err_fn = tb.sl.err_fn = fn
            await tb.write(0x6300, 0x11111111, strb=0b1011)      # bytes 0-1 (half), byte 3: ok
            assert await tb.write(0x6304, 0x22222222, strb=0b0101)  # byte 0 ok, byte 2 fails
            assert await tb.write(0x6308, 0x33333333, strb=0b1100)  # half at lane 2 fails
            assert await tb.write(0x630C, 0x44444444, strb=0b0100)
            assert await tb.write(0x6310, 0x55555555, strb=0b0110)  # byte 1 ok, byte 2 fails
            assert not await tb.write(0x6314, 0x66666666, strb=0b1111)  # word at lane 0: ok
            assert (await tb.read(0x6304))[0] == merge(mem_default(0x6304), 0x22222222, 0b0001)
            assert (await tb.read(0x6310))[0] == merge(mem_default(0x6310), 0x55555555, 0b0010)
            tb.finish()

        @cocotb.test()
        async def test_dn_ahb_205_split_write_is_pipelined(dut):
            """AHB-DN-006: the address phase of the second transfer of a split write overlaps the data phase of the first"""
            tb = await setup(dut)
            if IGNORE_PSTRB:
                tb.finish()
                return
            async def traced_write(addr, data, strb):
                task = cocotb.start_soon(tb.write(addr, data, strb=strb))
                trace = []
                while not task.done():
                    await Timer(T_SAMPLE_NS, 'ns')
                    trace.append((val(dut.dn_htrans), val(dut.dn_hreadyout)))
                    await FallingEdge(dut.i_clk)
                return trace

            for waits in (0, 1, 4):
                tb.sl.fixed_waits(waits)
                single = await traced_write(0x6600, 0x66000000 + waits, 0xF)
                for strb in (0b0101, 0b0110, 0b1001, 0b1010, 0b0111, 0b1110, 0b1011, 0b1101):
                    trace = await traced_write(0x6604, 0x12345678 ^ strb, strb)
                    first = trace.index((2, 1))
                    assert trace[first + 1][0] == 2, f'strb {strb:04b}: second address phase is late: {trace}'
                    # one data phase more than a single transfer, nothing else
                    assert len(trace) == len(single) + 1 + waits, \
                        f'strb {strb:04b}: {len(trace)} cycles, single write {len(single)}: {trace}'
            tb.finish()

        @cocotb.test()
        async def test_dn_ahb_206_error_cancels_pipelined_transfer(dut):
            """AHB-DN-007: an ERROR response cancels the address phase of a split write that is already on the bus"""
            tb = await setup(dut)
            if IGNORE_PSTRB:
                tb.finish()
                return
            # lane 0 of every word at 0x67xx fails
            fn = lambda addr, write: write and (addr & 0xFF03) == 0x6700
            tb.err_fn = tb.sl.err_fn = fn
            n = 0
            for waits in (0, 1, 3):
                tb.sl.fixed_waits(waits)
                for strb in (0b0101, 0b1001, 0b0111, 0b1101, 0b1011):
                    n += 1
                    # the first transfer fails: the second one must never reach the slave
                    assert await tb.write(0x6700 + 4 * n, 0xFFFFFFFF, strb=strb)
                    assert (await tb.read(0x6700 + 4 * n))[0] == mem_default(0x6700 + 4 * n)
                    # and the bridge carries on normally
                    assert not await tb.write(0x6700 + 4 * n, 0xA5A5A5A5, strb=0b1010)
                    assert (await tb.read(0x6700 + 4 * n))[0] == merge(mem_default(0x6700 + 4 * n), 0xA5A5A5A5, 0b1010)
            tb.finish()

        # an APB3 master (G_USE_PSTRB = false) cannot express a write without byte lanes
        if not IGNORE_PSTRB:

            @cocotb.test()
            async def test_dn_ahb_207_write_without_byte_lanes(dut):
                """AHB-DN-008: a write without byte lanes completes OKAY without any AHB-Lite transfer"""
                tb = await setup(dut, waits='random')
                await tb.write(0x6800, 0x68A1B2C3)
                await tb.write(0x6804, 0x68D4E5F6)
                image = dict(tb.sl.mem)
                before = tb.dn_mon.transfers
                # also where the slave would answer a transfer with ERROR
                for n, addr in enumerate((0x6800, 0x6803, 0x6804, 0x0000E000, 0x0000D008, 0xFFFFFFFC)):
                    op = Op('w', addr, 0xFFFFFFFF ^ n, strb=0, prot=n % 8)
                    tb.expect(op)
                    task = cocotb.start_soon(tb.m.write(op.addr, op.data, 0, op.prot))
                    extra = 4
                    while extra:
                        await Timer(T_SAMPLE_NS, 'ns')
                        assert val(dut.dn_htrans) == 0, \
                            f'HTRANS = {val(dut.dn_htrans)} for a write without byte lanes to 0x{addr:08X}'
                        await FallingEdge(dut.i_clk)
                        if task.done():
                            extra -= 1
                    assert task.result() is False, f'error response for a write without byte lanes to 0x{addr:08X}'
                    tb.check_result(op, 0, task.result())
                    tb.check_axi_resp(op)
                    assert tb.sl.log == [], tb.sl.log
                    tb.check_dn([op])
                assert tb.dn_mon.transfers == before, 'the monitor saw a downstream transfer'
                assert tb.sl.mem == image, 'the slave memory changed'
                # back to back with other transfers: they are not disturbed
                ops = []
                for i in range(8):
                    ops += [Op('w', 0x6800 + 4 * (i % 2), 0x01020304 * (i + 1)),
                            Op('w', 0x6800 + 4 * (i % 2), 0xFFFFFFFF, strb=0),
                            Op('r', 0x6800 + 4 * (i % 2)),
                            Op('w', 0x6804, 0xFFFFFFFF, strb=0)]
                await tb.sequence(ops)
                assert tb.dn_mon.transfers == before + 16
                tb.finish()

    @cocotb.test()
    async def test_dn_ahb_203_bus_not_ready_in_address_phase(dut):
        """AHB-DN-004: NONSEQ is held until HREADY accepts the address phase"""
        tb = await setup(dut)
        tb.dn_mon.strict_slave = False
        for stall in (1, 2, 6):
            tb.sl.idle_stall = stall + 12
            task = cocotb.start_soon(tb.write(0x6400, 0x64000000 + stall))
            held = 0
            while not task.done():
                await Timer(T_SAMPLE_NS, 'ns')
                if val(dut.dn_htrans) == 2:
                    held += 1
                await FallingEdge(dut.i_clk)
            assert held > 1, 'NONSEQ must be held while HREADY is low'
            tb.sl.idle_stall = 0
            assert (await tb.read(0x6400))[0] == 0x64000000 + stall
        tb.finish()

    @cocotb.test()
    async def test_dn_ahb_204_error_two_cycles_from_slave(dut):
        """AHB-DN-005: during the two-cycle ERROR response of the slave the bridge starts no new transfer"""
        tb = await setup(dut)

        async def run_failing(fop, qop=None):
            """
            Runs `fop`; `qop` is presented upstream in the same cycle and has
            to wait for it. Returns the downstream bus cycle by cycle.
            """
            ops = [fop] if qop is None else [fop, qop]
            for op in ops:
                tb.expect(op)
            tasks = [cocotb.start_soon(tb.m.write(op.addr, op.data, op.strb) if op.kind == 'w' else
                                       tb.m.read(op.addr)) for op in ops]
            trace = []
            while not all(task.done() for task in tasks):
                await Timer(T_SAMPLE_NS, 'ns')
                cycle = dict(htrans=val(dut.dn_htrans), hready=val(dut.dn_hreadyout), hresp=val(dut.dn_hresp),
                             hwrite=val(dut.dn_hwrite), haddr=val(dut.dn_haddr))
                if UP == 'axi':
                    # low: the request is held in the bridge
                    cycle['r_ready'] = val(dut.up_arready)
                    cycle['w_ready'] = val(dut.up_awready) | val(dut.up_wready)
                trace.append(cycle)
                await FallingEdge(dut.i_clk)
            for op, task in zip(ops, tasks):
                if op.kind == 'w':
                    tb.check_result(op, 0, task.result())
                else:
                    tb.check_result(op, *task.result())
                tb.check_axi_resp(op)
            tb.check_dn(ops)
            return trace

        def error_response(trace):
            """Index of the first cycle of the one ERROR response in `trace`."""
            first = [i for i, c in enumerate(trace) if c['hresp'] == 1 and c['hready'] == 0]
            assert len(first) == 1, f'{len(first)} ERROR responses: {trace}'
            second = trace[first[0] + 1]
            assert second['hresp'] == 1 and second['hready'] == 1, trace
            return first[0]

        n = 0
        for waits in (0, 2):
            tb.sl.fixed_waits(waits)
            # nothing else to do: IDLE through both cycles
            for kind in ('r', 'w'):
                trace = await run_failing(Op(kind, 0x0000E000, 0xBAD0BAD0))
                i = error_response(trace)
                assert [c['htrans'] for c in trace[i:]] == [0] * len(trace[i:]), \
                    f'{kind}, {waits} wait states: HTRANS during and after ERROR {[c["htrans"] for c in trace[i:]]}'
            if UP != 'axi':
                continue               # only AXI4-Lite can present a request during a transfer
            # the next request is already waiting in the bridge
            for kind in ('w', 'r'):
                n += 1
                # the direction that did not run last goes first
                if kind == 'w':
                    qop = Op('r', 0x6500)
                    await tb.read(0x6500)
                else:
                    qop = Op('w', 0x6504, 0x65040000 + n)
                    await tb.write(0x6504, n)
                trace = await run_failing(Op(kind, 0x0000E000 + 4 * n, 0xBAD0BAD0), qop)
                i = error_response(trace)
                what = f'{kind} with a queued {qop.kind}, {waits} wait states'
                held = 'r_ready' if qop.kind == 'r' else 'w_ready'
                assert trace[i]['htrans'] == 0 and trace[i + 1]['htrans'] == 0, \
                    f'{what}: HTRANS {trace[i]["htrans"]}, {trace[i + 1]["htrans"]} during the ERROR response'
                assert trace[i][held] == 0 and trace[i + 1][held] == 0, \
                    f'{what}: the next request was not waiting during the ERROR response'
                later = [c for c in trace[i + 2:] if c['htrans'] != 0]
                assert later and (later[0]['hwrite'], later[0]['haddr']) == (int(qop.kind == 'w'), qop.addr), \
                    f'{what}: no address phase of the queued transfer after the ERROR response'

        if UP != 'ahb' and not IGNORE_PSTRB:
            # The first transfer of a split write fails. The address phase of
            # the second one is on the bus by then (pipelined, it shows in the
            # first ERROR cycle, where HREADY is low and nothing is accepted);
            # the bridge withdraws it in the second cycle.
            fn = lambda addr, write: write and (addr & 0xFF03) == 0x6500
            tb.err_fn = tb.sl.err_fn = fn
            for waits in (0, 1, 3):
                tb.sl.fixed_waits(waits)
                for strb, second in ((0b0101, 2), (0b1001, 3), (0b0111, 2), (0b1011, 3), (0b1101, 2)):
                    n += 1
                    addr = 0x6500 + 4 * (n % 8)
                    fop = Op('w', addr, tb.rng.getrandbits(32), strb=strb)
                    qop = None
                    if UP == 'axi':
                        qop = Op('r', 0x6580)
                        await tb.read(0x6580)
                    trace = await run_failing(fop, qop)
                    i = error_response(trace)
                    what = f'split write {strb:04b}, {waits} wait states'
                    assert (trace[i]['htrans'], trace[i]['hwrite'], trace[i]['haddr']) == (2, 1, addr | second), \
                        f'{what}: first ERROR cycle {trace[i]}'
                    assert trace[i + 1]['htrans'] == 0, \
                        f'{what}: HTRANS {trace[i + 1]["htrans"]} in the second ERROR cycle'
                    later = [c for c in trace[i + 2:] if c['htrans'] != 0]
                    if qop is None:
                        assert not later, f'{what}: address phase after the ERROR response: {later}'
                    else:
                        assert trace[i]['r_ready'] == 0 and trace[i + 1]['r_ready'] == 0
                        assert later and (later[0]['hwrite'], later[0]['haddr']) == (0, qop.addr), \
                            f'{what}: the queued read must be the next address phase'
        tb.finish()



if DN == 'avalon':

    @cocotb.test()
    async def test_dn_avalon_200_request_held(dut):
        """AVALON-DN-001: read/write, address, byteenable and writedata are held until waitrequest drops"""
        tb = await setup(dut, waits='random')
        await tb.sequence([tb.random_op([0x3000 + 4 * i for i in range(8)]) for _ in range(60)])
        assert tb.dn_mon.violations == []
        tb.finish()

    @cocotb.test()
    async def test_dn_avalon_201_read_error_codes(dut):
        """AVALON-DN-002: SLVERROR and DECODEERROR both fail the read; writes cannot fail"""
        tb = await setup(dut)
        for resp in (AVALON_SLVERR, AVALON_DECODEERR):
            tb.sl.err_resp = resp
            data, err = await tb.read(0x0000E000)
            assert err and data == 0
            assert not await tb.write(0x0000E004, 0xE004)
            assert (await tb.read(0x0000D004))[1] is False
        tb.finish()


if DN == 'wb':

    @cocotb.test()
    async def test_dn_wb_200_cycle_shape(dut):
        """WB-DN-001: one cycle per transfer, held until the acknowledge (classic) or the STALL handshake (pipelined)"""
        tb = await setup(dut, waits='random')
        await tb.sequence([tb.random_op([0x3100 + 4 * i for i in range(8)], errors=True) for _ in range(60)])
        assert tb.dn_mon.violations == []
        tb.finish()

    @cocotb.test()
    async def test_dn_wb_201_err(dut):
        """WB-DN-002: ERR fails the request; the next request is not affected"""
        tb = await setup(dut)
        for waits in (0, 3):
            tb.sl.fixed_waits(waits)
            assert await tb.write(0x0000E000, 1)
            data, err = await tb.read(0x0000E000)
            assert err and data == 0
            assert not await tb.write(0x3200, 0x3200)
            assert (await tb.read(0x3200))[0] == 0x3200
        tb.finish()

    if WB_PIPELINED:

        @cocotb.test()
        async def test_dn_wb_202_stall(dut):
            """WB-DN-003: (pipelined) STB stays high while STALL is high and drops in the cycle after the request was taken"""
            tb = await setup(dut)
            tb.sl.stall_fn = lambda: 5
            seen_stall = 0
            task = cocotb.start_soon(tb.write(0x3300, 0x33003300))
            while not task.done():
                await Timer(T_SAMPLE_NS, 'ns')
                if val(dut.dn_stb) and val(dut.dn_stall):
                    seen_stall += 1
                await FallingEdge(dut.i_clk)
            await task
            assert seen_stall == 5, f'STB was held for {seen_stall} stalled cycles, expected 5'
            tb.finish()


if DN == 'obi':

    @cocotb.test()
    async def test_dn_obi_200_req_held_until_gnt(dut):
        """OBI-DN-001: req and the address phase are held until gnt; one transfer is outstanding at a time"""
        tb = await setup(dut, waits='random')
        await tb.sequence([tb.random_op([0x3400 + 4 * i for i in range(8)], errors=True) for _ in range(60)])
        assert tb.dn_mon.violations == []
        tb.finish()

    @cocotb.test()
    async def test_dn_obi_201_late_gnt(dut):
        """OBI-DN-002: a late gnt and a late rvalid are both waited for"""
        tb = await setup(dut)
        for gnt_delay in (0, 1, 4, 9):
            tb.sl.stall_fn = lambda d=gnt_delay: d
            tb.sl.wait_fn = lambda d=gnt_delay: d
            await tb.write(0x3500, gnt_delay)
            assert (await tb.read(0x3500))[0] == gnt_delay
        tb.finish()

    @cocotb.test()
    async def test_dn_obi_203_rvalid_before_gnt_ignored(dut):
        """OBI-DN-004: an rvalid that arrives before the request was granted (a protocol violation) is ignored"""
        tb = await setup(dut)
        tb.sl.stall_fn = lambda: 4

        async def early_rvalid():
            while True:
                await FallingEdge(dut.i_clk)
                await Timer(1.5, 'ns')
                if val(dut.dn_req) and not val(dut.dn_gnt):
                    dut.dn_rvalid.value = 1
                    dut.dn_err.value = 1
                    dut.dn_rdata.value = 0xBADBAD00

        task = cocotb.start_soon(early_rvalid())
        await tb.write(0x3700, 0x37003700)
        data, err = await tb.read(0x3700)
        assert (data, err) == (0x37003700, False)
        task.cancel()
        tb.finish()

    @cocotb.test()
    async def test_dn_obi_202_err(dut):
        """OBI-DN-003: err fails the request, for reads and writes"""
        tb = await setup(dut)
        assert await tb.write(0x0000E000, 1)
        data, err = await tb.read(0x0000E000)
        assert err and data == 0
        assert not await tb.write(0x3600, 0x3600)
        tb.finish()


# =============================================================================
# Group 8 - Randomised stress
# =============================================================================
async def stress(dut, count, max_wait, p_zero, errors, seed_tag):
    tb = await setup(dut)
    tb.rng = random.Random(f'{BRIDGE}-{VARIANT}-{SEED}-{seed_tag}')
    tb.sl.random_waits(max_wait=max_wait, p_zero=p_zero)
    addrs = [0x8000 + 4 * i for i in range(12)] + [0x40000000, 0xFFFF0FFC, 0x00000000]
    remaining = count
    while remaining > 0:
        burst = min(remaining, tb.rng.choice([1, 1, 2, 5, 17]))
        ops = [tb.random_op(addrs, p_write=0.55, errors=errors) for _ in range(burst)]
        if UP == 'axi':
            for op in ops:
                if op.kind == 'w':
                    op.kw = dict(aw_delay=tb.rng.choice([0, 0, 1, 3]), w_delay=tb.rng.choice([0, 0, 1, 4]),
                                 b_delay=tb.rng.choice([0, 0, 1, 2]))
                else:
                    op.kw = dict(ar_delay=tb.rng.choice([0, 0, 2]), r_delay=tb.rng.choice([0, 0, 1, 3]))
        await tb.sequence(ops)
        remaining -= burst
        await tb.m.idle(tb.rng.choice([0, 0, 0, 1, 4]))
    # final sweep: the whole memory image through the bridge
    await tb.sequence([Op('r', a) for a in addrs])
    tb.finish()


@cocotb.test()
async def test_bridge_900_random_stress_fast_slave(dut):
    """BRIDGE-017: 500 random operations, zero wait-state slave"""
    await stress(dut, 500, max_wait=1, p_zero=1.0, errors=False, seed_tag='fast')


@cocotb.test()
async def test_bridge_901_random_stress_slow_slave(dut):
    """BRIDGE-017: 500 random operations, random slave wait states"""
    await stress(dut, 500, max_wait=6, p_zero=0.3, errors=False, seed_tag='slow')


@cocotb.test()
async def test_bridge_902_random_stress_with_errors(dut):
    """BRIDGE-017: 800 random operations with error responses mixed in"""
    await stress(dut, 800, max_wait=4, p_zero=0.5, errors=True, seed_tag='errors')


@cocotb.test()
async def test_bridge_999_functional_coverage(dut):
    """BRIDGE-018: every functional coverage bin of this suite was hit"""
    start_clock(dut)
    await FallingEdge(dut.i_clk)
    COV.save()
    hit, total = COV.summary()
    missing = COV.missing()
    dut._log.info(f'functional coverage {hit}/{total} bins')
    for m in missing:
        dut._log.warning(f'coverage bin never hit: {m}')
    assert not missing, f'{len(missing)} coverage bins never hit'
