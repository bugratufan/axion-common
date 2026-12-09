#!/usr/bin/env python3
"""
Builds the coverage report and the README badges from the results of
`make coverage` (and, when present, `make mutation-test`).

Inputs (below build/):
    coverage/code/*.json         GHDL statement coverage, one file per simulation
    coverage/functional/*.json   functional coverage bins of the cocotb suites
    bus/summary.json             cocotb test results of the bus suites
    coverage/tests.json          test counts of the other test targets
    mutation/summary.json        mutation test result (optional)

Outputs:
    build/coverage/coverage.json    machine readable summary
    build/coverage/coverage.info    merged code coverage in lcov format
    docs/coverage.md                the report (with --update-docs), also copied to
                                    docs/source/verification/coverage.md for the documentation site
    docs/badges/*.svg               the badges (with --update-docs)

    scripts/coverage_report.py                  # summary on stdout
    scripts/coverage_report.py --update-docs    # rewrite docs/coverage.md and badges
    scripts/coverage_report.py --check          # fail if below the thresholds

Code coverage is statement coverage as measured by GHDL: a statement counts
as covered when at least one test executed it. Only files in src/ are
reported; testbench code is ignored.
"""

import argparse
import glob
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUILD = ROOT / 'build'
SRC = ROOT / 'src'
DOCS = ROOT / 'docs'

# Modules that no passing test instantiates. They are listed in the report
# and are not part of the coverage percentage.
UNTESTED = {}

# --check fails below these values
MIN_CODE_COVERAGE = 100.0
MIN_FUNCTIONAL_COVERAGE = 100.0
MIN_MUTATION_SCORE = 100.0


# ---------------------------------------------------------------------------
# Code coverage
# ---------------------------------------------------------------------------
def load_code_coverage():
    """-> {file name: {line: hit count}} for the files in src/, merged over all runs"""
    merged = {}
    runs = sorted(glob.glob(str(BUILD / 'coverage' / 'code' / '*.json')))
    known = {p.name for p in SRC.glob('*.vhd')}
    for path in runs:
        for file, result in parse_ghdl_coverage(path):
            name = os.path.basename(file)
            if name not in known:
                continue
            lines = merged.setdefault(name, {})
            for line, count in result.items():
                lines[line] = lines.get(line, 0) + count
    return merged, len(runs)


def parse_ghdl_coverage(path):
    """
    -> [(file name, {line: execution count})] of one GHDL coverage file.

    GHDL 5 writes JSON. GHDL 4 writes the same structure with single quotes
    and without the key of the file list, which no JSON parser accepts, so the
    file is read line by line: a "file" entry starts a file, every
    "<line>": <count> pair after it belongs to that file.
    """
    outputs = []
    with open(path) as f:
        for raw in f:
            m = re.match(r"""\s*['"]file['"]\s*:\s*['"](.*)['"],?\s*$""", raw)
            if m:
                outputs.append((m.group(1), {}))
                continue
            m = re.match(r"""\s*['"](\d+)['"]\s*:\s*(\d+),?\s*$""", raw)
            if m and outputs:
                outputs[-1][1][int(m.group(1))] = int(m.group(2))
    if not outputs:
        sys.exit(f'{path}: no coverage data found (unknown file format?)')
    return outputs


def file_stats(lines):
    total = len(lines)
    hit = sum(1 for c in lines.values() if c > 0)
    missed = sorted(n for n, c in lines.items() if c == 0)
    return hit, total, missed


def ranges(numbers):
    """[1,2,3,7,9,10] -> '1-3, 7, 9-10'"""
    out, start, prev = [], None, None
    for n in numbers:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f'{start}-{prev}' if prev > start else str(start))
            start = prev = n
    if start is not None:
        out.append(f'{start}-{prev}' if prev > start else str(start))
    return ', '.join(out)


