#!/usr/bin/env python3
"""
Generates the flat-port VHDL wrappers used by the bus cocotb testbenches.

cocotb drives plain std_logic ports, the modules under test use the record
types of axion_common_pkg. The wrappers are purely mechanical, so they are
generated:

    python3 tb/bus/gen_wrappers.py        # rewrites tb/bus/*_wrap.vhd and tb/axion_axi_lite_bridge_wrap.vhd

The generated files are committed; re-run this script after changing a
record type or a module port list.
"""

import pathlib

HERE = pathlib.Path(__file__).resolve().parent

# record field lists: (name, width or None for std_logic)
M2S = {
    'axi': [('awaddr', 32), ('awvalid', None), ('awprot', 3), ('wdata', 32), ('wstrb', 4),
            ('wvalid', None), ('bready', None), ('araddr', 32), ('arvalid', None),
            ('arprot', 3), ('rready', None)],
    'apb': [('paddr', 32), ('psel', None), ('penable', None), ('pwrite', None),
            ('pwdata', 32), ('pstrb', 4), ('pprot', 3)],
    'ahb': [('hsel', None), ('haddr', 32), ('htrans', 2), ('hwrite', None), ('hsize', 3),
            ('hburst', 3), ('hprot', 4), ('hmastlock', None), ('hwdata', 32), ('hready', None)],
    'avalon': [('address', 32), ('read', None), ('write', None), ('writedata', 32), ('byteenable', 4)],
    'wb': [('cyc', None), ('stb', None), ('we', None), ('adr', 32), ('wdat', 32), ('sel', 4)],
    'obi': [('req', None), ('addr', 32), ('we', None), ('be', 4), ('wdata', 32)],
}
S2M = {
    'axi': [('awready', None), ('wready', None), ('bresp', 2), ('bvalid', None),
            ('arready', None), ('rdata', 32), ('rresp', 2), ('rvalid', None)],
    'apb': [('prdata', 32), ('pready', None), ('pslverr', None)],
    'ahb': [('hrdata', 32), ('hreadyout', None), ('hresp', None)],
    'avalon': [('readdata', 32), ('waitrequest', None), ('response', 2)],
    'wb': [('rdat', 32), ('ack', None), ('err', None), ('stall', None)],
    'obi': [('gnt', None), ('rvalid', None), ('rdata', 32), ('err', None)],
}
REC = {'axi': 'axi_lite', 'apb': 'apb', 'ahb': 'ahb_lite', 'avalon': 'avalon', 'wb': 'wb', 'obi': 'obi'}

HEADER = '''--------------------------------------------------------------------------------
-- {title}
--
{desc}
--
-- GENERATED FILE - do not edit. Source: tb/bus/gen_wrappers.py
--
-- Copyright (c) 2024 Bugra Tufan
-- MIT License
--------------------------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

library axion_common;
use axion_common.axion_common_pkg.all;

'''


def vtype(width):
    return 'std_logic' if width is None else f'std_logic_vector({width - 1} downto 0)'


def up_ports(bus, prefix):
    """Flat ports of a slave-style interface (testbench is the master)."""
    out = []
    for name, width in M2S[bus]:
        if bus == 'ahb' and name == 'hready':
            # the wrapper closes the HREADY loop; the testbench can force it low
            out.append((f'{prefix}_hready_in', 'in', width))
        else:
            out.append((f'{prefix}_{name}', 'in', width))
    for name, width in S2M[bus]:
        out.append((f'{prefix}_{name}', 'out', width))
    return out


def dn_ports(bus, prefix):
    """Flat ports of a master-style interface (testbench is the slave)."""
    out = [(f'{prefix}_{name}', 'out', width) for name, width in M2S[bus]]
    out += [(f'{prefix}_{name}', 'in', width) for name, width in S2M[bus]]
    return out


def up_assigns(bus, prefix, m2s, s2m):
    lines = []
    for name, _ in M2S[bus]:
        if bus == 'ahb' and name == 'hready':
            lines.append(f'{m2s}.hready <= {s2m}.hreadyout and {prefix}_hready_in;')
        else:
            lines.append(f'{m2s}.{name} <= {prefix}_{name};')
    for name, _ in S2M[bus]:
        lines.append(f'{prefix}_{name} <= {s2m}.{name};')
    return lines


