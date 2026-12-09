"""
axion_bus_tb.py

Shared cocotb verification components for the axion-common bus modules
(AXI4-Lite, APB, AHB-Lite, Avalon-MM, Wishbone B4, OBI 1.x): master BFMs, reactive slave models, passive
protocol monitors and a functional coverage collector.

Timing convention
-----------------
Every testbench component works in the second half of the clock cycle so
that it can react "combinationally" to the DUT without races:

    rising edge      DUT registers update
    falling edge     master BFMs (and state-driven slave outputs) drive
    falling + 1 ns   slave models sample the DUT and drive their response
    falling + 2 ns   master BFMs and monitors sample; these are the values
                     the DUT will see at the next rising edge

BFM coroutines are entered and left exactly at a falling edge, so calling
them back to back produces back-to-back bus traffic.
"""

import json
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.utils import get_sim_time

CLK_PERIOD_NS = 10
T_RESPOND_NS = 1
T_SAMPLE_NS = 2
MAX_WAIT_CYCLES = 2000

AXI_OKAY, AXI_EXOKAY, AXI_SLVERR, AXI_DECERR = 0, 1, 2, 3
HTRANS_IDLE, HTRANS_BUSY, HTRANS_NONSEQ, HTRANS_SEQ = 0, 1, 2, 3
HSIZE_BYTE, HSIZE_HALF, HSIZE_WORD = 0, 1, 2

M32 = 0xFFFFFFFF
ALL_STRBS = list(range(16))
# byte-lane patterns a single AHB-Lite transfer can express: strb -> (hsize, offset)
AHB_STRBS = {0b0001: (0, 0), 0b0010: (0, 1), 0b0100: (0, 2), 0b1000: (0, 3),
             0b0011: (1, 0), 0b1100: (1, 2), 0b1111: (2, 0)}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def val(sig, default=None):
    """Integer value of a signal, or `default` when it holds X/U/Z."""
    try:
        return int(sig.value)
    except (ValueError, TypeError):
        return default


def now_ns():
    return get_sim_time('ns')


def cycles_since(t0_ns):
    """
    Whole clock cycles since simulation time `t0_ns`. Both ends are taken on
    the same clock phase, so the difference is a multiple of the period;
    rounding removes the floating-point error of the time stamps.
    """
    return round((get_sim_time('ns') - t0_ns) / CLK_PERIOD_NS)


def mem_default(addr):
    """Deterministic content of a word that was never written."""
    word = (addr & M32) >> 2
    return ((word * 0x9E3779B1) ^ 0x5A5AA5A5) & M32


def strb_mask(strb):
    mask = 0
    for lane in range(4):
        if strb & (1 << lane):
            mask |= 0xFF << (8 * lane)
    return mask


def merge(old, new, strb):
    mask = strb_mask(strb)
    return (old & ~mask & M32) | (new & mask)


def ahb_strb(size, offs):
    """Byte lanes of an AHB transfer (independent of the RTL implementation)."""
    if size == HSIZE_BYTE:
        return 1 << offs
    if size == HSIZE_HALF:
        return 0b1100 if offs & 2 else 0b0011
    return 0b1111


def ahb_chunks(strb):
    """
    Reference decomposition of a byte-lane pattern into aligned AHB transfers,
    lowest lane first: list of (hsize, offset, lanes).
    """
    if strb == 0b1111:
        return [(HSIZE_WORD, 0, 0b1111)]
    chunks = []
    for base in (0, 2):
        pair = (strb >> base) & 0b11
        if pair == 0b11:
            chunks.append((HSIZE_HALF, base, 0b11 << base))
        else:
            for lane in (base, base + 1):
                if strb & (1 << lane):
                    chunks.append((HSIZE_BYTE, lane, 1 << lane))
    return chunks


def prot_to_hprot(prot):
    return ((prot & 1) << 1) | (0 if prot & 4 else 1)


def hprot_to_prot(hprot):
    return ((hprot >> 1) & 1) | (0 if hprot & 1 else 4)


def wait_bin(n):
    if n <= 1:
        return str(n)
    if n <= 3:
        return '2-3'
    if n <= 7:
        return '4-7'
    return '8+'


WAIT_BINS = ['0', '1', '2-3', '4-7', '8+']


def default_err(addr, write):
    """
    Default error map of the slave models (bits [15:12] of the address):
        0xE... error on reads and writes
        0xD... error on writes only
        0xC... error on reads only
    """
    region = (addr >> 12) & 0xF
    return region == 0xE or (region == 0xD and write) or (region == 0xC and not write)


# ---------------------------------------------------------------------------
# Functional coverage
# ---------------------------------------------------------------------------
class Coverage:
    """Bins are declared up front (so misses are visible) and counted on hit."""

    def __init__(self):
        self.groups = {}
        self.path = os.environ.get('AXION_FCOV_FILE')

    def declare(self, group, bins):
        g = self.groups.setdefault(group, {})
        for b in bins:
            g.setdefault(str(b), 0)

    def hit(self, group, b):
        g = self.groups.setdefault(group, {})
        g[str(b)] = g.get(str(b), 0) + 1

    def summary(self):
        total = sum(len(g) for g in self.groups.values())
        hit = sum(1 for g in self.groups.values() for c in g.values() if c)
        return hit, total

    def missing(self):
        return [f'{name}:{b}' for name, g in sorted(self.groups.items())
                for b, c in g.items() if not c]

    def save(self):
        if self.path:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, 'w') as f:
                json.dump({'groups': self.groups}, f, indent=1, sort_keys=True)


COV = Coverage()


# ---------------------------------------------------------------------------
# Signal bundles
# ---------------------------------------------------------------------------
class Bundle:
    """Access to the flat wrapper ports `<prefix>_<name>` as attributes."""

    def __init__(self, dut, prefix):
        self._dut = dut
        self._prefix = prefix

    def __getattr__(self, name):
        sig = getattr(self._dut, f'{self._prefix}_{name}')
        self.__dict__[name] = sig
        return sig

    def has(self, name):
        return hasattr(self._dut, f'{self._prefix}_{name}')


class Component:
    def __init__(self, dut, prefix, name=None):
        self.dut = dut
        self.clk = dut.i_clk
        self.s = Bundle(dut, prefix)
        self.name = name or prefix
        self.rng = random.Random(f'{self.name}-{os.environ.get("AXION_SEED", "1")}')

    def garbage(self, bits=32):
        return self.rng.getrandbits(bits)


# ---------------------------------------------------------------------------
# AXI4-Lite master BFM
# ---------------------------------------------------------------------------
class AxiMaster(Component):
    bus = 'axi'

    def __init__(self, dut, prefix='up', name=None):
        super().__init__(dut, prefix, name)
        self.last_bresp = None
        self.last_rresp = None
        COV.declare(f'{self.name}.axi_master.aw_w_order', ['same', 'aw_first', 'w_first'])
        COV.declare(f'{self.name}.axi_master.bready', ['early', 'late'])
        COV.declare(f'{self.name}.axi_master.rready', ['early', 'late'])
        self.init()

    def init(self):
        s = self.s
        for sig in (s.awaddr, s.awprot, s.awvalid, s.wdata, s.wstrb, s.wvalid, s.bready,
                    s.araddr, s.arprot, s.arvalid, s.rready):
            sig.value = 0

    async def _send(self, delay, valid, ready, payload):
        for _ in range(delay):
            await FallingEdge(self.clk)
        for sig, value in payload:
            sig.value = value
        valid.value = 1
        for _ in range(MAX_WAIT_CYCLES):
            await Timer(T_SAMPLE_NS, 'ns')
            accepted = val(ready, 0)
            await FallingEdge(self.clk)
            if accepted:
                valid.value = 0
                # scramble the payload so a DUT that samples late is caught
                for sig, _ in payload:
                    sig.value = self.garbage(len(sig))
                return
        raise AssertionError(f'{self.name}: {valid._name} was never accepted')

    async def _recv(self, delay, valid, ready, fields):
        """delay = 0: ready before valid; delay = n: ready n cycles after valid."""
        if delay == 0:
            ready.value = 1
        seen = 0
        for _ in range(MAX_WAIT_CYCLES):
            await Timer(T_SAMPLE_NS, 'ns')
            if val(valid, 0):
                if val(ready, 0):
                    values = [val(f) for f in fields]
                    await FallingEdge(self.clk)
                    ready.value = 0
                    return values
                seen += 1
                await FallingEdge(self.clk)
                if seen >= delay:
                    ready.value = 1
            else:
                await FallingEdge(self.clk)
        raise AssertionError(f'{self.name}: {valid._name} never arrived')

    async def write(self, addr, data, strb=0xF, prot=0, aw_delay=0, w_delay=0, b_delay=0):
        """Returns True when the response is an error (SLVERR/DECERR)."""
        s = self.s
        await align(self.clk)
        order = 'same' if aw_delay == w_delay else ('aw_first' if aw_delay < w_delay else 'w_first')
        COV.hit(f'{self.name}.axi_master.aw_w_order', order)
        COV.hit(f'{self.name}.axi_master.bready', 'late' if b_delay else 'early')
        t_aw = cocotb.start_soon(self._send(aw_delay, s.awvalid, s.awready,
                                            [(s.awaddr, addr), (s.awprot, prot)]))
        t_w = cocotb.start_soon(self._send(w_delay, s.wvalid, s.wready,
                                           [(s.wdata, data), (s.wstrb, strb)]))
        t_b = cocotb.start_soon(self._recv(b_delay, s.bvalid, s.bready, [s.bresp]))
        await t_aw
        await t_w
        (resp,) = await t_b
        self.last_bresp = resp
        return resp in (AXI_SLVERR, AXI_DECERR)

    async def read(self, addr, prot=0, ar_delay=0, r_delay=0):
        """Returns (data, error)."""
        s = self.s
        await align(self.clk)
        COV.hit(f'{self.name}.axi_master.rready', 'late' if r_delay else 'early')
        t_ar = cocotb.start_soon(self._send(ar_delay, s.arvalid, s.arready,
                                            [(s.araddr, addr), (s.arprot, prot)]))
        t_r = cocotb.start_soon(self._recv(r_delay, s.rvalid, s.rready, [s.rdata, s.rresp]))
        await t_ar
        data, resp = await t_r
        self.last_rresp = resp
        return data, resp in (AXI_SLVERR, AXI_DECERR)

    async def idle(self, cycles=1):
        await align(self.clk)
        for _ in range(cycles):
            await FallingEdge(self.clk)


