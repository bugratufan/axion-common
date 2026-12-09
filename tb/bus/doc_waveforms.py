"""
doc_waveforms.py

Scenes for the waveforms of the documentation. Every scene is a short piece of
bus traffic on one of the cocotb wrappers; scripts/gen_waveforms.py runs the
scenes in GHDL with a VCD dump and draws docs/source/waveforms/<scene>.svg from
the dump. The waveforms in the documentation are therefore simulation results,
not drawings.

A scene is a coroutine decorated with @scene(...):

    suite     suite of scripts/run_bus_tests.py whose wrapper is simulated
    name      file name of the waveform
    title     heading drawn above the waveform
    rows      signals to draw (see ROW HELPERS below)
    generics  wrapper generics for this scene (scenes with the same suite and
              generics share one simulation)

AXION_WAVE_GROUP selects the scenes of one simulation, AXION_WAVE_JSON is the
file the time window of every scene is written to.
"""

import json
import os

import cocotb
from cocotb.triggers import FallingEdge

from axion_bus_tb import (
    AhbMaster, AhbOp, AhbSlave, ApbMaster, ApbSlave, AvalonMaster, AvalonSlave, AxiMaster, AxiSlave,
    HSIZE_WORD, ObiMaster, ObiSlave, WbMaster, WbSlave, now_ns, reset, start_clock,
)

SCENES = []


def scene(suite, name, title, rows, generics=()):
    def register(fn):
        SCENES.append(dict(suite=suite, name=name, title=title, rows=rows, generics=list(generics), fn=fn))
        return fn
    return register


def group_key(suite, generics):
    return suite + ('@' + ','.join(generics) if generics else '')


# ---------------------------------------------------------------------------
# ROW HELPERS
# A row is: 'signal'                      a single bit, or a bus that is always drawn
#           ('signal', ['qualifier'...])  a bus whose value only counts while
#                                         every qualifier is high (hatched otherwise)
#           '--- text'                    a group heading
# ---------------------------------------------------------------------------
def axi_w(p, label=None, strb=False):
    rows = [f'--- {label or p}: AXI4-Lite write',
            f'{p}_awvalid', f'{p}_awready', (f'{p}_awaddr', [f'{p}_awvalid']),
            f'{p}_wvalid', f'{p}_wready', (f'{p}_wdata', [f'{p}_wvalid'])]
    if strb:
        rows.append((f'{p}_wstrb', [f'{p}_wvalid']))
    return rows + [f'{p}_bvalid', f'{p}_bready', (f'{p}_bresp', [f'{p}_bvalid'])]


def axi_r(p, label=None):
    return [f'--- {label or p}: AXI4-Lite read',
            f'{p}_arvalid', f'{p}_arready', (f'{p}_araddr', [f'{p}_arvalid']),
            f'{p}_rvalid', f'{p}_rready', (f'{p}_rdata', [f'{p}_rvalid']), (f'{p}_rresp', [f'{p}_rvalid'])]


def apb(p, label=None, strb=False):
    rows = [f'--- {label or p}: APB', f'{p}_psel', f'{p}_penable', f'{p}_pwrite',
            (f'{p}_paddr', [f'{p}_psel']), (f'{p}_pwdata', [f'{p}_psel', f'{p}_pwrite'])]
    if strb:
        rows.append((f'{p}_pstrb', [f'{p}_psel', f'{p}_pwrite']))
    return rows + [f'{p}_pready', (f'{p}_prdata', [f'{p}_psel', f'{p}_penable', f'{p}_pready']), f'{p}_pslverr']


def ahb(p, label=None, up=False):
    return [f'--- {label or p}: AHB-Lite', f'{p}_htrans', (f'{p}_haddr', [f'{p}_htrans']), f'{p}_hwrite',
            (f'{p}_hsize', [f'{p}_htrans']), f'{p}_hwdata', f'{p}_hreadyout', f'{p}_hrdata', f'{p}_hresp']


