#!/usr/bin/env python3
"""Run one-shot SSB lab modules on a K6 (dummy load) while an RTL-SDR records IQ.

  ssb_paon_bench.py --port PORT --build ID --out DIR label=module.c ...

Each module gets a temporary slot 30, one bounded transmission, and is removed
again. The radio must already run the lab firmware named by --build.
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

FS, LO, HZ, SLOT = 1_024_000, 446_250_000, 446_000_000, 30


def capture(gain, blocks, errors, ready, stop, limit=20.0):
    import SoapySDR as sd
    from SoapySDR import SOAPY_SDR_CF32, SOAPY_SDR_RX as RX
    try:
        found = sd.Device.enumerate('driver=rtlsdr')
        if len(found) != 1:
            raise RuntimeError(f'{len(found)} RTL-SDRs')
        x = sd.Device(found[0])
        x.setSampleRate(RX, 0, FS)
        x.setFrequency(RX, 0, LO)
        x.setGainMode(RX, 0, False)
        x.setGain(RX, 0, gain)
        st = x.setupStream(RX, SOAPY_SDR_CF32)
        x.activateStream(st)
        try:
            buf, n, t = np.empty(16384, np.complex64), 0, time.monotonic()
            while not stop.is_set() and time.monotonic() - t < limit:
                r = x.readStream(st, [buf], len(buf), timeoutUs=500000)
                if r.ret <= 0:
                    raise RuntimeError(f'SDR read {r.ret}')
                blocks.append(buf[:r.ret].copy())
                n += r.ret
                if n >= FS // 3:
                    ready.set()
        finally:
            x.deactivateStream(st)
            x.closeStream(st)
    except Exception as e:  # reported by the caller
        errors.append(repr(e))
        ready.set()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--port', required=True)
    p.add_argument('--build', required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--gain', type=float, default=16.6)
    p.add_argument('mods', nargs='+')
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    mods = [(m.split('=')[0], *k6mod.build(m.split('=')[1])) for m in a.mods]
    lease = receiver_lease_path('00000001')
    with bench_lock(), serial_lock(a.port, operation='SSB PA-on lab'), lease.open('a+b') as lk:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with open_port(SimpleNamespace(port=a.port)) as port:
            link, serials = LiveLink(port), Serials()
            assert link.info()['build_id'].hex() == a.build, 'wrong firmware'
            before = link.status()['vfos'][0]['hz']
            if SLOT in link.library_directory():     # left by a run whose cable link dropped
                serials.advance_after(link.serial_watermark())
                link.mutate_library(k6mod.image(b'K6ERASE', 0, serials.next(), None, level=1, lib=SLOT, remove=True))
                print('removed a leftover slot 30 module', flush=True)
            try:
                for label, code, entry in mods:
                    assert SLOT not in link.library_directory()
                    st = link.tune(HZ)
                    assert st['standby_idle'] and not st['transmitting']
                    serials.advance_after(link.serial_watermark())
                    link.mutate_library(k6mod.image(code, entry, serials.next(), None, level=3, lib=SLOT))
                    blocks, errors, ready, stop = [], [], threading.Event(), threading.Event()
                    th = threading.Thread(target=capture, args=(a.gain, blocks, errors, ready, stop))
                    th.start()
                    try:
                        assert ready.wait(8) and not errors, errors
                        res = link.run_module(SLOT, timeout=12, allow_higher_api=True)
                        time.sleep(.3)
                    finally:
                        stop.set()
                        th.join(5)
                        assert not link.status()['transmitting'], 'STILL KEYED'
                        serials.advance_after(link.serial_watermark())
                        link.mutate_library(k6mod.image(b'K6ERASE', 0, serials.next(), None, level=1,
                                                        lib=SLOT, remove=True))
                    z = np.concatenate(blocks)
                    z.tofile(a.out / f'{label}.cf32')
                    (a.out / f'{label}.json').write_text(json.dumps(
                        dict(result=res, errors=errors, gain=a.gain, fs=FS, lo=LO,
                             samples=len(z), peak=float(abs(z).max())), default=str))
                    print(label, res.get('result'), res.get('reports'), errors, 'peak %.3f' % abs(z).max(), flush=True)
            finally:
                link.tune(before)


if __name__ == '__main__':
    main()
