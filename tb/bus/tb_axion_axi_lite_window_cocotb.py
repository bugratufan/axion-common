"""
tb_axion_axi_lite_window_cocotb.py

cocotb test suite for the two AXI4-Lite address window modules, with the
downstream port observed directly:

    axion_axi_lite_filter   passes transactions inside [G_ADDR_BEGIN, G_ADDR_END]
    axion_axi_lite_router   the same, and subtracts G_BASE_ADDR from the address

AXION_WINDOW selects the module (filter / router). The window is
0x0004_0000 .. 0x0004_FFFF, or 0xFFFF_0000 .. 0xFFFF_FFFF with AXION_VARIANT=top.

Test bench: AXI4-Lite master BFM, AXI4-Lite slave model with memory, a protocol
monitor on both ports and a scoreboard that expects exactly the transactions
inside the window on the downstream port.

The older suites tb/tb_axion_axi_lite_filter_cocotb.py and
tb/tb_axion_axi_lite_router_cocotb.py test the same modules end to end with a
register block behind them.
"""

import os
import random

import cocotb
from cocotb.triggers import FallingEdge, Timer

from axion_bus_tb import (
    cycles_since,
    ALL_STRBS, AXI_DECERR, AXI_OKAY, AXI_SLVERR, COV, M32, AxiMaster, AxiMonitor, AxiSlave,
    T_SAMPLE_NS, default_err, mem_default, merge, now_ns, reset, start_clock, val,
)

SEED = int(os.environ.get('AXION_SEED', '1'))
KIND = os.environ.get('AXION_WINDOW', 'filter')
TOP = os.environ.get('AXION_VARIANT', '') == 'top'

BEGIN = 0xFFFF0000 if TOP else 0x00040000
END = BEGIN + 0xFFFF
OFFSET = BEGIN if KIND == 'router' else 0
if TOP:
    OUTSIDE = [0x00000000, 0x00040000, 0x7FFFFFFC, 0xFFFEFFFC, BEGIN - 1]
else:
    OUTSIDE = [0x00000000, 0x0003FFFC, 0x00050000, 0x7FFFFFFC, 0xFFFFFFFC, BEGIN - 1, END + 1]

# Clock cycles of a transaction as the master sees it, with a slave that
# answers at once: one cycle to check the address, then the transaction of the
# slave itself (2 cycles), all channels connected combinationally.
LAT_PASS = 3
# A transaction outside the window: address check, ready pulse, response
LAT_BLOCK = 3

KINDS = ('w', 'r')
COV.declare('scenario.where', [f'{k}/{w}' for k in KINDS for w in ('inside', 'outside')])
COV.declare('scenario.up_strb', [f'{s:04b}' for s in ALL_STRBS])
COV.declare('scenario.overlap', [f'w_{w}+r_{r}' for w in ('in', 'out') for r in ('in', 'out')])
COV.declare('scenario.pipelined', [f'{k}/{a}_then_{b}' for k in KINDS
                                   for a in ('in', 'out') for b in ('in', 'out')])


def inside(addr):
    return BEGIN <= addr <= END


def dn_addr(addr):
    return (addr - OFFSET) & M32


def slave_err(addr, write):
    """Would the slave answer this (inside) upstream address with an error?"""
    return default_err(dn_addr(addr), write)


