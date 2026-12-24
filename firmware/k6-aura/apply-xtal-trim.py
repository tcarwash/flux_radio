#!/usr/bin/env python3
"""K6_XTAL_TRIM=n: correct one radio's crystal by n tenths of a ppm, on receive and transmit, in every mode.

The factory calibration byte moves the frequency in steps of 0.5 ppm (223 Hz at 446 MHz), which is too coarse
for SSB. This shifts the table those steps come from, so the calibration itself is left alone. A negative n
lowers the frequency. It is for the radio it was measured on: docs/ssb-frequency-20261223.md. Costs no flash.

  apply-xtal-trim.py AURA_PORT
"""
import os
import re
import sys
from pathlib import Path


def table(s, trim):
    m = re.search(r'(const XTAL_ADJUST_TABLE: \[u32; 17\] = \[)([^\]]*)(\];)', s)
    old = [int(v) for v in m[2].replace('\n', ' ').split(',') if v.strip()] if m else None
    if old != [40, 35, 30, 25, 20, 15, 10, 5, 0, 5, 10, 15, 20, 25, 30, 35, 40]:
        raise SystemExit('apply-xtal-trim: the crystal table changed')
    # entries up to 8 are taken off the frequency, later ones are added
    new = [max(0, v - trim if i <= 8 else v + trim) for i, v in enumerate(old)]
    return s[:m.start()] + m[1] + ', '.join(map(str, new)) + m[3] + s[m.end():]


def main():
    try:
        trim = int(os.getenv('K6_XTAL_TRIM', '0'))
    except ValueError:
        trim = 99
    if not -20 <= trim <= 20:
        raise SystemExit('K6_XTAL_TRIM must be -20 to 20 (tenths of a ppm)')
    if not trim:
        return
    b_chip = 'fd6818b' in os.getenv('K6_AURA_FEATURES', '').split(',')
    p = Path(sys.argv[1]) / 'src/drivers' / ('fd6818b.rs' if b_chip else 'fd6818.rs')
    s = p.read_text()
    if '// K6_XTAL_TRIM' in s:
        return  # the build script passes its patch list twice
    p.write_text(table(s, trim).replace('const XTAL_ADJUST_TABLE', f'// K6_XTAL_TRIM={trim}\nconst XTAL_ADJUST_TABLE', 1))


if __name__ == '__main__':
    main()
