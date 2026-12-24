"""PTT in SOTTO mode on a compiled virtual K6 (never radiates): the mic's speech goes out as Sotto packets.

Set K6_SIM_SOTTO_PACK to a pack built with the sotto-tx feature pack. The comparator and TIM3 are not
simulated: their counts are computed here and put in the timer registers before each TIM17 interrupt. Says
nothing about real timing, the mic or the signal on the air.
"""
import ctypes as C
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from test_k6_capability_sim import simulated_radio                             # noqa: F401
import k6_live
from k6_install import auto_marker, k6mod
from k6_live import LiveLink
from k6_user_store_migrate import BASE, END, compact

PACK = os.environ.get('K6_SIM_SOTTO_PACK')
SLOT = 7
PERIOD = 12000                                                                 # clocks a sample
STACK = 1152                                                                   # a module's own


@pytest.fixture
def radio(simulated_radio, monkeypatch):                                       # noqa: F811
    if not PACK:
        pytest.skip('set K6_SIM_SOTTO_PACK to a pack built with the sotto-tx pack')
    pack = Path(PACK)
    lock = json.loads((pack / 'pack.lock.json').read_text())
    port = simulated_radio((pack / lock['firmware']['path']).read_bytes(), cable_only=True)
    port.board.fd_regs[0] = 0x4819 if lock['target'] == 'fd6818' else 0x4829
    monkeypatch.setattr(k6_live, 'time', SimpleNamespace(monotonic=port.monotonic, sleep=port.sleep))
    link = LiveLink(port, timeout=3.0, initial_seq=0)

    def install(tables=True, only=('sotto_voice', 'ssb_usb')):
        held = {}
        for i, name in enumerate(only):
            m = next(m for m in lock['modules'] if m['name'] == name)
            code = (pack / m['path']).read_bytes()
            held[SLOT + i] = k6mod.image(code + auto_marker(m['id']), k6mod.bin_entry(code), 100 + i, None,
                                         level=m['api_level'], lib=SLOT + i)
        for row in lock['library_data'] if tables else ():
            held[row['slot']] = k6mod.image((pack / row['path']).read_bytes(), 0, 120, None, lib=row['slot'], cards=True)
        port.board.flash_data[BASE:END] = compact(held)[0]
    return port, link, install


def mode(link):
    return link.status()['vfos'][0]['mode']


def to_sotto(port, link):
    link.tune(446_000_000)
    link.set_mode('CWF', False)
    next_mode(port, link)
    return mode(link)


def next_mode(port, link):
    link.virtual_key('SIDE2', long=True)                                       # MODE, unless the owner changed it
    port.sleep(.5)


def word(board, at):
    return int.from_bytes(board.uc.mem_read(at, 4), 'little')