class WinTB:
    def __init__(self, dut):
        self.dut = dut
        start_clock(dut)
        self.m = AxiMaster(dut, 'up')
        self.sl = AxiSlave(dut, 'dn')
        self.up_mon = AxiMonitor(dut, 'up', 'dut_slave')
        self.dn_mon = AxiMonitor(dut, 'dn', 'dut_master')
        self.ref = {}
        self.rng = random.Random(f'window-{KIND}-{SEED}')

    def ref_read(self, addr):
        a = dn_addr(addr)
        return self.ref.get(a & ~3 & M32, mem_default(a))

    def model_write(self, addr, data, strb=0xF):
        if inside(addr) and not slave_err(addr, True):
            self.ref[dn_addr(addr) & ~3 & M32] = merge(self.ref_read(addr), data, strb)

    def check_log(self, expected):
        log = [(e['kind'], e['addr'], e['data'] if e['kind'] == 'w' else None,
                e['strb'] if e['kind'] == 'w' else None, e['prot']) for e in self.sl.take_log()]
        assert log == expected, f'slave saw {log}, expected {expected}'

    async def write(self, addr, data, strb=0xF, prot=0, **kw):
        ins = inside(addr)
        exp_err = not ins or slave_err(addr, True)
        err = await self.m.write(addr, data, strb, prot, **kw)
        assert err == exp_err, f'write 0x{addr:08X}: error {err}, expected {exp_err}'
        if not ins:
            assert self.m.last_bresp == AXI_SLVERR
        self.model_write(addr, data, strb)
        self.check_log([('w', dn_addr(addr), data, strb, prot)] if ins else [])
        COV.hit('scenario.where', f'w/{"inside" if ins else "outside"}')
        COV.hit('scenario.up_strb', f'{strb:04b}')
        return err

    async def read(self, addr, prot=0, **kw):
        ins = inside(addr)
        exp_err = not ins or slave_err(addr, False)
        data, err = await self.m.read(addr, prot, **kw)
        assert err == exp_err, f'read 0x{addr:08X}: error {err}, expected {exp_err}'
        if not ins:
            assert data == 0 and self.m.last_rresp == AXI_SLVERR, f'blocked read: 0x{data:08X}, RRESP {self.m.last_rresp}'
        elif not err:
            assert data == self.ref_read(addr), f'read 0x{addr:08X}: 0x{data:08X}, expected 0x{self.ref_read(addr):08X}'
        self.check_log([('r', dn_addr(addr), None, None, prot)] if ins else [])
        COV.hit('scenario.where', f'r/{"inside" if ins else "outside"}')
        return data, err

    def dn_busy(self):
        return any(val(getattr(self.dut, f'dn_{n}'), 0) for n in ('awvalid', 'wvalid', 'bready', 'arvalid', 'rready'))

    def resync(self):
        self.sl.take_log()
        self.ref = dict(self.sl.mem)

    def finish(self, check_memory=True):
        violations = self.up_mon.violations + self.dn_mon.violations + self.sl.violations
        assert not violations, f'{len(violations)} protocol violation(s):\n  ' + '\n  '.join(violations[:20])
        if check_memory:
            assert self.sl.mem == self.ref, 'slave memory differs from the reference model'
        COV.save()


async def setup(dut, waits=None):
    tb = WinTB(dut)
    if waits == 'random':
        tb.sl.random_waits(max_wait=5)
    elif waits is not None:
        tb.sl.fixed_waits(waits)
    await reset(dut)
    return tb


def up_resp(dut):
    return val(dut.up_bvalid, 0) or val(dut.up_rvalid, 0)


async def timed(coro):
    t0 = now_ns()
    result = await coro
    return result, cycles_since(t0)


def in_addrs(n=8):
    return [BEGIN + 0x100 + 4 * i for i in range(n)]


@cocotb.test()
async def test_win_001_reset_idle(dut):
    """FILTER-001: after reset the slave sees no request and the master sees no response"""
    tb = await setup(dut)
    for _ in range(20):
        await Timer(T_SAMPLE_NS, 'ns')
        assert not tb.dn_busy() and not up_resp(dut)
        await FallingEdge(dut.i_clk)
    tb.finish()


@cocotb.test()
async def test_win_002_pass(dut):
    """FILTER-002: a transaction inside the window reaches the slave with data, byte strobes and protection bits unchanged, and its response reaches the master"""
    tb = await setup(dut)
    n = 0
    for addr in in_addrs(4):
        for strb in ALL_STRBS:
            n += 1
            await tb.write(addr, 0x01020304 * (n % 60 + 1), strb=strb, prot=n % 8)
            await tb.read(addr, prot=(n + 5) % 8)
    for bit in range(32):
        await tb.write(BEGIN + 0x200, 1 << bit)
        assert (await tb.read(BEGIN + 0x200))[0] == 1 << bit
        await tb.write(BEGIN + 0x200, M32 ^ (1 << bit))
        assert (await tb.read(BEGIN + 0x200))[0] == M32 ^ (1 << bit)
    tb.finish()


