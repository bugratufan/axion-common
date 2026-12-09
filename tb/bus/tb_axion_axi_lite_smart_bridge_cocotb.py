"""
tb_axion_axi_lite_smart_bridge_cocotb.py

cocotb test suite for axion_axi_lite_smart_bridge (address-routed 1-to-N
AXI4-Lite bridge with slave timeout), built on the bus verification
components of axion_bus_tb.py.

DUT: one master port, four slave ports, g_SLAVE_TIMEOUT = 64 cycles

    slave 0   0x0000_1000 .. 0x0000_1FFF
    slave 1   0x0000_2000 .. 0x0000_20FF
    slave 2   0x8000_0000 .. 0xFFFF_FFFF
    slave 3   0x8000_0000 .. 0x8000_000F   (completely shadowed by slave 2)
    anything else is unmapped -> SLVERR

Test bench: AXI4-Lite master BFM, four AXI4-Lite slave models with their own
memory, a protocol monitor on every port, a scoreboard that knows which slave
has to see which transaction.
"""

import os
import random

import cocotb
from cocotb.triggers import FallingEdge, Timer

from axion_bus_tb import (
    cycles_since,
    ALL_STRBS, AXI_DECERR, AXI_SLVERR, COV, M32, AxiMaster, AxiMonitor, AxiSlave, T_SAMPLE_NS,
    mem_default, merge, reset, start_clock, val,
)

SEED = int(os.environ.get('AXION_SEED', '1'))
TIMEOUT = 64
RANGES = [(0x00001000, 0x00001FFF), (0x00002000, 0x000020FF),
          (0x80000000, 0xFFFFFFFF), (0x80000000, 0x8000000F)]
NUM = len(RANGES)
UNMAPPED = [0x00000000, 0x00000FFC, 0x00002100, 0x00003000, 0x7FFFFFFC]

COV.declare('scenario.target', ['slave0', 'slave1', 'slave2', 'unmapped'])
COV.declare('scenario.result', ['w/mapped/ok', 'w/mapped/err', 'r/mapped/ok', 'r/mapped/err',
                                'w/unmapped/err', 'r/unmapped/err'])
COV.declare('scenario.timeout', ['aw', 'w', 'b', 'ar', 'r'])
COV.declare('scenario.owed', [f'{k}/{q}' for k in 'wr' for q in ('rejected', 'back_in_service')])
COV.declare('scenario.up_strb', [f'{s:04b}' for s in ALL_STRBS])


def slave_err(addr, write):
    """Error map of the slave models: bits [7:4] = 0xE both, 0xD writes, 0xC reads."""
    region = (addr >> 4) & 0xF
    return region == 0xE or (region == 0xD and write) or (region == 0xC and not write)


def route(addr):
    for i, (lo, hi) in enumerate(RANGES):
        if lo <= addr <= hi:
            return i
    return None


