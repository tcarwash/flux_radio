#!/usr/bin/env python3
"""Browser companion for the live-serial Flux K6.

Only delegates screenshot, status and logical key gestures to k6_live.py.
No flashing, tuning, bootloader entry or PTT is available through this server.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
CLI = HERE / "k6_live.py"
STATIC = HERE / "k6_companion_static"
KEYS = {str(n) for n in range(10)} | {
    "STAR", "POUND", "MENU", "EXIT", "UP", "DOWN",
    "VM", "AB", "BAND", "SIDE1", "SIDE2",
}
UNSUPPORTED_LONG = {str(n) for n in range(1, 10)}
DIGITAL_MODES = ("kiss-chat", "aprs-msg", "cw", "cwf")
MORSE_TABLE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.",
    "G": "--.", "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..",
    "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---",
    "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.", "/": "-..-.", "?": "..--..", "-": "-....-",
}


class DigitalDesk:
    """Thread-safe staging queue for KISS chat, APRS, and CW/CWF keying (no RF TX)."""

    def __init__(self, capacity: int = 32):
        self.capacity = capacity
        self.lock = threading.Lock()
        self._seq = 0
        self._items: list[dict] = []

    def stage(self, mode: str, text: str, callsign: str = "NOCALL", wpm: int = 18) -> dict:
        if mode not in DIGITAL_MODES:
            raise ValueError("Unsupported digital mode.")
        if not isinstance(text, str) or not (1 <= len(text.strip()) <= 120):
            raise ValueError("Message text must be 1 to 120 characters.")
        clean_text = text.strip()
        if any(ord(ch) < 32 or ord(ch) > 126 for ch in clean_text):
            raise ValueError("Message text must be printable ASCII.")
        clean_call = (callsign or "NOCALL").strip().upper()
        if not (1 <= len(clean_call) <= 8) or not clean_call.isalnum():
            raise ValueError("Callsign must be 1 to 8 alphanumeric characters.")
        if not isinstance(wpm, int) or not (5 <= wpm <= 40):
            raise ValueError("WPM must be an integer between 5 and 40.")

        if mode in ("cw", "cwf"):
            codes = [MORSE_TABLE[c] for c in clean_text.upper() if c in MORSE_TABLE]
            pattern = " ".join(codes)
            dit_ms = 1200 // wpm
            dits = sum(1 if ch == "." else 3 for code in codes for ch in code) + max(0, len(codes) - 1) * 3
            preview = f"{pattern} (~{dits * dit_ms} ms @ {wpm} WPM)"
        else:
            payload = f"{clean_call}>{clean_text}".encode("ascii")
            escaped = bytearray([0xC0, 0x00])
            for b in payload:
                if b == 0xC0:
                    escaped.extend((0xDB, 0xDC))
                elif b == 0xDB:
                    escaped.extend((0xDB, 0xDD))
                else:
                    escaped.append(b)
            escaped.append(0xC0)
            preview = " ".join(f"{b:02X}" for b in escaped[:24]) + (" …" if len(escaped) > 24 else "")

        with self.lock:
            self._seq += 1
            item = {
                "id": self._seq,
                "mode": mode,
                "callsign": clean_call,
                "text": clean_text,
                "wpm": wpm,
                "preview": preview,
            }
            self._items.append(item)
            if len(self._items) > self.capacity:
                self._items = self._items[-self.capacity:]
            return dict(item)

    def list(self) -> list[dict]:
        with self.lock:
            return [dict(it) for it in self._items]

    def clear(self) -> None:
        with self.lock:
            self._items.clear()


class DeviceError(RuntimeError):
    pass


class Bridge:
    family = "k6"

    def __init__(self, device: str, python: str = sys.executable):
        self.device = device
        self.python = python
        self.lock = threading.Lock()

    def _execute(self, *args: str, timeout: float = 12) -> str:
        cmd = [self.python, str(CLI), "--port", self.device, *args]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=timeout, cwd=HERE.parent, check=False)
        except subprocess.TimeoutExpired as exc:
            raise DeviceError("Radio command timed out; check the cable and port.") from exc
        except OSError as exc:
            raise DeviceError(f"Unable to start K6 CLI: {exc}") from exc
        if p.returncode:
            detail = (p.stderr or p.stdout or "Unknown radio error").strip()
            raise DeviceError(detail[-600:])
        return p.stdout

    def status(self) -> dict:
        with self.lock:
            return json.loads(self._execute("status"))

    def caps(self) -> dict:
        with self.lock:
            return json.loads(self._execute("caps"))

    def screenshot(self) -> bytes:
        with self.lock:
            with tempfile.TemporaryDirectory(prefix="flux-k6-screen-") as folder:
                output = Path(folder) / "lcd.png"
                self._execute("screenshot", "--out", str(output), "--scale", "1")
                return output.read_bytes()

    def key(self, key: str, is_long: bool) -> dict:
        if key not in KEYS or type(is_long) is not bool:
            raise ValueError("Invalid K6 key request.")
        if is_long and key in UNSUPPORTED_LONG:
            raise ValueError("Long presses for numeric keys 1–9 are not supported by the radio.")
        with self.lock:
            args = ["key", key]
            if is_long:
                args.append("--long")
            return json.loads(self._execute(*args))


class UV21Bridge:
    family = "uv21"

    def __init__(self, device: str):
        self.device = device
        self.lock = threading.Lock()

    def _open_link(self):
        uv21_tools = Path("/home/tyler/dev/flux-uv21-consolidated-20261212/tools")
        if str(uv21_tools) not in sys.path:
            sys.path.insert(0, str(uv21_tools))
        import serial
        from flux_live_serial import UV21Link
        s = serial.Serial(port=None, baudrate=115200, timeout=0.1, exclusive=True)
        s.dtr = False; s.rts = False; s.port = self.device; s.open()
        time.sleep(0.15)
        s.reset_input_buffer()
        return s, UV21Link(s, timeout=5.0)

    def status(self) -> dict:
        with self.lock:
            s, link = self._open_link()
            try:
                return link.status()
            finally:
                s.close()

    def caps(self) -> dict:
        with self.lock:
            s, link = self._open_link()
            try:
                return link.ui_caps()
            finally:
                s.close()

    def screenshot(self) -> bytes:
        import io
        from PIL import Image
        with self.lock:
            s, link = self._open_link()
            try:
                raw = link.screenshot()
            finally:
                s.close()
        img = Image.new("RGB", (128, 160))
        px = img.load()
        for y in range(160):
            for x in range(128):
                i = (y * 128 + x) * 2
                v = (raw[i] << 8) | raw[i + 1]
                px[x, y] = (((v >> 11) & 0x1F) * 255 // 31, ((v >> 5) & 0x3F) * 255 // 63, (v & 0x1F) * 255 // 31)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def key(self, key: str, is_long: bool) -> dict:
        uv21_map = {"*": "STAR", "#": "POUND", "V/M": "VM", "A/B": "AB"}
        mapped = uv21_map.get(key, key)
        if mapped not in KEYS and mapped not in ("STAR", "POUND", "VM", "AB"):
            raise ValueError("Invalid UV-21 key request.")
        with self.lock:
            s, link = self._open_link()
            try:
                return link.virtual_key(mapped, long=is_long)
            finally:
                s.close()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, bridge: Bridge, token: str | None):
        super().__init__(address, Handler)
        self.bridge = bridge
        self.token = token
        self.desk = DigitalDesk()


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # No credentials or request bodies in access logs.
        sys.stderr.write("[k6 companion] " + fmt % args + "\n")

    def respond(self, status: int, body: bytes, mime: str):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' blob: data:; connect-src 'self'; "
                         "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, status: int, obj: dict):
        self.respond(status, json.dumps(obj, separators=(",", ":")).encode(),
                     "application/json; charset=utf-8")

    def authorized(self) -> bool:
        token = self.server.token
        if token is None:
            return True
        supplied = self.headers.get("X-K6-Token", "")
        if not secrets.compare_digest(supplied, token):
            self.reply_json(401, {"error": "Access token required or incorrect."})
            return False
        return True

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/config":
            return self.reply_json(200, {
                "auth_required": self.server.token is not None,
                "device": self.server.bridge.device,
                "family": getattr(self.server.bridge, "family", "k6"),
                "keys": sorted(KEYS),
                "poll_ms": 2800,
            })
        if path == "/api/radios":
            if not self.authorized():
                return
            from k6_radio_discovery import discover_radios
            return self.reply_json(200, {"radios": discover_radios()})
        if path in ("/", "/index.html", "/style.css", "/app.js"):
            filename = {
                "/": "index.html", "/index.html": "index.html",
                "/style.css": "style.css", "/app.js": "app.js",
            }[path]
            mime = {
                "index.html": "text/html; charset=utf-8",
                "style.css": "text/css; charset=utf-8",
                "app.js": "application/javascript; charset=utf-8",
            }[filename]
            return self.respond(200, (STATIC / filename).read_bytes(), mime)
        if path == "/api/digital/queue":
            if not self.authorized():
                return
            return self.reply_json(200, {"items": self.server.desk.list(), "modes": list(DIGITAL_MODES)})
        if path not in ("/api/status", "/api/screen", "/api/caps"):
            return self.reply_json(404, {"error": "Not found"})
        if not self.authorized():
            return
        try:
            if path == "/api/status":
                return self.reply_json(200, self.server.bridge.status())
            if path == "/api/caps":
                return self.reply_json(200, self.server.bridge.caps())
            return self.respond(200, self.server.bridge.screenshot(), "image/png")
        except (DeviceError, OSError, ValueError) as exc:
            return self.reply_json(502, {"error": str(exc)})

    def do_POST(self):
        # Close POST connections so rejected requests cannot be parsed as a
        # second HTTP request if the body was deliberately left unread.
        self.close_connection = True
        path = urlsplit(self.path).path
        if path not in ("/api/key", "/api/digital/stage", "/api/digital/clear", "/api/radios/select"):
            return self.reply_json(404, {"error": "Not found"})
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin and urlsplit(origin).netloc != host:
            return self.reply_json(403, {"error": "Cross-origin requests are forbidden."})
        if not self.authorized():
            return
        if path == "/api/digital/clear":
            self.server.desk.clear()
            return self.reply_json(200, {"ok": True, "items": []})
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/json":
            return self.reply_json(415, {"error": "Expected application/json"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("Invalid request length.")
            data = json.loads(self.rfile.read(size))
            if path == "/api/radios/select":
                port = str(data.get("port", "")).strip()
                family = str(data.get("family", "k6")).strip().lower()
                if not port or family not in ("k6", "uv21"):
                    return self.reply_json(400, {"error": "Expected valid port and family (k6/uv21)."})
                self.server.bridge = UV21Bridge(port) if family == "uv21" else Bridge(port)
                return self.reply_json(200, {"ok": True, "device": port, "family": family})
            if path == "/api/digital/stage":
                if not isinstance(data, dict):
                    raise ValueError("Expected JSON object.")
                item = self.server.desk.stage(
                    mode=str(data.get("mode", "")),
                    text=str(data.get("text", "")),
                    callsign=str(data.get("callsign", "NOCALL")),
                    wpm=int(data.get("wpm", 18)),
                )
                return self.reply_json(200, {"ok": True, "item": item})
            if not isinstance(data, dict) or set(data) != {"key", "long"}:
                raise ValueError("Expected key and long fields.")
            result = self.server.bridge.key(data["key"], data["long"])
            return self.reply_json(200, result)
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return self.reply_json(400, {"error": str(exc)})
        except (DeviceError, OSError) as exc:
            return self.reply_json(502, {"error": str(exc)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", "--serial", default="/dev/ttyUSB0",
                        help="programming cable serial port (default /dev/ttyUSB0)")
    parser.add_argument("--host", default="127.0.0.1",
                        help="web bind address (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8776,
                        help="web port (default 8776)")
    parser.add_argument("--token", default=os.environ.get("K6_COMPANION_TOKEN"),
                        help="required access token when listening beyond loopback")
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "::1", "localhost") and not args.token:
        parser.error("--token is required when binding to a LAN/non-loopback interface")
    if args.token is not None and len(args.token) < 12:
        parser.error("--token must have at least 12 characters")
    server = Server((args.host, args.port), Bridge(args.device), args.token)
    print(f"Flux K6 Companion: http://{args.host}:{server.server_port}", flush=True)
    print(f"Device: {args.device}; virtual keys and LCD only (no PTT).", flush=True)
    if args.token:
        print("Access token enabled; enter it in the browser on first visit.", flush=True)
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nStopping companion.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