class Mic:
    """Runs the radio for a while with speech at its mic."""

    def __init__(self, port, pcm):
        from unicorn import UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_PRIMASK, UC_ARM_REG_SP
        self.reg = SimpleNamespace(lr=UC_ARM_REG_LR, pc=UC_ARM_REG_PC, primask=UC_ARM_REG_PRIMASK, sp=UC_ARM_REG_SP)
        self.board, self.want, self.i = port.board, pcm, 0
        self.pcm, self.partial, self.depth, self.low = bytearray(), b'', 0, None
        self.due = None
        self.cnt, self.last, self.frac = 0, 0, 0.
        uc = self.board.uc
        self.back = 0x20010000
        uc.mem_map(self.back, 4096)
        uc.mem_write(self.back, b'\x70\x47')
        self.returned = False

        def back(uc, *_):
            self.returned = True
            uc.emu_stop()
        uc.hook_add(UC_HOOK_CODE, back, begin=self.back, end=self.back)

    def listening(self):
        r = self.board.regs
        return r.get(0x40010000, 2) & 3 == 3 and r.get(0x40014800, 0) & 1 and self.board.nvic_enabled >> 22 & 1

    def interrupt(self, ring):
        b, uc, reg = self.board, self.board.uc, self.reg
        dt = PERIOD + 20 - self.last
        f = (dt + (self.want[self.i] / 4 + 300) * dt / PERIOD) / 2 + self.frac   # with a comparator's offset
        self.cnt, self.frac, self.last = (self.cnt + int(f)) & 0xffff, f - int(f), 20
        b.regs[0x40000424] = self.cnt
        before = uc.mem_read(ring + 640, 1)[0]
        at, save, sp = b.cycles, uc.context_save(), uc.reg_read(reg.sp)
        b.cycles = (int(at) & ~0xffff) | 20                                    # TIM17's count is the cycle count here
        uc.reg_write(reg.sp, (sp - 32) & ~7)
        uc.reg_write(reg.lr, self.back | 1)
        uc.reg_write(reg.pc, word(b, 0x20000098))
        self.returned = False
        while not self.returned:
            b.run(256, 256)
            assert not b.fault, b.fault
        uc.context_restore(save)
        b.cycles = at
        head, tail, off, lost = uc.mem_read(ring + 640, 4)
        assert not lost
        if head != before:
            self.pcm += uc.mem_read(ring + (before & 3) * 160, 160)
        self.partial = bytes(uc.mem_read(ring + (head & 3) * 160, off * 2))
        self.depth = max(self.depth, (head - tail) & 255)
        self.i += 1

    def run(self, seconds, until=lambda: False):
        b = self.board
        end = b.cycles + seconds * 96e6
        while b.cycles < end and not until():
            b.run(1024, 256)
            assert not b.fault, b.fault
            if not self.listening():
                self.due = None
                continue
            sp = b.uc.reg_read(self.reg.sp)
            if self.due is None:
                self.due = b.cycles + PERIOD
                self.floor = sp - 700
                for a in range(self.floor, sp - 200, 4):
                    if self.low is None:
                        b.uc.mem_write(a, b'\x5c' * 4)
                self.low = sp
            while b.cycles >= self.due and self.i < len(self.want) and not b.uc.reg_read(self.reg.primask) & 1:
                self.interrupt(word(b, word(b, 0x200000BC)))
                self.due += PERIOD


def speech(seconds):
    """Something voiced that moves: a buzz with two formants."""
    t = np.arange(int(8000 * seconds)) / 8000
    f = 110 + 25 * np.sin(2 * np.pi * 1.3 * t)
    buzz = sum(np.cos(k * 2 * np.pi * np.cumsum(f) / 8000) * (np.exp(-((k * f - 550) / 200) ** 2) +
               .5 * np.exp(-((k * f - 1500) / 300) ** 2)) for k in range(1, 28))
    x = buzz * (.55 + .45 * np.sin(2 * np.pi * 2.2 * t))
    return x * 1600 / np.sqrt(np.mean(x ** 2))


def native(folder, pcm):
    """The same encoder on this computer."""
    from tools.k6_sotto_module import FIXED, voice_fix
    source, lib = folder / 'slim.c', folder / 'slim.so'
    source.write_text(voice_fix((FIXED / 'sotto_fx_slim.c').read_text()))
    subprocess.run(['cc', '-O2', '-shared', '-fPIC', '-DSOTTO_V36', '-DSOTTO_PITCH_THIRD', '-DFX_NARROW_MUL', f'-I{FIXED}',
                    str(source), str(FIXED / 'fx_tables.c'), '-o', str(lib)], check=True)
    n = C.CDLL(str(lib))
    for f, a in (('slim_enc_init', 1), ('slim_encode10', 3), ('slim_flush', 2)):
        getattr(n, f).argtypes = [C.c_void_p] * a
    state, out, bits = C.create_string_buffer(n.slim_enc_bytes()), C.create_string_buffer(6), bytearray()
    n.slim_enc_init(state)
    pcm = np.pad(pcm, (0, -len(pcm) % 80)).astype('<i2')
    for i in range(0, len(pcm), 80):
        if n.slim_encode10(state, C.create_string_buffer(pcm[i:i + 80].tobytes(), 160), out):
            bits += out.raw
    while n.slim_flush(state, out):
        bits += out.raw
    return bytes(bits)


def on_air(air):
    from sim.k6emu.rf.backend import RFBackend
    from sim.k6emu.rf.virtual_link import AirSource
    from tools.k6_fsk_emulator_replay import receive
    from tools.k6_sotto_virtual_link import decode_session
    rx = RFBackend(AirSource(air, 240_000, air.bursts[0].hz))
    try:
        frames, _ = receive(rx, tune=air.bursts[0].hz, duration=air.bursts[-1].end + .2, frame_bytes=66, threshold=4,
                            poll_us=500, scratch_bytes=16384)
    finally:
        rx.close()
    return decode_session(frames)