class SmartTB:
    def __init__(self, dut):
        self.dut = dut
        start_clock(dut)
        self.m = AxiMaster(dut, 'up')
        self.slaves = [AxiSlave(dut, f'dn{i}') for i in range(NUM)]
        for i, sl in enumerate(self.slaves):
            sl.salt = 0x11111111 * (i + 1)
            sl.err_fn = slave_err
        self.up_mon = AxiMonitor(dut, 'up', 'dut_slave')
        self.dn_mons = [AxiMonitor(dut, f'dn{i}', 'dut_master') for i in range(NUM)]
        for group in [g for g in COV.groups if g.startswith('dn3.')]:
            del COV.groups[group]
        self.refs = [dict() for _ in range(NUM)]
        self.rng = random.Random(f'smart-{SEED}')

    def ref_read(self, idx, addr):
        return self.refs[idx].get(addr & ~3 & M32, mem_default(addr) ^ self.slaves[idx].salt)

    def check_logs(self, idx, kind, addr, data=None, strb=None, prot=0):
        for i, sl in enumerate(self.slaves):
            log = sl.take_log()
            if i != idx:
                assert log == [], f'slave {i} saw {log} for a transaction of slave {idx}'
                continue
            assert len(log) == 1, f'slave {i}: {len(log)} transactions, expected 1'
            got = log[0]
            assert (got['kind'], got['addr'], got['prot']) == (kind, addr, prot), \
                f'slave {i}: {got}, expected {kind} 0x{addr:08X} prot {prot}'
            if kind == 'w':
                assert (got['data'], got['strb']) == (data, strb), f'slave {i}: payload {got}'

    async def write(self, addr, data, strb=0xF, prot=0, **kw):
        idx = route(addr)
        exp_err = True if idx is None else slave_err(addr, True)
        err = await self.m.write(addr, data, strb, prot, **kw)
        assert err == exp_err, f'write 0x{addr:08X}: error {err}, expected {exp_err}'
        if idx is not None and not exp_err:
            self.refs[idx][addr & ~3] = merge(self.ref_read(idx, addr), data, strb)
        # the full, unmodified address is forwarded
        self.check_logs(idx, 'w', addr, data, strb, prot)
        COV.hit('scenario.target', 'unmapped' if idx is None else f'slave{idx}')
        COV.hit('scenario.result', f'w/{"unmapped" if idx is None else "mapped"}/{"err" if err else "ok"}')
        COV.hit('scenario.up_strb', f'{strb:04b}')
        return err

    async def read(self, addr, prot=0, **kw):
        idx = route(addr)
        exp_err = True if idx is None else slave_err(addr, False)
        data, err = await self.m.read(addr, prot, **kw)
        assert err == exp_err, f'read 0x{addr:08X}: error {err}, expected {exp_err}'
        if not err:
            assert data == self.ref_read(idx, addr), \
                f'read 0x{addr:08X}: 0x{data:08X}, expected 0x{self.ref_read(idx, addr):08X}'
        if idx is None:
            assert data == 0, 'read data of an unmapped read must be zero'
        self.check_logs(idx, 'r', addr, prot=prot)
        COV.hit('scenario.target', 'unmapped' if idx is None else f'slave{idx}')
        COV.hit('scenario.result', f'r/{"unmapped" if idx is None else "mapped"}/{"err" if err else "ok"}')
        return data, err

    def finish(self, check_memory=True):
        violations = list(self.up_mon.violations)
        for comp in self.dn_mons + self.slaves:
            violations += comp.violations
        assert not violations, f'{len(violations)} protocol violation(s):\n  ' + '\n  '.join(violations[:20])
        # between transactions every slave port is idle, its response channels included
        busy = [f'dn{i}_{n}' for i in range(NUM) for n in ('awvalid', 'wvalid', 'bready', 'arvalid', 'rready')
                if val(getattr(self.dut, f'dn{i}_{n}'))]
        assert not busy, f'slave ports not idle at the end of the test: {busy}'
        if check_memory:
            for idx, sl in enumerate(self.slaves):
                assert sl.mem == self.refs[idx], f'slave {idx}: memory differs from the reference model'
        assert self.dn_mons[3].transfers == 0 and not self.slaves[3].mem, \
            'the shadowed slave 3 must never be selected'
        COV.save()


async def setup(dut, waits=None):
    tb = SmartTB(dut)
    for sl in tb.slaves:
        if waits == 'random':
            sl.random_waits(max_wait=5)
        elif waits is not None:
            sl.fixed_waits(waits)
    await reset(dut)
    return tb


def dn_valids(dut):
    return [val(getattr(dut, f'dn{i}_awvalid')) | val(getattr(dut, f'dn{i}_wvalid'))
            | val(getattr(dut, f'dn{i}_arvalid')) for i in range(NUM)]


@cocotb.test()
async def test_smart_001_reset_idle(dut):
    """SMART-001: after reset no slave sees a request and the master sees no response"""
    tb = await setup(dut)
    for _ in range(20):
        await Timer(T_SAMPLE_NS, 'ns')
        assert dn_valids(dut) == [0] * NUM
        assert not (val(dut.up_bvalid) or val(dut.up_rvalid))
        await FallingEdge(dut.i_clk)
    tb.finish()


@cocotb.test()
async def test_smart_002_routing(dut):
    """SMART-002: a transaction reaches exactly the slave whose range contains the address"""
    tb = await setup(dut)
    for idx in range(3):
        lo, hi = RANGES[idx]
        for addr in (lo, lo + 4, lo + 0x80, hi & ~3):
            await tb.write(addr, 0xA0000000 + (addr & 0xFFF))
            data, _ = await tb.read(addr)
            assert data == 0xA0000000 + (addr & 0xFFF)
    tb.finish()


@cocotb.test()
async def test_smart_003_unmapped(dut):
    """SMART-003: an unmapped address is answered with SLVERR and reaches no slave"""
    tb = await setup(dut)
    for addr in UNMAPPED:
        assert await tb.write(addr, 0xBAD0BAD0)
        assert tb.m.last_bresp == AXI_SLVERR
        data, err = await tb.read(addr)
        assert err and data == 0 and tb.m.last_rresp == AXI_SLVERR
        # the neighbours of the unmapped address still work
        await tb.write(0x1000, addr)
        assert (await tb.read(0x1000))[0] == addr
    assert all(m.transfers == (2 * len(UNMAPPED) if i == 0 else 0) for i, m in enumerate(tb.dn_mons))
    tb.finish()


