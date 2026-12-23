#!/usr/bin/env python3
"""Write the constants c/k6/mod/ssb_live_dsp.h needs for one radio: ssb_live_tables.py 4829|4819 OUT.h

Levels in the gain control (peak_min, quiet) are dB at the filter's output: a tone of A counts
is 76.8 + 20 log10(A). The bench K6's mic input alone gives about 110 with the comparator (PA off); a
tone from the AIOC at L dBFS gives about 161.6 + L.

They come from the same measurements as ssb_paon_gen.py: the driver codes, the held-FSK
frequency table and the fitted PA-loop model.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy.signal import firwin

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tools/upstream_ssb')]
import mini_fmssb as mf                                            # noqa: E402
from ssb_paon_gen import CHIPS                                     # noqa: E402
from ssb_paon_model import KNOTS                                   # noqa: E402

RATE, K = 4000, 4                      # slots a second, audio samples a slot
MODELS = {'4829': 'bench-4829.json', '4819': 'orange-4819.json'}
# skip: at the bench K6's strongest code, 0xa2, the PA now and then sends 10 dB too much for one slot, and its
# loop then takes milliseconds to settle. Not seen at any weaker code. The Orange has not been checked for it.
# bias: at the PA's natural gate bias the next code down, 0x9a, does the same on 1 visit in 4, a buzz on the front of
# words. 6 dB less bias stopped it (4 dB nearly did), for 5 dB less output.
DEFAULTS = {'4829': dict(trim=-1.6, bias=-6.0, skip=1), '4819': dict(trim=-5.0, bias=-4.0, skip=0)}


def tables(chip, lo=300, hi=2800, dial=1200, taps=96, trim=None, bias=None, smooth=1.0, emph=1.0, late=None,
           clip=0.0, release=10.0, peak_min=126.0, quiet=116.0, apc_max=0x58, input_gain=1.0, rate=RATE, k=K, am_us=1860, skip=None,
           comp=0.3, boost=15.0, tilt=0.0):
    c, m = CHIPS[chip], json.loads((ROOT / 'docs/evidence/ssb-loop-models' / MODELS[chip]).read_text())
    skip = DEFAULTS[chip]['skip'] if skip is None else skip
    c = dict(c, codes=c['codes'][skip:])               # leave the strongest driver codes out
    trim = DEFAULTS[chip]['trim'] if trim is None else trim
    bias = DEFAULTS[chip]['bias'] if bias is None else bias
    fs, dt = rate * k, 1000 / rate
    # REG_70 reaches the air am_us after REG_36: whole slots of delay, then a point inside the slot.
    d = am_us * 1e-6 * rate
    late = int(d + .12) + 1 if late is None else late
    am_at = float(np.clip(d - late + 1, .1, .88))
    ahead = max(5, round(rate / 500))
    span = 2 * ahead + 1
    # Band-pass with no mirror image: the oldest sample comes first.
    h = firwin(taps, (hi - lo) / 2, fs=fs, window=('kaiser', 5.0))
    h = h * np.exp(2j * np.pi * (hi + lo) / 2 * (np.arange(taps) - (taps - 1) / 2) / fs)
    if tilt:                                           # dB an octave over the band
        n = 4096
        f = np.fft.fftfreq(n, 1 / fs)
        w = np.where((f >= lo) & (f <= hi), (np.maximum(f, 1) / hi) ** (tilt / 6.02), 0)
        h = np.fft.ifft(w * np.exp(-1j * np.pi * f / fs * (taps - 1)))[:taps] * np.kaiser(taps, 5.0)
    h = np.conj(h) * 2 ** 15 / abs(h.real).sum() * .98 * input_gain
    # the C code keeps one half: the other is its mirror image, negated for the imaginary part
    assert taps % 2 == 0 and (np.round(h) == np.conj(np.round(h))[::-1]).all()
    g, f = mf.gain_table(json.loads(c['cal'].read_text()))
    f = np.interp(np.arange(97), g, f) - dial
    adv = np.round(f / rate * 65536 * c['clock'] / 2).astype(int)
    adv = adv[adv < 32768]
    knots = np.array([m['m%d' % i] for i in range(len(KNOTS))])
    lo_db, n_db = -40, 50
    cur = np.round(256 * np.interp(np.arange(n_db) + lo_db, KNOTS, knots)).astype(int)
    w = np.hanning(int(2 * smooth / dt) | 1)
    w = np.r_[np.zeros((span - len(w)) // 2), w / w.sum(), np.zeros((span - len(w)) // 2)]
    pad = np.r_[0, w, 0]
    # newest first; plus the slope over two slots times the target filter's time constant
    t = np.round(4096 * (w + emph * m['ts'] / (2 * dt) * (pad[2:] - pad[:-2]))).astype(int)
    t[ahead] += 4096 - t.sum()
    codes, sub = c['codes'], dt / 2
    q8 = lambda v: int(round(256 * v))                                  # noqa: E731
    q12 = lambda v: int(round(4096 * v))                                # noqa: E731
    arr = lambda t, n, v: 'static const %s %s[] = {%s};\n' % (t, n, ', '.join(str(int(q)) for q in v))  # noqa: E731
    return dict(chip=chip, codes=codes, model=m, h=h, adv=adv, late=late, ahead=ahead, rate=rate, k=k, trim=trim, bias=bias), (
        '/* tools/ssb_live_tables.py %s */\n#include <stdint.h>\n' % chip +
        ''.join('#define %s %s\n' % kv for kv in (
            ('SL_CHIP', '0x%su' % chip), ('SL_OFF', '%#xu' % c['off']), ('SL_K', '%du' % k), ('SL_AHEAD', '%du' % ahead), ('SL_TAPS', '%du' % taps),
            ('SL_RATE', '%du' % rate), ('SL_SLOT', '%du' % round(16e6 / rate)), ('SL_AM_AT', '%du' % round(16e6 / rate * am_at)), ('SL_CODES', len(codes)), ('SL_GAINS', len(adv)), ('SL_LATE', '%du' % late),
            ('SL_MAP_LO', '(%d)' % lo_db), ('SL_MAP_N', n_db), ('SL_KB', q12(m['kb'])), ('SL_TS', q12(1 - np.exp(-sub / m['ts']))),
            ('SL_UP', q12(sub * m['gup'])), ('SL_DOWN', q12(sub * m['gdn'])), ('SL_BIAS', '(%d)' % q8(bias)),
            ('SL_TRIM', '(%d)' % q8(trim)), ('SL_CLIP', q8(clip)), ('SL_RELEASE', int(round(release / rate * 65536))),
            ('SL_PEAK_MIN', int(peak_min)), ('SL_QUIET', q8(quiet)), ('SL_COMP', int(round(256 * comp))), ('SL_BOOST', q8(boost)), ('SL_FADE', int(round(100 / rate * 256))), ('SL_APC_MAX', apc_max), ('SL_REST_APC', int(round(cur[0] / 256 + m['kb'] * bias))),
            ('SL_WINDOW', int(round(.5 * 65536 - (hi + lo) / 2 / rate * 65536))))) +
        arr('int16_t', 'sl_ci', np.round(h.real)[:taps // 2]) + arr('int16_t', 'sl_cq', np.round(h.imag)[:taps // 2]) +
        arr('int16_t', 'sl_adv', adv) + arr('int16_t', 'sl_map', cur) + arr('int16_t', 'sl_smooth', t) +
        arr('uint8_t', 'sl_drv', [q[0] for q in codes]) + arr('int16_t', 'sl_lv', [q8(q[1]) for q in codes]) +
        arr('uint16_t', 'sl_pm', [round(q[2] / 360 * 65536) % 65536 for q in codes]))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('chip', choices=('4829', '4819'))
    p.add_argument('out')
    for k, d in dict(lo=300, hi=2800, dial=1200, smooth=1.0, emph=1.0, clip=0.0, release=10.0, peak_min=126.0, quiet=116.0,
                     input_gain=1.0, comp=0.3, boost=15.0, tilt=0.0).items():
        p.add_argument('--' + k.replace('_', '-'), type=float, default=d)
    p.add_argument('--trim', type=float)
    p.add_argument('--bias', type=float)
    p.add_argument('--late', type=int, help='slots')
    p.add_argument('--am-us', type=float, default=1860)
    p.add_argument('--rate', type=int, default=RATE, help='slots a second')
    p.add_argument('--k', type=int, default=K, help='audio samples a slot')
    p.add_argument('--skip', type=int, help='strongest driver codes to leave out')
    p.add_argument('--taps', type=int, default=96)
    a = vars(p.parse_args())
    chip, out = a.pop('chip'), a.pop('out')
    Path(out).write_text(tables(chip, **a)[1])