def test_mode_offers_sotto_only_while_its_module_is_installed(radio):
    port, link, install = radio

    def round_trip():
        link.set_mode('FM', False)
        seen = [mode(link)]
        while seen.count('FM') < 2:
            next_mode(port, link)
            seen.append(mode(link))
        return seen
    link.tune(446_000_000)
    install(only=('ssb_usb',))
    assert round_trip() == ['FM', 'AM', 'USB', 'CW', 'CWF', 'FM']
    install()
    assert round_trip() == ['FM', 'AM', 'USB', 'CW', 'CWF', 'SOTTO', 'FM']


def press(port, seconds):
    """Was the transmitter keyed while PTT was held?"""
    keyed = False
    port.board.set_gpio('A', 10, 0)
    for _ in range(round(seconds / .02)):
        port.sleep(.02)
        keyed |= bool(port.board.fd_regs[0x30] & 2)
    port.board.set_gpio('A', 10, 1)
    port.sleep(.5)
    return keyed


@pytest.mark.parametrize('missing', ['module', 'tables', 'band'])
def test_ptt_that_cannot_send_sotto_sends_nothing(radio, missing):
    port, link, install = radio
    install()
    assert to_sotto(port, link) == 'SOTTO'
    if missing == 'module':
        install(only=('ssb_usb',))
    elif missing == 'tables':
        install(tables=False)
    else:
        link.tune(462_562_500)
    assert not press(port, 1)
    port.sleep(3)
    assert link.status()['standby_idle'] and mode(link) == 'SOTTO'


def test_same_screen_as_fm(radio):
    port, link, install = radio
    install()
    shots = []
    for name in ('FM', 'SOTTO'):
        to_sotto(port, link) if name == 'SOTTO' else (link.tune(446_000_000), link.set_mode('FM', False))
        port.sleep(1)
        port.board.set_gpio('A', 10, 0)
        port.sleep(.45)
        assert port.board.fd_regs[0x30] & 2
        shots.append(port.board.screen.ppm())
        port.board.set_gpio('A', 10, 1)
        port.sleep(2)
        assert not port.board.fd_regs[0x30] & 2
    changed = sum(a != b for a, b in zip(*shots))
    assert changed == 0


def test_ptt_in_sotto_mode_sends_the_mics_speech(radio, tmp_path):
    from sim.k6emu.rf.virtual_link import Channel, VirtualAir, VirtualTxBackend
    from tools.k6_fsk_virtual_link import HZ
    port, link, install = radio
    board = port.board
    install()
    assert to_sotto(port, link) == 'SOTTO'
    air = VirtualAir(Channel())
    board.rf_backend = VirtualTxBackend(air, 240_000, HZ)
    before = dict(board.fd_regs)
    for over in (1.2, .5):                                                     # and again, with what the first one left
        air.bursts.clear()
        mic = Mic(port, speech(over)) if over == 1.2 else mic
        if over != 1.2:
            mic.want, mic.i, mic.pcm, mic.partial, mic.due = speech(over), 0, bytearray(), b'', None
            mic.cnt, mic.last, mic.frac = 0, 0, 0.
        board.set_gpio('A', 10, 0)
        mic.run(3, until=lambda: mic.i >= len(mic.want))
        assert mic.i == len(mic.want) and board.fd_regs[0x30] & 2
        board.set_gpio('A', 10, 1)
        mic.run(3, until=lambda: not board.fd_regs[0x30] & 2)
        assert not board.fd_regs[0x30] & 2
        heard = np.frombuffer(bytes(mic.pcm) + mic.partial, '<i2')
        bits, session = on_air(air)
        assert session['complete'] and not session['invalid']
        assert all(abs(b.hz - 446_000_000) < 500 for b in air.bursts)      # the bench K6's build corrects its crystal
        assert bits == native(tmp_path, heard)
        assert mic.depth <= 3
        port.sleep(1)
        assert link.status()['standby_idle'] and mode(link) == 'SOTTO'          # it didn't restart
    stack = bytes(board.uc.mem_read(mic.floor, 700))
    print('module stack never used down to', next(i for i, v in enumerate(stack) if v != 0x5c) + mic.floor - (mic.low + 0), 'from its idle depth')
    left = {hex(k): (hex(v), hex(board.fd_regs.get(k, 0))) for k, v in before.items() if board.fd_regs.get(k) != v}
    print('registers changed', left)
