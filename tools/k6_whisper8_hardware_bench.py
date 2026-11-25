#!/usr/bin/env python3
"""Finite dummy-loaded 433.500 MHz Whisper8 hardware harness (BOUNDED_TX).

Fail-closed, inert by default, supervisor-owned one-shot experiment.

Modes (exactly one required):
  --preflight-only            offline source/ABI/compiled checks, no radio contact.
  --run --prefix ABS ...      one actual supervised experiment on /dev/ttyUSB0.
  --verify-only --prefix ABS  read-only packed module/VFO hashes + TX-off, no mutation.

--run requires all three leases plus fixed bench frequency and cap:
  --dummy-load-confirmed --operator-lease-confirmed --queue-lease-acknowledged
  --frequency-hz 433500000 --max-tx-ms 1900 (1..1900; firmware lease is 1800).

Fixed vector: 8 tones 1125..1343.75 Hz, 31.25 sym/s, 32 symbols in 1024 ms,
holdout ids 1,4,6,2,7,0,3,5, public sync of 24 tones, firmware cutoff 1900 ms.
RF scoring uses only independent captured SDR evidence via tools/k6_whisper8_iq;
synthetic fixture scores are never a real RF PASS.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

FREQ_HZ = 433500000
MAX_TX_MS_CAP = 1900
LEASE_MS = 1800
PORT = "/dev/ttyUSB0"
BUILD_ID = "339e08a2b77c7679"
API_NEED = 29
TEMP_SLOT = 30
FIXTURE_IDS = (0, 7, 0, 7, 0, 7, 0, 7, 0, 7, 0, 7, 7, 2, 5, 0,
               3, 6, 1, 4, 7, 0, 6, 2, 1, 4, 6, 2, 7, 0, 3, 5)
HOLDOUT_IDS = (1, 4, 6, 2, 7, 0, 3, 5)
TONES_HZ = tuple(1125.0 + i * 31.25 for i in range(8))

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / "c" / "k6" / "mod" / "whisper8_probe.c"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preflight-only", action="store_true")
    p.add_argument("--run", action="store_true")
    p.add_argument("--verify-only", action="store_true")
    p.add_argument("--prefix", default=None,
                   help="absolute result directory (required for --run/--verify-only)")
    p.add_argument("--dummy-load-confirmed", action="store_true")
    p.add_argument("--operator-lease-confirmed", action="store_true")
    p.add_argument("--queue-lease-acknowledged", action="store_true")
    p.add_argument("--frequency-hz", type=int, default=FREQ_HZ)
    p.add_argument("--max-tx-ms", type=int, default=LEASE_MS)
    return p


def _refuse(msg: str) -> int:
    print(f"REFUSED: {msg}", file=sys.stderr)
    return 2


def _check_fixed(args) -> int | None:
    if args.frequency_hz != FREQ_HZ:
        return _refuse(f"frequency {args.frequency_hz} != {FREQ_HZ}")
    if not 0 < args.max_tx_ms <= MAX_TX_MS_CAP:
        return _refuse(f"--max-tx-ms must be 1..{MAX_TX_MS_CAP}")
    return None


def preflight(args=None) -> int:
    """Offline checks only: source constants, ABI/gating, fixture match. No radio."""
    if args is not None:
        blocked = _check_fixed(args)
        if blocked is not None:
            return blocked
    problems: list[str] = []
    try:
        text = SRC.read_text()
    except OSError as exc:
        return _refuse(f"cannot read {SRC}: {exc}")
    for needle in ("W8_EXPECTED_HZ 433500000u", "W8_FIRMWARE_CUTOFF_MS 1900u",
                   "W8_LEASE_MS 1800u", "W8_FIXTURE_COUNT 32",
                   '#define W8_BENCH_ENABLE 0', '#define W8_RF_ENABLE 0',
                   "RF output requires explicit bench",
                   "api->tx_off()", "api->tx_pa(0)"):
        if needle not in text:
            problems.append(f"missing {needle!r}")
    if "fsk_configured" in text:
        problems.append("must not use fsk_configured as pretend-4800 path")
    if "settings_read" in text:
        problems.append("harness owns KUL2/VFO restore; probe must not call settings_read")
    if "K6_MODULE_LEVEL 3" not in text:
        problems.append("probe must declare K6_MODULE_LEVEL 3")
    if len(FIXTURE_IDS) != 32 or tuple(FIXTURE_IDS[-8:]) != HOLDOUT_IDS:
        problems.append("bench FIXTURE/HOLDOUT mismatch")
    if TONES_HZ[0] != 1125.0 or TONES_HZ[-1] != 1343.75:
        problems.append("tone grid mismatch")
    # Fixture header cross-check against the generator (read-only, offline).
    try:
        sys.path.insert(0, str(HERE))
        import k6_whisper8 as w  # noqa: E402
        if tuple(w.FIXTURE) != FIXTURE_IDS:
            problems.append("FIXTURE != tools/k6_whisper8.FIXTURE")
        if tuple(w.FIXTURE_HOLDOUT) != HOLDOUT_IDS:
            problems.append("HOLDOUT != tools/k6_whisper8.FIXTURE_HOLDOUT")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"cannot cross-check generator: {exc}")
    finally:
        try:
            sys.path.remove(str(HERE))
        except ValueError:
            pass
    if problems:
        for item in problems:
            print(f"PREFLIGHT FAIL: {item}", file=sys.stderr)
        return 2
    print("PREFLIGHT OK: offline source/ABI/fixture checks passed; "
          "Unicorn gate is tests/test_k6_whisper8_unicorn.py (must be green "
          "before any --run). No radio touched.")
    return 0


def _require_prefix(args) -> Path | None:
    if not args.prefix:
        print("REFUSED: --run/--verify-only need absolute --prefix ABS_PATH",
              file=sys.stderr)
        return None
    prefix = Path(args.prefix)
    if not prefix.is_absolute():
        print(f"REFUSED: --prefix must be absolute: {args.prefix}",
              file=sys.stderr)
        return None
    return prefix


def _armed_code_entry():
    """Compile the armed probe via a wrapper (k6mod.build takes no defines).

    Returns (code, entry); the caller passes the real entry to the radio and
    never guesses 0 (K6_MODULE_NAME may offset k6_main to 16).
    """
    import tempfile
    import os as _os
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from modem import k6mod as _k6mod
    defs = {"W8_BENCH_ENABLE": 1, "W8_RF_ENABLE": 1,
            "W8_DUMMY_LOAD_ACK": 1, "W8_WATCHDOG_ACK": 1}
    with tempfile.TemporaryDirectory() as d:
        w = _os.path.join(d, "w.c")
        with open(w, "w") as f:
            for k in sorted(defs):
                f.write(f"#define {k} {defs[k]}\n")
            f.write(f'#include "{SRC}"\n')
        return _k6mod.build(w)


def _capture_iq_seconds(seconds, sample_rate=1024000):
    """Capture raw complex IQ via Python rtlsdr (no external binary).

    Raises InstallError/Refused with a precise blocker when no SDR is
    available. Never returns synthetic or fixture data.
    """
    try:
        from rtlsdr import RtlSdr  # type: ignore
    except Exception as exc:
        raise ValueError(f"SDR unavailable: Python rtlsdr not importable ({exc}); "
                         "attach an RTL-SDR and install its Python driver "
                         "before any --run can claim RF PASS") from exc
    import numpy as _np
    sdr = RtlSdr()
    try:
        sdr.sample_rate = sample_rate
        # Carrier-offset convention (matches tools/k6_whisper8_iq default
        # rf_offset_hz=-250000 and the synthetic fixture_iq carrier at
        # -250 kHz): the SDR is centered 250 kHz ABOVE the bench carrier so
        # offset = FREQ_HZ - center = -250000. A center BELOW the carrier
        # would need +250000 here; mismatched signs push the carrier to
        # +500 kHz where the 32 kHz low-pass removes it and blind scoring
        # can never PASS on real hardware.
        sdr.center_freq = FREQ_HZ + 250000
        sdr.gain = "auto"
        n = int(seconds * sample_rate)
        out = sdr.read_samples(n)
        iq = _np.asarray(out, dtype=_np.complex64)
        if iq.ndim != 1 or iq.size == 0:
            raise ValueError("zero-dimension SDR evidence rejected as RF PASS")
        return iq
    finally:
        try:
            sdr.close()
        except Exception:
            pass


def do_run(args) -> int:
    """One actual supervised hardware experiment on /dev/ttyUSB0.

    Fail-closed: any missing lease, radio, key, slot, SDR evidence, or
    restore mismatch refuses with code 2 and never writes a PASS. No
    resends/retries; the firmware cutoff (1900 ms) bounds TX even on USB
    loss and the module dekeys PA before RX.
    """
    blocked = _check_fixed(args)
    if blocked is not None:
        return blocked
    prefix = _require_prefix(args)
    if prefix is None:
        return 2
    if not (args.dummy_load_confirmed and args.operator_lease_confirmed
            and args.queue_lease_acknowledged):
        return _refuse("need --dummy-load-confirmed --operator-lease-confirmed "
                       "--queue-lease-acknowledged")
    # Real hardware path: open the dedicated test radio on PORT and execute
    # exactly one bounded run. In a device-isolated sandbox the open fails
    # and this refuses with the precise blocker below; nothing is touched
    # and no RF is claimed.
    try:
        prefix.mkdir(parents=True, exist_ok=True)
    except Exception as exc:  # noqa: BLE001
        return _refuse(f"cannot use --prefix {prefix}: {exc}")
    try:
        from types import SimpleNamespace as _NS
        from k6_install import (Serials, live_ready, open_port,  # noqa: E402
                                InstallError as _InstallError)
        from k6_live import LiveLink  # noqa: E402
        from k6_port_lock import serial_lock  # noqa: E402
        from modem import k6mod as _k6mod  # noqa: E402
    except Exception as exc:  # noqa: BLE001
        return _refuse(f"hardware path unavailable (imports): {exc}; "
                       f"supervisor must run on the dummy-loaded bench "
                       f"({PORT}, build {BUILD_ID} API{API_NEED})")
    try:
        code, entry = _armed_code_entry()
        if not isinstance(entry, int) or entry < 0 or entry & 1:
            return _refuse(f"armed build entry invalid: {entry!r}")
        level = _k6mod.source_level(str(SRC))
    except Exception as exc:  # noqa: BLE001
        return _refuse(f"armed probe build failed: {exc}")
    # Fail fast before touching the radio: without the Python rtlsdr driver
    # no independent IQ can exist, so no bounded TX could ever score RF PASS.
    # (The concurrent capture below still re-checks; a mid-run SDR failure
    # refuses the same way after postflight restore.)
    try:
        import rtlsdr  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return _refuse(f"SDR unavailable: Python rtlsdr not importable ({exc}); "
                       "attach an RTL-SDR and install its Python driver "
                       "before any --run can claim RF PASS; "
                       "no RF PASS without independent IQ")
    try:
        with serial_lock(PORT):
            with open_port(_NS(port=PORT)) as port:
                link = LiveLink(port)
                try:
                    state = link.status()
                except Exception as exc:  # noqa: BLE001
                    return _refuse(f"no radio on {PORT}: {exc}; "
                                   "no hardware touched, no RF claimed")
                if not state.get("standby_idle") or state.get("transmitting") \
                        or state.get("sleeping"):
                    return _refuse("radio not awake in idle standby; "
                                   "return it to standby and retry once by hand")
                info = link.info()
                if info.get("protocol") != 5:
                    return _refuse(f"live run requires packed KUL2 protocol 5, "
                                   f"saw {info.get('protocol')}")
                if info.get("build_id") and \
                        info["build_id"].hex() != BUILD_ID.lower():
                    return _refuse(f"unexpected firmware build "
                                   f"{info['build_id'].hex()}; need {BUILD_ID}")
                caps, key, _limit = live_ready(link)
                need_api = max(level, 3, API_NEED)
                if caps.get("module_api_max", 0) < need_api:
                    return _refuse(f"firmware API {caps.get('module_api_max')} "
                                   f"< {need_api} (module level {level}, "
                                   f"bench build {BUILD_ID} API{API_NEED})")
                # Cable-only signing is selected by the LIVE
                # module_capabilities record, never assumed.
                if caps.get("cable_only"):
                    if key is not None:
                        return _refuse("cable-only radio must use key=None")
                elif key is None:
                    return _refuse("keyed firmware refused without a module key; "
                                   "re-run by hand with the radio's key")
                directory = link.library_directory() or {}
                if TEMP_SLOT in directory:
                    return _refuse(f"temporary slot {TEMP_SLOT} not empty; "
                                   "erase it by hand before this one-shot")
                before_vfos = state.get("vfos")
                before_master = state.get("master")
                before_hashes = {}
                for slot, (_addr, _ln) in directory.items():
                    blob = link.library_read(slot, _ln)
                    import hashlib as _hl
                    before_hashes[str(slot)] = _hl.sha256(bytes(blob)).hexdigest()
                # Fixed bench frequency only: the dedicated radio must
                # already sit on 433.500 MHz; this harness never retunes
                # (VFO restore is then exact).
                try:
                    active = before_vfos[before_master] \
                        if isinstance(before_master, int) and \
                        0 <= before_master < len(before_vfos) \
                        else None
                except Exception:
                    active = None
                if not isinstance(active, dict) or \
                        active.get("hz") != FREQ_HZ:
                    return _refuse(f"bench frequency must be {FREQ_HZ} Hz "
                                   f"before --run (saw {active}); tune the "
                                   "dedicated test radio by hand")
                serials = Serials()
                try:
                    serials.advance_after(link.serial_watermark())
                except Exception as exc:  # noqa: BLE001
                    return _refuse(f"no replay watermark: {exc}")
                serial = serials.next()
                if serial > 0xFFFFFFFF:
                    return _refuse("module serial exhausted")
                image = _k6mod.image(bytes(code), int(entry), int(serial),
                                     key, level=level, lib=TEMP_SLOT)
                if len(image) > 16384:
                    return _refuse(f"packed slot image {len(image)} B exceeds "
                                   "16384 B KUL2 slot")
                # Install the one-shot, then run it while the SDR records.
                # Exactly one commit; a lost ACK is never retried.
                try:
                    link.mutate_library(image)
                except Exception as exc:  # noqa: BLE001
                    return _refuse(f"slot {TEMP_SLOT} install refused: {exc}")
                import threading as _th
                iq_box: dict = {}
                def _grab():
                    try:
                        # ~3 s window covers the 1024 ms fixture plus margin.
                        iq_box["iq"] = _capture_iq_seconds(3.0)
                    except Exception as exc:  # noqa: BLE001
                        iq_box["error"] = str(exc)
                cap = _th.Thread(target=_grab, daemon=True)
                cap.start()
                result = None
                try:
                    # Level-3 probe: the firmware refuses the launch
                    # (error 2 "Unsupported command, address or
                    # frequency") unless the higher-API flag is
                    # explicitly set, as in tools/k6_live.py run.
                    result = link.run_module(
                        TEMP_SLOT, timeout=30.0, allow_higher_api=True)
                except Exception as exc:  # noqa: BLE001
                    result = {"error": str(exc)}
                finally:
                    cap.join(timeout=10.0)
                reports = (result.get("reports") if isinstance(result, dict)
                           else None) or []
                ret = result.get("result") if isinstance(result, dict) else None
                if isinstance(result, dict) and result.get("error"):
                    err = result["error"]
                else:
                    err = None
                # Postflight first: TX off, erase temp slot, verify restore.
                try:
                    after = link.status()
                except Exception as exc:  # noqa: BLE001
                    return _refuse(f"postflight status unreadable: {exc}; "
                                   "state unknown, inspect by hand")
                tx_off = bool(after.get("standby_idle")) and \
                    not bool(after.get("transmitting"))
                try:
                    erase = _k6mod.image(b"K6ERASE", 0, serials.next(), key,
                                         level=1, lib=TEMP_SLOT, remove=True)
                    link.mutate_library(erase)
                except Exception as exc:  # noqa: BLE001
                    return _refuse(f"slot {TEMP_SLOT} erase failed: {exc}; "
                                   "inspect by hand, TX state unknown")
                try:
                    link.__dict__.pop("_library_directory", None)
                    after_dir = link.library_directory() or {}
                    hashes_ok = True
                    if TEMP_SLOT in after_dir:
                        hashes_ok = False
                    else:
                        import hashlib as _hl2
                        for slot, (_addr, _ln) in directory.items():
                            blob = link.library_read(slot, _ln)
                            if _hl2.sha256(bytes(blob)).hexdigest() != \
                                    before_hashes[str(slot)]:
                                hashes_ok = False
                                break
                    vfo_ok = (after.get("vfos") == before_vfos and
                              after.get("master") == before_master)
                except Exception as exc:  # noqa: BLE001
                    return _refuse(f"restore verification failed: {exc}")
                if err is not None:
                    return _refuse(f"module run failed: {err}; "
                                   f"TX-off={tx_off} hashes={hashes_ok} VFO={vfo_ok}")
                if not (isinstance(result, dict) and result.get("returned")):
                    return _refuse("module did not execute to completion "
                                   "(no returned completion); "
                                   "no RF PASS claimed")
                if ret != 32:
                    return _refuse(f"module returned {ret!r}, need 32; "
                                   "no RF PASS claimed")
                if not tx_off or not hashes_ok or not vfo_ok:
                    return _refuse(f"postflight incomplete (TX-off={tx_off} "
                                   f"hashes={hashes_ok} VFO={vfo_ok}); "
                                   "no RF PASS claimed")
                if "iq" not in iq_box:
                    return _refuse(f"SDR capture failed "
                                   f"({iq_box.get('error', 'timeout')}); "
                                   "no RF PASS without independent IQ")
                iq = iq_box["iq"]
                if iq.ndim != 1 or iq.size == 0:
                    return _refuse("zero-dimension SDR evidence rejected "
                                   "as RF PASS")
                try:
                    sys.path.insert(0, str(HERE))
                    import k6_whisper8_iq as _iq  # noqa: E402
                    audio = _iq.iq_to_discriminator_audio(
                        iq, sample_rate=1024000, rf_offset_hz=-250000)
                    scored = _iq.score_fixture(audio)
                except Exception as exc:  # noqa: BLE001
                    return _refuse(f"blind SDR scoring failed: {exc}")
                finally:
                    try:
                        sys.path.remove(str(HERE))
                    except ValueError:
                        pass
                if scored.get("verdict") != "PASS":
                    return _refuse(f"blind SDR verdict "
                                   f"{scored.get('verdict')}: {scored}; "
                                   "synthetic scores are never RF PASS")
                import json as _json
                report = {
                    "tx_off": True, "packed_hashes_ok": True, "vfo_ok": True,
                    "module_result": ret, "reports": reports,
                    "sdr": {"verdict": "PASS", "iq_samples": int(iq.size),
                            "iq_ndim": int(iq.ndim),
                            "holdout": scored.get("expected_holdout"),
                            "first_public_sync_candidate": scored.get(
                                "first_public_sync_candidate")},
                    "freq_hz": FREQ_HZ, "max_tx_ms": int(args.max_tx_ms),
                    "build": BUILD_ID, "slot": TEMP_SLOT,
                }
                try:
                    (prefix / "whisper8_run.json").write_text(
                        _json.dumps(report, indent=2))
                    import numpy as _np2
                    _np2.save(prefix / "whisper8_iq.npy", iq)
                except Exception as exc:  # noqa: BLE001
                    return _refuse(f"cannot persist evidence: {exc}")
                print(f"RUN PASS: bounded whisper8 {FREQ_HZ} Hz slot {TEMP_SLOT} "
                      f"ret=32 blind SDR PASS ({int(iq.size)} IQ).")
                return 0
    except _InstallError as exc:
        return _refuse(f"hardware refused: {exc}; no RF claimed")
    except Exception as exc:  # noqa: BLE001
        return _refuse(f"hardware path failed: {exc}; no RF claimed")


def do_verify(args) -> int:
    """Read-only check of a prior --run prefix. No mutation, no RF claim."""
    blocked = _check_fixed(args)
    if blocked is not None:
        return blocked
    prefix = _require_prefix(args)
    if prefix is None:
        return 2
    report = prefix / "whisper8_run.json"
    if not report.is_file():
        return _refuse(f"no run evidence at {report}; cannot claim PASS")
    try:
        import json as _json
        data = _json.loads(report.read_text())
    except Exception as exc:  # noqa: BLE001
        return _refuse(f"unreadable run evidence {report}: {exc}")
    tx_off = data.get("tx_off")
    hashes_ok = data.get("packed_hashes_ok")
    vfo_ok = data.get("vfo_ok")
    sdr = data.get("sdr") or {}
    if tx_off is not True or hashes_ok is not True or vfo_ok is not True:
        return _refuse("incomplete postflight (need tx_off + packed hashes + "
                       "VFO restore); cannot claim PASS")
    if sdr.get("verdict") != "PASS" or not sdr.get("iq_samples"):
        return _refuse("no independent captured SDR PASS in evidence; "
                       "synthetic fixture scores are not RF PASS")
    if sdr.get("iq_samples", 0) <= 0 or sdr.get("iq_ndim", 1) != 1:
        return _refuse("zero-dimension SDR evidence rejected as RF PASS")
    print(f"VERIFY OK: {report} shows TX-off, packed restore, VFO restore, "
          f"and independent SDR PASS.")
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    modes = [args.preflight_only, args.run, args.verify_only]
    if sum(bool(m) for m in modes) != 1:
        return _refuse("need exactly one of --preflight-only, --run, --verify-only "
                       "(inert by default; no hardware touched)")
    if args.preflight_only:
        return preflight(args)
    if args.run:
        return do_run(args)
    return do_verify(args)


if __name__ == "__main__":
    raise SystemExit(main())
