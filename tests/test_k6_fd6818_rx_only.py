"""Cross-build and actually emulate isolated original-FD6818 K6 receiver."""
from pathlib import Path
import contextlib
import io
import json
import re
import subprocess
import sys

import pytest

ROOT=Path(__file__).resolve().parents[1]
IMG=ROOT/'radios/k6/fd6818/build/flux-k6-fd6818-rx-only.bin'
RECEIPT=IMG.parent/'build-receipt.json'

@pytest.fixture(scope='module')
def image():
    subprocess.run([sys.executable, str(ROOT/'tools/flux_k6_fd6818.py')],cwd=ROOT,check=True)
    report=json.loads(RECEIPT.read_text())
    assert report['image_bytes'] < 122880 and report['flash_allowed'] is False
    assert report['target']=='k6-fd6818'
    return IMG


@pytest.mark.parametrize('chip,allowed',[(0x4819,True),(0x4829,False),(0xffff,False)])
def test_chip_guard_and_rx_path(image,chip,allowed):
    from sim.k6emu.__main__ import K6Board
    b=K6Board(image,collect_mmio=False)
    # Deliberately start with chip-select low: the firmware must idle it.
    b.gpio_odr['B'] &= ~(1 << 3)
    b.fd_regs[0]=chip
    b.fd_regs[0x67]=(104<<1)    # synthetic -70 dBm, matching K6 estimate.
    with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO())):
        b.run(1_800_000)
    uart=bytes(b.uart_tx).decode('ascii',errors='replace')
    assert f'CHIP {chip:04X}' in uart
    assert "FLUX K6 FD6818 RX LCD" in uart
    assert "LCD INIT" in uart and "LCD DRAW INITIAL" in uart
    assert b.fault is None and b.powered_off is False
    assert not b.flash_wel and b.flash_command is None
    assert len(b.lcd_trace) > 1000
    assert len(b.spi_tx[0x40013000]) == 0  # external NOR SPI1 never accessed
    assert sum(x.bit_count() for row in b.screen.ram for x in row) > 200
    assert b.gpio_odr["F"] & 0x80  # backlight PF7 high
    assert not any(addr == 0x30 and val & 0x000e for addr,val in b.fd_writes)
    assert not any(addr == 0x30 and val & 0x0002 for addr,val in b.fd_writes)
    if allowed:
        assert 'RX START 162550000' in uart
        assert 'RX 162550000 -70' in uart
        assert len(b.fd_writes)>15
        assert b.gpio_odr['A'] & (1<<14) and not b.gpio_odr['A'] & (1<<13)
    else:
        assert 'RX START' not in uart and not b.fd_writes
