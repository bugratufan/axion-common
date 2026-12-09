"""
tb_axion_bus_chain_cocotb.py

End-to-end test of all six bus bridges connected in series:

    AXI4-Lite master BFM
      -> axion_axi_lite_to_apb -> axion_apb_to_ahb_lite -> axion_ahb_lite_to_axi_lite
      -> axion_axi_lite_to_ahb_lite -> axion_ahb_lite_to_apb -> axion_apb_to_axi_lite
      -> AXI4-Lite slave model

What goes in upstream has to come out downstream:
  - address (word aligned), write data, read data and error responses unchanged,
  - byte lanes unchanged; because the chain contains AHB-Lite segments a write
    whose lanes are not one aligned byte/halfword/word arrives as several
    AXI4-Lite writes that together cover exactly the same lanes,
  - protection bits [0] and [2] unchanged (bit [1] has no AHB-Lite equivalent).
"""

import os
import random

import cocotb
from cocotb.triggers import FallingEdge, Timer

from axion_bus_tb import (
    cycles_since,
    ALL_STRBS, AXI_DECERR, AXI_OKAY, AXI_SLVERR, COV, M32, AxiMaster, AxiMonitor, AxiSlave, T_SAMPLE_NS,
    ahb_chunks, default_err, mem_default, merge, reset, start_clock, strb_mask, val,
)

SEED = int(os.environ.get('AXION_SEED', '1'))

COV.declare('scenario.up_strb', [f'{s:04b}' for s in ALL_STRBS])
COV.declare('scenario.result', ['w/ok', 'w/err', 'r/ok', 'r/err'])
# no lane pattern needs more than two aligned transfers
COV.declare('scenario.chunks', ['0', '1', '2'])
COV.declare('scenario.reset_during', ['write', 'read'])
COV.declare('scenario.split_write_error', ['first_part', 'second_part'])
COV.declare('dn.slave.axi_wstrb', [f'{s:04b}' for s in (1, 2, 4, 8, 3, 12, 15)])