def dn_assigns(bus, prefix, m2s, s2m):
    lines = [f'{prefix}_{name} <= {m2s}.{name};' for name, _ in M2S[bus]]
    lines += [f'{s2m}.{name} <= {prefix}_{name};' for name, _ in S2M[bus]]
    return lines


def entity(name, generics, ports):
    text = f'entity {name} is\n'
    if generics:
        text += '    generic (\n' + ';\n'.join(f'        {g}' for g in generics) + '\n    );\n'
    width = max(len(p[0]) for p in ports)
    plines = [f'        {n.ljust(width)} : {d.ljust(3)} {vtype(w)}' for n, d, w in ports]
    text += '    port (\n' + ';\n'.join(plines) + '\n    );\n'
    text += f'end entity {name};\n\n'
    return text


def indent(lines, n=4):
    return ''.join(' ' * n + line + '\n' for line in lines)


def comment(text):
    return '\n'.join(('-- ' + line).rstrip() for line in text.strip('\n').split('\n'))


# ---------------------------------------------------------------------------
# One wrapper per bridge
# ---------------------------------------------------------------------------
BRIDGES = {
    # entity name                   up     dn     generics (wrapper generic -> DUT generic)
    'axion_axi_lite_to_apb':        ('axi', 'apb', ['G_REJECT_PARTIAL_WRITES']),
    'axion_axi_lite_to_ahb_lite':   ('axi', 'ahb', []),
    'axion_apb_to_axi_lite':        ('apb', 'axi', ['G_USE_PSTRB']),
    'axion_apb_to_ahb_lite':        ('apb', 'ahb', ['G_USE_PSTRB']),
    'axion_ahb_lite_to_apb':        ('ahb', 'apb', ['G_REJECT_PARTIAL_WRITES']),
    'axion_ahb_lite_to_axi_lite':   ('ahb', 'axi', []),
    'axion_axi_lite_to_avalon':     ('axi', 'avalon', []),
    'axion_axi_lite_to_wishbone':   ('axi', 'wb', ['G_PIPELINED']),
    'axion_axi_lite_to_obi':        ('axi', 'obi', []),
    'axion_avalon_to_axi_lite':     ('avalon', 'axi', []),
    'axion_wishbone_to_axi_lite':   ('wb', 'axi', ['G_PIPELINED']),
    'axion_obi_to_axi_lite':        ('obi', 'axi', []),
}
GENERIC_DEFAULT = {'G_REJECT_PARTIAL_WRITES': 'false', 'G_USE_PSTRB': 'true', 'G_PIPELINED': 'false'}


def gen_bridge(dut, up, dn, generics):
    name = dut + '_wrap'
    ports = [('i_clk', 'in', None), ('i_rst_n', 'in', None)]
    ports += up_ports(up, 'up') + dn_ports(dn, 'dn')
    text = HEADER.format(
        title=f'{dut} cocotb wrapper',
        desc=comment(f'Exposes the upstream ({up.upper()}) and downstream ({dn.upper()}) record ports '
                     f'of\n{dut} as flat signals.\n'
                     + ('The upstream HREADY is the looped-back HREADYOUT gated with up_hready_in.'
                        if up == 'ahb' else '')))
    text += entity(name, [f'{g} : boolean := {GENERIC_DEFAULT[g]}' for g in generics], ports)
    text += f'architecture rtl of {name} is\n\n'
    text += f'    signal up_m2s : t_{REC[up]}_m2s;\n    signal up_s2m : t_{REC[up]}_s2m;\n'
    text += f'    signal dn_m2s : t_{REC[dn]}_m2s;\n    signal dn_s2m : t_{REC[dn]}_s2m;\n\nbegin\n\n'
    text += indent(up_assigns(up, 'up', 'up_m2s', 'up_s2m')) + '\n'
    text += indent(dn_assigns(dn, 'dn', 'dn_m2s', 'dn_s2m')) + '\n'
    text += f'    u_dut : entity axion_common.{dut}\n'
    if generics:
        text += '        generic map (\n' + ',\n'.join(f'            {g} => {g}' for g in generics) + '\n        )\n'
    text += ('        port map (\n            i_clk   => i_clk,\n            i_rst_n => i_rst_n,\n'
             '            UP_M2S  => up_m2s,\n            UP_S2M  => up_s2m,\n'
             '            DN_M2S  => dn_m2s,\n            DN_S2M  => dn_s2m\n        );\n\n')
    text += 'end architecture rtl;\n'
    (HERE / f'{name}.vhd').write_text(text)