# ---------------------------------------------------------------------------
# APB master BFM
# ---------------------------------------------------------------------------
class ApbMaster(Component):
    bus = 'apb'

    def __init__(self, dut, prefix='up', name=None):
        super().__init__(dut, prefix, name)
        self._busy_last = False
        COV.declare(f'{self.name}.apb_master.gap', ['back_to_back', 'idle'])
        self.init()

    def init(self):
        s = self.s
        for sig in (s.paddr, s.psel, s.penable, s.pwrite, s.pwdata, s.pstrb, s.pprot):
            sig.value = 0

    async def transfer(self, write, addr, data=0, strb=0xF, prot=0):
        """Returns (prdata, pslverr, wait_states)."""
        s = self.s
        await align(self.clk)
        COV.hit(f'{self.name}.apb_master.gap', 'back_to_back' if self._busy_last else 'idle')
        s.paddr.value = addr
        s.pwrite.value = 1 if write else 0
        s.pwdata.value = data if write else self.garbage()
        s.pstrb.value = strb if write else 0
        s.pprot.value = prot
        s.psel.value = 1
        s.penable.value = 0
        await FallingEdge(self.clk)
        s.penable.value = 1
        for waits in range(MAX_WAIT_CYCLES):
            await Timer(T_SAMPLE_NS, 'ns')
            ready, err, rdata = val(s.pready, 0), val(s.pslverr, 0), val(s.prdata)
            await FallingEdge(self.clk)
            if ready:
                s.psel.value = 0
                s.penable.value = 0
                self._busy_last = True
                return rdata, bool(err), waits
        raise AssertionError(f'{self.name}: PREADY never came for 0x{addr:08X}')

    async def write(self, addr, data, strb=0xF, prot=0):
        _, err, _ = await self.transfer(True, addr, data, strb, prot)
        return err

    async def read(self, addr, prot=0):
        data, err, _ = await self.transfer(False, addr, prot=prot)
        return data, err

    async def idle(self, cycles=1):
        await align(self.clk)
        for _ in range(cycles):
            await FallingEdge(self.clk)
            self._busy_last = False


# ---------------------------------------------------------------------------
# AHB-Lite master BFM (pipelined)
# ---------------------------------------------------------------------------
class AhbOp:
    """
    One address phase.
        kind : 'w', 'r'        a transfer
               'idle', 'busy'  one accepted cycle of HTRANS = IDLE / BUSY
        sel  : False drives the transfer with HSEL low (must be ignored)
        seq  : True uses HTRANS = SEQ instead of NONSEQ
    """

    def __init__(self, kind, addr=0, data=0, size=HSIZE_WORD, hprot=0b0001, burst=0,
                 seq=False, sel=True):
        self.kind, self.addr, self.data, self.size = kind, addr, data, size
        self.hprot, self.burst, self.seq, self.sel = hprot, burst, seq, sel
        self.index = None
        self.result = None          # (rdata, error) for selected transfers
        self.wait = 0

    @property
    def is_transfer(self):
        return self.kind in ('w', 'r')


class AhbMaster(Component):
    bus = 'ahb'

    def __init__(self, dut, prefix='up', name=None):
        super().__init__(dut, prefix, name)
        self._last_kind = None
        n = self.name
        COV.declare(f'{n}.ahb_master.size_offs',
                    ['byte@0', 'byte@1', 'byte@2', 'byte@3', 'half@0', 'half@2', 'word@0'])
        COV.declare(f'{n}.ahb_master.htrans', ['idle', 'busy', 'nonseq', 'seq'])
        COV.declare(f'{n}.ahb_master.pipeline', ['w>w', 'w>r', 'r>w', 'r>r'])
        COV.declare(f'{n}.ahb_master.after_error', ['cancel', 'continue'])
        COV.declare(f'{n}.ahb_master.hsel_low', ['transfer_ignored'])
        self.init()

    def init(self):
        s = self.s
        for sig in (s.haddr, s.htrans, s.hwrite, s.hburst, s.hmastlock, s.hwdata):
            sig.value = 0
        s.hsel.value = 1
        s.hsize.value = HSIZE_WORD
        s.hprot.value = 0b0011
        s.hready_in.value = 1

    def _drive_addr(self, op):
        s = self.s
        if op is None or op.kind == 'idle':
            s.htrans.value = HTRANS_IDLE
            s.hsel.value = 1
            COV.hit(f'{self.name}.ahb_master.htrans', 'idle')
            return
        if op.kind == 'busy':
            s.htrans.value = HTRANS_BUSY
            COV.hit(f'{self.name}.ahb_master.htrans', 'busy')
            return
        s.htrans.value = HTRANS_SEQ if op.seq else HTRANS_NONSEQ
        s.haddr.value = op.addr
        s.hwrite.value = 1 if op.kind == 'w' else 0
        s.hsize.value = op.size
        s.hburst.value = op.burst
        s.hprot.value = op.hprot
        s.hsel.value = 1 if op.sel else 0

    async def run(self, ops, on_error='continue'):
        """
        Drives `ops` fully pipelined: the address phase of each operation
        overlaps the data phase of the previous one. Returns the list of
        (rdata, error) of the selected transfers, in order.
        on_error = 'cancel': the address phase that is on the bus during an
        ERROR response is withdrawn (IDLE) and issued again afterwards.
        """
        s = self.s
        await align(self.clk)
        queue = list(ops)
        addr_op = None
        data_op = None
        cycles = 0
        while queue or addr_op is not None or data_op is not None:
            if addr_op is None and queue:
                addr_op = queue.pop(0)
                if addr_op.is_transfer:
                    COV.hit(f'{self.name}.ahb_master.htrans', 'seq' if addr_op.seq else 'nonseq')
                    if addr_op.sel:
                        size = ['byte', 'half', 'word'][min(addr_op.size, 2)]
                        offs = addr_op.addr & (3 if addr_op.size == 0 else 2 if addr_op.size == 1 else 0)
                        COV.hit(f'{self.name}.ahb_master.size_offs', f'{size}@{offs}')
                        if data_op is not None:
                            COV.hit(f'{self.name}.ahb_master.pipeline', f'{data_op.kind}>{addr_op.kind}')
                    else:
                        COV.hit(f'{self.name}.ahb_master.hsel_low', 'transfer_ignored')
            self._drive_addr(addr_op)
            if data_op is not None and data_op.kind == 'w':
                s.hwdata.value = data_op.data
            else:
                s.hwdata.value = self.garbage()

            await Timer(T_SAMPLE_NS, 'ns')
            hready = val(s.hreadyout, 0) & val(s.hready_in, 1)
            hresp = val(s.hresp, 0)
            if hready:
                if data_op is not None:
                    data_op.result = (val(s.hrdata), bool(hresp))
                    if hresp and addr_op is not None and addr_op.is_transfer:
                        COV.hit(f'{self.name}.ahb_master.after_error', 'continue')
                    data_op = None
                if addr_op is not None:
                    if addr_op.is_transfer and addr_op.sel:
                        data_op = addr_op
                    addr_op = None
            else:
                if data_op is not None:
                    data_op.wait += 1
                if (hresp and on_error == 'cancel' and addr_op is not None
                        and addr_op.is_transfer):
                    COV.hit(f'{self.name}.ahb_master.after_error', 'cancel')
                    queue.insert(0, addr_op)
                    addr_op = AhbOp('idle')
            await FallingEdge(self.clk)
            cycles += 1
            assert cycles < MAX_WAIT_CYCLES + 100 * len(ops), f'{self.name}: AHB sequence hangs'
        self._drive_addr(None)
        return [op.result for op in ops if op.is_transfer and op.sel]

    async def write(self, addr, data, strb=0xF, prot=0):
        size, offs = AHB_STRBS[strb]
        (_, err), = await self.run([AhbOp('w', (addr & ~3) | offs, data, size, prot_to_hprot(prot))])
        return err

    async def read(self, addr, prot=0):
        (data, err), = await self.run([AhbOp('r', addr, hprot=prot_to_hprot(prot))])
        return data, err

    async def idle(self, cycles=1):
        await align(self.clk)
        for _ in range(cycles):
            await FallingEdge(self.clk)


