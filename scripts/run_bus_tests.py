#!/usr/bin/env python3
"""
Runs the cocotb suites of the bus modules (bridges, muxes, bridge chain,
bus system) with GHDL and summarises the results.

    scripts/run_bus_tests.py                    # every suite of the bus modules
    scripts/run_bus_tests.py --group all        # plus the AXI4-Lite module suites
    scripts/run_bus_tests.py -s axi_lite_to_apb # one suite (substring match, repeatable)
    scripts/run_bus_tests.py --list
    scripts/run_bus_tests.py --coverage         # also collect GHDL code coverage
    scripts/run_bus_tests.py --seed 7           # seed of the randomised tests
    scripts/run_bus_tests.py --src DIR --build DIR --fail-fast --timeout 300   # used by mutation_test.py

Outputs (below build/bus/):
    <suite>/results.xml          cocotb JUnit results
    <suite>/sim.log              simulator log
    summary.json                 pass/fail counts per suite (written by --group all)
    ../coverage/code/<suite>.json        GHDL statement coverage (with --coverage)
    ../coverage/functional/<suite>.json  functional coverage bins

The exit code is non-zero when a test fails, a suite does not run, or a suite
reports no tests at all.
"""

import argparse
import glob
import json
import os
import pathlib
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / 'src'
TB = ROOT / 'tb' / 'bus'
BUILD = ROOT / 'build' / 'bus'
COV_DIR = ROOT / 'build' / 'coverage'

# Analysis order of the axion_common library
LIB_SOURCES = [
    'axion_common_pkg.vhd', 'axion_common.vhd',
    'axion_axi_lite_slave_if.vhd', 'axion_axi_lite_master_if.vhd',
    'axion_apb_slave_if.vhd', 'axion_apb_master_if.vhd',
    'axion_ahb_lite_slave_if.vhd', 'axion_ahb_lite_master_if.vhd',
    'axion_avalon_slave_if.vhd', 'axion_avalon_master_if.vhd',
    'axion_wb_slave_if.vhd', 'axion_wb_master_if.vhd',
    'axion_obi_slave_if.vhd', 'axion_obi_master_if.vhd',
    'axion_axi_lite_to_avalon.vhd', 'axion_axi_lite_to_wishbone.vhd', 'axion_axi_lite_to_obi.vhd',
    'axion_avalon_to_axi_lite.vhd', 'axion_wishbone_to_axi_lite.vhd', 'axion_obi_to_axi_lite.vhd',
    'axion_axi_lite_to_apb.vhd', 'axion_axi_lite_to_ahb_lite.vhd',
    'axion_apb_to_axi_lite.vhd', 'axion_apb_to_ahb_lite.vhd',
    'axion_ahb_lite_to_apb.vhd', 'axion_ahb_lite_to_axi_lite.vhd',
    'axion_apb_mux.vhd', 'axion_ahb_lite_mux.vhd',
    'axion_axi_lite_bridge.vhd', 'axion_axi_lite_filter.vhd', 'axion_axi_lite_router.vhd',
    'axion_axi_lite_smart_bridge.vhd',
]

BRIDGES = ['axi_lite_to_apb', 'axi_lite_to_ahb_lite', 'apb_to_axi_lite',
           'apb_to_ahb_lite', 'ahb_lite_to_apb', 'ahb_lite_to_axi_lite',
           'axi_lite_to_avalon', 'axi_lite_to_wishbone', 'axi_lite_to_obi',
           'avalon_to_axi_lite', 'wishbone_to_axi_lite', 'obi_to_axi_lite']
# Wishbone B4 pipelined configurations
PIPELINED = ['axi_lite_to_wishbone', 'wishbone_to_axi_lite']
# APB3 configurations: generic of the wrapper that selects them
APB3_GENERIC = {'axi_lite_to_apb': 'G_REJECT_PARTIAL_WRITES=true',
                'ahb_lite_to_apb': 'G_REJECT_PARTIAL_WRITES=true',
                'apb_to_axi_lite': 'G_USE_PSTRB=false',
                'apb_to_ahb_lite': 'G_USE_PSTRB=false'}


