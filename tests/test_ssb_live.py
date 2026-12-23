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
        y = same(x)[8000:24000] * np.hanning(16000)
        # only the voice band counts: the transmitter's filter takes the rest
        p, tones = abs(np.fft.rfft(y))[300:2801] ** 2, np.r_[398:403, 1628:1633]
        gain = 20 * np.log10(np.sqrt(p[tones].sum() / 3 * 8) / 16000 * 2 / amp * 2 / np.sqrt(2))
        assert 10 * np.log10(p[tones].sum() / np.delete(p, tones).sum()) > 40 and abs(gain) < .5, gain
    hiss = np.random.default_rng(1).normal(0, 83, FS * 8)
    f = np.fft.rfftfreq(FS * 6, 1 / FS)
    band = lambda v: (abs(np.fft.rfft(v[-FS * 6:]))[(f > 300) & (f < 2800)] ** 2).sum()    # noqa: E731
    cut = 10 * np.log10(band(hiss) / band(less(hiss)))
    print('hiss cut %.1f dB' % cut)
    assert 10 < cut < 15.5


@pytest.mark.parametrize('small', ['', '#define GT_SMALL\n'])
def test_gate_dt_compensation(tmp_path, small):
    """gate_take normalizes late and jittered timer intervals so comparator DC does not click"""
    (tmp_path / 'gate.c').write_text(
        small + '#define SSB_LIVE_HOST\n#define GT_STEP 6000u\n#define GT_GAIN 7\n#include "ssb_live_gate.h"\n'
        'void run(const uint16_t *t, const uint16_t *a, unsigned n, int16_t *out) {\n'
        '  static gate_mic_t g; gate_mic_t z = {0}; g = z;\n'
        '  g.last.t = t[0], g.last.a = a[0], g.next = (uint16_t)(t[0] + GT_STEP);\n'
        '  for (unsigned i = 1; i < n; i++) {\n'
        '    gate_t now = {t[i], a[i]}; gate_take(&g, now);\n'
        '    out[i - 1] = g.out[(g.n - 1u) & (GT_RING - 1u)];\n  }\n}\n')
    subprocess.run(['cc', '-O2', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined', '-fno-sanitize-recover',
                    '-shared', '-fPIC', '-I' + str(ROOT / 'c/k6/mod'), str(tmp_path / 'gate.c'),
                    '-o', str(tmp_path / 'gate.so')], check=True)
    lib = ctypes.CDLL(str(tmp_path / 'gate.so'))

    def run_stream(dt_seq, dc_frac=0.02, tone_amp=0.0):
        t_acc = np.r_[0.0, np.cumsum(dt_seq)]
        # Exact continuous-time integral of (1 + dc_frac + tone_amp * sin(2*pi*1000*t/96e6)) / 2
        if tone_amp:
            w = 2 * np.pi * 1000.0 / 96e6
            a_acc = 0.5 * ((1.0 + dc_frac) * t_acc - tone_amp / w * (np.cos(w * t_acc) - 1.0))
        else:
            a_acc = 0.5 * (1.0 + dc_frac) * t_acc
        t16 = np.ascontiguousarray(np.round(t_acc).astype(np.int64) & 0xFFFF, np.uint16)
        a16 = np.ascontiguousarray(np.round(a_acc).astype(np.int64) & 0xFFFF, np.uint16)
        out = np.zeros(len(dt_seq), np.int16)
        lib.run(t16.ctypes.data_as(ctypes.c_void_p), a16.ctypes.data_as(ctypes.c_void_p),
                len(t16), out.ctypes.data_as(ctypes.c_void_p))
        return out.astype(float)

    # Pure +2% comparator DC offset with +-40-clock jitter and periodic 95 us (10038-clock) stalls
    rng = np.random.default_rng(7)
    dts = []
    for i in range(6000):
        if i >= 3500 and i % 256 == 1:
            dts.extend([10731, 1269, 6000] if small else [16038, 300, 1962, 7962])   # the small one: the worst seen
        else:
            dts.append(6000 + int(rng.integers(-40, 41)))
    y_dc = run_stream(np.array(dts[:6000], dtype=float), dc_frac=0.02, tone_amp=0.0)
    assert np.abs(y_dc[3500:]).max() < 20

    # 1 kHz tone + +2% DC offset on a fixed 6000-clock grid with +-30-clock jitter and +200-clock late polls
    jitter = rng.integers(-30, 31, 6001)
    jitter[0] = 0
    jitter[3600::256] = 200
    t_grid = np.arange(6001, dtype=float) * 6000.0 + jitter
    y_tone = run_stream(np.diff(t_grid), dc_frac=0.02, tone_amp=0.08)[3500:]
    k = np.exp(2j * np.pi * 1000 * np.arange(len(y_tone)) / FS)
    A = np.stack([k.real, k.imag, np.ones(len(y_tone))], 1)
    err = y_tone - A @ np.linalg.lstsq(A, y_tone, rcond=None)[0]
    snr = 10 * np.log10(np.var(y_tone - err) / np.var(err))
    print('gate jittered tone SNR %.1f dB' % snr)
    assert snr > 48


