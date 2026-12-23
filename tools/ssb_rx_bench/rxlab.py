"""Receive-only bench runs for SSB on the K6. Nothing here keys a transmitter.

  rxlab.py AIOC CAL OUT tap [--hz HZ] [--define D ...]     the IF tap, two readers (ssb_rx_tap.c)
  rxlab.py AIOC CAL OUT audio STEPS.json                   the radio's own audio, step by step
  rxlab.py AIOC CAL OUT live STEPS.json [--define D ...]   the software receiver, recorded (ssb_rx_live.c)

AIOC is the cable's USB serial number, CAL the start of the calibration sector's SHA-256 (the right
radio), OUT a new folder. STEPS.json: {"mode": "USB", "wide": false, "regs": ["2b", ...],
"steps": [{"name": .., "ms": 2000, "hz": 446000000, "set": {"2b": "0100"}}, ...]}
For live: {"steps": [{"name": .., "ms": 2000, "hz": 446000000, "lsb": 0}, ...]}
--lo HZ parks an RTL-SDR so that its local oscillator, which leaks a weak carrier, sits near HZ.
SPDX-License-Identifier: MIT"""
import argparse
import base64
import glob
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
from k6_install import Serials                                    # noqa: E402
from k6_live import LiveLink, open_port, serial_lock              # noqa: E402
from k6_tx27b_idle_bench import bench_lock                        # noqa: E402
from modem import k6mod                                           # noqa: E402

IF_OFFSET = 3_570_000            # the R820T's own IF: its oscillator runs this far above the tuned frequency


def card(port):
    tty = os.path.basename(os.path.realpath(port))
    usb = Path(os.path.realpath(f"/sys/class/tty/{tty}/device")).parent
    return os.path.basename(glob.glob(f"{usb}/*/sound/card*")[0])[4:]


def leak(hz):
    import SoapySDR
    d = SoapySDR.Device("driver=rtlsdr")
    d.setSampleRate(SoapySDR.SOAPY_SDR_RX, 0, 1024000)
    d.setGainMode(SoapySDR.SOAPY_SDR_RX, 0, False)
    d.setGain(SoapySDR.SOAPY_SDR_RX, 0, 0)
    d.setFrequency(SoapySDR.SOAPY_SDR_RX, 0, hz - IF_OFFSET)
    s = d.setupStream(SoapySDR.SOAPY_SDR_RX, SoapySDR.SOAPY_SDR_CF32)
    d.activateStream(s)
    return d, s


def run(link, serials, src, defines, timeout, say):
    code, entry = k6mod.build(str(ROOT / "c/k6/mod" / src), cflags=k6mod.CFLAGS + ["-D" + d for d in defines])
    serials.advance_after(link.serial_watermark())
    return link.run_ram(k6mod.image(code, entry, serials.next(), None, level=2), timeout=timeout, on_report=say)


def tap(link, serials, a, out):
    lines = []
    res = run(link, serials, "ssb_rx_tap.c", [f"RT_HZ={a.hz}u"] + a.define, 240, lambda t: lines.append(str(t)))
    (out / "tap.log").write_text("\n".join(lines) + f"\n# result {res.get('result')}\n")
    caps, buf = [], b""
    for ln in lines:
        w = ln.split()
        w = w[w.index("say") + 1:] if "say" in w else w
        if w[:1] == ["c"]:
            caps.append(dict(how=w[1], gain=w[2], clocks=int(w[3], 16), n=int(w[4], 16), rssi=int(w[5][2:] if w[5].startswith("r=") else w[5], 16)))
            caps[-1]["b"] = b""
        elif w[:1] == ["y"] and caps:
            caps[-1]["b"] += base64.b64decode(w[2])
    for i, c in enumerate(caps):
        x = np.frombuffer(c.pop("b")[:2 * c["n"]], "<i2")
        np.save(out / f"tap{i:02d}_{c['how']}_{c['gain']}.npy", x)
        c["got"] = len(x)
    (out / "tap.json").write_text(json.dumps(dict(hz=a.hz, define=a.define, caps=caps), indent=1))
    print(res.get("result"), len(caps), "captures")


def audio(link, serials, a, out, port):
    p = json.loads(Path(a.steps).read_text())
    link.set_mode(p["mode"], p.get("wide", False))
    time.sleep(.3)
    st = ",".join("{%d,%du,%d,{%s}}" % (s["ms"], s.get("hz", 0), len(s.get("set", {})),
                  ",".join(f"0x{r},0x{v}" for r, v in s.get("set", {}).items()) or "0") for s in p["steps"])
    total = sum(s["ms"] for s in p["steps"]) / 1000
    record(link, serials, p, out, port, "ssb_rx_regs.c",
           ["RR_REGS=" + ",".join("0x" + r for r in p["regs"]), "RR_STEPS=" + st], total)


def live(link, serials, a, out, port):
    p = json.loads(Path(a.steps).read_text())
    st = ",".join("{%du,%d,%d}" % (s["hz"], s.get("lsb", 0), s["ms"]) for s in p["steps"])
    record(link, serials, p, out, port, "ssb_rx_live.c", ["SRX_STEPS=" + st] + a.define, sum(s["ms"] for s in p["steps"]) / 1000)


def record(link, serials, p, out, port, src, defines, total):
    says, t0 = [], time.time()
    rec = subprocess.Popen(["arecord", "-q", "-D", f"plughw:{card(port)},0", "-f", "S16_LE", "-c", "1", "-r", "48000",
                            "-d", str(int(total * 1.1 + 8)), str(out / "audio.wav")])
    time.sleep(.5)
    try:
        res = run(link, serials, src, defines, total * 1.2 + 20, lambda t: says.append((time.time() - t0, str(t))))
    finally:
        time.sleep(.5)
        rec.terminate()
        rec.wait()
    (out / "audio.json").write_text(json.dumps(dict(plan=p, says=says, result=res.get("result")), indent=1))
    print("result", res.get("result"), len(says), "lines; first", says[:1])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("aioc"), ap.add_argument("cal"), ap.add_argument("out"), ap.add_argument("what", choices=["tap", "audio", "live"])
    ap.add_argument("steps", nargs="?")
    ap.add_argument("--hz", type=int, default=446000000)
    ap.add_argument("--lo", type=int)
    ap.add_argument("--define", action="append", default=[])
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True)
    port = f"/dev/serial/by-id/usb-AIOC_All-In-One-Cable_{a.aioc}-if04"
    with bench_lock(), serial_lock(port, operation="SSB receive bench"), open_port(SimpleNamespace(port=port)) as ser:
        link, serials = LiveLink(ser), Serials()
        if not hashlib.sha256(link.read(0xF000, 0x1000)).hexdigest().startswith(a.cal):
            raise SystemExit("another radio")
        st = link.status()
        if st["transmitting"] or not st["standby_idle"]:
            raise SystemExit(f"the radio is busy: {st}")
        was = st["vfos"][st["master"]]
        print("build", link.info()["build_id"].hex(), "VFO", was, "battery", st["battery_volts"])
        held = leak(a.lo) if a.lo else None
        try:
            if a.what == "tap":
                tap(link, serials, a, out)
            elif a.what == "live":
                live(link, serials, a, out, port)
            else:
                audio(link, serials, a, out, port)
        finally:
            if held:
                held[0].deactivateStream(held[1]), held[0].closeStream(held[1])
            link.tune(was["hz"]), link.set_mode(was["mode"], was["wide"])
            st = link.status()
            print("end", "transmitting" if st["transmitting"] else "receiving", st["vfos"][st["master"]])


if __name__ == "__main__":
    main()
