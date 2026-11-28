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
- [ ] Render measured-time spectrum and waterfall from **verified** captures,
  with sample/drop/overload indicators; do not interpolate missing samples,
  invent precise sample clock, or imply calibrated signal levels.
- [ ] Define explicit decoder plug-ins (e.g. FM, FSK, CW) with confidence and
  protocol-specific validations. Displaying spectrum does **not** establish
  decoded content. Verify with emulator fixtures then radio bench samples.

**Question before committing a decoder ABI:** which first decoder is most
important (FM monitor, CW, FSK/packet, or something else)?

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

- [ ] Decide whether categories are browser labels, actual radio scan banks,
  selectable memory views, or both. The choice affects channel-bank layout,
  SPI migration, in-radio edit UI and consistency with CHIRP's bank model.
- [ ] Design a separate metadata directory (prefer user SPI, never steal bits
  from existing channel records). Define stable channel identity, rename,
  deletion, channel moves and migration from older memories.
- [ ] Simulate and hardware-test category navigation, scanning and persistence.

**Question:** Should categories eventually be selectable **on the radio** for
scan/memory navigation, or remain an organizational feature in the Catalog?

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
- [ ] Build emulator/fake-clock tests for idle, wake, power restore and
  cable contention; then measure current and recovery on physical hardware.

## 4. LED control / notifications / common radio mailbox

**State:** LED breathing exists as a visual service, but a shared radio-wide
message mailbox and cross-module notification ABI are not established.

- [ ] Specify a small typed native API that can **publish**, **enumerate** and
  **acknowledge** notifications. Separate generic system events, modem-directed
  messages and user inbox items, retaining source identity/callsign without
  trusting arbitrary module text as a command.
- [ ] Design bounded RAM queue, optional user-SPI persistence, sequence IDs,
  loss reporting, age/expiry, dedupe and quota per module. No automatic TX or
  untrusted module execution from a received message.
- [ ] Define LED priority/arbitration policy for power/TX, normal breathing,
  unacknowledged message and error alerts. Avoid LED ownership conflicts
  between loaded modules and resident firmware.
- [ ] Expose read/acknowledge controls in both K6 UI and the Catalog without
  pulling every modem's UI into resident flash. Validate across multiple
  cooperative modules and emulator reset/restart cases.

## Priorities and acceptance

First low-risk user-visible step: **browser memory categories** (complete),
followed by optional IQ capture presentation (requires exclusive session work),
then standby policy and native mailbox ABI as a coordinated firmware design.
The current plan intentionally does **not** promise a firmware flash or on-air
radio test, and does not consume size-critical resident code until protocol
and simulated acceptance gates are established. The precise priorities can
change as the user adds items to their local `plan.md`.
