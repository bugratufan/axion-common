"""
tb_axion_bus_mux_cocotb.py

cocotb test suite for axion_apb_mux and axion_ahb_lite_mux ($AXION_MUX = "apb"
or "ahb_lite"; $AXION_VARIANT = "offset" selects G_SUBTRACT_BASE = true).

DUT: one upstream port, four downstream ports with the address map

    slave 0   0x0000_1000 .. 0x0000_1FFF
    slave 1   0x0000_2000 .. 0x0000_20FF
    slave 2   0x8000_0000 .. 0xFFFF_FFFF
    slave 3   0x8000_0000 .. 0x8000_000F   (completely shadowed by slave 2)
    anything else is unmapped

Test bench: a master BFM upstream, four independent slave models with their
own memory, wait states and error map, a protocol monitor on every port and
a scoreboard that knows which slave has to see which transfer.

Tests are grouped:
  Group 1  - Reset, routing, range boundaries, priority
  Group 2  - Signal transparency
  Group 3  - Unmapped addresses (default response)
  Group 4  - Wait states, errors and isolation between slaves
  Group 5  - Back-to-back / pipelined traffic across slaves
  Group 6  - Protocol specific scenarios
  Group 7  - Randomised stress
"""

import os
import random

import cocotb
from cocotb.triggers import FallingEdge, Timer

from axion_bus_tb import (
    AHB_STRBS, ALL_STRBS, COV, HSIZE_BYTE, HSIZE_HALF, HSIZE_WORD, M32, MASTERS, MONITORS,
    SLAVES, T_SAMPLE_NS, AhbOp, ahb_strb, mem_default, merge, now_ns, prot_to_hprot, reset,
    start_clock, val,
)

MUX = os.environ.get('AXION_MUX', 'apb')
BUS = 'apb' if MUX == 'apb' else 'ahb'
OFFSET = os.environ.get('AXION_VARIANT', '') == 'offset'
SEED = int(os.environ.get('AXION_SEED', '1'))

# (base, last address) per slave, in priority order
RANGES = [(0x00001000, 0x00001FFF), (0x00002000, 0x000020FF),
          (0x80000000, 0xFFFFFFFF), (0x80000000, 0x8000000F)]
NUM = len(RANGES)
UNMAPPED = [0x00000000, 0x00000FFC, 0x00002100, 0x00003000, 0x00010000, 0x7FFFFFFC, 0x40001000]

COV.declare('scenario.target', ['slave0', 'slave1', 'slave2', 'unmapped'])
COV.declare('scenario.result', [f'{k}/{t}/{r}' for k in 'wr' for t in ('mapped', 'unmapped')
                                for r in ('ok', 'err') if not (t == 'unmapped' and r == 'ok')])
COV.declare('scenario.switch', [f'{a}>{b}' for a in ('0', '1', '2', 'u') for b in ('0', '1', '2', 'u')])
COV.declare('scenario.boundary', [f'slave{i}.{e}' for i in range(3) for e in ('first', 'last')])


def mux_err(addr, write):
    """
    Error map of the slave models in this suite (bits [7:4] of the address, so
    that every slave has error regions inside its range):
        0xE. error on reads and writes, 0xD. writes only, 0xC. reads only
    """
    region = (addr >> 4) & 0xF
    return region == 0xE or (region == 0xD and write) or (region == 0xC and not write)


def route(addr):
    """Index of the slave that owns `addr` (lowest index wins) or None."""
    for i, (lo, hi) in enumerate(RANGES):
        if lo <= addr <= hi:
            return i
    return None


def dn_addr(addr, idx):
    return (addr - RANGES[idx][0]) & M32 if OFFSET else addr


class Op:
    def __init__(self, kind, addr, data=0, strb=0xF, prot=0, **ahb):
        self.kind, self.addr, self.data, self.strb, self.prot = kind, addr & M32, data & M32, strb, prot
        self.ahb = ahb           # AHB-only: size, hprot, burst, seq
        self.target = None
        self.exp_err = False
        self.exp_data = 0
        self.exp = None
        # seen by the master / logged by the slave (filled in by MuxTB.sequence)
        self.rdata = self.err = self.waits = self.log = None

    @property
    def hprot(self):
        """AHB: HPROT follows the protection bits unless it is given explicitly."""
        return self.ahb.get('hprot', prot_to_hprot(self.prot))