@cocotb.test()
async def test_smart_004_range_boundaries_and_priority(dut):
    """SMART-004: both ends of a range are inclusive; the lowest-index slave wins on overlap"""
    tb = await setup(dut)
    for idx in range(3):
        lo, hi = RANGES[idx]
        await tb.write(lo, 0x10000000 + idx)
        await tb.write(hi & ~3, 0x20000000 + idx)
        await tb.read(lo)
        await tb.read(hi & ~3)
    for addr in (0x00000FFC, 0x00002100, 0x7FFFFFFC):
        assert (await tb.read(addr))[1]
    # to the byte: the last byte of a range is routed, its neighbours are not
    for addr in (0x00001FFF, 0x000020FF, 0xFFFFFFFF, 0x00001001, 0x80000003):
        assert not await tb.write(addr, addr ^ 0x0F0F0F0F)
        assert (await tb.read(addr))[0] == addr ^ 0x0F0F0F0F
    for addr in (0x00000FFF, 0x00002101, 0x00002103, 0x7FFFFFFF):
        assert await tb.write(addr, 0xBAD)
        assert (await tb.read(addr))[1]
    for addr in range(0x80000000, 0x80000010, 4):
        await tb.write(addr, addr)             # slave 2, never slave 3
    assert tb.dn_mons[3].transfers == 0
    tb.finish()


@cocotb.test()
async def test_smart_005_payload_transparency(dut):
    """SMART-005: address, data, byte strobes and protection reach the slave unchanged"""
    tb = await setup(dut)
    n = 0
    for idx in range(3):
        lo = RANGES[idx][0]
        for strb in ALL_STRBS:
            n += 1
            await tb.write(lo + 0x40, 0x01020304 * (n % 60 + 1), strb=strb, prot=n % 8)
            await tb.read(lo + 0x40, prot=(n + 5) % 8)
        for bit in range(32):
            await tb.write(lo + 0x44, 1 << bit)
            assert (await tb.read(lo + 0x44))[0] == 1 << bit
        # the address is not word aligned by the bridge
        for offs in (1, 2, 3):
            await tb.write(lo + 0x48 + offs, 0x48000000 + offs)
            assert (await tb.read(lo + 0x48 + offs))[0] == 0x48000000 + offs
    tb.finish()


@cocotb.test()
async def test_smart_006_slave_wait_states(dut):
    """SMART-006: slave delays shorter than the timeout are tolerated on every channel"""
    tb = await setup(dut)
    for waits in (0, 1, 2, 5, 11, 20):
        for sl in tb.slaves:
            sl.fixed_waits(waits)
        for idx in range(3):
            await tb.write(RANGES[idx][0] + 0x50, (idx << 8) | waits)
            assert (await tb.read(RANGES[idx][0] + 0x50))[0] == (idx << 8) | waits
    tb.finish()


@cocotb.test()
async def test_smart_007_slave_errors(dut):
    """SMART-007: SLVERR and DECERR of the selected slave are passed to the master"""
    tb = await setup(dut, waits='random')
    for resp in (AXI_SLVERR, AXI_DECERR):
        for sl in tb.slaves:
            sl.err_resp = resp
        for idx in range(3):
            base = RANGES[idx][0]
            assert await tb.write(base + 0xE0, 1)
            assert tb.m.last_bresp == resp
            data, err = await tb.read(base + 0xE4)
            assert err and data == 0, f'failed read returned 0x{data:08X}'
            assert tb.m.last_rresp == resp
            assert await tb.write(base + 0xD0, 1)
            assert (await tb.read(base + 0xC0))[1]
            assert not await tb.write(base + 0xA0, resp)
    tb.finish()


@cocotb.test()
async def test_smart_022_exokay_becomes_okay(dut):
    """SMART-007: a slave response of EXOKAY, which AXI4-Lite does not have, is passed on as OKAY"""
    tb = await setup(dut)
    for sl in tb.slaves:
        sl.err_resp = 1                     # the slave models answer EXOKAY where they would answer an error
    for idx in range(3):
        base = RANGES[idx][0]
        assert not await tb.m.write(base + 0xE0, 1) and tb.m.last_bresp == 0
        data, err = await tb.m.read(base + 0xE4)
        assert not err and tb.m.last_rresp == 0
    resync(tb)
    # the monitors of the slave ports object to the slave models, by design
    for mon in tb.dn_mons:
        assert all('EXOKAY' in v for v in mon.violations), mon.violations
        mon.violations.clear()
    tb.finish()


@cocotb.test()
async def test_smart_008_master_channel_timing(dut):
    """SMART-008: AW before W, W before AW, and response back-pressure from the master"""
    tb = await setup(dut, waits='random')
    n = 0
    for aw in (0, 1, 3):
        for w in (0, 2, 4):
            for b in (0, 1, 5):
                n += 1
                addr = RANGES[n % 3][0] + 0x60
                await tb.write(addr, n, aw_delay=aw, w_delay=w, b_delay=b)
                await tb.read(addr, ar_delay=w, r_delay=b)
                await tb.read(UNMAPPED[n % len(UNMAPPED)], r_delay=b)
                await tb.write(UNMAPPED[n % len(UNMAPPED)], n, aw_delay=aw, w_delay=w, b_delay=b)
    tb.finish()