# ---------------------------------------------------------------------------
# Mux wrappers (3 slaves)
# ---------------------------------------------------------------------------
MUX_MAP = '''        generic map (
            -- slave 0: 0x0000_1000 .. 0x0000_1FFF
            -- slave 1: 0x0000_2000 .. 0x0000_20FF
            -- slave 2: 0x8000_0000 .. 0xFFFF_FFFF, overlapped by slave 3
            -- slave 3: 0x8000_0000 .. 0x8000_000F (never wins: slave 2 has priority)
            G_BASE_ADDRS    => (0 => x"00001000", 1 => x"00002000", 2 => x"80000000", 3 => x"80000000"),
            G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"000000FF", 2 => x"7FFFFFFF", 3 => x"0000000F"),
            G_SUBTRACT_BASE => G_SUBTRACT_BASE
        )
'''
MUX_SLAVES = 4


def gen_mux(dut, bus, clocked):
    name = dut + '_wrap'
    ports = [('i_clk', 'in', None), ('i_rst_n', 'in', None)]
    ports += up_ports(bus, 'up')
    for i in range(MUX_SLAVES):
        ports += dn_ports(bus, f'dn{i}')
    text = HEADER.format(
        title=f'{dut} cocotb wrapper',
        desc=comment(f'Exposes the upstream port and {MUX_SLAVES} downstream ports of {dut} as flat\n'
                     'signals (up_*, dn0_* .. dn3_*). See the generic map for the address map.'))
    text += entity(name, ['G_SUBTRACT_BASE : boolean := false'], ports)
    text += f'architecture rtl of {name} is\n\n'
    text += f'    signal up_m2s : t_{REC[bus]}_m2s;\n    signal up_s2m : t_{REC[bus]}_s2m;\n'
    text += f'    signal dn_m2s : t_{REC[bus]}_m2s_array(0 to {MUX_SLAVES - 1});\n'
    text += f'    signal dn_s2m : t_{REC[bus]}_s2m_array(0 to {MUX_SLAVES - 1});\n\nbegin\n\n'
    text += indent(up_assigns(bus, 'up', 'up_m2s', 'up_s2m')) + '\n'
    for i in range(MUX_SLAVES):
        text += indent(dn_assigns(bus, f'dn{i}', f'dn_m2s({i})', f'dn_s2m({i})')) + '\n'
    text += f'    u_dut : entity axion_common.{dut}\n' + MUX_MAP + '        port map (\n'
    if clocked:
        text += '            i_clk      => i_clk,\n            i_rst_n    => i_rst_n,\n'
    text += ('            UP_M2S     => up_m2s,\n            UP_S2M     => up_s2m,\n'
             '            DN_ARR_M2S => dn_m2s,\n            DN_ARR_S2M => dn_s2m\n        );\n\n')
    text += 'end architecture rtl;\n'
    (HERE / f'{name}.vhd').write_text(text)


# ---------------------------------------------------------------------------
# Chain wrapper: every bridge in series
# ---------------------------------------------------------------------------
CHAIN = ['axion_axi_lite_to_apb', 'axion_apb_to_ahb_lite', 'axion_ahb_lite_to_axi_lite',
         'axion_axi_lite_to_ahb_lite', 'axion_ahb_lite_to_apb', 'axion_apb_to_axi_lite']


def gen_chain():
    name = 'axion_bus_chain_wrap'
    ports = [('i_clk', 'in', None), ('i_rst_n', 'in', None)]
    ports += up_ports('axi', 'up') + dn_ports('axi', 'dn')
    text = HEADER.format(
        title='Bus bridge chain cocotb wrapper',
        desc=comment('All six bus bridges in series between an AXI4-Lite master and an AXI4-Lite\n'
                     'slave:\n\n  up (AXI4-Lite) -> ' + '\n                 -> '.join(CHAIN)
                     + ' -> dn (AXI4-Lite)\n\nWhatever the testbench does on the upstream port '
                     'has to arrive unchanged on the\ndownstream port.'))
    text += entity(name, [], ports)
    text += f'architecture rtl of {name} is\n\n'
    stages = [BRIDGES[d][0] for d in CHAIN] + ['axi']
    for i, bus in enumerate(stages):
        text += f'    signal s{i}_m2s : t_{REC[bus]}_m2s;\n    signal s{i}_s2m : t_{REC[bus]}_s2m;\n'
    text += '\nbegin\n\n'
    text += indent(up_assigns('axi', 'up', 's0_m2s', 's0_s2m')) + '\n'
    text += indent(dn_assigns('axi', 'dn', f's{len(CHAIN)}_m2s', f's{len(CHAIN)}_s2m')) + '\n'
    for i, dut in enumerate(CHAIN):
        text += (f'    u_bridge_{i} : entity axion_common.{dut}\n        port map (\n'
                 '            i_clk   => i_clk,\n            i_rst_n => i_rst_n,\n'
                 f'            UP_M2S  => s{i}_m2s,\n            UP_S2M  => s{i}_s2m,\n'
                 f'            DN_M2S  => s{i + 1}_m2s,\n            DN_S2M  => s{i + 1}_s2m\n        );\n\n')
    text += 'end architecture rtl;\n'
    (HERE / f'{name}.vhd').write_text(text)


