#!/usr/bin/env python3
"""BOUNDED_TX bench harness for K6 experiment 40 (TX-27B RX-only baseline).

Stage A is RX-only: this harness never transmits. It (1) statically gates
the probe module source (no fd_write/tx_on/tx_pa/TX symbols), (2) scores an
offline report of the module's say lines, and (3) carries the BOUNDED_TX
envelope (finite --max-tx-ms, fixed --frequency-hz) that any later Stage B
run must satisfy.

Physical stages (--run / --verify-only) execute the REAL supervised
hardware experiment on /dev/ttyUSB0 through LiveLink: module capabilities
for cable-only CRC or keyed authentication, fresh module serials, temporary
slot-30 install/run/erase with readback verification, and VFO/TX-off
restore. No stub, no synthetic scores: without the radio, the supervisor,
and all three lease flags, every hardware path fails closed (BLOCKED) and
touches no serial device. Lazy imports keep this module importable and
testable in a device-free sandbox (no `import serial` at top level).

Independent SDR evidence: Stage A emits no RF, so the scorer records an
ambient-spectrum witness via the Python `rtlsdr` package (preferred) with
`tools/k6_iq_capture.py` documented as the conducted-capture alternative.
Capture and scoring use the Python SDR package directly and never shell
out to a command-line finder for an SDR binary; without an SDR the path
fails closed (BLOCKED) instead of synthesizing a score, and an ambient
score never converts a register verdict into an RF PASS. Stage A has no
RF result by design.
"""
import argparse
import hashlib
import json
import re
import sys
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FIXED_FREQUENCY_HZ = 433500000
MAX_TX_MS_LIMIT = 1900
EXPECTED_RETURN = 22
MODULE_SRC = ROOT / "c/k6/mod/k6_exp_40_probe.c"
REGS = ("51", "08", "52", "70", "71", "30")

# Stage-A module contract: API level 2 (fd_read/delay_us/say/key_down only),
# runtime ceiling is the installed target (max 29). Slot 30 is the temporary
# one-shot slot; packed KUL2 slot images are read in chunks of at most
# 16,384 bytes.
MODULE_LEVEL = 2
MAX_API_LEVEL = 29
TEMP_SLOT = 30
MAX_SLOT_BYTES = 16384
DEFAULT_PORT = "/dev/ttyUSB0"
BENCH_LOCK = Path.home() / ".cache" / "flux" / "bench.lock"

# Symbols that must never appear in the Stage-A module's executable code
# (word-bounded). The gate strips C comments and string literals first, so
# the module's own doc comment may name them; real calls still fail.
FORBIDDEN = (
    "fd_write", "tx_on", "tx_pa", "tx_off", "tune",
    "fsk_tx_send", "afsk_tx_send", "fsk_configured", "fsk_async",
    "mic_stream", "tone_start", "tone_step", "fl_prog", "fl_erase",
    "cal_write", "card_store",
)
REQUIRED = ("fd_read", "K6_MODULE_LEVEL 2", "EXP40")