@cocotb.test()
async def test_smart_009_back_to_back(dut):
    """SMART-009: back-to-back transactions that change slave every time"""
    tb = await setup(dut)
    for i in range(40):
        for idx in ((0, 1, 2), (2, 0, 1), (1, 2, 0))[i % 3]:
            await tb.write(RANGES[idx][0] + 4 * (i % 8), (idx << 28) | i)
            await tb.read(RANGES[(idx + 1) % 3][0] + 4 * (i % 8))
    tb.finish()


@cocotb.test()
async def test_smart_010_timeout(dut):
    """SMART-010: a slave that stops answering on any channel gives SLVERR after the timeout"""
    tb = await setup(dut)
    for channel in ('aw', 'w', 'b', 'ar', 'r'):
        for mon in tb.dn_mons:
            mon.relax_master = True
        tb.dn_mons[1].bridge_rules = False
        tb.slaves[1].dead = {channel}
        t0 = cocotb.utils.get_sim_time('ns')
        if channel in ('aw', 'w', 'b'):
            err = await tb.m.write(0x2010, 0x71AE0071)
            assert err and tb.m.last_bresp == AXI_SLVERR, f'{channel}: no SLVERR after the timeout'
        else:
            data, err = await tb.m.read(0x2010)
            assert err and data == 0 and tb.m.last_rresp == AXI_SLVERR, f'{channel}: no SLVERR after the timeout'
        cycles = cycles_since(t0)
        assert TIMEOUT <= cycles <= 2 * TIMEOUT + 10, f'{channel}: response after {cycles} cycles'
        COV.hit('scenario.timeout', channel)
        # the other slaves are still served
        tb.slaves[0].take_log()
        await tb.m.idle(2 * TIMEOUT)
        for sl in tb.slaves:
            sl.take_log()
        await tb.write(0x1010, 0x1010)
        assert (await tb.read(0x1010))[0] == 0x1010
        # start over with a healthy slave 1
        tb.slaves[1].dead = set()
        await reset(dut)
        for idx, sl in enumerate(tb.slaves):
            sl.take_log()
            tb.refs[idx] = dict(sl.mem)
        await tb.write(0x2010, 0x2010)
        assert (await tb.read(0x2010))[0] == 0x2010
    # the dropped requests of the timed-out transactions break master rules by design
    for mon in tb.dn_mons:
        mon.violations.clear()
    tb.finish()


async def timed(coro):
    t0 = cocotb.utils.get_sim_time('ns')
    result = await coro
    return result, cycles_since(t0)


def resync(tb):
    """After transactions the scoreboard did not follow: take the slave state as it is."""
    for idx, sl in enumerate(tb.slaves):
        sl.take_log()
        tb.refs[idx] = dict(sl.mem)


# Clock cycles of one transaction as the master sees it, with a slave that
# answers at once: the request is registered once on its way down and the
# response once on its way up.
LATENCY = 4
# Cycles until the SLVERR of a timeout
T_TIMEOUT = TIMEOUT + 2


@cocotb.test()
async def test_smart_012_errors_with_wait_states(dut):
    """SMART-007: slave errors are passed on for every slave and every number of wait states"""
    tb = await setup(dut)
    for waits in (0, 1, 2, 3, 5, 9, 14):
        for sl in tb.slaves:
            sl.fixed_waits(waits)
        for idx in range(3):
            base = RANGES[idx][0]
            assert await tb.write(base + 0xE8, waits)
            assert (await tb.read(base + 0xE8))[1]
            assert not await tb.write(base + 0xA8, waits)
            assert (await tb.read(base + 0xA8))[0] == waits
    tb.finish()


