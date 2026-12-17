#!/usr/bin/env python3
"""Score an fmssb clip on the host before it goes on air: what a USB receiver should hear.

  mini_fmssb_model.py CAL.json SEQ.h SPEECH.wav --start S [--bias BIAS.json] [--out DIR]

SEQ.h is mini_fmssb.py's header for the same speech (--start and its --secs as given to it);
CAL.json the held-FSK gain table (tools/data/fskhold_cal.json); BIAS.json the bias table
(tools/data/bias_cal.json), needed when SEQ.h carries an envelope (FS_ENV). The model:
  - the carrier at the sequence's place (sample-and-hold at FS_RATE, through CAL.json), heard
    on a dial FS_DIAL_HZ over the plain carrier
  - its level from FS_ENV through BIAS.json, behind the bias node's first-order low-pass
    (--bias-hz, 80 Hz measured in run mini-env2), relative to the module's FS_PA
  - a 300-2800 Hz USB receiver
and prints STOI (pystoi) against the speech in the same band, for the ideal SSB's phase only
(no pause gating), the sequence without its envelope, and with it. It has no noise, drift or
hum, so it reads high: for the 11 s 251_m clip (--start 0.5) 0.55 and 0.64, where the air gave
0.47/0.49 and 0.59/0.61 (runs mini-fmssb5/6). Use it to compare settings before a bench run.
--out DIR writes the three as 8 kHz WAVs (ideal_phase.wav, seq_freq.wav, seq_env.wav).
"""
import argparse
import json
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mini_fmssb as mf  # noqa: E402

FS = 8000
BAND = (300.0, 2800.0)


def parse_h(path):
    """-> (FS_SEQ, FS_ENV or None, {define: int})"""
    t = open(path).read()
    defs = {m.group(1): int(m.group(2)) for m in re.finditer(r"#define (FS_\w+) (-?\d+)u?\b", t)}

    def arr(name):
        m = re.search(name + r"\[[^\]]*\]\s*=\s*\{(.*?)\};", t, re.S)
        return np.array([int(v) for v in re.findall(r"\d+", m.group(1))]) if m else None

    return arr("FS_SEQ"), arr("FS_ENV"), defs


def realized(seq, defs, env, g0=None):
    """the gains the carrier really holds slot by slot: fmssb.c writes REG_36 instead of REG_70
    in slots i % FS_ENV_DIV == 0 (with an envelope), so those hold the slot before's gain;
    slot 0 holds g0 (default FS_SEQ[0], which fmssb.c writes before play)"""
    r = np.array(seq, int)
    div = defs.get("FS_ENV_DIV", 0) if env is not None else 0
    r[0] = r[0] if g0 is None else g0
    if div:
        for i in range(div, len(r), div):
            r[i] = r[i - 1]
    return r


def gain_levels(env, defs, gain_map):
    """Measured gain-code levels relative to the loudest measured code at this bias.

    The first duplicate code is the opening hold; the generator also uses it.
    Unknown or unmeasured values are not silently interpolated.
    """
    row = gain_map["level_db"][str(defs["FS_PA"])]
    levels = {}
    for code, value in zip(gain_map["codes"], row, strict=True):
        if value is not None:
            levels.setdefault(int(code, 16), float(value))
    if not levels or not np.all(np.isfinite(list(levels.values()))):
        raise ValueError("invalid gain calibration")
    ref = max(levels.values())
    try:
        return np.array([levels[int(code)] - ref for code in env])
    except KeyError as exc:
        raise ValueError(f"unmeasured driver gain {exc.args[0]:02X}") from exc