@cocotb.test()
async def test_win_003_block(dut):
    """FILTER-003: a transaction outside the window is answered with SLVERR, read data zero, and never reaches the slave"""
    tb = await setup(dut, waits='random')
    for addr in OUTSIDE:
        assert await tb.write(addr, 0xBAD0BAD0)
        data, err = await tb.read(addr)
        assert err and data == 0
        # transactions inside the window still work
        await tb.write(BEGIN + 0x10, addr)
        assert (await tb.read(BEGIN + 0x10))[0] == addr
    assert tb.dn_mon.transfers == 2 * len(OUTSIDE)
    tb.finish()


@cocotb.test()
async def test_win_004_boundaries(dut):
    """FILTER-004: both ends of the window are inclusive, down to the byte address"""
    tb = await setup(dut)
    for addr in (BEGIN, BEGIN + 1, BEGIN + 4, END - 7, END - 3, END - 1, END):
        assert not await tb.write(addr, addr ^ 0x5A5A5A5A)
        assert (await tb.read(addr))[0] == addr ^ 0x5A5A5A5A
    for addr in (BEGIN - 1, BEGIN - 4, (END + 1) & M32, (END + 4) & M32):
        assert await tb.write(addr, 0xBAD)
        assert (await tb.read(addr))[1]
    tb.finish()


@cocotb.test()
async def test_win_005_slave_waits_and_errors(dut):
    """FILTER-005: wait states and the response code of the slave (OKAY, SLVERR, DECERR) are passed to the master"""
    tb = await setup(dut)
    for waits in (0, 1, 2, 5, 11, 20):
        for resp in (AXI_SLVERR, AXI_DECERR):
            tb.sl.fixed_waits(waits)
            tb.sl.err_resp = resp
            assert not await tb.write(BEGIN + 0x50, (waits << 8) | resp)
            assert (await tb.read(BEGIN + 0x50))[0] == (waits << 8) | resp
            assert tb.m.last_bresp == AXI_OKAY and tb.m.last_rresp == AXI_OKAY
            assert await tb.write(BEGIN + 0xE010, 1) and tb.m.last_bresp == resp
            assert (await tb.read(BEGIN + 0xE014))[1] and tb.m.last_rresp == resp
            assert await tb.write(BEGIN + 0xD010, 1)
            assert (await tb.read(BEGIN + 0xC010))[1]
    tb.finish()


@cocotb.test()
async def test_win_006_master_channel_timing(dut):
    """FILTER-006: AW before W, W before AW and any gap between them, inside and outside the window"""
    tb = await setup(dut, waits='random')
    n = 0
    for aw in (0, 1, 3):
        for w in (0, 2, 4):
            n += 1
            await tb.write(BEGIN + 0x60, n, aw_delay=aw, w_delay=w)
            await tb.write(OUTSIDE[n % len(OUTSIDE)], n, aw_delay=aw, w_delay=w)
            await tb.read(BEGIN + 0x60, ar_delay=w)
            await tb.read(OUTSIDE[n % len(OUTSIDE)], ar_delay=aw)
    tb.finish()


@cocotb.test()
async def test_win_007_response_handshake(dut):
    """FILTER-007: a response is delivered whether BREADY/RREADY is high before it or comes any number of cycles later, and is held unchanged meanwhile"""
    tb = await setup(dut, waits='random')
    for delay in (0, 0, 1, 2, 5, 9):
        for addr in (BEGIN + 0x70, OUTSIDE[0], BEGIN + 0xE070, OUTSIDE[-1]):
            await tb.write(addr, delay, b_delay=delay)
            await tb.read(addr, r_delay=delay)
            # nothing is left over
            await tb.m.idle(2)
            assert not up_resp(dut)
    tb.finish()


