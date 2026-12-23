#!/usr/bin/env python3
"""Enumerate AIOC devices and optionally record RX audio. NEVER opens serial/PTT or plays audio.

Examples:
  python3 tools/k6_aioc_probe.py
  python3 tools/k6_aioc_probe.py --json
  python3 tools/k6_aioc_probe.py --serial e6af84bd --capture-seconds 5
"""
import argparse
import array
import datetime
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import wave

USB_SYSFS = Path("/sys/bus/usb/devices")
SERIAL_DIR = Path("/dev/serial/by-id")


def read_text(path):
    try:
        return path.read_text().strip()
    except (FileNotFoundError, PermissionError, OSError):
        return ""


def beneath(path, ancestor):
    try:
        path.resolve().relative_to(ancestor.resolve())
        return True
    except (OSError, ValueError):
        return False


def children(prefix, root, ancestor):
    if not root.exists():
        return []
    return sorted(
        (p.name for p in root.iterdir()
         if p.name.startswith(prefix) and beneath(p / "device", ancestor)),
        key=lambda name: (len(name), name)
    )


def discover():
    devices = []
    if not USB_SYSFS.exists():
        return devices
    for usb in sorted(USB_SYSFS.iterdir()):
        if read_text(usb / "idVendor").lower() != "1209":
            continue
        if read_text(usb / "idProduct").lower() != "7388":
            continue
        serial = read_text(usb / "serial")
        ttys = children("ttyACM", Path("/sys/class/tty"), usb)
        card_names = children("card", Path("/sys/class/sound"), usb)
        cards = sorted(int(s[4:]) for s in card_names if re.fullmatch(r"card\d+", s))
        hidraws = children("hidraw", Path("/sys/class/hidraw"), usb)
        serial_links = []
        if SERIAL_DIR.exists():
            for link in SERIAL_DIR.iterdir():
                if link.is_symlink() and link.resolve().name in ttys:
                    serial_links.append(str(link))
        devices.append({
            "usb_path": usb.name,
            "vid_pid": "1209:7388",
            "serial": serial,
            "tty": ["/dev/" + tty for tty in ttys],
            "serial_by_id": sorted(serial_links),
            "alsa_card_numbers": cards,
            "alsa_card_ids": [read_text(Path(f"/proc/asound/card{c}/id")) for c in cards],
            "audio_capture": [f"plughw:{c},0" for c in cards],
            "audio_playback": [f"plughw:{c},0" for c in cards],
            "hidraw": ["/dev/" + h for h in hidraws],
            "hidraw_writable": [os.access("/dev/" + h, os.W_OK) for h in hidraws],
        })
    return devices


def measure_wav(path):
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise ValueError("Expected mono 16-bit WAV")
        rate, frames = w.getframerate(), w.getnframes()
        samples = array.array("h", w.readframes(frames))
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        raise ValueError("Empty capture")
    n = len(samples)
    dc = sum(samples) / n
    ac = math.sqrt(sum((x - dc) ** 2 for x in samples) / n)
    peak = max(abs(x) for x in samples)
    def dbfs(v):
        return round(20 * math.log10(v / 32768), 2) if v else None
    return {"sample_rate": rate, "frames": frames, "duration_s": round(n / rate, 3),
            "dc_offset_lsb": round(dc, 2), "ac_rms_dbfs": dbfs(ac),
            "peak_dbfs": dbfs(peak), "nonzero_samples": sum(x != 0 for x in samples)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--serial", help="Select one AIOC by its USB serial number")
    ap.add_argument("--json", action="store_true", help="Print JSON report")
    ap.add_argument("--capture-seconds", type=int, default=0,
                    help="Optional RECEIVE-ONLY ALSA capture duration (1-60 s)")
    ap.add_argument("--output", type=Path, help="Path for optional RX WAV")
    args = ap.parse_args()
    if args.capture_seconds < 0 or args.capture_seconds > 60:
        ap.error("--capture-seconds must be between 1 and 60")
    if args.output and not args.capture_seconds:
        ap.error("--output requires --capture-seconds")

    devices = discover()
    if args.serial:
        devices = [d for d in devices if d["serial"].lower() == args.serial.lower()]
    if not devices:
        ap.error("No matching AIOC (1209:7388) detected")

    if args.capture_seconds:
        if len(devices) != 1:
            ap.error("Multiple AIOCs present: specify --serial")
        d = devices[0]
        if len(d["alsa_card_numbers"]) != 1:
            ap.error("Expected exactly one ALSA sound card on the selected AIOC")
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        output = args.output or Path(f"/tmp/aioc_rx_{d['serial']}_{timestamp}.wav")
        if output.exists():
            ap.error(f"Refusing to overwrite {output}")
        output.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["arecord", "-D", d["audio_capture"][0], "-f", "S16_LE", "-r", "48000",
               "-c", "1", "-d", str(args.capture_seconds), "-q", str(output)]
        try:
            subprocess.run(cmd, check=True)
        except (subprocess.CalledProcessError, OSError) as exc:
            ap.error(f"ALSA RX capture failed: {exc}")
        d["capture"] = {"file": str(output), **measure_wav(output)}

    if args.json:
        print(json.dumps(devices, indent=2))
    else:
        for d in devices:
            print(f"AIOC {d['serial']} at USB {d['usb_path']}")
            print("  serial by-id:", ", ".join(d["serial_by_id"]) or "(none)")
            print("  tty:", ", ".join(d["tty"]) or "(none)")
            print("  RX capture / TX playback:", ", ".join(d["audio_capture"]) or "(none)")
            print("  HID PTT interface:", ", ".join(d["hidraw"]) or "(none)",
                  f"(writable: {d['hidraw_writable']})")
            if "capture" in d:
                print("  RX recording:", json.dumps(d["capture"], sort_keys=True))
                level = d["capture"]["ac_rms_dbfs"]
                if level is not None and level < -60:
                    print("  CAUTION: very low non-DC RX audio; check radio volume, squelch, connector seating and AIOC configuration.")
        print("Read-only: no serial open, PTT, firmware changes, or audio playback.")


if __name__ == "__main__":
    main()
