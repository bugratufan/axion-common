#!/usr/bin/env python3
"""
Checks that requirements.md and the cocotb tests agree.

    - every requirement ID a test names in its docstring ("BRIDGE-007: ...")
      has a row in requirements.md,
    - a requirement verified by a VHDL testbench is reported by that testbench,
    - that row lists the test in its "Verified by" column,
    - every test listed in requirements.md exists,
    - every requirement row is verified by at least one test.

Covers the suites in tb/bus/, tb/tb_axion_common_pkg_cocotb.py and
tb/tb_axion_axi_lite_bridge_cocotb.py: the requirement tables and the
traceability matrix of requirements.md. Exit code 1 on any mismatch.
"""

import glob
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEST_FILES = sorted(glob.glob(str(ROOT / 'tb' / 'bus' / 'tb_*.py'))) + \
    [str(ROOT / 'tb' / name) for name in ('tb_axion_common_pkg_cocotb.py', 'tb_axion_axi_lite_bridge_cocotb.py',
                                           'tb_axion_axi_lite_filter_cocotb.py',
                                           'tb_axion_axi_lite_router_cocotb.py')]


def ids_of(docstring):
    first = docstring.strip().split('\n')[0]
    m = re.match(r'([A-Z][A-Z0-9\-]*-\d+(?:/[A-Z0-9\-]*\d+)*):', first)
    if not m:
        return []
    parts = m.group(1).split('/')
    prefix = parts[0].rsplit('-', 1)[0]
    return [p if not p.isdigit() else f'{prefix}-{p}' for p in parts]


def main():
    in_tests = {}                     # id -> set(test names)
    all_tests = set()
    problems = []
    for path in TEST_FILES:
        src = pathlib.Path(path).read_text()
        for name, doc in re.findall(r'async def (test_\w+)\(dut\):\n\s+"""(.*?)"""', src, re.S):
            all_tests.add(name)
            ids = ids_of(doc)
            if not ids:
                problems.append(f'{pathlib.Path(path).name}: {name} names no requirement ID')
            for i in ids:
                in_tests.setdefault(i, set()).add(name)

    in_doc = {}                       # id -> set(test names)
    in_vhdl = 0
    for line in (ROOT / 'requirements.md').read_text().splitlines():
        m = re.match(r'\| ([A-Z][A-Z0-9\-]*-\d+) \| .* \| (.*) \|$', line)
        if m and '`test_' in m.group(2):
            in_doc[m.group(1)] = set(re.findall(r'`(test_\w+)`', m.group(2)))
        elif m and '.vhd`' in m.group(2):
            # verified by a VHDL testbench: it has to report this requirement
            in_vhdl += 1
            for tb in re.findall(r'`([\w/]+\.vhd)`', m.group(2)):
                if not (ROOT / tb).exists():
                    problems.append(f'{m.group(1)}: {tb} does not exist')
                elif f'"{m.group(1)}"' not in (ROOT / tb).read_text():
                    problems.append(f'{m.group(1)}: {tb} has no test case for it')

    for i in sorted(set(in_tests) - set(in_doc)):
        problems.append(f'{i}: used by {sorted(in_tests[i])} but missing in requirements.md')
    for i in sorted(set(in_doc) - set(in_tests)):
        problems.append(f'{i}: in requirements.md but no test names it')
    for i in sorted(set(in_doc) & set(in_tests)):
        for name in sorted(in_tests[i] - in_doc[i]):
            problems.append(f'{i}: test {name} is not listed in requirements.md')
        for name in sorted(in_doc[i] - in_tests[i]):
            what = 'does not exist' if name not in all_tests else 'does not name this requirement'
            problems.append(f'{i}: requirements.md lists {name}, which {what}')

    for p in problems:
        print('MISMATCH  ' + p)
    print(f'{len(in_doc) + in_vhdl} requirements, {len(all_tests)} cocotb tests, {len(problems)} mismatches')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