@cocotb.test()
async def test_win_008_read_during_write(dut):
    """FILTER-008: a read presented during a write (and a write during a read) is checked against the window on its own; both are executed, one after the other"""
    tb = await setup(dut)
    n = 0
    for waits in (0, 2, 6):
        tb.sl.fixed_waits(waits)
        for w_in in (True, False):
            for r_in in (True, False):
                for lead in (-3, -1, 0, 1, 3):          # > 0: the write is presented first
                    n += 1
                    wr = BEGIN + 0x80 + 4 * (n % 4) if w_in else OUTSIDE[n % len(OUTSIDE)]
                    rd = BEGIN + 0x90 + 4 * (n % 4) if r_in else OUTSIDE[(n + 2) % len(OUTSIDE)]
                    await tb.m.idle(2)
                    tb.resync()
                    t_w = cocotb.start_soon(tb.m.write(wr, 0x80000000 + n, aw_delay=max(-lead, 0), w_delay=max(-lead, 0)))
                    t_r = cocotb.start_soon(tb.m.read(rd, ar_delay=max(lead, 0)))
                    err = await t_w
                    data, rerr = await t_r
                    assert err == (not w_in) and rerr == (not r_in), f'write error {err}, read error {rerr}'
                    assert data == (tb.ref_read(rd) if r_in else 0)
                    log = sorted((e['kind'], e['addr']) for e in tb.sl.take_log())
                    exp = sorted(([('w', dn_addr(wr))] if w_in else []) + ([('r', dn_addr(rd))] if r_in else []))
                    assert log == exp, f'slave saw {log}, expected {exp}'
                    tb.model_write(wr, 0x80000000 + n)
                    COV.hit('scenario.overlap', f'w_{"in" if w_in else "out"}+r_{"in" if r_in else "out"}')
    tb.finish()


async def saturate(tb, kind, addrs):
    """
    AXI4-Lite master at full speed: the next request is offered as soon as the
    previous one was accepted, without waiting for its response, and
    BREADY/RREADY are always high. Returns (responses, clock cycles).
    """
    s = tb.m.s

    async def channel(valid, ready, payloads):
        for payload in payloads:
            await tb.m._send(0, valid, ready, payload)

    t0 = now_ns()
    if kind == 'w':
        tasks = [cocotb.start_soon(channel(s.awvalid, s.awready, [[(s.awaddr, a), (s.awprot, 0)] for a in addrs])),
                 cocotb.start_soon(channel(s.wvalid, s.wready, [[(s.wdata, a ^ M32), (s.wstrb, 0xF)] for a in addrs]))]
        valid, ready, fields = s.bvalid, s.bready, (s.bresp,)
    else:
        tasks = [cocotb.start_soon(channel(s.arvalid, s.arready, [[(s.araddr, a), (s.arprot, 0)] for a in addrs]))]
        valid, ready, fields = s.rvalid, s.rready, (s.rresp, s.rdata)
    ready.value = 1
    out = []
    for _ in range(60 * len(addrs)):
        if len(out) == len(addrs):
            break
        await Timer(T_SAMPLE_NS, 'ns')
        if val(valid, 0):
            out.append(tuple(val(f) for f in fields))
        await FallingEdge(tb.dut.i_clk)
    assert len(out) == len(addrs), f'only {len(out)} of {len(addrs)} responses arrived'
    cycles = cycles_since(t0)
    ready.value = 0
    for task in tasks:
        await task
    return out, cycles


