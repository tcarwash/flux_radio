"""Auto-detect plugged-in Flux radios (K6 / OrangeK6 / UV-21) and manage radio names.

Treats all K6 variants (FD6818B and FD6818) as a single unified 'k6' family so
Catalog workflows are chip-agnostic, while identifying UV-21 and future radios
as distinct families for their dedicated Catalog area.
SPDX-License-Identifier: MIT
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def stable_port_id(port: str) -> str:
    """Return a stable identifier for a USB serial port (serial number or device path)."""
    try:
        resolved = str(Path(port).resolve(strict=True))
    except OSError:
        return port
    try:
        out = subprocess.check_output(
            ["udevadm", "info", "--query=property", f"--name={resolved}"],
            text=True,
            timeout=1.0,
            stderr=subprocess.DEVNULL,
        )
        props = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        short = props.get("ID_SERIAL_SHORT", "").strip()
        iface = props.get("ID_USB_INTERFACE_NUM", "").strip()
        if short:
            return f"{short}:{iface}" if iface else short
    except (OSError, subprocess.SubprocessError):
        pass
    return resolved


def list_candidate_ports() -> list[dict]:
    """List candidate USB serial ports, preferring /dev/serial/by-id symlinks."""
    by_id = Path("/dev/serial/by-id")
    seen_real: set[str] = set()
    out: list[dict] = []
    if by_id.is_dir():
        for entry in sorted(by_id.iterdir()):
            name = entry.name
            try:
                real = str(entry.resolve(strict=True))
            except OSError:
                continue
            if real in seen_real:
                continue
            seen_real.add(real)
            if "Oculus" in name or "Rift" in name or "TH-D74" in name:
                continue
            out.append({"device": str(entry), "real": real, "description": name})
    try:
        from serial.tools import list_ports

        for p in sorted(list_ports.comports(), key=lambda x: x.device):
            if p.device in seen_real:
                continue
            desc = p.description or ""
            hwid = getattr(p, "hwid", "") or ""
            if p.device.startswith("/dev/ttyS") and desc in ("", "n/a") and hwid in ("", "n/a"):
                continue
            if "Oculus" in desc or "Rift" in desc or "TH-D74" in desc:
                continue
            seen_real.add(p.device)
            out.append({"device": p.device, "real": p.device, "description": desc})
    except (ImportError, OSError):
        pass
    return out


def _open_probe_serial(port: str):
    import serial

    s = serial.Serial(port=None, baudrate=115200, timeout=0.08, write_timeout=0.15, exclusive=True)
    s.dtr = False
    s.rts = False
    s.port = port
    s.open()
    return s


def _probe_uv21_on_serial(s, timeout: float = 0.6) -> dict | None:
    s.reset_input_buffer()
    s.write(b"\num ?\n")
    s.flush()
    deadline = time.monotonic() + timeout
    buf = b""
    um_m = None
    while time.monotonic() < deadline:
        chunk = s.read(256)
        if chunk:
            buf += chunk
            for raw in buf.splitlines():
                line = raw.decode("ascii", "replace").strip()
                m = re.fullmatch(r"um abi=2 room=([0-9a-f]{4}) stk=([0-9a-f]{4})", line)
                if m:
                    um_m = m
                    break
        if um_m:
            break
    if not um_m:
        return None
    s.write(b"fs ?\n")
    s.flush()
    deadline = time.monotonic() + timeout
    buf = b""
    build = "uv21"
    while time.monotonic() < deadline:
        chunk = s.read(256)
        if chunk:
            buf += chunk
            for raw in buf.splitlines():
                line = raw.decode("ascii", "replace").strip()
                m = re.fullmatch(r"fs status build=(flux-[0-9a-f]+) .*", line)
                if m:
                    build = m.group(1)
                    return {
                        "family": "uv21",
                        "family_label": "UV-21",
                        "target_id": "uv21-slim",
                        "build_id": build,
                        "protocol": 2,
                        "chip": "AT32F421",
                    }
    return {
        "family": "uv21",
        "family_label": "UV-21",
        "target_id": "uv21-slim",
        "build_id": build,
        "protocol": 2,
        "chip": "AT32F421",
    }


def _probe_uv21(port: str, timeout: float = 0.6) -> dict | None:
    try:
        s = _open_probe_serial(port)
    except OSError:
        return None
    try:
        return _probe_uv21_on_serial(s, timeout=timeout)
    except (OSError, ValueError):
        return None
    finally:
        try:
            s.close()
        except OSError:
            pass


def _probe_k6_on_serial(s, timeout: float = 0.5) -> dict | None:
    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        from k6_live import LiveLink
        from k6_install import InstallError
    except ImportError:
        return None
    try:
        s.reset_input_buffer()
        link = LiveLink(s, timeout=min(0.5, timeout))
        info = link.info()
        caps = {}
        try:
            caps = link.capabilities()
        except (InstallError, OSError, ValueError):
            caps = {}
        proto = int(info.get("protocol", 0) or 0)
        if caps.get("fsk_raw") or proto >= 4:
            chip = "0x4829"
        elif caps or (0 < proto < 4):
            chip = "0x4819"
        else:
            chip = "K6"
        raw_build = info.get("build_id") or b""
        build_hex = raw_build.hex() if isinstance(raw_build, (bytes, bytearray)) else str(info.get("build", ""))
        radio_uid = ""
        try:
            cal = link.read(0xF000, 256)
            if cal and set(cal) not in ({0x00}, {0xFF}):
                radio_uid = f"k6-{hashlib.sha256(cal).hexdigest()[:12]}"
        except (InstallError, OSError, ValueError):
            pass
        return {
            "family": "k6",
            "family_label": "UV-K6",
            "target_id": "k6",
            "build_id": build_hex,
            "protocol": proto,
            "chip": chip,
            **({"radio_uid": radio_uid} if radio_uid else {}),
        }
    except (InstallError, OSError, ValueError):
        return None


def _probe_k6(port: str, timeout: float = 0.6) -> dict | None:
    try:
        s = _open_probe_serial(port)
    except OSError:
        return None
    try:
        return _probe_k6_on_serial(s, timeout=timeout)
    finally:
        try:
            s.close()
        except OSError:
            pass


def detect_k6_chip_target(port: str, info: dict | None = None) -> str:
    """Resolve whether a connected K6 is k6-fd6818b (0x4829) or k6-fd6818 (0x4819)."""
    if info is None and port:
        info = _probe_k6(port, timeout=0.6)
    if info:
        chip = str(info.get("chip", "")).lower()
        if chip in ("0x4819", "4819", "fd6818", "k6-fd6818"):
            return "k6-fd6818"
        if chip in ("0x4829", "4829", "fd6818b", "k6-fd6818b"):
            return "k6-fd6818b"
        proto = info.get("protocol")
        if isinstance(proto, int) and 0 < proto < 4:
            return "k6-fd6818"
    return "k6-fd6818b"


def probe_port(port: str, timeout: float = 0.6) -> dict | None:
    """Identify a connected Flux radio on port without mutating radio state."""
    try:
        s = _open_probe_serial(port)
    except OSError:
        return None
    try:
        return _probe_k6_on_serial(s, timeout=timeout) or _probe_uv21_on_serial(s, timeout=timeout)
    except (OSError, ValueError):
        return None
    finally:
        try:
            s.close()
        except OSError:
            pass


def load_device_prefs(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text())
        if not isinstance(data, dict):
            return {"port": "", "names": {}, "families": {}}
        names = data.get("names", {})
        families = data.get("families", {})
        return {
            "port": data.get("port", "") if isinstance(data.get("port"), str) else "",
            "names": names if isinstance(names, dict) else {},
            "families": families if isinstance(families, dict) else {},
        }
    except (OSError, ValueError):
        return {"port": "", "names": {}, "families": {}}


def save_device_prefs(path: Path, *, port: str | None = None, radio_id: str | None = None,
                      name: str | None = None, family: str | None = None) -> dict:
    import tempfile

    data = load_device_prefs(path)
    if port is not None:
        data["port"] = port
    if radio_id and name is not None:
        clean = name.strip()[:40]
        if clean:
            data["names"][radio_id] = clean
        else:
            data["names"].pop(radio_id, None)
    if radio_id and family is not None:
        data["families"][radio_id] = family
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        json.dump(data, out, indent=2)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return data


def discover_radios(
    prefs_path: Path | None = None,
    timeout: float = 0.6,
    active_busy_radios: dict[str, dict] | None = None,
) -> list[dict]:
    """Scan all candidate serial ports in parallel and return detected Flux radios."""
    prefs = load_device_prefs(prefs_path) if prefs_path else {"names": {}, "families": {}}
    names = prefs.get("names", {})
    busy = active_busy_radios or {}
    cands = list_candidate_ports()

    def _scan_one(cand: dict) -> dict | None:
        dev = cand["device"]
        real = cand["real"]
        info = busy.get(dev) or busy.get(real)
        if info is None:
            info = probe_port(dev, timeout=timeout)
        if not info:
            return None
        rid = info.get("radio_uid") or stable_port_id(dev)
        default_name = f"{info['family_label']} ({rid.replace('k6-', '').split(':')[0]})"
        return {
            **info,
            "id": rid,
            "port": dev,
            "real_port": real,
            "description": cand["description"],
            "name": names.get(rid) or default_name,
            "custom_name": names.get(rid, ""),
        }

    radios: list[dict] = []
    if cands:
        with ThreadPoolExecutor(max_workers=min(8, len(cands))) as pool:
            for item in pool.map(_scan_one, cands):
                if item is not None:
                    radios.append(item)
    radios.sort(key=lambda r: (r.get("family", ""), r.get("name", "").lower(), r.get("port", "")))
    return radios
