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


def test_usb_ptt_shows_the_same_screen_as_fm(radio):
    port, link, install = radio
    install()
    port.board.fd_regs[0] = 0x4829                 # the module looks for its chip
    link.tune(446_000_000)
    link.set_mode('FM', False)
    port.sleep(1)
    port.board.set_gpio('A', 10, 0)
    port.sleep(.2)
    fm = port.board.screen.ppm()
    port.board.set_gpio('A', 10, 1)
    port.sleep(1)
    link.set_mode('USB', False)
    port.sleep(1)
    port.board.set_gpio('A', 10, 0)                # the simulated chip has no mic stream, so this over never ends
    port.sleep(.5)
    usb, keyed = port.board.screen.ppm(), port.board.fd_regs[0x30] & 2
    assert keyed
    port.sleep(1)
    assert port.board.screen.ppm() == usb          # no module screen comes up later
    assert usb == fm


def test_usb_ptt_too_close_to_the_band_edge_sends_nothing(radio):
    port, link, install = radio
    install()
    port.board.fd_regs[0] = 0x4829
    link.tune(450_000_000)                         # the voice would leave the band
    link.set_mode('USB', False)
    assert not press(port)
    port.sleep(2)
    assert link.status()['standby_idle'] and link.status()['vfos'][0]['mode'] == 'USB'


def test_usb_receives_through_the_narrow_filter_and_fm_does_not(radio):
    port, link, _ = radio
    regs = port.board.fd_regs
    link.tune(446_000_000)

    def filters():
        """REG_43 by mode (REG_3D is 0 in USB). Dual watch goes back and forth between the two VFOs."""
        seen = {}
        for _ in range(100):
            port.sleep(.01)
            if regs[0x30] == 0xbff1:                # receiving, not halfway through a change
                seen.setdefault('USB' if regs[0x3d] == 0 else 'FM', set()).add(regs[0x43])
        return seen

    link.set_mode('USB', False)
    assert filters() == {'USB': {0x4048}, 'FM': {0x3028}}
    link.set_mode('FM', False)
    assert filters() == {'FM': {0x3028}}


def test_tuning_by_100_hz(radio):
    port, link, _ = radio
    link.tune(446_000_000)
    link.set_mode('USB', False)

    def keys(*names):
        for name in names:
            link.virtual_key(name)
            port.sleep(.3)

    def dial():
        return link.status()['vfos'][0]['hz']
    keys('UP')
    assert dial() == 446_010_000                   # 10 kHz after a restart
    keys('DOWN', 'MENU', 'MENU', 'MENU', 'DOWN', 'MENU')                      # MENU > SETTINGS > RADIO > STEP
    keys(*['DOWN'] * 5, 'MENU', 'EXIT', 'EXIT', 'EXIT')
    port.sleep(.5)
    keys('UP')
    assert dial() == 446_000_100
    keys('DOWN', 'DOWN')
    assert dial() == 445_999_900