class ChainTB:
    def __init__(self, dut):
        self.dut = dut
        start_clock(dut)
        self.m = AxiMaster(dut, 'up')
        self.sl = AxiSlave(dut, 'dn')
        self.up_mon = AxiMonitor(dut, 'up', 'dut_slave')
        self.dn_mon = AxiMonitor(dut, 'dn', 'dut_master')
        self.ref = {}
        self.rng = random.Random(f'chain-{SEED}')

    def ref_read(self, addr):
        return self.ref.get(addr & ~3 & M32, mem_default(addr))

    def expect_write(self, addr, data, strb, prot):
        aligned = addr & ~3 & M32
        exp, err = [], False
        for _, offs, lanes in ahb_chunks(strb):
            e = default_err(aligned, True)
            exp.append(dict(kind='w', addr=aligned, strb=lanes, data=data, prot=prot & 0b101, err=e))
            if e:
                err = True
                break
            self.ref[aligned] = merge(self.ref_read(aligned), data, lanes)
        COV.hit('scenario.chunks', len(exp))
        return exp, err

    def check_log(self, exp):
        log = self.sl.take_log()
        assert len(log) == len(exp), f'downstream saw {len(log)} transfers, expected {len(exp)}: {log}'
        for got, e in zip(log, exp):
            what = f'{e["kind"]} 0x{e["addr"]:08X}'
            assert (got['kind'], got['addr'], got['err']) == (e['kind'], e['addr'], e['err']), f'{what}: {got}'
            assert got['prot'] == e['prot'], f'{what}: prot {got["prot"]:03b}, expected {e["prot"]:03b}'
            if e['kind'] == 'w':
                assert got['strb'] == e['strb'], f'{what}: strb {got["strb"]:04b}, expected {e["strb"]:04b}'
                mask = strb_mask(e['strb'])
                assert got['data'] & mask == e['data'] & mask, f'{what}: data 0x{got["data"]:08X}'

    async def write(self, addr, data, strb=0xF, prot=0, **kw):
        exp, exp_err = self.expect_write(addr, data, strb, prot)
        err = await self.m.write(addr, data, strb, prot, **kw)
        assert err == exp_err, f'write 0x{addr:08X} strb {strb:04b}: error {err}, expected {exp_err}'
        # every bridge reports an error as SLVERR, whatever the far-end slave answered
        exp_resp = AXI_SLVERR if exp_err else AXI_OKAY
        assert self.m.last_bresp == exp_resp, \
            f'write 0x{addr:08X} strb {strb:04b}: BRESP {self.m.last_bresp}, expected {exp_resp}'
        self.check_log(exp)
        COV.hit('scenario.up_strb', f'{strb:04b}')
        COV.hit('scenario.result', f'w/{"err" if err else "ok"}')
        return err

    async def read(self, addr, prot=0, **kw):
        aligned = addr & ~3 & M32
        exp_err = default_err(aligned, False)
        exp_data = 0 if exp_err else self.ref_read(aligned)
        data, err = await self.m.read(addr, prot, **kw)
        assert err == exp_err, f'read 0x{addr:08X}: error {err}, expected {exp_err}'
        exp_resp = AXI_SLVERR if exp_err else AXI_OKAY
        assert self.m.last_rresp == exp_resp, \
            f'read 0x{addr:08X}: RRESP {self.m.last_rresp}, expected {exp_resp}'
        assert data == exp_data, f'read 0x{addr:08X}: 0x{data:08X}, expected 0x{exp_data:08X}'
        self.check_log([dict(kind='r', addr=aligned, prot=prot & 0b101, err=exp_err)])
        COV.hit('scenario.result', f'r/{"err" if err else "ok"}')
        return data, err

    def finish(self):
        violations = self.up_mon.violations + self.dn_mon.violations + self.sl.violations
        assert not violations, f'{len(violations)} protocol violation(s):\n  ' + '\n  '.join(violations[:20])
        assert self.sl.log == []
        assert self.sl.mem == self.ref, 'slave memory differs from the reference model'
        COV.save()


async def setup(dut, waits=None):
    tb = ChainTB(dut)
    if waits == 'random':
        tb.sl.random_waits()
    elif waits is not None:
        tb.sl.fixed_waits(waits)
    await reset(dut)
    return tb


@cocotb.test()
async def test_chain_001_reset_idle(dut):
    """CHAIN-001: after reset nothing is requested downstream"""
    tb = await setup(dut)
    for _ in range(40):
        await Timer(T_SAMPLE_NS, 'ns')
        assert not (val(dut.dn_awvalid) or val(dut.dn_wvalid) or val(dut.dn_arvalid))
        assert not (val(dut.up_bvalid) or val(dut.up_rvalid))
        await FallingEdge(dut.i_clk)
    tb.finish()


@cocotb.test()
async def test_chain_002_write_read(dut):
    """CHAIN-002: data written through six bridges reads back unchanged"""
    tb = await setup(dut)
    patterns = [0x00000000, 0xFFFFFFFF, 0xAAAAAAAA, 0x55555555, 0x12345678, 0x87654321]
    patterns += [1 << b for b in range(32)]
    for i, pat in enumerate(patterns):
        addr = 0x100 + 4 * (i % 16)
        await tb.write(addr, pat)
        assert (await tb.read(addr))[0] == pat
    tb.finish()


@cocotb.test()
async def test_chain_003_address_bits(dut):
    """CHAIN-003: every address bit survives the chain; the low two bits are dropped"""
    tb = await setup(dut)
    tb.sl.err_fn = lambda a, w: False
    saved = globals()['default_err']
    globals()['default_err'] = lambda a, w: False
    try:
        for bit in range(2, 32):
            await tb.write(1 << bit, 0xAD000000 | bit)
            await tb.write(~(1 << bit) & 0xFFFFFFFC, 0xDA000000 | bit)
        for bit in range(2, 32):
            assert (await tb.read(1 << bit))[0] == 0xAD000000 | bit
        for offs in range(4):
            await tb.write(0x200 + offs, 0x200 + offs)
            assert (await tb.read(0x203 - offs))[0] == 0x200 + offs
    finally:
        globals()['default_err'] = saved
    tb.finish()