class MuxTB:
    def __init__(self, dut):
        self.dut = dut
        start_clock(dut)
        self.m = MASTERS[BUS](dut, 'up')
        self.slaves = [SLAVES[BUS](dut, f'dn{i}') for i in range(NUM)]
        for i, sl in enumerate(self.slaves):
            sl.salt = 0x11111111 * (i + 1)
            sl.err_fn = mux_err
        self.up_mon = MONITORS[BUS](dut, 'up', 'dut_slave')
        # APB: during a transfer the upstream response is a combinational copy
        # of the slave response, and what a slave drives in the setup phase is
        # don't-care, so the bridge rules of the monitor (PREADY and PSLVERR
        # low in the setup phase) do not apply. Without PSEL the response is
        # fixed; that is checked every cycle by _apb_idle_check.
        self.up_mon.strict_slave = BUS == 'ahb'
        self.violations = []
        if BUS == 'apb':
            self._idle_task = cocotb.start_soon(self._apb_idle_check())
        self.dn_mons = [MONITORS[BUS](dut, f'dn{i}', 'dut_master') for i in range(NUM)]
        for mon in self.dn_mons:
            mon.bridge_rules = False
            mon.allow_withdraw = True
        # slave 3 is never selected: its bins cannot be hit and are checked explicitly
        for group in [g for g in COV.groups if g.startswith('dn3.')]:
            del COV.groups[group]
        self.refs = [dict() for _ in range(NUM)]
        self.rng = random.Random(f'{MUX}-{OFFSET}-{SEED}')
        self._last = 'u'

    async def start(self):
        await reset(self.dut)

    async def _apb_idle_check(self):
        """Without upstream PSEL the upstream response is PREADY = 1, PSLVERR = 0, PRDATA = 0."""
        dut = self.dut
        while True:
            await FallingEdge(dut.i_clk)
            await Timer(T_SAMPLE_NS, 'ns')
            if val(dut.up_psel, 0):
                continue
            got = (val(dut.up_pready), val(dut.up_pslverr), val(dut.up_prdata))
            if got != (1, 0, 0):
                self.violations.append(f'{now_ns()}ns up: PSEL low but (PREADY, PSLVERR, PRDATA) = {got}')

    def ref_read(self, idx, addr):
        return self.refs[idx].get(addr & ~3 & M32, mem_default(addr) ^ self.slaves[idx].salt)

    def expect(self, op):
        idx = route(op.addr)
        op.target = idx
        COV.hit('scenario.target', 'unmapped' if idx is None else f'slave{idx}')
        cur = 'u' if idx is None else str(idx)
        COV.hit('scenario.switch', f'{self._last}>{cur}')
        self._last = cur
        if idx is None:
            op.exp, op.exp_err, op.exp_data = None, True, 0
            return
        if op.addr & ~3 == RANGES[idx][0]:
            COV.hit('scenario.boundary', f'slave{idx}.first')
        if op.addr | 3 == RANGES[idx][1]:
            COV.hit('scenario.boundary', f'slave{idx}.last')
        addr = dn_addr(op.addr, idx)
        err = mux_err(addr, op.kind == 'w')
        if BUS == 'ahb':
            size = op.ahb.get('size', AHB_STRBS[op.strb][0] if op.kind == 'w' else HSIZE_WORD)
            lanes = ahb_strb(size, addr & 3)
        else:
            lanes = op.strb
        op.exp = dict(kind=op.kind, addr=addr, err=err, lanes=lanes)
        op.exp_err = err
        if op.kind == 'w':
            if not err:
                self.refs[idx][addr & ~3] = merge(self.ref_read(idx, addr), op.data, lanes)
        else:
            # APB PRDATA / AHB HRDATA of a failed read are whatever the slave drives
            op.exp_data = None if err else self.ref_read(idx, addr)

    def check_logs(self, ops):
        logs = [sl.take_log() for sl in self.slaves]
        for idx in range(NUM):
            expected = [op for op in ops if op.target == idx]
            assert len(logs[idx]) == len(expected), \
                f'slave {idx} saw {len(logs[idx])} transfers, expected {len(expected)}'
            for got, op in zip(logs[idx], expected):
                op.log = got
                exp = op.exp
                what = f'slave {idx}: {exp["kind"]} 0x{exp["addr"]:08X} (upstream 0x{op.addr:08X})'
                assert got['kind'] == exp['kind'], what
                assert got['addr'] == exp['addr'], f'{what}: address 0x{got["addr"]:08X}'
                assert got['err'] == exp['err'], what
                if BUS == 'apb':
                    assert got['prot'] == op.prot, f'{what}: PPROT {got["prot"]}'
                    if op.kind == 'w':
                        assert got['strb'] == op.strb, f'{what}: PSTRB {got["strb"]:04b}'
                        assert got['data'] == op.data, f'{what}: PWDATA 0x{got["data"]:08X}'
                else:
                    assert got['hprot'] == op.hprot, f'{what}: HPROT {got["hprot"]:04b}'
                    assert got['burst'] == op.ahb.get('burst', 0), f'{what}: HBURST {got["burst"]}'
                    if op.kind == 'w':
                        assert got['data'] == op.data, f'{what}: HWDATA 0x{got["data"]:08X}'

    def check_result(self, op, data, err):
        what = f'{op.kind} 0x{op.addr:08X}'
        assert err == op.exp_err, f'{what}: error {err}, expected {op.exp_err}'
        if op.kind == 'r' and op.exp_data is not None:
            assert data == op.exp_data, f'{what}: read 0x{data:08X}, expected 0x{op.exp_data:08X}'
        COV.hit('scenario.result',
                f'{op.kind}/{"unmapped" if op.target is None else "mapped"}/{"err" if err else "ok"}')

    def ahb_op(self, op):
        if op.kind == 'w':
            size, offs = AHB_STRBS[op.strb]
            size = op.ahb.get('size', size)
            addr = op.addr if 'size' in op.ahb else (op.addr & ~3) | offs
        else:
            size, addr = op.ahb.get('size', HSIZE_WORD), op.addr
        return AhbOp(op.kind, addr, op.data, size, op.hprot,
                     op.ahb.get('burst', 0), op.ahb.get('seq', False))

    def check_waits(self, ops):
        """The wait states the master saw are those of the slave that owns the transfer."""
        for op in ops:
            if op.target is None:
                exp = 1 if BUS == 'ahb' else 0      # default response
            else:
                # AHB: the first cycle of the two-cycle ERROR response is a wait state
                exp = op.log['waits'] + (1 if BUS == 'ahb' and op.log['err'] else 0)
            assert op.waits == exp, \
                f'{op.kind} 0x{op.addr:08X}: {op.waits} wait states at the master, expected {exp}'

    async def sequence(self, ops, on_error='continue'):
        for op in ops:
            if BUS == 'ahb' and op.kind == 'w' and 'size' not in op.ahb:
                op.addr = (op.addr & ~3) | AHB_STRBS[op.strb][1]
            self.expect(op)
        if BUS == 'ahb':
            ahb_ops = [self.ahb_op(op) for op in ops]
            results = await self.m.run(ahb_ops, on_error=on_error)
            for op, ahb_op, (data, err) in zip(ops, ahb_ops, results):
                op.rdata, op.err, op.waits = data, err, ahb_op.wait
                self.check_result(op, data, err)
        else:
            for op in ops:
                if op.kind == 'w':
                    _, err, waits = await self.m.transfer(True, op.addr, op.data, op.strb, op.prot)
                    op.rdata, op.err, op.waits = 0, err, waits
                else:
                    data, err, waits = await self.m.transfer(False, op.addr, prot=op.prot)
                    op.rdata, op.err, op.waits = data, err, waits
                self.check_result(op, op.rdata, op.err)
        self.check_logs(ops)
        self.check_waits(ops)

    async def write(self, addr, data, strb=0xF, prot=0, **ahb):
        op = Op('w', addr, data, strb, prot, **ahb)
        await self.sequence([op])
        return op

    async def read(self, addr, prot=0, **ahb):
        op = Op('r', addr, prot=prot, **ahb)
        await self.sequence([op])
        return op

    def random_addr(self, p_unmapped=0.15):
        rng = self.rng
        if rng.random() < p_unmapped:
            return rng.choice(UNMAPPED) + 4 * rng.randrange(4)
        idx = rng.choice([0, 0, 1, 1, 2, 2])
        lo, hi = RANGES[idx]
        span = min(hi - lo, 0xFFF)
        pick = rng.choice([lo, hi & ~3, lo + (rng.randrange(span + 1) & ~3)])
        if rng.random() < 0.15:
            pick = (lo + 0xC0 + 0x10 * rng.randrange(3)) | (pick & 0xC)
        return pick

    def random_op(self, **kw):
        rng = self.rng
        addr = self.random_addr(**kw)
        if rng.random() < 0.55:
            strbs = list(AHB_STRBS) if BUS == 'ahb' else ALL_STRBS
            return Op('w', addr, rng.getrandbits(32), rng.choice(strbs), rng.randrange(8))
        return Op('r', addr, prot=rng.randrange(8))

    def finish(self):
        violations = self.violations + self.up_mon.violations
        for comp in self.dn_mons + self.slaves:
            violations += comp.violations
        assert not violations, f'{len(violations)} protocol violation(s):\n  ' + '\n  '.join(violations[:20])
        for idx, sl in enumerate(self.slaves):
            assert sl.log == [], f'slave {idx}: unchecked transfers {sl.log}'
            assert sl.mem == self.refs[idx], f'slave {idx}: memory differs from the reference model'
        assert self.dn_mons[3].transfers == 0 and not self.slaves[3].mem, \
            'the shadowed slave 3 must never be selected'
        COV.save()


