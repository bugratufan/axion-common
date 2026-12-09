#!/usr/bin/env python3
"""
Checks that the documentation agrees with what it documents.

    - every design in examples/ is quoted in docs/source/examples.md, and the
      quoted code is the code of the file,
    - every image a documentation page or the README refers to exists,
    - every waveform scene of tb/bus/doc_waveforms.py has its SVG file and is
      shown on at least one page, and no SVG file is left without a scene,
    - every entity of src/ is mentioned in the documentation.

Exit code 1 on any mismatch.
"""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / 'docs' / 'source'
PAGES = sorted(DOCS.rglob('*.md')) + [ROOT / 'README.md']


def main():
    problems = []
    text = {p: p.read_text() for p in PAGES}
    everything = '\n'.join(text.values())

    # examples
    examples_md = text.get(DOCS / 'examples.md', '')
    for path in sorted((ROOT / 'examples').glob('*.vhd')):
        if path.name.endswith('_tb.vhd'):
            continue
        src = path.read_text()
        code = src[src.index('library ieee;'):].rstrip('\n')
        if code not in examples_md:
            problems.append(f'examples/{path.name}: docs/source/examples.md does not quote the current file')

    # images
    shown = set()
    for page, body in text.items():
        for target in re.findall(r'!\[[^\]]*\]\(([^)]+)\)', body):
            if target.startswith('http'):
                continue
            if not (page.parent / target).exists():
                problems.append(f'{page.relative_to(ROOT)}: image {target} does not exist')
            shown.add((page.parent / target).resolve())

    # waveform scenes
    scenes = re.findall(r"@scene\('[^']+',\s*'([^']+)'", (ROOT / 'tb' / 'bus' / 'doc_waveforms.py').read_text())
    for name in scenes:
        svg = DOCS / 'waveforms' / f'{name}.svg'
        if not svg.exists():
            problems.append(f'waveform scene {name}: {svg.relative_to(ROOT)} is missing (run make waveforms)')
        elif svg.resolve() not in shown:
            problems.append(f'waveform scene {name}: not shown on any page')
    for svg in sorted((DOCS / 'waveforms').glob('*.svg')):
        if svg.stem not in scenes:
            problems.append(f'{svg.relative_to(ROOT)}: no scene of this name in tb/bus/doc_waveforms.py')

    # modules
    for path in sorted((ROOT / 'src').glob('*.vhd')):
        for entity in re.findall(r'^entity\s+(\w+)\s+is', path.read_text(), re.M):
            if entity not in everything:
                problems.append(f'src/{path.name}: entity {entity} is not mentioned in the documentation')

    for p in problems:
        print('MISMATCH  ' + p)
    print(f'{len(scenes)} waveforms, {len(list((ROOT / "examples").glob("*.vhd")))} example files, '
          f'{len(PAGES)} pages, {len(problems)} mismatches')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
