# session.py MODULE OUTDIR SDRGAIN MAXSECONDS: PTT session. Made from bench.py; commands (key K, shot, stop) as lines in OUTDIR/cmd.
# bench.py: bench K6, dummy load, 446.000 low power. Holds the bench lock from
# start to end: backup, install MODULE in slot 29 (cable installer), flash the gate firmware, one over per WAV with
# the RTL-SDR recording, then flash the SAME firmware back, remove slot 29, restore the VFO, compare the SPI.
import sys, time, threading, subprocess, hashlib, glob, os, wave, json, numpy as np
from pathlib import Path
from types import SimpleNamespace
W = '/storage5/dev/flux-ssb-daily'; sys.path[:0] = [W + '/tools', W]
from k6_install import Serials, Cable, CABLE_HANDSHAKE, CMD_END, flash, open_cable, write_entries, backup
from k6_live import LiveLink, open_port, serial_lock
from k6_tx27b_idle_bench import bench_lock, Refused
from k6_build_identity import image_build_id
from modem import k6mod
import SoapySDR
from SoapySDR import SOAPY_SDR_RX as RX, SOAPY_SDR_CF32 as CF
ORANGE = os.getenv('K6_BENCH') == 'orange'   # K6_BENCH=orange: the Orange K6 (0x4819) instead of the bench one
H = Path('/home/tyler/flux-bench/' + ('sotto-orange' if ORANGE else 'sotto-gate')); GATE = (H / 'fw.bin').read_bytes()
P = '/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04'; CAL = 'bf770e495c9e'
if ORANGE: P, CAL = P.replace('e6af84bd', '2bbaa2ec'), 'f1279d31e3b4'
HZ = 446000000; SLOT = 29
code = Path(sys.argv[1]).read_bytes(); out = Path(sys.argv[2]); gain = float(sys.argv[3]); MAXS = float(sys.argv[4])
out.mkdir(parents=True)
def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)
images = {}
for f in glob.glob(str(H / 'rollback-*.bin')) + glob.glob('/storage5/dev/*/.local/*/firmware.bin'):
    d = Path(f).read_bytes()
    try: images.setdefault(image_build_id(d), (f, d))
    except ValueError: pass
GATE_ID = image_build_id(GATE)

def opened(): return open_port(SimpleNamespace(port=P))
def who(l):
    got = hashlib.sha256(l.read(0xf000, 0x1000)).hexdigest(); assert got.startswith(CAL), 'other radio'
    return l.info()['build_id'].hex()
def wait_up(want):
    last = None
    for _ in range(60):
        time.sleep(.5)
        try:
            with opened() as port:
                l = LiveLink(port); b = who(l); st = l.status()
                if b != want: raise RuntimeError(f'build {b}, wanted {want}')
                return st
        except AssertionError: raise
        except Exception as e: last = e
    raise SystemExit(f'radio did not come back as {want}: {last!r}')
def reflash(image, want):
    with opened() as port:
        if not open_cable(port, log, wait=5.0): raise RuntimeError('cable handshake failed; nothing flashed')
        flash(port, image, None, 'cable', log=lambda *a, **k: None)
    st = wait_up(want); log('running', want, st); return st