async def setup(dut, waits=None):
    tb = MuxTB(dut)
    for sl in tb.slaves:
        if waits == 'random':
            sl.random_waits()
        elif waits is not None:
            sl.fixed_waits(waits)
    await tb.start()
    return tb


def selects(dut):
    """Per-slave select as seen right now (APB: PSEL, AHB: HSEL and a transfer)."""
    if BUS == 'apb':
        return [val(getattr(dut, f'dn{i}_psel')) for i in range(NUM)]
    return [val(getattr(dut, f'dn{i}_hsel')) & (val(getattr(dut, f'dn{i}_htrans')) >> 1) for i in range(NUM)]


# =============================================================================
# Group 1 - Reset, routing, boundaries, priority
# =============================================================================
@cocotb.test()
async def test_mux_001_idle_selects_nobody(dut):
    """MUX-001: without an upstream transfer no slave is selected"""
    tb = await setup(dut)
    s = tb.m.s
    # the bus stays idle (APB: PSEL low, AHB: HTRANS = IDLE) while the address
    # points at every slave in turn and at unmapped addresses
    addrs = [0x00000000]
    for lo, hi in RANGES:
        addrs += [lo, lo + 0x40, hi & ~3, hi]
    addrs += UNMAPPED
    for addr in addrs:
        for write in (0, 1):
            if BUS == 'apb':
                s.paddr.value = addr
                s.pwrite.value = write
            else:
                s.haddr.value = addr
                s.hwrite.value = write
            for _ in range(3):
                await Timer(T_SAMPLE_NS, 'ns')
                assert selects(dut) == [0] * NUM, f'idle bus, address 0x{addr:08X}: selects {selects(dut)}'
                if BUS == 'apb':
                    assert val(dut.up_psel) == 0
                    assert all(val(getattr(dut, f'dn{i}_penable')) == 0 for i in range(NUM))
                else:
                    assert val(dut.up_htrans) == 0
                    assert val(dut.up_hreadyout) == 1 and val(dut.up_hresp) == 0
                await FallingEdge(dut.i_clk)
    tb.m.init()
    await FallingEdge(dut.i_clk)
    assert all(sl.log == [] for sl in tb.slaves), 'a slave model saw a transfer on an idle bus'
    assert all(m.transfers == 0 for m in tb.dn_mons + [tb.up_mon])
    tb.finish()


@cocotb.test()
async def test_mux_002_routing(dut):
    """MUX-002: a transfer reaches exactly the slave that owns the address"""
    tb = await setup(dut)
    for idx in range(3):
        lo, hi = RANGES[idx]
        for addr in (lo, lo + 4, lo + 0x80, hi & ~3):
            before = [m.transfers for m in tb.dn_mons]
            await tb.write(addr, 0xA0000000 + addr % 0x1000)
            op = await tb.read(addr)
            after = [m.transfers for m in tb.dn_mons]
            assert [a - b for a, b in zip(after, before)] == [2 if i == idx else 0 for i in range(NUM)]
            assert op.exp_data == 0xA0000000 + addr % 0x1000
    tb.finish()


@cocotb.test()
async def test_mux_003_read_data_comes_from_selected_slave(dut):
    """MUX-003: read data, ready and error are taken from the selected slave only"""
    tb = await setup(dut)
    # every slave holds different data at the same offset
    for idx in range(3):
        op = await tb.read(RANGES[idx][0] + 0x10)
        assert op.exp_data == mem_default(dn_addr(RANGES[idx][0] + 0x10, idx)) ^ tb.slaves[idx].salt
        assert op.rdata == op.exp_data and not op.err and op.waits == 0
    # the same with wait states and with an error response of the selected
    # slave; the other slaves hold different data and have other wait states
    for idx in range(3):
        await tb.write(RANGES[idx][0] + 0x14, 0x30000000 + idx)
    for idx in range(3):
        base = RANGES[idx][0]
        waits = 4 + 3 * idx
        for i, sl in enumerate(tb.slaves):
            sl.fixed_waits(waits if i == idx else waits + 1 + i)
        op = await tb.read(base + 0x14)
        assert op.rdata == 0x30000000 + idx, f'slave {idx}: read 0x{op.rdata:08X}'
        assert not op.err and op.waits == waits, f'slave {idx}: error {op.err}, {op.waits} wait states'
        op = await tb.read(base + 0xC4)         # this slave answers reads here with an error
        assert op.err, f'slave {idx}: the error response did not reach the master'
        # AHB: the first cycle of the ERROR response counts as a wait state
        assert op.waits == waits + (1 if BUS == 'ahb' else 0), f'slave {idx}: {op.waits} wait states'
        op = await tb.read(base + 0x14)
        assert op.rdata == 0x30000000 + idx and not op.err and op.waits == waits
    tb.finish()


