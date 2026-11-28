#!/usr/bin/env python3
"""BOUNDED_TX finite six-frame FDV1/Sotto physical TX bench (Issue #30).

Offline-by-default harness: builds one half-duplex experiment of
BEGIN + 4 encoded Sotto voice frames + END (6 frames total), packs it
with the existing local pager wire format, and scores it with an
independent SDR-side exact six-frame CRC and ordering check. On RF
this is three 64-byte packets: 0xE2 BEGIN control, one 0xA9 L64 voice
packet carrying the 4 voice frames, 0xE2 END control; each rides as
33 FIFO words (64-byte packet plus sacrificial 0xA55A guard) at
4800 baud on the audited register-driven FIFO path.

Class: BOUNDED_TX (finite TX, firmware-level watchdog, full restore).
No mic, no live duplex claim. The radio is dummy-loaded; the PHYSICAL
EXECUTOR owns it. This process never transmits by itself: without
--run it only builds/scores offline. --allow-tx still fail-closes here
(a blocked explanation) so only the supervisor's fresh bounded one-shot
physical manifest can run hardware.

Supervisor-owned one-shot CLI (literal flags):

  --preflight-only : check offline source/ABI/compiled code, no radio.
  --run --prefix ABS_PATH --dummy-load-confirmed
      --operator-lease-confirmed --queue-lease-acknowledged
      --frequency-hz 433500000 --max-tx-ms 1900 :
      one actual supervised hardware experiment on /dev/ttyUSB0,
      using installed build 339e08a2b77c7679 API29, a fresh module
      counter, LIVE module_capabilities() for cable-only CRC or keyed
      authentication; temporary slot 30 must be empty.
  --verify-only --prefix ABS_PATH : read-only exact packed module/VFO
      hashes and TX-off, no mutation or RF.

CLI MUST implement --max-tx-ms (<=1900) and --frequency-hz (433500000).
The firmware itself must stop TX within 1900 ms even if the host
disconnects. No arbitrary frequencies.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from modem import pager

FIXED_FREQUENCY_HZ = 433500000
MAX_TX_MS_HARD_LIMIT = 1900
N_FRAMES = 6
FRAME_BYTES = 6
MSG_ID = 30
CODEC = "1200"  # FDV1 / Sotto-1200 superframes, 40 ms each
# Real RF session identity: three 64-byte packets (0xE2 BEGIN control,
# one 0xA9 L64 voice packet with the 4 voice frames, 0xE2 END control),
# each sent as 33 FIFO words (32 payload words + sacrificial 0xA55A
# guard) at native 4800 baud via the audited register-driven FIFO path.
# The tag is a public session label, not authentication.
FDV1_SESSION_TAG = 0x464456313330001E
RF_WORDS_PER_PACKET = 33
RF_SESSION_PACKETS = 3
GUARD_WORD = 0xA55A
EXPECTED_MODULE_RESULT = RF_SESSION_PACKETS * RF_WORDS_PER_PACKET  # 99
FDV1_BEGIN_KIND = 1
FDV1_END_KIND = 2
N_VOICE_FRAMES_ON_AIR = 4

BEGIN_FRAME = bytes((0x42, 0x45, 0x47, 0x49, 0x4E, 0x01))  # "BEGIN\x01"
END_FRAME = bytes((0x45, 0x4E, 0x44, 0x21, 0x00, 0x01))  # "END!\x00\x01"
DEFAULT_VOICE4 = bytes(
    (
        0x11, 0x22, 0x33, 0x44, 0x55, 0x66,
        0x77, 0x88, 0x99, 0xAA, 0xBB, 0xCC,
        0x5A, 0xA5, 0x3C, 0xC3, 0x0F, 0xF0,
        0x01, 0x23, 0x45, 0x67, 0x89, 0xAB,
    )
)

# Supervisor-owned hardware contract (checked live by --run, never here).
EXPECTED_BUILD_ID = "339e08a2b77c7679"
EXPECTED_MODULE_API = 29
MODULE_SLOT = 30
DEFAULT_PORT = "/dev/ttyUSB0"

ROOT = Path(__file__).resolve().parents[1]
PROBE_SOURCE = ROOT / "c" / "k6" / "mod" / "fdv1_six_frame_probe.c"

# Frozen-source safety markers the supervisor reviews and --preflight-only
# re-checks. The FIFO staging block must precede PA activation, and no
# register-0x40 write may appear past the PA-ACTIVE marker.
REQUIRED_SOURCE_MARKERS = (
    "#define K6_MODULE_LEVEL 3",
    "#define FDV1_HZ 433500000",
    "#define FDV1_MAX_MS 1900",
    "FDV1_ARMED",
    "FIFO initial fill",
    "PA ACTIVE",
    "tx_off()",
    "tune(home",
    "rx_hz()",
)
FORBIDDEN_SOURCE_MARKERS = (
    "tx_on(0)",
    "while (1)",
    "fd_write(0x40",
)

PHYSICAL_BLOCKED = (
    "PHYSICAL BLOCKED: this candidate process is DATA only (Issue #30). "
    "Hardware TX is owned by the independent supervisor/physical executor "
    "under a fresh bounded one-shot manifest. No serial/USB/RF access here."
)


def build_six_frames(voice24: bytes | None = None) -> bytes:
    """Return 36 bytes: BEGIN + 4 voice frames + END."""
    v = DEFAULT_VOICE4 if voice24 is None else bytes(voice24)
    if len(v) != 4 * FRAME_BYTES:
        raise ValueError("voice material must be exactly 4 Sotto frames (24 bytes)")
    return BEGIN_FRAME + v + END_FRAME


def pack_experiment(frames36: bytes):
    """Pack 6 frames with the local pager wire format (single L packet)."""
    if len(frames36) != N_FRAMES * FRAME_BYTES:
        raise ValueError("experiment must be exactly 6 frames (36 bytes)")
    if frames36[:FRAME_BYTES] != BEGIN_FRAME or frames36[-FRAME_BYTES:] != END_FRAME:
        raise ValueError("frames must open with BEGIN and close with END")
    prof = pager.profile("L", CODEC, depth=1, parity=False, short_last=True)
    packets = prof.pack(frames36, msg_id=MSG_ID)
    return packets, prof


def score_packets(packets, prof, *, expected_frames: bytes | None = None) -> dict:
    """Independent SDR-side scorer: exact CRC + six-frame ordering.

    Returns a dict; 'pass' is True only when exactly the expected six
    frames arrive with valid CRC, msg_id, total==6, BEGIN first and END
    last, in order.
    """
    t0 = time.monotonic()
    packets = tuple(packets)
    expected = build_six_frames() if expected_frames is None else bytes(expected_frames)
    if len(expected) != N_FRAMES * FRAME_BYTES:
        raise ValueError("reference must contain exactly six known frames")
    detail: dict = {
        "packets_seen": len(packets),
        "crc_ok": False,
        "ordering_ok": False,
        "pass": False,
        "frames": 0,
        "elapsed_ms": 0.0,
    }
    try:
        want_count = len(prof.pack(bytes(expected)))
    except Exception:
        want_count = -1
    if want_count < 0 or len(packets) != want_count:
        detail["reason"] = ("wrong packet count for the six-frame message: "
                            f"saw {len(packets)}, need {want_count}")
        detail["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return detail
    asm = pager.Assembler(prof)
    good_total = 0
    decoded = None
    for pkt in packets:
        fields = prof.unpack(pkt)  # None on CRC failure
        if fields is None:
            detail["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
            return detail
        if fields.get("msg_id") != MSG_ID:
            detail["reason"] = "packet msg_id is not the FDV1 session id"
            detail["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
            return detail
        asm.push(pkt)
    detail["crc_ok"] = True
    # Wire-order guard (Issue #30): the six-frame message packs to exactly
    # one L packet. Compare the on-wire slot order directly against the
    # known vector before trusting any reassembly: reordered voice frames
    # must fail even if a future Assembler ever re-sorted payloads.
    if len(packets) == want_count == 1:
        first = prof.unpack(packets[0])
        if first is None or first.get("msg_id") != MSG_ID \
                or first.get("total") != N_FRAMES or first.get("seq") != 0:
            detail["reason"] = "wire packet id/sequence/total disagree with the six-frame message"
            detail["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
            return detail
        wire6 = b"".join(first["frames"][:N_FRAMES])
        if wire6 != expected:
            detail["frames"] = N_FRAMES
            detail["reason"] = ("wire frame order disagrees with the known vector: "
                                "reordered codec frames never pass")
            detail["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
            return detail
    try:
        decoded, good = asm.frames(MSG_ID)
    except Exception:
        detail["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return detail
    n = int(good.sum()) if hasattr(good, "sum") else 0
    detail["frames"] = n
    if decoded is not None and n == N_FRAMES:
        # The expected sequence comes from the reviewed test vector, never
        # reconstructed from the received frames (which previously made
        # any reordering of voice payloads pass).
        got = bytes(decoded)
        ok_order = (
            len(got) == N_FRAMES * FRAME_BYTES
            and got[:FRAME_BYTES] == BEGIN_FRAME
            and got[-FRAME_BYTES:] == END_FRAME
            and got == expected
        )
        detail["ordering_ok"] = bool(ok_order)
        detail["pass"] = bool(ok_order)
    detail["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
    return detail


def score_sdr_evidence(sdr_packets, prof, *, expected_frames: bytes | None = None) -> dict:
    """Score independently captured SDR packet evidence, never fixtures.

    sdr_packets is a list of packet bytes produced by the supervisor's
    independent SDR capture/decode chain (or None when the capture is
    missing). Missing or empty evidence fail-closes: pass is False with
    an explicit reason. Synthetic offline packets must use
    score_packets() directly, never this path.
    """
    if not sdr_packets:
        return {
            "packets_seen": 0,
            "crc_ok": False,
            "ordering_ok": False,
            "pass": False,
            "frames": 0,
            "elapsed_ms": 0.0,
            "evidence": "absent",
            "reason": "no SDR evidence: RF NOT scored, no PASS claimed",
        }
    detail = score_packets(list(sdr_packets), prof, expected_frames=expected_frames)
    detail["evidence"] = "independent-sdr"
    if not detail["pass"]:
        detail["reason"] = "SDR evidence decoded but exact six-frame check failed"
    return detail


def _dewhiten64(wire64: bytes) -> bytes:
    """XOR off the 64-byte PN9 whitening (symmetric): air bytes -> plain."""
    if len(wire64) != 64:
        raise ValueError("need exactly 64 bytes to de-whiten")
    return bytes(a ^ b for a, b in zip(bytes(wire64), pager.pn9(64)))


def build_fdv1_rf_session_packets(voice24: bytes | None = None,
                                 tag: int = FDV1_SESSION_TAG) -> list:
    """Three 64-byte RF payloads, plain (pre-whitening), for the real session.

    Returns [BEGIN control, voice L64, END control] with magics
    0xE2 / 0xA9 / 0xE2. The voice packet carries exactly the 4 known
    voice frames; controls bind them with one public tag. Whitening is
    applied only when staging FIFO words (see rf_words_for_session),
    so the header magics stay readable here for review.
    """
    from tools.k6_dv_guard33_session import Session, encode_control
    from tools.k6_dv_guard33_session import BEGIN as _BEGIN, END as _END
    v = DEFAULT_VOICE4 if voice24 is None else bytes(voice24)
    if len(v) != N_VOICE_FRAMES_ON_AIR * FRAME_BYTES:
        raise ValueError("RF voice material must be exactly 4 Sotto frames (24 bytes)")
    if not 1 <= int(tag) <= (1 << 64) - 1:
        raise ValueError("session tag must fit in 1..2**64-1")
    begin_wire = encode_control(
        Session(kind=_BEGIN, tag=int(tag), first_id=MSG_ID))
    end_wire = encode_control(
        Session(kind=_END, tag=int(tag), first_id=MSG_ID,
                last_id=MSG_ID, last_frames=N_VOICE_FRAMES_ON_AIR, segments=1))
    prof = pager.profile("L", CODEC, depth=1, parity=False, short_last=True)
    voice_wires = prof.pack(v, msg_id=MSG_ID)
    if len(voice_wires) != 1:
        raise RuntimeError("4 voice frames must pack to exactly one L64 packet")
    plains = [_dewhiten64(begin_wire[:64]), _dewhiten64(voice_wires[0]),
              _dewhiten64(end_wire[:64])]
    if not (plains[0][0] == 0xE2 and plains[1][0] == 0xA9 and plains[2][0] == 0xE2):
        raise RuntimeError("RF session header magics disagree with the wire format")
    if len({bytes(p) for p in plains}) != RF_SESSION_PACKETS:
        raise RuntimeError("BEGIN/voice/END payloads must all differ")
    return plains


def rf_words_for_session(plains) -> list:
    """Plain 64-byte RF payloads -> per-packet 33 FIFO words.

    Re-applies PN9 whitening, splits into 32 little-endian words, and
    appends the sacrificial 0xA55A guard word that the 33-word
    register-driven path sends after each packet.
    """
    plains = [bytes(p) for p in plains]
    if len(plains) != RF_SESSION_PACKETS or any(len(p) != 64 for p in plains):
        raise ValueError("need exactly three 64-byte RF payloads")
    out = []
    for plain in plains:
        wire = bytes(a ^ b for a, b in zip(plain, pager.pn9(64)))
        words = [int.from_bytes(wire[2 * i:2 * i + 2], "little") for i in range(32)]
        words.append(GUARD_WORD)
        out.append(words)
    return out


def score_fdv1_rf_session(rows, *, expected_frames: bytes | None = None,
                          expected_tag: int = FDV1_SESSION_TAG) -> dict:
    """Score independently captured RF session evidence, never fixtures.

    `rows` are blind-decoded observations, one per physical 66-byte
    frame: each carries select_guarded() CRC-derived identity plus the
    capture's own timing (payload_start_s), baud estimate and sync
    error count. Pass needs exactly [BEGIN control, voice, END
    control] in time order, one public tag, the exact 4 voice frames in
    order, and clean sync at 4800 baud. Anything else fail-closes.
    """
    from tools.k6_dv_guard33_session import decode_control
    t0 = time.monotonic()
    base: dict = {
        "packets_seen": 0,
        "crc_ok": False,
        "ordering_ok": False,
        "pass": False,
        "frames": 0,
        "elapsed_ms": 0.0,
        "evidence": "independent-sdr",
    }
    if not rows:
        base["reason"] = "no SDR evidence: RF NOT scored, no PASS claimed"
        return base
    try:
        rows = list(rows)
    except TypeError:
        base["reason"] = "SDR evidence has no usable observations"
        return base
    expected = build_six_frames() if expected_frames is None else bytes(expected_frames)
    if len(expected) != N_FRAMES * FRAME_BYTES:
        raise ValueError("reference must contain exactly six known frames")
    voice24 = expected[FRAME_BYTES:FRAME_BYTES + N_VOICE_FRAMES_ON_AIR * FRAME_BYTES]
    base["packets_seen"] = len(rows)
    if len(rows) != RF_SESSION_PACKETS:
        base["reason"] = (f"need exactly {RF_SESSION_PACKETS} RF packets "
                          f"(BEGIN/voice/END), saw {len(rows)}")
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    prof = pager.profile("L", CODEC, depth=1, parity=False, short_last=True)
    checked = []
    for row in rows:
        try:
            ok_row = (row.get("valid") is True and row.get("ambiguous") is False)
            sync_ok = (row.get("sync_errors") == 0
                       and row.get("selected_baud") == 4800
                       and row.get("offset_bytes") in (0, 2))
            raw = bytes.fromhex(row["packet_hex"])
            timed = float(row["payload_start_s"])
            sha_ok = (len(raw) == 64
                      and row.get("packet_sha256") == hashlib.sha256(raw).hexdigest())
        except Exception:
            ok_row = False
            sync_ok = False
            sha_ok = False
            raw = b""
            timed = float("inf")
        if not (ok_row and sync_ok and sha_ok):
            base["reason"] = "unqualified RF observation: sync/baud/guard/digest check failed"
            base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
            return base
        info = decode_control(raw)
        if info is not None:
            parsed = {"packet_type": "control", "kind": info.kind, "tag": info.tag,
                      "first_id": info.first_id, "last_id": info.last_id,
                      "last_frames": info.last_frames, "segments": info.segments}
        else:
            voice = prof.unpack(raw)
            if voice is None:
                base["reason"] = "RF packet CRC failed: not a valid control or voice packet"
                base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
                return base
            for key in ("msg_id", "seq", "total"):
                if key in row and row[key] != voice[key]:
                    base["reason"] = "untrusted reported header disagrees with checked CRC"
                    base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
                    return base
            parsed = {"packet_type": "voice", "msg_id": voice["msg_id"],
                      "seq": voice["seq"], "total": voice["total"],
                      "frames": voice["frames"]}
        checked.append((timed, parsed, raw))
    base["crc_ok"] = True
    checked.sort(key=lambda item: item[0])
    if len({bytes(raw) for _, _, raw in checked}) != RF_SESSION_PACKETS:
        base["reason"] = "RF packets are not three distinct payloads"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    (t_begin, first, _), (t_voice, middle, voice_raw), (t_end, last, _) = checked
    if not (t_begin < t_voice < t_end):
        base["reason"] = "BEGIN/voice/END time order disagrees"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    if not (first.get("packet_type") == "control" and first.get("kind") == FDV1_BEGIN_KIND
            and middle.get("packet_type") == "voice"
            and last.get("packet_type") == "control" and last.get("kind") == FDV1_END_KIND):
        base["reason"] = "RF session is not BEGIN control + voice + END control"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    if not (first.get("tag") == last.get("tag") == int(expected_tag)):
        base["reason"] = "control tags disagree or do not match the session tag"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    if not (first.get("first_id") == MSG_ID and last.get("first_id") == MSG_ID
            and last.get("last_id") == MSG_ID and last.get("segments") == 1
            and last.get("last_frames") == N_VOICE_FRAMES_ON_AIR):
        base["reason"] = "control session bounds disagree with the voice packet"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    if not (middle.get("msg_id") == MSG_ID and middle.get("seq") == 0
            and middle.get("total") == N_VOICE_FRAMES_ON_AIR):
        base["reason"] = "voice packet id/sequence/total disagree with the session"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    got_frames = middle.get("frames") or []
    if len(got_frames) < N_VOICE_FRAMES_ON_AIR:
        base["reason"] = "voice packet carries too few codec frames"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    got_voice = b"".join(bytes(f) for f in got_frames[:N_VOICE_FRAMES_ON_AIR])
    if got_voice != bytes(voice24):
        base["reason"] = "voice frames disagree with the known session vector (no reorder accepted)"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    if any(bytes(f) != bytes(FRAME_BYTES) for f in got_frames[N_VOICE_FRAMES_ON_AIR:]):
        base["reason"] = "voice packet padding is not zero"
        base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
        return base
    base["ordering_ok"] = True
    base["pass"] = True
    base["frames"] = N_VOICE_FRAMES_ON_AIR
    base["session_tag_hex"] = f"{int(expected_tag):016x}"
    base["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 3)
    return base


def validate_bounds(max_tx_ms: int, frequency_hz: int) -> None:
    """Fail-closed gate: raise unless bounds hold. Never relax to pass."""
    if frequency_hz != FIXED_FREQUENCY_HZ:
        raise ValueError(
            f"--frequency-hz must be exactly {FIXED_FREQUENCY_HZ}, got {frequency_hz}"
        )
    if not (1 <= max_tx_ms <= MAX_TX_MS_HARD_LIMIT):
        raise ValueError(
            f"--max-tx-ms must be in [1, {MAX_TX_MS_HARD_LIMIT}], got {max_tx_ms}"
        )


def check_probe_source() -> dict:
    """Offline frozen-source audit: markers, FIFO-before-PA, ABI level."""
    src = PROBE_SOURCE.read_text()
    missing = [m for m in REQUIRED_SOURCE_MARKERS if m not in src]
    forbidden = [m for m in FORBIDDEN_SOURCE_MARKERS if m in src]
    pa_at = src.find("PA ACTIVE")
    fill_at = src.find("FIFO initial fill")
    txon_at = src.find("tx_on(")
    order_ok = -1 not in (pa_at, fill_at, txon_at) and fill_at < pa_at <= txon_at
    r40_after_pa = "0x40" in src[pa_at:] if pa_at >= 0 else True
    try:
        from modem import k6mod

        level = k6mod.source_level(str(PROBE_SOURCE))
    except Exception as exc:
        level = None
        level_error = f"{type(exc).__name__}: {exc}"
    else:
        level_error = ""
    compiled: dict = {"attempted": False}
    if level == 3:
        try:
            from modem import k6mod as _km

            code, entry = _km.build(str(PROBE_SOURCE))
            compiled = {
                "attempted": True,
                "ok": True,
                "code_bytes": len(code),
                "entry": entry,
                "code_sha256": hashlib.sha256(code).hexdigest(),
            }
        except Exception as exc:
            compiled = {"attempted": True, "ok": False,
                        "error": f"{type(exc).__name__}: {exc}"}
    import re
    agreement: dict = {"voice_vector_match": False, "session_tag_match": False}
    try:
        voice_m = re.search(r"static const uint8_t FDV1_VOICE\[24\]\s*=\s*\{([^}]*)\}",
                            src, re.S)
        voice_bytes = bytes(int(w, 16) for w in
                            re.findall(r"0x([0-9a-fA-F]{2})", voice_m.group(1))) \
            if voice_m else b""
        agreement["voice_vector_match"] = (voice_bytes == DEFAULT_VOICE4)
        agreement["firmware_voice_hex"] = voice_bytes.hex()
        tag_m = re.search(r"#\s*define\s+FDV1_TAG\s+(0x[0-9a-fA-F]+)", src)
        tag_val = int(tag_m.group(1), 16) if tag_m else 0
        agreement["session_tag_match"] = (tag_val == FDV1_SESSION_TAG)
        agreement["firmware_tag_hex"] = f"{tag_val:016x}"
    except Exception as exc:
        agreement["error"] = f"{type(exc).__name__}: {exc}"
    bench_agrees = bool(agreement.get("voice_vector_match")
                        and agreement.get("session_tag_match"))
    ok = (not missing and not forbidden and order_ok and not r40_after_pa
          and level == 3 and bench_agrees)
    return {
        "source": str(PROBE_SOURCE),
        "source_sha256": hashlib.sha256(PROBE_SOURCE.read_bytes()).hexdigest(),
        "missing_markers": missing,
        "forbidden_markers": forbidden,
        "fifo_fill_before_pa": bool(order_ok),
        "register_0x40_after_pa": bool(r40_after_pa),
        "api_level": level,
        "api_level_error": level_error,
        "firmware_vector_agreement": agreement,
        "compiled": compiled,
        "ok": bool(ok),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preflight-only", action="store_true",
                   help="offline source/ABI/compiled check, no radio contact")
    p.add_argument("--run", action="store_true", dest="run",
                   help="one supervised bounded hardware experiment")
    p.add_argument("--verify-only", action="store_true", dest="verify_only",
                   help="read-only module/VFO hash + TX-off check, no RF")
    p.add_argument("--prefix", type=Path, default=None,
                   help="evidence prefix path (required for --run/--verify-only)")
    p.add_argument("--port", default=DEFAULT_PORT,
                   help=f"serial port (default {DEFAULT_PORT})")
    p.add_argument("--dummy-load-confirmed", action="store_true")
    p.add_argument("--operator-lease-confirmed", action="store_true")
    p.add_argument("--queue-lease-acknowledged", action="store_true")
    p.add_argument("--max-tx-ms", type=int, default=1900,
                   help="bounded TX budget in ms; must be <= 1900")
    p.add_argument("--frequency-hz", type=int, default=433500000,
                   help="fixed frequency; only 433500000 is accepted")
    p.add_argument("--voice-hex", default=None,
                   help="48 hex chars of 4 voice frames; default deterministic fixture")
    p.add_argument("--output", type=Path, default=None,
                   help="write offline score report JSON here")
    p.add_argument("--allow-tx", action="store_true",
                   help="request physical TX (fail-closed blocked in this process)")
    return p


def offline_run(args) -> dict:
    validate_bounds(args.max_tx_ms, args.frequency_hz)
    voice = DEFAULT_VOICE4 if args.voice_hex is None else bytes.fromhex(args.voice_hex)
    frames = build_six_frames(voice)
    packets, prof = pack_experiment(frames)
    score = score_packets(list(packets), prof, expected_frames=frames)
    rf_plains = build_fdv1_rf_session_packets(frames[6:30])
    rf_words = rf_words_for_session(rf_plains)
    report = {
        "class": "BOUNDED_TX",
        "issue": 30,
        "frequency_hz": FIXED_FREQUENCY_HZ,
        "max_tx_ms": args.max_tx_ms,
        "frames": N_FRAMES,
        "codec": f"FDV1/sotto-{CODEC}",
        "structure": "BEGIN + 4 voice + END",
        "frames_sha256": hashlib.sha256(frames).hexdigest(),
        "packets": len(packets),
        "score": score,
        "rf_session": {
            "packets": RF_SESSION_PACKETS,
            "words_each": RF_WORDS_PER_PACKET,
            "baud": 4800,
            "tag_hex": f"{FDV1_SESSION_TAG:016x}",
            "plain_sha256": [hashlib.sha256(p).hexdigest() for p in rf_plains],
            "fifo_words": len(rf_words) * len(rf_words[0]),
        },
        "tx_attempted": False,
        "mic_or_duplex": False,
    }
    return report


def preflight_only(args) -> tuple[dict, int]:
    """Offline stage: bounds + frozen source/ABI/build + offline score."""
    try:
        validate_bounds(args.max_tx_ms, args.frequency_hz)
    except ValueError as exc:
        return {"stage": "preflight-only", "ok": False, "error": str(exc)}, 2
    try:
        audit = check_probe_source()
    except Exception as exc:
        return {"stage": "preflight-only", "ok": False,
                "error": f"{type(exc).__name__}: {exc}"}, 2
    report = offline_run(args)
    report["stage"] = "preflight-only"
    report["source_audit"] = audit
    report["hardware_contacted"] = False
    report["ok"] = bool(audit["ok"] and report["score"]["pass"])
    return report, (0 if report["ok"] else 2)


def verify_only(prefix: Path, port: str = DEFAULT_PORT) -> tuple[dict, int]:
    """Read-only stage: saved report vs live packed module/VFO hashes.

    Never mutates, never keys, never transmits. Any live read failure or
    mismatch fail-closes; a missing radio never reports a pass.
    """
    report_path = prefix.with_suffix(".json")
    try:
        saved = json.loads(report_path.read_text())
    except Exception as exc:
        return {"stage": "verify-only", "ok": False,
                "error": f"cannot read saved report {report_path}: {exc}"}, 2
    try:
        from k6_live import LiveLink, open_port
        from k6_port_lock import serial_lock
        from types import SimpleNamespace
    except Exception as exc:
        return {"stage": "verify-only", "ok": False,
                "error": f"live helpers unavailable: {exc}",
                "saved_report": str(report_path)}, 2
    try:
        with serial_lock(port), open_port(SimpleNamespace(port=port)) as live:
            link = LiveLink(live)
            status = link.status()
            directory = link.library_directory()
            slot30 = ((directory.get(MODULE_SLOT)
                       if isinstance(directory, dict)
                       else directory[MODULE_SLOT])
                      if directory is not None else None)
            slot30_len = (slot30[1] if isinstance(slot30, (tuple, list))
                          else int(slot30) if slot30 else 0)
            if slot30_len:
                raise RuntimeError("temporary slot 30 not erased")
            slots: dict = {}
            for slot in range(32):
                if slot == MODULE_SLOT:
                    continue
                ext = (directory.get(slot) if isinstance(directory, dict)
                       else directory[slot]) if directory is not None else None
                if not ext:
                    continue
                length = ext[1] if isinstance(ext, (tuple, list)) else int(ext)
                if not 0 < length <= 16384:
                    raise ValueError(f"slot {slot}: bad packed size {length}")
                slots[str(slot)] = hashlib.sha256(
                    link.library_read(slot, length)).hexdigest()
    except Exception as exc:
        return {"stage": "verify-only", "ok": False,
                "error": f"read-only live check failed: {type(exc).__name__}: {exc}"}, 2
    tx_off = not bool(status.get("transmitting"))
    match = all(saved.get("original_slots", {}).get(k) == v for k, v in slots.items())
    saved_radio = saved.get("original_radio_status") or {}
    vfo_ok = True
    if (isinstance(saved_radio, dict) and isinstance(saved_radio.get("vfos"), list)
            and isinstance(status.get("vfos"), list)):
        try:
            vfo_ok = (status["vfos"] == saved_radio["vfos"]
                      and status.get("watching") == saved_radio.get("watching"))
        except Exception:
            vfo_ok = False
    ok = bool(tx_off and match and slots and vfo_ok)
    return {"stage": "verify-only", "ok": ok, "tx_off": tx_off,
            "slots_match_saved": bool(match), "live_slots": slots,
            "slot30_emptied": True,
            "vfo_match_saved": bool(vfo_ok),
            "live_status": status}, (0 if ok else 2)


def run_bounded_experiment(args) -> tuple[dict, int]:
    """Supervisor-owned one-shot hardware experiment (radio + SDR + restore)."""
    t0 = time.monotonic()
    try:
        validate_bounds(args.max_tx_ms, args.frequency_hz)
    except ValueError as exc:
        return {"stage": "run", "tx_attempted": False,
                "blocked": str(exc)}, 2
    missing = [f for f in ("dummy_load_confirmed", "operator_lease_confirmed",
                           "queue_lease_acknowledged")
               if not getattr(args, f)]
    if args.prefix is None or missing:
        return {"stage": "run", "tx_attempted": False,
                "blocked": ("--run requires --prefix and all of "
                            "--dummy-load-confirmed --operator-lease-confirmed "
                            f"--queue-lease-acknowledged; missing: {missing}")}, 2
    prefix = Path(args.prefix)
    if prefix.with_suffix(".json").exists():
        return {"stage": "run", "tx_attempted": False,
                "blocked": "evidence prefix exists; no overwrite"}, 2
    try:
        audit = check_probe_source()
    except Exception as exc:
        return {"stage": "run", "tx_attempted": False,
                "blocked": f"source audit failed: {exc}"}, 2
    if not audit["ok"]:
        return {"stage": "run", "tx_attempted": False,
                "blocked": "frozen source audit failed", "source_audit": audit}, 2
    try:
        from modem import k6mod
        from k6_live import LiveLink, open_port
        from k6_port_lock import serial_lock
        from k6_install import LIB_BASE
        from k6_user_store_migrate import locations
        from k6_fsk_rf_record import RtlCapture, summarize_raw_iq, save_capture
        from types import SimpleNamespace
        from concurrent.futures import ThreadPoolExecutor
    except Exception as exc:
        return {"stage": "run", "tx_attempted": False,
                "blocked": f"hardware helpers unavailable: {exc}"}, 2
    try:
        armed = k6mod.build(str(PROBE_SOURCE),
                            cflags=[*k6mod.CFLAGS, "-DFDV1_ARMED=1"])
        armed_code, armed_entry = armed
    except Exception as exc:
        return {"stage": "run", "tx_attempted": False,
                "blocked": f"armed build failed: {exc}"}, 2
    report: dict = {
        "stage": "run", "class": "BOUNDED_TX", "issue": 30,
        "frequency_hz": FIXED_FREQUENCY_HZ, "max_tx_ms": args.max_tx_ms,
        "expected_build_id": EXPECTED_BUILD_ID,
        "expected_module_api": EXPECTED_MODULE_API,
        "module_slot": MODULE_SLOT, "tx_attempted": False,
        "watchdog_ms": min(args.max_tx_ms, MAX_TX_MS_HARD_LIMIT),
        "expected_module_result": EXPECTED_MODULE_RESULT, "no_resends": True,
        "rf_shape": f"{RF_SESSION_PACKETS}x{RF_WORDS_PER_PACKET}-word guarded 4800-baud",
        "session_tag_hex": f"{FDV1_SESSION_TAG:016x}",
        "source_audit": {"source_sha256": audit["source_sha256"]},
        "new_test_code_sha256": hashlib.sha256(armed_code).hexdigest(),
    }
    try:
        with serial_lock(args.port), open_port(SimpleNamespace(port=args.port)) as port:
            link = LiveLink(port)
            caps = link.module_capabilities()
            initial = link.status()
            report["firmware_capabilities"] = caps
            report["original_radio_status"] = initial
            if (caps.get("build_id") != EXPECTED_BUILD_ID
                    or caps.get("module_api_max", 0) < EXPECTED_MODULE_API
                    or not caps.get("cable_only")
                    or initial.get("transmitting") or initial.get("sleeping")
                    or not initial.get("standby_idle")):
                raise RuntimeError("unsafe or unexpected initial radio/firmware")
            directory = locations(link.read(LIB_BASE, 8192) + bytes(512 * 1024 - 8192))
            if directory[MODULE_SLOT][1]:
                raise RuntimeError("temporary slot 30 must be empty")
            saved_slots: dict = {}
            for slot in range(32):
                if slot == MODULE_SLOT:
                    continue
                _, length = directory[slot]
                if length:
                    if not 0 < length <= 16384:
                        raise RuntimeError(f"slot {slot}: bad packed size")
                    saved_slots[str(slot)] = hashlib.sha256(
                        link.library_read(slot, length)).hexdigest()
            report["original_slots"] = saved_slots
            watermark = link.serial_watermark()
            if watermark >= 0xFFFFFFFD:
                raise RuntimeError("module serial watermark near exhaustion")
            new_img = k6mod.image(armed_code, armed_entry, watermark + 1, None,
                                 level=3, lib=MODULE_SLOT)
            ver = link.mutate_library(new_img)
            if not ver.get("verified"):
                raise RuntimeError("temporary module failed installed verification")
            report["new_module_serial"] = watermark + 1
            tuned = link.tune(FIXED_FREQUENCY_HZ)
            if tuned.get("transmitting"):
                raise RuntimeError("lab channel not idle")
            raw = None
            try:
                with RtlCapture(center_hz=433750000, fs=1024000,
                               gain_tenth_db=0) as sdr:
                    pre = summarize_raw_iq(sdr.read(0.45))
                    report["sdr_preflight"] = pre
                    if pre.get("potential_occupied_or_overloaded"):
                        raise RuntimeError("SDR baseline occupied/overloaded")
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        capture = pool.submit(sdr.read, 5.0)
                        time.sleep(0.65)
                        report["tx_attempted"] = True
                        try:
                            outcome = link.run_module(
                                MODULE_SLOT, timeout=12.0, allow_higher_api=True,
                                on_report=lambda s: print("RF MODULE:", s, flush=True))
                            report["module_completion"] = outcome
                        except Exception as exc:
                            report["module_error"] = f"{type(exc).__name__}: {exc}"
                        raw = capture.result(timeout=20)
            finally:
                try:
                    state = link.status()
                    report["status_before_restore"] = state
                    if state.get("transmitting"):
                        raise RuntimeError("TX still active: wait for lease to expire")
                    link.__dict__.pop("_library_directory", None)
                    now_image = link.library_read(MODULE_SLOT, len(new_img))
                    if now_image == new_img:
                        removed = link.mutate_library(
                            k6mod.image(b"K6THDEL", 0, watermark + 2, None,
                                        level=3, lib=MODULE_SLOT, remove=True))
                        report["slot30_emptied"] = bool(removed.get("verified"))
                    final = link.tune(initial["vfos"][initial["watching"]]["hz"])
                    report["final_radio_status"] = final
                    report["original_radio_frequency_restored"] = True
                except Exception as exc:
                    report["restoration_error"] = f"{type(exc).__name__}: {exc}"
            if raw is not None:
                rf = summarize_raw_iq(raw)
                rf["hardware_lab_transaction"] = {k: v for k, v in report.items()
                                                 if k != "hardware_lab_transaction"}
                save_capture(raw, prefix, summary=rf)
            else:
                Path(str(prefix) + ".json").write_text(json.dumps(report, indent=2))
            # RF scoring uses only independent SDR-decoded packets, never fixtures.
            # Blind recovery: find_frames() acquires frame timing from the
            # fixed preamble/sync only; select_guarded() keeps a physical
            # 66-byte frame only when exactly one guard offset carries a
            # CRC-valid control or voice packet. Zero-dimension captures,
            # prepacked fixtures and reordered voice frames fail closed.
            frames = build_six_frames()
            try:
                from tools.k6_fsk_sotto_sync_rx import find_frames
                from tools.k6_dv_guard33_session import select_guarded
                import numpy as _np
                if raw is None or len(raw) < 32768 or len(raw) % 2:
                    raise ValueError("missing or too-short I/Q capture: RF not qualified")
                _iq = (_np.asarray(raw[0::2], dtype=_np.float64) - 127.5
                       + 1j * (_np.asarray(raw[1::2], dtype=_np.float64) - 127.5))

                def _probe(physical: bytes):
                    try:
                        picked = select_guarded(bytes(physical))
                    except Exception:
                        return None
                    if not picked.get("valid"):
                        return None
                    if picked.get("packet_type") == "voice":
                        return {"msg_id": picked.get("msg_id"),
                                "seq": picked.get("seq"),
                                "frames": [None] * picked.get("codec_frames", 0)}
                    return {"msg_id": picked.get("msg_id"),
                            "seq": picked.get("seq"), "frames": []}

                _obs = find_frames(_iq, payload_bytes=66, rate_factors=(1.,),
                                   min_correlation=.95, unpack_packet=_probe)
                _rows = []
                for _cand in _obs["packets"]:
                    _phys = bytes.fromhex(_cand["raw_payload_hex"])
                    if len(_phys) != 66:
                        continue
                    _picked = select_guarded(_phys)
                    if not _picked.get("valid"):
                        continue
                    _rows.append({**_picked,
                                  "physical_hex": _cand["raw_payload_hex"],
                                  "payload_start_s": _cand["payload_start_s"],
                                  "selected_baud": _cand["baud_estimate"],
                                  "sync_errors": _cand["sync_bit_errors"]})
                report["blind_decode"] = {
                    "frames_found": _obs["frames_found"],
                    "crc_valid": _obs["crc_valid"],
                    "observations_kept": len(_rows),
                }
                report["rf_score"] = score_fdv1_rf_session(
                    _rows, expected_frames=frames, expected_tag=FDV1_SESSION_TAG)
            except Exception as exc:
                report["rf_score"] = {
                    "packets_seen": 0, "crc_ok": False, "ordering_ok": False,
                    "pass": False, "frames": 0, "elapsed_ms": 0.0,
                    "evidence": "independent-sdr",
                    "reason": f"blind SDR decode unavailable: {type(exc).__name__}",
                }
    except Exception as exc:
        report["operation_error"] = f"{type(exc).__name__}: {exc}"
        try:
            Path(str(prefix) + ".json").write_text(json.dumps(report, indent=2))
        except Exception:
            pass
        return report, 2
    report["cleanup_ms"] = round((time.monotonic() - t0) * 1000, 3)
    ok = bool(report.get("original_radio_frequency_restored")
              and report.get("slot30_emptied")
              and report.get("module_completion")
              and not report.get("module_error")
              and report.get("rf_score", {}).get("pass"))
    return report, (0 if ok else 2)


def guarded_physical_attempt(max_tx_ms: int, frequency_hz: int) -> dict:
    """Fail-closed hardware path: validate, then refuse with cleanup note.

    Timed cleanup: nothing was keyed, so cleanup is a no-op verified by
    postflight (tx_attempted False). Postflight verification is explicit
    in the returned dict.
    """
    t0 = time.monotonic()
    try:
        validate_bounds(max_tx_ms, frequency_hz)
    except ValueError as exc:
        return {"tx_attempted": False, "blocked": str(exc),
                "cleanup_ms": round((time.monotonic() - t0) * 1000, 3),
                "postflight": {"keyed": False, "restored": True}}
    # No serial/USB/RF import or access in this sandbox process by design.
    return {"tx_attempted": False, "blocked": PHYSICAL_BLOCKED,
            "cleanup_ms": round((time.monotonic() - t0) * 1000, 3),
            "postflight": {"keyed": False, "restored": True}}


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    modes = sum((bool(args.preflight_only), bool(args.run), bool(args.verify_only)))
    if modes > 1:
        print("BOUND REFUSED: at most one of --preflight-only/--run/--verify-only",
              file=sys.stderr)
        return 2
    if args.verify_only:
        if args.prefix is None:
            print("BOUND REFUSED: --verify-only requires --prefix", file=sys.stderr)
            return 2
        try:
            validate_bounds(args.max_tx_ms, args.frequency_hz)
        except ValueError as exc:
            print(f"BOUND REFUSED: {exc}", file=sys.stderr)
            return 2
        report, rc = verify_only(Path(args.prefix), args.port)
        print(json.dumps(report, indent=2))
        return rc
    if args.preflight_only:
        report, rc = preflight_only(args)
        print(json.dumps(report, indent=2))
        return rc
    if args.run:
        report, rc = run_bounded_experiment(args)
        print(json.dumps(report, indent=2))
        return rc
    try:
        report = offline_run(args)
    except ValueError as exc:
        print(f"BOUND REFUSED: {exc}", file=sys.stderr)
        return 2
    if args.allow_tx:
        attempt = guarded_physical_attempt(args.max_tx_ms, args.frequency_hz)
        report["physical"] = attempt
        report["note"] = PHYSICAL_BLOCKED
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