def write_lcov(merged, path):
    with open(path, 'w') as f:
        for name in sorted(merged):
            f.write(f'TN:\nSF:src/{name}\n')
            for line in sorted(merged[name]):
                f.write(f'DA:{line},{merged[name][line]}\n')
            hit, total, _ = file_stats(merged[name])
            f.write(f'LF:{total}\nLH:{hit}\nend_of_record\n')


# ---------------------------------------------------------------------------
# Functional coverage
# ---------------------------------------------------------------------------
def load_functional_coverage():
    """-> {suite: (hit bins, total bins, [missing])} for the suites of the last full run"""
    out = {}
    summary = BUILD / 'bus' / 'summary.json'
    ran = set(json.loads(summary.read_text())['suites']) if summary.exists() else None
    for path in sorted(glob.glob(str(BUILD / 'coverage' / 'functional' / '*.json'))):
        if ran is not None and pathlib.Path(path).stem not in ran:
            continue
        with open(path) as f:
            groups = json.load(f).get('groups', {})
        total = sum(len(g) for g in groups.values())
        hit = sum(1 for g in groups.values() for c in g.values() if c)
        missing = [f'{name}:{b}' for name, g in sorted(groups.items()) for b, c in g.items() if not c]
        out[pathlib.Path(path).stem] = (hit, total, missing)
    return out


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def load_tests():
    """-> list of (target, passed, failed)"""
    rows = []
    bus = BUILD / 'bus' / 'summary.json'
    if bus.exists():
        data = json.loads(bus.read_text())
        for name, s in data['suites'].items():
            rows.append((f'cocotb: {name}', s['passed'], s['failed'] + (1 if s['problem'] else 0)))
    other = BUILD / 'coverage' / 'tests.json'
    if other.exists():
        for name, s in json.loads(other.read_text()).items():
            rows.append((name, s['passed'], s['failed']))
    return rows


def load_mutation():
    path = BUILD / 'mutation' / 'summary.json'
    if not path.exists():
        return None
    return json.loads(path.read_text())


# ---------------------------------------------------------------------------
# Badges
# ---------------------------------------------------------------------------
def colour(percent):
    for limit, col in ((95, '#4c1'), (90, '#97ca00'), (80, '#a4a61d'), (70, '#dfb317'), (50, '#fe7d37')):
        if percent >= limit:
            return col
    return '#e05d44'


def text_width(text):
    """Approximate width of 11px Verdana text in pixels."""
    narrow, wide = "ijlI.,:;|!'()[]ft1 ", 'mwMW%@'
    return sum(4.5 if c in narrow else 9.5 if c in wide else 6.9 for c in text)