@cocotb.test()
async def test_mux_004_range_boundaries(dut):
    """MUX-004: first and last address of every range are mapped, the neighbours are not"""
    tb = await setup(dut)
    for idx in range(3):
        lo, hi = RANGES[idx]
        await tb.write(lo, 0x10000000 + idx)
        await tb.write(hi & ~3, 0x20000000 + idx)
        assert (await tb.read(lo)).target == idx
        assert (await tb.read(hi & ~3)).target == idx
    # between the ranges
    for addr in (0x00000FFC, 0x00002100, 0x7FFFFFFC):
        op = await tb.read(addr)
        assert op.target is None
        op = await tb.write(addr, 0xDEAD)
        assert op.target is None
    # 0x1FFC and 0x2000 are neighbours owned by different slaves
    assert (await tb.read(0x00001FFC)).target == 0
    assert (await tb.read(0x00002000)).target == 1
    # byte-exact bounds: the last byte of a range belongs to it, the byte below
    # the first and the byte above the last do not (APB: unaligned PADDR, AHB:
    # byte transfers). Owner written out here, independent of route().
    exact = [(0x00000FFD, None), (0x00000FFE, None), (0x00000FFF, None), (0x00001000, 0),
             (0x00001001, 0), (0x00001FFD, 0), (0x00001FFE, 0), (0x00001FFF, 0),
             (0x00002000, 1), (0x00002001, 1), (0x000020FD, 1), (0x000020FE, 1), (0x000020FF, 1),
             (0x00002100, None), (0x00002101, None), (0x00002102, None), (0x00002103, None),
             (0x7FFFFFFD, None), (0x7FFFFFFE, None), (0x7FFFFFFF, None), (0x80000000, 2),
             (0x80000001, 2), (0xFFFFFFFD, 2), (0xFFFFFFFE, 2), (0xFFFFFFFF, 2)]
    for n, (addr, owner) in enumerate(exact):
        before = [m.transfers for m in tb.dn_mons]
        wr = await tb.write(addr, 0x40000000 + 0x01010101 * n, size=HSIZE_BYTE)
        rd = await tb.read(addr, size=HSIZE_BYTE)
        seen = [m.transfers - b for m, b in zip(tb.dn_mons, before)]
        what = f'byte address 0x{addr:08X}'
        assert wr.target == owner and rd.target == owner, f'{what}: test bench routes to {rd.target}'
        assert seen == [2 if i == owner else 0 for i in range(NUM)], f'{what}: transfers per slave {seen}'
        assert wr.err == rd.err == (owner is None), f'{what}: error {wr.err}/{rd.err}'
        if owner is None:
            assert rd.rdata == 0
        else:
            assert rd.log['addr'] == dn_addr(addr, owner), f'{what}: slave saw 0x{rd.log["addr"]:08X}'
    tb.finish()


@cocotb.test()
async def test_mux_005_overlap_priority(dut):
    """MUX-005: on overlapping ranges the lowest-index slave wins"""
    tb = await setup(dut)
    for addr in range(0x80000000, 0x80000010, 4):
        await tb.write(addr, 0x50000000 + (addr & 0xFF))
        op = await tb.read(addr)
        assert op.target == 2
    assert tb.dn_mons[3].transfers == 0
    tb.finish()


@cocotb.test()
async def test_mux_006_address_sweep(dut):
    """MUX-002/004: walking address bits select the right slave or nobody"""
    tb = await setup(dut)
    seen = set()
    for bit in range(2, 32):
        for addr in (1 << bit, (1 << bit) | 0x1000, (1 << bit) | 0x80000000, ~(1 << bit) & 0xFFFF0FFC):
            op = await tb.read(addr)
            seen.add(op.target)
            assert op.target == route(addr)
    assert seen == {0, 1, 2, None}
    tb.finish()


# =============================================================================
# Group 2 - Transparency
# =============================================================================
@cocotb.test()
async def test_mux_010_address_seen_by_slave(dut):
    """MUX-006: the slave sees the full address, or the offset with G_SUBTRACT_BASE"""
    tb = await setup(dut)
    for idx in range(3):
        lo = RANGES[idx][0]
        for offs in (0x0, 0x4, 0x3C, 0xFC):
            op = await tb.write(lo + offs, offs)
            assert op.exp['addr'] == (offs if OFFSET else lo + offs)
    tb.finish()


@cocotb.test()
async def test_mux_011_payload_transparency(dut):
    """MUX-007: data, byte lanes and protection reach the slave unchanged"""
    tb = await setup(dut)
    strbs = list(AHB_STRBS) if BUS == 'ahb' else ALL_STRBS
    n = 0
    for idx in range(3):
        lo = RANGES[idx][0]
        for strb in strbs:
            n += 1
            await tb.write(lo + 0x40, 0xFFFFFFFF)
            await tb.write(lo + 0x40, 0x01020304 * (n % 60 + 1), strb=strb, prot=n % 8)
            await tb.read(lo + 0x40, prot=(n + 3) % 8)
        for pattern in (0x00000000, 0xFFFFFFFF, 0xAAAAAAAA, 0x55555555):
            await tb.write(lo + 0x44, pattern)
            assert (await tb.read(lo + 0x44)).exp_data == pattern
    tb.finish()


@cocotb.test()
async def test_mux_012_unselected_slaves_see_no_transfer(dut):
    """MUX-008: slaves that do not own the address never see a select"""
    tb = await setup(dut, waits=3)
    for idx in range(3):
        task = cocotb.start_soon(tb.write(RANGES[idx][0] + 0x20, 0x12))
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            sel = selects(dut)
            assert all(not s for i, s in enumerate(sel) if i != idx), f'select lines {sel}, target {idx}'
            if BUS == 'apb':
                for i in range(NUM):
                    if i != idx:
                        assert val(getattr(dut, f'dn{i}_penable')) == 0
            await FallingEdge(dut.i_clk)
    tb.finish()


# =============================================================================
# Group 3 - Unmapped addresses
# =============================================================================
@cocotb.test()
async def test_mux_020_unmapped_is_an_error(dut):
    """MUX-009: a transfer to an unmapped address is answered with an error and reaches no slave"""
    tb = await setup(dut)
    for addr in UNMAPPED:
        op = await tb.write(addr, 0xBAD0BAD0)
        assert op.exp_err and op.target is None
        assert op.err is True
        op = await tb.read(addr)
        assert op.exp_err and op.exp_data == 0
        assert op.err is True and op.rdata == 0, f'unmapped 0x{addr:08X}: read data 0x{op.rdata:08X}'
    assert all(m.transfers == 0 for m in tb.dn_mons)
    tb.finish()


@cocotb.test()
async def test_mux_021_unmapped_response_shape(dut):
    """MUX-010: the default response follows the protocol (APB: zero wait PSLVERR, AHB: two-cycle ERROR)"""
    tb = await setup(dut)
    for write in (True, False):
        if BUS == 'apb':
            rdata, err, waits = await tb.m.transfer(write, 0x00003000, 0x1234)
            assert err and waits == 0 and rdata == 0
        else:
            task = cocotb.start_soon(tb.m.run([AhbOp('w' if write else 'r', 0x00003000, 0x1234)]))
            trace = []
            while not task.done():
                await Timer(T_SAMPLE_NS, 'ns')
                trace.append((val(dut.up_hreadyout), val(dut.up_hresp), val(dut.up_hrdata)))
                await FallingEdge(dut.i_clk)
            resp = [(r, e) for r, e, _ in trace]
            assert resp.count((0, 1)) == 1 and resp.count((1, 1)) == 1, resp
            assert resp.index((1, 1)) == resp.index((0, 1)) + 1
            assert all(d == 0 for _, e, d in trace if e)
            assert task.result() == [(0, True)]
    tb.finish()


