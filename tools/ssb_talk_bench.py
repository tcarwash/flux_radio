#!/usr/bin/env python3
"""Built-in microphone SSB test (c/k6/mod/ssb_talk.c): dummy load, 446 MHz, cable out while talking.

  ssb_talk_bench.py --port PORT --build ID --tables TABLE.h --out DIR [--rehearse N] [--dry]

Loads and starts the module, records with the RTL-SDR, and saves each transmission as
TAKE_n.cf32. Pull the cable once the radio's screen says so and plug it back in at the end:
the module then sends its numbers. --rehearse N sends N
bursts by itself, with the cable in.
"""
import argparse
import fcntl
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT)]
from k6_install import Serials                                     # noqa: E402
from k6_live import LiveLink, open_port, serial_lock               # noqa: E402
from k6_rtlsdr_capture import receiver_lease_path                  # noqa: E402
from k6_tx27b_idle_bench import bench_lock                         # noqa: E402
from modem import k6mod                                            # noqa: E402
from ssb_live_bench import build                                   # noqa: E402
from ssb_paon_bench import FS, HZ, SLOT, capture                   # noqa: E402


def narrow(x, step=16):
    """the 64 kHz around where the radio is heard: the SDR reads about 31 kHz low"""
    n = len(x) // (FS // 10) * (FS // 10)
    t = np.arange(FS // 10)
    h = np.hanning(4 * step + 1)[1:-1]
    out = []
    for i in range(0, n, FS // 10):                       # 280 kHz is a whole number of turns in 0.1 s
        y = np.convolve(x[i:i + FS // 10] * np.exp(2j * np.pi * 280e3 * t / FS), h / h.sum(), 'same')
        out.append(y[::step].astype(np.complex64))
    return np.concatenate(out), FS // step


def bursts(x, least=.3):
    """(start, end) of each transmission in x, in samples. The recording has quiet before the first one."""
    q, rate = narrow(x)
    n = rate // 100
    p = (abs(q[:len(q) // n * n].reshape(-1, n)) ** 2).mean(1)
    on = np.flatnonzero(p > 3 * np.median(p[20:]))
    if not len(on):
        return []
    out = [g for g in np.split(on, np.flatnonzero(np.diff(on) > 80) + 1) if g[-1] - g[0] > least * 100]
    return [(max(0, g[0] - 20) * (FS // 100), (g[-1] + 20) * (FS // 100)) for g in out]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', required=True)
    p.add_argument('--build', required=True)
    p.add_argument('--tables', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--gain', type=float, default=19.7)
    p.add_argument('--rehearse', type=int, default=0)
    p.add_argument('--dry', action='store_true')
    p.add_argument('--define', default='')
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    wait = 20000 if a.rehearse else 240000
    code, entry = build(f'{ROOT}/c/k6/mod/ssb_talk.c,TABLES={a.tables},TK_WAIT={wait}u,TK_REPORT={8000 if a.rehearse else 15000}u'
                        + (',TK_DRY=1' if a.dry else '') + (f',TK_FAKE=1' if a.rehearse else '') + a.define)
    lease = receiver_lease_path('00000001')
    with bench_lock(), serial_lock(a.port, operation='SSB talk test'), lease.open('a+b') as lk:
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
            st = link.tune(HZ)
            assert st['standby_idle'] and not st['transmitting']
            serials.advance_after(link.serial_watermark())
            link.mutate_library(k6mod.image(code, entry, serials.next(), None, level=7, lib=SLOT))
            blocks, errors, ready, stop, heard = [], [], threading.Event(), threading.Event(), []
            th = threading.Thread(target=capture, args=(a.gain, blocks, errors, ready, stop, 345.))
            th.start()
            assert ready.wait(8) and not errors, errors

            print('STARTED: pull the cable, hold PTT, talk at the green light', flush=True)
            try:
                res = link.run_module(SLOT, timeout=330, allow_higher_api=True, on_report=heard.append)
            except Exception as e:                                   # the cable was out: keep the recording
                res = dict(result=None, error=repr(e))
            finally:
                stop.set()
                th.join(5)
            x = np.concatenate(blocks)
            narrow(x)[0].tofile(a.out / 'all-64k.cf32')              # in case a burst is missed
            cut = bursts(x)
            for i, (s, e) in enumerate(cut):
                x[s:e].tofile(a.out / f'TAKE_{i}.cf32')
            note = dict(result=res, heard=sorted(set(heard)), errors=errors, seconds=len(x) / FS,
                        bursts=[(s / FS, e / FS) for s, e in cut])
            (a.out / 'talk.json').write_text(json.dumps(note, default=str))
            print(json.dumps(note, default=str)[:1500], flush=True)
            for _ in range(60):                                      # until the cable is back
                try:
                    assert not link.status()['transmitting'], 'STILL KEYED'
                    break
                except AssertionError:
                    raise
                except Exception:
                    time.sleep(2)
            erase()
            link.tune(before)
            print('radio cleaned up', flush=True)


if __name__ == '__main__':
    main()