# ---------------------------------------------------------------------------
# Slave models
# ---------------------------------------------------------------------------
class SlaveModel(Component):
    """
    Memory-backed slave. Every completed transfer is appended to `log` as a
    dict(kind, addr, data, strb, prot, err, ...).
        wait_fn()            -> wait states of the next transfer
        err_fn(addr, write)  -> True to answer with an error
        garbage_idle         -> drive random values on outputs that the
                                protocol defines as don't-care
    """

    def __init__(self, dut, prefix='dn', name=None):
        super().__init__(dut, prefix, name)
        self.mem = {}
        self.log = []
        self.wait_fn = lambda: 0
        self.err_fn = default_err
        self.garbage_idle = True
        self.salt = 0               # makes the unwritten content of several slaves differ
        self.violations = []
        n = self.name
        COV.declare(f'{n}.slave.op_wait_resp',
                    [f'{op}/{w}/{r}' for op in 'wr' for w in WAIT_BINS for r in ('ok', 'err')])
        self._task = cocotb.start_soon(self._run())

    def read_word(self, addr):
        return self.mem.get(addr & ~3 & M32, mem_default(addr) ^ self.salt)

    def write_word(self, addr, data, strb):
        addr &= ~3 & M32
        self.mem[addr] = merge(self.read_word(addr), data, strb)

    def _record(self, kind, addr, data, strb, prot, err, waits, **extra):
        entry = dict(kind=kind, addr=addr, data=data, strb=strb, prot=prot, err=err,
                     waits=waits, time=now_ns(), **extra)
        self.log.append(entry)
        COV.hit(f'{self.name}.slave.op_wait_resp',
                f'{kind}/{wait_bin(waits)}/{"err" if err else "ok"}')

    def take_log(self):
        log, self.log = self.log, []
        return log

    def random_waits(self, max_wait=4, p_zero=0.4):
        rng = self.rng
        self.wait_fn = lambda: 0 if rng.random() < p_zero else rng.randint(1, max_wait)

    def fixed_waits(self, n):
        self.wait_fn = lambda: n


class ApbSlave(SlaveModel):
    bus = 'apb'

    def __init__(self, dut, prefix='dn', name=None):
        super().__init__(dut, prefix, name)

    def _drive(self, pready=None, pslverr=None, prdata=None):
        s = self.s
        g = self.garbage_idle
        s.pready.value = (self.garbage(1) if g else 1) if pready is None else pready
        s.pslverr.value = (self.garbage(1) if g else 0) if pslverr is None else pslverr
        s.prdata.value = (self.garbage() if g else 0) if prdata is None else prdata

    async def _run(self):
        s = self.s
        self._drive()
        waits = None
        total = 0
        while True:
            await FallingEdge(self.clk)
            await Timer(T_RESPOND_NS, 'ns')
            if val(self.dut.i_rst_n, 0) == 0:
                waits = None
                self._drive()
                continue
            psel, penable = val(s.psel, 0), val(s.penable, 0)
            if psel and penable:
                if waits is None:
                    self.violations.append(f'{now_ns()}ns {self.name}: access phase without setup phase')
                    waits, total = 0, 0
                if waits > 0:
                    waits -= 1
                    self._drive(pready=0)
                    continue
                addr, write = val(s.paddr), val(s.pwrite)
                strb, prot = val(s.pstrb), val(s.pprot)
                err = bool(self.err_fn(addr, bool(write)))
                if write:
                    data = val(s.pwdata)
                    if not err:
                        self.write_word(addr, data, strb)
                    self._record('w', addr, data, strb, prot, err, total)
                    COV.hit(f'{self.name}.slave.apb_pstrb', f'{strb:04b}')
                    self._drive(pready=1, pslverr=int(err))
                else:
                    data = self.garbage() if err else self.read_word(addr)
                    self._record('r', addr, data, strb, prot, err, total)
                    self._drive(pready=1, pslverr=int(err), prdata=data)
                waits = None
            elif psel:
                waits = total = self.wait_fn()
                self._drive()
            else:
                waits = None
                self._drive()


class AxiSlave(SlaveModel):
    bus = 'axi'

    def __init__(self, dut, prefix='dn', name=None):
        self.err_resp = AXI_SLVERR
        # delays_fn() -> dict(aw, w, b, ar, r) in clock cycles
        self._delays_fn = lambda: dict(aw=0, w=0, b=0, ar=0, r=0)
        self._redraw = False
        # channels on which the slave never answers ('aw', 'w', 'b', 'ar', 'r')
        self.dead = set()
        super().__init__(dut, prefix, name)
        n = self.name
        COV.declare(f'{n}.slave.axi_accept_order', ['same', 'aw_first', 'w_first'])
        COV.declare(f'{n}.slave.axi_err_resp', ['slverr', 'decerr'])

    @property
    def delays_fn(self):
        return self._delays_fn

    @delays_fn.setter
    def delays_fn(self, fn):
        # applies to every transaction that has not started yet
        self._delays_fn = fn
        self._redraw = True

    def random_waits(self, max_wait=4, p_zero=0.4):
        rng = self.rng

        def one():
            return 0 if rng.random() < p_zero else rng.randint(1, max_wait)
        self.delays_fn = lambda: dict(aw=one(), w=one(), b=one(), ar=one(), r=one())

    def fixed_waits(self, n):
        self.delays_fn = lambda: dict(aw=n, w=n, b=n, ar=n, r=n)

    async def _run(self):
        s = self.s
        for sig in (s.awready, s.wready, s.bvalid, s.bresp, s.arready, s.rvalid, s.rresp, s.rdata):
            sig.value = 0
        wd = rd = None
        aw = w = ar = None           # latched channel contents
        aw_cnt = w_cnt = ar_cnt = 0
        aw_time = w_time = None
        b_state, b_cnt, b_resp = None, 0, 0
        r_state, r_cnt, r_resp, r_data = None, 0, 0, 0
        cycle = 0
        while True:
            await FallingEdge(self.clk)
            cycle += 1
            if val(self.dut.i_rst_n, 0) == 0:
                for sig in (s.awready, s.wready, s.bvalid, s.arready, s.rvalid):
                    sig.value = 0
                wd = rd = aw = w = ar = None
                aw_cnt = w_cnt = ar_cnt = 0
                b_state = r_state = None
                continue
            if self._redraw:
                self._redraw = False
                if aw is None and w is None and b_state is None:
                    wd, aw_cnt, w_cnt = None, 0, 0
                if ar is None and r_state is None:
                    rd, ar_cnt = None, 0
            if wd is None:
                wd = self._delays_fn()
            if rd is None:
                rd = self._delays_fn()

            # response channels (state driven)
            if b_state == 'count' and 'b' not in self.dead:
                if b_cnt == 0:
                    b_state = 'valid'
                else:
                    b_cnt -= 1
            if b_state == 'valid':
                s.bvalid.value = 1
                s.bresp.value = b_resp
            else:
                s.bvalid.value = 0
                s.bresp.value = self.garbage(2) if self.garbage_idle else 0
            if r_state == 'count' and 'r' not in self.dead:
                if r_cnt == 0:
                    r_state = 'valid'
                else:
                    r_cnt -= 1
            if r_state == 'valid':
                s.rvalid.value = 1
                s.rresp.value = r_resp
                s.rdata.value = r_data
            else:
                s.rvalid.value = 0
                s.rresp.value = self.garbage(2) if self.garbage_idle else 0
                s.rdata.value = self.garbage() if self.garbage_idle else 0

            await Timer(T_RESPOND_NS, 'ns')

            # response handshakes
            if b_state == 'valid' and val(s.bready, 0):
                b_state = None
                aw = w = None
                wd = None
            if r_state == 'valid' and val(s.rready, 0):
                r_state = None
                ar = None
                rd = None

            # address / data channels
            write_busy = b_state is not None
            if wd is None:
                s.awready.value = 0
                s.wready.value = 0
            else:
                if 'aw' in self.dead:
                    s.awready.value = 0
                elif aw is None and not write_busy:
                    if val(s.awvalid, 0):
                        if aw_cnt >= wd['aw']:
                            s.awready.value = 1
                            aw = (val(s.awaddr), val(s.awprot))
                            aw_time, aw_cnt = cycle, 0
                        else:
                            s.awready.value = 0
                            aw_cnt += 1
                    else:
                        s.awready.value = 1 if wd['aw'] == 0 else 0
                else:
                    s.awready.value = 0
                if 'w' in self.dead:
                    s.wready.value = 0
                elif w is None and not write_busy:
                    if val(s.wvalid, 0):
                        if w_cnt >= wd['w']:
                            s.wready.value = 1
                            w = (val(s.wdata), val(s.wstrb))
                            w_time, w_cnt = cycle, 0
                        else:
                            s.wready.value = 0
                            w_cnt += 1
                    else:
                        s.wready.value = 1 if wd['w'] == 0 else 0
                else:
                    s.wready.value = 0
                if aw is not None and w is not None and b_state is None:
                    addr, prot = aw
                    data, strb = w
                    err = bool(self.err_fn(addr, True))
                    if not err:
                        self.write_word(addr, data, strb)
                    else:
                        COV.hit(f'{self.name}.slave.axi_err_resp',
                                'decerr' if self.err_resp == AXI_DECERR else 'slverr')
                    self._record('w', addr, data, strb, prot, err, wd['b'])
                    COV.hit(f'{self.name}.slave.axi_wstrb', f'{strb:04b}')
                    COV.hit(f'{self.name}.slave.axi_accept_order',
                            'same' if aw_time == w_time else ('aw_first' if aw_time < w_time else 'w_first'))
                    b_state, b_cnt = 'count', wd['b']
                    b_resp = self.err_resp if err else AXI_OKAY

            if rd is None or 'ar' in self.dead:
                s.arready.value = 0
            elif ar is None and r_state is None:
                if val(s.arvalid, 0):
                    if ar_cnt >= rd['ar']:
                        s.arready.value = 1
                        addr, prot = val(s.araddr), val(s.arprot)
                        ar, ar_cnt = (addr, prot), 0
                        err = bool(self.err_fn(addr, False))
                        if err:
                            COV.hit(f'{self.name}.slave.axi_err_resp',
                                    'decerr' if self.err_resp == AXI_DECERR else 'slverr')
                        r_data = self.garbage() if err else self.read_word(addr)
                        r_resp = self.err_resp if err else AXI_OKAY
                        self._record('r', addr, r_data, 0, prot, err, rd['r'])
                        r_state, r_cnt = 'count', rd['r']
                    else:
                        s.arready.value = 0
                        ar_cnt += 1
                else:
                    s.arready.value = 1 if rd['ar'] == 0 else 0
            else:
                s.arready.value = 0