@cocotb.test()
async def test_mux_022_recovery_after_unmapped(dut):
    """MUX-011: mapped transfers directly before and after an unmapped one are not disturbed"""
    tb = await setup(dut, waits='random')
    ops = []
    for i in range(20):
        ops += [Op('w', 0x1000 + 4 * i, i), Op('w', UNMAPPED[i % len(UNMAPPED)], 0xBAD),
                Op('r', 0x1000 + 4 * i), Op('r', UNMAPPED[(i + 1) % len(UNMAPPED)]),
                Op('r', 0x80000000 + 4 * i)]
    await tb.sequence(ops)
    tb.finish()


# =============================================================================
# Group 4 - Wait states, errors, isolation
# =============================================================================
@cocotb.test()
async def test_mux_030_wait_states_per_slave(dut):
    """MUX-012: wait states of the selected slave are passed on, those of other slaves are not"""
    tb = await setup(dut)
    if BUS == 'ahb':
        # the slaves that are not addressed hold HREADYOUT low although idle
        for mon in tb.dn_mons:
            mon.strict_slave = False
    for waits in (0, 1, 2, 5, 11):
        for idx in range(3):
            for i, sl in enumerate(tb.slaves):
                sl.fixed_waits(waits if i == idx else 17)
                if BUS == 'ahb':
                    sl.idle_resp = None if i == idx else (0, 0)
            if BUS == 'ahb':
                await tb.m.idle(2)
                stalling = [1 - val(getattr(dut, f'dn{i}_hreadyout')) for i in range(NUM)]
                assert stalling == [0 if i == idx else 1 for i in range(NUM)], stalling
            if BUS == 'apb':
                _, err, seen = await tb.m.transfer(True, RANGES[idx][0] + 0x50, waits)
                assert not err and seen == waits, f'{seen} wait states, slave gives {waits}'
                tb.refs[idx][dn_addr(RANGES[idx][0] + 0x50, idx)] = waits
                tb.slaves[idx].take_log()
            else:
                ops = [AhbOp('w', RANGES[idx][0] + 0x50, waits)]
                await tb.m.run(ops)
                assert ops[0].wait == waits, f'{ops[0].wait} wait states, slave gives {waits}'
                assert ops[0].result == (ops[0].result[0], False)
                tb.refs[idx][dn_addr(RANGES[idx][0] + 0x50, idx)] = waits
                tb.slaves[idx].take_log()
    for sl in tb.slaves:
        if BUS == 'ahb':
            sl.idle_resp = None
    await tb.m.idle(2)
    tb.finish()


@cocotb.test()
async def test_mux_031_slave_errors(dut):
    """MUX-013: an error of the selected slave is passed upstream"""
    tb = await setup(dut, waits='random')
    for idx in range(3):
        base = RANGES[idx][0]
        for i in range(4):
            assert (await tb.write(base + 0xE0 + 4 * i, 1)).exp_err
            assert (await tb.read(base + 0xE0 + 4 * i)).exp_err
            assert (await tb.write(base + 0xD0 + 4 * i, 1)).exp_err
            assert not (await tb.read(base + 0xD0 + 4 * i)).exp_err
            assert (await tb.read(base + 0xC0 + 4 * i)).exp_err
            assert not (await tb.write(base + 0xA0 + 4 * i, i)).exp_err
    tb.finish()


@cocotb.test()
async def test_mux_033_slow_slaves_with_errors(dut):
    """MUX-012/013: long wait states combined with OKAY and error responses on every slave"""
    tb = await setup(dut)
    for waits in (5, 12):
        for sl in tb.slaves:
            sl.fixed_waits(waits)
        for idx in range(3):
            base = RANGES[idx][0]
            await tb.sequence([Op('w', base + 0xA0, waits), Op('r', base + 0xA0),
                               Op('w', base + 0xE0, 1), Op('r', base + 0xE4),
                               Op('w', base + 0xD0, 1), Op('r', base + 0xC0)])
    tb.finish()


@cocotb.test()
async def test_mux_032_isolation_from_idle_slaves(dut):
    """MUX-014: garbage driven by unselected slaves never reaches the master"""
    tb = await setup(dut, waits='random')
    assert all(sl.garbage_idle for sl in tb.slaves)
    # AHB: a slave that does not own the data phase also drives HRESP and
    # HREADYOUT wrongly (stuck at ERROR, then at random)
    modes = [(0, 1), (1, 1), (0, 0), 'random'] if BUS == 'ahb' else [None]
    if BUS == 'ahb':
        for mon in tb.dn_mons:
            mon.relax_slave = True
    for mode in modes:
        if BUS == 'ahb':
            for sl in tb.slaves:
                sl.idle_resp = mode
            await tb.m.idle(2)
        task = cocotb.start_soon(tb.sequence([tb.random_op(p_unmapped=0.3)
                                              for _ in range(150 if mode in (None, 'random') else 50)]))
        owner = None            # AHB: owner of the data phase ('default' for an unmapped address)
        checked = [0] * NUM
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            if BUS == 'apb':
                idx = route(val(dut.up_paddr))
                if val(dut.up_psel) and val(dut.up_penable) and idx is not None:
                    up = (val(dut.up_pready), val(dut.up_pslverr))
                    dn = (val(getattr(dut, f'dn{idx}_pready')), val(getattr(dut, f'dn{idx}_pslverr')))
                    assert up == dn, f'(PREADY, PSLVERR) = {up}, slave {idx} drives {dn}'
                    if up[0] and not val(dut.up_pwrite):
                        assert val(dut.up_prdata) == val(getattr(dut, f'dn{idx}_prdata'))
                    checked[idx] += 1
            else:
                up = (val(dut.up_hreadyout), val(dut.up_hresp))
                if owner is None:
                    assert up == (1, 0), f'no transfer in its data phase but (HREADYOUT, HRESP) = {up}'
                elif owner != 'default':
                    dn = (val(getattr(dut, f'dn{owner}_hreadyout')), val(getattr(dut, f'dn{owner}_hresp')))
                    assert up == dn, f'(HREADYOUT, HRESP) = {up}, the owning slave {owner} drives {dn}'
                    if up == (1, 0):
                        assert val(dut.up_hrdata) == val(getattr(dut, f'dn{owner}_hrdata'))
                    checked[owner] += 1
                if up[0]:
                    owner = None
                    if val(dut.up_hsel) and val(dut.up_htrans) & 2:
                        idx = route(val(dut.up_haddr))
                        owner = 'default' if idx is None else idx
            await FallingEdge(dut.i_clk)
        task.result()
        assert min(checked[:3]) > 5, f'response cycles compared per slave: {checked}'
    for sl in tb.slaves:
        if BUS == 'ahb':
            sl.idle_resp = None
    await tb.m.idle(2)
    tb.finish()