def suites():
    """name -> dict(top, module, sources, generics, env)"""
    out = {}
    for b in BRIDGES:
        out[b] = dict(top=f'axion_{b}_wrap', module='tb_axion_bus_bridge_cocotb',
                      sources=[TB / f'axion_{b}_wrap.vhd'], generics=[],
                      env={'AXION_BRIDGE': b})
    for b, generic in APB3_GENERIC.items():
        out[f'{b}.apb3'] = dict(top=f'axion_{b}_wrap', module='tb_axion_bus_bridge_cocotb',
                                sources=[TB / f'axion_{b}_wrap.vhd'], generics=[generic],
                                env={'AXION_BRIDGE': b, 'AXION_VARIANT': 'apb3'})
    for b in PIPELINED:
        out[f'{b}.pipelined'] = dict(top=f'axion_{b}_wrap', module='tb_axion_bus_bridge_cocotb',
                                     sources=[TB / f'axion_{b}_wrap.vhd'], generics=['G_PIPELINED=true'],
                                     env={'AXION_BRIDGE': b, 'AXION_VARIANT': 'pipelined'})
    for bus in ('apb', 'ahb_lite'):
        for variant, generic in (('', []), ('.offset', ['G_SUBTRACT_BASE=true'])):
            out[f'{bus}_mux{variant}'] = dict(
                top=f'axion_{bus}_mux_wrap', module='tb_axion_bus_mux_cocotb',
                sources=[TB / f'axion_{bus}_mux_wrap.vhd'], generics=generic,
                env={'AXION_MUX': bus, 'AXION_VARIANT': variant.strip('.')})
    out['bridge_chain'] = dict(top='axion_bus_chain_wrap', module='tb_axion_bus_chain_cocotb',
                               sources=[TB / 'axion_bus_chain_wrap.vhd'], generics=[], env={})
    out['bus_system'] = dict(top='axion_bus_system_wrap', module='tb_axion_bus_system_cocotb',
                             lib_sources=[ROOT / 'tb' / 'axi_test_axion_reg.vhd'],
                             sources=[TB / 'bus_system_apb_reg.vhd', TB / 'bus_system_ahb_reg.vhd',
                                      TB / 'axion_bus_system_wrap.vhd'],
                             generics=[], env={})
    out['bus_system_mixed'] = dict(top='axion_bus_system_mixed_wrap', module='tb_axion_bus_system_mixed_cocotb',
                                   sources=[TB / f'bus_mixed_{b}_reg.vhd' for b in ('avalon', 'wb', 'wbp', 'obi')]
                                   + [TB / 'axion_bus_system_mixed_wrap.vhd'],
                                   generics=[], env={})
    for v in out.values():
        v['group'] = 'bus'

    # self-checking VHDL testbenches (no cocotb)
    out['vhdl.bus_bridges'] = dict(kind='vhdl', group='bus', top='axion_bus_bridges_tb',
                                   sources=[TB / 'axion_tb_axi_lite_mem.vhd', TB / 'axion_bus_bridges_tb.vhd'],
                                   generics=[])
    ex = ROOT / 'examples'
    out['vhdl.examples'] = dict(kind='vhdl', group='bus', top='examples_tb',
                                sources=[ex / f'{n}.vhd' for n in (
                                    'axi_to_apb_peripherals', 'ahb_backbone', 'axi_interconnect',
                                    'axi_register_blocks', 'custom_apb_slave', 'examples_tb')],
                                generics=[])
    out['vhdl.common_pkg'] = dict(kind='vhdl', group='axi', top='axion_common_pkg_tb',
                                  sources=[ROOT / 'tb' / 'axion_common_pkg_tb.vhd'], generics=[])
    out['vhdl.axi_lite_bridge'] = dict(kind='vhdl', group='axi', top='axion_axi_lite_bridge_tb',
                                       sources=[ROOT / 'tb' / 'axion_axi_lite_bridge_tb.vhd'], generics=[])

    # the cocotb suites of the AXI4-Lite modules (also available as make targets)
    old = ROOT / 'tb'
    for variant, num in (('', 3), ('.dual', 2), ('.single', 1)):
        out[f'axi_lite_bridge{variant}'] = dict(
            group='axi', top='axion_axi_lite_bridge_wrap',
            module='tb_axion_axi_lite_bridge_cocotb', tbdir=old,
            sources=[old / 'axion_axi_lite_bridge_wrap.vhd'],
            generics=[f'G_NUM_SLAVES={num}', 'G_TIMEOUT_WIDTH=6'],
            env={'AXION_NUM_SLAVES': str(num), 'AXION_TIMEOUT_WIDTH': '6'})
    out['axi_lite_filter'] = dict(group='axi', top='axion_axi_lite_filter_wrap',
                                  module='tb_axion_axi_lite_filter_cocotb', tbdir=old,
                                  lib_sources=[old / 'axi_test_axion_reg.vhd'],
                                  sources=[old / 'axion_axi_lite_filter_wrap.vhd'],
                                  generics=['G_ADDR_BEGIN_INT=16384', 'G_ADDR_END_INT=20479'], env={})
    out['axi_lite_router'] = dict(group='axi', top='axion_axi_lite_router_wrap',
                                  module='tb_axion_axi_lite_router_cocotb', tbdir=old,
                                  lib_sources=[old / 'axi_test_axion_reg.vhd'],
                                  sources=[old / 'axion_axi_lite_router_wrap.vhd'],
                                  generics=['G_BASE_ADDR_INT=16384', 'G_ADDR_RANGE_INT=4095'], env={})
    out['axi_lite_smart_bridge'] = dict(group='axi', top='axion_axi_lite_smart_bridge_wrap',
                                        module='tb_axion_axi_lite_smart_bridge_cocotb',
                                        sources=[TB / 'axion_axi_lite_smart_bridge_wrap.vhd'],
                                        generics=['G_SLAVE_TIMEOUT=64'], env={})
    for kind in ('filter', 'router'):
        for variant, generics in (('', []), ('.top', ['G_TOP=true'])):
            out[f'axi_lite_{kind}.port{variant}'] = dict(
                group='axi', top=f'axion_axi_lite_{kind}_port_wrap', module='tb_axion_axi_lite_window_cocotb',
                sources=[TB / f'axion_axi_lite_{kind}_port_wrap.vhd'], generics=generics,
                env={'AXION_WINDOW': kind, 'AXION_VARIANT': variant.strip('.')})
    # not a test: the wrapper of a documentation waveform (scripts/gen_waveforms.py)
    out['doc.adapter_view'] = dict(group='doc', top='doc_adapter_view_wrap', module='doc_waveforms',
                                   sources=[TB / 'doc_adapter_view_wrap.vhd'], generics=[], env={})
    # SystemVerilog package test (Verilator, own runner script)
    out['sv_pkg'] = dict(kind='script', group='axi', script=old / 'run_sv_pkg_tests.py',
                         results=ROOT / 'build' / 'sv_pkg_sim' / 'results.xml', sources=[], generics=[])
    return out


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], **kw)