# ---------------------------------------------------------------------------
# Bus system wrapper: bridges, muxes and generated register blocks together
# ---------------------------------------------------------------------------
SYSTEM_DESC = """
A small SoC-style bus system built only from axion-common modules and
register blocks generated by Axion-HDL:

  up (AXI4-Lite master, driven by the testbench)
   |
   axion_axi_lite_to_ahb_lite
   |
   axion_ahb_lite_mux
   |-- 0x0000_0000 .. 0x0000_0FFF  bus_system_ahb_reg  (generated, AHB-Lite)
   |-- 0x0001_0000 .. 0x0001_FFFF  axion_ahb_lite_to_apb
   |                                |
   |                                axion_apb_mux (G_SUBTRACT_BASE = true)
   |                                |-- 0x0001_0000 .. 0x0001_0FFF  bus_system_apb_reg (generated, APB4,
   |                                |                               ADDR_DECODE_WIDTH = 12)
   |                                `-- 0x0001_4000 .. 0x0001_4FFF  axion_apb_to_axi_lite
   |                                                                 -> axi_test_axion_reg (generated, AXI4-Lite)
   `-- 0x8000_0000 .. 0x8000_FFFF  axion_ahb_lite_to_axi_lite -> dn (AXI4-Lite slave, testbench)

The generated register blocks come from tb/bus/bus_system_*.yaml.
"""

