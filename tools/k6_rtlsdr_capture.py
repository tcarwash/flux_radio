#!/usr/bin/env python3
"""Explicit receive-only RTL-SDR capture for the local Flux Catalog.

One request, one bounded synchronous librtlsdr capture in a short-lived child.
No K6 serial/RF TX or SPI access; no saved data unless the user downloads IQ.
The child has a hard wall-clock timeout enforced by the Catalog parent.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes as C
try:
    import fcntl
except ImportError:  # Windows can still use the selector; no unsafe unlocked capture.
    fcntl = None
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from k6_rtlsdr_devices import enumerate_receivers

SAMPLE_RATE_HZ = 1_024_000
BLOCK_BYTES = 131_072  # 65,536 complex unsigned-byte samples
DURATIONS_MS = (128, 256, 512)  # 2/4/8 exactly sized chunks
CHILD_TIMEOUT_SECONDS = 7
MAX_CAPTURE_BYTES = SAMPLE_RATE_HZ * 2 * max(DURATIONS_MS) // 1000
MIN_CENTER_HZ, MAX_CENTER_HZ = 25_000_000, 1_700_000_000
META_PREFIX = "FLUX_SDR_RESULT:"  # libc/librtlsdr can write diagnostics to stderr


def receiver_lease_path(serial: str, *, runtime_dir: Path | None = None) -> Path:
    """Same per-receiver lock across Catalog profiles in one OS user session."""
    if not isinstance(serial,str) or not serial or len(serial)>100:
        raise ValueError("Invalid RTL-SDR serial for receiver lease")
    home=Path(os.environ.get("XDG_RUNTIME_DIR") or (Path.home()/".cache"/"flux"))
    folder=Path(runtime_dir) if runtime_dir is not None else home
    digest=hashlib.sha256(serial.encode("utf-8")).hexdigest()[:24]
    return folder/("flux-rtl-"+digest+".lock")


class CaptureBusy(RuntimeError):
    """Another Catalog capture currently owns the lease."""


def validate(index: int, serial: str, center_hz: int, duration_ms: int) -> None:
    if type(index) is not int or not 0 <= index <= 15:
        raise ValueError("Invalid RTL-SDR index")
    if not isinstance(serial, str) or not 1 <= len(serial) <= 100 or (
            any(ord(ch) < 33 or ord(ch) > 126 for ch in serial)):
        raise ValueError("Re-discover a receiver with a stable USB serial")
    if type(center_hz) is not int or not MIN_CENTER_HZ <= center_hz <= MAX_CENTER_HZ:
        raise ValueError("Capture center frequency is outside RTL-SDR tuning limits")
    if type(duration_ms) is not int or duration_ms not in DURATIONS_MS:
        raise ValueError("Capture length must be 128, 256 or 512 ms")


def _native_function(lib, name: str, argtypes, restype=C.c_int):
    fn=getattr(lib, "rtlsdr_"+name)
    fn.argtypes=argtypes
    fn.restype=restype
    return fn


def _check_device_identity(lib, index: int, serial: str) -> None:
    """Refuse ambiguous serials and index reordering, even after opening."""
    devices=enumerate_receivers(library=lib)
    matches=[d for d in devices if d.get("serial")==serial]
    if len(matches)!=1 or matches[0]["index"]!=index:
        raise RuntimeError("RTL-SDR identity changed or serial is not unique; rediscover")


@contextlib.contextmanager
def exclusive_capture(lock_path: Path):
    """Cross-process nonblocking Catalog lease; never locks the K6 serial port."""
    if fcntl is None:
        raise RuntimeError("Exclusive RTL-SDR capture currently requires a POSIX host")
    lock_path=Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    flags=os.O_WRONLY|os.O_CREAT
    if hasattr(os,"O_NOFOLLOW"):
        flags|=os.O_NOFOLLOW
    fd=os.open(lock_path,flags,0o600)
    try:
        os.fchmod(fd,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CaptureBusy("Another Catalog RTL-SDR capture is in progress") from exc
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd,fcntl.LOCK_UN)
        os.close(fd)


def capture_iq(*, index: int, serial: str, center_hz: int,
               duration_ms: int, lock_path: Path, library=None) -> tuple[bytes,dict]:
    """Run a single bounded read; caller must use a killable child for web requests."""
    validate(index,serial,center_hz,duration_ms)
    with exclusive_capture(lock_path):
        if library is None:
            try:
                library=C.CDLL("librtlsdr.so.0")
            except OSError as exc:
                raise RuntimeError("librtlsdr is not installed") from exc
        _check_device_identity(library,index,serial)
        open_device=_native_function(library,"open",[C.POINTER(C.c_void_p),C.c_uint])
        close_device=_native_function(library,"close",[C.c_void_p])
        sample_rate=_native_function(library,"set_sample_rate",[C.c_void_p,C.c_uint32])
        tune=_native_function(library,"set_center_freq",[C.c_void_p,C.c_uint32])
        gain_mode=_native_function(library,"set_tuner_gain_mode",[C.c_void_p,C.c_int])
        reset=_native_function(library,"reset_buffer",[C.c_void_p])
        read=_native_function(library,"read_sync",[C.c_void_p,C.c_void_p,C.c_int,
                                                  C.POINTER(C.c_int)])
        bias_tee=getattr(library,"rtlsdr_set_bias_tee",None)
        if bias_tee is not None:
            bias_tee.argtypes=[C.c_void_p,C.c_int]
            bias_tee.restype=C.c_int
        handle=C.c_void_p()
        try:
            if open_device(C.byref(handle),index)!=0:
                raise CaptureBusy("RTL-SDR is busy or could not be opened")
            if not handle.value:
                raise RuntimeError("RTL-SDR open returned an invalid device handle")
            _check_device_identity(library,index,serial)
            # Receive only; explicitly leave the bias tee OFF.
            if bias_tee is not None and bias_tee(handle,0)!=0:
                raise RuntimeError("Could not disable RTL-SDR bias tee")
            for name,fn,val in (
                    ("sample rate",sample_rate,SAMPLE_RATE_HZ),
                    ("center frequency",tune,center_hz),
                    ("auto gain",gain_mode,0)):
                if fn(handle,val)!=0:
                    raise RuntimeError("RTL-SDR could not configure "+name)
            for getter,value in (("get_sample_rate",SAMPLE_RATE_HZ),
                                 ("get_center_freq",center_hz)):
                fn=getattr(library,"rtlsdr_"+getter,None)
                if fn is not None:
                    fn.argtypes=[C.c_void_p]
                    fn.restype=C.c_uint32
                    if fn(handle)!=value:
                        raise RuntimeError("RTL-SDR did not confirm requested "+getter)
            if reset(handle)!=0:
                raise RuntimeError("RTL-SDR read-buffer reset failed")
            blocks=[]
            nblocks=duration_ms//64
            if nblocks*BLOCK_BYTES>MAX_CAPTURE_BYTES:
                raise ValueError("Capture exceeds memory budget")
            buf=C.create_string_buffer(BLOCK_BYTES)
            n=C.c_int()
            for _ in range(nblocks):
                n.value=0
                if read(handle,buf,BLOCK_BYTES,C.byref(n))!=0 or n.value!=BLOCK_BYTES:
                    raise RuntimeError("Short or failed RTL-SDR I/Q read; discarding capture")
                blocks.append(buf.raw)
            iq=b"".join(blocks)
        finally:
            if handle.value:
                close_device(handle)
    if len(iq)!=nblocks*BLOCK_BYTES or len(iq)>MAX_CAPTURE_BYTES:
        raise RuntimeError("Unexpected capture size")
    # Deliberately uncalibrated frontend summary, not signal content or
    # an RF emission test. Never infer a safe TX path from a quiet capture.
    square=sum((v-127.5)*(v-127.5) for v in iq)
    extremes=sum(v<=1 or v>=254 for v in iq)
    meta={
        "receiver_serial":serial,
        "device_index":index,
        "center_hz":center_hz,
        "sample_rate_hz":SAMPLE_RATE_HZ,
        "duration_ms":duration_ms,
        "iq_format":"uint8 interleaved I,Q",
        "samples_complex":len(iq)//2,
        "bytes":len(iq),
        "sha256":hashlib.sha256(iq).hexdigest(),
        "rms_adc_counts":round(math.sqrt(square/(len(iq)//2)),3),
        "clipping_fraction":round(extremes/len(iq),8),
        "receive_only":True,
        "calibrated":False,
        "transmission_allowed":False,
        "stored_on_server":False,
    }
    return iq,meta


def run_capture_child(*, index: int, serial: str, center_hz: int,
                      duration_ms: int, lock_path: Path) -> tuple[bytes,dict]:
    """Hard-wall-clock bounded helper, for use inside a web request.

    Real ctypes read_sync can hang in a bad driver; it cannot be safely
    interrupted from a Flask thread. A subprocess timeout kills that handle.
    """
    validate(index,serial,center_hz,duration_ms)
    command=[sys.executable,str(Path(__file__).resolve()),
             "--index",str(index),"--serial",serial,
             "--center-hz",str(center_hz),"--duration-ms",str(duration_ms),
             "--lock",str(lock_path)]
    try:
        proc=subprocess.run(command,capture_output=True,timeout=CHILD_TIMEOUT_SECONDS,
                            stdin=subprocess.DEVNULL,check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("RTL-SDR capture timed out; device may be busy") from exc
    # librtlsdr writes tuner/driver diagnostics to stderr. Locate our own
    # delimited metadata line instead of assuming stderr is pure JSON.
    lines=proc.stderr.decode("utf-8","replace").splitlines()
    own=next((line[len(META_PREFIX):] for line in reversed(lines)
              if line.startswith(META_PREFIX)),None)
    try:
        meta=json.loads(own) if own is not None else None
    except (ValueError,TypeError) as exc:
        raise RuntimeError("Invalid receiver capture report") from exc
    if proc.returncode!=0:
        message=meta.get("error","") if isinstance(meta,dict) else ""
        raise RuntimeError(str(message)[:200] or "RTL-SDR receiver capture failed")
    if (not isinstance(meta,dict) or
        meta.get("device_index")!=index or meta.get("receiver_serial")!=serial or
        meta.get("center_hz")!=center_hz or meta.get("duration_ms")!=duration_ms or
        meta.get("sample_rate_hz")!=SAMPLE_RATE_HZ or
        type(meta.get("bytes")) is not int or
        len(proc.stdout)!=meta["bytes"] or len(proc.stdout)>MAX_CAPTURE_BYTES or
        hashlib.sha256(proc.stdout).hexdigest()!=meta.get("sha256")):
        raise RuntimeError("Receiver returned incomplete, mismatched or corrupt I/Q")
    return proc.stdout,meta


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index",type=int,required=True)
    parser.add_argument("--serial",type=str,required=True)
    parser.add_argument("--center-hz",type=int,required=True)
    parser.add_argument("--duration-ms",type=int,required=True)
    parser.add_argument("--lock",type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        data,meta=capture_iq(index=args.index,serial=args.serial,
                             center_hz=args.center_hz,duration_ms=args.duration_ms,
                             lock_path=args.lock)
    except (CaptureBusy,RuntimeError,ValueError,OSError,AttributeError) as exc:
        print(META_PREFIX+json.dumps({"error":str(exc)[:200]}),file=sys.stderr)
        return 2
    print(META_PREFIX+json.dumps(meta,separators=(",",":")),file=sys.stderr)
    sys.stdout.buffer.write(data)
    return 0


if __name__=="__main__":
    sys.exit(main())