@cocotb.test()
async def test_win_009_pipelined_requests(dut):
    """FILTER-009: a request presented before the response of the previous one waits upstream until it has been checked itself; none bypasses the window"""
    tb = await setup(dut)
    for waits in (0, 1, 4):
        tb.sl.fixed_waits(waits)
        for kind in KINDS:
            # every order of inside / outside neighbours
            pattern = [True, True, False, False, True, False, True, True, False, True]
            addrs = [BEGIN + 0xA0 + 4 * (i % 8) if ins else OUTSIDE[i % len(OUTSIDE)]
                     for i, ins in enumerate(pattern * 3)]
            for a, b in zip(pattern, pattern[1:]):
                COV.hit('scenario.pipelined', f'{kind}/{"in" if a else "out"}_then_{"in" if b else "out"}')
            await tb.m.idle(2)
            tb.resync()
            expected = [tb.ref_read(a) if inside(a) else 0 for a in addrs]
            out, _ = await saturate(tb, kind, addrs)
            for i, (a, resp) in enumerate(zip(addrs, out)):
                assert resp[0] == (AXI_OKAY if inside(a) else AXI_SLVERR), f'{kind} {i} 0x{a:08X}: response {resp[0]}'
                if kind == 'r':
                    assert resp[1] == expected[i], f'read {i} 0x{a:08X}: 0x{resp[1]:08X}'
            log = [(e['kind'], e['addr']) for e in tb.sl.take_log()]
            assert log == [(kind, dn_addr(a)) for a in addrs if inside(a)], f'slave saw {log}'
            if kind == 'w':
                for a in addrs:
                    tb.model_write(a, a ^ M32)
    tb.finish()


async def always_ready_slave(dut, delay, log):
    """
    Slave that keeps AWREADY, WREADY and ARREADY high all the time and answers
    `delay` cycles after a request is complete. Whatever it accepts is logged.
    """
    for name in ('awready', 'wready', 'arready'):
        getattr(dut, f'dn_{name}').value = 1
    dut.dn_bvalid.value = 0
    dut.dn_rvalid.value = 0
    dut.dn_bresp.value = 0
    dut.dn_rresp.value = 0
    aw, w, ar = [], [], []
    b_cnt = r_cnt = None
    while True:
        await FallingEdge(dut.i_clk)
        if b_cnt is None and aw and w:
            b_cnt = delay
        if b_cnt is not None:
            dut.dn_bvalid.value = 1 if b_cnt == 0 else 0
            b_cnt = max(b_cnt - 1, 0)
        if r_cnt is None and ar:
            r_cnt = delay
        if r_cnt is not None:
            dut.dn_rvalid.value = 1 if r_cnt == 0 else 0
            dut.dn_rdata.value = ar[0] ^ 0x0F0F0F0F
            r_cnt = max(r_cnt - 1, 0)
        await Timer(T_SAMPLE_NS, 'ns')
        if val(dut.dn_awvalid, 0):
            aw.append(val(dut.dn_awaddr))
            log.append(('aw', aw[-1]))
        if val(dut.dn_wvalid, 0):
            w.append(val(dut.dn_wdata))
            log.append(('w', w[-1]))
        if val(dut.dn_arvalid, 0):
            ar.append(val(dut.dn_araddr))
            log.append(('ar', ar[-1]))
        if val(dut.dn_bvalid, 0) and val(dut.dn_bready, 0):
            aw.pop(0)
            w.pop(0)
            b_cnt = None
            await FallingEdge(dut.i_clk)
            dut.dn_bvalid.value = 0
            await Timer(T_SAMPLE_NS, 'ns')
        if val(dut.dn_rvalid, 0) and val(dut.dn_rready, 0):
            ar.pop(0)
            r_cnt = None
            await FallingEdge(dut.i_clk)
            dut.dn_rvalid.value = 0
            await Timer(T_SAMPLE_NS, 'ns')


@cocotb.test()
async def test_win_014_always_ready_slave(dut):
    """FILTER-009: with a slave that keeps its READY signals high, pipelined requests are still forwarded one at a time and none is lost"""
    tb = await setup(dut)
    tb.sl._task.cancel()
    for delay in (0, 1, 3):
        log = []
        slave = cocotb.start_soon(always_ready_slave(dut, delay, log))
        await tb.m.idle(2)
        pattern = [True, True, False, True, True, True, False, False, True, True]
        addrs = [BEGIN + 0x400 + 4 * i if ins else OUTSIDE[i % len(OUTSIDE)] for i, ins in enumerate(pattern * 2)]
        out, _ = await saturate(tb, 'w', addrs)
        assert [r[0] for r in out] == [AXI_OKAY if inside(a) else AXI_SLVERR for a in addrs]
        out, _ = await saturate(tb, 'r', addrs)
        assert [r[0] for r in out] == [AXI_OKAY if inside(a) else AXI_SLVERR for a in addrs]
        assert [r[1] for r in out] == [dn_addr(a) ^ 0x0F0F0F0F if inside(a) else 0 for a in addrs]
        await tb.m.idle(2)
        good = [a for a in addrs if inside(a)]
        assert [v for k, v in log if k == 'aw'] == [dn_addr(a) for a in good], 'AW beats on the slave port'
        assert [v for k, v in log if k == 'w'] == [a ^ M32 for a in good], 'W beats on the slave port'
        assert [v for k, v in log if k == 'ar'] == [dn_addr(a) for a in good], 'AR beats on the slave port'
        slave.cancel()
        await tb.m.idle(1)
    tb.finish(check_memory=False)