SYSTEM_BODY = """
    ---------------------------------------------------------------------------
    -- AXI4-Lite -> AHB-Lite
    ---------------------------------------------------------------------------
    u_axi_to_ahb : entity axion_common.axion_axi_lite_to_ahb_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => up_m2s,
            UP_S2M  => up_s2m,
            DN_M2S  => ahb_m2s,
            DN_S2M  => ahb_s2m
        );

    u_ahb_mux : entity axion_common.axion_ahb_lite_mux
        generic map (
            G_BASE_ADDRS  => (0 => x"00000000", 1 => x"00010000", 2 => x"80000000"),
            G_ADDR_RANGES => (0 => x"00000FFF", 1 => x"0000FFFF", 2 => x"0000FFFF")
        )
        port map (
            i_clk      => i_clk,
            i_rst_n    => i_rst_n,
            UP_M2S     => ahb_m2s,
            UP_S2M     => ahb_s2m,
            DN_ARR_M2S => ahb_arr_m2s,
            DN_ARR_S2M => ahb_arr_s2m
        );

    ---------------------------------------------------------------------------
    -- AHB slave 0: generated AHB-Lite register block
    ---------------------------------------------------------------------------
    u_ahb_reg : entity work.bus_system_ahb_reg_axion_reg
        generic map (
            BASE_ADDR => x"00000000"
        )
        port map (
            ahb_hclk          => i_clk,
            ahb_hresetn       => i_rst_n,
            ahb_hsel          => ahb_arr_m2s(0).hsel,
            ahb_haddr         => ahb_arr_m2s(0).haddr,
            ahb_htrans        => ahb_arr_m2s(0).htrans,
            ahb_hwrite        => ahb_arr_m2s(0).hwrite,
            ahb_hsize         => ahb_arr_m2s(0).hsize,
            ahb_hburst        => ahb_arr_m2s(0).hburst,
            ahb_hprot         => ahb_arr_m2s(0).hprot,
            ahb_hwdata        => ahb_arr_m2s(0).hwdata,
            ahb_hready        => ahb_arr_m2s(0).hready,
            ahb_hreadyout     => ahb_arr_s2m(0).hreadyout,
            ahb_hrdata        => ahb_arr_s2m(0).hrdata,
            ahb_hresp         => ahb_arr_s2m(0).hresp,
            id                => ahb_id,
            ctrl              => ahb_ctrl,
            ctrl_wr_strobe    => ahb_ctrl_wr_strobe,
            status            => ahb_status,
            status_rd_strobe  => ahb_status_rd_strobe,
            scratch           => ahb_scratch,
            command           => ahb_command,
            command_wr_strobe => ahb_command_wr_strobe
        );

    ---------------------------------------------------------------------------
    -- AHB slave 1: APB subsystem
    ---------------------------------------------------------------------------
    u_ahb_to_apb : entity axion_common.axion_ahb_lite_to_apb
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => ahb_arr_m2s(1),
            UP_S2M  => ahb_arr_s2m(1),
            DN_M2S  => apb_m2s,
            DN_S2M  => apb_s2m
        );

    u_apb_mux : entity axion_common.axion_apb_mux
        generic map (
            G_BASE_ADDRS    => (0 => x"00010000", 1 => x"00014000"),
            G_ADDR_RANGES   => (0 => x"00000FFF", 1 => x"00000FFF"),
            G_SUBTRACT_BASE => true
        )
        port map (
            UP_M2S     => apb_m2s,
            UP_S2M     => apb_s2m,
            DN_ARR_M2S => apb_arr_m2s,
            DN_ARR_S2M => apb_arr_s2m
        );

    u_apb_reg : entity work.bus_system_apb_reg_axion_reg
        generic map (
            BASE_ADDR         => x"00010000",
            ADDR_DECODE_WIDTH => 12
        )
        port map (
            apb_pclk          => i_clk,
            apb_presetn       => i_rst_n,
            apb_paddr         => apb_arr_m2s(0).paddr,
            apb_psel          => apb_arr_m2s(0).psel,
            apb_penable       => apb_arr_m2s(0).penable,
            apb_pwrite        => apb_arr_m2s(0).pwrite,
            apb_pwdata        => apb_arr_m2s(0).pwdata,
            apb_pstrb         => apb_arr_m2s(0).pstrb,
            apb_pprot         => apb_arr_m2s(0).pprot,
            apb_prdata        => apb_arr_s2m(0).prdata,
            apb_pready        => apb_arr_s2m(0).pready,
            apb_pslverr       => apb_arr_s2m(0).pslverr,
            id                => apb_id,
            ctrl              => apb_ctrl,
            ctrl_wr_strobe    => apb_ctrl_wr_strobe,
            status            => apb_status,
            status_rd_strobe  => apb_status_rd_strobe,
            scratch           => apb_scratch,
            command           => apb_command,
            command_wr_strobe => apb_command_wr_strobe
        );

    u_apb_to_axi : entity axion_common.axion_apb_to_axi_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => apb_arr_m2s(1),
            UP_S2M  => apb_arr_s2m(1),
            DN_M2S  => reg_axi_m2s,
            DN_S2M  => reg_axi_s2m
        );

    -- sees addresses relative to 0x0001_4000
    u_axi_reg : entity axion_common.axi_test_axion_reg
        generic map (
            BASE_ADDR => x"00000000"
        )
        port map (
            axi_aclk    => i_clk,
            axi_aresetn => i_rst_n,
            axi_m2s     => reg_axi_m2s,
            axi_s2m     => reg_axi_s2m,
            version     => axi_version,
            val         => axi_val
        );

    ---------------------------------------------------------------------------
    -- AHB slave 2: external AXI4-Lite slave
    ---------------------------------------------------------------------------
    u_ahb_to_axi : entity axion_common.axion_ahb_lite_to_axi_lite
        port map (
            i_clk   => i_clk,
            i_rst_n => i_rst_n,
            UP_M2S  => ahb_arr_m2s(2),
            UP_S2M  => ahb_arr_s2m(2),
            DN_M2S  => dn_m2s,
            DN_S2M  => dn_s2m
        );

"""


