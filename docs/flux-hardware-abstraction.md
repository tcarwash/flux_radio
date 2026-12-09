# Flux hardware abstraction — enforceable userland boundary

**Checkpoint: 2026-12-09.** SURF was a pilot, not the target architecture.
The goal remains ONE Flux module source/userland for every supported radio
and separate hardware backends, native compilers, loaders and display/audio
devices. We are not yet fully abstracted across all Flux modules.

## Layering and the receiver implementation

```text
modules/portable/*             App logic; report, semantic RX operations, view
        |
c/common/flux_module_rx.h      Source-only target backend selection
        |
c/common/flux_rx_hal.h         Opaque, typed receiver operations:
        |                     device identity (optional)
        |                     RSSI estimate in dBm
        |                     optional chip diagnostics and validity
        |                     permitted tuning ranges, tune, wait
        |
        +--- c/k6/flux_k6_rx_backend.h
        |         |
        |         +-- c/backends/bk48xx_rx_backend.h (register mapping)
        |
        +--- radios/uv21-reference/flux_uv21_rx_backend.h
                  |
                  +-- c/backends/bk48xx_rx_backend.h (register mapping)
        |
K6M ABI1 / U2M ABI2 native radio prefix, firmware RF driver
```

The K6 FD6818/B and the UV-21 currently use a compatible BK48xx-style
RX register transport. We share that *chip driver* because it is
actually compatible, not because every future radio must expose FD
registers. A different receiver backend can supply the same HAL
operations with different hardware, as demonstrated by a fake radio
that has no register interface whatsoever.

The core algorithms in `c/common/flux_rxmap_core.h` and
`c/common/flux_rf_limits_core.h` no longer include `radio_api.h`,
reference chip registers, inspect target ABIs or tune through an
untyped function table. They receive `const flux_rx_hal_t *` and use
only typed services. The original K6 RX MAP and RF Limits modules
also call these same shared algorithms; they retain their native K6 UI,
parameter blocks and full historical RF range/telemetry semantics.

Both portable applications and backend adapters are capability-checked:
- `signal_dbm` is a receiver **RSSI estimate**, not calibrated power,
  front-end sensitivity or evidence of signal modulation.
- `status_diagnostic` is a raw **backend-specific** status word, not
  a generic PLL-lock indication. RF Limits calls
  `diagnostics_valid` and refuses the survey if the observed chip is
  not one of the known compatible models. RX MAP may still survey
  normally when chip identity is missing, as its established K6 behavior
  requires; it does **not** claim meaningful chip diagnostics.
- `noise_diagnostic` is an optional chipset-specific observation.
- `supports_hz` is a hardware *tuning permission* supplied by the
  target backend, **not** a performance guarantee. The K6 laboratory
  backend retains the previously explored 1–1298 MHz tuning window;
  UV-21 permits only the three known conservative receive regions
  108–173.97, 220–259.97, and 400–519.97 MHz. RX MAP preflights
  **all frequencies before the first RF tune**; invalid span, 32-bit
  overflow, or a missing service returns an error without tuning.
  Application-specific scan policies can narrow these ranges further.
- All U2M and K6M signatures, native ABI field order and signed-loader
  admission remain unchanged. U2M API level 2's optional LCD/key
  services are orthogonal to the RF HAL.

## A build-time rule, not just a coding convention

`tools/flux_module_portable.py` now validates the declared
`required_hal_services` for each portable module against the selected
target's `rx_hal_services` in `radios/profiles/targets.json`.
Portable admission rejects direct `fd_read`, `fd_write`, raw
`->tune()`, TX calls, target-only RF headers, board macros and
obvious MMIO addresses. These checks happen **before native code is
staged**, and the unsigned build receipt lists semantic dependencies.

The static source guard is not a C parser or a security sandbox. Review
included shared helpers and backend code carefully. A native fake
receiver plus K6 and UV-21 backend test provides behavioral evidence:
same K6 RX MAP quick/full sampling and RF Limits algorithms, injected
RF callbacks, proper cancellation, safe tuning ranges, overflow
preflight, and explicit separation of signal and chip diagnostics.
Production emulator regressions cover K6M1 and U2M2 execution.

## Snapshot / remaining work

The current portable catalog has **three** source-portable modules:
RX Status, RX Survey (short RX MAP acquisition subset), and RF Limits
(conservative survey subset). The curated K6 inventory has **33**
user-facing modules plus **123** extra experimental source variants
(156 total C sources). Most are not yet portable.

