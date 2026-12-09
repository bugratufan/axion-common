"""
tb_axion_axi_lite_bridge_cocotb.py

cocotb test suite for axion_axi_lite_bridge (broadcast 1-to-N AXI4-Lite bridge
with timeout), built on the bus verification components of tb/bus/axion_bus_tb.py.

DUT: axion_axi_lite_bridge_wrap, one master port, AXION_NUM_SLAVES slave ports
(1 to 3, default 3), timeout 2**AXION_TIMEOUT_WIDTH clock cycles (default 64).

The bridge has no address map: every request goes to every slave and each
slave decides by itself. The slave models of this test bench do that with
address bits [15:12]:

    0x0xxx  slave 0 answers OKAY          0x3xxx  nobody answers OKAY
    0x1xxx  slave 1 answers OKAY          0x4xxx  slaves 0 and 1 answer OKAY
    0x2xxx  slave 2 answers OKAY          0x5xxx  every slave answers OKAY

    address bits [7:4] = 0xD: no slave accepts a write
                         0xC: no slave accepts a read

A slave that does not answer OKAY answers SLVERR (or DECERR) and leaves its
memory alone.

Test bench: AXI4-Lite master BFM, one AXI4-Lite slave model with its own
memory per port, a protocol monitor on every port, a checker that every slave
port carries each request exactly once, and a scoreboard that expects every
request on every slave port, unmodified and in order.
"""

import os
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / 'bus'))

import cocotb                                                   # noqa: E402
from cocotb.triggers import FallingEdge, Timer                   # noqa: E402

from axion_bus_tb import (                                       # noqa: E402
    cycles_since,
    ALL_STRBS, AXI_DECERR, AXI_OKAY, AXI_SLVERR, COV, M32, AxiMaster, AxiMonitor, AxiSlave,
    T_SAMPLE_NS, mem_default, merge, now_ns, reset, start_clock, val,
)

SEED = int(os.environ.get('AXION_SEED', '1'))
NUM = int(os.environ.get('AXION_NUM_SLAVES', '3'))
TIMEOUT = 2 ** int(os.environ.get('AXION_TIMEOUT_WIDTH', '6'))

# Clock cycles of one transaction as the master sees it, with slaves that
# answer at once: the request is registered once on its way down and the
# response once on its way up.
LATENCY = 4
# Cycles until the SLVERR of a timeout
T_TIMEOUT = TIMEOUT + 2

KINDS = ('w', 'r')
OWNERS = ['none', 'one'] + (['several'] if NUM > 1 else [])
COV.declare('scenario.owners', [f'{k}/{o}' for k in KINDS for o in OWNERS])
COV.declare('scenario.up_strb', [f'{s:04b}' for s in ALL_STRBS])
COV.declare('scenario.timeout', ['aw', 'w', 'b', 'ar', 'r'])
COV.declare('scenario.quarantine', [f'{k}/{q}' for k in KINDS for q in ('left_out', 'back_in_service')])
COV.declare('scenario.drain', [f'{k}/{d}' for k in KINDS
                               for d in (['late_response'] if NUM > 1 else []) + ['given_up']])
if NUM > 1:
    COV.declare('scenario.okay_order', [f'{k}/{o}' for k in KINDS
                                        for o in ('before_errors', 'with_errors', 'after_errors')])
    COV.declare('scenario.partial', [f'{k}/{p}' for k in KINDS for p in ('okay_and_silent', 'error_and_silent')])


def owns(idx, addr, write):
    """True when slave `idx` answers OKAY to this request."""
    region, sub = (addr >> 12) & 0xF, (addr >> 4) & 0xF
    if (sub == 0xD and write) or (sub == 0xC and not write):
        return False
    if region < 3:
        return region == idx
    if region == 4:
        return idx in (0, 1)
    return region == 5


def owners(addr, write):
    return [i for i in range(NUM) if owns(i, addr, write)]


class SingleBeat:
    """
    Every slave port carries each request exactly once: in the cycle after a
    handshake on AW, W or AR the VALID of that channel is low.
    """
    CHANNELS = (('awvalid', 'awready'), ('wvalid', 'wready'), ('arvalid', 'arready'))

    def __init__(self, dut, prefix):
        self.dut = dut
        self.prefix = prefix
        self.violations = []
        self.beats = {v: 0 for v, _ in self.CHANNELS}
        cocotb.start_soon(self._run())

    async def _run(self):
        sigs = [(v, getattr(self.dut, f'{self.prefix}_{v}'), getattr(self.dut, f'{self.prefix}_{r}'))
                for v, r in self.CHANNELS]
        prev = None
        while True:
            await FallingEdge(self.dut.i_clk)
            await Timer(T_SAMPLE_NS, 'ns')
            if val(self.dut.i_rst_n, 0) == 0:
                prev = None
                continue
            cur = {name: (val(valid, 0), val(ready, 0)) for name, valid, ready in sigs}
            for name, (valid, ready) in cur.items():
                if valid and ready:
                    self.beats[name] += 1
                if prev is not None and prev[name] == (1, 1) and valid:
                    self.violations.append(f'{now_ns()}ns {self.prefix}: {name} still high after its handshake')
            prev = cur


