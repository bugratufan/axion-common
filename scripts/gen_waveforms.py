#!/usr/bin/env python3
"""
Generates the waveforms of the documentation from simulation.

The scenes are defined in tb/bus/doc_waveforms.py. This script simulates them
with GHDL (one simulation per wrapper and generic set, with a VCD dump), cuts
the time window of every scene out of the dump and draws it as an SVG file:

    scripts/gen_waveforms.py                  # all scenes -> docs/source/waveforms/*.svg
    scripts/gen_waveforms.py -s smart_timeout # selected scenes (substring match, repeatable)
    scripts/gen_waveforms.py --list

The drawing shows the top-level ports of the wrapper exactly as the simulator
dumped them. The test bench drives its signals on the falling clock edge; the
module under test updates its outputs on the rising edge. A bus is hatched
while its qualifier (for example the VALID of its channel) is low, because its
value carries no information then.
"""

import argparse
import html
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import run_bus_tests as rbt  # noqa: E402

OUT = ROOT / 'docs' / 'source' / 'waveforms'
BUILD = ROOT / 'build' / 'waveforms'
CLK_NS = 10


# ---------------------------------------------------------------------------
# Scenes (parsed from the scene file without importing cocotb)
# ---------------------------------------------------------------------------
def load_scenes(python):
    """Imports tb/bus/doc_waveforms.py in the test Python and returns its scene list."""
    code = (
        "import sys, json, types\n"
        f"sys.path.insert(0, {str(ROOT / 'tb' / 'bus')!r})\n"
        "import doc_waveforms as d\n"
        "print(json.dumps([{k: v for k, v in s.items() if k != 'fn'} for s in d.SCENES]))\n")
    res = subprocess.run([python, '-c', code], capture_output=True, text=True)
    if res.returncode != 0:
        sys.exit('cannot load tb/bus/doc_waveforms.py:\n' + res.stderr)
    return json.loads(res.stdout.strip().splitlines()[-1])


def group_key(scene):
    return scene['suite'] + ('@' + ','.join(scene['generics']) if scene['generics'] else '')


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------
def simulate(key, scenes, args, libdir, vpi, gpi_users):
    suite = rbt.suites()[scenes[0]['suite']]
    generics = scenes[0]['generics'] or suite['generics']
    sdir = BUILD / re.sub(r'[^A-Za-z0-9_.]', '_', key)
    if sdir.exists():
        shutil.rmtree(sdir)
    sdir.mkdir(parents=True)
    base = ['--std=08', f'--workdir={sdir}', f'-P{libdir}']
    for src in suite.get('lib_sources', []):
        rbt.run([args.ghdl, '-a', '--std=08', f'--workdir={libdir}', '--work=axion_common', src], check=True)
    for src in suite['sources']:
        rbt.run([args.ghdl, '-a', *base, src], cwd=sdir, check=True)
    gflags = [f'-g{g}' for g in generics]
    rbt.run([args.ghdl, '-e', *base, *gflags, suite['top']], cwd=sdir, check=True)
    env = dict(os.environ)
    # the suite's own environment (e.g. AXION_VARIANT=pipelined) selects the
    # protocol variant the testbench components use
    env.update(suite.get('env', {}))
    env.update({
        'COCOTB_TEST_MODULES': 'doc_waveforms',
        'COCOTB_TOPLEVEL': suite['top'],
        'TOPLEVEL_LANG': 'vhdl',
        'COCOTB_RESULTS_FILE': str(sdir / 'results.xml'),
        'PYTHONPATH': os.pathsep.join([str(ROOT / 'tb' / 'bus'), env.get('PYTHONPATH', '')]),
        'PYGPI_PYTHON_BIN': args.python,
        'AXION_SEED': '1',
        'COCOTB_RANDOM_SEED': '1',
        'AXION_WAVE_GROUP': key,
        'AXION_WAVE_JSON': str(sdir / 'windows.json'),
    })
    env.pop('AXION_FCOV_FILE', None)
    if 'GPI_USERS' not in env and gpi_users:
        env['GPI_USERS'] = gpi_users
    cmd = [args.ghdl, '-r', *base, *gflags, suite['top'], f'--vpi={vpi}', f'--vcd={sdir / "waves.vcd"}']
    with open(sdir / 'sim.log', 'w') as log:
        res = rbt.run(cmd, cwd=sdir, env=env, stdout=log, stderr=subprocess.STDOUT)
    tests = rbt.parse_results(sdir / 'results.xml')
    if res.returncode != 0 or not tests or any(t[1] != 'pass' for t in tests) or not (sdir / 'windows.json').exists():
        sys.exit(f'simulation of {key} failed, see {sdir / "sim.log"}')
    return sdir