class AhbSlave(SlaveModel):
    bus = 'ahb'

    def __init__(self, dut, prefix='dn', name=None):
        # cycles for which the idle slave keeps HREADYOUT low (a slow bus)
        self.idle_stall = 0
        # Optional misbehaviour of a slave that does not own the data phase
        # (idle, or held in reset), for tests of the isolation between slaves:
        #   None                 ready/OKAY, as the protocol requires (default)
        #   (hreadyout, hresp)   these values, every cycle
        #   'random'             random HREADYOUT and HRESP, every cycle
        # The monitor of such a port needs relax_slave = True.
        self.idle_resp = None
        super().__init__(dut, prefix, name)

    def _idle_response(self):
        if self.idle_resp is None:
            return 1, 0
        if self.idle_resp == 'random':
            return self.garbage(1), self.garbage(1)
        return self.idle_resp

    async def _run(self):
        s = self.s
        s.hreadyout.value = 1
        s.hresp.value = 0
        s.hrdata.value = 0
        cur = None
        while True:
            await FallingEdge(self.clk)
            if val(self.dut.i_rst_n, 0) == 0:
                cur = None
                hreadyout, hresp = self._idle_response()
                s.hreadyout.value = hreadyout
                s.hresp.value = hresp
                continue
            completing = False
            hrdata = self.garbage() if self.garbage_idle else 0
            if cur is None:
                hreadyout, hresp = self._idle_response()
                if self.idle_stall > 0:
                    self.idle_stall -= 1
                    hreadyout = 0
            elif cur['left'] > 0:
                cur['left'] -= 1
                hreadyout, hresp = 0, 0
            elif cur['err']:
                if not cur['err1']:
                    cur['err1'] = True
                    hreadyout, hresp = 0, 1
                else:
                    hreadyout, hresp = 1, 1
                    completing = True
            else:
                hreadyout, hresp = 1, 0
                completing = True
                if cur['kind'] == 'r':
                    hrdata = self.read_word(cur['addr'])
            s.hreadyout.value = hreadyout
            s.hresp.value = hresp
            s.hrdata.value = hrdata

            await Timer(T_RESPOND_NS, 'ns')
            if completing:
                size, offs = cur['size'], cur['addr'] & 3
                strb = ahb_strb(size, offs)
                if cur['kind'] == 'w':
                    data = val(s.hwdata)
                    if not cur['err']:
                        self.write_word(cur['addr'], data, strb)
                else:
                    data, strb = hrdata, 0
                self._record(cur['kind'], cur['addr'], data, strb, cur['hprot'], cur['err'],
                             cur['waits'], size=size, hprot=cur['hprot'], burst=cur['burst'])
                name = ['byte', 'half', 'word'][min(size, 2)]
                COV.hit(f'{self.name}.slave.ahb_size_offs',
                        f'{name}@{offs & (3 if size == 0 else 2 if size == 1 else 0)}')
                cur = None
            if val(s.hready, 0) and val(s.hsel, 0) and (val(s.htrans, 0) & 2):
                if cur is not None:
                    self.violations.append(f'{now_ns()}ns {self.name}: address phase accepted during a wait state')
                addr, write = val(s.haddr), val(s.hwrite)
                waits = self.wait_fn()
                cur = dict(kind='w' if write else 'r', addr=addr, size=val(s.hsize),
                           hprot=val(s.hprot), burst=val(s.hburst), waits=waits, left=waits,
                           err=bool(self.err_fn(addr, bool(write))), err1=False)


# ---------------------------------------------------------------------------
# Protocol monitors
# ---------------------------------------------------------------------------
class Monitor(Component):
    """
    Passive checker. role = 'dut_slave' when the DUT drives the slave side of
    the interface (upstream port), 'dut_master' when it drives the master
    side (downstream port). Violations are collected in `violations`.
    """

    def __init__(self, dut, prefix, role, name=None):
        super().__init__(dut, prefix, name or f'{prefix}.mon')
        self.role = role
        self.violations = []
        self.relax_master = False   # set by tests that break master rules on purpose
        self.strict_slave = True    # False: slave outputs are not registered bridge outputs
        # AHB only: True skips every slave rule, for ports whose slave model
        # breaks them on purpose (AhbSlave.idle_resp)
        self.relax_slave = False
        # rules that only hold for the master port of a bridge (single,
        # word-aligned, non-pipelined transfers); False for pass-through ports
        self.bridge_rules = role == 'dut_master'
        # AHB only: the port may see an address phase withdrawn (IDLE) while
        # HREADY is low without seeing the ERROR response that allows it,
        # because the response belongs to another slave (mux slave ports)
        self.allow_withdraw = False
        self.transfers = 0
        self._task = cocotb.start_soon(self._run())

    def fail(self, msg):
        self.violations.append(f'{now_ns()}ns {self.name}: {msg}')

    def snapshot(self):
        raise NotImplementedError

    def check(self, prev, cur):
        raise NotImplementedError

    def reset_state(self):
        pass

    async def _run(self):
        prev = None
        in_reset = True
        while True:
            await FallingEdge(self.clk)
            await Timer(T_SAMPLE_NS, 'ns')
            if val(self.dut.i_rst_n, 0) == 0:
                if not in_reset:
                    self.reset_state()
                in_reset = True
                prev = None
                continue
            cur = self.snapshot()
            if in_reset:
                # first cycle after reset: nothing to compare with yet
                in_reset = False
                self.reset_state()
            self.check(prev, cur)
            prev = cur