class BcastTB:
    def __init__(self, dut):
        self.dut = dut
        start_clock(dut)
        self.m = AxiMaster(dut, 'up')
        self.slaves = [AxiSlave(dut, f'dn{i}') for i in range(NUM)]
        for i, sl in enumerate(self.slaves):
            sl.salt = 0x11111111 * (i + 1)
            sl.err_fn = lambda addr, write, i=i: not owns(i, addr, write)
        self.up_mon = AxiMonitor(dut, 'up', 'dut_slave')
        self.dn_mons = [AxiMonitor(dut, f'dn{i}', 'dut_master') for i in range(NUM)]
        self.beats = [SingleBeat(dut, f'dn{i}') for i in range(NUM)]
        self.refs = [dict() for _ in range(NUM)]
        # what every slave has to see, in order
        self.expected = [[] for _ in range(NUM)]
        self.rng = random.Random(f'bcast-{SEED}')

    def ref_read(self, idx, addr):
        return self.refs[idx].get(addr & ~3 & M32, mem_default(addr) ^ self.slaves[idx].salt)

    def expect(self, kind, addr, data=None, strb=None, prot=0):
        for queue in self.expected:
            queue.append((kind, addr, data, strb, prot))

    def model_write(self, addr, data, strb=0xF):
        for i in owners(addr, True):
            self.refs[i][addr & ~3 & M32] = merge(self.ref_read(i, addr), data, strb)

    async def write(self, addr, data, strb=0xF, prot=0, **kw):
        own = owners(addr, True)
        err = await self.m.write(addr, data, strb, prot, **kw)
        assert err == (not own), f'write 0x{addr:08X}: error {err}, expected {not own}'
        assert self.m.last_bresp == (AXI_OKAY if own else AXI_SLVERR), f'BRESP {self.m.last_bresp}'
        self.model_write(addr, data, strb)
        self.expect('w', addr, data, strb, prot)
        COV.hit('scenario.owners', f'w/{("none", "one")[len(own)] if len(own) < 2 else "several"}')
        COV.hit('scenario.up_strb', f'{strb:04b}')
        return err

    async def read(self, addr, prot=0, **kw):
        own = owners(addr, False)
        data, err = await self.m.read(addr, prot, **kw)
        assert err == (not own), f'read 0x{addr:08X}: error {err}, expected {not own}'
        if err:
            assert data == 0 and self.m.last_rresp == AXI_SLVERR, \
                f'failed read: data 0x{data:08X}, RRESP {self.m.last_rresp}'
        else:
            good = {self.ref_read(i, addr) for i in own}
            assert data in good and self.m.last_rresp == AXI_OKAY, \
                f'read 0x{addr:08X}: 0x{data:08X}, expected one of {[hex(g) for g in good]}'
        self.expect('r', addr, prot=prot)
        COV.hit('scenario.owners', f'r/{("none", "one")[len(own)] if len(own) < 2 else "several"}')
        return data, err

    def port_busy(self):
        d = self.dut
        return any(val(getattr(d, f'dn{i}_{n}'), 0) for i in range(NUM)
                   for n in ('awvalid', 'wvalid', 'bready', 'arvalid', 'rready'))

    async def drained(self, limit=3 * TIMEOUT):
        """Wait until the slave ports are idle (late responses taken)."""
        await self.m.idle(1)
        for _ in range(limit):
            await Timer(T_SAMPLE_NS, 'ns')
            busy = self.port_busy()
            await FallingEdge(self.dut.i_clk)
            if not busy:
                return
        raise AssertionError('the slave ports never became idle')

    def resync(self):
        """After transactions the scoreboard did not follow: take the slave state as it is."""
        for idx, sl in enumerate(self.slaves):
            sl.take_log()
            self.refs[idx] = dict(sl.mem)
            self.expected[idx] = []

    async def finish(self, check_memory=True):
        await self.drained()
        violations = list(self.up_mon.violations)
        for comp in self.dn_mons + self.slaves + self.beats:
            violations += comp.violations
        assert not violations, f'{len(violations)} protocol violation(s):\n  ' + '\n  '.join(violations[:20])
        for idx, sl in enumerate(self.slaves):
            log = [(e['kind'], e['addr'], e['data'] if e['kind'] == 'w' else None,
                    e['strb'] if e['kind'] == 'w' else None, e['prot']) for e in sl.take_log()]
            exp, self.expected[idx] = self.expected[idx], []
            assert len(log) == len(exp), f'slave {idx} saw {len(log)} requests, expected {len(exp)}'
            for n, (got, want) in enumerate(zip(log, exp)):
                assert got == want, f'slave {idx}, request {n}: {got}, expected {want}'
            if check_memory:
                assert sl.mem == self.refs[idx], f'slave {idx}: memory differs from the reference model'
        COV.save()


async def setup(dut, waits=None):
    tb = BcastTB(dut)
    for sl in tb.slaves:
        if waits == 'random':
            sl.random_waits(max_wait=5)
        elif waits is not None:
            sl.fixed_waits(waits)
    await reset(dut)
    return tb


def dn(dut, idx, name):
    return val(getattr(dut, f'dn{idx}_{name}'), 0)


def up_resp(dut):
    return val(dut.up_bvalid, 0) or val(dut.up_rvalid, 0)


async def timed(coro):
    t0 = now_ns()
    result = await coro
    return result, cycles_since(t0)


def delays(aw=0, w=0, b=0, ar=0, r=0):
    return lambda: dict(aw=aw, w=w, b=b, ar=ar, r=r)


# =============================================================================
# AXI4-Lite protocol rules on the ports of the bridge
# =============================================================================
@cocotb.test()
async def test_bcast_001_reset_idle(dut):
    """AXI-LITE-008: after reset no slave sees a request and the master sees no response"""
    tb = await setup(dut)
    for _ in range(20):
        await Timer(T_SAMPLE_NS, 'ns')
        assert not tb.port_busy() and not up_resp(dut)
        # the bridge is ready for a request on every channel; the response
        # signals are at their defaults
        assert (val(dut.up_awready), val(dut.up_wready), val(dut.up_arready)) == (1, 1, 1)
        assert (val(dut.up_bresp), val(dut.up_rresp), val(dut.up_rdata)) == (AXI_OKAY, AXI_OKAY, 0)
        await FallingEdge(dut.i_clk)
    # the same while reset is active
    dut.i_rst_n.value = 0
    for _ in range(3):
        await FallingEdge(dut.i_clk)
        await Timer(T_SAMPLE_NS, 'ns')
        assert not tb.port_busy() and not up_resp(dut)
    dut.i_rst_n.value = 1
    await FallingEdge(dut.i_clk)
    await tb.finish()


@cocotb.test()
async def test_bcast_002_write_channels(dut):
    """AXI-LITE-001/002/003: AW and W in any order and with any gap, B held until BREADY, on every port"""
    tb = await setup(dut, waits='random')
    n = 0
    for aw in (0, 1, 3):
        for w in (0, 2, 5):
            for b in (0, 1, 6):
                n += 1
                await tb.write(0x1000 * (n % 6) + 0x40, n, aw_delay=aw, w_delay=w, b_delay=b)
    await tb.finish()


@cocotb.test()
async def test_bcast_003_read_channels(dut):
    """AXI-LITE-004/005: AR with any delay, R held until RREADY, on every port"""
    tb = await setup(dut, waits='random')
    n = 0
    for ar in (0, 1, 4):
        for r in (0, 1, 2, 7):
            n += 1
            await tb.read(0x1000 * (n % 6) + 0x44, ar_delay=ar, r_delay=r)
    await tb.finish()


@cocotb.test()
async def test_bcast_004_okay_response(dut):
    """AXI-LITE-006: a request one slave accepts is answered OKAY and has its effect on that slave only"""
    tb = await setup(dut)
    for idx in range(NUM):
        base = 0x1000 * idx
        assert not await tb.write(base + 0x10, 0xC0DE0000 + idx)
        data, err = await tb.read(base + 0x10)
        assert not err and data == 0xC0DE0000 + idx
        assert tb.slaves[idx].mem == {base + 0x10: 0xC0DE0000 + idx}
    await tb.finish()


