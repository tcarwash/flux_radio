# Flux feature ideas — scoped implementation plan

This document expands the locally maintained `plan.md` without assuming an
unreleased feature is already done. Parent checklist entries stay open until
end-to-end acceptance gates pass. Research and host-only prototypes may be
marked complete independently. No hardware reflashes or transmissions were
performed during this work.

## 1. Optional IQ display and decoding in Radio Control

**Present state:** opt-in receive-only software-derived IQ exists in
`tools/k6_iq_capture.py`, with 6/8-bit representations, bounded 10-second
captures, loss/continuity accounting and NPZ/JSON output. The acquisition
owns an **exclusive cable session**, switches baud and restarts the radio
at the end of the session. It cannot be casually multiplexed with continuous
Radio Control screenshot/status polling or `rigctld`. IQ is neither a native
RF I/Q interface nor a calibrated exact-rate sampler.

**Stages:**

- [x] Inventory current IQ capture protocol, limits and cable exclusivity.
- [ ] Add capability detection and a separate opt-in, clearly labeled
  *receive-only capture* tab. When absent, explain exactly what to rebuild.
- [ ] Add a managed capture job: confirmation, bounded duration, exclusive
  serial ownership, pause screen polling, stop/cleanup verification and
  recoverable error/status states. Never silently stop an existing Hamlib
  server. Protect captures from leaking into the Git repository.
- [x] Render a mean-sample-rate-relative spectrum and waterfall from
  **verified** local IQ captures, with gap/drop/overload indicators and an
  explicit uncalibrated scale. Synthetic and browser request tests pass;
  actual GP0 capture calibration is still pending. See
  `docs/k6-catalog-iq-workflow-20261128.md`.
- [x] Choose first decoder: **narrowband FM** (confirmed 2026-11-28).
- [x] Implement a strictly offline NFM discriminator reference with measured
  sample-rate metadata, loss/CRC qualification gate, bounded WAV output,
  de-emphasis, file overwrite protection and synthetic tone regression.
  `tools/k6_iq_fm_decode.py` never opens serial or keys RF.
- [x] Integrate the verified offline NFM decoder, spectrum, waterfall and
  optional audio playback into a local Radio Control IQ panel; reject invalid
  captures rather than filling gaps. Synthetic/browser tests passed.
- [x] Implement a **default-disabled**, explicitly authorized live RX-only
  capture job behind `FLUX_CATALOG_IQ_LIVE_ENABLED=1`, with mutual exclusion
  against rigctld, local UI polling suspension, shared port locking, bounded
  request and owner-scoped results. Injection tests pass; the physical
  firmware, UART reset and GP0 path have **not** been bench-qualified.
- [ ] Validate a real live capture with a known RF tone, verify no TX and UART
  return, and re-enable normal LCD/rigctld workflow afterward. Do not mark
  capture hardware support or audio fidelity complete from emulator fixtures.
- [ ] Verify FM audio against a calibrated injected tone and a real off-air
  sample; do not advertise actual audio quality from synthetic IQ alone.
- [ ] Later add other decoders with independent validation; a waterfall does
  **not** imply successful protocol decode.

The first iteration is receive-only **NFM**. Because this is software-derived
GP0 IQ rather than a calibrated RF frontend, sample rate, IF response, carrier
center and frequency fidelity need more physical measurements; audio in the
presence of analog-FM noise need not be silent.

## 2. Memory categories

**Stage 1: browser/catalog organization — implemented and tested.**

- [x] Optional per-channel Category editor, list of existing categories and
  category-filtered view. Default is Uncategorized. Prebuilt packs are tagged
  by pack name; discovered repeaters use Repeaters.
- [x] Preserve labels on unchanged channel identities during a radio reread,
  without modifying the actual channel data returned from the radio.
- [x] Round-trip categories in the existing `.fluxmem` v1 JSON pack using an
  **optional** Category key. Existing packs and older readers remain usable;
  older readers may discard labels. CHIRP CSV retains its original field set.
- [x] Ensure Category is explicitly stripped from radio write requests.
  Category labels have no RF/radio memory side effects.

**Stage 2: on-radio groups — not implemented.**

- [x] Decide: categories should be available **on the radio**, initially as
  named memory browsing groups with opt-in scan-group filtering, as well as in
  the Catalog (confirmed 2026-11-28).
- [x] Prototype a versioned, CRC-checked metadata object outside the existing
  32-byte channel record, keyed to original raw slot fingerprints. Model
  category browsing, navigation, scan candidates, deleted/replaced channels,
  and corrupt/unknown metadata in `sim/k6emu/memory_groups.py`.