def test_hiss_suppression_blue_cap(tmp_path):
    """default tilted DN_MOST tracks blue comparator noise in 2-3 kHz without suppressing a steady low tone"""
    (tmp_path / 't.h').write_text(tab.tables('4829')[1])
    (tmp_path / 'dn_def.c').write_text(
        '#include "t.h"\n#include "ssb_live_dsp.h"\n#include "ssb_live_dn.h"\n'
        'void run(int16_t *x, unsigned n) { static dn_t d; dn_init(&d);\n'
        '  for (unsigned i = 0; i + DN_K <= n; i += DN_K) dn_step(&d, x + i); }\n')
    subprocess.run(['cc', '-O2', '-Wall', '-Wno-unused-function', '-Werror', '-fsanitize=undefined', '-fno-sanitize-recover',
                    '-shared', '-fPIC', '-I' + str(ROOT / 'c/k6/mod'), str(tmp_path / 'dn_def.c'),
                    '-o', str(tmp_path / 'dn_def.so')], check=True)
    lib = ctypes.CDLL(str(tmp_path / 'dn_def.so'))

    def run(x):
        y = np.ascontiguousarray(np.round(x), np.int16).copy()
        lib.run(y.ctypes.data_as(ctypes.c_void_p), len(y))
        return y.astype(float)

    # Blue-tilted noise (+4 dB across 200..3000 Hz, std=95 matching 16 kHz comparator silence)
    n = FS * 8
    f = np.fft.rfftfreq(n, 1 / FS)
    tilt = 10 ** (np.clip((f - 200.0) / 2800.0, 0.0, 1.0) * 4.0 / 20.0)
    wn = np.fft.rfft(np.random.default_rng(3).normal(0, 1, n))
    blue = np.fft.irfft(wn * tilt, n)
    blue = blue / blue.std() * 95.0
    out = run(blue)
    f4 = np.fft.rfftfreq(FS * 4, 1 / FS)
    P_in = np.abs(np.fft.rfft(blue[-FS * 4:])) ** 2
    P_out = np.abs(np.fft.rfft(out[-FS * 4:])) ** 2
    lo_cut = 10 * np.log10(P_in[(f4 > 300) & (f4 < 1000)].sum() / P_out[(f4 > 300) & (f4 < 1000)].sum())
    hi_cut = 10 * np.log10(P_in[(f4 > 2000) & (f4 < 2800)].sum() / P_out[(f4 > 2000) & (f4 < 2800)].sum())
    print('blue cap cut: lo=%.1f dB, hi=%.1f dB' % (lo_cut, hi_cut))
    assert lo_cut > 7.5 and hi_cut > 7.5

    # Steady 400 Hz tone well above DN_MOST must not be tracked as noise even after 4 s
    t = np.arange(FS * 5) / FS
    tone = 4000.0 * np.sin(2 * np.pi * 400.0 * t)
    tone_out = run(tone)
    loss_db = 10 * np.log10(np.var(tone[-FS:]) / np.var(tone_out[-FS:]))
    print('steady 400 Hz tone loss %.2f dB' % loss_db)
    assert abs(loss_db) < 0.5


