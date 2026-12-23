"""PTT in USB mode on a compiled virtual K6 (never radiates): SSB USB runs, or nothing goes out.

Set K6_SIM_SSB_PACK to a pack built with the ssb feature pack.
"""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_k6_capability_sim import simulated_radio                             # noqa: F401
import k6_live
from k6_install import InstallError, auto_marker, k6mod
from k6_live import LiveLink
from k6_user_store_migrate import BASE, END, compact

SLOT = 4


@pytest.fixture
def radio(simulated_radio, monkeypatch):                                       # noqa: F811
    pack = os.environ.get('K6_SIM_SSB_PACK')
    if not pack:
        pytest.skip('set K6_SIM_SSB_PACK to a pack built with the ssb pack')
    lock = json.loads((Path(pack) / 'pack.lock.json').read_text())
    module = next(m for m in lock['modules'] if m['name'] == 'ssb_usb')
    code = (Path(pack) / module['path']).read_bytes()
    port = simulated_radio((Path(pack) / lock['firmware']['path']).read_bytes(), cable_only=True)
    monkeypatch.setattr(k6_live, 'time', SimpleNamespace(monotonic=port.monotonic, sleep=port.sleep))
    link = LiveLink(port, timeout=3.0, initial_seq=0)

    def install():
        image = k6mod.image(code + auto_marker(module['id']), k6mod.bin_entry(code), 100, None, level=module['api_level'], lib=SLOT)
        port.board.flash_data[BASE:END] = compact({SLOT: image})[0]
    return port, link, install


class Press:
    """The PTT line held, watching whether the radio's transmitter was ever keyed (REG_30 bit 1)."""

    def __init__(self, port):
        self.port, self.keyed = port, False

    def __enter__(self):
        self.port.board.set_gpio('A', 10, 0)
        return self

    def hold(self, seconds):
        for _ in range(round(seconds / .02)):
            self.port.sleep(.02)
            self.keyed |= bool(self.port.board.fd_regs[0x30] & 2)

    def __exit__(self, *_):
        self.port.board.set_gpio('A', 10, 1)
        self.port.sleep(.5)
        assert not self.port.board.fd_regs[0x30] & 2


def press(port, seconds=.6):
    with Press(port) as p:
        p.hold(seconds)
    return p.keyed


def test_fm_ptt_still_transmits(radio):
    port, link, _ = radio
    link.tune(446_000_000)
    assert press(port)


@pytest.mark.parametrize('hz, installed', [(446_000_000, False), (155_000_000, True), (462_562_500, True)])
def test_usb_ptt_without_ssb_sends_nothing(radio, hz, installed):
    port, link, install = radio
    if installed:
        install()
    link.tune(hz)
    link.set_mode('USB', False)
    assert not press(port)
    assert link.status()['standby_idle']


def test_usb_ptt_over_the_cable_sends_nothing(radio):
    port, link, install = radio
    install()
    link.tune(446_000_000)
    link.set_mode('USB', False)
    try:
        link.ptt_hold(b'ptt-1234')
    except InstallError:
        pass
    assert not port.board.fd_regs[0x30] & 2


@pytest.mark.parametrize('hz', [450_000_000, 446_000_000])
def test_usb_ptt_runs_the_module(radio, hz):
    port, link, install = radio
    install()
    link.tune(hz)
    link.set_mode('USB', False)
    before = port.board.screen.snapshot()
    with Press(port) as p:
        p.hold(.6)
        shown = port.board.screen.snapshot()
    assert shown != before
    if hz == 450_000_000:                      # the voice would leave the band
        assert not p.keyed
    port.sleep(2)
    assert link.status()['standby_idle'] and link.status()['vfos'][0]['mode'] == 'USB'
