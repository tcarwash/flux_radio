#!/usr/bin/env python3
"""Bounded K6 external-microphone tone smoke test using an AIOC and dummy load.

Default is PREVIEW ONLY. No radio port opens, PTT, or audio playback unless
--execute and --dummy-load-confirmed are explicitly provided.
This is analog FM audio input qualification, NOT a Sotto/GP0 codec test.

Example (ATTENDED BENCH ONLY):
  python3 tools/k6_aioc_tone_tx.py --serial e6af84bd --execute --dummy-load-confirmed
"""
from __future__ import annotations
import argparse
import array
import contextlib
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import wave

import serial

from k6_aioc_probe import discover
from k6_port_lock import serial_lock


def write_tone(path: Path, rate: int, hz: float, duration: float, dbfs: float):
    n = round(rate * duration)
    amplitude = 32760.0 * (10.0 ** (dbfs / 20.0))
    edge = min(round(rate * 0.012), n // 8)
    samples = array.array("h")
    for k in range(n):
        envelope = min(1.0, k / max(edge, 1), (n - 1 - k) / max(edge, 1))
        v = int(round(amplitude * envelope * math.sin(2 * math.pi * hz * k / rate)))
        samples.append(v)
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return dict(pcm_samples=n, max_abs=max(abs(x) for x in samples))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial", required=True, help="AIOC USB serial number")
    p.add_argument("--execute", action="store_true", help="Actually activate bounded PTT and play audio")
    p.add_argument("--dummy-load-confirmed", action="store_true")
    p.add_argument("--duration", type=float, default=1.0)
    p.add_argument("--frequency", type=float, default=1000.0)
    p.add_argument("--level-dbfs", type=float, default=-30.0)
    a = p.parse_args()
    if not 0.1 <= a.duration <= 1.5:
        p.error("Duration is limited to 0.1..1.5 seconds")
    if not 250 <= a.frequency <= 2500:
        p.error("Frequency must be 250..2500 Hz")
    if not -60 <= a.level_dbfs <= -6:
        p.error("Output level must be -60..-6 dBFS (maximum peak half-scale)")
    dev = [d for d in discover() if d["serial"] == a.serial]
    if len(dev) != 1:
        p.error("Expected exactly one AIOC matching --serial")
    d = dev[0]
    if len(d["serial_by_id"]) != 1 or len(d["alsa_card_numbers"]) != 1:
        p.error("AIOC does not have one unambiguous stable serial and ALSA device")
    port = d["serial_by_id"][0]
    device = d["audio_playback"][0]
    print(f"AIOC {a.serial}: PTT={port}, audio={device}, "
          f"tone={a.frequency}Hz duration={a.duration}s level={a.level_dbfs}dBFS", flush=True)
    if not a.execute:
        print("PREVIEW ONLY: no serial, PTT, or audio output accessed.", flush=True)
        return
    if not a.dummy_load_confirmed:
        p.error("--execute requires --dummy-load-confirmed")
    with tempfile.TemporaryDirectory(prefix="flux-aioc-tone-") as tmp:
        wavpath = Path(tmp) / "tone.wav"
        metrics = write_tone(wavpath, 48000, a.frequency, a.duration, a.level_dbfs)
        print(f"Prepared audio: {metrics}", flush=True)
        # Prefer controlling DTR from the OFF state before opening the port.
        # On AIOC firmware >= 1.2, PTT is DTR=1 + RTS=0.
        # DTR=0 also dekeys older firmware that ignores RTS.
        with serial_lock(port, operation="bounded AIOC dummy-load FM tone test"):
            ctl = serial.Serial(port=None, baudrate=115200, timeout=0.1,
                                write_timeout=0.1, exclusive=True)
            ctl.dtr = False
            ctl.rts = True
            ctl.port = port
            proc = None
            try:
                ctl.open()
                ctl.dtr = False
                ctl.rts = True
                def watchdog(_sig, _frame):
                    raise TimeoutError("AIOC PTT watchdog fired")
                old_alarm = signal.signal(signal.SIGALRM, watchdog)
                signal.setitimer(signal.ITIMER_REAL, 5.0)
                try:
                    time.sleep(0.12)
                    print("PTT_ON", flush=True)
                    ctl.rts = False
                    ctl.dtr = True
                    time.sleep(0.18)
                    proc = subprocess.Popen(
                        ["aplay", "-q", "-D", device, str(wavpath)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.PIPE,
                    )
                    _, err = proc.communicate(timeout=a.duration + 1.5)
                    if proc.returncode:
                        raise RuntimeError("ALSA playback failed: " + err.decode(errors="replace")[-300:])
                    time.sleep(0.15)
                finally:
                    # OFF is fail-safe for both old and new AIOC PTT firmware.
                    ctl.dtr = False
                    ctl.rts = True
                    print("PTT_OFF", flush=True)
                    signal.setitimer(signal.ITIMER_REAL, 0.0)
                    signal.signal(signal.SIGALRM, old_alarm)
            finally:
                if proc is not None and proc.poll() is None:
                    proc.kill()
                    proc.wait()
                if ctl.is_open:
                    ctl.dtr = False
                    ctl.rts = True
                    ctl.close()
        print("TX_TONE_COMPLETE: serial closed, PTT commanded OFF", flush=True)


if __name__ == "__main__":
    main()