@cocotb.test()
async def test_win_010_fairness(dut):
    """FILTER-010: a read and a write that wait together take turns; neither direction can starve the other"""
    tb = await setup(dut)
    for waits in (0, 3):
        tb.sl.fixed_waits(waits)
        n = 24
        await tb.m.idle(2)
        tb.resync()
        t_w = cocotb.start_soon(saturate(tb, 'w', [BEGIN + 0xB0 + 4 * (i % 4) for i in range(n)]))
        t_r = cocotb.start_soon(saturate(tb, 'r', [BEGIN + 0xC0 + 4 * (i % 4) for i in range(n)]))
        await t_w
        await t_r
        kinds = ''.join(e['kind'] for e in tb.sl.take_log())
        assert len(kinds) == 2 * n and 'ww' not in kinds and 'rr' not in kinds, f'order on the slave port: {kinds}'
        tb.resync()
        # the same with one or both directions outside the window: the order
        # of the responses at the master alternates
        for w_in, r_in in ((False, True), (True, False), (False, False)):
            order = []

            async def spy():
                while True:
                    await Timer(T_SAMPLE_NS, 'ns')
                    if val(dut.up_bvalid, 0) and val(dut.up_bready, 0):
                        order.append('w')
                    if val(dut.up_rvalid, 0) and val(dut.up_rready, 0):
                        order.append('r')
                    await FallingEdge(dut.i_clk)

            await tb.m.idle(2)
            task = cocotb.start_soon(spy())
            t_w = cocotb.start_soon(saturate(tb, 'w', [(BEGIN + 0xB0 + 4 * (i % 4)) if w_in else OUTSIDE[0]
                                                      for i in range(n)]))
            t_r = cocotb.start_soon(saturate(tb, 'r', [(BEGIN + 0xC0 + 4 * (i % 4)) if r_in else OUTSIDE[1]
                                                      for i in range(n)]))
            await t_w
            await t_r
            await tb.m.idle(1)
            task.cancel()
            kinds = ''.join(order)
            assert len(kinds) == 2 * n and 'ww' not in kinds and 'rr' not in kinds, \
                f'write inside {w_in}, read inside {r_in}: responses {kinds}'
            tb.resync()
    tb.finish()