def avalon(p, label=None):
    return [f'--- {label or p}: Avalon-MM', f'{p}_read', f'{p}_write',
            (f'{p}_address', [f'{p}_read']), (f'{p}_writedata', [f'{p}_write']), f'{p}_waitrequest',
            (f'{p}_readdata', [f'{p}_read']), f'{p}_response']


def wb(p, label=None, pipelined=False):
    rows = [f'--- {label or p}: Wishbone' + (' (pipelined)' if pipelined else ''), f'{p}_cyc', f'{p}_stb',
            f'{p}_we', (f'{p}_adr', [f'{p}_stb']), (f'{p}_wdat', [f'{p}_stb', f'{p}_we'])]
    if pipelined:
        rows.append(f'{p}_stall')
    return rows + [f'{p}_ack', (f'{p}_rdat', [f'{p}_ack']), f'{p}_err']


def obi(p, label=None):
    return [f'--- {label or p}: OBI', f'{p}_req', f'{p}_gnt', f'{p}_we', (f'{p}_addr', [f'{p}_req']),
            (f'{p}_wdata', [f'{p}_req', f'{p}_we']), f'{p}_rvalid', (f'{p}_rdata', [f'{p}_rvalid']), f'{p}_err']


# ---------------------------------------------------------------------------
# Scene helpers
# ---------------------------------------------------------------------------
def quiet(model):
    """No random values on signals that carry no information (they only distract in a drawing)."""
    model.garbage_idle = False
    model.garbage = lambda bits=32: 0
    return model


async def settle(dut, cycles=1):
    for _ in range(cycles):
        await FallingEdge(dut.i_clk)


