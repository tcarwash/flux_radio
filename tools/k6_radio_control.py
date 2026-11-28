"""Catalog radio-control transport and optional, shared-session Hamlib bridge.

Only a user-initiated rigctld session owns the persistent cable. All browser
radio controls reuse the same serialized LiveLink while it is active. Otherwise
browser requests are short independent sessions under the canonical port lock.
"""
from __future__ import annotations

import struct
import threading
import zlib
from types import SimpleNamespace
from typing import Callable

from k6_install import InstallError, open_port
from k6_live import LiveLink
from k6_port_lock import serial_lock
from k6_rigctld import Rig, Server


def lcd_png(pages: bytes) -> bytes:
    """Losslessly encode the device's 8-page, 128x64 LCD in standard-library PNG."""
    if not isinstance(pages, bytes) or len(pages) != 1024:
        raise ValueError("Expected exactly 1024 LCD page bytes")
    lines = bytearray()
    for y in range(64):
        lines.append(0)  # PNG filter None
        page, bit = divmod(y, 8)
        lines.extend(0 if (pages[page * 128 + x] >> bit) & 1 else 255 for x in range(128))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 128, 64, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(lines)))
            + chunk(b"IEND", b""))


class ManagedRigctld:
    """One per Catalog process, off by default, always bound to loopback.

    A rigctld worker retains the radio lock and the serial connection. UI
    calls share that connection under Rig.lock, never opening a second port.
    The bridge never enables PTT or native module execution on behalf of the UI.
    """

    def __init__(self):
        self._guard = threading.RLock()
        self._thread = None
        self._server = None
        self._rig = None
        self._state = "stopped"
        self._error = ""
        self._port = ""
        self._listen_port = None
        self._ready = threading.Event()

    def status(self):
        with self._guard:
            return {"state": self._state, "serial_port": self._port if self._state != "stopped" else "",
                    "listen_host": "127.0.0.1", "listen_port": self._listen_port,
                    "ptt_enabled": False, "error": self._error}

    def start(self, port: str, listen_port: int = 4533):
        if not isinstance(port, str) or not port:
            raise ValueError("Select a serial device first")
        if type(listen_port) is not int or not 1024 <= listen_port <= 65535:
            raise ValueError("Choose a listening port from 1024 to 65535")
        with self._guard:
            if self._thread and self._thread.is_alive():
                raise RuntimeError("Flux rigctld is already starting or running")
            self._port = port
            self._listen_port = listen_port
            self._state = "starting"
            self._error = ""
            self._server = None
            self._rig = None
            self._ready.clear()
            self._thread = threading.Thread(target=self._serve, args=(port, listen_port),
                                            name="flux-catalog-rigctld", daemon=True)
            self._thread.start()
        if not self._ready.wait(timeout=6):
            raise RuntimeError("Rigctld has not started yet; check its status")
        result = self.status()
        if result["state"] != "running":
            raise RuntimeError(result["error"] or "Rigctld failed to start")
        return result

    def _serve(self, port, listen_port):
        rig = None
        try:
            with serial_lock(port, operation="Catalog rigctld"), open_port(SimpleNamespace(port=port)) as serial:
                link = LiveLink(serial)
                link.status()  # no bootloader fallback or automatic PTT
                features = link.capabilities()["features"]
                rig = Rig(link, features, enable_ptt=False)
                with Server(("127.0.0.1", listen_port), rig) as server:
                    with self._guard:
                        self._rig = rig
                        self._server = server
                        self._state = "running"
                        self._ready.set()
                    server.serve_forever(poll_interval=0.1)
        except Exception as exc:
            with self._guard:
                self._state = "error"
                self._error = str(exc)
        finally:
            with self._guard:
                # No new browser calls may begin after the server stops.
                self._server = None
                current_rig = self._rig
                self._rig = None
            if current_rig:
                current_rig.close()  # blocks behind active UI requests
            elif rig:
                rig.close()
            with self._guard:
                if self._state != "error":
                    self._state = "stopped"
            self._ready.set()

    def stop(self):
        with self._guard:
            server = self._server
            worker = self._thread
            if self._state not in ("running", "starting", "stopping"):
                return self.status()
            if self._state == "starting":
                raise RuntimeError("Rigctld is starting; check status before stopping")
            self._state = "stopping"
        if server:
            server.shutdown()  # must be called outside the server's own thread
        if worker:
            worker.join(timeout=6)
            if worker.is_alive():
                return self.status()  # never claim a lock was released until it is
        return self.status()

    def with_link(self, port: str, operation: Callable[[LiveLink], object]):
        """Execute one control action over the rigctld link or a short session."""
        with self._guard:
            if self._state in ("starting", "stopping") and port == self._port:
                raise InstallError("Rigctld is changing state; try again after it settles")
            rig = self._rig if self._state == "running" and port == self._port else None
            if self._state == "running" and port != self._port:
                raise InstallError("Managed rigctld uses a different serial device; stop it before switching")
        if rig is not None:
            with rig.lock:
                return operation(rig.link)
        with serial_lock(port, operation="Catalog radio control"), open_port(SimpleNamespace(port=port)) as serial:
            return operation(LiveLink(serial))