def over(i, spec):
    name, _, db = spec.partition(':'); w = wave.open(name); x = np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, w.getnchannels())[:, 0] * 10 ** (float(db or 0) / 20)
    f = out / f'in{i}.wav'; o = wave.open(str(f), 'w'); o.setnchannels(1); o.setsampwidth(2); o.setframerate(w.getframerate())
    o.writeframes(np.clip(x, -32767, 32767).astype('<i2').tobytes()); o.close()
    d = sdr; d.setSampleRate(RX, 0, 1024000); d.setFrequency(RX, 0, HZ + 250000); d.setGainMode(RX, 0, False); d.setGain(RX, 0, gain)
    got, stop = [], threading.Event()
    def cap():
        s = d.setupStream(RX, CF); d.activateStream(s); b = np.empty(65536, np.complex64)
        while not stop.is_set():
            r = d.readStream(s, [b], len(b), timeoutUs=1000000).ret
            if r > 0: got.append(b[:r].copy())
        d.deactivateStream(s); d.closeStream(s)
    with opened() as port:
        l = LiveLink(port); st = l.status(); assert st['standby_idle'] and not st['transmitting'], st
        th = threading.Thread(target=cap); th.start(); time.sleep(.6)
        play = subprocess.Popen(['aplay', '-q', '-D', f'plughw:{card},0', str(f)], stderr=subprocess.DEVNULL); t = time.time()
        try: res = l.run_module(SLOT, timeout=40, allow_higher_api=True)
        except Exception as e: res = repr(e)
        log(f'over {i} {spec} -> {res} in {time.time() - t:.1f} s'); time.sleep(.4); stop.set(); th.join(5); play.terminate(); play.wait()
        log('  after', l.status())
    np.concatenate(got).tofile(out / f'air{i}.cf32')

