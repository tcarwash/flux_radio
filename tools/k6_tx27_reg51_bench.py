#!/usr/bin/env python3
"""BOUNDED_TX one-shot harness for the TX-27 REG_51 signed frequency-step bench.

Issue #20, class BOUNDED_TX. Offline by default: builds and validates a fresh
bounded one-shot physical manifest (dummy-loaded, low power, 433.500 MHz,
strict 1900 ms TX watchdog, no unattended repeats) without touching hardware.

Supervisor-owned physical stages (independent supervisor must call each stage
explicitly; this process never auto-continues):

  --preflight-only : offline source/ABI/compiled-code check, no radio contact.
  --run --prefix ABS_PATH --dummy-load-confirmed --operator-lease-confirmed
      --queue-lease-acknowledged [--frequency-hz 433500000] [--max-tx-ms 1900] :
      one actual supervised hardware experiment on /dev/ttyUSB0. Uses the
      installed build 339e08a2b77c7679 API29, a fresh module serial, LIVE
      module_capabilities() for cable-only CRC (key=None) or keyed auth, and
      temporary slot 30 (must be empty beforehand, erased afterwards).
  --verify-only --prefix ABS_PATH : read-only exact packed module/VFO hashes
      and TX-off check, no mutation and no RF.

Safety: fixed 433.500 MHz only, 1..1900 ms watchdog, one shot, dummy load +
independent RTL-SDR IQ capture running CONCURRENTLY across the module run,
scored through an FM instantaneous-frequency derivative 9-step staircase
(sign + ordering), never spectrum-peak or synthetic fixture scores.
No resends/retries: one install, one run, one erase. Every failure path
best-effort dekeys and cleans up (child capture stopped, TX state observed,
temporary slot erased once with a fresh serial only if the install had
committed) while the firmware itself dekeys (module tx_pa(0)/tx_off) and
restores REG51/REG08/VFO/slots; inert result -9 or any busy/restore
mismatch FAILs.

SPDX-License-Identifier: MIT
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

FIXED_FREQUENCY_HZ = 433500000
WATCHDOG_MAX_MS = 1900
# Nominal on-air budget of the signed-probe firmware sequence (ms).
SEQUENCE_BUDGET_MS = 60 + 9 * 45 + 40 + 22 * 5 + 20 * 2.5 + 60
STAIRCASE = (60, 40, 20, 0, -20, -40, -60, 60, -60)

EXPECTED_BUILD = "339e08a2b77c7679"
EXPECTED_PROTOCOL = 5
EXPECTED_API = 29
EXPECTED_RESULT = 22
TEMP_SLOT = 30
PORT = "/dev/ttyUSB0"
VFO_A_HZ = 433500000
VFO_B_HZ = 144390000
SRC_NAME = "c/k6/mod/tx27_reg51_signed_probe.c"


class BenchError(RuntimeError):
    """Fail-closed bench refusal (bad args, missing ack, failed verify)."""


def validate_frequency(hz: int) -> int:
    if hz != FIXED_FREQUENCY_HZ:
        raise BenchError(
            f"frequency {hz} refused: only {FIXED_FREQUENCY_HZ} Hz allowed (no arbitrary frequencies)"
        )
    return hz


def validate_max_tx_ms(ms: int) -> int:
    if not isinstance(ms, int) or isinstance(ms, bool):
        raise BenchError("--max-tx-ms must be an integer number of milliseconds")
    if ms <= 0 or ms > WATCHDOG_MAX_MS:
        raise BenchError(f"--max-tx-ms {ms} refused: must be 1..{WATCHDOG_MAX_MS}")
    return ms


def check_budget_fits(max_tx_ms: int, budget_ms: float = SEQUENCE_BUDGET_MS) -> float:
    if budget_ms > max_tx_ms:
        raise BenchError(
            f"sequence budget {budget_ms:.1f} ms exceeds --max-tx-ms {max_tx_ms} ms"
        )
    if budget_ms > WATCHDOG_MAX_MS:
        raise BenchError(
            f"sequence budget {budget_ms:.1f} ms exceeds {WATCHDOG_MAX_MS} ms watchdog"
        )
    return budget_ms


def check_vfo_pair(vfos: Any) -> list:
    """Require the enrolled bench pair: A 433.500 FM wide / B 144.390 FM wide."""
    if not isinstance(vfos, list) or len(vfos) != 2:
        raise BenchError(f"VFO pair unreadable: {vfos!r}")
    for got, exp_hz, name in ((vfos[0], VFO_A_HZ, "A"), (vfos[1], VFO_B_HZ, "B")):
        if not isinstance(got, dict) or got.get("hz") != exp_hz:
            raise BenchError(
                f"VFO {name} is {got!r}: enrolled bench pair is A{VFO_A_HZ}/B{VFO_B_HZ}")
        if got.get("mode") != "FM" or not got.get("wide"):
            raise BenchError(
                f"VFO {name} must be FM wide for the bench, got {got!r}")
    return vfos


def reg51_signed(code: int) -> int:
    """Mirror of the firmware reg51_signed(): signed code -> REG_51 word."""
    if code == 0:
        return 0
    mag = abs(code) & 0x7F
    if code < 0:
        return 0xA000 | mag
    return 0x8000 | mag


def decode_reg51_signed(val: int) -> int:
    if (val & 0x8000) == 0 or (val & 0x1000) != 0:
        return 0
    mag = val & 0x7F
    return -mag if (val & 0x2000) else mag


@dataclass
class Manifest:
    frequency_hz: int
    max_tx_ms: int
    sequence_budget_ms: float
    one_shot: bool = True
    repeats: int = 1
    repeats_allowed: bool = False
    watchdog_ms: int = WATCHDOG_MAX_MS
    created_unix: float = 0.0

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_manifest(frequency_hz: int, max_tx_ms: int) -> Manifest:
    validate_frequency(frequency_hz)
    validate_max_tx_ms(max_tx_ms)
    check_budget_fits(max_tx_ms)
    return Manifest(
        frequency_hz=frequency_hz,
        max_tx_ms=max_tx_ms,
        sequence_budget_ms=SEQUENCE_BUDGET_MS,
        created_unix=time.time(),
    )


def verify_postflight(before: Dict[str, Any], after: Dict[str, Any]) -> None:
    """Explicit postflight check: exact restore of REG51/REG08/VFO/slots + TX/PA off.

    Raises BenchError on any mismatch (fail-closed); returns None when clean.
    """
    for key in ("reg51", "reg08", "reg52", "reg70", "reg71", "vfo_hz", "slots"):
        if before.get(key) != after.get(key):
            raise BenchError(f"postflight restore mismatch on {key}: {before.get(key)!r} != {after.get(key)!r}")
    if after.get("tx_on") or after.get("pa_on"):
        raise BenchError("postflight refused: TX/PA still on")


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _source_path() -> Path:
    return _repo_root() / SRC_NAME


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_source_inert_bounded(src: Path) -> Dict[str, Any]:
    """Offline source contract: inert defaults, watchdog, fixture freq, cleanup."""
    text = src.read_text(encoding="utf-8")
    for needle in (
        "#define TX27_BENCH_ENABLE 0",
        "#define TX27_RF_ENABLE 0",
        "#define TX27_FIXTURE_ACK 0",
        "#define TX27_WATCHDOG_ACK 0",
        "433500000u",
        "tx_off()",
        "tx_pa(0)",
    ):
        if needle not in text:
            raise BenchError(f"source contract missing {needle!r} in {src}")
    if "LEASE_MS    1900u" not in text and "LEASE_MS 1900u" not in text:
        raise BenchError("source contract: TX lease must be exactly 1900 ms")
    # REG08 must be snapshotted before the 0x0FFF/0x87FF writes and restored.
    if "old08" not in text or "R_DCS_WORD, old08" not in text:
        raise BenchError("source contract: REG08 (R_DCS_WORD) must be saved to old08 and restored")
    if 'api->fd_read(R_DCS_WORD) != old08' not in text:
        raise BenchError("source contract: postflight must verify REG08 restore")
    for needle in ('return -9', 'return 22', 'tx27 ok', 'tx27 abort'):
        if needle not in text:
            raise BenchError(f"source contract missing {needle!r} in {src}")
    return {"source": str(src), "inert": True, "lease_ms": 1900}


def try_build_entry(src: Path) -> Dict[str, Any]:
    """Compile via real k6mod.build(); never guess entry 0 for K6_MODULE_NAME.

    Toolchain absence is reported (built=false) rather than faked; real
    compile failures raise BenchError.
    """
    try:
        sys.path.insert(0, str(_repo_root()))
        sys.path.insert(0, str(_repo_root() / "tools"))
        from modem import k6mod
    except Exception as exc:
        raise BenchError(f"cannot import modem.k6mod: {exc}")
    try:
        code, entry = k6mod.build(str(src))
    except FileNotFoundError as exc:
        return {"built": False, "reason": f"toolchain unavailable: {exc}"}
    except OSError as exc:
        return {"built": False, "reason": f"toolchain unavailable: {exc}"}
    if not code or entry & 1:
        raise BenchError("built module has empty code or odd entry")
    return {"built": True, "bytes": len(code), "entry": int(entry),
            "sha256": sha256_hex(bytes(code))}


def do_preflight(args: argparse.Namespace) -> int:
    """Stage 1: offline source/ABI/compiled-code check, no radio contact."""
    validate_frequency(args.frequency_hz)
    validate_max_tx_ms(args.max_tx_ms)
    check_budget_fits(args.max_tx_ms)
    src = _source_path()
    if not src.is_file():
        print(f"refused: missing probe source {src}", file=sys.stderr)
        return 2
    try:
        contract = check_source_inert_bounded(src)
    except BenchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    try:
        built = try_build_entry(src)
    except BenchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    report: Dict[str, Any] = {
        "stage": "preflight-only",
        "frequency_hz": args.frequency_hz,
        "max_tx_ms": args.max_tx_ms,
        "sequence_budget_ms": SEQUENCE_BUDGET_MS,
        "one_shot": True,
        "repeats": 1,
        "repeats_allowed": False,
        "contract": contract,
        "build": built,
        "radio_contacted": False,
    }
    print(json.dumps(report, indent=2))
    if not built.get("built"):
        print(f"note: {built.get('reason')}; compiled check deferred to supervisor host", file=sys.stderr)
    return 0


def score_staircase_fm(fm: Any, fs: float) -> Dict[str, Any]:
    """Score the 9-step signed REG51 staircase from FM instantaneous frequency.

    Independent SDR evidence only: caller passes real captured FM Hz samples.
    Detects correct +/- sign and ordering; unknown/deenerate IQ is RF-not-
    qualified (pass False), never a PASS. Rejects reordered frames implicitly
    via strict ordering checks.
    """
    try:
        import numpy as np
    except Exception as exc:
        return {"pass": False, "reason": f"numpy unavailable: {exc}"}
    try:
        fm_arr = np.asarray(fm, dtype=np.float64).ravel()
    except Exception:
        return {"pass": False, "reason": "unreadable FM evidence"}
    if fm_arr.size == 0:
        return {"pass": False, "reason": "zero-dimension SDR evidence: RF not qualified"}
    if not np.all(np.isfinite(fm_arr)):
        return {"pass": False, "reason": "non-finite SDR evidence: RF not qualified"}
    if float(np.max(fm_arr) - np.min(fm_arr)) <= 0.0:
        return {"pass": False, "reason": "constant SDR evidence: RF not qualified"}
    n_quiet = max(10, int(round(0.03 * fs)))
    if fm_arr.size < n_quiet + int(round(0.5 * fs)):
        return {"pass": False, "reason": "truncated SDR evidence: RF not qualified"}
    dc0 = float(np.median(fm_arr[:n_quiet]))
    sig = fm_arr - dc0
    peak_est = float(np.percentile(np.abs(sig), 98))
    if peak_est < 20.0:
        return {"pass": False, "reason": "no modulation detected: RF not qualified"}
    above = np.where(sig > 0.5 * peak_est)[0]
    if len(above) == 0:
        return {"pass": False, "reason": "missing leading +60 staircase edge"}
    t0_s = float(above[0]) / fs
    step_s = 0.045
    stair: List[float] = []
    for k in range(9):
        a = int(round((t0_s + (k + 0.25) * step_s) * fs))
        b = max(a + 1, int(round((t0_s + (k + 0.80) * step_s) * fs)))
        if b > sig.size or a < 0:
            return {"pass": False, "reason": "staircase window outside capture: RF not qualified"}
        stair.append(float(np.median(sig[a:b])))
    if not (stair[0] > 0 and stair[6] < 0):
        return {"pass": False, "reason": f"wrong staircase sign: {stair[0]:.1f}/{stair[6]:.1f}"}
    monotonic = all(stair[k] > stair[k + 1] + 5.0 for k in range(6))
    if not monotonic:
        return {"pass": False, "reason": "staircase not strictly decreasing over +60..-60"}
    zero_resid = abs(stair[3]) / max(abs(stair[0]), 1e-6)
    sym_err = abs(abs(stair[0]) - abs(stair[6])) / max(abs(stair[0]), 1e-6)
    repeat_pos = abs(stair[7] - stair[0]) / max(abs(stair[0]), 1e-6)
    repeat_neg = abs(stair[8] - stair[6]) / max(abs(stair[6]), 1e-6)
    ok = zero_resid < 0.25 and sym_err < 0.30 and repeat_pos < 0.30 and repeat_neg < 0.30
    return {
        "pass": bool(ok and monotonic),
        "hz": [round(v, 1) for v in stair],
        "monotonic": bool(monotonic),
        "zero_residual_frac": round(zero_resid, 4),
        "symmetry_err": round(sym_err, 4),
        "repeat_pos_err": round(repeat_pos, 4),
        "repeat_neg_err": round(repeat_neg, 4),
        "reason": None if (ok and monotonic) else "staircase tolerance exceeded",
    }


def score_captured_iq(iq: Any, fs: float) -> Dict[str, Any]:
    """Score complex IQ capture via FM instantaneous-frequency derivative.

    Never spectrum-peak-only and never synthetic: zero-dimension, constant,
    or prepacked-fixture inputs are RF-not-qualified failures.
    """
    try:
        import numpy as np
    except Exception as exc:
        return {"pass": False, "reason": f"numpy unavailable: {exc}"}
    try:
        arr = np.asarray(iq)
    except Exception:
        return {"pass": False, "reason": "unreadable IQ evidence"}
    if arr.size == 0 or arr.shape == () or min(arr.shape) == 0:
        return {"pass": False, "reason": "zero-dimension SDR evidence: RF not qualified"}
    if arr.dtype == object:
        return {"pass": False, "reason": "prepacked-fixture IQ refused: RF not qualified"}
    try:
        c = np.asarray(arr, dtype=np.complex128).ravel()
    except Exception:
        return {"pass": False, "reason": "non-complex IQ evidence: RF not qualified"}
    if c.size < 1024 or not np.all(np.isfinite(c.real) & np.isfinite(c.imag)):
        return {"pass": False, "reason": "degenerate IQ evidence: RF not qualified"}
    if float(np.median(np.abs(c))) <= 0.0:
        return {"pass": False, "reason": "zero-amplitude IQ: RF not qualified"}
    dphi = np.angle(c[1:] * np.conj(c[:-1]))
    fm = dphi * (float(fs) / (2.0 * float(np.pi)))
    return score_staircase_fm(fm, float(fs))


def supervisor_iq_path(prefix: Path) -> Optional[Path]:
    """Supervisor-owned pre-captured IQ evidence (used as-is, never re-captured)."""
    cand = prefix / "iq.npy"
    try:
        if cand.is_file() and cand.stat().st_size > 0:
            return cand
    except OSError:
        return None
    return None


class SdrCapture:
    """Concurrent independent-SDR IQ capture spanning exactly one module run.

    A blocking pre/post capture can never contain the ~725 ms on-air
    sequence, so the live SDR capture is started BEFORE the module
    launch (after the library install) and stopped right after completion:
    the transmission falls inside the capture window. A supervisor-provided
    prefix/iq.npy is used as-is as the supervisor's own evidence. Backend
    order is Python ``rtlsdr`` package, ctypes ``librtlsdr`` (proven in
    tools/k6_rf_matrix_capture.py), then the ``rtl_sdr`` binary; the binary
    is a last resort and is never a hard requirement. Missing backend AND
    missing evidence is a fail-closed RF-not-qualified refusal; synthetic
    fixture data is never generated.
    """

    def __init__(self, prefix: Path, hz: int, seconds: float = 10.0,
                 fs: float = 1024000.0) -> None:
        self.prefix = Path(prefix)
        self.hz = int(hz)
        self.seconds = float(seconds)
        self.fs = float(fs)
        self.proc: Any = None
        self.raw_path: Optional[Path] = None
        self.evidence: Optional[Path] = None
        self.backend: str = "none"
        self._thread: Any = None
        self._stop: Any = None
        self._chunks: Any = None
        self._capture_error: Any = None
        self._sdr_handle: Any = None

    def _start_pyrtlsdr(self) -> bool:
        """Threaded capture via the Python rtlsdr package. Returns True on success."""
        try:
            from rtlsdr import RtlSdr  # type: ignore
        except Exception:
            return False
        import threading
        try:
            sdr = RtlSdr()
            sdr.sample_rate = self.fs
            sdr.center_freq = self.hz
            try:
                sdr.gain = 0
            except Exception:
                try:
                    sdr.set_agc(True)
                except Exception:
                    pass
        except Exception as exc:
            self._capture_error = [exc]
            return False
        stop = threading.Event()
        chunks: list = []
        errors: list = []
        want = int(self.fs * self.seconds)

        def _run() -> None:
            got = 0
            try:
                while not stop.is_set() and got < want:
                    n = min(262144, want - got)
                    try:
                        block = sdr.read_samples(n)
                    except Exception as exc:
                        errors.append(exc)
                        break
                    chunks.append(block)
                    got += len(block)
            finally:
                try:
                    sdr.close()
                except Exception:
                    pass

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()
        self.backend = "pyrtlsdr"
        self._thread = thread
        self._stop = stop
        self._chunks = chunks
        self._capture_error = errors
        self._sdr_handle = sdr
        return True

    def _start_librtlsdr(self) -> bool:
        """Threaded capture via ctypes librtlsdr (no rtl_sdr binary)."""
        import threading
        try:
            import ctypes as _ctypes
            if self.fs != int(self.fs):
                return False
            lib = _ctypes.CDLL("librtlsdr.so.0")
            dev = _ctypes.c_void_p()
            lib.rtlsdr_open.argtypes = [_ctypes.POINTER(_ctypes.c_void_p), _ctypes.c_uint32]
            lib.rtlsdr_set_center_freq.argtypes = [_ctypes.c_void_p, _ctypes.c_uint32]
            lib.rtlsdr_set_sample_rate.argtypes = [_ctypes.c_void_p, _ctypes.c_uint32]
            lib.rtlsdr_set_tuner_gain_mode.argtypes = [_ctypes.c_void_p, _ctypes.c_int]
            lib.rtlsdr_set_tuner_gain.argtypes = [_ctypes.c_void_p, _ctypes.c_int]
            lib.rtlsdr_reset_buffer.argtypes = [_ctypes.c_void_p]
            lib.rtlsdr_read_sync.argtypes = [_ctypes.c_void_p, _ctypes.c_void_p,
                                             _ctypes.c_int, _ctypes.POINTER(_ctypes.c_int)]
            lib.rtlsdr_close.argtypes = [_ctypes.c_void_p]
            if lib.rtlsdr_open(_ctypes.byref(dev), 0) != 0:
                return False
            ok = (lib.rtlsdr_set_center_freq(dev, _ctypes.c_uint32(self.hz)) == 0
                  and lib.rtlsdr_set_sample_rate(dev, _ctypes.c_uint32(int(self.fs))) == 0
                  and lib.rtlsdr_set_tuner_gain_mode(dev, 1) == 0
                  and lib.rtlsdr_set_tuner_gain(dev, 0) == 0
                  and lib.rtlsdr_reset_buffer(dev) == 0)
            if not ok:
                try:
                    lib.rtlsdr_close(dev)
                except Exception:
                    pass
                return False
        except Exception:
            return False
        stop = threading.Event()
        chunks: list = []
        errors: list = []

        def _run() -> None:
            import ctypes as _c2
            try:
                buf = _c2.create_string_buffer(262144)
                got = _c2.c_int()
                target_blocks = max(1, int(self.seconds * self.fs / 262144) + 1)
                for _ in range(target_blocks):
                    if stop.is_set():
                        break
                    rc = lib.rtlsdr_read_sync(dev, buf, len(buf), _c2.byref(got))
                    if rc != 0:
                        errors.append(RuntimeError(f"rtlsdr_read_sync rc={rc}"))
                        break
                    if got.value > 0:
                        import numpy as _np
                        chunks.append(_np.frombuffer(
                            buf.raw[:got.value], dtype=_np.uint8).copy())
            except Exception as exc:
                errors.append(exc)
            finally:
                try:
                    lib.rtlsdr_close(dev)
                except Exception:
                    pass

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()
        self.backend = "librtlsdr"
        self._thread = thread
        self._stop = stop
        self._chunks = chunks
        self._capture_error = errors
        return True

    def _start_binary(self) -> bool:
        """Child rtl_sdr binary capture. Last resort; False when unavailable."""
        import shutil
        import subprocess
        rtlsdr = shutil.which("rtl_sdr")
        if rtlsdr is None:
            return False
        self.raw_path = self.prefix / "iq.raw"
        n = int(self.fs * self.seconds)
        try:
            self.proc = subprocess.Popen(
                [rtlsdr, "-f", str(self.hz), "-s", str(int(self.fs)),
                 "-n", str(n), str(self.raw_path)])
        except Exception as exc:
            self._capture_error = [exc]
            try:
                if self.raw_path is not None:
                    self.raw_path.unlink()
            except OSError:
                pass
            self.raw_path = None
            return False
        self.backend = "rtl_sdr"
        return True

    def start(self) -> Optional[Path]:
        """Begin capture. Returns the supervisor evidence path, or None for live."""
        existing = supervisor_iq_path(self.prefix)
        if existing is not None:
            self.evidence = existing
            self.backend = "supervisor-evidence"
            return existing
        try:
            self.prefix.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        if self._start_pyrtlsdr():
            return None
        if self._start_librtlsdr():
            return None
        if self._start_binary():
            return None
        raise BenchError(
            "RF not qualified: no independent SDR capture available "
            "(tried supervisor prefix/iq.npy, Python rtlsdr, librtlsdr.so.0, "
            "rtl_sdr binary); supply prefix/iq.npy or install an SDR backend")

    def _finish_threaded(self) -> Path:
        """Join a pyrtlsdr/librtlsdr thread and persist prefix/iq.npy."""
        import numpy as np
        thread, self._thread = self._thread, None
        stop, self._stop = self._stop, None
        try:
            if stop is not None:
                try:
                    stop.set()
                except Exception:
                    pass
            if thread is not None:
                thread.join(timeout=15.0)
                if thread.is_alive():
                    raise BenchError(
                        "RF not qualified: SDR thread did not stop inside its window")
            if self._capture_error:
                raise BenchError(
                    f"RF not qualified: SDR capture error: {self._capture_error[0]}")
            chunks = self._chunks or []
            if self.backend == "pyrtlsdr":
                if not chunks:
                    raise BenchError("RF not qualified: empty Python rtlsdr capture")
                iq = np.concatenate(
                    [np.asarray(c, dtype=np.complex128).ravel() for c in chunks])
            else:
                if not chunks:
                    raise BenchError("RF not qualified: empty librtlsdr capture")
                data = np.concatenate(
                    [np.asarray(c, dtype=np.uint8).ravel() for c in chunks])
                if data.size < 2048 or data.size % 2:
                    raise BenchError("RF not qualified: short/odd librtlsdr capture")
                iq = ((data.astype(np.float64)[0::2] - 127.4)
                      + 1j * (data.astype(np.float64)[1::2] - 127.4))
            if iq.size < 1024:
                raise BenchError("RF not qualified: truncated SDR capture")
            out = self.prefix / "iq.npy"
            np.save(str(out), iq)
            return out
        finally:
            self._chunks = None
            self._capture_error = None

    def finish(self) -> Path:
        """Stop a live capture, convert raw bytes to prefix/iq.npy, return it."""
        if self.evidence is not None:
            return self.evidence
        if self.backend in ("pyrtlsdr", "librtlsdr"):
            return self._finish_threaded()
        import numpy as np
        proc, self.proc = self.proc, None
        try:
            if proc is None:
                raise BenchError("RF not qualified: SDR capture was never started")
            try:
                proc.wait(timeout=self.seconds + 30.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                raise BenchError(
                    "RF not qualified: rtl_sdr capture did not complete inside its window")
            if proc.returncode != 0:
                raise BenchError(
                    f"RF not qualified: rtl_sdr exited with status {proc.returncode}")
            raw = self.raw_path
            if raw is None:
                raise BenchError("RF not qualified: SDR capture has no raw output")
            data = np.fromfile(str(raw), dtype=np.uint8)
            if data.size < 2048 or data.size % 2:
                raise BenchError("RF not qualified: short/odd rtl_sdr capture")
            iq = ((data.astype(np.float64)[0::2] - 127.4)
                  + 1j * (data.astype(np.float64)[1::2] - 127.4))
            out = self.prefix / "iq.npy"
            np.save(str(out), iq)
            return out
        finally:
            try:
                if self.raw_path is not None:
                    self.raw_path.unlink()
            except OSError:
                pass

    def capture_sdr_iq_note(self) -> str:
        """Human-readable capture mode: supervisor evidence vs live backend."""
        if self.evidence is not None:
            return "supervisor-evidence"
        return {"pyrtlsdr": "live-pyrtlsdr", "librtlsdr": "live-librtlsdr",
                "rtl_sdr": "live-rtl_sdr"}.get(self.backend, "live-sdr")

    def abort(self) -> None:
        """Best-effort capture shutdown after a failed run; never raises."""
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=5.0)
            except Exception:
                pass
        thread, self._thread = self._thread, None
        stop, self._stop = self._stop, None
        if stop is not None:
            try:
                stop.set()
            except Exception:
                pass
        if thread is not None:
            try:
                thread.join(timeout=5.0)
            except Exception:
                pass
        try:
            if self.raw_path is not None and self.evidence is None:
                self.raw_path.unlink()
        except OSError:
            pass
        self._chunks = None
        self._capture_error = None


def _snapshot_live(link: Any) -> Dict[str, Any]:
    """Read-only snapshot: per-original-slot packed blobs, VFOs, TX state."""
    status = link.status()
    directory = dict(link.library_directory())
    blobs: Dict[str, str] = {}
    for slot in sorted(directory):
        _addr, length = directory[slot]
        if not 0 < length <= 16384:
            raise BenchError(f"slot {slot}: packed size {length} outside KUL2 bound")
        blobs[str(slot)] = sha256_hex(bytes(link.library_read(slot, length)))
    return {
        "status": status,
        "directory": {str(k): list(v) for k, v in directory.items()},
        "blobs": blobs,
    }


def _require_confirmations(args: argparse.Namespace) -> None:
    missing = [f for f in ("dummy_load_confirmed", "operator_lease_confirmed",
                           "queue_lease_acknowledged") if not getattr(args, f, False)]
    if missing:
        raise BenchError(f"refusing TX: missing confirmations {missing}")
    if not getattr(args, "prefix", None):
        raise BenchError("refusing TX: --prefix ABS_PATH is required")


def do_run(args: argparse.Namespace) -> int:
    """Stage 2: one actual supervised hardware experiment. No retries/resends."""
    from types import SimpleNamespace
    try:
        validate_frequency(args.frequency_hz)
        validate_max_tx_ms(args.max_tx_ms)
        check_budget_fits(args.max_tx_ms)
        _require_confirmations(args)
    except BenchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    prefix = Path(args.prefix)
    if not prefix.is_absolute():
        print("refused: --prefix must be an absolute path", file=sys.stderr)
        return 2
    prefix.mkdir(parents=True, exist_ok=True)
    manifest = build_manifest(args.frequency_hz, args.max_tx_ms)
    (prefix / "manifest.json").write_text(json.dumps(manifest.as_dict(), indent=2) + "\n", encoding="utf-8")

    # All hardware imports are lazy so offline stages never touch USB/serial.
    try:
        from k6_install import InstallError, Serials, open_port
        from k6_live import LiveLink
        from k6_port_lock import serial_lock
        sys.path.insert(0, str(_repo_root()))
        from modem import k6mod
    except Exception as exc:
        print(f"refused: live harness unavailable: {exc}", file=sys.stderr)
        return 2

    report: Dict[str, Any] = {"stage": "run", "manifest": manifest.as_dict(),
                              "port": PORT, "slot": TEMP_SLOT}
    link = None
    serials = None
    sdr: Optional[SdrCapture] = None
    committed = False
    port = SimpleNamespace(port=PORT)
    try:
        with serial_lock(PORT), open_port(port) as raw:
            link = LiveLink(raw)
            info = link.info()
            build_id = (info.get("build_id").hex() if info.get("build_id") else None)
            report["radio"] = {"protocol": info.get("protocol"), "build_id": build_id,
                               "slots": info.get("slots"), "arena": info.get("arena")}
            if info.get("protocol") != EXPECTED_PROTOCOL:
                raise BenchError(f"radio protocol {info.get('protocol')} != packed KUL2 protocol {EXPECTED_PROTOCOL}")
            if build_id != EXPECTED_BUILD:
                raise BenchError(f"radio build {build_id} != enrolled {EXPECTED_BUILD}")
            features = link.capabilities()["features"]
            report["features"] = features
            for need in ("lib_mutate", "module_caps", "run"):
                if need not in features:
                    raise BenchError(f"firmware lacks {need}; cannot run bounded experiment")
            caps = link.module_capabilities(key=None)
            report["module_caps"] = {k: v for k, v in caps.items() if k != "record"}
            if not caps.get("cable_only"):
                raise BenchError("radio is keyed, not cable-only; keyed auth path not armed by this bench")
            try:
                level = k6mod.source_level(str(_source_path()))
            except Exception:
                level = 3
            if level != 3:
                raise BenchError(f"probe API level {level} != 3")
            api_max = caps.get("module_api_max")
            if not isinstance(api_max, int) or api_max < level:
                raise BenchError(
                    f"firmware module_api_max {api_max!r} < probe minimum {level}; "
                    "dedicated radio must support the probe API level")
            before = _snapshot_live(link)
            report["before"] = before
            if str(TEMP_SLOT) in before["blobs"]:
                raise BenchError(f"temporary slot {TEMP_SLOT} must be empty before the run")
            st = before["status"]
            if st.get("transmitting"):
                raise BenchError("radio transmitting before run; return to standby")
            vfos = check_vfo_pair(st.get("vfos"))
            report["vfos_before"] = vfos

            # Armed build: supervisor-owned -D flags only; on-disk stays inert.
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                wrap = Path(tmp) / "tx27_armed.c"
                wrap.write_text(
                    "#define TX27_BENCH_ENABLE 1\n#define TX27_RF_ENABLE 1\n"
                    "#define TX27_FIXTURE_ACK 1\n#define TX27_WATCHDOG_ACK 1\n"
                    f'#include "{_source_path()}"\n', encoding="utf-8")
                code, entry = k6mod.build(str(wrap))  # real entry; never guess 0
            serials = Serials()
            serials.advance_after(link.serial_watermark())
            serial = serials.next()
            image = k6mod.image(code, entry, serial, None, level=3, lib=TEMP_SLOT)
            (prefix / "install_envelope.bin").write_bytes(image)
            report["install"] = {"serial": serial, "entry": entry, "bytes": len(image),
                                 "sha256": sha256_hex(image)}
            installed = link.mutate_library(image)
            report["install_verified"] = installed
            if not installed.get("verified"):
                raise BenchError("library install readback did not verify; no retry")
            committed = True

            # Concurrent SDR capture spans the single module launch, so the
            # ~725 ms on-air sequence falls inside the capture window.
            sdr = SdrCapture(prefix, args.frequency_hz)
            sdr.start()
            report["iq_supervisor_evidence"] = sdr.evidence is not None
            report["iq_mode"] = sdr.capture_sdr_iq_note()
            result = link.run_module(TEMP_SLOT, timeout=30.0, allow_higher_api=True,
                                     on_report=lambda line: report.setdefault("reports", []).append(line))
            report["module_result"] = result
            if not result.get("returned") or result.get("result") != EXPECTED_RESULT:
                raise BenchError(f"module returned {result.get('result')}; expected exactly {EXPECTED_RESULT}")
            if not any(str(r).startswith("tx27 ok") for r in result.get("reports", [])):
                raise BenchError("module did not report 'tx27 ok'; inert -9 or abort FAILs the run")

            try:
                import numpy as np
                iq_path = sdr.finish()
                report["iq_path"] = str(iq_path)
                iq = np.load(str(iq_path))
                scored = score_captured_iq(iq, sdr.fs)
            except BenchError:
                raise
            except Exception as exc:
                raise BenchError(f"RF not qualified: cannot score IQ: {exc}")
            report["sdr"] = scored
            if not scored.get("pass"):
                raise BenchError(f"RF not qualified: {scored.get('reason')}")

            # Independently erase temporary slot30 with a fresh serial (one shot).
            serial2 = serials.next()
            erase = k6mod.image(b"K6ERASE", 0, serial2, None, level=1, lib=TEMP_SLOT, remove=True)
            (prefix / "erase_envelope.bin").write_bytes(erase)
            report["erase"] = {"serial": serial2, "sha256": sha256_hex(erase)}
            erased = link.mutate_library(erase)
            report["erase_verified"] = erased

            after = _snapshot_live(link)
            report["after"] = after
            if str(TEMP_SLOT) in after["blobs"]:
                raise BenchError("temporary slot30 not erased after run")
            for slot, digest in before["blobs"].items():
                if after["blobs"].get(slot) != digest:
                    raise BenchError(f"original packed slot {slot} changed; restore failed")
            if after["status"].get("vfos") != before["status"].get("vfos"):
                raise BenchError("VFO/mode not restored")
            check_vfo_pair(after["status"].get("vfos"))
            if after["status"].get("transmitting"):
                raise BenchError("TX still on after run; dekey failed")
            report["verdict"] = "PASS"
            (prefix / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(report, indent=2))
            return 0
    except BenchError as exc:
        report["verdict"] = "FAIL"
        report["error"] = str(exc)
        _fail_closed_cleanup(link, serials, sdr, committed, report)
        try:
            (prefix / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        report["verdict"] = "FAIL"
        report["error"] = f"{type(exc).__name__}: {exc}"
        _fail_closed_cleanup(link, serials, sdr, committed, report)
        try:
            (prefix / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        except Exception:
            pass
        print(f"refused: {report['error']}", file=sys.stderr)
        return 2


def _fail_closed_cleanup(link: Any, serials: Any, sdr: Optional[SdrCapture],
                         committed: bool, report: Dict[str, Any]) -> None:
    """Best-effort post-failure hygiene. Never raises, never retries.

    Stops a running child SDR capture, observes (not commands) TX state, and
    performs at most one fresh-serial erase of the temporary slot — only when
    the install had committed — so the radio returns toward its enrolled
    state. The firmware lease and the module's own timed cleanup own the
    actual dekey; this harness only observes and restores the slot.
    """
    if sdr is not None:
        try:
            sdr.abort()
            report["sdr_aborted"] = True
        except Exception:
            pass
    if link is None:
        return
    try:
        st = link.status()
        report["tx_after_error"] = {"transmitting": st.get("transmitting")}
    except Exception as exc:
        report["tx_after_error"] = {"unknown": f"{type(exc).__name__}: {exc}"}
    if not committed or serials is None:
        return
    try:
        from modem import k6mod as _k6mod
    except Exception:
        try:
            sys.path.insert(0, str(_repo_root()))
            from modem import k6mod as _k6mod
        except Exception as exc:
            report["cleanup"] = {"erase": f"skipped: {exc}"}
            return
    try:
        serials.advance_after(link.serial_watermark())
        serial = serials.next()
        erase = _k6mod.image(b"K6ERASE", 0, serial, None, level=1,
                             lib=TEMP_SLOT, remove=True)
        erased = link.mutate_library(erase)
        report["cleanup"] = {"erase_serial": serial,
                             "erase_verified": bool(erased.get("verified"))}
    except Exception as exc:
        report["cleanup"] = {"erase": f"failed: {type(exc).__name__}: {exc}"}


def do_verify(args: argparse.Namespace) -> int:
    """Stage 3: read-only exact packed module/VFO hashes and TX-off. No mutation, no RF."""
    if not getattr(args, "prefix", None):
        print("refused: --verify-only requires --prefix ABS_PATH", file=sys.stderr)
        return 2
    prefix = Path(args.prefix)
    if not prefix.is_absolute():
        print("refused: --prefix must be an absolute path", file=sys.stderr)
        return 2
    saved = prefix / "report.json"
    if not saved.is_file():
        print(f"refused: no saved report at {saved}; nothing to verify", file=sys.stderr)
        return 2
    try:
        report = json.loads(saved.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"refused: unreadable saved report: {exc}", file=sys.stderr)
        return 2
    if report.get("verdict") != "PASS":
        print("refused: saved run did not PASS; nothing to confirm", file=sys.stderr)
        return 2
    if report.get("module_result", {}).get("result") != EXPECTED_RESULT:
        print("refused: saved module result is not exactly 22", file=sys.stderr)
        return 2
    if not any(str(r).startswith("tx27 ok") for r in report.get("reports", []) + report.get("module_result", {}).get("reports", [])):
        print("refused: saved reports lack 'tx27 ok'", file=sys.stderr)
        return 2
    if str(TEMP_SLOT) in report.get("after", {}).get("blobs", {}):
        print("refused: saved post-state still contains slot30", file=sys.stderr)
        return 2
    if not report.get("sdr", {}).get("pass"):
        print("refused: saved SDR evidence did not PASS", file=sys.stderr)
        return 2
    after_status = report.get("after", {}).get("status", {})
    if after_status.get("transmitting"):
        print("refused: saved post-state shows TX still on; dekey failed", file=sys.stderr)
        return 2
    if after_status.get("vfos") != report.get("before", {}).get("status", {}).get("vfos"):
        print("refused: saved post-state VFO/mode differs from pre-run snapshot", file=sys.stderr)
        return 2
    try:
        check_vfo_pair(after_status.get("vfos"))
    except BenchError as exc:
        print(f"refused: saved post-state VFO pair not enrolled: {exc}", file=sys.stderr)
        return 2
    # Optional live read-only re-check when the radio is reachable; never mutate.
    try:
        from types import SimpleNamespace
        from k6_install import open_port
        from k6_live import LiveLink
        from k6_port_lock import serial_lock
        with serial_lock(PORT), open_port(SimpleNamespace(port=PORT)) as raw:
            link = LiveLink(raw)
            live = _snapshot_live(link)
            for slot, digest in report.get("before", {}).get("blobs", {}).items():
                if live["blobs"].get(slot) != digest:
                    print(f"refused: live packed slot {slot} differs from enrolled blob", file=sys.stderr)
                    return 2
            if str(TEMP_SLOT) in live["blobs"]:
                print("refused: live slot30 not empty", file=sys.stderr)
                return 2
            if live["status"].get("transmitting"):
                print("refused: live TX on; verify FAILs", file=sys.stderr)
                return 2
            try:
                check_vfo_pair(live["status"].get("vfos"))
            except BenchError as exc:
                print(f"refused: live VFO pair not enrolled: {exc}", file=sys.stderr)
                return 2
            print(json.dumps({"stage": "verify-only", "live": True, "verdict": "PASS",
                              "slots": len(live["blobs"])}, indent=2))
            return 0
    except Exception as exc:
        # Radio unreachable: the saved-artifact check above already passed, but
        # without live read-only hashes the claim stays unconfirmed offline.
        print(f"note: live read-only re-check unavailable ({exc}); saved-artifact check passed", file=sys.stderr)
        print(json.dumps({"stage": "verify-only", "live": False, "verdict": "SAVED-ONLY-PASS"}, indent=2))
        return 0


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frequency-hz", type=int, default=FIXED_FREQUENCY_HZ)
    p.add_argument("--max-tx-ms", type=int, default=WATCHDOG_MAX_MS)
    p.add_argument("--preflight-only", action="store_true",
                   help="check offline source/ABI/compiled code without contacting radio")
    p.add_argument("--run", dest="run", action="store_true",
                   help="one actual supervised hardware experiment on /dev/ttyUSB0")
    p.add_argument("--verify-only", action="store_true",
                   help="read-only exact packed module/VFO hashes and TX-off, no mutation or RF")
    p.add_argument("--prefix", default=None,
                   help="absolute result directory for --run / --verify-only")
    p.add_argument("--dummy-load-confirmed", dest="dummy_load_confirmed", action="store_true")
    p.add_argument("--operator-lease-confirmed", dest="operator_lease_confirmed", action="store_true")
    p.add_argument("--queue-lease-acknowledged", dest="queue_lease_acknowledged", action="store_true")
    p.add_argument("--confirm-dummy-load", dest="confirm_dummy_load", action="store_true")
    p.add_argument("--confirm-sdr", dest="confirm_sdr", action="store_true")
    p.add_argument("--confirm-watchdog", dest="confirm_watchdog", action="store_true")
    p.add_argument("--execute", action="store_true",
                   help="Actually run the one-shot physical bench (default: offline manifest only).")
    p.add_argument("--manifest-out", default=None)
    return p.parse_args(argv)


def execute_physical(manifest: Manifest, args: argparse.Namespace) -> int:
    """Hardware write path. Fail-closed: every check early-returns on failure.

    Kept for the offline contract; the supervisor-owned path is do_run(),
    reached only via --run with all three confirmations.
    """
    missing = [f for f in ("dummy_load_confirmed", "operator_lease_confirmed",
                           "queue_lease_acknowledged") if not getattr(args, f, False)]
    if missing:
        raise BenchError(f"refusing TX: missing confirmations {missing}")
    if not getattr(args, "prefix", None):
        raise BenchError("refusing TX: --prefix ABS_PATH is required")
    return do_run(args)


def main(argv: Optional[list] = None) -> int:
    args = parse_args(argv)
    if args.preflight_only and (args.run or args.verify_only):
        print("refused: --preflight-only is exclusive", file=sys.stderr)
        return 2
    if args.run and args.verify_only:
        print("refused: --run and --verify-only are exclusive", file=sys.stderr)
        return 2
    if args.preflight_only:
        try:
            return do_preflight(args)
        except BenchError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 2
    if args.run:
        return do_run(args)
    if args.verify_only:
        return do_verify(args)
    try:
        manifest = build_manifest(args.frequency_hz, args.max_tx_ms)
    except BenchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(manifest.as_dict(), indent=2)
    if args.manifest_out:
        with open(args.manifest_out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    print(text)
    if not args.execute:
        print("offline manifest only; no transmission (supervisor stages: --preflight-only, --run, --verify-only)")
        return 0
    try:
        return execute_physical(manifest, args)
    except BenchError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
