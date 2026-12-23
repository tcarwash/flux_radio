#!/usr/bin/env python3
"""Built-in microphone SSB test (c/k6/mod/ssb_talk.c): dummy load, 446 MHz, cable out while talking.

  ssb_talk_bench.py --port PORT --build ID --tables TABLE.h --out DIR [--press N] [--dry]

Loads and starts the module, records with the RTL-SDR, and saves each transmission as
TAKE_n.cf32. Pull the cable once the radio's screen says so and plug it back in at the end:
the module then sends its numbers. --press N holds the PTT line from here instead (a UART
break), as a rehearsal with the cable in.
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


def bursts(x, least=.3):
    """(start, end) of each transmission in x, in samples: 10 ms blocks well over the usual power"""
    n = FS // 100
    p = (abs(x[:len(x) // n * n].reshape(-1, n) - x[:FS].mean()) ** 2).mean(1)
    on = np.flatnonzero(p > 6 * np.median(p))
    if not len(on):
        return []
    out = [g for g in np.split(on, np.flatnonzero(np.diff(on) > 80) + 1) if g[-1] - g[0] > least * 100]
    return [(max(0, g[0] - 20) * n, (g[-1] + 20) * n) for g in out]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', required=True)
    p.add_argument('--build', required=True)
    p.add_argument('--tables', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--gain', type=float, default=22.9)
    p.add_argument('--press', type=int, default=0)
    p.add_argument('--dry', action='store_true')
    p.add_argument('--define', default='')
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    wait = 20000 if a.press else 120000
    code, entry = build(f'{ROOT}/c/k6/mod/ssb_talk.c,TABLES={a.tables},TK_WAIT={wait}u'
                        + (',TK_DRY=1' if a.dry else '') + a.define)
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
            th = threading.Thread(target=capture, args=(a.gain, blocks, errors, ready, stop, 230.))
            th.start()
            assert ready.wait(8) and not errors, errors

            def press():
                for _ in range(a.press):
                    time.sleep(2.5)
                    port.break_condition = True
                    time.sleep(4.5)
                    port.break_condition = False
            if a.press:
                threading.Thread(target=press, daemon=True).start()
            print('STARTED: pull the cable, hold PTT, talk at the green light', flush=True)
            try:
                res = link.run_module(SLOT, timeout=200, allow_higher_api=True, on_report=heard.append)
            except Exception as e:                                   # the cable was out: keep the recording
                res = dict(result=None, error=repr(e))
            finally:
                stop.set()
                th.join(5)
            x = np.concatenate(blocks)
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