@pytest.mark.parametrize('vhf,cap,full', [(0, 180, 1), (0, 250, 1), (1, 140, 0), (1, 250, 0)])
def test_full_power(tmp_path, vhf, cap, full):
    """the bench K6's tables, on 70 cm with the full power that is off by default: the voice reaches FM's PA target, never passes it, and pauses go quiet"""
    (tmp_path / 'f.c').write_text(
        '#include "ssb_usb_tables.h"\n#include "ssb_live_dsp.h"\n'
        'void run(const int16_t *x, unsigned slots, uint16_t *w, int vhf, int cap) {\n  static sl_t s; uint8_t g;\n'
        '  s.vhf = vhf, s.cap = cap, sl_init(&s);\n  for (unsigned i = 0; i < slots; i++) sl_step(&s, x + SL_K * i, &g, w + i);\n}\n')
    subprocess.run(['cc', '-O2', '-Wall', '-Wextra', '-Wno-unused-const-variable', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover', '-shared', '-fPIC', f'-DSL_FULL={full}', '-I' + str(ROOT / 'c/k6/mod'), str(tmp_path / 'f.c'),
                    '-o', str(tmp_path / 'f.so')], check=True)
    lib = ctypes.CDLL(str(tmp_path / 'f.so'))
    x = np.ascontiguousarray(np.r_[speech(), np.zeros(FS, np.int16), speech()], np.int16)
    w = np.zeros(len(x) // tab.K, np.uint16)
    lib.run(x.ctypes.data_as(ctypes.c_void_p), len(w), w.ctypes.data_as(ctypes.c_void_p), vhf, cap)
    apc, voice = w >> 8, len(speech()) // tab.K
    assert .85 * cap < apc.max() <= cap
    assert apc[voice + 2400:voice + 3900].max() < 80
    if not vhf:
        # a carrier that is on or off, and doesn't chatter: the mic would hear that and keep it on
        on = apc == cap
        assert set(apc[~on]) == {61}
        runs = np.diff(np.flatnonzero(np.diff(on.astype(int))))
        assert runs.min() >= 40


@pytest.mark.parametrize('vhf', [0, 1])
@pytest.mark.parametrize('lsb', [0, 1])
def test_sideband_and_fine_tuning(tmp_path, vhf, lsb):
    """the voice lands on the asked-for side of the dial, moved by exactly the ramp"""
    (tmp_path / 's.c').write_text(
        '#define SL_FULL 0\n#include "ssb_usb_tables.h"\n#include "ssb_live_dsp.h"\n'
        'void run(const int16_t *x, unsigned slots, uint8_t *g, int vhf, int lsb, uint32_t ramp) {\n  static sl_t s; uint16_t w;\n'
        '  s.vhf = vhf, s.cap = 250, sl_init(&s), s.lsb = lsb, s.ramp = ramp + (lsb ? SL_LSB_RAMP : 0u);\n'
        '  for (unsigned i = 0; i < slots; i++) sl_step(&s, x + SL_K * i, g + i, &w);\n}\n')
    subprocess.run(['cc', '-O2', '-w', '-fsanitize=undefined', '-fno-sanitize-recover', '-shared', '-fPIC', '-I' + str(ROOT / 'c/k6/mod'),
                    str(tmp_path / 's.c'), '-o', str(tmp_path / 's.so')], check=True)
    lib = ctypes.CDLL(str(tmp_path / 's.so'))
    text = (ROOT / 'c/k6/mod/ssb_usb_tables.h').read_text()
    adv = np.array([int(v) for v in text.split('sl_adv[] = {')[1].split('}')[0].split(',')])
    x = np.round(8000 * np.cos(2 * np.pi * 1000 * np.arange(FS * 2) / FS)).astype(np.int16)
    g = np.zeros(len(x) // tab.K, np.uint8)
    p = lambda v: v.ctypes.data_as(ctypes.c_void_p)                                   # noqa: E731
    lib.run(p(x), len(g), p(g), vhf, lsb, ctypes.c_uint32(round(37 / tab.RATE * 2 ** 32)))
    hz = np.mean(adv[g[2000:]] * 2 / 65536 * tab.RATE) - (3100 if lsb else 0)
    assert abs(hz - ((-1000 if lsb else 1000) + 37)) < 1, hz