@cocotb.test()
async def test_chain_004_byte_lanes(dut):
    """CHAIN-004: every WSTRB pattern writes exactly the selected bytes at the far end"""
    tb = await setup(dut, waits='random')
    for strb in ALL_STRBS:
        addr = 0x300 + 4 * strb
        await tb.write(addr, 0xFFFFFFFF)
        await tb.write(addr, 0x00000000)
        await tb.write(addr, 0xA1B2C3D4, strb=strb)
        assert (await tb.read(addr))[0] == 0xA1B2C3D4 & strb_mask(strb)
    tb.finish()


@cocotb.test()
async def test_chain_005_protection(dut):
    """CHAIN-005: privileged and instruction protection bits survive the chain"""
    tb = await setup(dut)
    for prot in range(8):
        await tb.write(0x400, prot, prot=prot)
        await tb.read(0x400, prot=prot)
    tb.finish()


@cocotb.test()
async def test_chain_006_errors(dut):
    """CHAIN-006: slave errors travel back through every bridge; SLVERR and DECERR alike"""
    tb = await setup(dut, waits='random')

    async def write_fails(addr, data):
        assert await tb.write(addr, data)
        # the far-end response code does not travel: the head always answers SLVERR
        assert tb.m.last_bresp == AXI_SLVERR, f'BRESP {tb.m.last_bresp} at the head of the chain'

    async def read_fails(addr):
        assert (await tb.read(addr)) == (0, True)
        assert tb.m.last_rresp == AXI_SLVERR, f'RRESP {tb.m.last_rresp} at the head of the chain'

    for resp in (AXI_SLVERR, AXI_DECERR):
        tb.sl.err_resp = resp
        for i in range(6):
            await write_fails(0xE000 + 4 * i, i)
            await read_fails(0xE000 + 4 * i)
            await write_fails(0xD000 + 4 * i, i)
            assert not (await tb.read(0xD000 + 4 * i))[1]
            assert tb.m.last_rresp == AXI_OKAY
            await read_fails(0xC000 + 4 * i)
            assert not await tb.write(0xA000 + 4 * i, i)
            assert tb.m.last_bresp == AXI_OKAY
    # errors after a long wait
    tb.sl.fixed_waits(11)
    await write_fails(0xE100, 1)
    await read_fails(0xE100)
    tb.finish()


@cocotb.test()
async def test_chain_007_error_in_split_write(dut):
    """CHAIN-007: an error in one part of a split write aborts the rest"""
    tb = await setup(dut)
    # every lane pattern that the AHB-Lite segments carry as two transfers
    split = [s for s in ALL_STRBS if len(ahb_chunks(s)) == 2]
    assert 0b0111 in split                                      # halfword + byte 2
    n = 0
    for waits in (0, 3):
        tb.sl.fixed_waits(waits)
        for fail_part in (1, 2):
            for strb in split:
                addr = 0x500 + 4 * n
                data = 0x11223344 ^ (n * 0x01010101)
                n += 1
                (_, _, first), (_, _, second) = ahb_chunks(strb)
                count = {'n': 0}

                def fail_nth(a, write, addr=addr, fail_part=fail_part, count=count):
                    if write and a == addr:
                        count['n'] += 1
                        return count['n'] == fail_part
                    return False
                tb.sl.err_fn = fail_nth
                err = await tb.m.write(addr, data, strb=strb)
                what = f'strb {strb:04b}, part {fail_part} fails'
                assert err, f'{what}: the master got no error'
                assert tb.m.last_bresp == AXI_SLVERR, f'{what}: BRESP {tb.m.last_bresp}'
                # longer than the latency of the chain: a part that was not
                # aborted would reach the slave in this time
                await tb.m.idle(24 + 4 * waits)
                log = tb.sl.take_log()
                assert all(e['kind'] == 'w' and e['addr'] == addr for e in log), f'{what}: {log}'
                got = [(e['strb'], e['err']) for e in log]
                if fail_part == 1:
                    # nothing is left of the write: the second part never arrives
                    assert got == [(first, True)], f'{what}: {log}'
                    assert addr not in tb.sl.mem, f'{what}: memory changed'
                else:
                    assert got == [(first, False), (second, True)], f'{what}: {log}'
                    tb.ref[addr] = merge(mem_default(addr), data, first)
                COV.hit('scenario.split_write_error', 'first_part' if fail_part == 1 else 'second_part')
                tb.sl.err_fn = default_err
                assert (await tb.read(addr))[0] == tb.ref_read(addr), f'{what}: memory content'
    tb.finish()