def gen_system():
    name = 'axion_bus_system_wrap'
    ports = [('i_clk', 'in', None), ('i_rst_n', 'in', None)]
    ports += up_ports('axi', 'up') + dn_ports('axi', 'dn')
    for blk in ('ahb', 'apb'):
        ports += [(f'{blk}_id', 'in', 32), (f'{blk}_ctrl', 'out', 32),
                  (f'{blk}_ctrl_wr_strobe', 'out', None), (f'{blk}_status', 'in', 16),
                  (f'{blk}_status_rd_strobe', 'out', None), (f'{blk}_scratch', 'out', 32),
                  (f'{blk}_command', 'out', 8), (f'{blk}_command_wr_strobe', 'out', None)]
    ports += [('axi_version', 'out', 32), ('axi_val', 'out', 32)]
    text = HEADER.format(title='Bus system cocotb wrapper', desc=comment(SYSTEM_DESC))
    text += entity(name, [], ports)
    text += f'architecture rtl of {name} is\n\n'
    text += ('    signal up_m2s      : t_axi_lite_m2s;\n    signal up_s2m      : t_axi_lite_s2m;\n'
             '    signal dn_m2s      : t_axi_lite_m2s;\n    signal dn_s2m      : t_axi_lite_s2m;\n'
             '    signal ahb_m2s     : t_ahb_lite_m2s;\n    signal ahb_s2m     : t_ahb_lite_s2m;\n'
             '    signal ahb_arr_m2s : t_ahb_lite_m2s_array(0 to 2);\n'
             '    signal ahb_arr_s2m : t_ahb_lite_s2m_array(0 to 2);\n'
             '    signal apb_m2s     : t_apb_m2s;\n    signal apb_s2m     : t_apb_s2m;\n'
             '    signal apb_arr_m2s : t_apb_m2s_array(0 to 1);\n'
             '    signal apb_arr_s2m : t_apb_s2m_array(0 to 1);\n'
             '    signal reg_axi_m2s : t_axi_lite_m2s;\n    signal reg_axi_s2m : t_axi_lite_s2m;\n\nbegin\n\n')
    text += indent(up_assigns('axi', 'up', 'up_m2s', 'up_s2m')) + '\n'
    text += indent(dn_assigns('axi', 'dn', 'dn_m2s', 'dn_s2m'))
    text += SYSTEM_BODY
    text += 'end architecture rtl;\n'
    (HERE / f'{name}.vhd').write_text(text)


# ---------------------------------------------------------------------------
# AXI4-Lite smart bridge wrapper (4 slaves, same address map as the muxes)
# ---------------------------------------------------------------------------
def gen_smart_bridge():
    dut = 'axion_axi_lite_smart_bridge'
    name = dut + '_wrap'
    ports = [('i_clk', 'in', None), ('i_rst_n', 'in', None)]
    ports += up_ports('axi', 'up')
    for i in range(MUX_SLAVES):
        ports += dn_ports('axi', f'dn{i}')
    text = HEADER.format(
        title=f'{dut} cocotb wrapper',
        desc=comment(f'Exposes the master port and {MUX_SLAVES} slave ports of {dut} as flat signals\n'
                     '(up_*, dn0_* .. dn3_*). See the generic map for the address map.'))
    text += entity(name, ['G_SLAVE_TIMEOUT : positive := 64'], ports)
    text += f'architecture rtl of {name} is\n\n'
    text += '    signal up_m2s : t_axi_lite_m2s;\n    signal up_s2m : t_axi_lite_s2m;\n'
    text += f'    signal dn_m2s : t_axi_lite_m2s_array(0 to {MUX_SLAVES - 1});\n'
    text += f'    signal dn_s2m : t_axi_lite_s2m_array(0 to {MUX_SLAVES - 1});\n\nbegin\n\n'
    text += indent(up_assigns('axi', 'up', 'up_m2s', 'up_s2m')) + '\n'
    for i in range(MUX_SLAVES):
        text += indent(dn_assigns('axi', f'dn{i}', f'dn_m2s({i})', f'dn_s2m({i})')) + '\n'
    text += f'    u_dut : entity axion_common.{dut}\n'
    text += MUX_MAP.replace('            G_SUBTRACT_BASE => G_SUBTRACT_BASE\n',
                            '            g_SLAVE_TIMEOUT => G_SLAVE_TIMEOUT\n')
    text += ('        port map (\n            i_clk         => i_clk,\n            i_rst_n       => i_rst_n,\n'
             '            M_AXI_M2S     => up_m2s,\n            M_AXI_S2M     => up_s2m,\n'
             '            S_AXI_ARR_M2S => dn_m2s,\n            S_AXI_ARR_S2M => dn_s2m\n        );\n\n')
    text += 'end architecture rtl;\n'
    (HERE / f'{name}.vhd').write_text(text)