# ---------------------------------------------------------------------------
# Bus bridges
# ---------------------------------------------------------------------------
@scene('axi_lite_to_apb', 'axi_to_apb_write', 'axion_axi_lite_to_apb: write, slave without wait states',
       axi_w('up', 'upstream') + apb('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(ApbSlave(dut, 'dn'))
    await m.write(0x1000, 0xCAFE0001)


@scene('axi_lite_to_apb', 'axi_to_apb_read', 'axion_axi_lite_to_apb: read, slave without wait states',
       axi_r('up', 'upstream') + apb('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    sl = quiet(ApbSlave(dut, 'dn'))
    sl.mem[0x1000] = 0xCAFE0001
    await m.read(0x1000)


@scene('axi_lite_to_apb', 'axi_to_apb_wait', 'axion_axi_lite_to_apb: write, slave with 3 wait states',
       axi_w('up', 'upstream') + apb('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(ApbSlave(dut, 'dn')).fixed_waits(3)
    await m.write(0x1004, 0x00000ABC)


@scene('axi_lite_to_apb', 'axi_to_apb_error', 'axion_axi_lite_to_apb: PSLVERR becomes SLVERR',
       axi_w('up', 'upstream') + apb('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(ApbSlave(dut, 'dn'))
    await m.write(0xE000, 0x000000FF)          # the slave model answers 0xE... with an error


@scene('axi_lite_to_apb', 'axi_to_apb_back_to_back', 'axion_axi_lite_to_apb: three writes back to back',
       axi_w('up', 'upstream') + apb('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(ApbSlave(dut, 'dn'))
    s = m.s

    async def channel(valid, ready, payloads):
        for payload in payloads:
            await m._send(0, valid, ready, payload)

    s.bready.value = 1
    aw = cocotb.start_soon(channel(s.awvalid, s.awready, [[(s.awaddr, 0x100 + 4 * i)] for i in range(3)]))
    w = cocotb.start_soon(channel(s.wvalid, s.wready, [[(s.wdata, 0xA0 + i)] for i in range(3)]))
    await aw
    await w
    await settle(dut, 6)
    s.bready.value = 0


@scene('apb_to_axi_lite', 'apb_to_axi_write_read', 'axion_apb_to_axi_lite: write, then read',
       apb('up', 'upstream') + axi_w('dn', 'downstream') + axi_r('dn', 'downstream'))
async def _(dut):
    m = ApbMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn'))
    await m.write(0x2000, 0x12345678)
    await m.read(0x2000)


@scene('ahb_lite_to_apb', 'ahb_to_apb_write_read', 'axion_ahb_lite_to_apb: write, then read',
       ahb('up', 'upstream') + apb('dn', 'downstream'))
async def _(dut):
    m = quiet(AhbMaster(dut, 'up'))
    quiet(ApbSlave(dut, 'dn'))
    await m.write(0x3000, 0xBEEF0003)
    await m.read(0x3000)


@scene('ahb_lite_to_axi_lite', 'ahb_to_axi_pipelined', 'axion_ahb_lite_to_axi_lite: two pipelined AHB-Lite transfers',
       ahb('up', 'upstream') + axi_w('dn', 'downstream') + axi_r('dn', 'downstream'))
async def _(dut):
    m = quiet(AhbMaster(dut, 'up'))
    quiet(AxiSlave(dut, 'dn'))
    await m.run([AhbOp('w', 0x4000, 0x44440000, HSIZE_WORD), AhbOp('r', 0x4000)])


@scene('axi_lite_to_ahb_lite', 'axi_to_ahb_write', 'axion_axi_lite_to_ahb_lite: write of a whole word',
       axi_w('up', 'upstream', strb=True) + ahb('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(AhbSlave(dut, 'dn'))
    await m.write(0x5000, 0x55AA55AA)


@scene('axi_lite_to_ahb_lite', 'axi_to_ahb_split_write',
       'axion_axi_lite_to_ahb_lite: WSTRB = 0111 becomes a halfword and a byte transfer',
       axi_w('up', 'upstream', strb=True) + ahb('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(AhbSlave(dut, 'dn'))
    await m.write(0x5004, 0x00332211, strb=0b0111)


@scene('apb_to_ahb_lite', 'apb_to_ahb_error', 'axion_apb_to_ahb_lite: the two-cycle ERROR response becomes PSLVERR',
       apb('up', 'upstream') + ahb('dn', 'downstream'))
async def _(dut):
    m = ApbMaster(dut, 'up')
    quiet(AhbSlave(dut, 'dn'))
    await m.read(0xE000)


@scene('bridge_chain', 'chain_write_read', 'Six bridges in series: one write and one read end to end',
       axi_w('up', 'first bridge, upstream') + axi_r('up', 'first bridge, upstream')
       + axi_w('dn', 'last bridge, downstream') + axi_r('dn', 'last bridge, downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn'))
    await m.write(0x6000, 0x66006600)
    await m.read(0x6000)


@scene('doc.adapter_view', 'adapter_req_rsp',
       'Inside axion_apb_to_axi_lite: the request/response bus between the two adapters',
       apb('up', 'upstream')
       + ['--- request / response bus', 'req_valid', 'rsp_ready', 'req_write', ('req_addr', ['req_valid']),
          ('req_wdata', ['req_valid', 'req_write']), 'rsp_done', 'rsp_err', ('rsp_rdata', ['rsp_done'])]
       + ['--- downstream: AXI4-Lite', 'dn_awvalid', 'dn_awready', 'dn_wvalid', 'dn_wready', 'dn_bvalid', 'dn_bready',
          'dn_arvalid', 'dn_arready', 'dn_rvalid', 'dn_rready', ('dn_rdata', ['dn_rvalid'])])
async def _(dut):
    m = ApbMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn'))
    await m.write(0x2000, 0x12345678)
    await m.read(0x2000)


@scene('axi_lite_to_avalon', 'axi_to_avalon_write_read',
       'axion_axi_lite_to_avalon: write and read, agent with 1 wait state',
       axi_w('up', 'upstream') + axi_r('up', 'upstream') + avalon('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(AvalonSlave(dut, 'dn')).fixed_waits(1)
    await m.write(0x1000, 0xCAFE0001)
    await m.read(0x1000)


@scene('avalon_to_axi_lite', 'avalon_to_axi_write_read',
       'axion_avalon_to_axi_lite: write and read; waitrequest drops for one cycle per transfer',
       avalon('up', 'upstream') + axi_w('dn', 'downstream') + axi_r('dn', 'downstream'))
async def _(dut):
    m = AvalonMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn'))
    await m.write(0x2000, 0x0000BEEF)
    await m.read(0x2000)


@scene('axi_lite_to_wishbone', 'axi_to_wb_write_read',
       'axion_axi_lite_to_wishbone: write and read, classic slave with 1 wait state',
       axi_w('up', 'upstream') + axi_r('up', 'upstream') + wb('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(WbSlave(dut, 'dn')).fixed_waits(1)
    await m.write(0x1000, 0xCAFE0002)
    await m.read(0x1000)


@scene('axi_lite_to_wishbone.pipelined', 'axi_to_wb_pipelined',
       'axion_axi_lite_to_wishbone (G_PIPELINED = true): slave stalls for 2 cycles',
       axi_w('up', 'upstream') + wb('dn', 'downstream', pipelined=True))
async def _(dut):
    m = AxiMaster(dut, 'up')
    sl = quiet(WbSlave(dut, 'dn'))
    sl.stall_fn = lambda: 2
    await m.write(0x1004, 0x00000ABC)


@scene('wishbone_to_axi_lite', 'wb_to_axi_write_read',
       'axion_wishbone_to_axi_lite: write and read from a classic master',
       wb('up', 'upstream') + axi_w('dn', 'downstream') + axi_r('dn', 'downstream'))
async def _(dut):
    m = WbMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn'))
    await m.write(0x3000, 0x0000F00D)
    await m.read(0x3000)


@scene('axi_lite_to_obi', 'axi_to_obi_write_read',
       'axion_axi_lite_to_obi: write and read, gnt one cycle late',
       axi_w('up', 'upstream') + axi_r('up', 'upstream') + obi('dn', 'downstream'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    sl = quiet(ObiSlave(dut, 'dn'))
    sl.stall_fn = lambda: 1
    await m.write(0x1000, 0xCAFE0003)
    await m.read(0x1000)


@scene('obi_to_axi_lite', 'obi_to_axi_write_read',
       'axion_obi_to_axi_lite: write and read from an OBI manager (e.g. a RISC-V core)',
       obi('up', 'upstream') + axi_w('dn', 'downstream') + axi_r('dn', 'downstream'))
async def _(dut):
    m = ObiMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn'))
    await m.write(0x4000, 0x00C0FFEE)
    await m.read(0x4000)


# ---------------------------------------------------------------------------
# Muxes
# ---------------------------------------------------------------------------
def mux_slaves(dut, cls):
    slaves = [quiet(cls(dut, f'dn{i}')) for i in range(4)]
    for i, sl in enumerate(slaves):
        sl.salt = 0x11111111 * (i + 1)
    return slaves


@scene('apb_mux', 'apb_mux_routing', 'axion_apb_mux: slave 0, slave 1, unmapped address',
       apb('up', 'upstream')
       + ['--- downstream', 'dn0_psel', 'dn0_penable', 'dn0_pready', 'dn1_psel', 'dn1_penable', 'dn1_pready',
          'dn2_psel'])
async def _(dut):
    m = ApbMaster(dut, 'up')
    slaves = mux_slaves(dut, ApbSlave)
    slaves[1].fixed_waits(1)
    await m.write(0x1000, 0x000000A0)
    await m.read(0x2000)
    await m.read(0x3000)                       # no slave is mapped here


@scene('ahb_lite_mux', 'ahb_mux_routing', 'axion_ahb_lite_mux: pipelined transfers to slave 0, slave 1 and an unmapped address',
       ahb('up', 'upstream')
       + ['--- downstream', 'dn0_hsel', 'dn0_hreadyout', 'dn1_hsel', 'dn1_hreadyout', 'dn2_hsel'])
async def _(dut):
    m = quiet(AhbMaster(dut, 'up'))
    slaves = mux_slaves(dut, AhbSlave)
    slaves[1].fixed_waits(1)
    await m.run([AhbOp('w', 0x1000, 0x000000A0), AhbOp('r', 0x2000), AhbOp('r', 0x3000), AhbOp('r', 0x1000)],
                on_error='continue')


# ---------------------------------------------------------------------------
# AXI4-Lite broadcast bridge (wrapper: 3 slaves)
# ---------------------------------------------------------------------------
def bcast_slaves(dut, owner_of):
    slaves = [quiet(AxiSlave(dut, f'dn{i}')) for i in range(3)]
    for i, sl in enumerate(slaves):
        sl.salt = 0x11111111 * (i + 1)
        sl.err_fn = lambda addr, write, i=i: owner_of(addr) != i
    return slaves


def bcast_rows(kind):
    names = ('awvalid', 'awready', 'wvalid', 'wready', 'bvalid', 'bready') if kind == 'w' else \
        ('arvalid', 'arready', 'rvalid', 'rready')
    resp = 'bresp' if kind == 'w' else 'rresp'
    rows = (axi_w if kind == 'w' else axi_r)('up', 'master port')
    for i in range(3):
        rows += [f'--- slave port {i}'] + [f'dn{i}_{n}' for n in names] + [(f'dn{i}_{resp}', [f'dn{i}_{resp[0]}valid'])]
    return rows


@scene('axi_lite_bridge', 'bridge_first_okay', 'axion_axi_lite_bridge: slave 1 answers OKAY, the others answer SLVERR',
       bcast_rows('w'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    bcast_slaves(dut, lambda addr: (addr >> 12) & 0xF)
    await m.write(0x1000, 0x000000B1)
    await settle(dut, 2)


@scene('axi_lite_bridge', 'bridge_drain', 'axion_axi_lite_bridge: early OKAY, slave 2 is slow - the next read waits for it',
       bcast_rows('r'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    slaves = bcast_slaves(dut, lambda addr: (addr >> 12) & 0xF)
    slaves[2].delays_fn = lambda: dict(aw=0, w=0, b=0, ar=0, r=7)
    await m.read(0x0000)
    slaves[2].delays_fn = lambda: dict(aw=0, w=0, b=0, ar=0, r=0)
    await m.read(0x1000)
    await settle(dut, 2)


@scene('axi_lite_bridge', 'bridge_all_error', 'axion_axi_lite_bridge: no slave owns the address - SLVERR after the last response',
       bcast_rows('r'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    slaves = bcast_slaves(dut, lambda addr: (addr >> 12) & 0xF)
    slaves[1].delays_fn = lambda: dict(aw=0, w=0, b=0, ar=1, r=3)
    await m.read(0x7000)
    await settle(dut, 2)


@scene('axi_lite_bridge', 'bridge_timeout', 'axion_axi_lite_bridge: nobody answers - SLVERR after 2**G_TIMEOUT_WIDTH = 8 cycles',
       bcast_rows('r'), generics=['G_NUM_SLAVES=3', 'G_TIMEOUT_WIDTH=3'])
async def _(dut):
    m = AxiMaster(dut, 'up')
    slaves = bcast_slaves(dut, lambda addr: (addr >> 12) & 0xF)
    for sl in slaves:
        sl.dead = {'r'}
    await m.read(0x0000)
    await settle(dut, 11)


@scene('axi_lite_bridge', 'bridge_given_up',
       'axion_axi_lite_bridge: slave 2 is given up, left out of the next read, and taken back when its response arrives',
       bcast_rows('r'), generics=['G_NUM_SLAVES=3', 'G_TIMEOUT_WIDTH=3'])
async def _(dut):
    m = AxiMaster(dut, 'up')
    slaves = bcast_slaves(dut, lambda addr: (addr >> 12) & 0xF)
    slaves[2].dead = {'r'}
    await m.read(0x0000)
    await settle(dut, 9)
    await m.read(0x0004)                   # slave 2 still owes a response: it gets no request
    await settle(dut, 1)
    slaves[2].dead = set()                 # the late response arrives and is discarded
    await settle(dut, 3)
    await m.read(0x0008)                   # slave 2 takes part again


# ---------------------------------------------------------------------------
# AXI4-Lite smart bridge (wrapper: slave 0 at 0x1000, slave 1 at 0x2000, ...)
# ---------------------------------------------------------------------------
def smart_rows(kind, ports=(0, 1)):
    names = ('awvalid', 'awready', 'wvalid', 'wready', 'bvalid', 'bready') if kind == 'w' else \
        ('arvalid', 'arready', 'rvalid', 'rready')
    rows = (axi_w if kind == 'w' else axi_r)('up', 'master port')
    for i in ports:
        rows += [f'--- slave port {i}'] + [f'dn{i}_{n}' for n in names]
        rows.append((f'dn{i}_awaddr', [f'dn{i}_awvalid']) if kind == 'w' else (f'dn{i}_araddr', [f'dn{i}_arvalid']))
    return rows


@scene('axi_lite_smart_bridge', 'smart_routing', 'axion_axi_lite_smart_bridge: writes to slave 0 (0x1000) and slave 1 (0x2000)',
       smart_rows('w'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    for i in range(4):
        quiet(AxiSlave(dut, f'dn{i}'))
    await m.write(0x1010, 0x000000A0)
    await m.write(0x2010, 0x000000A1)


@scene('axi_lite_smart_bridge', 'smart_unmapped', 'axion_axi_lite_smart_bridge: unmapped address - SLVERR, no slave is disturbed',
       smart_rows('r'))
async def _(dut):
    m = AxiMaster(dut, 'up')
    for i in range(4):
        quiet(AxiSlave(dut, f'dn{i}'))
    await m.read(0x3000)
    await m.read(0x1010)


@scene('axi_lite_smart_bridge', 'smart_timeout',
       'axion_axi_lite_smart_bridge: timeout (g_SLAVE_TIMEOUT = 8), late response discarded, then the next read',
       smart_rows('r'), generics=['G_SLAVE_TIMEOUT=8'])
async def _(dut):
    m = AxiMaster(dut, 'up')
    slaves = [quiet(AxiSlave(dut, f'dn{i}')) for i in range(4)]
    slaves[1].delays_fn = lambda: dict(aw=0, w=0, b=0, ar=0, r=11)
    await m.read(0x2010)
    await m.read(0x1010)
    await settle(dut, 2)


@scene('axi_lite_smart_bridge', 'smart_given_up',
       'axion_axi_lite_smart_bridge: slave 1 is given up; requests for it get SLVERR at once until its response arrives',
       smart_rows('r'), generics=['G_SLAVE_TIMEOUT=8'])
async def _(dut):
    m = AxiMaster(dut, 'up')
    slaves = [quiet(AxiSlave(dut, f'dn{i}')) for i in range(4)]
    slaves[1].dead = {'r'}
    await m.read(0x2010)                   # SLVERR after the timeout, given up after the second
    await settle(dut, 9)
    await m.read(0x2014)                   # the slave still owes a response: SLVERR at once
    await m.read(0x1010)                   # other slaves are served
    slaves[1].dead = set()                 # the late response arrives and is discarded
    await settle(dut, 3)
    await m.read(0x2018)                   # back in service


# ---------------------------------------------------------------------------
# AXI4-Lite filter and router (wrapper window: 0x0004_0000 .. 0x0004_FFFF)
# ---------------------------------------------------------------------------
@scene('axi_lite_filter.port', 'filter_pass_block', 'axion_axi_lite_filter: a write inside the window, then one outside',
       axi_w('up', 'upstream') + ['--- downstream', 'dn_awvalid', 'dn_awready', ('dn_awaddr', ['dn_awvalid']),
                                  'dn_wvalid', 'dn_wready', 'dn_bvalid', 'dn_bready'])
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn'))
    await m.write(0x00040010, 0x000000F1)
    await m.write(0x00050010, 0x000000F2)


@scene('axi_lite_filter.port', 'filter_read_during_write',
       'axion_axi_lite_filter: a read outside the window presented during a write inside it',
       axi_w('up', 'upstream') + axi_r('up', 'upstream')
       + ['--- downstream', 'dn_awvalid', 'dn_wvalid', 'dn_bvalid', 'dn_arvalid', 'dn_rvalid'])
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn')).fixed_waits(2)
    w = cocotb.start_soon(m.write(0x00040020, 0x000000F3))
    r = cocotb.start_soon(m.read(0x00090000, ar_delay=1))
    await w
    await r


@scene('axi_lite_router.port', 'router_offset', 'axion_axi_lite_router: G_BASE_ADDR = 0x0004_0000 is subtracted from the address',
       axi_w('up', 'upstream') + axi_r('up', 'upstream')
       + ['--- downstream', 'dn_awvalid', ('dn_awaddr', ['dn_awvalid']), 'dn_bvalid',
          'dn_arvalid', ('dn_araddr', ['dn_arvalid']), 'dn_rvalid'])
async def _(dut):
    m = AxiMaster(dut, 'up')
    quiet(AxiSlave(dut, 'dn'))
    await m.write(0x00040124, 0x000000F4)
    await m.read(0x00040124)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
M2S_NAMES = ('awaddr', 'awvalid', 'awprot', 'wdata', 'wstrb', 'wvalid', 'bready', 'araddr', 'arvalid', 'arprot',
             'rready', 'paddr', 'psel', 'penable', 'pwrite', 'pwdata', 'pstrb', 'pprot', 'haddr', 'htrans',
             'hwrite', 'hburst', 'hmastlock', 'hwdata')
S2M_NAMES = ('awready', 'wready', 'bresp', 'bvalid', 'arready', 'rdata', 'rresp', 'rvalid', 'prdata', 'pslverr',
             'hrdata', 'hresp')


def idle_inputs(dut):
    """Defined values on every wrapper input before the models of a scene exist."""
    for name in M2S_NAMES:
        if hasattr(dut, f'up_{name}'):
            getattr(dut, f'up_{name}').value = 0
    for prefix in ('dn', 'dn0', 'dn1', 'dn2', 'dn3'):
        for name in S2M_NAMES:
            if hasattr(dut, f'{prefix}_{name}'):
                getattr(dut, f'{prefix}_{name}').value = 0
        for name in ('pready', 'hreadyout'):
            if hasattr(dut, f'{prefix}_{name}'):
                getattr(dut, f'{prefix}_{name}').value = 1


@cocotb.test()
async def record_scenes(dut):
    """Runs the scenes of this simulation and writes their time windows."""
    group = os.environ['AXION_WAVE_GROUP']
    start_clock(dut)
    windows = {}
    for sc in SCENES:
        if group_key(sc['suite'], sc['generics']) != group:
            continue
        idle_inputs(dut)
        await reset(dut)
        t0 = now_ns()
        task = cocotb.start_soon(sc['fn'](dut))
        await task
        await settle(dut, 2)
        windows[sc['name']] = dict(t0=t0, t1=now_ns())
        # stop the models of this scene before the next one starts
        dut.i_rst_n.value = 0
        await settle(dut, 2)
        for comp in list(_COMPONENTS):
            comp._task.cancel()
        _COMPONENTS.clear()
    with open(os.environ['AXION_WAVE_JSON'], 'w') as f:
        json.dump(windows, f, indent=1)


# slave models keep running until they are cancelled: track the ones a scene creates
_COMPONENTS = []
for _cls in (ApbSlave, AxiSlave, AhbSlave):
    _orig = _cls.__init__

    def _init(self, *args, _orig=_orig, **kw):
        _orig(self, *args, **kw)
        _COMPONENTS.append(self)
    _cls.__init__ = _init