The next HAL domains are independent, capability-gated services; do
not force unproven functions into the K6M/U2M signed table:

| Domain | Needed abstraction | Representative modules |
|---|---|---|
| Rich display and input | draw surfaces/scene, palette, actions, events, icons, scoped frame lease | EXPLORE, SURF, games, Designer |
| Receive audio | bounded PCM/AF samples, timing, squelch, gain, pause/cancel | APRS, CW, SAME, voice reception |
| IF/IQ and timed samples | sample format/rate, timestamp quality, RF bandwidth, shared buffers | FT8, WSPR, DMR, POCSAG, AIS |
| Packet/FSK | packet detector, RX FIFO, timestamp/CRC, framing, optional TX service | Data, Card Link, APRS |
| Persistent storage | transactional named records and catalog, wear/bounds gates | Repeaters, profiles, inbox/cards |
| Clock | monotonic deadline, wallclock provenance, GPS discipline | Alarms, GPS sync, scheduled scanning |
| Audio output | tones, waveform output, speaker ownership/mixer | MIDI, games, alerts |
| Transmit | discovery of supported ranges/power, PTT, TX mode, safety/restore/ID policy | CW, APRS beacon, packet TX |
| Diagnostics | typed sensors, chip-specific add-ons with availability flags | RF Limits, IF/clock probes |

Prefer an append-only **versioned optional capability** behind each
target's adapter and tests, not additions to a supposedly uniform
binary structure that old firmware cannot supply. Source portability
does not imply K6M binaries can execute on U2M or that UV-21 has K6's
GP0/DMA sample path, flash journal or TX calibration.

Review the detailed per-module blockers in
`docs/flux-uv21-module-coverage.md`; update that ledger whenever a
real backing service becomes available. **No radio flashed in this
checkpoint** and no unsigned modules were marked physically installable.


## Timed input and CW userland extraction (December 9, 2026)

The receive HAL above remains the frequency/RSSI control service.
**Receive audio is a separate capability**, not implied by a valid
receiver, an RSSI estimate, or an enabled speaker amplifier.

The second contract is `c/common/flux_timed_rx_hal.h`, with explicitly
typed AF S16, 1-bit IF, I/Q S16, and asynchronous tone-gate inputs.
It distinguishes host polling, estimated sample clocks, counters and
disciplined clocks, and carries discontinuity, overrun, synthetic-data
and uncertain-time flags. The contract can be tested with fake producers
but **there is no module-accessible UV-21 PCM/IF/ARX backend yet**.

The first real semantic source is
`c/k6/flux_k6_tone_backend.h`: the FD6818 K6 CW LISTEN
16-tone detector configuration/REG0B polling is isolated from the
module's CW decoding. It produces timed tone-gate events with
`HOST_POLL_MS` timestamps and uncertainty flagged. The original CW
listener consumes the events without reading direct FD registers;
the unchanged K6 host restores receiver setup when the module exits.
K6 CPU-emulator tests replay earlier recorded real CW ID events to
verify decoding timing and call confirmation.

The Morse ID decoder is now pure shared source in
`c/common/flux_cwid.h/.c`, with compatibility includes at
`c/k6/cwid.h/.c` preserving original K6 module build and base
interfaces. A **synthetic** shared CW codec test executes under both
native K6M and linked UV-21 U2M emulators, without RF activity.

`radios/profiles/targets.json` advertises only
`tone-gate-poll` for the field-tested K6 FD6818B; the original
FD6818 remains source-compatible but physically unqualified, and
UV-21/UV-380 have **no** verified timed RX
inputs for UV-21 or UV-380. `tools/flux_module_portable.py`
now checks optional `required_timed_rx_services` before compilation
and refuses the missing capability. This cannot by itself qualify a
live APRS/FT8/DMR/AIS/CW capture module. Full evidence is in
`docs/flux-timed-receive.md`.

### UV-21 observational evidence is not an audio backend

The experimental `rxp` UART snapshot is a deliberately separate
*diagnostic* (`c/common/flux_acquisition_evidence.h`,
`radios/uv21-reference/flux_rx_probe_uart.h`) and cannot satisfy any
`required_timed_rx_services` declaration. It compares uncalibrated
PA0 VOX/ADC0 readings, raw BK4829 REG6F/REG0B and RSSI with bounded
counts and no transmit, speaker toggling or RF retune. The radio still
advertises **zero** live timed sample inputs; see
`docs/flux-uv21-acquisition-evidence.md`. A synthetic emulator ADC
value cannot establish an electrical receive-audio connection.
