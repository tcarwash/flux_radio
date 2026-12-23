#!/usr/bin/env python3
"""Run SSB lab modules on a K6 (dummy load) while its AIOC plays audio into the mic input.

  ssb_live_bench.py --port PORT --build ID --out DIR label=module.c[@audio.wav][,DEFINE=V...] ...

The WAV (48 kHz mono) starts a few seconds before the module keys: make it 10 s or so. Each
run is one bounded transmission from a temporary slot 30, recorded with the RTL-SDR; the
module's reports go to LABEL.json. The AIOC sound card is found from the serial port, so
audio can't go to the other radio.
"""
import argparse
import fcntl
import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT)]
from k6_install import Serials                                     # noqa: E402
from k6_live import LiveLink, LiveUnavailable, open_port, serial_lock               # noqa: E402
from k6_rtlsdr_capture import receiver_lease_path                  # noqa: E402
from k6_tx27b_idle_bench import bench_lock                         # noqa: E402
from modem import k6mod                                            # noqa: E402
from ssb_paon_bench import FS, HZ, LO, SLOT, capture                # noqa: E402


def sound_card(port):
    """ALSA card number of the USB device that owns this serial port"""
    tty = os.path.basename(os.path.realpath(port))
    usb = Path(os.path.realpath(f'/sys/class/tty/{tty}/device')).parent
    cards = [os.path.basename(c)[4:] for c in glob.glob(f'{usb}/*/sound/card*')]
    if len(cards) != 1:
        raise SystemExit(f'{port}: {len(cards)} sound cards on its USB device')
    return cards[0]


def build(spec):
    src, *defs = spec.split(',')
    flags = k6mod.CFLAGS + ['-D' + re.sub(r'^TABLES=(.*)', r'SL_TABLES="\1"', d) for d in defs] + [f'-I{ROOT}/c/k6/mod']
    return k6mod.build(src, cflags=flags)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', required=True)
    p.add_argument('--build', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--gain', type=float, default=22.9)
    p.add_argument('--no-sdr', action='store_true')
    p.add_argument('mods', nargs='+')
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    mods = []
    for m in a.mods:
        label, spec = m.split('=', 1)
        spec, _, wav = spec.partition('@')
        if ',' in wav:
            wav, _, defs = wav.partition(',')
            spec += ',' + defs
        mods.append((label, wav, *build(spec)))
        print(label, len(mods[-1][2]), 'bytes', flush=True)
    card = sound_card(a.port)
    lease = receiver_lease_path('00000001')
    with bench_lock(), serial_lock(a.port, operation='SSB live lab'), lease.open('a+b') as lk:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with open_port(SimpleNamespace(port=a.port)) as port:
            link, serials = LiveLink(port), Serials()
            assert link.info()['build_id'].hex() == a.build, 'wrong firmware'
            before = link.status()['vfos'][0]['hz']

            def erase():
                serials.advance_after(link.serial_watermark())
                link.mutate_library(k6mod.image(b'K6ERASE', 0, serials.next(), None, level=1, lib=SLOT, remove=True))
            if SLOT in link.library_directory():
                erase()
            try:
                for label, wav, code, entry in mods:
                    st = link.tune(HZ)
                    assert st['standby_idle'] and not st['transmitting']
                    serials.advance_after(link.serial_watermark())
                    link.mutate_library(k6mod.image(code, entry, serials.next(), None, level=3, lib=SLOT))
                    blocks, errors, ready, stop = [], [], threading.Event(), threading.Event()
                    th = threading.Thread(target=capture, args=(a.gain, blocks, errors, ready, stop))
                    play = None
                    if not a.no_sdr:
                        th.start()
                        assert ready.wait(8) and not errors, errors
                    try:
                        if wav:
                            play = subprocess.Popen(['aplay', '-q', '-D', f'plughw:{card},0', wav],
                                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                            time.sleep(.3)
                            assert play.poll() is None, play.stderr.read()
                        heard = []
                        try:
                            res = link.run_module(SLOT, timeout=12, allow_higher_api=True, on_report=heard.append)
                        except LiveUnavailable as e:         # keep what did arrive
                            res = dict(result=None, reports=heard, error=str(e))
                        time.sleep(.3)
                    finally:
                        stop.set()
                        if play:
                            play.terminate()
                            play.wait(5)
                        if not a.no_sdr:
                            th.join(5)
                        assert not link.status()['transmitting'], 'STILL KEYED'
                        erase()
                    if blocks:
                        np.concatenate(blocks).tofile(a.out / f'{label}.cf32')
                    (a.out / f'{label}.json').write_text(json.dumps(
                        dict(result=res, errors=errors, gain=a.gain, fs=FS, lo=LO, wav=wav), default=str))
                    print(label, res.get('result'), len(res['reports']), res['reports'][:3], errors, flush=True)
            finally:
                link.tune(before)


if __name__ == '__main__':
    main()