@cocotb.test()
async def test_chain_008_wait_states(dut):
    """CHAIN-008: slave wait states of any length"""
    tb = await setup(dut)
    for waits in (0, 1, 2, 3, 5, 8, 13, 40):
        tb.sl.fixed_waits(waits)
        await tb.write(0x600, waits)
        assert (await tb.read(0x600))[0] == waits
    tb.finish()


@cocotb.test()
async def test_chain_009_master_channel_timing(dut):
    """CHAIN-009: AW/W order and response back-pressure at the head of the chain"""
    tb = await setup(dut, waits='random')
    n = 0
    for aw in (0, 2, 5):
        for w in (0, 3):
            for b in (0, 2):
                for r in (0, 4):
                    n += 1
                    await tb.write(0x700 + 4 * (n % 8), n, aw_delay=aw, w_delay=w, b_delay=b)
                    await tb.read(0x700 + 4 * (n % 8), ar_delay=w, r_delay=r)
    tb.finish()


@cocotb.test()
async def test_chain_010_simultaneous_read_write(dut):
    """CHAIN-010: concurrent reads and writes at the head are serialised without loss"""
    tb = await setup(dut, waits='random')
    count = 25
    results = {}

    async def writer():
        for i in range(count):
            results[('w', i)] = await tb.m.write(0x800 + 4 * i, 0x80000000 + i)

    async def reader():
        for i in range(count):
            results[('r', i)] = await tb.m.read(0x900 + 4 * i)

    tw, tr = cocotb.start_soon(writer()), cocotb.start_soon(reader())
    await tw
    await tr
    log = tb.sl.take_log()
    assert sum(e['kind'] == 'w' for e in log) == count and sum(e['kind'] == 'r' for e in log) == count
    for i in range(count):
        assert results[('w', i)] is False
        assert results[('r', i)] == (mem_default(0x900 + 4 * i), False)
        tb.ref[0x800 + 4 * i] = 0x80000000 + i
    tb.finish()