class AxiMonitor(Monitor):
    MASTER_CH = {'aw': ('awvalid', 'awready', ('awaddr', 'awprot')),
                 'w': ('wvalid', 'wready', ('wdata', 'wstrb')),
                 'ar': ('arvalid', 'arready', ('araddr', 'arprot'))}
    SLAVE_CH = {'b': ('bvalid', 'bready', ('bresp',)),
                'r': ('rvalid', 'rready', ('rdata', 'rresp'))}
    NAMES = ['awaddr', 'awprot', 'awvalid', 'awready', 'wdata', 'wstrb', 'wvalid', 'wready',
             'bresp', 'bvalid', 'bready', 'araddr', 'arprot', 'arvalid', 'arready',
             'rdata', 'rresp', 'rvalid', 'rready']

    def __init__(self, dut, prefix, role, name=None):
        self.reset_state()
        super().__init__(dut, prefix, role, name)
        COV.declare(f'{self.name}.axi.bresp', ['okay', 'error'])
        COV.declare(f'{self.name}.axi.rresp', ['okay', 'error'])
        if role == 'dut_slave':
            # only a real master can stall a response or overlap a read with a write
            COV.declare(f'{self.name}.axi.backpressure', ['b_stalled', 'r_stalled'])
            COV.declare(f'{self.name}.axi.read_during_write', ['seen'])

    def reset_state(self):
        self.n_aw = self.n_w = self.n_ar = 0

    def snapshot(self):
        return {n: val(getattr(self.s, n)) for n in self.NAMES}

    def _stable(self, prev, cur, valid, ready, payload, who):
        if prev is None or not prev[valid] or prev[ready]:
            return
        if not cur[valid]:
            self.fail(f'{valid} dropped before {ready} ({who} rule)')
        for p in payload:
            if cur[p] != prev[p]:
                self.fail(f'{p} changed while {valid} waited for {ready} ({who} rule)')

    def check(self, prev, cur):
        dut_master = self.role == 'dut_master'
        dut_valids = [c[0] for c in (self.MASTER_CH if dut_master else self.SLAVE_CH).values()]
        dut_readys = [c[1] for c in (self.SLAVE_CH if dut_master else self.MASTER_CH).values()]
        for n in dut_valids + dut_readys:
            if cur[n] is None:
                self.fail(f'{n} is undefined')
        cur = {k: (0 if v is None else v) for k, v in cur.items()}
        if prev is not None:
            prev = {k: (0 if v is None else v) for k, v in prev.items()}

        for valid, ready, payload in self.MASTER_CH.values():
            if dut_master or not self.relax_master:
                self._stable(prev, cur, valid, ready, payload, 'master')
        for valid, ready, payload in self.SLAVE_CH.values():
            self._stable(prev, cur, valid, ready, payload, 'slave')

        # a response needs a completed request
        if cur['bvalid'] and (self.n_aw == 0 or self.n_w == 0):
            self.fail('BVALID without a completed AW and W handshake')
        if cur['rvalid'] and self.n_ar == 0:
            self.fail('RVALID without a completed AR handshake')
        for resp in ('bresp', 'rresp'):
            if cur[resp[0] + 'valid'] and cur[resp] == AXI_EXOKAY:
                self.fail(f'{resp} = EXOKAY is not allowed in AXI4-Lite')
        if not dut_master:
            if cur['bvalid'] and not cur['bready']:
                COV.hit(f'{self.name}.axi.backpressure', 'b_stalled')
            if cur['rvalid'] and not cur['rready']:
                COV.hit(f'{self.name}.axi.backpressure', 'r_stalled')
            if cur['arvalid'] and (self.n_aw or self.n_w or cur['awvalid'] or cur['wvalid']):
                COV.hit(f'{self.name}.axi.read_during_write', 'seen')

        # handshakes that happen at the coming clock edge
        if cur['awvalid'] and cur['awready']:
            self.n_aw += 1
        if cur['wvalid'] and cur['wready']:
            self.n_w += 1
        if cur['arvalid'] and cur['arready']:
            self.n_ar += 1
        if cur['bvalid'] and cur['bready']:
            self.n_aw -= 1
            self.n_w -= 1
            self.transfers += 1
            COV.hit(f'{self.name}.axi.bresp', 'error' if cur['bresp'] >= 2 else 'okay')
        if cur['rvalid'] and cur['rready']:
            self.n_ar -= 1
            self.transfers += 1
            COV.hit(f'{self.name}.axi.rresp', 'error' if cur['rresp'] >= 2 else 'okay')
        if self.bridge_rules and (self.n_aw > 1 or self.n_w > 1 or self.n_ar > 1):
            self.fail('more than one outstanding transaction on a bridge master port')


class ApbMonitor(Monitor):
    NAMES = ['paddr', 'psel', 'penable', 'pwrite', 'pwdata', 'pstrb', 'pprot',
             'prdata', 'pready', 'pslverr']

    def __init__(self, dut, prefix, role, name=None):
        super().__init__(dut, prefix, role, name)
        COV.declare(f'{self.name}.apb.resp', ['w/ok', 'w/err', 'r/ok', 'r/err'])
        # a bridge master port always idles between transfers
        COV.declare(f'{self.name}.apb.back_to_back', ['no'] if role == 'dut_master' else ['yes', 'no'])
        self._waits = 0

    def snapshot(self):
        return {n: val(getattr(self.s, n)) for n in self.NAMES}

    @staticmethod
    def phase(snap):
        if not snap['psel']:
            return 'idle'
        return 'access' if snap['penable'] else 'setup'

    def check(self, prev, cur):
        dut_master = self.role == 'dut_master'
        for n in (('psel', 'penable') if dut_master else ()):
            if cur[n] is None:
                self.fail(f'{n} is undefined')
        raw = cur
        cur = {k: (0 if v is None else v) for k, v in cur.items()}
        ph = self.phase(cur)
        strict_master = dut_master or not self.relax_master

        if dut_master and cur['penable'] and not cur['psel']:
            self.fail('PENABLE high without PSEL')
        if prev is not None:
            pph = self.phase(prev)
            continuing = pph == 'setup' or (pph == 'access' and not prev['pready'])
            if strict_master:
                if continuing and ph != 'access':
                    self.fail(f'transfer abandoned: {pph} phase followed by {ph}')
                if ph == 'access' and not continuing:
                    self.fail(f'access phase without setup phase (previous cycle: {pph})')
                if pph == 'access' and prev['pready'] and ph == 'access':
                    self.fail('PENABLE not dropped after the transfer completed')
                if continuing and ph == 'access':
                    for n in ('paddr', 'pwrite', 'pstrb', 'pprot'):
                        if cur[n] != prev[n]:
                            self.fail(f'{n} changed during a transfer')
                    if cur['pwrite'] and cur['pwdata'] != prev['pwdata']:
                        self.fail('pwdata changed during a write transfer')
            if pph == 'access' and prev['pready']:
                COV.hit(f'{self.name}.apb.back_to_back', 'yes' if ph == 'setup' else 'no')
        if self.bridge_rules and ph != 'idle' and not cur['pwrite'] and cur['pstrb'] != 0:
            self.fail('PSTRB active during a read transfer')
        if self.bridge_rules and ph != 'idle' and cur['paddr'] & 3:
            self.fail('PADDR is not word aligned')

        if not dut_master and self.strict_slave:
            if ph == 'access' and raw['pready'] is None:
                self.fail('PREADY is undefined during the access phase')
            if cur['pslverr'] and not (ph == 'access' and cur['pready']):
                self.fail('PSLVERR high outside the last cycle of a transfer')
            if ph == 'setup' and cur['pready']:
                self.fail('PREADY high during the setup phase (bridge must insert wait states)')

        if ph == 'access':
            if cur['pready']:
                self.transfers += 1
                COV.hit(f'{self.name}.apb.resp',
                        f'{"w" if cur["pwrite"] else "r"}/{"err" if cur["pslverr"] else "ok"}')
                self._waits = 0
            else:
                self._waits += 1
        else:
            self._waits = 0


class AhbMonitor(Monitor):
    CTRL = ['haddr', 'htrans', 'hwrite', 'hsize', 'hburst', 'hprot']
    NAMES = CTRL + ['hsel', 'hmastlock', 'hwdata', 'hrdata', 'hreadyout', 'hresp']

    def __init__(self, dut, prefix, role, name=None):
        self.reset_state()
        super().__init__(dut, prefix, role, name)
        COV.declare(f'{self.name}.ahb.resp', ['w/ok', 'w/err', 'r/ok', 'r/err'])
        COV.declare(f'{self.name}.ahb.pipelined', ['no'] if role == 'dut_master' else ['yes', 'no'])

    def reset_state(self):
        self.data_ph = None
        self._waits = 0

    def snapshot(self):
        snap = {n: val(getattr(self.s, n)) for n in self.NAMES}
        if self.s.has('hready'):
            snap['hready'] = val(self.s.hready)
        else:
            ro = snap['hreadyout']
            snap['hready'] = None if ro is None else ro & val(self.s.hready_in, 1)
        return snap

    def check(self, prev, cur):
        dut_master = self.role == 'dut_master'
        dut_driven = (self.CTRL + ['hsel', 'hready']) if dut_master else ['hreadyout', 'hresp']
        for n in dut_driven:
            if cur[n] is None:
                self.fail(f'{n} is undefined')
        cur = {k: (0 if v is None else v) for k, v in cur.items()}
        strict_master = dut_master or not self.relax_master

        # ---- master rules -------------------------------------------------
        if prev is not None and not prev['hready'] and strict_master:
            # in the first cycle of an ERROR response the master may withdraw
            # the pending address phase by driving IDLE
            withdrawn = cur['htrans'] == HTRANS_IDLE and (prev['hresp'] == 1 or self.allow_withdraw)
            # an IDLE address phase carries no information: the master may
            # replace it with a transfer even while HREADY is low
            if not withdrawn and prev['htrans'] != HTRANS_IDLE:
                for n in self.CTRL:
                    if cur[n] != prev[n]:
                        self.fail(f'{n} changed while HREADY was low')
            if self.data_ph is not None and self.data_ph['write'] and self.data_ph['cycles'] > 0 \
                    and cur['hwdata'] != prev['hwdata']:
                self.fail('hwdata changed during an extended write data phase')
        if self.bridge_rules:
            if cur['htrans'] in (HTRANS_BUSY, HTRANS_SEQ):
                self.fail(f'bridge master drives HTRANS = {cur["htrans"]} (only IDLE/NONSEQ expected)')
            if cur['htrans'] == HTRANS_NONSEQ:
                if cur['hsize'] > HSIZE_WORD:
                    self.fail('HSIZE larger than the data bus')
                if cur['haddr'] & ((1 << cur['hsize']) - 1):
                    self.fail(f'HADDR 0x{cur["haddr"]:08X} not aligned to HSIZE {cur["hsize"]}')
                if cur['hburst'] != 0:
                    self.fail('bridge master drives HBURST /= SINGLE')
            if cur['hmastlock']:
                self.fail('bridge master drives HMASTLOCK')

        # ---- slave rules --------------------------------------------------
        if not self.relax_slave:
            if self.data_ph is None and self.strict_slave:
                if not cur['hreadyout'] or cur['hresp']:
                    self.fail('slave not ready/OKAY although it has no transfer in its data phase')
            if cur['hresp'] and cur['hreadyout']:
                if prev is None or not (prev['hresp'] and not prev['hreadyout']):
                    self.fail('ERROR response without its first cycle (HRESP=1, HREADYOUT=0)')
            if prev is not None and prev['hresp'] and not prev['hreadyout']:
                if not (cur['hresp'] and cur['hreadyout']):
                    self.fail('first ERROR cycle not followed by HRESP=1, HREADYOUT=1')

        # ---- bookkeeping --------------------------------------------------
        if self.data_ph is not None:
            self.data_ph['cycles'] += 1
        if cur['hready']:
            if self.data_ph is not None:
                self.transfers += 1
                kind = 'w' if self.data_ph['write'] else 'r'
                COV.hit(f'{self.name}.ahb.resp', f'{kind}/{"err" if cur["hresp"] else "ok"}')
            new = cur['hsel'] and (cur['htrans'] & 2)
            if new:
                COV.hit(f'{self.name}.ahb.pipelined', 'yes' if self.data_ph is not None else 'no')
            self.data_ph = dict(write=cur['hwrite'], cycles=0) if new else None
            self._waits = 0
        elif self.data_ph is not None:
            self._waits += 1