@cocotb.test()
async def test_win_011_latency(dut):
    """FILTER-011/018: no register stage is added to any channel; checking the address costs one clock cycle per transaction, and consecutive transactions need no idle time"""
    tb = await setup(dut)
    for i in range(6):
        await tb.m.idle(i % 3)
        _, w = await timed(tb.write(BEGIN + 0xD0, i))
        _, r = await timed(tb.read(BEGIN + 0xD0))
        _, bw = await timed(tb.write(OUTSIDE[0], i))
        _, br = await timed(tb.read(OUTSIDE[0]))
        assert (w, r) == (LAT_PASS, LAT_PASS), f'write {w} / read {r} cycles'
        assert (bw, br) == (LAT_BLOCK, LAT_BLOCK), f'blocked write {bw} / blocked read {br} cycles'
    # while a transaction passes, its channels are connected in the same cycle
    tb.sl.fixed_waits(3)
    for kind in KINDS:
        task = cocotb.start_soon(tb.write(BEGIN + 0xD4, 7) if kind == 'w' else tb.read(BEGIN + 0xD4))
        same = 0
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            pairs = (('awvalid', 'awready'), ('wvalid', 'wready'), ('bvalid', 'bready')) if kind == 'w' else \
                (('arvalid', 'arready'), ('rvalid', 'rready'))
            for names in pairs:
                up = [val(getattr(dut, f'up_{n}'), 0) for n in names]
                dn = [val(getattr(dut, f'dn_{n}'), 0) for n in names]
                if all(dn):
                    assert all(up), f'{names}: handshake downstream without the same handshake upstream'
                    same += 1
            await FallingEdge(dut.i_clk)
        assert same == len(pairs), f'{kind}: {same} connected handshakes'
    n = 32
    tb.sl.fixed_waits(0)
    for kind in KINDS:
        await tb.m.idle(2)
        tb.resync()
        _, cycles = await saturate(tb, kind, [BEGIN + 0x300 + 4 * (i % 8) for i in range(n)])
        assert LAT_PASS * n <= cycles <= LAT_PASS * n + 2, f'{kind}: {cycles} cycles for {n} back-to-back transactions'
        if kind == 'w':
            for i in range(n):
                tb.model_write(BEGIN + 0x300 + 4 * (i % 8), (BEGIN + 0x300 + 4 * (i % 8)) ^ M32)
        tb.sl.take_log()
    tb.finish()


@cocotb.test()
async def test_win_012_reset_during_transaction(dut):
    """FILTER-012: reset at any point of a transaction, inside or outside the window, returns the module to idle"""
    tb = await setup(dut)
    for cycle in range(1, 12):
        for addr in (BEGIN + 0x20, OUTSIDE[0]):
            tb.sl.fixed_waits(8)
            task = cocotb.start_soon(tb.m.write(addr, 0xDEAD, b_delay=6) if cycle % 2 else tb.m.read(addr, r_delay=6))
            for _ in range(cycle):
                await FallingEdge(dut.i_clk)
            dut.i_rst_n.value = 0
            task.cancel()
            tb.m.init()
            await FallingEdge(dut.i_clk)
            await FallingEdge(dut.i_clk)
            await Timer(T_SAMPLE_NS, 'ns')
            assert not tb.dn_busy() and not up_resp(dut)
            dut.i_rst_n.value = 1
            await FallingEdge(dut.i_clk)
            tb.resync()
            tb.sl.fixed_waits(0)
            await tb.write(BEGIN + 0x24, cycle)
            assert (await tb.read(BEGIN + 0x24))[0] == cycle
    # requests cut off by the reset break master rules by design
    tb.dn_mon.violations.clear()
    tb.up_mon.violations.clear()
    tb.finish()


@cocotb.test()
async def test_win_013_address_mapping(dut):
    """FILTER-013/ROUTER-001: the filter forwards the address unchanged; the router subtracts G_BASE_ADDR, so the slave sees addresses from 0"""
    tb = await setup(dut)
    for bit in range(16):
        addr = BEGIN + (1 << bit)
        task = cocotb.start_soon(tb.write(addr, bit, prot=bit % 8))
        seen = None
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            if val(dut.dn_awvalid, 0):
                seen = val(dut.dn_awaddr)
            await FallingEdge(dut.i_clk)
        assert seen == ((1 << bit) if KIND == 'router' else addr), f'AWADDR 0x{seen:08X} for 0x{addr:08X}'
        task = cocotb.start_soon(tb.read(addr))
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            if val(dut.dn_arvalid, 0):
                seen = val(dut.dn_araddr)
            await FallingEdge(dut.i_clk)
        assert seen == ((1 << bit) if KIND == 'router' else addr), f'ARADDR 0x{seen:08X} for 0x{addr:08X}'
    tb.finish()