- [ ] Reserve a verified noncolliding KUL2 object ID and implement copy-on-write
  category metadata installation/reading. Do not overwrite an existing user
  object, old memories or firmware/system pages.
- [ ] Integrate a native memory/category selector with fallback to All and
  bounded scan filtering. Include channel rename, deletion, move, import and
  firmware rollback cases. Old firmware must ignore the extra object safely.
- [ ] Simulate combined firmware and measure flash/RAM/stack impact. Hardware
  test physical controls, scan, power-cycle persistence and backup/recovery;
  only then mark the parent categories task complete.

The simulated metadata currently supports one category per memory slot,
up to 32 named categories. The SPI object ID and firmware ABI are **not yet
assigned**; this reference codec is not a deployed radio storage format.

## 3. Standby / automatic power-off (APO) / integrations

**State:** requires an explicit firmware power-policy contract and measured
sleep/wakeup behavior. Avoid changing power flags opportunistically because
this affects PTT, RX, live serial, queued modules and device recovery.

- [ ] Map existing screen/backlight/standby and receive lifecycle, external
  power/battery state, LED service, key/PTT interrupts and live serial wake.
- [ ] Define user-selectable inactivity settings (Off, 5/15/30/60 min as
  *proposal*, not yet a UI promise), plus wake sources and display-only
  standby vs deeper sleep/actual power-off.
- [ ] Coordinate idle deferral when an active module, serial transaction,
  rigctld session or TX requires the radio. A stop/deferred decision must be
  explicit, not a watchdog reset or dropped activity.
- [x] Implement a display-only, no-RF fake-clock idle policy core with
  Off/5/15/30/60-minute choices, 30-second DIM, wake restrictions, wrap-safe
  time, power restore and busy flags for module/PTT/TX/serial/rigctld/packet/
  IQ/install. Host C and Cortex-M0 tests pass; no user settings or actual
  firmware power management has been changed. See
  `docs/k6-shared-mailbox-notifications-standby-20261128.md`.
- [ ] Integrate display-only standby into host VFO/menu, wire the real physical
  activity/wake sources, pass linked RAM0/size gate, then measure current,
  response time and safety on hardware before any APO power-off path.

## 4. LED control / notifications / common radio mailbox

**State:** LED breathing exists as a visual service, but a shared radio-wide
message mailbox and cross-module notification ABI are not established. The
mailbox must include *system notifications with explicit, safe user actions*,
not just text messages. Modem-to-modem and KISS host handoff need the same
bounded cross-module staging and arbitration, rather than separate mailboxes.

- [ ] Specify a small typed native API that can **publish**, **enumerate** and
  **acknowledge** notifications. Separate generic system events, modem-directed
  messages and user inbox items, retaining source identity/callsign without
  trusting arbitrary module text as a command.
- [ ] Design bounded RAM queue, optional user-SPI persistence, sequence IDs,
  loss reporting, age/expiry, dedupe and quota per module. No automatic TX or
  untrusted module execution from a received message.
- [ ] Define an explicit allowlist of **actions** for notifications (e.g.
  open message, recheck an operation, acknowledge); actions require a local
  user gesture and authorization, and never embed or execute instructions
  supplied by a modem or over-the-air message.
- [ ] Define LED priority/arbitration policy for power/TX, normal breathing,
  unacknowledged message and error alerts. Avoid LED ownership conflicts
  between loaded modules and resident firmware.
- [x] Build a host-owned pure-C shared-services prototype around the
  existing API27 packet mailbox, typed four-notification shelf, source quotas,
  sequence/nonce dedupe, TTL expiry, copied enumeration and gesture-gated
  action intents; implement LED animation priority TX/battery/error/unread/
  breathe. RX packet backpressure and notification loss reported separately.
  Host and M0 tests pass. **No resident ABI, allocation or module/UI wiring**;
  the 240-byte notification shelf needs a RAM0/SPI budget review before use.
  See `docs/k6-shared-mailbox-notifications-standby-20261128.md`.
- [x] Build a *simulator-only*, 2,952-byte API6 M0 inbox viewer exercising
  real 128x64 LCD/keypad rendering, synthetic system/direct messages, and
  key-driven ACK/OPEN/RECHECK/DISMISS intents. Five emulator tests verify
  denied actions and no TX. The host service and real messages are not yet
  connected. `docs/k6-shared-mailbox-notifications-standby-20261128.md`.