# ===========================================================================
# Avalon-MM, Wishbone B4 and OBI 1.x
# ===========================================================================
# Wishbone in pipelined mode: selected for the whole simulation, like the
# G_PIPELINED generic of the wrapper ($AXION_VARIANT = 'pipelined')
WB_PIPELINED = os.environ.get('AXION_VARIANT', '') == 'pipelined'
AVALON_OKAY, AVALON_SLVERR, AVALON_DECODEERR = 0, 2, 3


class AvalonMaster(Component):
    """Avalon-MM host: read/write held until waitrequest is low."""
    bus = 'avalon'

    def __init__(self, dut, prefix='up', name=None):
        super().__init__(dut, prefix, name)
        self.last_response = None
        self._busy_last = False
        COV.declare(f'{self.name}.avalon_master.gap', ['back_to_back', 'idle'])
        self.init()

    def init(self):
        s = self.s
        for sig in (s.address, s.read, s.write, s.writedata, s.byteenable):
            sig.value = 0

    async def transfer(self, write, addr, data=0, strb=0xF):
        """Returns (readdata, error, wait_states). Writes never report an error."""
        s = self.s
        await align(self.clk)
        COV.hit(f'{self.name}.avalon_master.gap', 'back_to_back' if self._busy_last else 'idle')
        s.address.value = addr
        s.write.value = 1 if write else 0
        s.read.value = 0 if write else 1
        s.writedata.value = data if write else self.garbage()
        s.byteenable.value = strb if write else 0xF
        for waits in range(MAX_WAIT_CYCLES):
            await Timer(T_SAMPLE_NS, 'ns')
            wait, resp, rdata = val(s.waitrequest, 1), val(s.response, 0), val(s.readdata)
            await FallingEdge(self.clk)
            if not wait:
                s.read.value = 0
                s.write.value = 0
                s.address.value = self.garbage()
                s.writedata.value = self.garbage()
                self._busy_last = True
                self.last_response = resp
                err = (not write) and resp in (AVALON_SLVERR, AVALON_DECODEERR)
                return (0 if write else rdata), err, waits
        raise AssertionError(f'{self.name}: waitrequest never dropped for 0x{addr:08X}')

    async def write(self, addr, data, strb=0xF, prot=0):
        _, err, _ = await self.transfer(True, addr, data, strb)
        return err

    async def read(self, addr, prot=0):
        data, err, _ = await self.transfer(False, addr)
        return data, err

    async def idle(self, cycles=1):
        await align(self.clk)
        for _ in range(cycles):
            await FallingEdge(self.clk)
            self._busy_last = False


class WbMaster(Component):
    """Wishbone B4 master, classic or pipelined (WB_PIPELINED), single transfers."""
    bus = 'wb'

    def __init__(self, dut, prefix='up', name=None):
        super().__init__(dut, prefix, name)
        self._busy_last = False
        COV.declare(f'{self.name}.wb_master.gap', ['back_to_back', 'idle'])
        self.init()

    def init(self):
        s = self.s
        for sig in (s.cyc, s.stb, s.we, s.adr, s.wdat, s.sel):
            sig.value = 0

    async def transfer(self, write, addr, data=0, strb=0xF):
        """Returns (rdat, error, cycles until the termination)."""
        s = self.s
        await align(self.clk)
        COV.hit(f'{self.name}.wb_master.gap', 'back_to_back' if self._busy_last else 'idle')
        s.cyc.value = 1
        s.stb.value = 1
        s.we.value = 1 if write else 0
        s.adr.value = addr
        s.wdat.value = data if write else self.garbage()
        s.sel.value = strb if write else 0xF
        taken = not WB_PIPELINED
        for waits in range(MAX_WAIT_CYCLES):
            await Timer(T_SAMPLE_NS, 'ns')
            ack, err, rdat = val(s.ack, 0), val(s.err, 0), val(s.rdat)
            stall = val(s.stall, 1)
            await FallingEdge(self.clk)
            if WB_PIPELINED and not taken and not stall:
                taken = True
                # the request was taken at this edge: drop STB, keep CYC
                s.stb.value = 0
                s.adr.value = self.garbage()
                s.wdat.value = self.garbage()
            if ack or err:
                s.cyc.value = 0
                s.stb.value = 0
                s.we.value = 0
                self._busy_last = True
                return (rdat if (ack and not write) else 0), bool(err), waits
        raise AssertionError(f'{self.name}: no ACK/ERR for 0x{addr:08X}')

    async def write(self, addr, data, strb=0xF, prot=0):
        _, err, _ = await self.transfer(True, addr, data, strb)
        return err

    async def read(self, addr, prot=0):
        data, err, _ = await self.transfer(False, addr)
        return data, err

    async def idle(self, cycles=1):
        await align(self.clk)
        for _ in range(cycles):
            await FallingEdge(self.clk)
            self._busy_last = False


class ObiMaster(Component):
    """OBI 1.x manager, one outstanding transfer."""
    bus = 'obi'

    def __init__(self, dut, prefix='up', name=None):
        super().__init__(dut, prefix, name)
        self._busy_last = False
        COV.declare(f'{self.name}.obi_master.gap', ['back_to_back', 'idle'])
        self.init()

    def init(self):
        s = self.s
        for sig in (s.req, s.addr, s.we, s.be, s.wdata):
            sig.value = 0

    async def transfer(self, write, addr, data=0, strb=0xF):
        """Returns (rdata, error, cycles until rvalid)."""
        s = self.s
        await align(self.clk)
        COV.hit(f'{self.name}.obi_master.gap', 'back_to_back' if self._busy_last else 'idle')
        s.req.value = 1
        s.we.value = 1 if write else 0
        s.addr.value = addr
        s.wdata.value = data if write else self.garbage()
        s.be.value = strb if write else 0xF
        granted = False
        for waits in range(MAX_WAIT_CYCLES):
            await Timer(T_SAMPLE_NS, 'ns')
            gnt, rvalid, err, rdata = val(s.gnt, 0), val(s.rvalid, 0), val(s.err, 0), val(s.rdata)
            await FallingEdge(self.clk)
            if granted and rvalid:
                self._busy_last = True
                return (0 if (write or err) else rdata), bool(err), waits
            if not granted and gnt:
                granted = True
                s.req.value = 0
                s.addr.value = self.garbage()
                s.wdata.value = self.garbage()
        raise AssertionError(f'{self.name}: no response for 0x{addr:08X}')

    async def write(self, addr, data, strb=0xF, prot=0):
        _, err, _ = await self.transfer(True, addr, data, strb)
        return err

    async def read(self, addr, prot=0):
        data, err, _ = await self.transfer(False, addr)
        return data, err

    async def idle(self, cycles=1):
        await align(self.clk)
        for _ in range(cycles):
            await FallingEdge(self.clk)
            self._busy_last = False


