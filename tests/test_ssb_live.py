"""The live SSB voice processing (c/k6/mod/ssb_live_dsp.h, ssb_live_mic.h) on the PC.

The C code runs on recorded speech; its REG_70 and REG_36 commands then drive the measured
actuator tables and the fitted PA-loop model, and the result is compared with ideal SSB.
"""
import ctypes
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tools/upstream_ssb')]
scipy_signal = pytest.importorskip('scipy.signal')
import ssb_live_tables as tab                                      # noqa: E402
from ssb_paon_gen import SPEECH                                    # noqa: E402
from ssb_paon_model import NAMES, simulate                         # noqa: E402

FS = tab.RATE * tab.K


def library(tmp, chip, twice=1, **opts):
    info, text = tab.tables(chip, **opts)
    (tmp / 't.h').write_text(text)
    (tmp / 'w.c').write_text(
        '#define SSB_LIVE_HOST\n#define SL_TWICE %d\n#include "t.h"\n#include "ssb_live_dsp.h"\n#include "ssb_live_mic.h"\n'
        'void run(const int16_t *x, unsigned slots, uint8_t *g, uint16_t *w) {\n  static sl_t s; sl_init(&s);\n'
        '  for (unsigned i = 0; i < slots; i++) sl_step(&s, x + SL_K * i, g + i, w + i);\n}\n'
        'int slot_k(void) { return SL_K; }\n'
        'int polar(int i, int q, int *level) { return sl_polar(i, q, level); }\n'
        'void audio(uint8_t *raw, const uint8_t *bits, unsigned n, const unsigned *ends, unsigned slots, int16_t *out) {\n'
        '  static mic_t m; mic_t z = {0}; unsigned p = 0, s = 0; m = z;\n'
        '  while (p < n && s < slots) {\n    for (unsigned c = 0; c < MIC_CH; c++) raw[c * MIC_RAW + (p & (MIC_RAW - 1))] = bits[p * MIC_CH + c];\n'
        '    p++; if (p %% 97 == 0) mic_count(&m, raw, p, 99);\n'
        '    if (p >= ends[s] + 100) { mic_count(&m, raw, p, 99); mic_slot(&m, ends[s], out + SL_K * s, SL_K, 65536 / SL_K); s++; }\n  }\n}\n' % twice)
    subprocess.run(['cc', '-O2', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined', '-fno-sanitize-recover', '-shared', '-fPIC',
                    '-I' + str(ROOT / 'c/k6/mod'), str(tmp / 'w.c'), '-o', str(tmp / 'w.so')], check=True)
    return info, ctypes.CDLL(str(tmp / 'w.so'))


def speech(seconds=2.0, start=0.0, peak=8000):
    x = np.fromfile(SPEECH, np.int16).astype(float)[int(start * 8000):][:int(seconds * 8000)]
    x = scipy_signal.resample_poly(x, FS, 8000)
    return np.round(x / abs(x).max() * peak).astype(np.int16)


def commands(lib, x):
    n = len(x) // lib.slot_k()
    g, w = np.zeros(n, np.uint8), np.zeros(n, np.uint16)
    x = np.ascontiguousarray(x, np.int16)
    lib.run(x.ctypes.data_as(ctypes.c_void_p), n, g.ctypes.data_as(ctypes.c_void_p), w.ctypes.data_as(ctypes.c_void_p))
    return g, w


def on_air(info, g, w, up=8):
    """what the radio would send: slots * up complex samples, dial at 0 Hz"""
    level = {c[0]: (c[1], c[2]) for c in info['codes']}
    lv, pm = np.array([level[v & 255] for v in w]).T
    b = simulate(np.array([info['model'][k] for k in NAMES]), lv[None], (w >> 8)[None].astype(float), 1000 / info['rate'])[0]
    # A REG_36 word goes out with the step that is SL_LATE - 1 after the phase it belongs to.
    amp, pm = np.roll(lv + b, 1 - info['late']), np.roll(pm, 1 - info['late'])
    f = np.repeat(info['adv'][g] * 2 / 65536 / up, up)
    return 10 ** (np.repeat(amp, up) / 20) * np.exp(2j * np.pi * (np.cumsum(f) - f / 2) + 1j * np.radians(np.repeat(pm, up)))