# ---------------------------------------------------------------------------
# VCD
# ---------------------------------------------------------------------------
def parse_vcd(path):
    """-> {port name: (width, [(time in ns, value string)])} for the ports of the top level."""
    names = {}            # id -> (name, width)
    changes = {}
    depth = 0
    scale_ns = 1e-6
    time = 0.0
    with open(path) as f:
        header = True
        for line in f:
            line = line.strip()
            if not line:
                continue
            if header:
                if line.startswith('$timescale'):
                    m = re.search(r'(\d+)\s*(fs|ps|ns|us)', line) or re.search(r'(\d+)\s*(fs|ps|ns|us)', next(f))
                    scale_ns = int(m.group(1)) * {'fs': 1e-6, 'ps': 1e-3, 'ns': 1.0, 'us': 1e3}[m.group(2)]
                elif line.startswith('$scope'):
                    depth += 1
                elif line.startswith('$upscope'):
                    depth -= 1
                elif line.startswith('$var') and depth == 1:
                    parts = line.split()
                    names[parts[3]] = (parts[4].split('[')[0].lower(), int(parts[2]))
                    changes[parts[3]] = []
                elif line.startswith('$enddefinitions'):
                    header = False
                continue
            if line[0] == '#':
                time = int(line[1:]) * scale_ns
            elif line[0] in 'bB':
                value, ident = line[1:].split()
                if ident in changes:
                    changes[ident].append((time, value.lower()))
            elif line[0] in '01xXzZuU-wWlLhH' and line[1:] in changes:
                changes[line[1:]].append((time, line[0].lower()))
    return {names[i][0]: (names[i][1], ch) for i, ch in changes.items()}


def value_at(changes, t):
    value = None
    for time, v in changes:
        if time > t:
            break
        value = v
    return value


def segments(changes, t0, t1):
    """[(start, end, value)] covering t0..t1."""
    out = []
    cur, start = value_at(changes, t0), t0
    for time, v in changes:
        if time <= t0:
            continue
        if time >= t1:
            break
        if v != cur:
            out.append((start, time, cur))
            cur, start = v, time
    out.append((start, t1, cur))
    return out


def to_int(value):
    if value is None or any(c not in '01' for c in value):
        return None
    return int(value, 2)


ENUMS = {
    'resp': {0: 'OKAY', 1: 'EXOKAY', 2: 'SLVERR', 3: 'DECERR'},
    'htrans': {0: 'IDLE', 1: 'BUSY', 2: 'NONSEQ', 3: 'SEQ'},
    'hsize': {0: 'BYTE', 1: 'HALF', 2: 'WORD'},
}


def fmt_value(name, width, value):
    n = to_int(value)
    if n is None:
        return 'X'
    for suffix, table in ENUMS.items():
        if name.endswith(suffix):
            return table.get(n, str(n))
    if name.endswith('strb'):
        return f'{n:0{width}b}'
    return f'{n:0{(width + 3) // 4}X}'


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------
PX_NS = 5.6             # 56 px per clock cycle
ROW_H = 22
SIG_H = 14
LABEL_W = 132
HEAD_H = 58
FONT = "font-family='DejaVu Sans Mono, Menlo, Consolas, monospace'"
SANS = "font-family='DejaVu Sans, Helvetica, Arial, sans-serif'"
C_LINE = '#1b4f8f'
C_FILL = '#e9f1fb'
C_GRID = '#d9dde3'
C_TEXT = '#1f2328'
C_HEAD = '#57606a'
C_X = '#c62828'


