#!/usr/bin/env python3
"""Offline, non-destructive hardware-test gate. Never opens a serial port."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SPI_BYTES = 2 * 1024 * 1024
TESTS = [
    'tests/test_k6_starter_install.py',
    'tests/test_k6_memory_radio.py',
    'tests/test_k6_memory_fault_matrix.py',
    'tests/test_k6_pack_install.py',
    'tests/test_k6_system_pages.py',
]


def check_backup(path):
    p = Path(path)
    if not p.is_file():
        raise ValueError('SPI backup not found')
    if p.stat().st_size != SPI_BYTES:
        raise ValueError(f'expected {SPI_BYTES} backup bytes, got {p.stat().st_size}')
    digest = hashlib.file_digest(p.open('rb'), 'sha256').hexdigest()
    return {'bytes': SPI_BYTES, 'sha256': digest, 'path': str(p.resolve())}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--backup', type=Path, help='existing radio-specific 2 MiB SPI backup (read only)')
    ap.add_argument('--run-tests', action='store_true', help='run offline safety/emulator tests')
    ap.add_argument('--report', type=Path, help='write local JSON report (contains backup path; do not publish)')
    args = ap.parse_args(argv)
    result = {'mode': 'offline-read-only', 'serial_opened': False, 'flash_written': False,
              'tests': 'not run', 'backup': 'not provided', 'hardware_ready': False}
    if args.backup:
        try:
            result['backup'] = check_backup(args.backup)
        except (OSError, ValueError) as exc:
            result['backup'] = {'error': str(exc)}
    if args.run_tests:
        proc = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--disable-warnings', *TESTS], cwd=ROOT, check=False)
        result['tests'] = 'passed' if proc.returncode == 0 else f'failed (exit {proc.returncode})'
    # Hardware readiness is intentionally never automatically granted: board/chip,
    # battery, cable, recovery path, and capability attestation need human review.
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    return int(isinstance(result['backup'], dict) and 'error' in result['backup'] or
               isinstance(result['tests'], str) and result['tests'].startswith('failed'))


if __name__ == '__main__':
    raise SystemExit(main())