def model(cal, seq, env, defs, bias, bias_hz, up=16, g0=None, *, gain_map=None, gain_hz=None):
    """Offline baseband; envelope writes consume frequency-update slots.

    Missing gain_hz means instantaneous driver response, not a measured value.
    """
    from scipy.signal import lfilter
    g, h = mf.gain_table(cal)
    rate = defs["FS_RATE"]
    fs = rate * up
    hz = np.repeat(np.interp(realized(seq, defs, env, g0).astype(float), g, h) - defs["FS_DIAL_HZ"], up)
    z = np.exp(2j * np.pi * np.cumsum(hz) / fs)
    if env is None:
        return z, fs
    div = defs.get("FS_ENV_DIV", 0)
    if div < 1 or len(env) != (len(seq) + div - 1) // div:
        raise ValueError("invalid envelope schedule")
    if defs.get("FS_ENVG"):
        if gain_map is None:
            raise ValueError("FS_ENVG requires a measured gain-code map")
        lev = gain_levels(env, defs, gain_map)
        cutoff = gain_hz
    else:
        if bias is None:
            return z, fs
        bb = np.array([p[0] for p in bias["level_db"]], float)
        dd = np.array([p[1] for p in bias["level_db"]], float)
        lev = np.interp(env, bb, dd) - np.interp(defs["FS_PA"], bb, dd)
        cutoff = bias_hz
    amp = 10 ** (np.repeat(lev, div * up)[:len(hz)] / 20)
    if cutoff is not None:
        if not np.isfinite(cutoff) or cutoff <= 0:
            raise ValueError("envelope cutoff must be positive and finite")
        a = np.exp(-2 * np.pi * cutoff / fs)
        amp = lfilter([1 - a], [1, -a], amp)
    return z * amp, fs


def osb_db(z, fs):
    """the wanted sideband (+300..+2700 Hz on the dial) over the opposite one (-2700..-300), dB"""
    f = np.fft.fftfreq(len(z), 1 / fs)
    p = np.abs(np.fft.fft(z)) ** 2
    usb = p[(f > 300) & (f < 2700)].sum()
    lsb = p[(f < -300) & (f > -2700)].sum()
    return 10 * np.log10(usb / max(lsb, 1e-30))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cal")
    ap.add_argument("seq")
    ap.add_argument("wav")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--bias", help="tools/data/bias_cal.json (for a clip with FS_ENV)")
    ap.add_argument("--bias-hz", type=float, default=80.0)
    ap.add_argument("--gain-map", help="measured REG36 driver-code map for FS_ENVG")
    ap.add_argument("--gain-hz", type=float, help="assumed first-order driver envelope bandwidth; default instantaneous")
    ap.add_argument("--g0", type=int, default=None, help="the gain slot 0 holds (default FS_SEQ[0], as fmssb.c sets it)")
    ap.add_argument("--out")
    a = ap.parse_args(argv)

    import soundfile as sf
    from pystoi import stoi
    from scipy.signal import butter, hilbert, resample_poly, sosfiltfilt

    seq, env, defs = parse_h(a.seq)
    cal = json.load(open(a.cal))
    bias = json.load(open(a.bias)) if a.bias else None
    x, fs = sf.read(a.wav)
    if x.ndim > 1:
        x = x[:, 0]
    x = resample_poly(x[int(a.start * fs):], FS, fs)
    bp = butter(6, BAND, "bandpass", fs=FS, output="sos")

    def rx(z, zfs):
        y = resample_poly(z, FS, zfs) if zfs != FS else z
        return sosfiltfilt(bp, np.real(y))

    gain_map = json.load(open(a.gain_map)) if a.gain_map else None
    zf, zfs = model(cal, seq, None, defs, None, a.bias_hz, g0=a.g0)
    outs = {"seq_freq": zf}
    if env is not None:
        if defs.get("FS_ENVG") and gain_map is None:
            ap.error("FS_ENVG requires --gain-map")
        if not defs.get("FS_ENVG") and bias is None:
            ap.error("bias envelope requires --bias")
        outs["seq_env"] = model(cal, seq, env, defs, bias, a.bias_hz, g0=a.g0, gain_map=gain_map, gain_hz=a.gain_hz)[0]
    n = min(len(x), len(zf) * FS // zfs)
    ref = sosfiltfilt(bp, x[:n])
    an = hilbert(ref)
    ys = {"ideal_phase": (sosfiltfilt(bp, np.real(np.exp(1j * np.angle(an)))), osb_db(np.exp(1j * np.angle(an)), FS))}
    for k, z in outs.items():
        ys[k] = (rx(z, zfs)[:n], osb_db(z, zfs))
    for k, (y, o) in ys.items():
        print(f"{k:12s} STOI {stoi(ref, y, FS):.3f}  opposite sideband {o:5.1f} dB down")
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            sf.write(os.path.join(a.out, k + ".wav"), 0.8 * y / (np.max(np.abs(y)) + 1e-12), FS)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
