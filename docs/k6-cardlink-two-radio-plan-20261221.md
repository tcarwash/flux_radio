# CardLink two-radio test plan (dry run, 2026-12-21)

Status: **not authorized for physical use.** This document covers the software
readiness gates and the bench procedure to review before any radio is keyed.
No K6 or UV-21 was flashed, keyed or written while preparing it.

## Scope

Goal: a real CardLink transfer between two radios over the FD6818 native FSK
path, with no emulator or fake-link substitute.

| Radio | Chip | Host | Status |
|---|---|---|---|
| Bench K6 (B-chip) | FD6818B `0x4829` | tyler-ldesktop `/dev/ttyACM1` (AIOC) | Base+Data build in progress |
| Orange K6 | FD6818 `0x4819` | tyler-thinkpad `/dev/ttyACM1` (AIOC) | Orange FSK TX is opt-in and unproven on this chip |
| UV-21 | BK4829 | not connected | RX-only passive listener; no FSK TX |

Dummy loads are in place on both K6s (confirmed by Tyler, 2026-12-21).

## Gates before any physical run

1. **Firmware carries real FSK.** The image must link with `K6_CONFIG_FSK=1`,
   `K6_FSK_RX_SERVICE=1`, `K6_LEAN_TXDOG=1`. The full 4-pack sets
   `K6_CONFIG_FSK=0`, so it cannot run CardLink. Use the Base+Data profile.
2. **Startup probe.** `CARD LINK` now runs a receive-only `fsk_configured`
   probe at entry and shows `NO CONFIG FSK IN FW` on stub builds. A stub build
   must not reach the transfer step.
3. **Receiver agreement.** `c/common/cardlink_rx.h` and
   `tools/k6_cardlink_rx.py` must accept the same BEGIN/END metadata
   (CRC32 over the whole record). Covered by
   `tests/test_cardlink_shared_rx_c.py`.
4. **Size.** Base+Data image size and RAM0 must stay under the pack limit
   (`size.txt` from the build). Record the numbers before flashing.
5. **Bench lock.** Acquire `~/.cache/flux/bench.lock` with nonblocking `flock`
   and hold it through setup, test, cleanup and restore checks. Record issue
   and purpose in the evidence.
6. **Backups.** Back up each radio's SPI/KUL2 contents and note its VFO state
   before any flash or module install. Keep backups out of Git.
7. **Workflow registration.** Each physical run must use a reviewed, bounded,
   registered workflow with a one-shot manifest. None exists yet for
   two-radio CardLink. This document is the proposal for that review.

## Proposed procedure (to review, not to run)

1. Flash the Orange K6 and the bench K6 with the same Base+Data build ID, or
   record which build each one runs.
2. Radio A (sender): `CARD LINK` → BROWSE → pick a stored PXK6 card → `#`.
3. Radio B (receiver): `CARD LINK` → RECEIVE. Wait for `RECEIVING FULL CARD`.
4. Start the RTL-SDR witness capture (receive-only, bounded) on the test
   frequency as an independent record of the air exchange.
5. Pass criteria: sender reaches `TRANSFER COMPLETE`; receiver stores the card
   and its preview matches the sent card byte for byte (CRC32 of the stored
   record equals the sent CRC32).
6. Fail criteria: any `Transfer failed`, `STORE FAILED`, CRC mismatch or
   timeout. Record the frame log and stop; do not retry automatically.
7. Cleanup: stop both radios, verify TX is off, verify VFO and module lists
   match the pre-run snapshot, then release the lock.

## Limits

- Emulator and host tests do not establish RF behavior.
- The native FD6818B FIFO byte order is still unconfirmed on air. The receiver
  accepts either order, so a result must record which order was seen.
- UV-21 cannot take part in a full exchange; it can only listen passively.
- The Orange K6 transmit register sequence has only been proven on the B-chip.