- [x] Build a trusted host-event reason bridge and actual packet-mailbox
  result/RX-full observation (fixed messages, session dedupe, no command
  execution), and a conservative SRAM0 linked-ELF gate. The current ELF has
  356 bytes free; the full 976-byte service is refused (−620 projected).
  See `docs/k6-shared-host-event-gate-20261128.md`. Not bound into firmware.
- [x] Prototype optional KUL2-backed inbox snapshot codec (FIN1: 16–136
  plaintext bytes, CRC32, only user inbox entries, opt-in required, no fixed
  logical object ID), with freestanding C codec, read-only consent-gated Python
  decoder, and fault-injected recovery via the real KUL2 allocator. No SPI
  writes or object-ID assignment were performed. Details in
  `docs/k6-inbox-kul2-snapshot-20261128.md`.
- [x] Reserve source-level KUL2 logical ID 240 for FIN1, add typed
  consent/exclusive-access storage adapter with collision refusal, identical
  write suppression, logical removal and offline backup preflight. Actual
  radio occupancy and RAM/stack integration remain unverified. See
  `docs/k6-inbox-storage-ownership-20261128.md`.
- [x] Link actual 976-byte C shared-service object in main SRAM in an
  isolated stack-mode firmware probe; wire real battery polling to a
  debounced trusted notice. RAM0 remains 356 bytes free, arena 11776,
  stack reservation 5244; full-board simulation verified one LOW BATTERY
  record and 2676 bytes remaining stack paint on the tested idle path.
  API27 dispatch, UI, LED, persistence and worst-case stack qualification
  remain open. See `docs/k6-shared-resident-probe-20261128.md`.
- [ ] Expose read/acknowledge controls in actual K6 UI and Catalog using
  host-owned snapshots and local authorization, then prove cross-module
  lifecycle, persistence/privacy and reset semantics before bench qualification.

## 5. More modems, discovery, integration as operating modes

**Present evidence:** `c/k6/mod/k6_mode_registry.h`,
`firmware/k6-aura/apply-mode-registry.py` and
`sim/k6emu/vfo_modes.py` establish experimental discovery and a simulated
resident RX-only lifecycle. A matched optional API26 mode-info registry was
researched, but old firmware images reuse extension slots differently.
Installed modules also share one arena, so a foreground module cannot be
silently nested as a VFO mode. This is not a stable v1 on-radio mode manager.

- [x] Inventory the existing mode registry, VFO lifecycle contracts and KISS
  mode descriptor restrictions.
- [ ] Establish a versioned **data-only** descriptor for installed mode
  discovery with stable ID, RX/TX/voice capabilities, memory budget, API
  version, and collision/duplicate handling. Reject unknown extension slots
  rather than guessing compatibility from API number alone.
- [ ] Implement native-menu VFO selection and bounded cooperative callbacks
  (activate, RX tick, suspend, resume, deactivate), with one controlled arena
  owner; fallback cleanly to native receive after failure or module removal.
- [ ] Add additional packet/voice/receive-only providers one at a time,
  verifying required firmware services, DSP fidelity and actual RF safety.
  Discovering a modem does **not** imply it can be selected or transmit.
- [ ] Pass simulator/ARM lifecycle, RX handoff, dual-watch, cable conflicts,
  Base/Data size/RAM gates and physical RX tests before TX qualification.

See `docs/k6-vfo-mode-modules.md` and `docs/k6-kiss-multimode.md`.

## 6. Full KISS TNC plus companion, keyboard chat, CW/CWF keyer

**Present evidence:** `c/k6/mod/fluxtnc.c`, `tools/k6_kiss_tnc.py`,
`docs/k6-flux-kiss-tnc.md` and `docs/k6-kiss-multimode.md` already cover a
limited host bridge, an extension-mode registry, an APRS-1200 **TX** backend
and bounded KISS parsing. The TNC uses the cable exclusively while running.
AX.25/other-modem receive and generic packet handoff are **not** ready for a
reliable bidirectional chat claim. Voice-only modem modes must not be
advertised as packet-capable.

- [x] Inventory the existing KISS frame/port/mode contract, host CLI/TCP
  bridge, and the single-foreground-arena limitation.
- [ ] Define a shared message envelope and capability-checked mode adapter:
  message ID, source/destination, data length, charset, timestamps, sequence,
  acknowledgements, retries and loss/error display. Do **not** require
  every modem to use AX.25 internally; KISS is one host-facing adapter.
