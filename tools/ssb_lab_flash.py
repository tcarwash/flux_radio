#!/usr/bin/env python3
"""Flash an image over live cable after checking which radio is on the port.

  ssb_lab_flash.py PORT IMAGE CALIBRATION_SHA_PREFIX
"""
import hashlib
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT)]
from k6_install import flash, open_cable                 # noqa: E402
from k6_live import LiveLink, open_port, serial_lock      # noqa: E402
from k6_tx27b_idle_bench import bench_lock                # noqa: E402
from modem import k6mod                                   # noqa: E402

port_name, image, cal = sys.argv[1], Path(sys.argv[2]).read_bytes(), sys.argv[3]
assert len(cal) >= 8
assert image.count(k6mod.PLACEHOLDER) == 0, 'image needs a key; use k6_install.py'
with bench_lock(), serial_lock(port_name, operation='SSB lab flash'):
    with open_port(SimpleNamespace(port=port_name)) as port:
        link = LiveLink(port)
        got = hashlib.sha256(link.read(0xf000, 0x1000)).hexdigest()
        assert got.startswith(cal), f'different radio on this port: {got[:12]}'
        assert not link.status()['transmitting']
        print('was', link.info()['build_id'].hex(), flush=True)
        if not open_cable(port, print, wait=3.0):
            raise SystemExit('cable handshake failed; nothing flashed')
        flash(port, image, None, 'cable', log=lambda *a, **k: None)
    for _ in range(30):
        time.sleep(.5)
        try:
            with open_port(SimpleNamespace(port=port_name)) as port:
                link = LiveLink(port)
                now = link.info()['build_id'].hex()
                assert hashlib.sha256(link.read(0xf000, 0x1000)).hexdigest() == got, 'calibration changed'
                print('now', now, link.status(), flush=True)
                break
        except AssertionError:
            raise
        except Exception as e:
            last = e
    else:
        raise SystemExit(f'radio did not come back: {last!r}')