@cocotb.test()
async def test_bcast_006_exokay_counts_as_okay(dut):
    """AXI-LITE-006: a slave response of EXOKAY counts as OKAY and is returned as OKAY"""
    tb = await setup(dut)
    for sl in tb.slaves:
        sl.err_resp = 1                     # the slave models answer EXOKAY where they would answer an error
    for addr in (0x3010, 0x3014):           # no slave owns these: all of them answer EXOKAY
        assert not await tb.m.write(addr, 0x0E0E0E0E) and tb.m.last_bresp == AXI_OKAY
        data, err = await tb.m.read(addr)
        assert not err and tb.m.last_rresp == AXI_OKAY
    await tb.drained()
    tb.resync()
    # EXOKAY is not an AXI4-Lite response: the monitors of the slave ports object to the slave models, by design
    for mon in tb.dn_mons:
        assert all('EXOKAY' in v for v in mon.violations), mon.violations
        mon.violations.clear()
    await tb.finish()


@cocotb.test()
async def test_bcast_005_slverr_response(dut):
    """AXI-LITE-007: a request no slave accepts is answered SLVERR, whatever error code the slaves use; a failed read returns zero"""
    tb = await setup(dut, waits='random')
    for resp in (AXI_SLVERR, AXI_DECERR):
        for sl in tb.slaves:
            sl.err_resp = resp
        for addr in (0x3000, 0x3F00, 0x6000, 0xF000, 0x00D0, 0x10D4, 0x50D8):
            assert await tb.write(addr, 0xBAD00000 + resp)
        for addr in (0x3000, 0x3F00, 0x7000, 0x00C0, 0x20C4, 0x50C8):
            data, err = await tb.read(addr)
            assert err and data == 0
        # the error does not stick
        assert not await tb.write(0x0020, resp)
        assert (await tb.read(0x0020))[0] == resp
    await tb.finish()


# =============================================================================
# Bridge behaviour
# =============================================================================
@cocotb.test()
async def test_bcast_010_broadcast(dut):
    """AXION-COMMON-001: a request appears on all slave ports in the same clock cycle with identical contents"""
    tb = await setup(dut)
    for sl in tb.slaves:
        sl.fixed_waits(3)
    for n in range(8):
        addr, data, strb, prot = 0x1000 * (n % 6) + 4 * n, 0xB0000000 + n, ALL_STRBS[1 + n], n % 8
        write = n % 2 == 0
        task = cocotb.start_soon(tb.write(addr, data, strb, prot) if write else tb.read(addr, prot))
        seen = False
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            names = ('awvalid', 'wvalid', 'bready') if write else ('arvalid', 'rready')
            ports = [[dn(dut, i, name) for name in names] for i in range(NUM)]
            if any(any(p) for p in ports) and not seen:
                # the first cycle in which any port carries the request: all of them do
                seen = True
                for i in range(NUM):
                    assert all(ports[i]), f'slave {i} did not get the request in the first cycle: {ports}'
                    if write:
                        assert (dn(dut, i, 'awaddr'), dn(dut, i, 'awprot'), dn(dut, i, 'wdata'),
                                dn(dut, i, 'wstrb')) == (addr, prot, data, strb)
                    else:
                        assert (dn(dut, i, 'araddr'), dn(dut, i, 'arprot')) == (addr, prot)
            await FallingEdge(dut.i_clk)
        assert seen
    await tb.finish()


@cocotb.test(skip=NUM < 2)
async def test_bcast_011_first_okay(dut):
    """AXION-COMMON-002: the OKAY response is returned as soon as it arrives, without waiting for the error responses of the other slaves"""
    tb = await setup(dut)
    for kind in KINDS:
        for own in range(NUM):
            for d_own, d_other in ((0, 9), (3, 12), (5, 5), (9, 0), (12, 3)):
                for i, sl in enumerate(tb.slaves):
                    d = d_own if i == own else d_other
                    sl.delays_fn = delays(b=d, r=d)
                addr = 0x1000 * own + 0x80
                if kind == 'w':
                    _, cycles = await timed(tb.write(addr, (d_own << 8) | d_other))
                else:
                    (data, _), cycles = await timed(tb.read(addr))
                    assert data == tb.ref_read(own, addr)
                assert cycles == LATENCY + d_own, \
                    f'{kind}, owner {own} after {d_own}, others after {d_other}: {cycles} cycles'
                COV.hit('scenario.okay_order', f'{kind}/' + ('before_errors' if d_own < d_other else
                                                              'with_errors' if d_own == d_other else 'after_errors'))
                # the response of the slower slaves is taken before the next request
                await tb.drained()
    await tb.finish()


@cocotb.test(skip=NUM < 2)
async def test_bcast_012_several_okay(dut):
    """AXION-COMMON-018: when several slaves answer OKAY the read data of the first is returned, of the lowest index if they answer together"""
    tb = await setup(dut)
    addr = 0x5100
    for fastest in range(NUM):
        for i, sl in enumerate(tb.slaves):
            sl.delays_fn = delays(r=0 if i == fastest else 4 + i, b=0 if i == fastest else 4 + i)
        data, err = await tb.read(addr + 4 * fastest)
        assert not err and data == tb.ref_read(fastest, addr + 4 * fastest), f'fastest slave {fastest}: 0x{data:08X}'
        await tb.drained()
    for d in (0, 1, 6):
        for sl in tb.slaves:
            sl.fixed_waits(d)
        data, _ = await tb.read(addr + 0x20 + 4 * d)
        assert data == tb.ref_read(0, addr + 0x20 + 4 * d), 'slaves answer together: slave 0 has priority'
        if NUM > 2:
            # slaves 1 and 2 together, slave 0 later
            tb.slaves[0].delays_fn = delays(ar=d, r=d + 5)
            data, _ = await tb.read(addr + 0x40 + 4 * d)
            assert data == tb.ref_read(1, addr + 0x40 + 4 * d), 'slaves 1 and 2 answer together: slave 1 has priority'
            await tb.drained()
    # a write reaches all of them, and all of them answer the read with the same data
    for sl in tb.slaves:
        sl.random_waits(max_wait=4)
    for n in range(12):
        assert not await tb.write(0x5200 + 4 * (n % 4), 0x52000000 + n)
        assert (await tb.read(0x5200 + 4 * (n % 4)))[0] == 0x52000000 + n
        assert not await tb.write(0x4200 + 4 * (n % 4), 0x42000000 + n)
        assert (await tb.read(0x4200 + 4 * (n % 4)))[0] == 0x42000000 + n
    await tb.finish()


