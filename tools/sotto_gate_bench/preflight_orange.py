# preflight_orange.py MODULE: the Orange K6 (0x4819), codebook and deck in the firmware (K6_SOTTO_EMBED=1).
# the bench plan on virtual radios (no hardware): install with the daily firmware's cable
# installer, boot the gate firmware on that same SPI, run the module from the cable, go back.
import sys, time
from pathlib import Path
from types import SimpleNamespace
W = '/storage5/dev/flux-ssb-daily'
sys.path[:0] = [W + '/tools', W, W + '/tests']
import types
try: import pytest
except ImportError:
    m = types.ModuleType('pytest'); m.fixture = lambda f=None, **k: f; m.mark = SimpleNamespace(parametrize=lambda *a, **k: (lambda f: f), skipif=lambda *a, **k: (lambda f: f)); sys.modules['pytest'] = m
import k6_install, k6_live
from k6_install import Cable, CABLE_HANDSHAKE, CMD_END, write_entries
from k6_live import LiveLink
from sim.k6emu.__main__ import K6Board
from test_k6_capability_sim import SimulatedSerial
H = Path('/home/tyler/flux-bench/sotto-orange')
code = Path(sys.argv[1]).read_bytes()
DAILY, GATE = H / 'rollback-37092b9a.bin', H / 'fw.bin'
SPI = Path('/home/tyler/flux-backups/orange-pre-ssbfreq-20261223.bin').read_bytes()

def boot(image, spi, n=70_000_000):
    b = K6Board(image, collect_mmio=False)
    b.flash_data[:len(spi)] = spi; b.fd_regs[0] = 0x4819
    p = SimulatedSerial(b); p.advance(n)
    k6_install.time = SimpleNamespace(monotonic=p.monotonic, sleep=p.sleep, time=time.time)
    k6_live.time = SimpleNamespace(monotonic=p.monotonic, sleep=p.sleep, time=time.time)
    return b, p

def diff(a, b): return [hex(i) for i in range(0, len(a), 4096) if a[i:i+4096] != b[i:i+4096]]

class S:
    n = 0
    def next(self): self.n += 1; return self.n

print('module', len(code))
b, p = boot(DAILY, SPI)
s0 = bytes(b.flash_data)
print('daily boot: sectors changed', diff(SPI, s0))
c = Cable(p, log=print)
assert c.handshake(CABLE_HANDSHAKE, wait=5.0)
print('daily info', c.info(), 'watermark', c.serial_watermark())
print('slots', sorted(c.library_directory()))
s = S(); s.n = c.serial_watermark()
write_entries(c, [dict(kind='module', slot=29, name='SOTTO', id='sotto-gate', level=23, code=code)], None, s, print, True)
s1 = bytes(b.flash_data)
print('install changed', diff(s0, s1), 'slots', sorted(c.library_directory()))
c.call(CMD_END)

b, p = boot(GATE, s1)
s2 = bytes(b.flash_data)
print('gate boot: sectors changed', diff(s1, s2), flush=True)
l = LiveLink(p, timeout=3.0, initial_seq=0)
print('gate info', l.info()); print('gate status', l.status())
print('features', l.capabilities()['features'])
print('cal same', l.read(0xf000, 0x1000) == SPI[0xf000:0x10000], flush=True)
was18 = b.fd_regs.get(0x18,0); print('chip', b.fd_regs.get(0)); print('tuned', l.tune(446000000)); b.fd_regs[0]=0x4819
try: print('run', l.run_module(29, timeout=40, allow_higher_api=True))
except Exception as e: print('run raised', repr(e))
print('status after', l.status(), 'REG30', hex(b.fd_regs.get(0x30,0)), 'REG18', hex(b.fd_regs.get(0x18,0)), 'was', hex(was18))
print('sectors changed', diff(s2, bytes(b.flash_data)), flush=True)
c = Cable(p, log=print)
assert c.handshake(CABLE_HANDSHAKE, wait=5.0)
print('installer session works on the gate firmware; END answer', c.call(CMD_END))

b, p = boot(DAILY, bytes(b.flash_data))
l = LiveLink(p, timeout=3.0, initial_seq=0)
print('daily again', l.info(), l.status(), 'slots', sorted(l.library_directory()))
s.n = l.serial_watermark()
from modem import k6mod
l.mutate_library(k6mod.image(b'K6ERASE', 0, s.next(), None, level=1, lib=29, remove=True))
print('after removal: slots', sorted(l.library_directory()), 'sectors changed since the start', diff(s0, bytes(b.flash_data)))