class AvalonSlave(SlaveModel):
    """
    Avalon-MM agent with waitrequest: holds waitrequest high for wait_fn()
    cycles, then completes. Reads to the error map answer err_resp; there is
    no write response, so writes always succeed.
    """
    bus = 'avalon'

    def __init__(self, dut, prefix='dn', name=None):
        self.err_resp = AVALON_SLVERR
        super().__init__(dut, prefix, name)
        # no write response on Avalon-MM: a write can never fail
        group = COV.groups[f'{self.name}.slave.op_wait_resp']
        for b in [b for b in group if b.startswith('w/') and b.endswith('/err')]:
            del group[b]
        COV.declare(f'{self.name}.slave.avalon_byteenable', [f'{b:04b}' for b in range(16)])
        COV.declare(f'{self.name}.slave.avalon_err_resp', ['slverr', 'decodeerr'])

    def _drive(self, wait, resp=0, rdata=None):
        s = self.s
        s.waitrequest.value = wait
        s.response.value = resp
        s.readdata.value = (self.garbage() if self.garbage_idle else 0) if rdata is None else rdata

    async def _run(self):
        s = self.s
        self._drive(1)
        waits = None
        total = 0
        while True:
            await FallingEdge(self.clk)
            await Timer(T_RESPOND_NS, 'ns')
            if val(self.dut.i_rst_n, 0) == 0:
                waits = None
                self._drive(1)
                continue
            read, write = val(s.read, 0), val(s.write, 0)
            if not (read or write):
                waits = None
                self._drive(self.garbage(1) if self.garbage_idle else 1)
                continue
            if waits is None:
                waits = total = self.wait_fn()
            if waits > 0:
                waits -= 1
                self._drive(1)
                continue
            addr, strb = val(s.address), val(s.byteenable)
            if write:
                data = val(s.writedata)
                self.write_word(addr, data, strb)
                self._record('w', addr, data, strb, None, False, total)
                COV.hit(f'{self.name}.slave.avalon_byteenable', f'{strb:04b}')
                self._drive(0)
            else:
                err = bool(self.err_fn(addr, False))
                data = self.garbage() if err else self.read_word(addr)
                self._record('r', addr, data, strb, None, err, total)
                if err:
                    COV.hit(f'{self.name}.slave.avalon_err_resp',
                            'decodeerr' if self.err_resp == AVALON_DECODEERR else 'slverr')
                self._drive(0, self.err_resp if err else 0, data)
            waits = None


class WbSlave(SlaveModel):
    """
    Wishbone B4 slave, classic or pipelined (WB_PIPELINED).
    Classic: ACK/ERR wait_fn() cycles after STB (0 = in the same cycle).
    Pipelined: STALL for stall_fn() cycles, ACK/ERR 1 + wait_fn() cycles
    after the request was taken.
    """
    bus = 'wb'

    def __init__(self, dut, prefix='dn', name=None):
        self.stall_fn = lambda: 0
        super().__init__(dut, prefix, name)
        COV.declare(f'{self.name}.slave.wb_sel', [f'{b:04b}' for b in range(16)])

    def random_waits(self, max_wait=4, p_zero=0.4):
        super().random_waits(max_wait, p_zero)
        rng = self.rng
        self.stall_fn = lambda: 0 if rng.random() < 0.6 else rng.randint(1, 3)

    def fixed_waits(self, n):
        super().fixed_waits(n)
        self.stall_fn = lambda: 0

    def _drive(self, ack=0, err=0, rdat=None, stall=None):
        s = self.s
        s.ack.value = ack
        s.err.value = err
        s.rdat.value = (self.garbage() if self.garbage_idle else 0) if rdat is None else rdat
        if stall is None:
            stall = (self.garbage(1) if self.garbage_idle else 0) if not WB_PIPELINED else 1
        s.stall.value = stall

    def _complete(self, req, total):
        write, addr, data, strb = req
        err = bool(self.err_fn(addr, bool(write)))
        if write:
            if not err:
                self.write_word(addr, data, strb)
            self._record('w', addr, data, strb, None, err, total)
            COV.hit(f'{self.name}.slave.wb_sel', f'{strb:04b}')
            self._drive(ack=int(not err), err=int(err), stall=1 if WB_PIPELINED else 0)
        else:
            rdat = self.garbage() if err else self.read_word(addr)
            self._record('r', addr, rdat, strb, None, err, total)
            self._drive(ack=int(not err), err=int(err), rdat=rdat, stall=1 if WB_PIPELINED else 0)

    async def _run(self):
        s = self.s
        self._drive()
        waits = None
        total = 0
        stall_left = None
        pending = None          # pipelined: request taken, waiting to be acknowledged
        while True:
            await FallingEdge(self.clk)
            await Timer(T_RESPOND_NS, 'ns')
            if val(self.dut.i_rst_n, 0) == 0:
                waits, stall_left, pending = None, None, None
                self._drive()
                continue
            cyc, stb = val(s.cyc, 0), val(s.stb, 0)
            if not WB_PIPELINED:
                if not (cyc and stb):
                    waits = None
                    self._drive()
                    continue
                if waits is None:
                    waits = total = self.wait_fn()
                if waits > 0:
                    waits -= 1
                    self._drive(stall=0)
                    continue
                self._complete((val(s.we, 0), val(s.adr), val(s.wdat), val(s.sel)), total)
                waits = None
                continue
            # pipelined
            if not cyc:
                pending, stall_left, waits = None, None, None
                self._drive()
                continue
            if pending is not None:
                if waits > 0:
                    waits -= 1
                    self._drive(stall=1)
                    continue
                self._complete(pending, total)
                pending = None
                continue
            if stb:
                if stall_left is None:
                    stall_left = self.stall_fn()
                if stall_left > 0:
                    stall_left -= 1
                    self._drive(stall=1)
                    continue
                # STALL low: the request is taken at the next edge
                pending = (val(s.we, 0), val(s.adr), val(s.wdat), val(s.sel))
                waits = total = self.wait_fn()
                stall_left = None
                self._drive(stall=0)
            else:
                self._drive(stall=self.garbage(1) if self.garbage_idle else 0)


class ObiSlave(SlaveModel):
    """OBI 1.x subordinate: gnt after stall_fn() cycles, rvalid 1 + wait_fn() cycles later."""
    bus = 'obi'

    def __init__(self, dut, prefix='dn', name=None):
        self.stall_fn = lambda: 0
        super().__init__(dut, prefix, name)
        COV.declare(f'{self.name}.slave.obi_be', [f'{b:04b}' for b in range(16)])

    def random_waits(self, max_wait=4, p_zero=0.4):
        super().random_waits(max_wait, p_zero)
        rng = self.rng
        self.stall_fn = lambda: 0 if rng.random() < 0.6 else rng.randint(1, 3)

    def fixed_waits(self, n):
        super().fixed_waits(n)
        self.stall_fn = lambda: 0

    def _drive(self, gnt=None, rvalid=0, err=0, rdata=None):
        s = self.s
        g = self.garbage_idle
        s.gnt.value = (self.garbage(1) if g else 0) if gnt is None else gnt
        s.rvalid.value = rvalid
        s.err.value = (self.garbage(1) if g else 0) if (err is None or (not rvalid and g)) else err
        s.rdata.value = (self.garbage() if g else 0) if rdata is None else rdata

    async def _run(self):
        s = self.s
        self._drive(gnt=0)
        pending, waits, total, stall_left = None, None, 0, None
        while True:
            await FallingEdge(self.clk)
            await Timer(T_RESPOND_NS, 'ns')
            if val(self.dut.i_rst_n, 0) == 0:
                pending, waits, stall_left = None, None, None
                self._drive(gnt=0)
                continue
            if pending is not None:
                if waits > 0:
                    waits -= 1
                    self._drive(gnt=0)
                    continue
                write, addr, data, strb = pending
                err = bool(self.err_fn(addr, bool(write)))
                if write:
                    if not err:
                        self.write_word(addr, data, strb)
                    self._record('w', addr, data, strb, None, err, total)
                    COV.hit(f'{self.name}.slave.obi_be', f'{strb:04b}')
                    self._drive(gnt=0, rvalid=1, err=int(err))
                else:
                    rdata = self.garbage() if err else self.read_word(addr)
                    self._record('r', addr, rdata, strb, None, err, total)
                    self._drive(gnt=0, rvalid=1, err=int(err), rdata=rdata)
                pending = None
                continue
            if val(s.req, 0):
                if stall_left is None:
                    stall_left = self.stall_fn()
                if stall_left > 0:
                    stall_left -= 1
                    self._drive(gnt=0)
                    continue
                pending = (val(s.we, 0), val(s.addr), val(s.wdata), val(s.be))
                # the response comes at the earliest in the cycle after the grant
                waits = total = self.wait_fn()
                stall_left = None
                self._drive(gnt=1)
            else:
                stall_left = None
                self._drive()