- [ ] Build an opt-in companion chat UI (one program per radio, first on
  localhost). The user explicitly chooses the provider/mode; show TX/RX
  readiness, channel/frequency, queue status, retries, received text, and
  errors. Never transmit just because a message was typed or mode discovered.
- [ ] Stage cross-module transfers through the bounded shared mailbox from
  item 4, with verified TNC suspend/provider activate/cleanup/TNC resume and
  clear ownership of the serial device. No nested foreground native calls.
- [ ] Add CW/CWF keyboard-keyer adapter using the existing tested envelope,
  configurable WPM/spacing and host TX authorization. Simulate timing,
  prosigns, abort, watchdog and RF-off restoration before dummy-load tests.
- [ ] Verify **two-way** offline/virtual-link text delivery with independent
  send/receive implementations, then attended two-radio/dummy-load bench
  tests with explicit PTT and band limits. KISS socket availability alone is
  not a proven working duplex modem.

See `docs/k6-kiss-multimode.md` and `docs/k6-vfo-mode-modules.md`.

## 7. Quick hits from the active local backlog (2026-11-28)

- [x] Add a discoverable **Radio buttons & shortcuts** page to the Catalog,
  grounded in the current core help cards, EXPLORE and SURF mappings. Link
  from Radio Control and the getting-started guide. Explain that module key
  mappings and older firmware may differ, and VFO handoff is not TX consent.
- [x] In SURF, a **held A/B** hands the chosen center frequency to VFO B even
  if it is a quiet simplex channel, while preserving the existing short-press
  behavior and fail-closed host authorization. Add small in-band edge caps to
  the scan waterfall without altering repeater dots or frequency-axis ticks.
  Verify on the emulated Cortex-M0, including a rejected handoff. The full
  SURF suite has four already-failing historical assertions on both untouched
  main (39 passed, 4 failed) and the modified branch (41 passed, 4 failed);
  the new targeted edge/handoff tests pass. Those unrelated baseline failures
  remain open for a separate investigation.
- [x] Stop Radio Control's status/notification messages from shifting the
  keypad and LCD around. Reserve fixed height for the busy strip and error
  area and stable aspect ratio for the LCD frame; verify browser state with
  Node UI fixture and HTML/CSS layout assertions.

The local `plan.md` remains **unordered and actively edited**; this section
tracks independent verified subtasks, not an imposed implementation order.

## Priorities and acceptance

First low-risk user-visible step: **browser memory categories** (complete),
followed by optional IQ capture presentation (requires exclusive session work),
then standby policy and native mailbox/provider ABI as a coordinated firmware
stage. Generic mode discovery, KISS companion chat and CW/CWF keying should
reuse that provider ABI, not each invent a competing foreground scheduler.
The current plan intentionally does **not** promise a firmware flash or on-air
radio test, and does not consume size-critical resident code until protocol
and simulated acceptance gates are established. The precise priorities can
change as the user adds items to their local `plan.md`.

## SURF optional compact waterfall (2026-11-28)

- [x] Prototype 21 completed-sweep history rows at 2 bits per each of 63
  frequency bins. A row is 16 bytes, so 336 bytes of scratch RAM retain
  intensity across the visible axis with no firmware, SPI or native radio ABI
  changes. A short press of **2** switches between the existing spectrum bars
  and the waterfall, retaining receiver mode and selected frequency.
- [x] Clear history on any center retune, band change or zoom. Interrupted
  sweeps are never appended. The current frequency marker, band boundaries,
  saved station dots and axis survive in both views. Emulator LCD-pixel tests
  verify toggle, frequency invalidation and bargraph restoration; module
  budget checks pass with a conservative 912-byte spare estimate.
- [ ] Rebuild/install the module on physical K6 and inspect readability,
  sweep progression, memory use, key responsiveness and restoration, including
  long A/B and the old normal bar view. This remains an experimental option,
  not an IQ waterfall or an RF calibrated display.

## Single-VFO UX / optional second-pane integration (design, not implemented)

The new local idea proposes replacing the familiar VFO B *visual pane* with
optional module-backed surfaces (SURF, waterfall, inbox) while retaining a
single primary tuning view. This is substantially different from using a
module as the entire screen: the current A/B long-press handoff explicitly
activates VFO B and the native radio has two saved side configurations.

**Safe staged approach:** keep both saved VFO state records, transmit limits,
memory recall semantics and module API unchanged initially. Add a
**presentation-level secondary pane** with states such as VFO details / SURF
preview / messages. Native VFO B remains addressable for existing workflows;
users must choose a new default single-VFO layout rather than accidentally
losing B's settings. The module pane should initially be a bounded,
receive-only cooperative provider or host-owned snapshot rather than nested
exclusive module execution. PTT and RX ownership remain solely with the host.