@cocotb.test()
async def test_win_015_requests_accepted_once(dut):
    """FILTER-017: every request is accepted exactly once: one AW, one W and one AR handshake per transaction at the master, inside and outside the window"""
    tb = await setup(dut, waits='random')
    count = dict(aw=0, w=0, ar=0, b=0, r=0)

    async def spy():
        pairs = dict(aw=('awvalid', 'awready'), w=('wvalid', 'wready'), ar=('arvalid', 'arready'),
                     b=('bvalid', 'bready'), r=('rvalid', 'rready'))
        while True:
            await Timer(T_SAMPLE_NS, 'ns')
            for ch, (valid, ready) in pairs.items():
                if val(getattr(dut, f'up_{valid}'), 0) and val(getattr(dut, f'up_{ready}'), 0):
                    count[ch] += 1
            await FallingEdge(dut.i_clk)

    task = cocotb.start_soon(spy())
    n = 0
    for aw in (0, 2):
        for w in (0, 3):
            for b in (0, 4):
                for addr in (BEGIN + 0x500, OUTSIDE[0], BEGIN + 0xE500, OUTSIDE[-1]):
                    n += 1
                    await tb.write(addr, n, aw_delay=aw, w_delay=w, b_delay=b)
                    await tb.read(addr, ar_delay=w, r_delay=b)
    await tb.m.idle(2)
    task.cancel()
    assert count == dict(aw=n, w=n, ar=n, b=n, r=n), f'{n} writes and {n} reads, handshakes {count}'
    tb.finish()


@cocotb.test()
async def test_win_016_no_timeout(dut):
    """FILTER-019: the module waits for the slave and for the master as long as it takes; there is no timeout"""
    tb = await setup(dut)
    for waits in (150, 400):
        tb.sl.fixed_waits(waits)
        assert not await tb.write(BEGIN + 0x600, waits)
        assert (await tb.read(BEGIN + 0x600))[0] == waits
    tb.sl.fixed_waits(0)
    # a master that takes long: address long before data, response long unanswered
    assert not await tb.write(BEGIN + 0x604, 0x604, w_delay=300, b_delay=300)
    assert await tb.write(OUTSIDE[0], 0x604, w_delay=300, b_delay=300)
    assert (await tb.read(BEGIN + 0x604, r_delay=300))[0] == 0x604
    tb.finish()


@cocotb.test()
async def test_win_900_random_stress(dut):
    """FILTER-014: under randomised traffic inside and outside the window the slave memory always equals the reference model"""
    tb = await setup(dut)
    tb.sl.random_waits(max_wait=4, p_zero=0.5)
    rng = tb.rng
    for n in range(1500):
        if rng.random() < 0.3:
            addr = rng.choice(OUTSIDE + [rng.getrandbits(32) & ~0xFFFF | 0x8000 if not TOP else rng.getrandbits(31)])
            if inside(addr):
                addr = OUTSIDE[0]
        else:
            addr = BEGIN + rng.choice([4 * rng.randrange(16), 0xC000, 0xD000, 0xE000 + rng.randrange(4), 0xFFFC])
        if rng.random() < 0.55:
            await tb.write(addr, rng.getrandbits(32), rng.choice(ALL_STRBS), rng.randrange(8),
                           aw_delay=rng.choice([0, 0, 1, 2]), w_delay=rng.choice([0, 0, 1, 3]),
                           b_delay=rng.choice([0, 0, 2]))
        else:
            await tb.read(addr, rng.randrange(8), ar_delay=rng.choice([0, 0, 1]),
                          r_delay=rng.choice([0, 0, 1, 3]))
        await tb.m.idle(rng.choice([0, 0, 0, 2]))
        if n % 300 == 299:
            tb.sl.err_resp = AXI_DECERR if tb.sl.err_resp == AXI_SLVERR else AXI_SLVERR
    tb.finish()


@cocotb.test()
async def test_win_999_functional_coverage(dut):
    """FILTER-015: every functional coverage bin of this suite was hit"""
    start_clock(dut)
    await FallingEdge(dut.i_clk)
    COV.save()
    hit, total = COV.summary()
    dut._log.info(f'functional coverage {hit}/{total} bins')
    missing = COV.missing()
    for m in missing:
        dut._log.warning(f'coverage bin never hit: {m}')
    assert not missing, f'{len(missing)} coverage bins never hit'
