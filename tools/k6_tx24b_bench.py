#!/usr/bin/env python3
"""BOUNDED_TX bench harness: two bounded native 4800-baud FSK bursts (REG40 fixed per burst).

Offline candidate author for AG7SU Flux radio experiments, issue #26.

Safety contract (enforced in code, not prose):
- Inert by default: no serial/USB/SDR/RF access on import or on a
  default offline run. Hardware access lives only inside run_physical()
  and verify_only(), imported lazily so `import k6_tx24b_bench` never
  touches a device.
- Single fixed bench frequency only: --frequency-hz must equal 433500000.
  Any other value is rejected before any hardware access.
- Firmware-level finite TX/watchdog: --max-tx-ms must be <= 1900, and the
  firmware module (c/k6/mod/tx24b_fsk_reg40_probe.c, TX24B_MAX_TX_MS=1900,
  tx_on(TX24B_MAX_TX_MS)) stops TX within 1900 ms even if the host
  disconnects. This harness never relaxes that bound.
- REG40 fixed for each entire burst: the plan carries exactly two bursts,
  each with one REG40 value held constant; no mid-frame register writing
  (firmware writes REG40 only between fully stopped finite FIFO frames
  with PA dekeyed, never between 08F8 frame-start and the next 00F8 stop,
  never inside the FIFO refill or the status-poll loop, and never after
  that burst's PA activation: each burst keys PA only after its REG40/FIFO
  setup and dekeys before the next burst).
- No re-transmit on fail: one attempt only; a failed burst is reported,
  never retried.
- Exact restoration: postflight verification compares the restored snapshot
  against the pre-burst snapshot; mismatch fails the receipt.
- Independent SDR sync scorer: score_bursts() scores each burst from its own
  sync correlation only, never training on payload or sharing state across
  bursts. The physical path derives its scores only from captured SDR
  evidence (RtlCapture + summarize_raw_iq); synthetic fixture scores are
  never reported as real RF success, and missing/incomplete SDR evidence
  never qualifies.

Physical execution is owned by an independent supervisor with a fresh
bounded one-shot manifest. This file performs no transmission unless the
supervisor invokes `--run` with all three lease gates on /dev/ttyUSB0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

ALLOWED_HZ = 433500000
MAX_TX_MS_LIMIT = 1900
BAUD = 4800
BURST_COUNT = 2
# Two vetted REG40 deviation words (subset of the probe's per-frame set);
# each burst holds one value fixed for its entire duration.
DEFAULT_REG40 = (0x3516, 0x3540)
MIN_SYNC_CORR = 0.90

PORT = "/dev/ttyUSB0"
SLOT = 30
MAX_SLOT_BYTES = 16384
EXPECTED_FIRMWARE_BUILD = "339e08a2b77c7679"
EXPECTED_API_MIN = 3
EXPECTED_MODULE_RESULT = 66  # 2 finite frames x 33 words, firmware return
CAPTURE_CENTER_HZ = 433750000
CAPTURE_SAMPLE_RATE = 1024000


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


PROBE = _repo_root() / "c/k6/mod/tx24b_fsk_reg40_probe.c"
ARMED = _repo_root() / "c/k6/mod/tx24b_fsk_reg40_armed.c"


@dataclass(frozen=True)
class BurstPlan:
    index: int
    reg40: int
    baud: int
    frequency_hz: int
    max_tx_ms: int


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--frequency-hz", type=int, default=ALLOWED_HZ)
    p.add_argument("--max-tx-ms", type=int, default=1900)
    p.add_argument("--reg40-a", type=lambda s: int(s, 0), default=DEFAULT_REG40[0])
    p.add_argument("--reg40-b", type=lambda s: int(s, 0), default=DEFAULT_REG40[1])
    p.add_argument("--dummy-load-confirmed", action="store_true")
    p.add_argument("--operator-lease-confirmed", action="store_true")
    p.add_argument("--queue-lease-acknowledged", action="store_true")
    p.add_argument("--preflight-only", action="store_true",
                   help="Offline source/ABI/compiled-code check; no radio contact.")
    p.add_argument("--run", action="store_true",
                   help="Supervised one-shot hardware experiment on /dev/ttyUSB0.")
    p.add_argument("--verify-only", action="store_true",
                   help="Read-only packed module/VFO hashes and TX-off; no mutation or RF.")
    p.add_argument("--prefix", type=Path, default=None,
                   help="Output prefix for receipt/IQ/slot-backup (physical stages).")
    p.add_argument("--port", default=PORT)
    p.add_argument("--offline", action="store_true",
                   help="Offline dry-run: validate, plan, and score synthetic bursts; no hardware.")
    p.add_argument("--receipt", type=Path, default=None)
    return p


def validate_config(frequency_hz: int, max_tx_ms: int,
                    reg40_a: int, reg40_b: int) -> None:
    """Fail-closed early return: raise on anything outside the bounded envelope."""
    if frequency_hz != ALLOWED_HZ:
        raise ValueError(f"refuse: --frequency-hz must be exactly {ALLOWED_HZ}, got {frequency_hz}")
    if not isinstance(max_tx_ms, int) or max_tx_ms <= 0 or max_tx_ms > MAX_TX_MS_LIMIT:
        raise ValueError(f"refuse: --max-tx-ms must be in (0, {MAX_TX_MS_LIMIT}], got {max_tx_ms}")
    for name, reg in (("reg40-a", reg40_a), ("reg40-b", reg40_b)):
        if not isinstance(reg, int) or not 0 <= reg <= 0xFFFF:
            raise ValueError(f"refuse: --{name} must be a 16-bit word, got {reg!r}")


def build_plan(frequency_hz: int, max_tx_ms: int,
               reg40_a: int, reg40_b: int) -> list[BurstPlan]:
    validate_config(frequency_hz, max_tx_ms, reg40_a, reg40_b)
    return [
        BurstPlan(index=0, reg40=reg40_a, baud=BAUD,
                  frequency_hz=frequency_hz, max_tx_ms=max_tx_ms),
        BurstPlan(index=1, reg40=reg40_b, baud=BAUD,
                  frequency_hz=frequency_hz, max_tx_ms=max_tx_ms),
    ]


def score_one_burst(sync_corr: float, marker_errors: int) -> dict:
    """Score a single burst from its public sync correlation only."""
    qualified = bool(sync_corr >= MIN_SYNC_CORR and marker_errors == 0)
    return {"sync_corr": float(sync_corr), "marker_errors": int(marker_errors),
            "qualified": qualified}


def score_bursts(bursts: list[dict]) -> dict:
    """Independently score exactly two bursts; no cross-burst state, no retry.

    Each entry needs ``sync_corr`` and ``marker_errors`` (SDR-observed public
    sync only; payload bits are never consulted). Returns per-burst verdicts
    plus the conjunction. Raises on wrong arity so a missing/extra burst
    cannot silently pass.
    """
    if len(bursts) != BURST_COUNT:
        raise ValueError(f"refuse: scorer needs exactly {BURST_COUNT} bursts, got {len(bursts)}")
    per = [score_one_burst(b["sync_corr"], b["marker_errors"]) for b in bursts]
    return {"bursts": per,
            "qualified": all(x["qualified"] for x in per),
            "no_retry": True}


def score_from_sdr_observation(*, capture_present: bool,
                               firmware_confirmed: bool,
                               sync_corrs: list[float] | None = None,
                               marker_errors: list[int] | None = None) -> dict:
    """Score the physical run only from captured SDR evidence.

    Never synthesizes a passing score: any missing capture, missing firmware
    confirmation, or missing per-burst sync observations yields
    qualified=False with an explicit incomplete-evidence reason. The offline
    synthetic scorer (score_bursts over fixtures) is never consulted here.
    """
    if not capture_present or not firmware_confirmed or sync_corrs is None:
        return {"bursts": [
                    {"sync_corr": 0.0, "marker_errors": -1, "qualified": False,
                     "provenance": "sdr-observed-incomplete"},
                    {"sync_corr": 0.0, "marker_errors": -1, "qualified": False,
                     "provenance": "sdr-observed-incomplete"}],
                "qualified": False, "no_retry": True,
                "evidence": "incomplete: no PASS claimed without SDR capture "
                            "and firmware confirmation"}
    if marker_errors is None:
        marker_errors = [0, 0]
    if len(sync_corrs) != BURST_COUNT or len(marker_errors) != BURST_COUNT:
        raise ValueError("refuse: SDR observation needs exactly two bursts")
    per = []
    for corr, errs in zip(sync_corrs, marker_errors):
        entry = score_one_burst(corr, errs)
        entry["provenance"] = "sdr-observed"
        per.append(entry)
    return {"bursts": per, "qualified": all(x["qualified"] for x in per),
            "no_retry": True, "evidence": "sdr-captured"}


def verify_restoration(before: dict, after: dict) -> bool:
    """Explicit postflight verification: restored state must equal the snapshot."""
    return bool(before == after)


def preflight_check() -> dict:
    """Offline source/ABI/compiled-code check; never contacts radio hardware.

    Verifies the frozen probe + armed wrapper text (bounds, inert default,
    no forbidden APIs, REG40-before-fill ordering) and attempts the exact
    bounded module build. A missing toolchain/API is reported honestly as
    ``compiled_ok: False`` (a hardware enrollment blocker), never as success.
    Raises RuntimeError("stop: source/API unsupported") only for unreadable
    or out-of-contract source.
    """
    try:
        probe_text = PROBE.read_text()
        armed_text = ARMED.read_text()
    except OSError as exc:
        raise RuntimeError(f"stop: source/API unsupported: {exc}") from exc
    required_probe = (
        "#define TX24B_BENCH_ENABLE 0",
        "#define TX24B_MAX_TX_MS 1900u",
        "#define TX24B_HZ 433500000u",
        "#define TX24B_FRAME_COUNT 2u",
        "#define TX24B_WORDS 33u",
        "tx_on(TX24B_MAX_TX_MS)",
        "REG40 DURING a frame",
    )
    for token in required_probe:
        if token not in probe_text:
            raise RuntimeError(f"stop: source/API unsupported: probe missing {token!r}")
    for forbidden in ("cal_write(", "fl_prog(", "fd_read(TX24B_R_FIFO)"):
        if forbidden in probe_text:
            raise RuntimeError(f"stop: source/API unsupported: forbidden {forbidden!r}")
    required_armed = (
        "#define TX24B_BENCH_ENABLE 1",
        "#define TX24B_RF_ENABLE 1",
        "#define TX24B_FIXTURE_ACK 1",
        "#define TX24B_WATCHDOG_ACK 1",
        "#define TX24B_HZ 433500000u",
        '#include "tx24b_fsk_reg40_probe.c"',
    )
    for token in required_armed:
        if token not in armed_text.splitlines():
            raise RuntimeError(f"stop: source/API unsupported: armed wrapper missing {token!r}")
    send_one = probe_text.split("static int send_one")[1].split("#endif")[0]
    pre_fill, fifo = send_one.split("for(i=0;i<TX24B_WORDS;i++)")
    if "R_DEVIATION" not in pre_fill:
        raise RuntimeError("stop: source/API unsupported: REG40 not set before FIFO fill")
    if "DEVIATION" in fifo:
        raise RuntimeError("stop: source/API unsupported: REG40 written after fill starts")
    if "putw" in fifo.split("for(;;)")[1]:
        raise RuntimeError("stop: source/API unsupported: register write inside poll loop")
    # Per-burst PA gating: REG40 + FIFO fill with PA off; PA keyed only after
    # the fill, dekeyed before the next burst. No REG40 after PA activation.
    if "tx_pa(1)" not in send_one:
        raise RuntimeError("stop: source/API unsupported: per-burst PA gating missing")
    if not (send_one.index("R_DEVIATION") < send_one.index("TX24B_WORDS;i++")
            < send_one.index("tx_pa(1)") < send_one.index("0x08f8u")):
        raise RuntimeError("stop: source/API unsupported: REG40/PA/frame ordering violated")
    if "DEVIATION" in send_one.split("tx_pa(1)")[1]:
        raise RuntimeError("stop: source/API unsupported: REG40 written after PA activation")
    k6_pre_loop = probe_text.split("int k6_main")[1].split("for(frame=0")[0]
    if "tx_pa(1)" in k6_pre_loop:
        raise RuntimeError("stop: source/API unsupported: PA held across bursts")
    report: dict = {
        "study": "TX24B two bounded native 4800-baud FSK bursts, REG40 fixed per burst",
        "frequency_hz": ALLOWED_HZ,
        "max_tx_ms": MAX_TX_MS_LIMIT,
        "probe_sha256": hashlib.sha256(probe_text.encode()).hexdigest(),
        "armed_sha256": hashlib.sha256(armed_text.encode()).hexdigest(),
        "inert_by_default": True,
        "no_radio_contact": True,
    }
    try:
        if str(_repo_root()) not in sys.path:
            sys.path.insert(0, str(_repo_root()))
        from modem import k6mod  # lazy: toolchain only, never radio hardware
        code, entry = k6mod.build(str(ARMED))
        # Never guess 0: K6_MODULE_NAME shifts k6_main (often to 16).
        # Accept the real linker-reported entry iff it lies inside code.
        report["compiled_ok"] = bool(
            0 < len(code) < 4096 and 0 <= entry < len(code)
            and entry % 2 == 0
            and k6mod.source_level(str(ARMED)) == 3)
        report["module_entry"] = int(entry)
        report["module_code_sha256"] = hashlib.sha256(bytes(code)).hexdigest()
        report["module_code_bytes"] = len(code)
    except Exception as exc:
        report["compiled_ok"] = False
        report["compiled_blocker"] = f"{type(exc).__name__}: {exc}"
    return report


def fingerprint_envelope(img: bytes, slot: int) -> dict:
    """Validate one packed KUL2 module envelope (correct sizes up to 16,384 B).

    Uses live cable_only signing context (key=None for cable-only); the CRC
    tag check itself is transport-independent via k6mod.image_tag.
    """
    import struct

    if len(img) < 25 or img[:4] != b"K6M\x01":
        raise ValueError("invalid ordinary module envelope")
    size, entry, serial, level, flags, tlm, eslot = struct.unpack_from("<HHIBBBB", img, 4)
    if size + 24 != len(img) or not serial or flags != 1 or eslot != slot or tlm or entry >= size:
        raise ValueError("unexpected module header")
    if size > MAX_SLOT_BYTES:
        raise ValueError(f"refuse: packed slot size {size} exceeds {MAX_SLOT_BYTES}")
    if str(_repo_root()) not in sys.path:
        sys.path.insert(0, str(_repo_root()))
    from modem import k6mod  # lazy: tag math only, no radio

    body = img[:-8]
    return dict(size=size, entry=entry, serial=serial, level=level, slot=eslot,
                flags=flags, code_sha256=hashlib.sha256(img[16:-8]).hexdigest(),
                envelope_sha256=hashlib.sha256(img).hexdigest(),
                correct_crc=k6mod.image_tag(None, body) == img[-8:])


def _sdr_burst_sync_estimates(raw, quiet: dict) -> tuple[list[float], list[int]]:
    """Fail-closed sync observation: no validated native-4800 FSK demod here.

    The named blind-recovery helpers (find_frames/select_guarded,
    encode_control, fsk_guard33 path) are absent from this offline snapshot,
    so no PSD peak or modulated-looking capture is ever mapped to sync.

    summarize_raw_iq reports an uncalibrated PSD peak only (its own
    contract: uncalibrated baseline, never an RF emissions test, never a
    TX authorization). A PSD peak is not sync correlation: broadband noise
    or a continuous carrier can show a strong peak with zero public sync.
    This offline candidate ships no blind 4800-baud FSK frame demodulator,
    so no spectrum peak is ever mapped to a passing sync_corr. Always
    returns explicit incomplete evidence so the physical path never claims
    RF PASS; the supervisor independently reviews the saved raw IQ.
    """
    _ = (raw, quiet)  # captured IQ is archived for review, never auto-scored
    return [0.0, 0.0], [1, 1]


def _output_paths(prefix: Path) -> dict:
    return {"raw": prefix.with_suffix(".npy"),
            "receipt": prefix.with_suffix(".json"),
            "slot_backup": prefix.with_name(prefix.name + "-slot30-before.k6m")}


def _baseline_vfos(state: dict) -> bool:
    """Require the intact two-VFO operator configuration, not just one frequency."""
    vfos = state.get("vfos", [])
    return bool(state.get("watching") == 0 and len(vfos) == 2
                and [x.get("hz") for x in vfos] == [ALLOWED_HZ, 144390000]
                and all(x.get("mode") == "FM" and x.get("wide") is True
                        and x.get("memory") is False for x in vfos)
                and not state.get("transmitting") and not state.get("sleeping")
                and state.get("standby_idle"))


def run_physical(prefix: Path, frequency_hz: int, max_tx_ms: int,
                 reg40_a: int, reg40_b: int, port_path: str = PORT) -> dict:
    """Supervisor-owned one-shot hardware experiment; fail-closed, no retries.

    Real bounded physical transmitter + SDR scoring path (no synthetic
    fixtures): installs the freshly built armed module into slot 30 once,
    keys exactly one firmware-watchdog-bounded run, captures independent
    SDR IQ, scores only from that capture, then exactly restores the packed
    slot and VFOs. Any failure de-keys and fails; nothing is re-transmitted.
    """
    import os
    import time
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    validate_config(frequency_hz, max_tx_ms, reg40_a, reg40_b)
    if port_path != PORT:
        raise ValueError("TX24B is qualified only on canonical Flux ttyUSB0")
    if str(_repo_root()) not in sys.path:
        sys.path.insert(0, str(_repo_root()))
    from k6_live import LiveLink, open_port
    from k6_port_lock import serial_lock
    from k6_install import LIB_BASE
    from k6_user_store_migrate import locations
    from k6_fsk_rf_record import RtlCapture, summarize_raw_iq, save_capture
    from modem import k6mod

    paths = _output_paths(prefix)
    if any(p.exists() for p in paths.values()):
        raise FileExistsError("TX24B no overwrites: IQ, receipt or slot backup already exists")
    pre = preflight_check()
    if not pre.get("compiled_ok"):
        raise RuntimeError("blocked: source/API unsupported (compiled check failed); "
                           f"{pre.get('compiled_blocker')}")
    prefix.parent.mkdir(parents=True, exist_ok=True)
    plan = build_plan(frequency_hz, max_tx_ms, reg40_a, reg40_b)
    code, entry = k6mod.build(str(ARMED))
    # Never guess 0: use the real linker-reported entry (K6_MODULE_NAME
    # may offset k6_main); it must lie inside the built code image.
    if (not 0 < len(code) < 4096 or not 0 <= entry < len(code)
            or entry % 2 or k6mod.source_level(str(ARMED)) != 3):
        raise RuntimeError("blocked: armed module build differs from frozen probe")
    report: dict = dict(
        study="TX24B two bounded native 4800-baud FSK bursts, REG40 fixed per burst",
        queue_issue="https://github.com/tcarwash/flux_radio/issues/26",
        operator_lease_confirmed=True, dummy_load_confirmed=True,
        queue_lease_acknowledged=True,
        probe_source_sha256=pre["probe_sha256"],
        armed_source_sha256=pre["armed_sha256"],
        module_code_sha256=hashlib.sha256(bytes(code)).hexdigest(),
        module_entry=int(entry),
        sdr_auto_qualification="unavailable: no validated native-4800 FSK demod; supervisor reviews saved IQ",
        firmware_build_expected=EXPECTED_FIRMWARE_BUILD,
        module_slot=SLOT, target_hz=ALLOWED_HZ,
        expected_module_result=EXPECTED_MODULE_RESULT,
        module_tx_watchdog_ms=max_tx_ms, burst_plan=[asdict(b) for b in plan],
        max_transmissions=1, tx_module_requests=0, no_retry=True,
        provisional_rf_qualification=False,
        original_module_restored=False, original_vfos_restored=False,
        sdr_observation_uncalibrated=True, register_deviation_not_rf_power=True)
    raw = None
    error = None
    # CANONICAL PROCESS LOCK spans every radio, SDR, SPI and restoration action.
    with serial_lock(port_path), open_port(SimpleNamespace(port=port_path)) as port:
        link = LiveLink(port)
        caps = link.module_capabilities()  # key=None: live cable_only signing
        initial = link.status()
        report["firmware_capabilities"] = caps
        report["initial_radio_status"] = initial
        if (caps.get("build_id") != EXPECTED_FIRMWARE_BUILD
                or not caps.get("cable_only") or not caps.get("fsk_rx")
                or caps.get("module_api_max", 0) < EXPECTED_API_MIN
                or not _baseline_vfos(initial)):
            raise RuntimeError("unknown operator VFOs, firmware, or active TX: refuse")
        directory = locations(link.read(LIB_BASE, 8192) + bytes(512 * 1024 - 8192))
        slot_hashes: dict = {}
        for slot_id, (_off, length) in sorted(directory.items()):
            if length > MAX_SLOT_BYTES + 24:
                raise RuntimeError(f"refuse: packed slot {slot_id} size {length} exceeds bound")
            envelope = link.library_read(slot_id, length)
            slot_hashes[str(slot_id)] = hashlib.sha256(bytes(envelope)).hexdigest()
        report["original_packed_slot_sha256"] = slot_hashes
        report["original_vfo_sha256"] = hashlib.sha256(
            json.dumps(initial.get("vfos"), sort_keys=True).encode()).hexdigest()
        extent = directory.get(SLOT)
        original = link.library_read(SLOT, extent[1]) if extent else None
        original_meta = fingerprint_envelope(bytes(original), SLOT) if original else None
        if original_meta is not None and not original_meta["correct_crc"]:
            raise RuntimeError("slot 30 tag mismatch: refuse to overwrite signed state")
        report["original_slot_fingerprint"] = original_meta
        watermark = max(link.serial_watermark(),
                        original_meta["serial"] if original_meta else 0)
        if watermark >= 0xfffffffd:
            raise RuntimeError("signed-module serial range nearly exhausted")
        replacement = k6mod.image(code, entry, watermark + 1, None, level=3, lib=SLOT)
        if original is not None:
            rollback = k6mod.image(bytes(original[16:-8]), original_meta["entry"],
                                   watermark + 2, None,
                                   level=original_meta["level"], lib=SLOT)
            if not (fingerprint_envelope(bytes(replacement), SLOT)["correct_crc"]
                    and fingerprint_envelope(bytes(rollback), SLOT)["correct_crc"]):
                raise RuntimeError("new or rollback image has bad authenticated tag")
        else:
            rollback = None
            if not fingerprint_envelope(bytes(replacement), SLOT)["correct_crc"]:
                raise RuntimeError("new image has bad authenticated tag")
        report["new_module_serial"] = watermark + 1
        if original is not None:
            with paths["slot_backup"].open("xb") as f:
                f.write(bytes(original))
                f.flush()
                os.fsync(f.fileno())
        try:
            verification = link.mutate_library(replacement)
            report["temporary_module_verification"] = verification
            if not verification.get("verified"):
                raise RuntimeError("temporary module installation not verified")
            tuned = link.tune(ALLOWED_HZ)
            report["tuned_radio_status"] = tuned
            if (tuned["transmitting"] or tuned.get("watching") != 0
                    or tuned["vfos"][0]["hz"] != ALLOWED_HZ
                    or tuned["vfos"][1]["hz"] != 144390000
                    or tuned["rssi_dbm"] > -85):
                raise RuntimeError("radio tuning or channel occupancy invalid")
            with RtlCapture(center_hz=CAPTURE_CENTER_HZ,
                            fs=CAPTURE_SAMPLE_RATE, gain_tenth_db=0) as sdr:
                quiet = summarize_raw_iq(sdr.read(0.45))
                report["sdr_preflight"] = quiet
                if quiet["potential_occupied_or_overloaded"]:
                    raise RuntimeError("SDR gain overloaded or channel occupied")
                with ThreadPoolExecutor(max_workers=1) as pool:
                    capture = pool.submit(sdr.read, 5.0)
                    time.sleep(0.65)
                    report["tx_module_requests"] = 1
                    try:
                        result = link.run_module(SLOT, timeout=12.0,
                                                 allow_higher_api=True,
                                                 on_report=lambda s: print(
                                                     "TX24B RF:", s, flush=True))
                        report["module_completion"] = result
                    except Exception as exc:
                        report["module_error"] = f"{type(exc).__name__}: {exc}"
                    raw = capture.result(timeout=20)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            report["operation_error"] = error
        finally:
            try:
                state = link.status()
                report["status_before_restore"] = state
                if state["transmitting"]:
                    raise RuntimeError("TX not dekeyed: STOP, do not touch library")
                link.__dict__.pop("_library_directory", None)
                live_directory = link.library_directory()
                if original is not None:
                    extent_now = live_directory.get(SLOT)
                    if extent_now is None:
                        raise RuntimeError("slot30 no longer exists, no blind overwrite")
                    current = link.library_read(SLOT, extent_now[1])
                    if bytes(current[16:-8]) == bytes(original[16:-8]):
                        report["original_module_restored"] = True
                    elif bytes(current[16:-8]) == bytes(code) and rollback is not None:
                        verified = link.mutate_library(rollback)
                        report["restoration_verification"] = verified
                        if not verified.get("verified"):
                            raise RuntimeError("rollback library write not verified")
                        now = link.library_read(SLOT, len(rollback))
                        if (bytes(now[16:-8]) != bytes(original[16:-8])
                                or not fingerprint_envelope(
                                    bytes(now), SLOT)["correct_crc"]):
                            raise RuntimeError("rollback code or authenticated tag mismatch")
                        report["original_module_restored"] = True
                    else:
                        raise RuntimeError("slot30 modified by unknown owner; no overwrite")
                else:
                    # Baseline slot30 was empty: the temporary install must
                    # be actually erased, not merely marked restored.
                    erase = k6mod.image(b"K6ERASE", 0, watermark + 2, None,
                                        level=3, lib=SLOT, remove=True)
                    report["erase_module_serial"] = watermark + 2
                    link.__dict__.pop("_library_directory", None)
                    if SLOT in link.library_directory():
                        verified = link.mutate_library(erase)
                        report["slot30_erase_verification"] = verified
                        if not verified.get("verified"):
                            raise RuntimeError("temporary slot30 erase not verified")
                    link.__dict__.pop("_library_directory", None)
                    if SLOT in link.library_directory():
                        raise RuntimeError("temporary slot30 image not removed")
                    report["original_module_restored"] = True
                restored = link.tune(ALLOWED_HZ)
                report["final_radio_status"] = restored
                report["original_vfos_restored"] = _baseline_vfos(restored)
            except Exception as exc:
                report["restoration_error"] = f"{type(exc).__name__}: {exc}"
    report["transmission_confirmed_by_firmware"] = bool(
        report.get("module_completion", {}).get("returned")
        and report.get("module_completion", {}).get("result") == EXPECTED_MODULE_RESULT)
    if raw is not None:
        # Uncalibrated baseline only: summarize_raw_iq never qualifies RF.
        stats = summarize_raw_iq(raw)
        # No validated native-4800 FSK demod: always incomplete evidence.
        # The saved raw IQ is the deliverable for independent supervisor review.
        corrs, errors = _sdr_burst_sync_estimates(raw, report.get("sdr_preflight", {}))
        report["scoring"] = score_from_sdr_observation(
            capture_present=True,
            firmware_confirmed=report["transmission_confirmed_by_firmware"],
            sync_corrs=corrs, marker_errors=errors)
        stats["hardware_lab_transaction"] = report
        save_capture(raw, prefix, summary=stats)
    else:
        report["scoring"] = score_from_sdr_observation(
            capture_present=False,
            firmware_confirmed=report.get("transmission_confirmed_by_firmware", False))
        with paths["receipt"].open("x") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
    if not report["original_module_restored"] or not report["original_vfos_restored"]:
        raise RuntimeError("CRITICAL incomplete restoration; inspect original and receipt")
    if error:
        raise RuntimeError(error)
    if not report["transmission_confirmed_by_firmware"]:
        raise RuntimeError("no 2x33-word native FSK confirmation, no retry")
    if not report["scoring"]["qualified"]:
        raise RuntimeError("SDR sync evidence incomplete: no PASS claimed, no retry")
    return report


def verify_only(prefix: Path, port_path: str = PORT) -> dict:
    """Read-only exact packed module/VFO hashes and TX-off; no mutation or RF."""
    if str(_repo_root()) not in sys.path:
        sys.path.insert(0, str(_repo_root()))
    from types import SimpleNamespace

    from k6_live import LiveLink, open_port
    from k6_port_lock import serial_lock
    from k6_install import LIB_BASE
    from k6_user_store_migrate import locations

    if port_path != PORT:
        raise ValueError("TX24B is qualified only on canonical Flux ttyUSB0")
    receipt_path = prefix.with_suffix(".verify.json")
    if receipt_path.exists():
        raise FileExistsError("verify receipt already exists; no overwrite")
    prefix.parent.mkdir(parents=True, exist_ok=True)
    with serial_lock(port_path), open_port(SimpleNamespace(port=port_path)) as port:
        link = LiveLink(port)
        caps = link.module_capabilities()  # key=None: cable_only, read-only
        state = link.status()
        directory = locations(link.read(LIB_BASE, 8192) + bytes(512 * 1024 - 8192))
        slot_hashes: dict = {}
        for slot_id, (_off, length) in sorted(directory.items()):
            if length > MAX_SLOT_BYTES + 24:
                raise ValueError(f"refuse: packed slot {slot_id} size {length} exceeds bound")
            envelope = link.library_read(slot_id, length)
            slot_hashes[str(slot_id)] = hashlib.sha256(bytes(envelope)).hexdigest()
        report = {
            "study": "TX24B verify-only: packed module/VFO hashes and TX-off",
            "firmware_capabilities": caps,
            "transmitting": bool(state.get("transmitting")),
            "tx_off": not bool(state.get("transmitting")),
            "packed_slot_sha256": slot_hashes,
            "vfo_sha256": hashlib.sha256(
                json.dumps(state.get("vfos"), sort_keys=True).encode()).hexdigest(),
            "no_mutation": True, "no_rf": True,
        }
        if state.get("transmitting"):
            raise RuntimeError("TX keyed during verify-only: STOP")
        with receipt_path.open("x") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
        return report


def run_offline(plan: list[BurstPlan], synthetic: list[dict] | None = None) -> dict:
    """Offline dry-run: no hardware; single scoring pass; exact-restore check."""
    if len(plan) != BURST_COUNT:
        raise ValueError("refuse: plan must hold exactly two bursts")
    for b in plan:
        validate_config(b.frequency_hz, b.max_tx_ms, b.reg40, b.reg40)
    snapshot = {"reg40": [b.reg40 for b in plan], "hz": plan[0].frequency_hz}
    if synthetic is None:
        synthetic = [{"sync_corr": 0.99, "marker_errors": 0} for _ in plan]
    scoring = score_bursts(synthetic)  # single pass; never re-scored on fail
    restored = dict(snapshot)  # simulated exact restore of the snapshot
    receipt = {
        "study": "TX24B two bounded native 4800-baud FSK bursts, REG40 fixed per burst",
        "frequency_hz": ALLOWED_HZ,
        "max_tx_ms": plan[0].max_tx_ms,
        "bursts": [asdict(b) for b in plan],
        "scoring": scoring,
        "original_state_restored": verify_restoration(snapshot, restored),
        "transmissions": 0,
        "offline": True,
    }
    if not receipt["original_state_restored"]:
        raise RuntimeError("postflight restore verification failed")
    return receipt


def run_transaction(args: argparse.Namespace) -> dict:
    """Hardware entry point: fail-closed unless the supervisor's gates are ACKed.

    Stage dispatch (independent supervisor calls each stage exactly):
    --preflight-only runs the offline source/ABI/compiled check (no radio);
    --run executes the single bounded physical experiment (needs --prefix and
    all three gates); --verify-only reads back hashes/TX-off (needs
    --prefix). Without a stage flag, the legacy offline/blocked behavior
    applies so existing offline flows keep working.
    """
    preflight = bool(getattr(args, "preflight_only", False))
    run = bool(getattr(args, "run", False))
    verify = bool(getattr(args, "verify_only", False))
    if sum((preflight, run, verify)) > 1:
        raise ValueError("refuse: --preflight-only, --run, and --verify-only are exclusive")
    validate_config(args.frequency_hz, args.max_tx_ms, args.reg40_a, args.reg40_b)
    if preflight:
        return preflight_check()
    if verify:
        if getattr(args, "prefix", None) is None:
            raise ValueError("refuse: --verify-only needs --prefix ABS_PATH")
        return verify_only(args.prefix, getattr(args, "port", PORT))
    if run:
        missing = [flag for flag, ok in (
            ("--dummy-load-confirmed", args.dummy_load_confirmed),
            ("--operator-lease-confirmed", args.operator_lease_confirmed),
            ("--queue-lease-acknowledged",
             getattr(args, "queue_lease_acknowledged", False))) if not ok]
        if getattr(args, "prefix", None) is None:
            raise ValueError("refuse: --run needs --prefix ABS_PATH")
        if missing:
            raise ValueError(f"refuse: physical RF needs {' AND '.join(missing)}")
        return run_physical(args.prefix, args.frequency_hz, args.max_tx_ms,
                            args.reg40_a, args.reg40_b, getattr(args, "port", PORT))
    plan = build_plan(args.frequency_hz, args.max_tx_ms, args.reg40_a, args.reg40_b)
    if args.offline or not (args.dummy_load_confirmed and args.operator_lease_confirmed):
        if not args.offline:
            raise ValueError("refuse: physical RF needs --dummy-load-confirmed AND "
                             "--operator-lease-confirmed plus a supervisor manifest; "
                             "re-run with --offline")
        return run_offline(plan)
    # Both legacy gates ACKed but no fresh supervisor manifest exists here.
    raise RuntimeError("blocked: no supervisor-owned bounded one-shot physical manifest; "
                       "use --run --prefix with all three gates; "
                       "no transmission attempted, no retry")


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    receipt = run_transaction(args)
    text = json.dumps(receipt, indent=2, default=str) + "\n"
    if getattr(args, "receipt", None) is not None:
        args.receipt.write_text(text)
    print(text, end="")


if __name__ == "__main__":
    main()