def cocotb_vpi(python):
    out = run([python, '-c',
               "import os, cocotb; print(os.path.join(os.path.dirname(cocotb.__file__), 'libs', 'libcocotbvpi_ghdl.so'))"],
              capture_output=True, text=True)
    path = out.stdout.strip()
    if out.returncode != 0 or not os.path.exists(path):
        sys.exit(f'cocotb GHDL VPI library not found (python: {python}). Install cocotb.')
    return path


def gpi_users(python):
    """
    Value of GPI_USERS, which cocotb 2.1 and newer need to find the Python
    side of the simulator interface ("<libpython>;<entry point>"). Returns
    None for older cocotb versions, which locate it on their own.
    """
    def query(option):
        out = run([python, '-m', 'cocotb_tools.config', option], capture_output=True, text=True)
        return out.stdout.strip() if out.returncode == 0 else ''
    entry = query('--pygpi-entry-point')
    libpython = query('--libpython')
    if not entry or not libpython:
        return None
    return f'{libpython};{entry}'


def analyze_library(ghdl, workdir, coverage):
    workdir.mkdir(parents=True, exist_ok=True)
    flags = ['--std=08', f'--workdir={workdir}', '--work=axion_common']
    if coverage:
        flags.append('--coverage')
    for name in LIB_SOURCES:
        res = run([ghdl, '-a', *flags, SRC / name])
        if res.returncode != 0:
            sys.exit(f'analysis of {name} failed')


def parse_results(xml_path):
    """-> list of (test name, status, message)"""
    tests = []
    if not xml_path.exists():
        return tests
    for case in ET.parse(xml_path).getroot().iter('testcase'):
        status, message = 'pass', ''
        for child in case:
            if child.tag in ('failure', 'error'):
                status = 'fail'
                message = child.get('message', '') or (child.text or '')
            elif child.tag == 'skipped':
                status = 'skip'
        tests.append((case.get('name'), status, message))
    return tests