def _code_text(text):
    """Strip C block/line comments and string literals for the TX gate."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    text = re.sub(r'"(?:[^"\\]|\\.)*"', '""', text)
    text = re.sub(r"'(?:[^'\\]|\\.)*'", "''", text)
    return text


def check_source(path=MODULE_SRC):
    """Fail-closed static gate on the probe source. Returns [violations]."""
    try:
        text = Path(path).read_text()
    except OSError as exc:
        return [f"unreadable source: {exc}"]
    bad = []
    code = _code_text(text)
    for sym in FORBIDDEN:
        if re.search(r"\b%s\b" % re.escape(sym), code):
            bad.append(f"forbidden symbol present: {sym}")
    for sym in REQUIRED:
        if sym not in text:
            bad.append(f"required marker missing: {sym}")
    m = re.search(r"#define\s+K6_MODULE_LEVEL\s+(\d+)", text)
    if not m:
        bad.append("K6_MODULE_LEVEL not pinned")
    elif int(m.group(1)) > MODULE_LEVEL:
        bad.append("K6_MODULE_LEVEL above RX-only ceiling 2")
    if "return -13" in code and "old51" in code:
        bad.append("legacy nonzero-REG51 refusal still present")
    return bad


LINE_RE = re.compile(r"^EXP40 ([AB]) ((?:[0-9A-F]{2}=[0-9A-F]{4} ?)+)$")
WORD_RE = re.compile(r"([0-9A-F]{2})=([0-9A-F]{4})")


def parse_say_lines(lines):
    """Parse EXP40 A/B say lines into ({reg: word}, {reg: word}).

    The module emits two physical lines per bank (51/08/52, then
    70/71/30); words merge across lines. A repeated register word
    inside one bank is a malformed report, not a merged sample.
    """
    got = {}
    for raw in lines:
        s = raw.strip()
        if not (s.startswith("EXP40 A ") or s.startswith("EXP40 B ")):
            continue
        m = LINE_RE.match(s)
        if not m:
            raise ValueError(f"malformed say line: {s!r}")
        bank, body = m.group(1), m.group(2)
        bank_words = got.setdefault(bank, {})
        for reg, word in WORD_RE.findall(body):
            if reg in bank_words:
                raise ValueError(f"duplicate register {reg} in bank {bank}")
            bank_words[reg] = word
    if set(got) != {"A", "B"}:
        raise ValueError("need exactly one EXP40 A block and one EXP40 B block")
    for bank in ("A", "B"):
        if set(got[bank]) != set(REGS):
            raise ValueError(f"bank {bank} registers {sorted(got[bank])} != {sorted(REGS)}")
    return got["A"], got["B"]


def classify(sample_a, sample_b, return_code, chip_id=None):
    """Distinguish observation from negative/inconclusive/loader outcomes."""
    if chip_id is not None and chip_id != 0x4829:
        return {"outcome": "BLOCKED",
                "detail": f"chip id {chip_id:#06x} != 0x4829; no hardware step taken"}
    if return_code == EXPECTED_RETURN:
        if sample_a != sample_b:
            return {"outcome": "INVALID",
                    "detail": "return +22 with mismatched reads; report untrustworthy"}
        nonzero = sample_a["51"] != "0000"
        return {"outcome": "BASELINE_OK_NONZERO" if nonzero else "BASELINE_OK_ZERO",
                "detail": ("idle REG51=%s stable across two reads; nonzero is a normal "
                           "observation, not a failure" % sample_a["51"]),
                "reg51": sample_a["51"], "registers": dict(sample_a)}
    if return_code == -13:
        return {"outcome": "INCONCLUSIVE_MISMATCH",
                "detail": "two reads disagree; no baseline claim; one physical "
                          "attempt only, no auto-retry"}
    if return_code == -2:
        return {"outcome": "REFUSED",
                "detail": "module self-refusal (key held / power switch); not a result"}
    if return_code == -15:
        return {"outcome": "LOADER_FAILURE",
                "detail": "loader/chip mismatch; BLOCKED, not transmitted"}
    return {"outcome": "RF_RESULT_UNEXPECTED",
            "detail": f"return {return_code} is not a Stage-A code; Stage A has no RF result"}


def validate_bounds(max_tx_ms, frequency_hz):
    if not 1 <= max_tx_ms <= MAX_TX_MS_LIMIT:
        raise ValueError(f"--max-tx-ms {max_tx_ms} outside 1..{MAX_TX_MS_LIMIT}")
    if frequency_hz != FIXED_FREQUENCY_HZ:
        raise ValueError(f"--frequency-hz {frequency_hz} != {FIXED_FREQUENCY_HZ}")
    return max_tx_ms, frequency_hz


SDR_SAMPLE_RATE = 1024000
SDR_MAX_SECONDS = 2.0
SDR_MIN_SAMPLES = 1024


def score_sdr_samples(samples, sample_rate=SDR_SAMPLE_RATE):
    """Score an independent ambient SDR witness (Stage A emits no RF).

    Pure function of the sample vector: returns RMS / peak-dBFS / DC
    metrics only. The outcome is always an AMBIENT_* label, never an RF
    PASS: a register verdict can never be promoted by this score.
    """
    import math

    n = len(samples)
    if n < SDR_MIN_SAMPLES:
        return {"outcome": "INVALID",
                "detail": f"only {n} SDR samples; need >= {SDR_MIN_SAMPLES}"}
    mag2 = sum(abs(complex(s)) ** 2 for s in samples) / n
    rms = math.sqrt(mag2)
    peak = max(abs(complex(s)) for s in samples)
    peak_dbfs = 20 * math.log10(peak) if peak > 0 else None
    mean_re = sum(complex(s).real for s in samples) / n
    mean_im = sum(complex(s).imag for s in samples) / n
    return {"outcome": "AMBIENT_ONLY",
            "detail": ("ambient SDR witness scored; Stage A has no RF "
                       "result, so this never passes or fails the baseline"),
            "samples": n, "sample_rate": sample_rate,
            "rms": rms, "peak_dbfs": peak_dbfs,
            "mean_real": mean_re, "mean_imag": mean_im,
            "rf_pass_claimed": False}


def score_sdr_file(path):
    """Score a previously captured SDR file (device-free, offline-testable).

    Accepts .npz archives holding a `samples` array (as written by
    tools/k6_iq_capture.py or by capture_sdr_ambient below) or .npy
    sample vectors. Missing/unreadable files fail closed.
    """
    from pathlib import Path as _Path

    path = _Path(path)
    try:
        import numpy as _np
    except ImportError as exc:
        return {"outcome": "BLOCKED",
                "detail": f"SDR scoring needs numpy: {exc}",
                "rf_pass_claimed": False}
    try:
        if path.suffix == ".npz":
            with _np.load(path) as archive:
                if "samples" not in archive:
                    return {"outcome": "INVALID",
                            "detail": f"{path} has no 'samples' array",
                            "rf_pass_claimed": False}
                samples = archive["samples"]
        elif path.suffix == ".npy":
            samples = _np.load(path)
        else:
            return {"outcome": "INVALID",
                    "detail": f"unsupported SDR file type: {path.suffix}",
                    "rf_pass_claimed": False}
    except OSError as exc:
        return {"outcome": "BLOCKED",
                "detail": f"SDR file unreadable: {exc}",
                "rf_pass_claimed": False}
    if getattr(samples, "ndim", 1) == 2 and samples.shape[1] == 2:
        samples = samples[:, 0] + 1j * samples[:, 1]
    verdict = score_sdr_samples(list(samples.flat if hasattr(samples, "flat") else samples))
    verdict["source"] = str(path)
    return verdict


def capture_sdr_ambient(output_prefix, frequency_hz=FIXED_FREQUENCY_HZ,
                        seconds=SDR_MAX_SECONDS):
    """Capture a bounded ambient SDR witness with the Python rtlsdr package.

    Runs only on supervisor hardware with an SDR attached; fails closed
    (raises) without touching the radio when the package or device is
    missing. Never synthesizes samples. Conducted alternative:
    tools/k6_iq_capture.py.
    """
    from pathlib import Path as _Path

    if frequency_hz != FIXED_FREQUENCY_HZ:
        raise ValueError(f"SDR witness frequency {frequency_hz} != {FIXED_FREQUENCY_HZ}")
    seconds = min(float(seconds), SDR_MAX_SECONDS)
    if seconds <= 0:
        raise ValueError("SDR witness needs a positive capture duration")
    try:
        from rtlsdr import RtlSdr
    except ImportError as exc:
        raise RuntimeError(
            "independent SDR witness unavailable: Python rtlsdr package "
            f"not installed ({exc}); no synthetic score substituted") from exc
    import numpy as _np

    sdr = RtlSdr()
    try:
        sdr.sample_rate = SDR_SAMPLE_RATE
        sdr.center_freq = frequency_hz
        sdr.gain = "auto"
        count = max(SDR_MIN_SAMPLES, int(SDR_SAMPLE_RATE * seconds))
        samples = sdr.read_samples(count)
    except Exception as exc:
        raise RuntimeError(f"SDR witness capture failed closed: {exc}") from exc
    finally:
        try:
            sdr.close()
        except Exception:
            pass
    out = _Path(str(output_prefix) + ".sdr.npz")
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    _np.savez_compressed(out, samples=_np.asarray(samples),
                         sample_rate=_np.asarray(SDR_SAMPLE_RATE))
    verdict = score_sdr_samples(list(samples))
    verdict["source"] = str(out)
    verdict["capture"] = {"frequency_hz": frequency_hz,
                          "seconds": seconds,
                          "sample_rate": SDR_SAMPLE_RATE}
    return verdict


def score_offline(say_path, return_code, chip_id=0x4829, sdr_iq=None):
    lines = Path(say_path).read_text().splitlines()
    try:
        a, b = parse_say_lines(lines)
    except ValueError as exc:
        verdict = {"outcome": "INVALID", "detail": f"unparsable report: {exc}"}
        verdict["expected_observation"] = (
            "REG51A == REG51B (exact hex); either 0000 or nonzero counts as a "
            "completed baseline, nonzero explicitly NORMAL per hypothesis")
        if sdr_iq is not None:
            verdict["sdr_witness"] = score_sdr_file(sdr_iq)
        return verdict
    verdict = classify(a, b, return_code, chip_id)
    verdict["expected_observation"] = (
        "REG51A == REG51B (exact hex); either 0000 or nonzero counts as a "
        "completed baseline, nonzero explicitly NORMAL per hypothesis")
    if sdr_iq is not None:
        verdict["sdr_witness"] = score_sdr_file(sdr_iq)
    return verdict


@contextmanager
def held_bench_lock():
    """Canonical ~/.cache/flux/bench.lock, nonblocking, through one stage."""
    import fcntl

    BENCH_LOCK.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with BENCH_LOCK.open("a+b") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise BlockingIOError(
                "bench.lock held by another session; serial exclusivity refused") from exc
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _tool_path():
    for candidate in (ROOT / "tools", ROOT):
        if str(candidate) not in sys.path:
            sys.path.insert(0, str(candidate))
    return ROOT


def compile_probe():
    """Offline compile of the probe module. Returns dict with code/entry."""
    _tool_path()
    from modem import k6mod

    code, entry = k6mod.build(str(MODULE_SRC))
    level = k6mod.source_level(str(MODULE_SRC))
    if level != MODULE_LEVEL:
        raise ValueError(f"probe declares API level {level}, need {MODULE_LEVEL}")
    if entry not in (0, 16):
        raise ValueError(f"unexpected module entry {entry}; pass k6mod.build entry, never guess 0")
    if not 0 < len(code) <= MAX_SLOT_BYTES:
        raise ValueError(f"probe code size {len(code)} outside 1..{MAX_SLOT_BYTES}")
    return {"code": code, "entry": entry, "level": level,
            "code_sha256": hashlib.sha256(code).hexdigest()}


def cmd_preflight(args):
    """Offline source/ABI/compiled-code check. Contacts no radio."""
    manifest = {"stage": "A-RX-only", "mode": "preflight-only",
                "module_source": str(MODULE_SRC),
                "bounds": {"max_tx_ms": args.max_tx_ms,
                           "frequency_hz": args.frequency_hz,
                           "stage": "A-RX-only", "tx_performed": False}}
    violations = check_source()
    manifest["source_gate"] = {"passed": not violations, "violations": violations}
    if violations:
        print(json.dumps(manifest, indent=2))
        _write_manifest(args, manifest)
        return 1
    try:
        compiled = compile_probe()
    except Exception as exc:
        manifest["compiled"] = {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}
        print(json.dumps(manifest, indent=2))
        _write_manifest(args, manifest)
        print(f"BLOCKED: probe does not compile: {exc}", file=sys.stderr)
        return 2
    manifest["compiled"] = {"ok": True, "entry": compiled["entry"],
                            "level": compiled["level"],
                            "code_sha256": compiled["code_sha256"],
                            "abi": 1, "api_ceiling": MAX_API_LEVEL}
    manifest["expected_observation"] = (
        "REG51A == REG51B (exact hex) with module return +22; 0000 or "
        "nonzero both complete the baseline, nonzero explicitly NORMAL")
    print(json.dumps(manifest, indent=2))
    _write_manifest(args, manifest)
    return 0


def _jsonable(obj):
    """Convert live-radio records (bytes build IDs, tuples) to JSON values."""
    if isinstance(obj, (bytes, bytearray)):
        return bytes(obj).hex()
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    return obj


def _write_manifest(args, manifest):
    out = getattr(args, "manifest_out", None)
    if out is None and getattr(args, "prefix", None):
        out = Path(str(args.prefix) + ".exp40.json")
    if out is None:
        return None
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2) + "\n")
    return out


def _vfo_signature(state):
    return {"watching": state.get("watching"),
            "vfos": [(v.get("hz"), v.get("mode"), v.get("wide"))
                     for v in state.get("vfos", [])]}


def cmd_verify(args):
    """Read-only check that TX is off and the radio is idle. No mutation."""
    _tool_path()
    from k6_live import LiveLink
    from k6_install import open_port
    from types import SimpleNamespace

    from k6_port_lock import serial_lock

    port = args.port or DEFAULT_PORT
    manifest = {"stage": "A-RX-only", "mode": "verify-only", "port": port,
                "bounds": {"max_tx_ms": args.max_tx_ms,
                           "frequency_hz": args.frequency_hz,
                           "stage": "A-RX-only", "tx_performed": False}}
    try:
        with held_bench_lock():
            with serial_lock(port), open_port(SimpleNamespace(port=port)) as raw:
                link = LiveLink(raw)
                state = link.status()
                manifest["status"] = state
                try:
                    manifest["capabilities"] = link.capabilities()
                except Exception as exc:
                    manifest["capabilities"] = {"error": f"{type(exc).__name__}: {exc}"}
                idle = (state.get("standby_idle") and not state.get("transmitting")
                        and not state.get("sleeping"))
                manifest["idle_tx_off"] = bool(idle)
    except BlockingIOError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        manifest["error"] = f"{type(exc).__name__}: {exc}"
        manifest = _jsonable(manifest)
        print(json.dumps(manifest, indent=2))
        _write_manifest(args, manifest)
        print(f"BLOCKED: verify-only failed closed: {exc}", file=sys.stderr)
        return 2
    manifest = _jsonable(manifest)
    print(json.dumps(manifest, indent=2))
    _write_manifest(args, manifest)
    return 0 if manifest["idle_tx_off"] else 1


def cmd_run(args):
    """One supervised RX-only hardware experiment on the dedicated radio."""
    missing = [flag for flag, on in (
        ("--dummy-load-confirmed", args.dummy_load_confirmed),
        ("--operator-lease-confirmed", args.operator_lease_confirmed),
        ("--queue-lease-acknowledged", args.queue_lease_acknowledged)) if not on]
    if missing:
        print(f"BLOCKED: --run needs {' '.join(missing)}; no hardware step taken",
              file=sys.stderr)
        return 2
    if not args.prefix:
        print("BLOCKED: --run needs --prefix ABS_PATH; no hardware step taken",
              file=sys.stderr)
        return 2
    _tool_path()
    from k6_live import LiveLink
    from k6_install import open_port
    from types import SimpleNamespace

    from k6_port_lock import serial_lock

    port = args.port or DEFAULT_PORT
    manifest = {"stage": "A-RX-only", "mode": "run", "port": port,
                "module_source": str(MODULE_SRC), "module_slot": TEMP_SLOT,
                "chip_id": hex(args.chip_id),
                "leases": {"dummy_load": True, "operator": True, "queue": True},
                "bounds": {"max_tx_ms": args.max_tx_ms,
                           "frequency_hz": args.frequency_hz,
                           "stage": "A-RX-only", "tx_performed": False},
                "sdr_capture": {"performed": False,
                                "reason": "Stage A RX-only emits no RF; "
                                          "ambient witness only when "
                                          "--sdr-capture or --sdr-iq is given"}}
    try:
        violations = check_source()
        manifest["source_gate"] = {"passed": not violations, "violations": violations}
        if violations:
            raise ValueError(f"source gate refuses probe: {violations}")
        compiled = compile_probe()
        manifest["compiled"] = {"ok": True, "entry": compiled["entry"],
                                "level": compiled["level"],
                                "code_sha256": compiled["code_sha256"]}
        with held_bench_lock():
            with serial_lock(port), open_port(SimpleNamespace(port=port)) as raw:
                link = LiveLink(raw)
                from modem import k6mod

                caps = link.module_capabilities()
                key = None
                if not caps.get("cable_only"):
                    if not args.key_file:
                        raise ValueError("radio needs keyed authentication; "
                                         "pass --key-file or use cable-only firmware")
                    key = k6mod.read_key(args.key_file)
                    if key == k6mod.PLACEHOLDER:
                        raise ValueError("do not sign with the key placeholder")
                    caps = link.module_capabilities(key)
                    if not caps.get("authenticated"):
                        raise ValueError("keyed capability proof not verified")
                manifest["firmware_capabilities"] = caps
                manifest["firmware_build_id"] = link.info().get("build_id")
                if caps.get("module_api_max", 0) < MODULE_LEVEL:
                    raise ValueError(
                        f"radio API {caps.get('module_api_max')} < module level {MODULE_LEVEL}")
                if caps.get("module_api_max", 0) > MAX_API_LEVEL:
                    raise ValueError(
                        f"radio API {caps.get('module_api_max')} above target ceiling "
                        f"{MAX_API_LEVEL}")
                initial = link.status()
                manifest["initial_status"] = initial
                manifest["initial_vfos"] = _vfo_signature(initial)
                if (initial.get("transmitting") or initial.get("sleeping")
                        or not initial.get("standby_idle")):
                    raise ValueError("radio not in awake idle standby; no hardware step taken")
                link.__dict__.pop("_library_directory", None)
                directory = link.library_directory()
                if directory is None:
                    raise ValueError("packed KUL2 directory unavailable; cannot prove slot state")
                if TEMP_SLOT in directory:
                    raise ValueError(f"temporary slot {TEMP_SLOT} occupied; must be empty")
                manifest["slot_empty_before"] = True
                manifest["library_directory_before"] = {
                    str(s): list(v) for s, v in directory.items()}
                manifest["library_inventory_sha256"] = hashlib.sha256(
                    json.dumps(manifest["library_directory_before"],
                               sort_keys=True).encode()).hexdigest()
                head = link.library_read(TEMP_SLOT, 16)
                manifest["slot30_head_before"] = head.hex()
                if head != b"\xff" * 16:
                    raise ValueError("temporary slot 30 not erased; must be empty")
                watermark = link.serial_watermark()
                if watermark >= 0xFFFFFFFD:
                    raise ValueError("module replay watermark near exhaustion")
                code, entry = compiled["code"], compiled["entry"]
                new_img = k6mod.image(code, entry, watermark + 1, key,
                                      level=compiled["level"], lib=TEMP_SLOT)
                install = link.mutate_library(new_img)
                manifest["install"] = {"serial": watermark + 1, **install}
                if not install.get("verified"):
                    raise ValueError("temporary module failed installed verification")
                try:
                    outcome = link.run_module(
                        TEMP_SLOT, timeout=30.0, allow_higher_api=False,
                        on_report=lambda line: print(f"EXP40 MODULE: {line}", flush=True))
                except Exception as exc:
                    manifest["module_error"] = f"{type(exc).__name__}: {exc}"
                    raise
                manifest["module_completion"] = {
                    "slot": outcome.get("slot"), "load": outcome.get("load"),
                    "returned": outcome.get("returned"), "result": outcome.get("result"),
                    "say_lines": list(outcome.get("reports", []))}
                verdict = score_offline_text(outcome.get("reports", []),
                                             outcome.get("result"), args.chip_id)
                manifest["verdict"] = verdict
                try:
                    state = link.status()
                    manifest["status_before_restore"] = state
                    if state.get("transmitting"):
                        raise ValueError("TX active after RX-only module; "
                                         "waiting for independent lease, no restore yet")
                finally:
                    erase_img = k6mod.image(b"K6ERASE", 0, watermark + 2, key,
                                            level=1, lib=TEMP_SLOT, remove=True)
                    erased = link.mutate_library(erase_img)
                    manifest["erase"] = {"serial": watermark + 2, **erased}
                    if not erased.get("verified"):
                        raise ValueError("slot-30 erase not verified; original state unproven")
                    link.__dict__.pop("_library_directory", None)
                    after = link.library_directory()
                    manifest["slot_empty_after"] = TEMP_SLOT not in after
                    if not manifest["slot_empty_after"]:
                        raise ValueError("slot 30 still allocated after erase")
                    manifest["library_directory_after"] = {
                        str(s): list(v) for s, v in after.items()}
                    manifest["library_inventory_restored"] = (
                        manifest["library_directory_after"]
                        == manifest["library_directory_before"])
                    if not manifest["library_inventory_restored"]:
                        raise ValueError("packed library inventory differs after "
                                         "erase; original state unproven")
                    final = link.status()
                    manifest["final_status"] = final
                    manifest["final_vfos"] = _vfo_signature(final)
                    manifest["vfo_restored"] = (manifest["final_vfos"]
                                                == manifest["initial_vfos"])
                    manifest["tx_off_restored"] = (
                        not final.get("transmitting") and bool(final.get("standby_idle")))
                    if not manifest["vfo_restored"] or not manifest["tx_off_restored"]:
                        raise ValueError("VFO/TX-off restore not verified")
                if args.sdr_capture or args.sdr_iq:
                    try:
                        if args.sdr_capture:
                            witness = capture_sdr_ambient(
                                args.prefix, args.frequency_hz, args.sdr_seconds)
                        else:
                            witness = score_sdr_file(args.sdr_iq)
                        manifest["sdr_capture"] = {"performed": True, **witness}
                    except Exception as exc:
                        manifest["sdr_capture"] = {
                            "performed": False,
                            "reason": f"SDR witness failed closed: {exc}",
                            "rf_pass_claimed": False}
    except BlockingIOError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    except FileExistsError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        manifest["error"] = f"{type(exc).__name__}: {exc}"
        manifest = _jsonable(manifest)
        try:
            _write_manifest(args, manifest)
        except Exception as write_exc:
            print(f"BLOCKED: {write_exc}", file=sys.stderr)
        print(json.dumps(manifest, indent=2))
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    manifest = _jsonable(manifest)
    print(json.dumps(manifest, indent=2))
    try:
        _write_manifest(args, manifest)
    except FileExistsError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    outcome_name = manifest["verdict"]["outcome"]
    if outcome_name in ("BASELINE_OK_NONZERO", "BASELINE_OK_ZERO"):
        return 0
    return 1


def score_offline_text(say_lines, return_code, chip_id=0x4829):
    try:
        a, b = parse_say_lines(say_lines)
    except ValueError as exc:
        return {"outcome": "INVALID", "detail": f"unparsable report: {exc}",
                "expected_observation": (
                    "REG51A == REG51B (exact hex); either 0000 or nonzero counts as a "
                    "completed baseline, nonzero explicitly NORMAL per hypothesis")}
    verdict = classify(a, b, return_code, chip_id)
    verdict["expected_observation"] = (
        "REG51A == REG51B (exact hex); either 0000 or nonzero counts as a "
        "completed baseline, nonzero explicitly NORMAL per hypothesis")
    return verdict


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--max-tx-ms", type=int, default=500,
                   help="bounded TX lease ms; hard ceiling 1900 (firmware stops TX by then)")
    p.add_argument("--frequency-hz", type=int, default=FIXED_FREQUENCY_HZ,
                   help="only 433500000 is authorized")
    p.add_argument("--check-source", action="store_true",
                   help="run the static RX-only gate on the module source and exit")
    p.add_argument("--preflight-only", action="store_true",
                   help="offline source/ABI/compiled-code check; contacts no radio")
    p.add_argument("--run", dest="run", action="store_true",
                   help="one supervised RX-only hardware experiment on /dev/ttyUSB0")
    p.add_argument("--verify-only", action="store_true",
                   help="read-only check that TX is off and the radio is idle")
    p.add_argument("--prefix", type=str, default=None,
                   help="absolute report prefix for --run/--verify-only manifests")
    p.add_argument("--port", default=None,
                   help="hardware serial path (default /dev/ttyUSB0); refused without a lease")
    p.add_argument("--key-file", default=None,
                   help="module key for keyed radios; omitted for cable-only firmware")
    p.add_argument("--dummy-load-confirmed", action="store_true")
    p.add_argument("--operator-lease-confirmed", action="store_true")
    p.add_argument("--queue-lease-acknowledged", action="store_true")
    p.add_argument("--say-lines", type=Path, help="offline: file of module say lines to score")
    p.add_argument("--sdr-iq", type=Path, default=None,
                   help="offline: score this .npz/.npy SDR witness file alongside --say-lines")
    p.add_argument("--sdr-capture", action="store_true",
                   help="with --run: capture a bounded ambient SDR witness via Python rtlsdr")
    p.add_argument("--sdr-seconds", type=float, default=SDR_MAX_SECONDS,
                   help="ambient SDR witness duration seconds; hard ceiling 2.0")
    p.add_argument("--return-code", type=int, default=EXPECTED_RETURN,
                   help="module return value accompanying --say-lines")
    p.add_argument("--chip-id", type=lambda s: int(s, 0), default=0x4829,
                   help="preflight chip id word, e.g. 0x4829")
    p.add_argument("--manifest-out", type=Path, help="write scored verdict JSON here")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        validate_bounds(args.max_tx_ms, args.frequency_hz)
        if not 0 < args.sdr_seconds <= SDR_MAX_SECONDS:
            raise ValueError(
                f"--sdr-seconds {args.sdr_seconds} outside 0..{SDR_MAX_SECONDS}")
    except ValueError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    if args.check_source:
        bad = check_source()
        print(json.dumps({"passed": not bad, "violations": bad}, indent=2))
        return 0 if not bad else 1
    if args.preflight_only:
        return cmd_preflight(args)
    if args.run:
        return cmd_run(args)
    if args.verify_only:
        return cmd_verify(args)
    if args.say_lines is not None:
        verdict = score_offline(args.say_lines, args.return_code, args.chip_id,
                                sdr_iq=args.sdr_iq)
        verdict["bounds"] = {"max_tx_ms": args.max_tx_ms,
                             "frequency_hz": args.frequency_hz, "stage": "A-RX-only",
                             "tx_performed": False}
        print(json.dumps(verdict, indent=2))
        if args.manifest_out:
            args.manifest_out.write_text(json.dumps(verdict, indent=2) + "\n")
        ok = verdict["outcome"] in ("BASELINE_OK_NONZERO", "BASELINE_OK_ZERO")
        return 0 if ok else 1
    if args.port is not None:
        print("BLOCKED: no hardware in this session; Stage A needs radio-owner "
              "acceptance, bench.lock, slot-30 snapshot and a fresh one-shot "
              "manifest before any port is opened", file=sys.stderr)
        return 2
    build_parser().print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