def quality(info, x, q, lo=300, hi=2800, up=8):
    """signal to distortion and opposite sideband, dB, against the voice as the radio's own filter hears it"""
    z = np.convolve(x, np.conj(info['h']))[:len(x)]
    z = scipy_signal.resample_poly(z, up, info['k'])
    lag = (info['ahead'] + 1) * up
    z = np.r_[np.zeros(lag), z[:len(q) - lag]]
    skip = 4000
    z, q = z[skip:], q[skip:]
    # the gain control rides slowly: compare in blocks of 100 ms
    rate = info['rate']
    m, e = rate * up // 10, np.zeros(len(q), complex)
    for i in range(0, len(q), m):
        s = slice(i, i + m)
        e[s] = q[s] - np.vdot(z[s], q[s]) / max(np.vdot(z[s], z[s]).real, 1e-9) * z[s]
    F, W = np.fft.fftfreq(len(q), 1 / (rate * up)), np.hanning(len(q))
    pw = lambda v, a, b: (abs(np.fft.fft(v * W))[(F > a) & (F < b)] ** 2).sum()       # noqa: E731
    s = pw(q, lo - 50, hi + 50)
    return 10 * np.log10(s / pw(e, lo - 50, hi + 50)), 10 * np.log10(s / pw(q, -hi, -lo))


def test_polar(tmp_path):
    _, lib = library(tmp_path, '4829')
    rng, lv = np.random.default_rng(1), ctypes.c_int()
    for r in (300, 5e3, 1e6, 2e8):
        for a in rng.uniform(0, 1, 50):
            i, q = int(r * np.cos(2 * np.pi * a)), int(r * np.sin(2 * np.pi * a))
            got = lib.polar(i, q, ctypes.byref(lv)) / 65536
            assert abs((got - a + .5) % 1 - .5) < (2e-3 if r > 1000 else 1e-2)
            assert abs(lv.value / 256 - 20 * np.log10(r * 1.64676)) < (.05 if r > 1000 else .4)


@pytest.mark.parametrize('chip,sd,opp', [('4829', 8.8, 19), ('4819', 8.8, 18)])
def test_speech(tmp_path, chip, sd, opp):
    info, lib = library(tmp_path, chip)
    x = speech()
    g, w = commands(lib, x)
    top = {'4829': 0xb4, '4819': 0xaa}[chip]
    assert (w >> 8).max() <= top and (w >> 8).max() <= 0x58 and (w >> 8).min() >= 0x36
    assert set(w & 255) <= {c[0] for c in info['codes']}
    got = quality(info, x, on_air(info, g, w))
    print(chip, 'S/D %.1f dB, opposite sideband %.1f dB' % got)
    assert got[0] > sd and got[1] > opp


def test_level_control(tmp_path):
    """30 dB quieter speech comes out at the same level; hiss after normal speech is pushed down"""
    _, lib = library(tmp_path, '4829')
    loud, quiet = (commands(lib, speech(peak=p))[1][1000:] for p in (16000, 500))
    top = lambda w: np.isin(w & 255, (0xa2, 0x9a, 0x98)).mean()                       # noqa: E731
    assert abs(top(loud) - top(quiet)) < .03
    # The mic input's own noise is let through at a low level, because muting it took quiet consonants with it.
    hiss = np.random.default_rng(1).normal(0, 83, 30000)
    low = lambda w: np.isin(w & 255, (0x88, 0x82, 0x81, 0x80)).mean()                   # noqa: E731
    alone = low(commands(lib, hiss.astype(np.int16))[1][1000:])
    after = low(commands(lib, np.r_[speech(peak=8000), hiss].astype(np.int16))[1][8000:][400:2400])
    print('hiss: lowest four output codes %.2f of the time alone, %.2f in the half second after speech' % (alone, after))
    assert after > .95