**Open design decisions before native work:** how A/B and long-A/B behave when
B's view is hidden, how shared memory selection and alternate VFO frequency
are accessed, which receiver continues monitoring while SURF owns scanning,
and whether the inbox is an independent page or a read-only secondary pane.
Native VFO data migration, recovery UI and bench verification are explicitly
out of scope for this checkpoint. Preserve the dual-VFO path until the
replacement is demonstrably reversible.

## Optional RTL-SDR Catalog receiver (2026-11-28)

- [x] Add a separate, opt-in **Device settings** RTL-SDR selector (session vs
  remembered) and explicitly requested read-only USB enumeration. No tuner
  opening or automatic polling. Existing K6 serial settings remain intact.
  Mocked native-library and browser security tests pass. See
  `docs/k6-catalog-rtlsdr-device-design-20261128.md`.
- [x] Add an explicitly requested **short receive-only I/Q capture**
  (128/256/512 ms, max 1 MiB) in local Catalog Device settings, with a
  cross-process per-serial POSIX lease, session+USB-serial identity checks,
  driver timeout/cleanup, download or uncached summary, and no server IQ
  persistence. Fake SDR and Flask tests pass without opening a device.
  See `docs/k6-catalog-rtlsdr-short-capture-20261128.md`.
- [ ] Verify receiver capture on real hardware and coordinate the lease
  with Sotto Monitor/other SDR clients that do not use the Catalog lock;
  characterize USB device changes, RF metadata and shutdown under stress.
- [x] Build a passive, bounded CardLink **post-demodulation frame layer**:
  16-byte magic/CRC, FD6818B word-endianness tolerance, stop-and-wait
  receive sequencing, <=2800-byte PXK6 reassembly and record validation.
  Real C frame/CRC parity and 11 offline tests pass; no RF or K6 access.
  See `docs/k6-cardlink-receive-frame-layer-20261128.md`.
- [ ] Decode CardLink and optional transmitted screen captures from real RF,
  starting with an RTL-SDR FSK demodulator for the already-demodulated
  frame layer. SDR hardware alone cannot transmit and cannot read a radio
  LCD that was not sent over the air. Keep all K6 TX actions authorized.
- [ ] Implement inbox sync/dedup with explicit privacy and activity control.
- [ ] Bench-qualify RTL receiving and CardLink interoperability before closing
  the parent feature.

## Radio Arcade turn-protocol foundation (2026-11-28)

- [x] Implement a transport-neutral 35-byte packet envelope with game/session
  IDs, directed station IDs, turn counter, CRC16 and state-consistency tag.
  Python and portable C encoders match on golden vectors; no host RF routines
  are exposed. See `docs/k6-radio-arcade-transport-20261128.md`.
- [x] Simulate a full two-peer Nim game through a virtual packet queue, including
  lost ACKs, identical retransmission, replay, corrupted wire data and denial
  of unsupported modem providers. Not an RF or Cortex-M0 game UI test.
- [x] Build a playable, no-RF API6 hot-seat Nim module for the Cortex-M0.
  Full key-controlled game, illegal move refusal, restart, LCD redraw and
  no-transmit assertions passed in 5 emulated module tests. Package for
  optional Catalog installation; hardware testing remains open.
- [ ] Add host-managed, qualified bidirectional packet RX/TX integrations and
  separate RF virtual-channel tests.
- [x] Exchange five full Nim turns and ACKs across compiled M0 native-FSK
  TX fixture, noisy sampled virtual IQ, compiled M0 RX fixture, and CRC-checked
  application state. Added deterministic loss/corruption/clock/offset tests and
  30-trial C/N offset sweep. See `docs/k6-radio-arcade-virtual-fsk-20261128.md`.
  Does not prove physical RF or an installed modem.
- [x] Implement and cross-test the portable M0 Nim application-state machine:
  Python/C exact state-tag parity, duplicate ACK/replay, in-place scratch reuse,
  and two C game endpoints playing through the compiled virtual FSK/IQ path.
  See `docs/k6-radio-arcade-nim-c-state-20261128.md`.
- [ ] Implement the host-managed bidirectional packet service and integrate
  an on-radio multiplayer UI; test overlapping bursts and RF ownership.
- [ ] Validate real over-the-air turn exchange on reviewed hardware workflow.
  Existing Groundwave's legacy FFSK RF path must stay disabled.