class AvalonMonitor(Monitor):
    NAMES = ['address', 'read', 'write', 'writedata', 'byteenable', 'readdata', 'waitrequest', 'response']

    def __init__(self, dut, prefix, role, name=None):
        super().__init__(dut, prefix, role, name)
        COV.declare(f'{self.name}.avalon.resp', ['w/ok', 'r/ok', 'r/err'])

    def snapshot(self):
        return {n: val(getattr(self.s, n)) for n in self.NAMES}

    def check(self, prev, cur):
        dut_master = self.role == 'dut_master'
        raw = cur
        cur = {k: (0 if v is None else v) for k, v in cur.items()}
        if dut_master:
            for n in ('read', 'write'):
                if raw[n] is None:
                    self.fail(f'{n} is undefined')
        active = cur['read'] or cur['write']
        if cur['read'] and cur['write'] and (dut_master or not self.relax_master):
            self.fail('read and write high together')
        if prev is not None and (dut_master or not self.relax_master):
            if (prev['read'] or prev['write']) and prev['waitrequest']:
                for n in ('read', 'write', 'address', 'byteenable'):
                    if cur[n] != prev[n]:
                        self.fail(f'{n} changed while waitrequest was high')
                if prev['write'] and cur['writedata'] != prev['writedata']:
                    self.fail('writedata changed while waitrequest was high')
        if self.bridge_rules and active:
            if cur['address'] & 3:
                self.fail('address is not word aligned')
            if cur['read'] and cur['byteenable'] != 0xF:
                self.fail('byteenable is not 1111 during a read')
        if not dut_master and self.strict_slave:
            if active and raw['waitrequest'] is None:
                self.fail('waitrequest is undefined during a transfer')
            if cur['response'] and not (cur['read'] and not cur['waitrequest']):
                self.fail('response is not OKAY outside a completing read')
        if active and not cur['waitrequest']:
            self.transfers += 1
            if cur['write']:
                COV.hit(f'{self.name}.avalon.resp', 'w/ok')
            else:
                COV.hit(f'{self.name}.avalon.resp', 'r/err' if cur['response'] else 'r/ok')


class WbMonitor(Monitor):
    NAMES = ['cyc', 'stb', 'we', 'adr', 'wdat', 'sel', 'rdat', 'ack', 'err', 'stall']

    def __init__(self, dut, prefix, role, name=None):
        super().__init__(dut, prefix, role, name)
        COV.declare(f'{self.name}.wb.resp', ['w/ok', 'w/err', 'r/ok', 'r/err'])
        self._outstanding = []      # pipelined: directions of taken requests

    def reset_state(self):
        self._outstanding = []

    def snapshot(self):
        return {n: val(getattr(self.s, n)) for n in self.NAMES}

    def check(self, prev, cur):
        dut_master = self.role == 'dut_master'
        raw = cur
        cur = {k: (0 if v is None else v) for k, v in cur.items()}
        if dut_master:
            for n in ('cyc', 'stb'):
                if raw[n] is None:
                    self.fail(f'{n} is undefined')
        strict_master = dut_master or not self.relax_master
        if strict_master and cur['stb'] and not cur['cyc']:
            self.fail('STB high without CYC')
        if prev is not None and strict_master:
            if WB_PIPELINED:
                hold = prev['cyc'] and prev['stb'] and prev['stall']
            else:
                hold = prev['cyc'] and prev['stb'] and not (prev['ack'] or prev['err'])
            if hold:
                for n in ('stb', 'we', 'adr', 'sel'):
                    if cur[n] != prev[n]:
                        self.fail(f'{n} changed before the request was taken')
                if prev['we'] and cur['wdat'] != prev['wdat']:
                    self.fail('wdat changed before the write was taken')
                if not cur['cyc']:
                    self.fail('CYC dropped before the request was taken')
        if self.bridge_rules and cur['cyc'] and cur['stb']:
            if cur['adr'] & 3:
                self.fail('ADR is not word aligned')
            if not cur['we'] and cur['sel'] != 0xF:
                self.fail('SEL is not 1111 during a read')
        if not dut_master and self.strict_slave:
            if cur['ack'] and cur['err']:
                self.fail('ACK and ERR high together')
            if (cur['ack'] or cur['err']) and not cur['cyc']:
                self.fail('termination while CYC is low')
            if not WB_PIPELINED and (cur['ack'] or cur['err']) and not cur['stb']:
                self.fail('termination while STB is low (classic)')
            if not WB_PIPELINED and cur['stall']:
                self.fail('STALL high on a classic interface')
            if cur['rdat'] and not cur['ack']:
                # a bridge's slave port drives RDAT only with the acknowledge of a read
                self.fail('RDAT not zero outside the acknowledge of a read')
        # transfer accounting
        if WB_PIPELINED:
            if cur['cyc'] and cur['stb'] and not cur['stall']:
                self._outstanding.append('w' if cur['we'] else 'r')
            if cur['ack'] or cur['err']:
                if not self._outstanding:
                    if not dut_master and self.strict_slave:
                        self.fail('termination without an outstanding request')
                    kind = 'w' if cur['we'] else 'r'
                else:
                    kind = self._outstanding.pop(0)
                self._count(kind, cur)
            if not cur['cyc']:
                if self._outstanding and strict_master and not (cur['ack'] or cur['err']):
                    self.fail('CYC dropped with requests outstanding')
                self._outstanding = []
        elif cur['cyc'] and cur['stb'] and (cur['ack'] or cur['err']):
            self._count('w' if cur['we'] else 'r', cur)

    def _count(self, kind, cur):
        self.transfers += 1
        COV.hit(f'{self.name}.wb.resp', f'{kind}/{"err" if cur["err"] else "ok"}')


class ObiMonitor(Monitor):
    NAMES = ['req', 'addr', 'we', 'be', 'wdata', 'gnt', 'rvalid', 'rdata', 'err']

    def __init__(self, dut, prefix, role, name=None):
        super().__init__(dut, prefix, role, name)
        COV.declare(f'{self.name}.obi.resp', ['w/ok', 'w/err', 'r/ok', 'r/err'])
        self._outstanding = []

    def reset_state(self):
        self._outstanding = []

    def snapshot(self):
        return {n: val(getattr(self.s, n)) for n in self.NAMES}

    def check(self, prev, cur):
        dut_master = self.role == 'dut_master'
        raw = cur
        cur = {k: (0 if v is None else v) for k, v in cur.items()}
        if dut_master and raw['req'] is None:
            self.fail('req is undefined')
        strict_master = dut_master or not self.relax_master
        if prev is not None and strict_master and prev['req'] and not prev['gnt']:
            if not cur['req']:
                self.fail('req withdrawn before gnt')
            for n in ('addr', 'we', 'be'):
                if cur[n] != prev[n]:
                    self.fail(f'{n} changed before gnt')
            if prev['we'] and cur['wdata'] != prev['wdata']:
                self.fail('wdata changed before gnt')
        if self.bridge_rules and cur['req']:
            if cur['addr'] & 3:
                self.fail('addr is not word aligned')
            if not cur['we'] and cur['be'] != 0xF:
                self.fail('be is not 1111 during a read')
        # responses: one per granted request, at least one cycle after the grant
        if cur['rvalid']:
            if not self._outstanding:
                if not dut_master and self.strict_slave:
                    self.fail('rvalid without an outstanding request')
            else:
                kind = self._outstanding.pop(0)
                self.transfers += 1
                COV.hit(f'{self.name}.obi.resp', f'{kind}/{"err" if cur["err"] else "ok"}')
        elif cur['err'] and not dut_master and self.strict_slave:
            self.fail('err high without rvalid')
        if not dut_master and self.strict_slave and cur['rdata'] and not cur['rvalid']:
            self.fail('rdata not zero without rvalid')
        if cur['req'] and cur['gnt']:
            self._outstanding.append('w' if cur['we'] else 'r')


MASTERS = {'axi': AxiMaster, 'apb': ApbMaster, 'ahb': AhbMaster,
           'avalon': AvalonMaster, 'wb': WbMaster, 'obi': ObiMaster}
SLAVES = {'axi': AxiSlave, 'apb': ApbSlave, 'ahb': AhbSlave,
          'avalon': AvalonSlave, 'wb': WbSlave, 'obi': ObiSlave}
MONITORS = {'axi': AxiMonitor, 'apb': ApbMonitor, 'ahb': AhbMonitor,
            'avalon': AvalonMonitor, 'wb': WbMonitor, 'obi': ObiMonitor}


# ---------------------------------------------------------------------------
# Clock / reset
# ---------------------------------------------------------------------------
_clock_t0_ps = 0


def start_clock(dut):
    """Start the clock; cocotb stops it again at the end of every test."""
    global _clock_t0_ps
    _clock_t0_ps = get_sim_time('ps')
    clock = Clock(dut.i_clk, CLK_PERIOD_NS, 'ns')
    started = clock.start()
    if hasattr(started, 'send'):        # cocotb 1.x: start() is a coroutine
        cocotb.start_soon(started)


async def align(clk):
    """
    Returns at a falling clock edge: immediately when the caller is already
    there, otherwise at the next one. Every BFM entry point calls this, so
    test code that sampled something mid-cycle cannot drive the bus late.
    """
    period_ps = CLK_PERIOD_NS * 1000
    # time stamps are floats and may be a femtosecond off the grid
    if abs((get_sim_time('ps') - _clock_t0_ps) % period_ps - period_ps // 2) > 1:
        await FallingEdge(clk)


async def reset(dut, cycles=3):
    """Synchronous active-low reset; returns aligned to a falling edge."""
    await align(dut.i_clk)
    await FallingEdge(dut.i_clk)
    dut.i_rst_n.value = 0
    for _ in range(cycles):
        await FallingEdge(dut.i_clk)
    dut.i_rst_n.value = 1
    await FallingEdge(dut.i_clk)


def collect_violations(*components):
    out = []
    for c in components:
        out.extend(c.violations)
    return out
