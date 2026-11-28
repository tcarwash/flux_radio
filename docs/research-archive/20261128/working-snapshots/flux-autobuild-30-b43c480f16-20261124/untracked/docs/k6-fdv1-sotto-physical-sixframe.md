# K6 FDV1 Sotto six-frame dummy-loaded physical experiment (Issue #30)

Class: **BOUNDED_TX**. No mic. No live duplex claim.

## Objective

One finite half-duplex transmission on a dummy load: **BEGIN + 4
encoded Sotto voice frames + END** (6 frames, 36 bytes, Sotto-1200 /
FDV1 at 40 ms per frame), then key down. An independent SDR scorer
checks the capture with exact six-frame CRC and ordering: valid only
when all six frames arrive with clean CRC, `msg_id 30`, `total == 6`,
BEGIN in slot 0, END in slot 5, in order. Reordered voice frames never
pass: the scorer compares against the fixed reviewed vector, never
against bytes reconstructed from the receiver.

## Fixed bounds (never relaxed)

- `--frequency-hz 433500000` only. Any other value is refused.
- `--max-tx-ms <= 1900`. Values above 1900 are refused, never clamped
  silently to pass. The firmware passes `min(request, 1900)` to
  `tx_on()`, and the core keys down at expiry and on module return, so
  TX stops within 1900 ms even if the host disconnects.
- FIFO initial fill runs before PA activation; no register-40 write
  occurs after PA activation.
- RX-only paths stay physically incapable of transmission; only the
  `fdv1_six_frame_probe` module (API level 3, armed manifest build)
  keys, inside Aura's TX band lock.

## Files

- [bench](../tools/k6_fdv1_six_frame_bench.py): offline build + scorer;
  inert by default. `--allow-tx` still fail-closes in this process with
  `PHYSICAL BLOCKED`; only the supervisor's fresh bounded one-shot
  `--run` manifest may run hardware.
- [test](../tests/test_k6_fdv1_six_frame_bench.py): the only offline
  test target the supervisor runs.
- [probe](../c/k6/mod/fdv1_six_frame_probe.c): firmware probe with
  FIFO staging pre-PA, fail-closed early returns, timed `tx_off()`
  cleanup on every way out, complete packed slot/VFO restore via
  `tune(home)`, and explicit postflight verification of `rx_hz()`.
  Unarmed builds (`FDV1_ARMED=0`, the default) report the plan and
  return 0 without keying.

## Supervisor stages (literal flags)

- `--preflight-only`: offline source/ABI/compiled check (frozen-source
  markers, API level 3, FIFO-before-PA order, no register-40 write
  after PA, compiled code hash). No radio contact.
- `--run --prefix ABS_PATH --dummy-load-confirmed
  --operator-lease-confirmed --queue-lease-acknowledged
  --frequency-hz 433500000 --max-tx-ms 1900`: one supervised hardware
  experiment on `/dev/ttyUSB0` with installed build
  `339e08a2b77c7679` API29, fresh module serial, live
  `module_capabilities()` cable-only check, empty temporary slot 30,
  SDR capture, full slot/VFO restore, and RF scoring from independent
  SDR evidence only (never synthetic fixtures; no PASS without SDR).
- `--verify-only --prefix ABS_PATH`: read-only exact packed
  module/VFO hashes, temporary slot 30 confirmed empty, and TX-off,
  no mutation or RF.

## Real RF session (firmware)

Three 64-byte packets at native 4800 baud on the audited
register-driven 33-word FIFO path (baud code `0xc194`, sacrificial
`0xA55A` guard word): `0xE2` BEGIN control, one `0xA9` L64 voice packet
carrying the 4 known voice frames, `0xE2` END control, all bound by one
public session tag. The probe stages all 99 words pre-PA, returns 99 on
success, dekeys on every path, restores registers/VFO, and verifies
`rx_hz()`. Level-24 `fsk_configured` is never used (1200/2400 only).
Firmware `FDV1_VOICE[24]` and `FDV1_TAG` must match the bench vector;
`--preflight-only` enforces this plus FIFO-before-PA order and no
register write past PA activation.

## Hardware blockers (supervisor-owned)

No radio, serial, SDR, or network access happens in this sandbox: `--run`
(one supervised dummy-loaded experiment on `/dev/ttyUSB0`, build
`339e08a2b77c7679` API29, empty slot 30, live cable-only check, RTL-SDR
capture with blind `find_frames`/`select_guarded` scoring) and
`--verify-only` can only execute under the physical supervisor. RF PASS
requires independent SDR evidence; missing or unqualified captures fail
closed and are never scored from synthetic fixtures.

No hardware success, mock output, or approval is claimed here: this
candidate is DATA until the supervisor tests, reviews, and runs the
physical manifest.