# ---------------------------------------------------------------------------
# AXI4-Lite filter and router wrappers with the downstream port exposed
# ---------------------------------------------------------------------------
def gen_window(kind):
    dut = f'axion_axi_lite_{kind}'
    name = dut + '_port_wrap'
    ports = [('i_clk', 'in', None), ('i_rst_n', 'in', None)]
    ports += up_ports('axi', 'up') + dn_ports('axi', 'dn')
    text = HEADER.format(
        title=f'{dut} cocotb wrapper (downstream port exposed)',
        desc=comment(f'Exposes both record ports of {dut} as flat signals (up_*, dn_*).\n'
                     'Window: 0x0004_0000 .. 0x0004_FFFF, or 0xFFFF_0000 .. 0xFFFF_FFFF with G_TOP\n'
                     '(the last addresses of the address space).'))
    text += entity(name, ['G_TOP : boolean := false'], ports)
    text += f'architecture rtl of {name} is\n\n'
    text += ('    function f_begin return std_logic_vector is\n    begin\n        if G_TOP then\n'
             '            return x"FFFF0000";\n        end if;\n        return x"00040000";\n    end function;\n\n'
             '    function f_end return std_logic_vector is\n    begin\n        if G_TOP then\n'
             '            return x"FFFFFFFF";\n        end if;\n        return x"0004FFFF";\n    end function;\n\n')
    text += '    signal up_m2s : t_axi_lite_m2s;\n    signal up_s2m : t_axi_lite_s2m;\n'
    text += '    signal dn_m2s : t_axi_lite_m2s;\n    signal dn_s2m : t_axi_lite_s2m;\n\nbegin\n\n'
    text += indent(up_assigns('axi', 'up', 'up_m2s', 'up_s2m')) + '\n'
    text += indent(dn_assigns('axi', 'dn', 'dn_m2s', 'dn_s2m')) + '\n'
    text += f'    u_dut : entity axion_common.{dut}\n        generic map (\n'
    if kind == 'filter':
        text += '            G_ADDR_BEGIN => f_begin,\n            G_ADDR_END   => f_end\n'
    else:
        text += '            G_BASE_ADDR  => f_begin,\n            G_ADDR_RANGE => x"0000FFFF"\n'
    text += ('        )\n        port map (\n            i_clk   => i_clk,\n            i_rst_n => i_rst_n,\n'
             '            UP_M2S  => up_m2s,\n            UP_S2M  => up_s2m,\n'
             '            DN_M2S  => dn_m2s,\n            DN_S2M  => dn_s2m\n        );\n\n')
    text += 'end architecture rtl;\n'
    (HERE / f'{name}.vhd').write_text(text)


# ---------------------------------------------------------------------------
# Documentation only: axion_apb_to_axi_lite built from its two adapters, with
# the request/response bus between them visible (scripts/gen_waveforms.py)
# ---------------------------------------------------------------------------
def gen_adapter_view():
    name = 'doc_adapter_view_wrap'
    ports = [('i_clk', 'in', None), ('i_rst_n', 'in', None)]
    ports += up_ports('apb', 'up') + dn_ports('axi', 'dn')
    ports += [('req_valid', 'out', None), ('req_write', 'out', None), ('req_addr', 'out', 32),
              ('req_wdata', 'out', 32), ('req_strb', 'out', 4), ('rsp_ready', 'out', None),
              ('rsp_done', 'out', None), ('rsp_err', 'out', None), ('rsp_rdata', 'out', 32)]
    text = HEADER.format(
        title='Adapter view (documentation waveforms)',
        desc=comment('axion_apb_slave_if and axion_axi_lite_master_if connected the way axion_apb_to_axi_lite\n'
                     'connects them, with the request/response bus between them brought out as ports.'))
    text += entity(name, [], ports)
    text += f'architecture rtl of {name} is\n\n'
    text += '    signal up_m2s : t_apb_m2s;\n    signal up_s2m : t_apb_s2m;\n'
    text += '    signal dn_m2s : t_axi_lite_m2s;\n    signal dn_s2m : t_axi_lite_s2m;\n'
    text += '    signal req    : t_axion_req;\n    signal rsp    : t_axion_rsp;\n\nbegin\n\n'
    text += indent(up_assigns('apb', 'up', 'up_m2s', 'up_s2m')) + '\n'
    text += indent(dn_assigns('axi', 'dn', 'dn_m2s', 'dn_s2m')) + '\n'
    text += indent(['req_valid <= req.valid;', 'req_write <= req.write;', 'req_addr <= req.addr;',
                    'req_wdata <= req.wdata;', 'req_strb <= req.strb;', 'rsp_ready <= rsp.ready;',
                    'rsp_done <= rsp.done;', 'rsp_err <= rsp.err;', 'rsp_rdata <= rsp.rdata;']) + '\n'
    text += ('    u_slave_if : entity axion_common.axion_apb_slave_if\n'
             '        port map (\n            i_clk   => i_clk,\n            i_rst_n => i_rst_n,\n'
             '            APB_M2S => up_m2s,\n            APB_S2M => up_s2m,\n'
             '            REQ     => req,\n            RSP     => rsp\n        );\n\n'
             '    u_master_if : entity axion_common.axion_axi_lite_master_if\n'
             '        port map (\n            i_clk   => i_clk,\n            i_rst_n => i_rst_n,\n'
             '            REQ     => req,\n            RSP     => rsp,\n'
             '            AXI_M2S => dn_m2s,\n            AXI_S2M => dn_s2m\n        );\n\n')
    text += 'end architecture rtl;\n'
    (HERE / f'{name}.vhd').write_text(text)