def run_suite(name, suite, args, libdir, vpi):
    sdir = BUILD / name
    if sdir.exists():
        shutil.rmtree(sdir)
    sdir.mkdir(parents=True)
    if suite.get('kind') == 'script':
        with open(sdir / 'sim.log', 'w') as log:
            res = run([args.python, suite['script']], stdout=log, stderr=subprocess.STDOUT)
        tests = parse_results(suite['results'])
        if res.returncode != 0 and not any(t[1] == 'fail' for t in tests):
            return tests, f'{suite["script"].name} exited with code {res.returncode}'
        return tests, None if tests else 'no tests were run'
    base = ['--std=08', f'--workdir={sdir}', f'-P{libdir}']
    cov = ['--coverage'] if args.coverage else []
    for src in suite.get('lib_sources', []):
        # test register blocks that are written for the axion_common library
        res = run([args.ghdl, '-a', '--std=08', f'--workdir={libdir}', '--work=axion_common', *cov, src])
        if res.returncode != 0:
            return None, f'analysis of {pathlib.Path(src).name} failed'
    for src in suite['sources']:
        res = run([args.ghdl, '-a', *base, *cov, src], cwd=sdir)
        if res.returncode != 0:
            return None, f'analysis of {pathlib.Path(src).name} failed'
    generics = [f'-g{g}' for g in suite['generics']]
    res = run([args.ghdl, '-e', *base, *cov, *generics, suite['top']], cwd=sdir)
    if res.returncode != 0:
        return None, 'elaboration failed'

    if suite.get('kind') == 'vhdl':
        # --stop-time is only a safety net: a testbench that ends this way has hung
        cmd = [args.ghdl, '-r', *base, *cov, *generics, suite['top'], '--ieee-asserts=disable-at-0',
               '--stop-time=1sec']
        with open(sdir / 'sim.log', 'w') as log:
            try:
                res = run(cmd, cwd=sdir, stdout=log, stderr=subprocess.STDOUT, timeout=args.timeout)
            except subprocess.TimeoutExpired:
                return [], f'simulation did not finish within {args.timeout} s'
        tests = []
        for line in (sdir / 'sim.log').read_text(errors='replace').splitlines():
            if line.startswith('[PASS] ') or line.startswith('[FAIL] '):
                tests.append((line[7:].strip(), 'pass' if line.startswith('[PASS]') else 'fail', ''))
        problem = None
        if 'simulation stopped by --stop-time' in (sdir / 'sim.log').read_text(errors='replace'):
            problem = 'testbench did not finish (stopped by --stop-time)'
        elif res.returncode != 0 and not any(t[1] == 'fail' for t in tests):
            problem = f'simulator exited with code {res.returncode}'
        elif not tests:
            problem = 'no tests were run'
        if args.coverage:
            files = sorted(glob.glob(str(sdir / 'coverage-*.json')))
            if files:
                (COV_DIR / 'code').mkdir(parents=True, exist_ok=True)
                shutil.copy(files[-1], COV_DIR / 'code' / f'{name}.json')
            elif problem is None:
                problem = 'GHDL wrote no coverage file'
        return tests, problem

    env = dict(os.environ)
    env.update(suite['env'])
    env.update({
        'COCOTB_TEST_MODULES': suite['module'],
        'COCOTB_TOPLEVEL': suite['top'],
        'TOPLEVEL_LANG': 'vhdl',
        'COCOTB_RESULTS_FILE': str(sdir / 'results.xml'),
        'PYTHONPATH': os.pathsep.join([str(suite.get('tbdir', TB)), env.get('PYTHONPATH', '')]),
        'PYGPI_PYTHON_BIN': args.python,
        'AXION_SEED': str(args.seed),
        'COCOTB_RANDOM_SEED': str(args.seed),
        'AXION_FCOV_FILE': str(COV_DIR / 'functional' / f'{name}.json'),
    })
    if args.testcase:
        env['COCOTB_TEST_FILTER'] = args.testcase
    if 'GPI_USERS' not in env and args.gpi_users:
        env['GPI_USERS'] = args.gpi_users
    cmd = [args.ghdl, '-r', *base, *cov, *generics, suite['top'], f'--vpi={vpi}']
    if args.waves:
        cmd.append(f'--wave={sdir / "waves.ghw"}')
    with open(sdir / 'sim.log', 'w') as log:
        try:
            res = run(cmd, cwd=sdir, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            return [], f'simulation did not finish within {args.timeout} s'
    tests = parse_results(sdir / 'results.xml')
    if args.coverage:
        files = sorted(glob.glob(str(sdir / 'coverage-*.json')))
        if files:
            (COV_DIR / 'code').mkdir(parents=True, exist_ok=True)
            shutil.copy(files[-1], COV_DIR / 'code' / f'{name}.json')
        else:
            return tests, 'GHDL wrote no coverage file'
    if res.returncode != 0 and not tests:
        return tests, f'simulator exited with code {res.returncode}'
    if not tests:
        return tests, 'no tests were run'
    return tests, None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-s', '--suite', action='append', default=[], help='suite name or substring (repeatable)')
    ap.add_argument('-g', '--group', choices=['bus', 'axi', 'all'], default='bus',
                    help='bus: APB/AHB-Lite bridges, muxes, chain, system (default); '
                         'axi: the AXI4-Lite module suites; all: both')
    ap.add_argument('-t', '--testcase', help='regular expression selecting test names')
    ap.add_argument('--list', action='store_true', help='list the suites and exit')
    ap.add_argument('--coverage', action='store_true', help='collect GHDL code coverage')
    ap.add_argument('--waves', action='store_true', help='write a GHW waveform per suite')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--fail-fast', action='store_true', help='stop after the first failing suite')
    ap.add_argument('--timeout', type=int, default=1800,
                    help='seconds one simulation may take before it is stopped and counted as failed')
    ap.add_argument('--src', help='directory with the RTL sources (default: src/)')
    ap.add_argument('--build', help='build directory (default: build/bus)')
    ap.add_argument('--ghdl', default=os.environ.get('GHDL', 'ghdl'))
    ap.add_argument('--python', default=os.environ.get('PYTHON', sys.executable))
    args = ap.parse_args()
    global SRC, BUILD, COV_DIR
    if args.src:
        SRC = pathlib.Path(args.src).resolve()
    if args.build:
        BUILD = pathlib.Path(args.build).resolve()
        COV_DIR = BUILD / 'coverage'

    all_suites = {n: s for n, s in suites().items() if s['group'] != 'doc'}
    if not args.suite:
        groups = ('bus', 'axi') if args.group == 'all' else (args.group,)
        all_suites = {n: s for n, s in all_suites.items() if s['group'] in groups}
    selected = {n: s for n, s in all_suites.items()
                if not args.suite or any(pat in n for pat in args.suite)}
    if args.list:
        for n, s in all_suites.items():
            print(f'{n:28s} {s["group"]:4s} {s.get("top", s.get("script", ""))}')
        return 0
    if not selected:
        sys.exit(f'no suite matches {args.suite}; available: {", ".join(all_suites)}')

    vpi = cocotb_vpi(args.python)
    args.gpi_users = gpi_users(args.python)
    full_run = not (args.suite or args.testcase) and args.group == 'all'
    if full_run and args.coverage:
        # results of earlier runs must not leak into the report
        for sub in ('code', 'functional'):
            shutil.rmtree(COV_DIR / sub, ignore_errors=True)
    libdir = BUILD / ('lib_cov' if args.coverage else 'lib')
    if libdir.exists():
        shutil.rmtree(libdir)
    analyze_library(args.ghdl, libdir, args.coverage)

    summary = {}
    failed = False
    for name, suite in selected.items():
        tests, problem = run_suite(name, suite, args, libdir, vpi)
        tests = tests or []
        npass = sum(1 for t in tests if t[1] == 'pass')
        nfail = sum(1 for t in tests if t[1] == 'fail')
        nskip = sum(1 for t in tests if t[1] == 'skip')
        summary[name] = dict(passed=npass, failed=nfail, skipped=nskip, problem=problem,
                             tests=[dict(name=t[0], status=t[1]) for t in tests])
        ok = not problem and nfail == 0
        failed |= not ok
        print(f'{"PASS" if ok else "FAIL"}  {name:28s} {npass:4d} passed {nfail:3d} failed {nskip:3d} skipped'
              + (f'   [{problem}]' if problem else ''), flush=True)
        for tname, status, message in tests:
            if status == 'fail':
                print(f'        x {tname}: {message.strip().splitlines()[-1] if message.strip() else ""}')
        if not ok:
            print(f'        log: {BUILD / name / "sim.log"}')
            if args.fail_fast:
                break

    total = {k: sum(s[k] for s in summary.values()) for k in ('passed', 'failed', 'skipped')}
    BUILD.mkdir(parents=True, exist_ok=True)
    partial = bool(args.suite or args.testcase or args.fail_fast and failed)
    if not partial and args.group == 'all':
        (BUILD / 'summary.json').write_text(json.dumps(dict(total=total, suites=summary), indent=1))
    print(f'\nTESTS={sum(total.values())} PASS={total["passed"]} FAIL={total["failed"]} SKIP={total["skipped"]}'
          f'  ({len(selected)} suites)')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
