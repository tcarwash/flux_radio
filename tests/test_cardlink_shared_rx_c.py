"""Shared passive CardLink receiver (c/common/cardlink_rx.h) against the K6 sender format.

The reference frames come from tools/k6_cardlink_rx.py, whose BEGIN/END metadata matches
c/k6/mod/cardlink.c send_card (CRC32 over the whole record). Host only; no radio access.
"""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
sys.path.insert(0, str(ROOT / 'tools'))
import k6_cardlink_rx as rx  # noqa: E402
from test_k6_cardlink_receiver import frames, valid_record, wire  # noqa: E402

CC = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
pytestmark = pytest.mark.skipif(CC is None, reason='host C compiler required')
FLAGS = ['-std=c99', '-Wall', '-Werror', '-I', str(ROOT)]
SOURCES = [str(ROOT / 'c/k6/card_record.c'), str(ROOT / 'c/k6/card_air.c')]


def build(tmp_path: Path, name: str, main: str) -> Path:
    out = tmp_path / name
    subprocess.run([CC, *FLAGS, str(ROOT / main), *SOURCES, '-o', str(out)], check=True)
    return out


@pytest.fixture(scope='module')
def driver(tmp_path_factory):
    return build(tmp_path_factory.mktemp('clrx'), 'drv', 'tests/host_flux_v1/cardlink_rx_feed_driver.c')


def run(driver: Path, data: bytes, swapped=False) -> list[str]:
    args = [str(driver)] + (['s'] if swapped else [])
    return subprocess.run(args, input=data, capture_output=True, check=True).stdout.decode().split()


@pytest.mark.parametrize('swapped', [False, True])
def test_shared_receiver_accepts_k6_sender_metadata(driver, swapped):
    record = valid_record()
    out = run(driver, wire(frames(record)), swapped)
    assert out[-2:] == ['open=0', f'bytes={len(record)}']
    assert out[-3] == '2'


def test_shared_receiver_rejects_inner_crc_only_metadata(driver):
    """The pre-fix convention (CRC over record minus its CRC) must not be accepted."""
    import zlib
    record = valid_record()
    seq = frames(record)
    bad = len(record).to_bytes(2, 'little') + zlib.crc32(record[:-4]).to_bytes(4, 'little') + b'\x01\x00'
    seq[0] = rx.Frame(rx.BEGIN, seq[0].transfer_id, 0, bad)
    seq[-1] = rx.Frame(rx.END, seq[-1].transfer_id, seq[-1].sequence, bad)
    out = run(driver, wire(seq))
    assert '2' not in out and out[-1] == '-6'


def test_shared_receiver_rejects_nonzero_padding(driver):
    record = valid_record()
    seq = frames(record)
    last = seq[-2]
    pad = len(record) % 8
    if pad == 0:
        pytest.skip('record fills its last frame')
    payload = last.payload[:pad] + b'\x01' + last.payload[pad + 1:]
    seq[-2] = rx.Frame(rx.DATA, last.transfer_id, last.sequence, payload)
    assert '2' not in run(driver, wire(seq))


@pytest.mark.parametrize('test', ['test_uv21_cardlink_rx_color.c', 'test_pxk6_rgb565_row.c'])
def test_host_c_suites(tmp_path, test):
    subprocess.run([str(build(tmp_path, 't', f'tests/host_flux_v1/{test}'))], check=True)