# ---------------------------------------------------------------------------
# AXI4-Lite broadcast bridge wrapper (1 to 3 slaves), written to tb/
# ---------------------------------------------------------------------------
BCAST_SLAVES = 3


def gen_broadcast_bridge():
    dut = 'axion_axi_lite_bridge'
    name = dut + '_wrap'
    ports = [('i_clk', 'in', None), ('i_rst_n', 'in', None)]
    ports += up_ports('axi', 'up')
    for i in range(BCAST_SLAVES):
        ports += dn_ports('axi', f'dn{i}')
    text = HEADER.format(
        title=f'{dut} cocotb wrapper',
        desc=comment(f'Exposes the master port and up to {BCAST_SLAVES} slave ports of {dut} as flat signals\n'
                     '(up_*, dn0_* .. dn2_*). G_NUM_SLAVES selects how many slave ports the bridge has;\n'
                     'the flat ports of the others stay idle.'))
    text += entity(name, ['G_NUM_SLAVES    : positive range 1 to 3 := 3', 'G_TIMEOUT_WIDTH : positive := 6'], ports)
    text += f'architecture rtl of {name} is\n\n'
    text += '    signal up_m2s : t_axi_lite_m2s;\n    signal up_s2m : t_axi_lite_s2m;\n'
    text += (f'    signal dn_m2s : t_axi_lite_m2s_array(0 to {BCAST_SLAVES - 1}) := '
             '(others => C_AXI_LITE_M2S_INIT);\n')
    text += f'    signal dn_s2m : t_axi_lite_s2m_array(0 to {BCAST_SLAVES - 1});\n\nbegin\n\n'
    text += indent(up_assigns('axi', 'up', 'up_m2s', 'up_s2m')) + '\n'
    for i in range(BCAST_SLAVES):
        text += indent(dn_assigns('axi', f'dn{i}', f'dn_m2s({i})', f'dn_s2m({i})')) + '\n'
    text += f'    u_dut : entity axion_common.{dut}\n'
    text += ('        generic map (\n            G_NUM_SLAVES    => G_NUM_SLAVES,\n'
             '            G_TIMEOUT_WIDTH => G_TIMEOUT_WIDTH\n        )\n')
    text += ('        port map (\n            i_clk         => i_clk,\n            i_rst_n       => i_rst_n,\n'
             '            M_AXI_M2S     => up_m2s,\n            M_AXI_S2M     => up_s2m,\n'
             '            S_AXI_ARR_M2S => dn_m2s(0 to G_NUM_SLAVES - 1),\n'
             '            S_AXI_ARR_S2M => dn_s2m(0 to G_NUM_SLAVES - 1)\n        );\n\n')
    text += 'end architecture rtl;\n'
    (HERE.parent / f'{name}.vhd').write_text(text.replace('tb/bus/gen_wrappers.py', 'tb/bus/gen_wrappers.py'))


def main():
    for dut, (up, dn, generics) in BRIDGES.items():
        gen_bridge(dut, up, dn, generics)
    gen_mux('axion_apb_mux', 'apb', clocked=False)
    gen_mux('axion_ahb_lite_mux', 'ahb', clocked=True)
    gen_chain()
    gen_system()
    gen_smart_bridge()
    gen_broadcast_bridge()
    gen_window('filter')
    gen_window('router')
    gen_adapter_view()


if __name__ == '__main__':
    main()