@cocotb.test()
async def test_chain_011_reset_during_transfer(dut):
    """CHAIN-011: reset while a transfer is anywhere in the chain; the chain recovers"""
    tb = await setup(dut)
    idle_low = ('dn_awvalid', 'dn_wvalid', 'dn_arvalid', 'up_bvalid', 'up_rvalid')
    for kind in ('write', 'read'):
        for cycle in range(1, 40, 3):
            tb.sl.fixed_waits(5)
            if kind == 'write':
                task = cocotb.start_soon(tb.m.write(0xA00, 0xDEAD0000 + cycle))
            else:
                task = cocotb.start_soon(tb.m.read(0xA00))
            for _ in range(cycle):
                await FallingEdge(dut.i_clk)
            dut.i_rst_n.value = 0
            task.cancel()
            tb.m.init()
            await FallingEdge(dut.i_clk)
            await FallingEdge(dut.i_clk)
            dut.i_rst_n.value = 1
            COV.hit('scenario.reset_during', kind)
            # whatever reached the slave did so before the reset
            tb.sl.take_log()
            tb.ref = dict(tb.sl.mem)
            # every bridge is idle: nothing of the interrupted transfer comes
            # out at either end (the window is longer than the chain latency)
            for n in range(24):
                await Timer(T_SAMPLE_NS, 'ns')
                for name in idle_low:
                    assert val(getattr(dut, name)) == 0, \
                        f'{kind} interrupted after {cycle} cycles: {name} = ' \
                        f'{val(getattr(dut, name))}, {n} cycles after reset'
                await FallingEdge(dut.i_clk)
            assert tb.sl.log == [], f'{kind} interrupted after {cycle} cycles: {tb.sl.log}'
            assert tb.sl.mem == tb.ref
            tb.sl.fixed_waits(0)
            await tb.write(0xA04, cycle)
            assert (await tb.read(0xA04))[0] == cycle
            assert (await tb.read(0xA00))[0] == tb.ref_read(0xA00)
    tb.finish()


@cocotb.test()
async def test_chain_012_latency(dut):
    """CHAIN-012: through all six bridges a write takes 16 clock cycles and a read 14, with a zero wait-state slave"""
    tb = await setup(dut)
    seen = {'w': set(), 'r': set()}
    for i in range(6):
        await tb.m.idle(3)
        t0 = cocotb.utils.get_sim_time('ns')
        await tb.write(0xB00 + 4 * i, i)
        seen['w'].add(cycles_since(t0))
        await tb.m.idle(3)
        t0 = cocotb.utils.get_sim_time('ns')
        await tb.read(0xB00 + 4 * i)
        seen['r'].add(cycles_since(t0))
    dut._log.info(f'chain of six bridges: write {sorted(seen["w"])} cycles, read {sorted(seen["r"])} cycles')
    # the sum of the six bridges: every one adds its two register stages and
    # the minimum of its two protocols
    assert seen == {'w': {16}, 'r': {14}}, seen
    tb.finish()


@cocotb.test()
async def test_chain_900_random_stress(dut):
    """CHAIN-013: 1200 random operations with random timing on both ends"""
    tb = await setup(dut)
    tb.sl.random_waits(max_wait=5, p_zero=0.4)
    rng = tb.rng
    addrs = [0xC00 + 4 * i for i in range(10)] + [0x40000000, 0xFFFF0FFC]
    for _ in range(1200):
        addr = rng.choice(addrs) | rng.randrange(4)
        if rng.random() < 0.12:
            addr = (addr & 0xFFFF0FFF) | (rng.choice([0xC, 0xD, 0xE]) << 12)
        if rng.random() < 0.55:
            await tb.write(addr, rng.getrandbits(32), rng.choice(ALL_STRBS), rng.randrange(8),
                           aw_delay=rng.choice([0, 0, 1, 3]), w_delay=rng.choice([0, 0, 2]),
                           b_delay=rng.choice([0, 0, 1]))
        else:
            await tb.read(addr, rng.randrange(8), ar_delay=rng.choice([0, 0, 2]),
                          r_delay=rng.choice([0, 0, 1, 3]))
        await tb.m.idle(rng.choice([0, 0, 0, 2]))
    for a in addrs:
        await tb.read(a)
    tb.finish()


@cocotb.test()
async def test_chain_999_functional_coverage(dut):
    """CHAIN-014: every functional coverage bin of this suite was hit"""
    start_clock(dut)
    await FallingEdge(dut.i_clk)
    COV.save()
    hit, total = COV.summary()
    dut._log.info(f'functional coverage {hit}/{total} bins')
    missing = COV.missing()
    for m in missing:
        dut._log.warning(f'coverage bin never hit: {m}')
    assert not missing, f'{len(missing)} coverage bins never hit'