def draw(scene, vcd, t0, t1, path):
    rows = scene['rows']
    # the window starts and ends on a rising clock edge
    clk = vcd['i_clk'][1]
    rising = [t for t, v in clk if v == '1']
    t0 = max([t for t in rising if t <= t0] or [t0])
    t1 = min([t for t in rising if t >= t1] or [t1])
    edges = [t for t in rising if t0 <= t <= t1]
    width = max(LABEL_W + (t1 - t0) * PX_NS + 16, len(scene['title']) * 8.3 + 24)
    height = HEAD_H + ROW_H * (len(rows) + 1) + 10

    def x(t):
        return LABEL_W + (t - t0) * PX_NS

    out = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{width:.0f}' height='{height:.0f}' "
           f"viewBox='0 0 {width:.0f} {height:.0f}'>",
           "<defs><pattern id='idle' width='6' height='6' patternUnits='userSpaceOnUse' patternTransform='rotate(45)'>"
           "<rect width='6' height='6' fill='#f3f4f6'/><line x1='0' y1='0' x2='0' y2='6' stroke='#c9ced6' stroke-width='2'/>"
           "</pattern></defs>",
           f"<rect width='{width:.0f}' height='{height:.0f}' fill='#ffffff'/>",
           f"<text x='10' y='20' {SANS} font-size='13' font-weight='bold' fill='{C_TEXT}'>{html.escape(scene['title'])}</text>"]
    # cycle grid and numbers
    for n, t in enumerate(edges):
        out.append(f"<line x1='{x(t):.1f}' y1='{HEAD_H - 14}' x2='{x(t):.1f}' y2='{height - 8}' stroke='{C_GRID}' stroke-width='1'/>")
        if n < len(edges) - 1:
            out.append(f"<text x='{x(t) + CLK_NS * PX_NS / 2:.1f}' y='{HEAD_H - 18}' {SANS} font-size='10' "
                       f"text-anchor='middle' fill='{C_HEAD}'>{n}</text>")
    out.append(f"<text x='{LABEL_W - 8}' y='{HEAD_H - 18}' {SANS} font-size='10' text-anchor='end' fill='{C_HEAD}'>cycle</text>")

    def bit_row(name, y, changes, colour=C_LINE):
        hi, lo = y + (ROW_H - SIG_H) / 2, y + (ROW_H + SIG_H) / 2
        pts = []
        prev = None
        for start, end, v in segments(changes, t0, t1):
            if v in ('0', '1'):
                level = hi if v == '1' else lo
                if prev is not None and prev != level:
                    pts.append((x(start), level))
                elif prev is None:
                    pts.append((x(start), level))
                pts.append((x(end), level))
                prev = level
            else:
                if pts:
                    out.append("<polyline fill='none' stroke='%s' stroke-width='1.6' points='%s'/>"
                               % (colour, ' '.join(f'{a:.1f},{b:.1f}' for a, b in pts)))
                pts, prev = [], None
                mid = (hi + lo) / 2
                out.append(f"<line x1='{x(start):.1f}' y1='{mid:.1f}' x2='{x(end):.1f}' y2='{mid:.1f}' "
                           f"stroke='{C_X}' stroke-width='1.4' stroke-dasharray='3 2'/>")
        if pts:
            out.append("<polyline fill='none' stroke='%s' stroke-width='1.6' points='%s'/>"
                       % (colour, ' '.join(f'{a:.1f},{b:.1f}' for a, b in pts)))

    def bus_row(name, y, width_bits, changes, qualifiers):
        hi, lo = y + (ROW_H - SIG_H) / 2, y + (ROW_H + SIG_H) / 2
        labels = []
        # split at every change of the bus and of its qualifiers
        cuts = {t0, t1}
        for src in [changes] + [vcd[q][1] for q in qualifiers]:
            cuts.update(t for t, _ in src if t0 < t < t1)
        cuts = sorted(cuts)
        merged = []
        for a, b in zip(cuts, cuts[1:]):
            mid = (a + b) / 2
            valid = all(to_int(value_at(vcd[q][1], mid)) for q in qualifiers)
            text = fmt_value(name, width_bits, value_at(changes, mid)) if valid else None
            if merged and merged[-1][2] == text:
                merged[-1][1] = b
            else:
                merged.append([a, b, text])
        for n, (a, b, text) in enumerate(merged):
            xa, xb = x(a), x(b)
            slant = min(3.0, (xb - xa) / 2)
            mid_y = (hi + lo) / 2
            shape = (f"{xa:.1f},{mid_y:.1f} {xa + slant:.1f},{hi:.1f} {xb - slant:.1f},{hi:.1f} {xb:.1f},{mid_y:.1f} "
                     f"{xb - slant:.1f},{lo:.1f} {xa + slant:.1f},{lo:.1f}")
            if text is None:
                out.append(f"<polygon points='{shape}' fill='url(#idle)' stroke='#b6bcc6' stroke-width='1'/>")
                continue
            colour = C_X if text == 'X' else C_LINE
            out.append(f"<polygon points='{shape}' fill='{C_FILL}' stroke='{colour}' stroke-width='1.4'/>")
            need = len(text) * 6.1 + 6
            if (xb - xa) >= need:
                out.append(f"<text x='{(xa + xb) / 2:.1f}' y='{mid_y + 3.5:.1f}' {FONT} font-size='10' "
                           f"text-anchor='middle' fill='{C_TEXT}'>{text}</text>")
            elif n + 1 < len(merged) and merged[n + 1][2] is None and x(merged[n + 1][1]) - xb >= need + 4:
                # too narrow: write the value next to the box, over the idle part that follows
                labels.append(f"<rect x='{xb + 2:.1f}' y='{hi:.1f}' width='{need - 2:.1f}' height='{SIG_H}' fill='#ffffff' "
                              f"stroke='#b6bcc6' stroke-width='0.6'/>"
                              f"<text x='{xb + need / 2 + 1:.1f}' y='{mid_y + 3.5:.1f}' {FONT} font-size='10' "
                              f"text-anchor='middle' fill='{C_TEXT}'>{text}</text>")
        out.extend(labels)

    y = HEAD_H - 6
    out.append(f"<text x='{LABEL_W - 8}' y='{y + ROW_H / 2 + 3.5:.1f}' {FONT} font-size='11' text-anchor='end' fill='{C_TEXT}'>i_clk</text>")
    bit_row('i_clk', y, clk, colour='#57606a')
    y += ROW_H
    for row in rows:
        if isinstance(row, str) and row.startswith('---'):
            out.append(f"<line x1='8' y1='{y + ROW_H - 5:.1f}' x2='{width - 8:.1f}' y2='{y + ROW_H - 5:.1f}' stroke='{C_GRID}' stroke-width='1'/>")
            out.append(f"<rect x='8' y='{y + 3:.1f}' width='{len(row[4:]) * 6.4 + 10:.0f}' height='{ROW_H - 6}' fill='#ffffff'/>")
            out.append(f"<text x='10' y='{y + ROW_H / 2 + 3.5:.1f}' {SANS} font-size='10.5' font-weight='bold' fill='{C_HEAD}'>"
                       f"{html.escape(row[4:])}</text>")
            y += ROW_H
            continue
        name, qualifiers = (row, []) if isinstance(row, str) else (row[0], row[1])
        if name not in vcd:
            sys.exit(f'{scene["name"]}: no port named {name} in the VCD')
        for q in qualifiers:
            if q not in vcd:
                sys.exit(f'{scene["name"]}: no port named {q} in the VCD')
        width_bits, changes = vcd[name]
        out.append(f"<text x='{LABEL_W - 8}' y='{y + ROW_H / 2 + 3.5:.1f}' {FONT} font-size='11' text-anchor='end' "
                   f"fill='{C_TEXT}'>{name}</text>")
        if width_bits == 1:
            bit_row(name, y, changes)
        else:
            bus_row(name, y, width_bits, changes, qualifiers)
        y += ROW_H
    out.append('</svg>')
    path.write_text('\n'.join(out) + '\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-s', '--scene', action='append', default=[], help='scene name or substring (repeatable)')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--ghdl', default=os.environ.get('GHDL', 'ghdl'))
    ap.add_argument('--python', default=os.environ.get('PYTHON', sys.executable))
    args = ap.parse_args()

    scenes = load_scenes(args.python)
    selected = [s for s in scenes if not args.scene or any(p in s['name'] for p in args.scene)]
    if args.list:
        for s in scenes:
            print(f'{s["name"]:28s} {group_key(s):44s} {s["title"]}')
        return 0
    if not selected:
        sys.exit(f'no scene matches {args.scene}')

    vpi = rbt.cocotb_vpi(args.python)
    gpi_users = rbt.gpi_users(args.python)
    rbt.BUILD = BUILD
    libdir = BUILD / 'lib'
    if libdir.exists():
        shutil.rmtree(libdir)
    rbt.analyze_library(args.ghdl, libdir, False)
    OUT.mkdir(parents=True, exist_ok=True)

    groups = {}
    for s in selected:
        groups.setdefault(group_key(s), []).append(s)
    for key, group in groups.items():
        sdir = simulate(key, group, args, libdir, vpi, gpi_users)
        vcd = parse_vcd(sdir / 'waves.vcd')
        windows = json.loads((sdir / 'windows.json').read_text())
        for s in group:
            w = windows[s['name']]
            draw(s, vcd, w['t0'], w['t1'], OUT / f'{s["name"]}.svg')
            print(f'{s["name"]:28s} {(w["t1"] - w["t0"]) / CLK_NS:5.0f} cycles   docs/source/waveforms/{s["name"]}.svg')
    return 0


if __name__ == '__main__':
    sys.exit(main())