# =============================================================================
# Group 5 - Traffic across slaves
# =============================================================================
@cocotb.test()
async def test_mux_040_alternating_slaves(dut):
    """MUX-015: back-to-back transfers that change slave on every transfer"""
    tb = await setup(dut)
    ops = []
    for i in range(30):
        for idx in ((0, 1, 2), (2, 0, 1), (1, 2, 0))[i % 3]:
            ops.append(Op('w', RANGES[idx][0] + 4 * (i % 8), (idx << 28) | i))
    for i in range(8):
        for idx in range(3):
            ops.append(Op('r', RANGES[idx][0] + 4 * i))
    await tb.sequence(ops)
    tb.finish()


@cocotb.test()
async def test_mux_041_every_transition(dut):
    """MUX-015: every slave-to-slave and slave-to-unmapped transition, with wait states"""
    tb = await setup(dut, waits='random')
    targets = [0x1000, 0x2000, 0x80000000, 0x3000]
    ops = []
    for a in targets:
        for b in targets:
            for ka, kb in (('w', 'r'), ('r', 'w'), ('w', 'w'), ('r', 'r')):
                ops.append(Op(ka, a + 0x60, 0x41))
                ops.append(Op(kb, b + 0x64, 0x42))
    await tb.sequence(ops)
    tb.finish()


@cocotb.test()
async def test_mux_042_slow_slave_then_fast_slave(dut):
    """MUX-016: a slow slave followed immediately by a fast one - responses stay in order"""
    tb = await setup(dut)
    tb.slaves[0].fixed_waits(9)
    tb.slaves[1].fixed_waits(0)
    tb.slaves[2].fixed_waits(3)
    ops = []
    for i in range(12):
        ops += [Op('w', 0x1000 + 4 * i, 0xA000 + i), Op('w', 0x2000 + 4 * i, 0xB000 + i),
                Op('r', 0x1000 + 4 * i), Op('r', 0x2000 + 4 * i), Op('r', 0x80000000),
                Op('r', 0x3000), Op('r', 0x2000 + 4 * i)]
    await tb.sequence(ops)
    tb.finish()


# =============================================================================
# Group 6 - Protocol specific
# =============================================================================
if BUS == 'apb':

    @cocotb.test()
    async def test_apb_mux_100_psel_gating(dut):
        """APB-MUX-001: without upstream PSEL no slave is selected, whatever the address"""
        tb = await setup(dut)
        tb.up_mon.relax_master = True
        assert all(sl.garbage_idle for sl in tb.slaves)
        s = tb.m.s
        addrs = list(UNMAPPED)
        for lo, hi in RANGES:
            addrs += [lo, lo + 0x40, hi & ~3]
        for addr in addrs:
            for penable in (1, 0):
                s.paddr.value = addr
                s.psel.value = 0
                s.penable.value = penable
                # several cycles: the slaves drive new random values in each
                for _ in range(4):
                    await Timer(T_SAMPLE_NS, 'ns')
                    assert selects(dut) == [0] * NUM
                    assert all(val(getattr(dut, f'dn{i}_penable')) == 0 for i in range(NUM))
                    # MUX-014: nothing of what the addressed slave drives reaches the master
                    what = f'PSEL low, PADDR 0x{addr:08X}'
                    assert val(dut.up_pready) == 1, f'{what}: PREADY low'
                    assert val(dut.up_pslverr) == 0, f'{what}: PSLVERR high'
                    assert val(dut.up_prdata) == 0, f'{what}: PRDATA 0x{val(dut.up_prdata):08X}'
                    await FallingEdge(dut.i_clk)
        assert all(sl.log == [] for sl in tb.slaves)
        tb.m.init()
        await FallingEdge(dut.i_clk)
        tb.finish()

    @cocotb.test()
    async def test_apb_mux_101_combinational(dut):
        """APB-MUX-002: the mux adds no cycle - setup and access phases reach the slave in the same cycle"""
        tb = await setup(dut)
        s = tb.m.s
        s.paddr.value = 0x2004
        s.pwrite.value = 1
        s.pwdata.value = 0x77
        s.pstrb.value = 0xF
        s.psel.value = 1
        await Timer(T_SAMPLE_NS, 'ns')
        assert (val(dut.dn1_psel), val(dut.dn1_penable)) == (1, 0)
        assert val(dut.dn1_pwdata) == 0x77 and val(dut.dn1_pwrite) == 1
        await FallingEdge(dut.i_clk)
        s.penable.value = 1
        await Timer(T_SAMPLE_NS, 'ns')
        assert (val(dut.dn1_psel), val(dut.dn1_penable)) == (1, 1)
        assert val(dut.up_pready) == val(dut.dn1_pready) == 1
        await FallingEdge(dut.i_clk)
        tb.m.init()
        tb.slaves[1].take_log()
        tb.refs[1][dn_addr(0x2004, 1)] = 0x77
        await FallingEdge(dut.i_clk)
        tb.finish()

    @cocotb.test()
    async def test_apb_mux_102_unmapped_setup_phase(dut):
        """APB-MUX-003: PSLVERR of the default response is only high in the access phase"""
        tb = await setup(dut)
        s = tb.m.s
        s.paddr.value = 0x3000
        s.psel.value = 1
        s.penable.value = 0
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_pslverr) == 0
        await FallingEdge(dut.i_clk)
        s.penable.value = 1
        await Timer(T_SAMPLE_NS, 'ns')
        assert val(dut.up_pslverr) == 1 and val(dut.up_pready) == 1 and val(dut.up_prdata) == 0
        await FallingEdge(dut.i_clk)
        tb.m.init()
        await FallingEdge(dut.i_clk)
        tb.finish()