def badge_svg(label, value, col):
    lw = int(text_width(label) + 12)
    vw = int(text_width(value) + 12)
    w = lw + vw
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="20" role="img" aria-label="{label}: {value}">
<title>{label}: {value}</title>
<linearGradient id="s" x2="0" y2="100%"><stop offset="0" stop-color="#bbb" stop-opacity=".1"/><stop offset="1" stop-opacity=".1"/></linearGradient>
<clipPath id="r"><rect width="{w}" height="20" rx="3" fill="#fff"/></clipPath>
<g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#555"/><rect x="{lw}" width="{vw}" height="20" fill="{col}"/><rect width="{w}" height="20" fill="url(#s)"/></g>
<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11">
<text x="{lw / 2}" y="15" fill="#010101" fill-opacity=".3">{label}</text><text x="{lw / 2}" y="14">{label}</text>
<text x="{lw + vw / 2}" y="15" fill="#010101" fill-opacity=".3">{value}</text><text x="{lw + vw / 2}" y="14">{value}</text>
</g>
</svg>
'''


def pct(hit, total):
    return 100.0 * hit / total if total else 0.0


def fmt(p):
    return f'{p:.1f}%'


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--update-docs', action='store_true', help='rewrite docs/coverage.md and docs/badges/')
    ap.add_argument('--check', action='store_true', help='exit non-zero when below the thresholds')
    args = ap.parse_args()

    merged, runs = load_code_coverage()
    if not merged:
        sys.exit('no code coverage data found - run `make coverage` first')
    functional = load_functional_coverage()
    tests = load_tests()
    mutation = load_mutation()

    per_file = {name: file_stats(lines) for name, lines in sorted(merged.items())}
    not_simulated = sorted(p.name for p in SRC.glob('*.vhd') if p.name not in merged)
    code_hit = sum(s[0] for s in per_file.values())
    code_total = sum(s[1] for s in per_file.values())
    f_hit = sum(v[0] for v in functional.values())
    f_total = sum(v[1] for v in functional.values())
    t_pass = sum(t[1] for t in tests)
    t_fail = sum(t[2] for t in tests)

    summary = dict(
        code=dict(covered=code_hit, total=code_total, percent=round(pct(code_hit, code_total), 2),
                  files={n: dict(covered=s[0], total=s[1], percent=round(pct(s[0], s[1]), 2), missed=s[2])
                         for n, s in per_file.items()},
                  not_simulated=not_simulated, runs=runs),
        functional=dict(hit=f_hit, total=f_total, percent=round(pct(f_hit, f_total), 2),
                        suites={n: dict(hit=v[0], total=v[1], missing=v[2]) for n, v in functional.items()}),
        tests=dict(passed=t_pass, failed=t_fail),
        mutation=None if mutation is None else dict(killed=mutation['killed'], total=mutation['total']),
    )
    (BUILD / 'coverage').mkdir(parents=True, exist_ok=True)
    (BUILD / 'coverage' / 'coverage.json').write_text(json.dumps(summary, indent=1))
    write_lcov(merged, BUILD / 'coverage' / 'coverage.info')

    # ---- report ---------------------------------------------------------
    md = ['# Coverage Report', '',
          'Generated by `make coverage` (`scripts/coverage_report.py`). Do not edit by hand.', '',
          '| Metric | Result |', '|--------|--------|',
          f'| Tests | {t_pass} passed, {t_fail} failed |',
          f'| Code coverage (statements, modules with tests) | {fmt(pct(code_hit, code_total))} ({code_hit} of {code_total}) |',
          f'| Functional coverage (bins) | {fmt(pct(f_hit, f_total))} ({f_hit} of {f_total}) |']
    if mutation is not None:
        md.append(f'| Mutation score | {fmt(pct(mutation["killed"], mutation["total"]))} '
                  f'({mutation["killed"]} of {mutation["total"]} mutants killed) |')
    md += ['', '## Code Coverage', '',
           'Statement coverage measured by GHDL and merged over every simulation '
           f'({runs} runs). A statement is covered when at least one test executed it.', '',
           '| File | Statements | Covered | Coverage | Lines not covered |',
           '|------|-----------:|--------:|---------:|-------------------|']
    for name, (hit, total, missed) in per_file.items():
        md.append(f'| `src/{name}` | {total} | {hit} | {fmt(pct(hit, total))} | {ranges(missed) or "-"} |')
    md.append(f'| **Total** | **{code_total}** | **{code_hit}** | **{fmt(pct(code_hit, code_total))}** | |')
    untested = [n for n in not_simulated if n in UNTESTED]
    wrappers = [n for n in not_simulated if n not in UNTESTED]
    if untested:
        md += ['', '**Not covered by any passing test** (not included in the percentage above):', '']
        md += [f'- `src/{n}`: {UNTESTED[n]}' for n in untested]
    if wrappers:
        md += ['', 'Files without executable statements (structural wrappers around other modules, which '
               'are exercised through the modules they instantiate, and the package `axion_common`, which '
               'declares nothing): ' + ', '.join(f'`src/{n}`' for n in wrappers) + '.']
    md += ['', '## Functional Coverage', '',
           'Bins declared by the cocotb suites: stimulus variety '
           '(byte-lane patterns, wait states, response types, request ordering, back-pressure, '
           'pipelining, routing targets, reset points). Every suite ends with a test that fails '
           'when one of its bins was never hit.', '',
           '| Suite | Bins | Hit | Coverage |', '|-------|-----:|----:|---------:|']
    for name, (hit, total, missing) in functional.items():
        md.append(f'| `{name}` | {total} | {hit} | {fmt(pct(hit, total))} |')
    md.append(f'| **Total** | **{f_total}** | **{f_hit}** | **{fmt(pct(f_hit, f_total))}** |')
    for name, (_, _, missing) in functional.items():
        if missing:
            md += ['', f'Bins of `{name}` that were never hit: ' + ', '.join(f'`{m}`' for m in missing)]
    md += ['', '## Tests', '', '| Target | Passed | Failed |', '|--------|-------:|-------:|']
    for name, p, f in tests:
        md.append(f'| {name} | {p} | {f} |')
    md.append(f'| **Total** | **{t_pass}** | **{t_fail}** |')
    if mutation is not None:
        md += ['', '## Mutation Test', '',
               'Each mutant is the RTL with one deliberate bug (`scripts/mutation_test.py`). '
               'A mutant is killed when at least one test fails on it.', '',
               '| Mutant | File | Injected bug | Result |', '|--------|------|--------------|--------|']
        for mid, m in mutation['mutants'].items():
            md.append(f'| {mid} | `{m["file"]}` | {m["description"]} | {m["status"]} |')
    report = '\n'.join(md) + '\n'

    print(f'tests               : {t_pass} passed, {t_fail} failed')
    print(f'code coverage       : {fmt(pct(code_hit, code_total))} ({code_hit}/{code_total} statements, {len(per_file)} files)')
    for name, (hit, total, missed) in per_file.items():
        print(f'    {name:36s} {fmt(pct(hit, total)):>7s}  {("missed lines " + ranges(missed)) if missed else ""}')
    print(f'functional coverage : {fmt(pct(f_hit, f_total))} ({f_hit}/{f_total} bins, {len(functional)} suites)')
    if mutation is not None:
        print(f'mutation score      : {mutation["killed"]}/{mutation["total"]} mutants killed')

    if args.update_docs:
        (DOCS / 'badges').mkdir(parents=True, exist_ok=True)
        (DOCS / 'coverage.md').write_text(report)
        # the same report as a page of the documentation site
        (DOCS / 'source' / 'verification' / 'coverage.md').write_text(report)
        badges = {
            'tests': ('tests', f'{t_pass} passed' if not t_fail else f'{t_fail} failed',
                      '#4c1' if not t_fail else '#e05d44'),
            'code-coverage': ('code coverage', fmt(pct(code_hit, code_total)), colour(pct(code_hit, code_total))),
            'functional-coverage': ('functional coverage', fmt(pct(f_hit, f_total)), colour(pct(f_hit, f_total))),
        }
        if mutation is not None:
            score = pct(mutation['killed'], mutation['total'])
            badges['mutation-score'] = ('mutation score', f'{mutation["killed"]}/{mutation["total"]}', colour(score))
        for name, (label, value, col) in badges.items():
            (DOCS / 'badges' / f'{name}.svg').write_text(badge_svg(label, value, col))
        print(f'updated docs/coverage.md and {len(badges)} badges in docs/badges/')

    if args.check:
        problems = []
        if t_fail:
            problems.append(f'{t_fail} tests failed')
        if pct(code_hit, code_total) < MIN_CODE_COVERAGE:
            problems.append(f'code coverage {fmt(pct(code_hit, code_total))} is below {MIN_CODE_COVERAGE}%')
        if pct(f_hit, f_total) < MIN_FUNCTIONAL_COVERAGE:
            problems.append(f'functional coverage {fmt(pct(f_hit, f_total))} is below {MIN_FUNCTIONAL_COVERAGE}%')
        if mutation is not None and pct(mutation['killed'], mutation['total']) < MIN_MUTATION_SCORE:
            problems.append(f'mutation score {mutation["killed"]}/{mutation["total"]}')
        if problems:
            print('COVERAGE CHECK FAILED: ' + '; '.join(problems))
            return 1
        print('coverage check passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