def test_mic_stream(tmp_path):
    """a 1 kHz tone through a second-order 1-bit converter, sampled at an uneven rate"""
    _, lib = library(tmp_path, '4829')
    clock, rate, secs = 6.5e6, 5.45e6, .06
    n = int(clock * secs)
    u = .06 * np.sin(2 * np.pi * 1000 * np.arange(n) / clock)
    y, a, b = np.empty(n, np.uint8), 0.0, 0.0
    v = 1.0
    for i, s in enumerate(u.tolist()):
        a += s - v
        b += a - v
        v = 1.0 if b >= 0 else -1.0
        y[i] = v > 0
    ch, slots = 3, int(secs * tab.RATE) - 3
    # The real copy rate wanders with bus load: +-2 % here.
    m = int(rate * secs)
    t = np.cumsum(1 / rate / (1 + .02 * np.sin(2 * np.pi * 37 * np.arange(m) / rate)))
    bits = np.stack([y[np.minimum(((t + k / 3 / rate) * clock).astype(int), n - 1)] for k in range(ch)], 1) * 2
    ends = np.searchsorted(t, (np.arange(slots) + 1) / tab.RATE).astype(np.uint32)
    out, raw = np.zeros(slots * tab.K, np.int16), np.zeros(2048 * ch, np.uint8)
    bits = np.ascontiguousarray(bits, np.uint8)
    p = lambda v: v.ctypes.data_as(ctypes.c_void_p)                                   # noqa: E731
    lib.audio(p(raw), p(bits), m, p(ends), slots, p(out))
    x = out[300:].astype(float)
    k = np.exp(2j * np.pi * 1000 * np.arange(len(x)) / FS)
    A = np.stack([k.real, k.imag, np.ones(len(x))], 1)
    e = x - A @ np.linalg.lstsq(A, x, rcond=None)[0]
    f, pw = np.fft.rfftfreq(len(e), 1 / FS), abs(np.fft.rfft(e * np.hanning(len(e)))) ** 2 / (np.hanning(len(e)) ** 2).sum() / len(e) * 2
    snr = 10 * np.log10(np.var(x - e) / pw[(f > 300) & (f < 1800)].sum())
    print('mic tone SNR %.1f dB, %.0f peak' % (snr, abs(x).max()))
    assert snr > 14


def test_hiss_suppression(tmp_path):
    """ssb_live_dn.h passes sound through unharmed with no reduction asked for, and turns steady hiss down"""
    def build(floor):
        name = 'dn%d' % -floor
        (tmp_path / (name + '.c')).write_text(
            '#include "t.h"\n#include "ssb_live_dsp.h"\n#define DN_FLOOR (%d)\n#define DN_MOST 32767\n#include "ssb_live_dn.h"\n' % floor +
            'void run(int16_t *x, unsigned n) { static dn_t d; dn_init(&d);\n'
            '  for (unsigned i = 0; i + DN_K <= n; i += DN_K) dn_step(&d, x + i); }\n')
        subprocess.run(['cc', '-O2', '-Wall', '-Wno-unused-function', '-Werror', '-fsanitize=undefined', '-fno-sanitize-recover', '-shared',
                        '-fPIC', '-I' + str(ROOT / 'c/k6/mod'), str(tmp_path / (name + '.c')), '-o', str(tmp_path / (name + '.so'))], check=True)
        lib = ctypes.CDLL(str(tmp_path / (name + '.so')))

        def run(x):
            y = np.ascontiguousarray(np.round(x), np.int16).copy()
            lib.run(y.ctypes.data_as(ctypes.c_void_p), len(y))
            return y.astype(float)
        return run

    (tmp_path / 't.h').write_text(tab.tables('4829')[1])
    same, less = build(0), build(-15 * 256)
    t = np.arange(FS * 2) / FS
    for amp in (30000, 1700, 170):
        x = np.round(amp / 2 * (np.sin(2 * np.pi * 700 * t) + np.sin(2 * np.pi * 1930 * t)))
        err = same(x)[4384:] - x[4000:-384]
        assert 10 * np.log10((x ** 2).mean() / (err ** 2).mean()) > 43
    hiss = np.random.default_rng(1).normal(0, 83, FS * 8)
    f = np.fft.rfftfreq(FS * 6, 1 / FS)
    band = lambda v: (abs(np.fft.rfft(v[-FS * 6:]))[(f > 300) & (f < 2800)] ** 2).sum()    # noqa: E731
    cut = 10 * np.log10(band(hiss) / band(less(hiss)))
    print('hiss cut %.1f dB' % cut)
    assert 10 < cut < 15.5