if BUS == 'ahb':

    @cocotb.test()
    async def test_ahb_mux_100_hready_distribution(dut):
        """AHB-MUX-001: every slave receives the bus-wide HREADY"""
        tb = await setup(dut, waits='random')
        task = cocotb.start_soon(tb.sequence([tb.random_op() for _ in range(80)]))
        lows = 0
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            hready = val(dut.up_hreadyout)
            lows += 1 - hready
            for i in range(NUM):
                assert val(getattr(dut, f'dn{i}_hready')) == hready
            await FallingEdge(dut.i_clk)
        assert lows > 20
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_101_pipelined_across_slaves(dut):
        """AHB-MUX-002: the address phase for slave B overlaps the stretched data phase of slave A"""
        tb = await setup(dut)
        tb.slaves[0].fixed_waits(6)
        tb.slaves[1].fixed_waits(0)
        await tb.write(0x2000, 0x22220000)
        task = cocotb.start_soon(tb.sequence([Op('w', 0x1000, 0x11110000), Op('r', 0x2000),
                                              Op('r', 0x1000), Op('w', 0x2004, 0x22220004)]))
        overlap = 0
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            if val(dut.dn1_hsel) and val(dut.dn1_htrans) == 2 and not val(dut.up_hreadyout):
                overlap += 1
                assert val(dut.dn1_hready) == 0, 'slave B must not accept while slave A stretches'
            await FallingEdge(dut.i_clk)
        assert overlap >= 6
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_102_idle_busy_to_unmapped(dut):
        """AHB-MUX-003: IDLE and BUSY transfers to an unmapped address get OKAY"""
        tb = await setup(dut)
        s = tb.m.s
        s.haddr.value = 0x3000
        ops = [AhbOp('idle'), AhbOp('busy'), AhbOp('idle'), AhbOp('busy')] * 3
        task = cocotb.start_soon(tb.m.run(ops))
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            assert val(dut.up_hresp) == 0 and val(dut.up_hreadyout) == 1
            await FallingEdge(dut.i_clk)
        assert all(sl.log == [] for sl in tb.slaves)
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_110_idle_busy_to_mapped(dut):
        """AHB-MUX-003: IDLE and BUSY transfers to a mapped address get a zero-wait OKAY and do not reach the slave"""
        tb = await setup(dut)
        s = tb.m.s
        for idx in range(3):
            base = RANGES[idx][0]
            # the addressed slave would stretch a transfer, and it holds
            # HREADYOUT low while it has none
            tb.slaves[idx].fixed_waits(7)
            tb.slaves[idx].idle_resp = (0, 0)
            tb.dn_mons[idx].strict_slave = False
            await tb.m.idle(2)
            for hwrite in (0, 1):
                s.haddr.value = base + 0x30
                s.hwrite.value = hwrite
                ops = [AhbOp('busy'), AhbOp('idle'), AhbOp('busy'), AhbOp('busy'), AhbOp('idle')] * 3
                task = cocotb.start_soon(tb.m.run(ops))
                cycles = stalled = 0
                while not task.done():
                    await Timer(T_SAMPLE_NS, 'ns')
                    assert val(dut.up_haddr) == base + 0x30 and val(dut.up_htrans) in (0, 1)
                    assert val(dut.up_hreadyout) == 1 and val(dut.up_hresp) == 0, \
                        f'HTRANS = {val(dut.up_htrans)} at 0x{base + 0x30:08X}: not a zero-wait OKAY'
                    assert selects(dut) == [0] * NUM
                    stalled += 1 - val(getattr(dut, f'dn{idx}_hreadyout'))
                    cycles += 1
                    await FallingEdge(dut.i_clk)
                assert cycles >= len(ops)
                assert stalled == cycles, 'the slave model did not stall'
            assert all(sl.log == [] for sl in tb.slaves), 'IDLE/BUSY reached a slave'
            assert all(m.transfers == 0 for m in tb.dn_mons)
            tb.slaves[idx].idle_resp = None
            await tb.m.idle(2)
        # the slaves still work, with their own wait states
        for idx in range(3):
            op = await tb.write(RANGES[idx][0] + 0x30, 0x110 + idx)
            assert op.waits == 7
            assert (await tb.read(RANGES[idx][0] + 0x30)).rdata == 0x110 + idx
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_103_hsel_low(dut):
        """AHB-MUX-004: with upstream HSEL low nothing is decoded and no error is produced"""
        tb = await setup(dut)
        ops = []
        for addr in (0x1000, 0x2000, 0x80000000, 0x3000, 0x0):
            ops.append(AhbOp('w', addr, 0xBAD, sel=False))
            ops.append(AhbOp('r', addr, sel=False))
        task = cocotb.start_soon(tb.m.run(ops))
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            assert selects(dut) == [0] * NUM
            assert val(dut.up_hresp) == 0 and val(dut.up_hreadyout) == 1
            await FallingEdge(dut.i_clk)
        assert all(sl.log == [] for sl in tb.slaves)
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_108_idle_slave_is_isolated(dut):
        """AHB-MUX-009: a slave drives the upstream response only while it owns a transfer"""
        tb = await setup(dut)
        tb.dn_mons[0].strict_slave = False
        for sel in (True, False):
            await tb.write(0x1000, 0x108)
            # the bus goes idle (HTRANS = IDLE, with and without HSEL); the
            # address still points at slave 0
            await tb.m.run([AhbOp('idle') if sel else AhbOp('r', 0x1000, sel=False)])
            tb.m.s.haddr.value = 0x1004
            tb.m.s.hsel.value = 1 if sel else 0
            # slave 0 now misbehaves (HREADYOUT low although idle); the bus must stay ready
            tb.slaves[0].idle_stall = 8
            stalled = 0
            for _ in range(8):
                await Timer(T_SAMPLE_NS, 'ns')
                stalled += 1 - val(dut.dn0_hreadyout)
                assert val(dut.up_hreadyout) == 1 and val(dut.up_hresp) == 0, \
                    'an idle slave must not hold the bus'
                await FallingEdge(dut.i_clk)
            assert stalled >= 5, 'the slave model did not stall'
            tb.slaves[0].idle_stall = 0
            tb.m.s.hsel.value = 1
            await tb.m.idle(2)
            await tb.read(0x2000)
            await tb.read(0x1000)
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_104_hready_in_low(dut):
        """AHB-MUX-005: an address phase presented while the bus HREADY is low is not taken"""
        tb = await setup(dut)
        s = tb.m.s
        for addr in (0x1000, 0x3000):
            s.hready_in.value = 0
            op = Op('w', addr, 0x44)
            tb.expect(op)
            task = cocotb.start_soon(tb.m.run([AhbOp('w', addr, 0x44)]))
            for _ in range(5):
                await Timer(T_SAMPLE_NS, 'ns')
                assert val(dut.up_hresp) == 0
                await FallingEdge(dut.i_clk)
            assert all(sl.log == [] for sl in tb.slaves)
            s.hready_in.value = 1
            (data, err), = await task
            tb.check_result(op, data, err)
            tb.check_logs([op])
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_105_control_transparency(dut):
        """AHB-MUX-006: HSIZE, HBURST, HPROT, HTRANS (SEQ) and HMASTLOCK pass through unchanged"""
        tb = await setup(dut)
        s = tb.m.s
        s.hmastlock.value = 1
        ops = []
        for i, burst in enumerate(range(8)):
            for hprot in (0b0000, 0b1111, 0b0101, 0b1010):
                ops.append(Op('w', 0x1000 + 4 * i, (burst << 8) | hprot, hprot=hprot, burst=burst,
                              seq=bool(ops) and burst != 0))
        for size, offs in ((HSIZE_BYTE, 0), (HSIZE_BYTE, 1), (HSIZE_BYTE, 2), (HSIZE_BYTE, 3),
                           (HSIZE_HALF, 0), (HSIZE_HALF, 2), (HSIZE_WORD, 0)):
            ops.append(Op('w', 0x2000 + offs, 0xC0FFEE00 + size, size=size))
            ops.append(Op('r', 0x2000 + offs, size=size))
        task = cocotb.start_soon(tb.sequence(ops))
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            for i in range(NUM):
                assert val(getattr(dut, f'dn{i}_hmastlock')) == 1
                assert val(getattr(dut, f'dn{i}_htrans')) == val(dut.up_htrans)
                assert val(getattr(dut, f'dn{i}_hsize')) == val(dut.up_hsize)
                assert val(getattr(dut, f'dn{i}_hwdata')) == val(dut.up_hwdata)
            await FallingEdge(dut.i_clk)
        s.hmastlock.value = 0
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_106_error_cancel_and_continue(dut):
        """AHB-MUX-007: after a default-slave ERROR the next transfer may be withdrawn or kept"""
        tb = await setup(dut, waits='random')
        for on_error in ('cancel', 'continue'):
            ops = []
            for i in range(10):
                ops += [Op('w', 0x3000 + 4 * i, 1), Op('w', 0x1000 + 4 * i, 0x60 + i),
                        Op('r', 0x0), Op('r', 0x1000 + 4 * i), Op('r', 0x3000), Op('r', 0x3004),
                        Op('w', 0x80000000 + 0xE0, 5), Op('r', 0x2000)]
            await tb.sequence(ops, on_error=on_error)
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_107_reset_during_transfer(dut):
        """AHB-MUX-008: reset during a stretched data phase clears the data-phase selection"""
        tb = await setup(dut)
        tb.dn_mons[0].strict_slave = False
        for cycle in range(1, 8):
            tb.slaves[0].fixed_waits(10)
            task = cocotb.start_soon(tb.m.run([AhbOp('w', 0x1000, 0x1), AhbOp('r', 0x3000)]))
            for _ in range(cycle):
                await FallingEdge(dut.i_clk)
            await Timer(T_SAMPLE_NS, 'ns')
            assert val(dut.up_hreadyout) == 0, 'the data phase of slave 0 is not stretched'
            await FallingEdge(dut.i_clk)
            dut.i_rst_n.value = 0
            task.cancel()
            tb.m.init()
            # slave 0 owned the interrupted data phase. From now on it holds
            # HREADYOUT low without a transfer: if the selection survived the
            # reset, the upstream port would follow it.
            tb.slaves[0].idle_resp = (0, 0)
            await FallingEdge(dut.i_clk)
            await FallingEdge(dut.i_clk)
            dut.i_rst_n.value = 1
            stalled = 0
            for _ in range(6):
                await Timer(T_SAMPLE_NS, 'ns')
                stalled += 1 - val(dut.dn0_hreadyout)
                assert val(dut.up_hreadyout) == 1 and val(dut.up_hresp) == 0, \
                    'after reset the idle slave 0 still drives the upstream response'
                await FallingEdge(dut.i_clk)
            assert stalled == 6, 'the slave model did not stall'
            tb.slaves[0].idle_resp = None
            await FallingEdge(dut.i_clk)
            for idx, sl in enumerate(tb.slaves):
                sl.take_log()
                tb.refs[idx] = dict(sl.mem)
            tb.slaves[0].fixed_waits(0)
            await tb.write(0x1004, cycle)
            await tb.read(0x1004)
            await tb.read(0x3000)
        tb.finish()

    @cocotb.test()
    async def test_ahb_mux_109_reset_during_default_error(dut):
        """AHB-MUX-008: reset during the ERROR response of the default slave ends the response"""
        tb = await setup(dut)
        n = 0
        for cycle, shape in ((1, (0, 1)), (2, (1, 1))):     # first / second cycle of the ERROR response
            for kind in ('w', 'r'):
                n += 1
                task = cocotb.start_soon(tb.m.run([AhbOp(kind, 0x3000, 0x1), AhbOp('r', 0x1000)]))
                for _ in range(cycle):
                    await FallingEdge(dut.i_clk)
                dut.i_rst_n.value = 0
                task.cancel()
                tb.m.init()
                await Timer(T_SAMPLE_NS, 'ns')
                assert (val(dut.up_hreadyout), val(dut.up_hresp)) == shape, \
                    f'the reset does not hit ERROR cycle {cycle}'
                await FallingEdge(dut.i_clk)
                await FallingEdge(dut.i_clk)
                dut.i_rst_n.value = 1
                for _ in range(4):
                    await Timer(T_SAMPLE_NS, 'ns')
                    assert val(dut.up_hreadyout) == 1 and val(dut.up_hresp) == 0, \
                        'the default slave response survived the reset'
                    await FallingEdge(dut.i_clk)
                for idx, sl in enumerate(tb.slaves):
                    sl.take_log()
                    tb.refs[idx] = dict(sl.mem)
                await tb.write(0x1004, n)
                await tb.read(0x1004)
                await tb.read(0x3000)
                await tb.read(0x2000)
        tb.finish()


# =============================================================================
# Group 7 - Randomised stress
# =============================================================================
@cocotb.test()
async def test_mux_900_random_stress(dut):
    """MUX-017: 1500 random transfers over all slaves and unmapped addresses"""
    tb = await setup(dut)
    for n, sl in enumerate(tb.slaves):
        sl.random_waits(max_wait=1 + 2 * n, p_zero=0.5)
    remaining = 1500
    while remaining > 0:
        burst = min(remaining, tb.rng.choice([1, 2, 3, 8, 25]))
        await tb.sequence([tb.random_op() for _ in range(burst)],
                          on_error=tb.rng.choice(['cancel', 'continue']))
        remaining -= burst
        await tb.m.idle(tb.rng.choice([0, 0, 1, 3]))
    tb.finish()


@cocotb.test()
async def test_mux_999_functional_coverage(dut):
    """MUX-018: every functional coverage bin of this suite was hit"""
    start_clock(dut)
    await FallingEdge(dut.i_clk)
    COV.save()
    hit, total = COV.summary()
    dut._log.info(f'functional coverage {hit}/{total} bins')
    missing = COV.missing()
    for m in missing:
        dut._log.warning(f'coverage bin never hit: {m}')
    assert not missing, f'{len(missing)} coverage bins never hit'