@cocotb.test()
async def test_smart_013_simultaneous_read_and_write(dut):
    """SMART-014: a read and a write presented together are both executed, one after the other"""
    tb = await setup(dut, waits='random')
    for i in range(30):
        wr, rd = RANGES[i % 3][0] + 0x70, RANGES[(i + 1 + i // 3) % 3][0] + 0x74
        await tb.m.idle(1)
        t_w = cocotb.start_soon(tb.m.write(wr, 0x70000000 + i, b_delay=i % 3))
        t_r = cocotb.start_soon(tb.m.read(rd, r_delay=i % 2))
        assert not await t_w
        data, err = await t_r
        assert not err and data == tb.ref_read(route(rd), rd)
        tb.refs[route(wr)][wr] = 0x70000000 + i
        logs = [sl.take_log() for sl in tb.slaves]
        assert sorted((i, e['kind'], e['addr']) for i, log in enumerate(logs) for e in log) == \
            sorted([(route(wr), 'w', wr), (route(rd), 'r', rd)])
    tb.finish()


@cocotb.test()
async def test_smart_014_latency(dut):
    """SMART-015: one register stage per direction - a transaction takes 4 clock cycles with a fast slave"""
    tb = await setup(dut)
    for i in range(9):
        addr = RANGES[i % 3][0] + 0x80
        await tb.m.idle(i % 3)
        _, w = await timed(tb.write(addr, i))
        _, r = await timed(tb.read(addr))
        _, uw = await timed(tb.write(UNMAPPED[i % len(UNMAPPED)], i))
        _, ur = await timed(tb.read(UNMAPPED[i % len(UNMAPPED)]))
        assert (w, r) == (LATENCY, LATENCY), f'write {w} / read {r} cycles'
        # an unmapped address is answered without waiting for anybody
        assert (uw, ur) == (LATENCY - 1, LATENCY - 1), f'unmapped write {uw} / read {ur} cycles'
    tb.finish()


@cocotb.test()
async def test_smart_015_timeout_boundary(dut):
    """SMART-016: a response in the last cycle of the timeout is accepted, one cycle later it is a timeout"""
    tb = await setup(dut)
    for kind in ('w', 'r'):
        results = []
        for delay in range(TIMEOUT - 6, TIMEOUT + 4):
            tb.slaves[1].delays_fn = lambda d=delay: dict(aw=0, w=0, b=d, ar=0, r=d)
            if kind == 'w':
                err, cycles = await timed(tb.m.write(0x2020, delay))
            else:
                (_, err), cycles = await timed(tb.m.read(0x2020))
            results.append((err, cycles))
            # let a late response drain
            await tb.m.idle(TIMEOUT)
            resync(tb)
        errs = [e for e, _ in results]
        first = errs.index(True)
        assert 0 < first and errs == [False] * first + [True] * (len(errs) - first), f'{kind}: {results}'
        # every timeout takes the same time, and the last accepted response
        # is exactly as late as a timeout
        assert {c for e, c in results if e} == {T_TIMEOUT}, f'{kind}: {results}'
        assert results[first - 1][1] == T_TIMEOUT, f'{kind}: {results}'
        assert [c for e, c in results if not e] == list(range(T_TIMEOUT - first + 1, T_TIMEOUT + 1)), \
            f'{kind}: {results}'
    tb.finish()


@cocotb.test()
async def test_smart_016_late_response_is_discarded(dut):
    """SMART-017: a response that arrives after the timeout is consumed and never reaches the master"""
    tb = await setup(dut)
    for late in (1, 2, 7, 30, TIMEOUT - 2):
        for kind in ('w', 'r'):
            tb.slaves[1].delays_fn = lambda d=TIMEOUT + late: dict(aw=0, w=0, b=d, ar=0, r=d)
            if kind == 'w':
                assert await tb.m.write(0x2030, 0xDEAD0000 + late)
            else:
                assert (await tb.m.read(0x2030))[1]
            # the next transactions wait for the drain and get their own responses
            tb.slaves[1].fixed_waits(0)
            t_w = cocotb.start_soon(timed(tb.m.write(0x1030, 0x10300000 + late)))
            t_r = cocotb.start_soon(timed(tb.m.read(0x2034)))
            drained = False
            while not (t_w.done() and t_r.done()):
                await Timer(T_SAMPLE_NS, 'ns')
                if not drained:
                    assert not (val(dut.dn0_awvalid) or val(dut.dn1_arvalid)), \
                        'the next transaction started before the late response was taken'
                    assert not (val(dut.up_bvalid) or val(dut.up_rvalid)), 'response without a transaction'
                    if kind == 'w':
                        drained = bool(val(dut.dn1_bvalid) and val(dut.dn1_bready))
                    else:
                        drained = bool(val(dut.dn1_rvalid) and val(dut.dn1_rready))
                await FallingEdge(dut.i_clk)
            assert drained
            err, w_cycles = t_w.result()
            (data, rerr), _ = t_r.result()
            assert not err and not rerr
            assert w_cycles >= late, f'write finished after {w_cycles} cycles, before the drain ended'
            resync(tb)
            assert data == tb.ref_read(1, 0x2034)
            assert tb.slaves[0].mem[0x1030] == 0x10300000 + late
            # exactly one response per request was seen upstream
            await tb.m.idle(4)
            assert not (val(dut.up_bvalid) or val(dut.up_rvalid))
    tb.finish()


STUCK = {'aw': ('awvalid',), 'w': ('wvalid',), 'aw+w': ('awvalid', 'wvalid'), 'ar': ('arvalid',)}


@cocotb.test()
async def test_smart_017_silent_slave_is_given_up(dut):
    """SMART-018: a slave that stays silent for a second timeout period is given up: the request is withdrawn, the port is idle for a cycle, then the next transaction starts"""
    tb = await setup(dut)
    for channel in ('aw', 'w', 'aw+w', 'ar'):
        write = channel != 'ar'
        for same_slave in (False, True):
            tb.dn_mons[1].relax_master = True
            tb.dn_mons[1].bridge_rules = False
            tb.slaves[1].dead = set(channel.split('+'))
            task = cocotb.start_soon(tb.m.write(0x2040, 1) if write else tb.m.read(0x2040))
            # a transaction is queued behind it: for another slave, or the
            # same kind of request for the same slave
            await FallingEdge(dut.i_clk)
            if same_slave:
                other = cocotb.start_soon(timed(tb.m.write(0x2044, 2) if write else tb.m.read(0x2044)))
            else:
                other = cocotb.start_soon(timed(tb.m.read(0x1040) if write else tb.m.write(0x1040, 0x1040)))
            trace = []
            for _ in range(2 * TIMEOUT + 8):
                await Timer(T_SAMPLE_NS, 'ns')
                trace.append(any(val(getattr(dut, f'dn1_{n}')) for n in STUCK[channel]))
                if trace[-1] and len(trace) <= 2 * TIMEOUT:
                    assert not (val(dut.dn0_awvalid) or val(dut.dn0_arvalid)), \
                        'the next transaction started while the slave was still being waited for'
                await FallingEdge(dut.i_clk)
            # the request stays on the port for both timeout periods, then it is withdrawn
            first = trace.index(True)
            run = trace[first:].index(False)
            assert run == 2 * TIMEOUT, f'{channel}: request was on the port for {run} cycles'
            if same_slave and channel in ('aw+w', 'ar'):
                # the slave accepted nothing, so it gets the queued request:
                # its channels were low for exactly one cycle in between
                assert trace[first + run:first + run + 2] == [False, True], f'{channel}: {trace[first + run:]}'
            else:
                assert not any(trace[first + run:]), f'{channel}: {trace[first + run:]}'
            result = await task
            assert (result if write else result[1]), f'{channel}: no SLVERR'
            if not same_slave:
                _, cycles = await other
                assert 2 * TIMEOUT <= cycles <= 2 * TIMEOUT + 2 * LATENCY, f'{channel}: next transaction took {cycles} cycles'
            COV.hit('scenario.timeout', 'aw' if channel == 'aw+w' else channel)
            # start over with a healthy slave 1
            other.cancel()
            tb.m.init()
            tb.slaves[1].dead = set()
            await reset(dut)
            resync(tb)
            await tb.write(0x2040, 0x2040)
            assert (await tb.read(0x2040))[0] == 0x2040
    tb.dn_mons[1].violations.clear()
    tb.finish()


@cocotb.test()
async def test_smart_019_given_up_slave_owes_a_response(dut):
    """SMART-020: requests for a slave that was given up after it accepted (part of) a request are answered with SLVERR at once until its response has arrived; that response is discarded"""
    tb = await setup(dut)
    for channel in ('aw', 'w', 'b', 'r'):
        write = channel != 'r'
        names = ('awvalid', 'wvalid') if write else ('arvalid',)
        ready = dut.dn1_bready if write else dut.dn1_rready
        tb.dn_mons[1].relax_master = True
        tb.dn_mons[1].bridge_rules = False
        tb.slaves[1].dead = {channel}
        result = await (tb.m.write(0x2050, 0xDEAD0000) if write else tb.m.read(0x2050))
        assert (result if write else result[1])
        await tb.m.idle(TIMEOUT + 6)
        # given up: nothing is requested any more, but the response is still awaited
        assert not any(val(getattr(dut, f'dn1_{n}')) for n in names) and val(ready) == 1, f'{channel}: port after giving up'
        COV.hit('scenario.timeout', channel)
        COV.hit('scenario.owed', f'{"w" if write else "r"}/rejected')

        async def op(addr, same=True):
            """One transaction; returns (error, cycles, slave 1 saw a request)."""
            task = cocotb.start_soon(timed(tb.m.write(addr, 0x19000000 + addr) if write == same else tb.m.read(addr)))
            seen = False
            while not task.done():
                await Timer(T_SAMPLE_NS, 'ns')
                seen |= bool(dn_valids(dut)[1])
                await FallingEdge(dut.i_clk)
            result, cycles = task.result()
            return (result if write == same else result[1]), cycles, seen

        for n in range(3):
            # requests of that direction for the slave: SLVERR as for an unmapped address
            err, cycles, seen = await op(0x2054 + 4 * n)
            assert err and cycles == LATENCY - 1 and not seen, f'{channel}: {err}, {cycles} cycles, seen {seen}'
            assert (tb.m.last_bresp if write else tb.m.last_rresp) == AXI_SLVERR
            # the other slaves are served as usual
            err, cycles, _ = await op(0x1054 + 4 * n)
            assert not err and cycles == LATENCY, f'{channel}: slave 0 {err}, {cycles} cycles'
        if channel in ('b', 'r'):
            # the other direction still reaches the slave
            err, cycles, seen = await op(0x2060, same=False)
            assert not err and cycles == LATENCY and seen, f'{channel}: other direction {err}, {cycles} cycles'
            # the late response arrives: it is discarded, and the slave is back
            tb.slaves[1].dead = set()
            for _ in range(8):
                await Timer(T_SAMPLE_NS, 'ns')
                assert not (val(dut.up_bvalid) or val(dut.up_rvalid)), 'the late response reached the master'
                await FallingEdge(dut.i_clk)
            assert val(ready) == 0, f'{channel}: still waiting after the late response'
            resync(tb)
            await tb.write(0x2064, 0x00C0FFEE)
            assert (await tb.read(0x2064))[0] == 0x00C0FFEE
            COV.hit('scenario.owed', f'{"w" if write else "r"}/back_in_service')
        # reset puts the slave back in service
        tb.slaves[1].dead = set()
        await reset(dut)
        resync(tb)
        await tb.write(0x2068, 0x68)
        assert (await tb.read(0x2068))[0] == 0x68
    tb.dn_mons[1].violations.clear()
    tb.finish()


@cocotb.test()
async def test_smart_018_timeout_restarts_for_every_transaction(dut):
    """SMART-019: the timeout counts from the start of each transaction, also back-to-back"""
    tb = await setup(dut)
    # every transaction uses most of the timeout; a counter that kept running
    # across transactions would expire
    tb.slaves[0].delays_fn = lambda: dict(aw=0, w=0, b=TIMEOUT - 8, ar=0, r=TIMEOUT - 8)
    tb.slaves[2].delays_fn = lambda: dict(aw=TIMEOUT // 2, w=3, b=TIMEOUT // 4, ar=TIMEOUT // 2, r=TIMEOUT // 4)
    for i in range(6):
        await tb.write(0x1050, i)
        await tb.read(0x80000050)
        await tb.read(0x1050)
        await tb.write(0x80000050, i)
    tb.finish()


@cocotb.test()
async def test_smart_011_reset_during_transaction(dut):
    """SMART-011: reset in the middle of a transaction returns the bridge to idle"""
    tb = await setup(dut)
    for cycle in range(1, 12):
        tb.slaves[0].fixed_waits(8)
        task = cocotb.start_soon(tb.m.write(0x1020, 0xDEAD) if cycle % 2 else tb.m.read(0x1020))
        for _ in range(cycle):
            await FallingEdge(dut.i_clk)
        dut.i_rst_n.value = 0
        task.cancel()
        tb.m.init()
        await FallingEdge(dut.i_clk)
        await FallingEdge(dut.i_clk)
        await Timer(T_SAMPLE_NS, 'ns')
        assert dn_valids(dut) == [0] * NUM and not (val(dut.up_bvalid) or val(dut.up_rvalid))
        assert not any(val(getattr(dut, f'dn{i}_{n}')) for i in range(NUM) for n in ('bready', 'rready'))
        dut.i_rst_n.value = 1
        await FallingEdge(dut.i_clk)
        for idx, sl in enumerate(tb.slaves):
            sl.take_log()
            tb.refs[idx] = dict(sl.mem)
        tb.slaves[0].fixed_waits(0)
        await tb.write(0x1024, cycle)
        assert (await tb.read(0x1024))[0] == cycle
    # reset while an unmapped request is answered, while a timed-out request
    # is drained, and while a given-up slave still owes its response
    tb.dn_mons[1].relax_master = True
    tb.dn_mons[1].bridge_rules = False
    for kind in 'wr':
        for point in ('unmapped', 'drain', 'owed'):
            tb.slaves[1].dead = set() if point == 'unmapped' else {'b', 'r'}
            addr = 0x3000 if point == 'unmapped' else 0x2020
            task = cocotb.start_soon(tb.m.write(addr, 0xDEAD) if kind == 'w' else tb.m.read(addr))
            for _ in range({'unmapped': 2, 'drain': TIMEOUT + 10, 'owed': 2 * TIMEOUT + 10}[point]):
                await FallingEdge(dut.i_clk)
            dut.i_rst_n.value = 0
            task.cancel()
            tb.m.init()
            await FallingEdge(dut.i_clk)
            await FallingEdge(dut.i_clk)
            await Timer(T_SAMPLE_NS, 'ns')
            assert dn_valids(dut) == [0] * NUM and not (val(dut.up_bvalid) or val(dut.up_rvalid)), f'{kind} {point}'
            assert not any(val(getattr(dut, f'dn{i}_{n}')) for i in range(NUM) for n in ('bready', 'rready')), \
                f'{kind} {point}'
            tb.slaves[1].dead = set()
            await reset(dut)
            resync(tb)
            # every slave is in service again
            await tb.write(0x2024, 0x2024)
            assert (await tb.read(0x2024))[0] == 0x2024
    tb.dn_mons[1].violations.clear()
    tb.finish()


OUTPUTS = ['up_awready', 'up_wready', 'up_bvalid', 'up_bresp', 'up_arready', 'up_rvalid', 'up_rdata', 'up_rresp'] + \
    [f'dn{i}_{n}' for i in range(NUM) for n in ('awaddr', 'awvalid', 'awprot', 'wdata', 'wstrb', 'wvalid', 'bready',
                                                'araddr', 'arvalid', 'arprot', 'rready')]
INPUTS = ['up_awaddr', 'up_awvalid', 'up_awprot', 'up_wdata', 'up_wstrb', 'up_wvalid', 'up_bready', 'up_araddr',
          'up_arvalid', 'up_arprot', 'up_rready'] + \
    [f'dn{i}_{n}' for i in range(NUM) for n in ('awready', 'wready', 'bresp', 'bvalid', 'arready', 'rdata', 'rresp',
                                                'rvalid')]


@cocotb.test()
async def test_smart_020_outputs_are_registered(dut):
    """SMART-015: no output of the smart bridge depends combinationally on an input"""
    tb = await setup(dut, waits='random')
    rng = random.Random(f'registered-{SEED}')

    async def disturb():
        # late in every cycle, after everybody has sampled: invert every
        # input for a moment and look at the outputs
        while True:
            await FallingEdge(dut.i_clk)
            await Timer(T_SAMPLE_NS + 1, 'ns')
            before = [val(getattr(dut, n)) for n in OUTPUTS]
            saved = [(getattr(dut, n), getattr(dut, n).value) for n in INPUTS]
            for sig, value in saved:
                try:
                    sig.value = ~int(value) & ((1 << len(sig)) - 1)
                except ValueError:
                    pass
            await Timer(0.5, 'ns')
            after = [val(getattr(dut, n)) for n in OUTPUTS]
            for sig, value in saved:
                sig.value = value
            changed = [n for n, x, y in zip(OUTPUTS, before, after) if x != y]
            assert not changed, f'outputs follow an input within the cycle: {changed}'

    task = cocotb.start_soon(disturb())
    for n in range(60):
        addr = rng.choice([0x1000, 0x2000, 0x80000000, 0x3000]) + 4 * rng.randrange(8)
        if n % 2:
            await tb.write(addr, rng.getrandbits(32), b_delay=rng.choice([0, 2]))
        else:
            await tb.read(addr, r_delay=rng.choice([0, 2]))
    task.cancel()
    tb.finish()


@cocotb.test()
async def test_smart_021_read_write_alternate(dut):
    """SMART-014: when reads and writes wait together they are executed alternately; neither direction can starve the other"""
    tb = await setup(dut)
    for waits in (0, 2):
        tb.slaves[0].fixed_waits(waits)
        await tb.m.idle(2)
        resync(tb)
        n = 16

        async def stream(write):
            for i in range(n):
                if write:
                    assert not await tb.m.write(0x1300 + 4 * (i % 8), i)
                else:
                    assert not (await tb.m.read(0x1340 + 4 * (i % 8)))[1]

        t_w = cocotb.start_soon(stream(True))
        t_r = cocotb.start_soon(stream(False))
        await t_w
        await t_r
        kinds = ''.join(e['kind'] for e in tb.slaves[0].log)
        # each stream offers its next request as soon as its response is
        # there, so both directions wait all the time: strict alternation
        assert len(kinds) == 2 * n and 'www' not in kinds and 'rrr' not in kinds, f'slave 0 saw {kinds}'
        resync(tb)
    tb.finish()


@cocotb.test()
async def test_smart_900_random_stress(dut):
    """SMART-012: 1200 random transactions over all slaves and unmapped addresses"""
    tb = await setup(dut)
    for n, sl in enumerate(tb.slaves):
        sl.random_waits(max_wait=1 + 2 * n, p_zero=0.5)
    rng = tb.rng
    for _ in range(1200):
        if rng.random() < 0.15:
            addr = rng.choice(UNMAPPED)
        else:
            lo, hi = RANGES[rng.choice([0, 1, 2])]
            addr = rng.choice([lo, hi & ~3, lo + 4 * rng.randrange(16)])
            if rng.random() < 0.15:
                addr = lo + 0xC0 + 0x10 * rng.randrange(3)
        if rng.random() < 0.55:
            await tb.write(addr, rng.getrandbits(32), rng.choice(ALL_STRBS), rng.randrange(8),
                           aw_delay=rng.choice([0, 0, 1, 2]), w_delay=rng.choice([0, 0, 1, 3]),
                           b_delay=rng.choice([0, 0, 2]))
        else:
            await tb.read(addr, rng.randrange(8), ar_delay=rng.choice([0, 0, 1]),
                          r_delay=rng.choice([0, 0, 1, 3]))
        await tb.m.idle(rng.choice([0, 0, 0, 2]))
    tb.finish()


@cocotb.test()
async def test_smart_999_functional_coverage(dut):
    """SMART-013: every functional coverage bin of this suite was hit"""
    start_clock(dut)
    await FallingEdge(dut.i_clk)
    COV.save()
    hit, total = COV.summary()
    dut._log.info(f'functional coverage {hit}/{total} bins')
    missing = COV.missing()
    for m in missing:
        dut._log.warning(f'coverage bin never hit: {m}')
    assert not missing, f'{len(missing)} coverage bins never hit'