def session():
    from PIL import Image
    d = sdr; d.setSampleRate(RX, 0, 1024000); d.setFrequency(RX, 0, HZ + 250000); d.setGainMode(RX, 0, False); d.setGain(RX, 0, gain)
    st = d.setupStream(RX, CF); d.activateStream(st); buf = np.empty(65536, np.complex64); rot = np.exp(2j * np.pi * np.arange(65536) * 281640 / 1024000)   # where the carrier really lands: this RTL tunes 31.6 kHz off here
    keep = open(out / 'all_128k.ci16', 'wb')   # everything, in case the trigger misses an over; +31.64 kHz from dec.py's view
    cmd = out / 'cmd'; cmd.write_text(''); done = 0; pre = []; cur = None; n = 0; quiet = 0; floor = None; t0 = time.time(); told = 0; log('SESSION READY')
    while time.time() - t0 < MAXS:
        r = d.readStream(st, [buf], len(buf), timeoutUs=1000000).ret
        if r > 0:
            x = buf[:r].copy(); z = (x * rot[:r])[:r // 8 * 8].reshape(-1, 8).mean(1); np.clip(np.stack([z.real, z.imag], 1) * 16000, -32767, 32767).astype('<i2').tofile(keep)
            y = z[:len(z) // 4 * 4].reshape(-1, 4).mean(1); p = float(np.mean(np.abs(y) ** 2))   # 32 kHz around the carrier
            floor = p if floor is None else min(p, floor * 1.02); on = p > floor * 10
            if time.time() - told > 60: told = time.time(); log(f'level {10 * np.log10(p):.0f} dB, quiet {10 * np.log10(floor):.0f} dB')
            if cur is None:
                pre = (pre + [x])[-6:]
                if on: cur = list(pre); quiet = 0; log('on the air')
            else:
                cur.append(x); quiet = 0 if on else quiet + 1
                if quiet > 8:
                    f = out / f'air{n}.cf32'; np.concatenate(cur).tofile(f); log('over', n, f'{sum(map(len, cur)) / 1024000:.1f} s'); n += 1; cur = None; pre = []
                    subprocess.Popen(f'cd {H}; {sys.executable} dec.py {f} >> {out}/dec.txt 2>&1; /storage5/dev/phonelink/.voice-venv/bin/python wh.py {f.with_suffix(".wav")} >> {out}/dec.txt 2>&1', shell=True)
        L = cmd.read_text().split('\n')[:-1]
        for c in L[done:]:
            done += 1; log('cmd', c)
            if c == 'stop': d.deactivateStream(st); d.closeStream(st); return
            try:
                with opened() as port:
                    l = LiveLink(port)
                    if c.startswith('key '): log(l.virtual_key(*c.split()[1:2]))
                    if c.startswith('long '): log(l.virtual_key(c.split()[1], long=True))
                    if c.startswith('listen '):     # MENU, then the radio's own log lines, sending nothing
                        log(l.virtual_key('MENU')); t9 = time.time(); raw = b''; port.timeout = .2
                        while time.time() - t9 < float(c.split()[1]): raw += port.read(4096)
                        log('radio said', [bytes(q for q in z if 31 < q < 127).decode() for z in raw.split(b'\n') if b'K6' in z])
                    if c == 'status': log(l.status())
                    if c == 'shot':
                        b = np.frombuffer(l.screenshot(), np.uint8).reshape(8, 128); im = np.unpackbits(b[:, None, :], axis=1, bitorder='little').reshape(64, 128)
                        Image.fromarray(np.where(im, 0, 255).astype(np.uint8)).resize((512, 256), 0).save(out / f'shot{done}.png'); log('shot', done)
            except Exception as e: log('failed', repr(e))
    d.deactivateStream(st); d.closeStream(st); log('time is up')

tty = os.path.basename(os.path.realpath(P)); usb = Path(os.path.realpath(f'/sys/class/tty/{tty}/device')).parent
card = os.path.basename(glob.glob(f'{usb}/*/sound/card*')[0])[4:]
t0 = time.time(); log('waiting for the bench')
while True:
    lock = bench_lock()
    try: lock.__enter__(); break
    except Refused:
        if time.time() - t0 > 5000: raise
        time.sleep(.25)
try:
    for k in range(240):   # another bench script can hold the SDR while it waits for the lock
        try: sdr = SoapySDR.Device('driver=rtlsdr'); break
        except RuntimeError: time.sleep(.25)
    log('SDR ready')
    with serial_lock(P, operation='sotto bench'):
        with opened() as port:
            l, s = LiveLink(port), Serials(); was_id = who(l); st = l.status(); was = st['vfos'][st['master']]
            log('build', was_id, 'VFO', was, 'slots', sorted(l.library_directory()))
            assert not st['transmitting'] and st['standby_idle'] and SLOT not in l.library_directory() and 28 not in l.library_directory()
            assert was_id in images, 'no file for the running firmware'
            back_file, back = images[was_id]; assert back.count(k6mod.PLACEHOLDER) == 0; log('goes back to', back_file)
            bk = Path(f'/home/tyler/flux-backups/{"orange" if ORANGE else "bench"}-pre-sotto-{time.strftime("%Y%m%d-%H%M")}.bin')
            before = None if os.getenv('FAST') else backup(l, str(bk), log=lambda *a, **k: None); log('backup', bk if before else 'skipped')
            c = open_cable(port, log, wait=5.0); assert c
            installed = flashed = False
            try:
                s.advance_after(c.serial_watermark()); installed = True
                write_entries(c, [dict(kind='module', slot=SLOT, name='SOTTO', id='sotto-gate', level=23, code=code),
                                  dict(kind='module', slot=28, name='SOTTO TEST', id='sotto-test', level=23, code=(H / ('m8.bin' if ORANGE else 'v2/m8.bin')).read_bytes())], None, s, log, True)
            finally: c.call(CMD_END)
        try:
            wait_up(was_id); flashed = True; reflash(GATE, GATE_ID)
            with opened() as port:
                l = LiveLink(port); l.tune(HZ); log('mode', l.set_mode('FM', False))
            session()
        finally:
            for k in range(1200):
                try: reflash(back, was_id); break
                except Exception as e: (k % 20 == 0) and log('restore attempt', k, repr(e)); time.sleep(3)
            with opened() as port:
                l, s = LiveLink(port), Serials()
                for q in (SLOT, 28):
                    if q in l.library_directory():
                        s.advance_after(l.serial_watermark()); l.mutate_library(k6mod.image(b'K6ERASE', 0, s.next(), None, level=1, lib=q, remove=True))
                l.tune(was['hz']); l.set_mode(was['mode'], was['wide']); time.sleep(1)
                st = l.status(); after = before and backup(l, str(out / 'spi-after.bin'), log=lambda *a, **k: None)
                log('end build', l.info()['build_id'].hex(), 'tx', st['transmitting'], st['vfos'][st['master']], 'slots', sorted(l.library_directory()))
                if before: log('SPI sectors that differ from the backup', [hex(i) for i in range(0, len(before), 4096) if before[i:i+4096] != after[i:i+4096]])
finally: lock.__exit__(None, None, None)