@cocotb.test()
async def test_bcast_013_all_error(dut):
    """AXION-COMMON-003: when every slave answers with an error the bridge waits for all of them and returns SLVERR"""
    tb = await setup(dut)
    for kind in KINDS:
        for slowest in range(NUM):
            for d in (0, 2, 7, 15):
                for i, sl in enumerate(tb.slaves):
                    sl.delays_fn = delays(b=d if i == slowest else d // 2, r=d if i == slowest else d // 2)
                if kind == 'w':
                    err, cycles = await timed(tb.write(0x3100, d))
                else:
                    (_, err), cycles = await timed(tb.read(0x3100))
                assert err and cycles == LATENCY + d, f'{kind}: slowest slave after {d}, response after {cycles} cycles'
    await tb.finish()


@cocotb.test()
async def test_bcast_014_timeout(dut):
    """AXION-COMMON-004: if no slave answers on some channel (AW, W, B, AR or R) the master gets SLVERR after the timeout"""
    tb = await setup(dut)
    for channel in ('aw', 'w', 'b', 'ar', 'r'):
        for mon in tb.dn_mons:
            mon.relax_master = True
            mon.bridge_rules = False
        for sl in tb.slaves:
            sl.dead = {channel}
        if channel in ('aw', 'w', 'b'):
            err, cycles = await timed(tb.m.write(0x0010, 0x71AE0071))
            assert err and tb.m.last_bresp == AXI_SLVERR, f'{channel}: no SLVERR after the timeout'
        else:
            (data, err), cycles = await timed(tb.m.read(0x0010))
            assert err and data == 0 and tb.m.last_rresp == AXI_SLVERR, f'{channel}: no SLVERR after the timeout'
        assert cycles == T_TIMEOUT, f'{channel}: response after {cycles} cycles'
        COV.hit('scenario.timeout', channel)
        # start over with healthy slaves
        for sl in tb.slaves:
            sl.dead = set()
        await reset(dut)
        tb.resync()
        await tb.write(0x0010, 0x2010)
        assert (await tb.read(0x0010))[0] == 0x2010
    # the requests dropped by the reset break master rules by design
    for mon in tb.dn_mons:
        mon.violations.clear()
    await tb.finish()


@cocotb.test()
async def test_bcast_015_slave_count(dut):
    """AXION-COMMON-005: every slave port of the configured number works on its own"""
    tb = await setup(dut, waits='random')
    assert len(tb.slaves) == NUM
    for rounds in range(6):
        for idx in range(3):
            addr = 0x1000 * idx + 0x90 + 4 * rounds
            err = await tb.write(addr, (idx << 16) | rounds)
            assert err == (idx >= NUM), f'slave {idx} of {NUM}: write error {err}'
            data, err = await tb.read(addr)
            assert err == (idx >= NUM) and (err or data == (idx << 16) | rounds)
    await tb.drained()
    for idx in range(NUM):
        assert tb.dn_mons[idx].transfers == 36, f'slave port {idx} saw {tb.dn_mons[idx].transfers} transactions'
        assert len(tb.slaves[idx].mem) == 6
    await tb.finish()


@cocotb.test()
async def test_bcast_016_write_sequence(dut):
    """AXION-COMMON-006: a write starts downstream only when the master has given both address and data, and is answered only after a slave has"""
    tb = await setup(dut)
    for aw_delay, w_delay in ((0, 6), (6, 0), (0, 0), (2, 3)):
        for sl in tb.slaves:
            sl.fixed_waits(2)
        task = cocotb.start_soon(tb.write(0x0060, aw_delay * 16 + w_delay, aw_delay=aw_delay, w_delay=w_delay))
        got_aw = got_w = got_b = False
        while not task.done():
            await Timer(T_SAMPLE_NS, 'ns')
            if tb.port_busy():
                assert got_aw and got_w, 'request on the slave ports before the master gave address and data'
            if val(dut.up_bvalid, 0):
                assert got_b, 'BVALID before any slave has responded'
            got_aw |= bool(val(dut.up_awvalid, 0) and val(dut.up_awready, 0))
            got_w |= bool(val(dut.up_wvalid, 0) and val(dut.up_wready, 0))
            got_b |= any(dn(dut, i, 'bvalid') and dn(dut, i, 'bready') for i in range(NUM))
            await FallingEdge(dut.i_clk)
        assert got_aw and got_w and got_b
    await tb.finish()


@cocotb.test()
async def test_bcast_017_read_sequence(dut):
    """AXION-COMMON-007: a read is answered only after a slave has, with the data of that slave"""
    tb = await setup(dut)
    for waits in (0, 1, 4, 9):
        for sl in tb.slaves:
            sl.fixed_waits(waits)
        for idx in range(NUM):
            addr = 0x1000 * idx + 0x64
            task = cocotb.start_soon(tb.read(addr))
            got_ar = got_r = False
            while not task.done():
                await Timer(T_SAMPLE_NS, 'ns')
                if tb.port_busy():
                    assert got_ar, 'request on the slave ports before the master gave the address'
                if val(dut.up_rvalid, 0):
                    assert got_r, 'RVALID before any slave has responded'
                    assert val(dut.up_rdata) == tb.ref_read(idx, addr)
                got_ar |= bool(val(dut.up_arvalid, 0) and val(dut.up_arready, 0))
                got_r |= any(dn(dut, i, 'rvalid') and dn(dut, i, 'rready') for i in range(NUM))
                await FallingEdge(dut.i_clk)
            assert got_ar and got_r
    await tb.finish()


@cocotb.test()
async def test_bcast_018_back_to_back(dut):
    """AXION-COMMON-008: back-to-back and interleaved transactions need no idle time; none is lost, repeated or reordered"""
    tb = await setup(dut)
    for i in range(40):
        for idx in ((0, 1, 2), (2, 0, 1), (1, 2, 0))[i % 3]:
            await tb.write(0x1000 * idx + 4 * (i % 8), (idx << 28) | i)
            await tb.read(0x1000 * ((idx + 1) % 3) + 4 * (i % 8))
    for sl in tb.slaves:
        sl.random_waits(max_wait=3)
    for i in range(60):
        await tb.write(0x1000 * (i % 6) + 4 * (i % 5), 0xB2B00000 + i)
        if i % 3:
            await tb.read(0x1000 * (i % 5) + 4 * (i % 4))
    await tb.finish()


@cocotb.test(skip=NUM < 2)
async def test_bcast_019_partial_response(dut):
    """AXION-COMMON-009: with silent slaves an OKAY of another slave is still returned at once; errors alone give SLVERR after the timeout"""
    tb = await setup(dut)
    for kind in KINDS:
        for silent in range(NUM):
            for mon in tb.dn_mons:
                mon.relax_master = True
                mon.bridge_rules = False
            tb.slaves[silent].dead = {'b', 'r'}
            own = (silent + 1) % NUM
            # the others answer with an error: that is not enough to give up
            # early, the silent slave could still answer OKAY
            addr = 0x1000 * silent + 0xA4
            if kind == 'w':
                err, cycles = await timed(tb.m.write(addr, 0xA4A40000 + silent))
            else:
                (_, err), cycles = await timed(tb.m.read(addr))
            assert err and cycles == T_TIMEOUT, f'{kind}, slave {silent} silent: error {err} after {cycles} cycles'
            COV.hit('scenario.partial', f'{kind}/error_and_silent')
            await reset(dut)
            tb.resync()
            # one slave answers OKAY: at once
            addr = 0x1000 * own + 0xA0
            if kind == 'w':
                err, cycles = await timed(tb.m.write(addr, 0xA0A00000 + silent))
            else:
                (_, err), cycles = await timed(tb.m.read(addr))
            assert not err and cycles == LATENCY, f'{kind}, slave {silent} silent: error {err} after {cycles} cycles'
            COV.hit('scenario.partial', f'{kind}/okay_and_silent')
            tb.slaves[silent].dead = set()
            await reset(dut)
            tb.resync()
            await tb.write(0x1000 * silent + 0xA8, silent)
            assert (await tb.read(0x1000 * silent + 0xA8))[0] == silent
    for mon in tb.dn_mons:
        mon.violations.clear()
    await tb.finish()


@cocotb.test()
async def test_bcast_020_address_transparency(dut):
    """AXION-COMMON-010: all 32 address bits and the protection bits reach every slave unchanged, for reads and writes"""
    tb = await setup(dut)
    n = 0
    for bit in range(32):
        for addr in (1 << bit, M32 ^ (1 << bit)):
            n += 1
            await tb.write(addr, n, prot=n % 8)
            await tb.read(addr, prot=(n + 3) % 8)
    # the address is not word aligned by the bridge
    for offs in (1, 2, 3):
        await tb.write(0x0048 + offs, 0x48000000 + offs)
        assert (await tb.read(0x0048 + offs))[0] == 0x48000000 + offs
    await tb.finish()


@cocotb.test()
async def test_bcast_021_data_integrity(dut):
    """AXION-COMMON-011: write data, byte strobes and read data are transported unchanged"""
    tb = await setup(dut)
    n = 0
    for idx in range(NUM):
        base = 0x1000 * idx
        for strb in ALL_STRBS:
            n += 1
            await tb.write(base + 0x40, 0x01020304 * (n % 60 + 1), strb=strb)
            await tb.read(base + 0x40)
        for bit in range(32):
            await tb.write(base + 0x44, 1 << bit)
            assert (await tb.read(base + 0x44))[0] == 1 << bit
            await tb.write(base + 0x44, M32 ^ (1 << bit))
            assert (await tb.read(base + 0x44))[0] == M32 ^ (1 << bit)
    await tb.finish()


@cocotb.test()
async def test_bcast_022_reset_recovery(dut):
    """AXION-COMMON-012: reset at any point of a transaction returns the bridge to idle; it works normally afterwards"""
    tb = await setup(dut)
    for cycle in range(1, 14):
        for i, sl in enumerate(tb.slaves):
            sl.fixed_waits(3 + 3 * i)
        task = cocotb.start_soon(tb.m.write(0x0020, 0xDEAD) if cycle % 2 else tb.m.read(0x0020))
        for _ in range(cycle):
            await FallingEdge(dut.i_clk)
        dut.i_rst_n.value = 0
        task.cancel()
        tb.m.init()
        await FallingEdge(dut.i_clk)
        await FallingEdge(dut.i_clk)
        await Timer(T_SAMPLE_NS, 'ns')
        assert not tb.port_busy() and not up_resp(dut)
        dut.i_rst_n.value = 1
        await FallingEdge(dut.i_clk)
        tb.resync()
        for sl in tb.slaves:
            sl.fixed_waits(0)
        await tb.write(0x0024, cycle)
        assert (await tb.read(0x0024))[0] == cycle
    await tb.finish()


@cocotb.test()
async def test_bcast_030_request_seen_once(dut):
    """AXION-COMMON-013: every slave sees each request exactly once, however different the slaves are in accepting it"""
    tb = await setup(dut)
    patterns = [dict(aw=0, w=0, ar=0), dict(aw=6, w=0, ar=5), dict(aw=0, w=7, ar=9), dict(aw=11, w=13, ar=2),
                dict(aw=3, w=3, ar=14), dict(aw=1, w=9, ar=0)]
    count = 0
    for shift in range(len(patterns)):
        for b in (0, 4, 12):
            for i, sl in enumerate(tb.slaves):
                p = patterns[(shift + 2 * i) % len(patterns)]
                sl.delays_fn = delays(aw=p['aw'], w=p['w'], ar=p['ar'], b=b if i else 0, r=b if i else 0)
            for addr in (0x0030, 0x1034, 0x2038, 0x303C, 0x5030):
                await tb.write(addr, 0x30300000 + count)
                await tb.read(addr)
                count += 1
    await tb.drained()
    for idx, beats in enumerate(tb.beats):
        assert beats.beats == dict(awvalid=count, wvalid=count, arvalid=count), \
            f'slave {idx}: {beats.beats} handshakes for {count} writes and {count} reads'
    await tb.finish()


@cocotb.test(skip=NUM < 2)
async def test_bcast_031_drain(dut):
    """AXION-COMMON-014: after an early OKAY the next transaction starts only when every other slave has responded; late responses are discarded"""
    tb = await setup(dut)
    last = NUM - 1
    for late in (3, 10, TIMEOUT // 2, TIMEOUT - 3):
        for kind in KINDS:
            for i, sl in enumerate(tb.slaves):
                sl.delays_fn = delays(b=late if i == last else 0, r=late if i == last else 0)
            # answered by slave 0 at once; the last slave is late with its error
            if kind == 'w':
                err, cycles = await timed(tb.write(0x0070, 0x70000000 + late))
            else:
                (_, err), cycles = await timed(tb.read(0x0070))
            assert not err and cycles == LATENCY
            for sl in tb.slaves:
                sl.fixed_waits(0)
            t_w = cocotb.start_soon(timed(tb.m.write(0x1070, 0x10700000 + late)))
            t_r = cocotb.start_soon(timed(tb.m.read(0x0074)))
            took_late = False
            name = ('bvalid', 'bready') if kind == 'w' else ('rvalid', 'rready')
            while not (t_w.done() and t_r.done()):
                await Timer(T_SAMPLE_NS, 'ns')
                if not took_late:
                    assert not any(dn(dut, i, n) for i in range(NUM - 1)
                                   for n in ('awvalid', 'wvalid', 'arvalid', 'bready', 'rready')), \
                        'the next transaction started before the late response was taken'
                    assert not up_resp(dut), 'response without a transaction'
                    took_late = bool(dn(dut, last, name[0]) and dn(dut, last, name[1]))
                await FallingEdge(dut.i_clk)
            assert took_late
            COV.hit('scenario.drain', f'{kind}/late_response')
            err, w_cycles = t_w.result()
            (data, rerr), _ = t_r.result()
            assert not err and not rerr and data == tb.ref_read(0, 0x0074)
            assert w_cycles >= late - LATENCY, f'write finished after {w_cycles} cycles, before the drain ended'
            tb.model_write(0x1070, 0x10700000 + late)
            await tb.drained()
            for idx, log in enumerate([sl.take_log() for sl in tb.slaves]):
                assert sorted(e['kind'] + f'{e["addr"]:04X}' for e in log) == \
                    sorted([kind + '0070', 'w1070', 'r0074']), f'slave {idx}: {log}'
                tb.expected[idx] = []
            # exactly one response per request was seen upstream
            await tb.m.idle(4)
            assert not up_resp(dut)
    await tb.finish()


STUCK = {'aw': ('awvalid',), 'w': ('wvalid',), 'aw+w': ('awvalid', 'wvalid'), 'ar': ('arvalid',)}


@cocotb.test()
async def test_bcast_032_silent_slave_given_up(dut):
    """AXION-COMMON-015: slaves that are still silent one timeout period after the master was answered are given up: their requests are withdrawn, the ports are idle for a cycle, then the next transaction starts"""
    tb = await setup(dut)
    last = NUM - 1
    answered = LATENCY - 2 if NUM > 1 else TIMEOUT       # cycles until the master is answered
    for channel in ('aw', 'w', 'aw+w', 'ar'):
        write = channel != 'ar'
        for same_direction in (False, True):
            for mon in tb.dn_mons:
                mon.relax_master = True
                mon.bridge_rules = False
            tb.slaves[last].dead = set(channel.split('+'))
            task = cocotb.start_soon(tb.m.write(0x0040, 1) if write else tb.m.read(0x0040))
            # another transaction is queued behind it
            await FallingEdge(dut.i_clk)
            other = cocotb.start_soon(timed(tb.m.write(0x0044, 0x44) if write == same_direction
                                            else tb.m.read(0x0044)))
            trace = []
            for _ in range(answered + TIMEOUT + 6):
                await Timer(T_SAMPLE_NS, 'ns')
                trace.append(any(dn(dut, last, n) for n in STUCK[channel]))
                await FallingEdge(dut.i_clk)
            # the request stays on the port until the master is answered and
            # one timeout period longer; then the port is idle for a cycle
            first = trace.index(True)
            run = trace[first:].index(False)
            assert run == answered + TIMEOUT, f'{channel}: request was on the port for {run} cycles'
            if same_direction and channel in ('aw+w', 'ar'):
                # the slave accepted nothing, so it gets the queued request of
                # the same direction too: its channels were low for one cycle
                assert trace[first + run:first + run + 2] == [False, True], \
                    f'{channel}: no idle cycle before the next request: {trace[first + run:]}'
            else:
                assert not any(trace[first + run:]), f'{channel}: {trace[first + run:]}'
            result = await task
            err = result if write else result[1]
            assert err == (NUM == 1), f'{channel}: error {err}'
            COV.hit('scenario.drain', f'{"w" if write else "r"}/given_up')
            if NUM == 1:
                COV.hit('scenario.timeout', 'aw' if channel == 'aw+w' else channel)
            # start over with a healthy slave
            other.cancel()
            tb.m.init()
            tb.slaves[last].dead = set()
            await reset(dut)
            tb.resync()
            await tb.write(0x0040, 0x2040)
            assert (await tb.read(0x0040))[0] == 0x2040
    for mon in tb.dn_mons:
        mon.violations.clear()
    for beats in tb.beats:
        beats.violations.clear()
    await tb.finish()


@cocotb.test()
async def test_bcast_038_given_up_slave_owes_a_response(dut):
    """AXION-COMMON-024: a slave given up after it accepted (part of) a request gets no further request of that direction until its response has arrived; that response is discarded"""
    tb = await setup(dut)
    last = NUM - 1
    for channel in ('aw', 'w', 'b', 'r'):
        write = channel != 'r'
        kind = 'w' if write else 'r'
        names = ('awvalid', 'wvalid') if write else ('arvalid',)
        ready = 'bready' if write else 'rready'
        for mon in tb.dn_mons:
            mon.relax_master = True
            mon.bridge_rules = False
        tb.slaves[last].dead = {channel}
        result = await (tb.m.write(0x0040, 0xDEAD0000) if write else tb.m.read(0x0040))
        assert (result if write else result[1]) == (NUM == 1)
        await tb.m.idle(TIMEOUT + 6)
        # given up: nothing is requested any more, but the response is still awaited
        assert not any(dn(dut, last, n) for n in names) and dn(dut, last, ready) == 1, f'{channel}: port after giving up'
        if channel in ('b', 'r'):
            COV.hit('scenario.timeout', channel)

        async def op(addr, same=True):
            """One transaction; returns (error, cycles, the slave saw a request)."""
            task = cocotb.start_soon(timed(tb.m.write(addr, 0x38000000 + addr) if write == same else tb.m.read(addr)))
            seen = False
            while not task.done():
                await Timer(T_SAMPLE_NS, 'ns')
                seen |= any(dn(dut, last, n) for n in (('awvalid', 'wvalid') if write == same else ('arvalid',)))
                await FallingEdge(dut.i_clk)
            result, cycles = task.result()
            return (result if write == same else result[1]), cycles, seen

        # the slave is left out of requests of that direction ...
        for n in range(3):
            if NUM > 1:
                err, cycles, seen = await op(0x0048 + 4 * n)             # owned by slave 0
                assert not err and cycles == LATENCY and not seen, f'{channel}: {err}, {cycles} cycles, seen {seen}'
            err, cycles, seen = await op(0x1000 * last + 0x4C)           # owned by the slave itself
            assert err and cycles <= LATENCY and not seen, f'{channel}: {err}, {cycles} cycles, seen {seen}'
            assert not up_resp(dut)
        COV.hit('scenario.quarantine', f'{kind}/left_out')
        # ... but the other direction still reaches it
        if channel in ('b', 'r'):
            err, cycles, seen = await op(0x1000 * last + 0x50, same=False)
            assert not err and cycles == LATENCY and seen, f'{channel}: other direction {err}, {cycles} cycles'
            # the late response arrives: it is discarded, and the slave is back
            tb.slaves[last].dead = set()
            for _ in range(8):
                await Timer(T_SAMPLE_NS, 'ns')
                assert not up_resp(dut), 'the late response reached the master'
                await FallingEdge(dut.i_clk)
            assert dn(dut, last, ready) == 0, f'{channel}: {ready} still high after the late response'
            tb.resync()
            await tb.write(0x1000 * last + 0x54, 0x00C0FFEE)
            assert (await tb.read(0x1000 * last + 0x54))[0] == 0x00C0FFEE
            COV.hit('scenario.quarantine', f'{kind}/back_in_service')
        # reset puts every slave back in service
        tb.slaves[last].dead = set()
        await reset(dut)
        tb.resync()
        await tb.write(0x1000 * last + 0x58, 0x58)
        assert (await tb.read(0x1000 * last + 0x58))[0] == 0x58
    for mon in tb.dn_mons:
        mon.violations.clear()
    for beats in tb.beats:
        beats.violations.clear()
    await tb.finish()


@cocotb.test()
async def test_bcast_033_timeout_boundary(dut):
    """AXION-COMMON-016: the slaves have exactly 2**G_TIMEOUT_WIDTH clock cycles; an OKAY in the last of them is accepted, one cycle later the master has SLVERR"""
    tb = await setup(dut)
    for kind in KINDS:
        results = []
        for delay in range(TIMEOUT - 6, TIMEOUT + 4):
            for sl in tb.slaves:
                sl.delays_fn = delays(b=delay, r=delay)
            if kind == 'w':
                err, cycles = await timed(tb.m.write(0x5020, delay))
            else:
                (_, err), cycles = await timed(tb.m.read(0x5020))
            results.append((err, cycles))
            # let the late responses drain
            await tb.drained()
            tb.resync()
        errs = [e for e, _ in results]
        first = errs.index(True)
        assert 0 < first and errs == [False] * first + [True] * (len(errs) - first), f'{kind}: {results}'
        # every timeout takes the same time, and the last accepted response
        # is exactly as late as a timeout
        assert {c for e, c in results if e} == {T_TIMEOUT}, f'{kind}: {results}'
        assert results[first - 1][1] == T_TIMEOUT, f'{kind}: {results}'
        assert [c for e, c in results if not e] == list(range(T_TIMEOUT - first + 1, T_TIMEOUT + 1)), \
            f'{kind}: {results}'
        # the response that just fits takes TIMEOUT - 2 cycles of slave delay
        assert TIMEOUT - 6 + first - 1 == TIMEOUT - 2, f'{kind}: last accepted delay {TIMEOUT - 6 + first - 1}'
    await tb.finish()


async def saturate(tb, kind, addrs):
    """
    AXI4-Lite master at full speed: the next request is offered as soon as the
    previous one was accepted, BREADY/RREADY are always high. Returns the
    number of clock cycles until the last response.
    """
    s = tb.m.s

    async def channel(valid, ready, payloads):
        for payload in payloads:
            await tb.m._send(0, valid, ready, payload)

    t0 = now_ns()
    if kind == 'w':
        tasks = [cocotb.start_soon(channel(s.awvalid, s.awready, [[(s.awaddr, a), (s.awprot, 0)] for a in addrs])),
                 cocotb.start_soon(channel(s.wvalid, s.wready, [[(s.wdata, a ^ M32), (s.wstrb, 0xF)] for a in addrs]))]
        valid, ready, resp = s.bvalid, s.bready, s.bresp
    else:
        tasks = [cocotb.start_soon(channel(s.arvalid, s.arready, [[(s.araddr, a), (s.arprot, 0)] for a in addrs]))]
        valid, ready, resp = s.rvalid, s.rready, s.rresp
    ready.value = 1
    done = 0
    for _ in range(50 * len(addrs)):
        if done == len(addrs):
            break
        await Timer(T_SAMPLE_NS, 'ns')
        if val(valid, 0):
            assert val(resp) == AXI_OKAY
            if kind == 'r':
                assert val(s.rdata) == tb.ref_read(owners(addrs[done], False)[0], addrs[done])
            done += 1
        await FallingEdge(tb.dut.i_clk)
    assert done == len(addrs), f'only {done} of {len(addrs)} responses arrived'
    cycles = cycles_since(t0)
    ready.value = 0
    for task in tasks:
        await task
    for a in addrs:
        if kind == 'w':
            tb.model_write(a, a ^ M32)
            tb.expect('w', a, a ^ M32, 0xF)
        else:
            tb.expect('r', a)
    return cycles


@cocotb.test()
async def test_bcast_034_latency(dut):
    """AXION-COMMON-017/008: one register stage per direction - 4 clock cycles per transaction with slaves that answer at once, one transaction every 3 cycles back-to-back, no idle cycle needed"""
    tb = await setup(dut)
    for i in range(9):
        addr = 0x1000 * (i % NUM) + 0x80
        await tb.m.idle(i % 3)
        _, w = await timed(tb.write(addr, i))
        _, r = await timed(tb.read(addr))
        _, ew = await timed(tb.write(0x3080, i))
        _, er = await timed(tb.read(0x3080))
        assert (w, r, ew, er) == (LATENCY,) * 4, f'write {w} / read {r} / failed write {ew} / failed read {er} cycles'
    n = 32
    for kind in KINDS:
        await tb.m.idle(2)
        cycles = await saturate(tb, kind, [0x1000 * (i % NUM) + 0x200 + 4 * (i % 8) for i in range(n)])
        assert 3 * n <= cycles <= 3 * n + 2, f'{kind}: {cycles} cycles for {n} back-to-back transactions'
    await tb.finish()


@cocotb.test()
async def test_bcast_035_simultaneous_read_and_write(dut):
    """AXION-COMMON-019: a read and a write presented together are both executed, one after the other"""
    tb = await setup(dut, waits='random')
    for i in range(30):
        wr, rd = 0x1000 * (i % NUM) + 0x70, 0x1000 * ((i + 1 + i // 3) % NUM) + 0x74
        await tb.drained()
        tb.resync()
        t_w = cocotb.start_soon(tb.m.write(wr, 0x70000000 + i, b_delay=i % 3))
        t_r = cocotb.start_soon(tb.m.read(rd, r_delay=i % 2))
        assert not await t_w
        data, err = await t_r
        assert not err and data == tb.ref_read(owners(rd, False)[0], rd)
        await tb.drained()
        for idx, sl in enumerate(tb.slaves):
            assert sorted((e['kind'], e['addr']) for e in sl.take_log()) == sorted([('w', wr), ('r', rd)]), \
                f'slave {idx} did not see exactly one write and one read'
        tb.model_write(wr, 0x70000000 + i)
    await tb.finish()


@cocotb.test()
async def test_bcast_036_timeout_restarts(dut):
    """AXION-COMMON-020: the timeout counts from the start of each transaction, and the drain has a period of its own"""
    tb = await setup(dut)
    # every transaction uses most of the timeout; a counter that kept running
    # across transactions would expire
    for sl in tb.slaves:
        sl.delays_fn = delays(aw=TIMEOUT // 2, w=3, b=TIMEOUT // 4, ar=TIMEOUT // 2, r=TIMEOUT // 4)
    tb.slaves[0].delays_fn = delays(b=TIMEOUT - 8, r=TIMEOUT - 8)
    for i in range(4):
        await tb.write(0x0050, i)
        await tb.read(0x3050)
        await tb.read(0x0050)
        await tb.write(0x3050, i)
    if NUM > 1:
        # answered early by slave 0; the last slave then takes almost a whole
        # period more, which the drain gives it
        tb.slaves[0].delays_fn = delays(b=TIMEOUT // 2, r=TIMEOUT // 2)
        for sl in tb.slaves[1:]:
            sl.delays_fn = delays(b=TIMEOUT // 2 + TIMEOUT - 6, r=TIMEOUT // 2 + TIMEOUT - 6)
        await tb.drained()
        before = [mon.transfers for mon in tb.dn_mons]
        for i in range(3):
            await tb.write(0x0054, i)
            await tb.read(0x0054)
        await tb.drained()
        # every slave delivered every response: none was given up early
        assert [mon.transfers - b for mon, b in zip(tb.dn_mons, before)] == [6] * NUM, \
            'a late response was not taken during the drain'
        assert not any(dn(dut, i, n) for i in range(NUM) for n in ('bready', 'rready'))
    await tb.finish()


@cocotb.test()
async def test_bcast_037_slave_wait_states(dut):
    """AXION-COMMON-021: slave delays shorter than the timeout are tolerated on every channel, for OKAY and error responses"""
    tb = await setup(dut)
    for waits in (0, 1, 2, 3, 5, 9, 14):
        for resp in (AXI_SLVERR, AXI_DECERR):
            for sl in tb.slaves:
                sl.fixed_waits(waits)
                sl.err_resp = resp
            for idx in range(NUM):
                base = 0x1000 * idx
                assert not await tb.write(base + 0xA8, waits)
                assert (await tb.read(base + 0xA8))[0] == waits
            assert await tb.write(0x30A8, waits)
            assert (await tb.read(0x30A8))[1]
    # address before data, data before address
    for aw, w in ((0, 4), (4, 0), (1, 2), (2, 1), (0, 0)):
        for sl in tb.slaves:
            sl.delays_fn = delays(aw=aw, w=w)
        for idx in range(NUM):
            await tb.write(0x1000 * idx + 0xAC, aw * 16 + w)
    await tb.finish()


OUTPUTS = ['up_awready', 'up_wready', 'up_bvalid', 'up_bresp', 'up_arready', 'up_rvalid', 'up_rdata', 'up_rresp'] + \
    [f'dn{i}_{n}' for i in range(NUM) for n in ('awaddr', 'awvalid', 'awprot', 'wdata', 'wstrb', 'wvalid', 'bready',
                                                'araddr', 'arvalid', 'arprot', 'rready')]
INPUTS = ['up_awaddr', 'up_awvalid', 'up_awprot', 'up_wdata', 'up_wstrb', 'up_wvalid', 'up_bready', 'up_araddr',
          'up_arvalid', 'up_arprot', 'up_rready'] + \
    [f'dn{i}_{n}' for i in range(NUM) for n in ('awready', 'wready', 'bresp', 'bvalid', 'arready', 'rdata', 'rresp',
                                                'rvalid')]


@cocotb.test()
async def test_bcast_039_outputs_are_registered(dut):
    """AXION-COMMON-017: no output of the bridge depends combinationally on an input"""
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
        addr = 0x1000 * rng.randrange(6) + 4 * rng.randrange(8)
        if n % 2:
            await tb.write(addr, rng.getrandbits(32), b_delay=rng.choice([0, 2]))
        else:
            await tb.read(addr, r_delay=rng.choice([0, 2]))
    task.cancel()
    await tb.finish()


@cocotb.test()
async def test_bcast_040_read_write_alternate(dut):
    """AXION-COMMON-019: when reads and writes wait together they are executed alternately; neither direction can starve the other"""
    tb = await setup(dut)
    for waits in (0, 2):
        for sl in tb.slaves:
            sl.fixed_waits(waits)
        await tb.drained()
        tb.resync()
        n = 16
        t_w = cocotb.start_soon(saturate(tb, 'w', [0x0300 + 4 * (i % 8) for i in range(n)]))
        t_r = cocotb.start_soon(saturate(tb, 'r', [0x0340 + 4 * (i % 8) for i in range(n)]))
        await t_w
        await t_r
        await tb.drained()
        for idx, sl in enumerate(tb.slaves):
            kinds = ''.join(e['kind'] for e in sl.log)
            assert len(kinds) == 2 * n and 'ww' not in kinds and 'rr' not in kinds, f'slave {idx} saw {kinds}'
        # the two saturated streams were logged per direction; the slaves saw them interleaved
        tb.resync()
    await tb.finish()


@cocotb.test()
async def test_bcast_900_random_stress(dut):
    """AXION-COMMON-022: under randomised traffic every slave sees every request once and unmodified, and every memory equals its reference model"""
    tb = await setup(dut)
    for n, sl in enumerate(tb.slaves):
        sl.random_waits(max_wait=1 + 2 * n, p_zero=0.5)
    rng = tb.rng
    for n in range(1500):
        region = rng.choice([0, 0, 1, 1, 2, 2, 3, 4, 5, 9])
        addr = 0x1000 * region + rng.choice([4 * rng.randrange(16), 0xC0, 0xD0, 0xE0 + rng.randrange(4)])
        if rng.random() < 0.03:
            addr |= rng.getrandbits(16) << 16
        if rng.random() < 0.55:
            await tb.write(addr, rng.getrandbits(32), rng.choice(ALL_STRBS), rng.randrange(8),
                           aw_delay=rng.choice([0, 0, 1, 2]), w_delay=rng.choice([0, 0, 1, 3]),
                           b_delay=rng.choice([0, 0, 2]))
        else:
            await tb.read(addr, rng.randrange(8), ar_delay=rng.choice([0, 0, 1]),
                          r_delay=rng.choice([0, 0, 1, 3]))
        await tb.m.idle(rng.choice([0, 0, 0, 2]))
        if n % 300 == 299:
            for sl in tb.slaves:
                sl.err_resp = AXI_DECERR if sl.err_resp == AXI_SLVERR else AXI_SLVERR
    await tb.finish()


@cocotb.test()
async def test_bcast_999_functional_coverage(dut):
    """AXION-COMMON-023: every functional coverage bin of this suite was hit"""
    start_clock(dut)
    await FallingEdge(dut.i_clk)
    COV.save()
    hit, total = COV.summary()
    dut._log.info(f'functional coverage {hit}/{total} bins')
    missing = COV.missing()
    for m in missing:
        dut._log.warning(f'coverage bin never hit: {m}')
    assert not missing, f'{len(missing)} coverage bins never hit'
