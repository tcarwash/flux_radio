# CardLink three-target air test plan (dry run, 2026-12-21)

Status: **not authorized for physical execution until Tyler gives the go-ahead.**
This document covers the software readiness gates and the three-target dummy-load
procedure to review before any radio is flashed or keyed. No K6 or UV-21 was
flashed, keyed or modified on hardware while preparing it.

## Scope

Goal: real over-the-air CardLink PXK6 transfers across all three Flux targets
(`k6-fd6818b`, `k6-fd6818` Orange K6, and `uv21-slim`) using the shared
`c/common/cardlink_protocol.h` stop-and-wait FSK protocol, with RTL-SDR witness
capture and no emulator or fake-link substitute.

| Radio | Target / Profile | Chip | Host | Role |
|---|---|---|---|---|
| Bench K6 (B-chip) | `k6-fd6818b` `Base+Data` (`d91b6a6e08ee4fb7`) | FD6818B `0x4829` | tyler-ldesktop `/dev/ttyACM1` (AIOC) | Bidirectional TX/RX (`cardlink.k6m`, 1bpp preview, SPI `0x190000` slots) |
| Orange K6 | `k6-fd6818` `Base+Data` (`8cdf6b3c4727b6a2`) | FD6818 `0x4819` | tyler-thinkpad `/dev/ttyACM1` (AIOC) | Bidirectional TX/RX (`cardlink.k6m`, `K6_ORANGE_FSK=1` + `K6_ORANGE_FSK_TX=1`) |
| UV-21 Pro V4 | `uv21-slim` (`flux-4e43d3f0`, `UM_LEVEL 3`) | BK4829 `0x4829` | connect via K-plug UART | Bidirectional TX/RX (`cardlink.u2m`, RGB565 color preview, KUL2 IDs `224..233`) |

Dummy loads are in place on both K6s (confirmed by Tyler, 2026-12-21); attach a
dummy load to the UV-21 before connecting/keying it in TX.

## Pre-run gates

1. **Configurable FSK compiled in.**
   - K6 B-chip & Orange K6: `Base+Data` pack (`K6_CONFIG_FSK=1`, `K6_FSK_RX_SERVICE=1`, `K6_LEAN_TXDOG=1`, plus `K6_ORANGE_FSK=1` & `K6_ORANGE_FSK_TX=1` on Orange).
   - UV-21: `uv21-slim` (`UM_LEVEL 3`, `FLUX_UV21_CONFIG_FSK=1`, `wdt.c` hardware WDT + `txdog` + band-lock).
2. **Startup probe.** `CARD LINK` runs `flux_cardlink_probe_fsk()` (receive-only) at entry on all three targets and fails closed with `NO CONFIG FSK IN FW` on stub builds (K6 4-pack / `uv21-generic`).
3. **Protocol & CRC parity.** Sender, `c/common/cardlink_protocol.h`, `c/common/cardlink_rx.h`, and `tools/k6_cardlink_rx.py` all use whole-record CRC32 in `BEGIN`/`END` metadata, reject nonzero tail padding, and accept either 16-bit FIFO word byte order. Covered by `tests/test_cardlink_shared_rx_c.py` and `tests/test_cardlink_three_targets.py`.
4. **Bench lock.** Acquire `~/.cache/flux/bench.lock` with nonblocking `flock` and hold it through backup, flash/load, air matrix, cleanup, and restoration verification.
5. **Backups.** Back up each radio's SPI/NOR user store and calibration (`4 KiB` cal + `512 KiB` KUL2 on K6s; NOR user partition + cal snapshot on UV-21) and record VFO state before any write. Keep all backups out of Git.

## Proposed air matrix (to review, not yet authorized to run)

Run on an authorized amateur simplex frequency within the configured `tx_profile`
band lock into dummy loads, with a bounded receive-only RTL-SDR witness capture:

1. **Leg 1 — Bench K6 (`0x4829`) → Orange K6 (`0x4819`)** (with UV-21 optionally observing in passive RX first, then active): verifies Orange FD6818 FSK RX + ACK TX and SPI card store.
2. **Leg 2 — Orange K6 (`0x4819`) → Bench K6 (`0x4829`)**: verifies full Orange FD6818 multi-frame `BEGIN`/`DATA`/`END` FSK TX on air.
3. **Leg 3 — Bench K6 (`0x4829`) ↔ UV-21 (`0x4829`, `uv21-slim` + `cardlink.u2m`)**: verifies cross-family K6 ↔ UV-21 bidirectional transfer, KUL2 slot `224..233` (`fs list` `kind=card`) persistence, and ST7735 128x160 RGB565 card rendering (`ui snap` witness).
4. **Pass criteria (each leg):** sender reaches `TRANSFER COMPLETE`; receiver stores the PXK6 record and renders preview; stored record matches sent record byte-for-byte (CRC32 + SHA-256); RTL-SDR witness records air frames and confirms actual FIFO byte order per chip.
5. **Fail criteria:** any `Transfer failed`, `STORE FAILED`, `txdog cutoff`, CRC mismatch, or timeout. Capture frame log, disarm TX, and stop without automatic retries.
6. **Cleanup & restore:** exit modules on all three radios, verify TX/PA off (`PTT` off, idle RX), restore pre-test firmware/KUL2/VFO state where temporary test images were loaded, verify readback against pre-run backups, and only then release `~/.cache/flux/bench.lock`.
