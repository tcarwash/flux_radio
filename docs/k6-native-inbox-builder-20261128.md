# Native Inbox: clean FD6818B builder integration and real host events

**Date:** November 28, 2026. **Status:** opt-in, offline-built and
full-board simulated, **not qualified for radio flashing**.

This checkpoint converts the earlier one-off C/Rust native inbox overlay into
an explicit option in `firmware/k6-aura/build-fd6818b.sh`. The full builder
starts from the pinned upstream Aura source, builds the local K6 C archive,
applies all existing Base/Designer/Data/Scan/serial overlays, installs exactly
one C-owned notification resident and native inbox, stabilizes flash-size
metadata, and runs a fail-closed ELF/image gate. The normal opt-out image
does not link any of the new resident functions or native screen.

## Selection

Build with **`K6_NATIVE_INBOX=1`** and the following prerequisites:

- `K6_DESIGNER_SERVICE=1`, `K6_INBOX_HEADROOM=1`,
  `K6_MODE_REGISTRY=1`, `K6_PACKET_MAILBOX=1`;
- `K6_RAM0=stack`, `K6_FONT_SUBSET=1`, `K6_NATIVE_FM=0`;
- `K6_OTA_SERVICE=0` and the Sotto resource/TX/mic flags **off**.

The builder rejects malformed values and missing dependencies *before*
changing generated firmware or building the C library. The normal/default
value is **`K6_NATIVE_INBOX=0`**. The flag is not enabled in stock packs.

The builder invokes `firmware/k6-aura/apply-native-inbox-build.py` just
after `tools/k6_build.sh` has generated the Cortex-M0 C archive. This
installer adds opt-in-gated main-loop hooks, the VFO unread marker,
the local-key inbox screen and three private C-native helpers. It compiles
`k6_shared_resident_probe.c`, `k6_shared_vfo_readout.c` and
`k6_native_inbox_host.c` into the existing archive, checks there is
exactly one of each, and reuses the original API27 Rust/C mailbox
prefix. It is idempotent for those overlays and does **not** grant
KUL2 read permissions or export a new module callback.

The final `tools/k6_native_inbox_link_gate.py` requires all seven
native/resident symbols, one 976-byte C resident, all six API27
callbacks, the existing arena/RAM0/stack limits, and at least **512
bytes** MCU flash free. A plain successful Rust link is not sufficient.

**Operational note:** the base Aura generator has earlier source-anchor
overlays that are not safe to rerun in place without resetting the
*generated* checkout. Use a fresh pinned source checkout, or the existing
`K6_AURA_RESET_GENERATED=1` option only when its separately generated
checkout can be reset. The script never resets the main Flux Git worktree.

## Reproduction and selected image

For this verification, a separate pinned, detached Aura checkout and a
local copy of the existing Sotto source submodule were used. No hardware
was attached to any of the build/test commands. The fully reproducible
lab recipe (with strict path guards) is
`tools/k6_native_inbox_builder_lab.sh`; it invokes the normal builder
with the selected live-serial, remote UI, packed KUL2, Designer, Scan,
Data, reduced-font and headroom flags.

The selected image is stored on `tyler-ldesktop` at:

`/storage5/dev/flux-inbox-builder-20261128/.local/inbox-build/flux-native-inbox-sim.bin`

| Linked property | Value |
|---|---:|
| MCU application limit | 122,880 bytes |
| **Actual normal-builder image** | **121,864 bytes** |
| **Remaining flash** | **1,016 bytes** |
| C-owned API27+notification resident | 976 bytes |
| API27 callbacks | 6, unchanged |
| Module arena | 11,776 bytes |
| RAM0 free | 356 bytes |
| Reserved main stack | 5,240 bytes |
| Main-stack margin sampled during six module scenarios | 2,624 bytes |
| Main-stack margin sampled during virtual cable | 2,952 bytes |

The earlier hand-assembled inbox proof was 121,648 bytes; this clean
builder image adds 216 bytes, including the true failed-packet event hook
and generated branding/metadata differences. **Do not infer hardware
stack/interrupt safety solely from these simulated margins.**

The build has a SHA-256 alongside the binary and a generated
`native-inbox-link-gate.json`. No module private key was used: this
is a cable-only CRC32 emulator test image, not a signed firmware release.

## Two trusted event sources

The existing LOW BATTERY event remains based on the radio's own
calibrated battery bars, sampled every 500 ms; three consecutive low
samples are required and one episode generates one notification. It is
not emitted from a module, RF text or a serial request.

The newly connected **MODEM UNAVAILABLE** event is published only
after the main loop observes an actual failed or non-sent *completed*
API27 TX descriptor in the C-owned packet bus. The native adapter polls
once every 100 ms, checks the resident generation and result, and
publishes the existing host-only numeric `K6HE_MODEM_FAILED` reason.
Repeated checks for the same generation do not reawaken an ACKed
notice. A successfully completed TX with `K6MB_TX_SENT` does not
create an error. The native adapter never retries a packet, keys PTT,
uses unvalidated display text or writes SPI.

This is **not** yet a generic provider notification pipeline; not all
actual packet paths may enter the C-owned API27 completion state, and
a short-lived failed state can still be missed between scheduled polls.
Do not claim this captures every radio/modem error.

## Verification on the compiled image

- The real emulated keyboard path enters INBOX, reads the resident
  low-battery event without marking it read, ACKs 1/1 to 1/0,
  dismisses 1/0 to 0/0, exits to VFO and leaves SPI untouched.
- A separate compiled full-board test writes only the *trusted resident
  packet-result fields* in simulated RAM0 to model one failed API27
  generation, a repeated poll, a successful generation and a rejected
  completion. The host publishes one `MODEM UNAVAILABLE` notice
  for each failed generation and none for the successful result.
- All six native API27/host/KISS/AFSK/serial-stress module scenarios
  passed, retaining the resident mailbox and its sampled stack margin.
- Virtual V5 serial cable installation of a 252-byte, five-chunk
  module and byte-for-byte readback passed, with Designer capability.
- VFO unread indicator passed pixel-level healthy/low-battery scenarios.
- Related test suite: **208 passed, 5 skipped**, including malformed
  native notices, local gesture/sequence validation, signed-callback
  boundaries, native C packet-failure dedupe and opt-out preflight.
- The normal builder ran from a genuinely clean pinned Aura checkout,
  produced the image and signed checksum, passed its RAM0 audit, its
  flash metadata stabilization, and the strict native link gate.

The pure-C host-unit test deliberately sets API27 failure/success
states; the compiled full-board injection also occurs in emulated RAM,
so this is *not* an RF transmission or actual failed external modem
experiment. The tests also do not establish encrypted message storage.

## Security and deferred items

Only local hardware-key events call ACK or DISMISS. The modem C API27
callback table remains unchanged; native INBOX copies a bounded validated
notice and does not share message text via serial or Catalog. There is
no SPI persistence, no new Designer lease, no OPEN/RECHECK command
execution, no LED reallocation, and no automatic sleep or hard power-off.

**Native K6 modules are not sandboxed** and the C symbols are not an
enforceable security boundary against malicious signed native code.
Private directed messages should not be exposed through Catalog
without explicit local authentication and a stronger design for
trusted module provenance.

Next: real-radio (dummy-load, radio TX watchdog and timing)
qualification on a signed, recoverable image; actual provider provenance;
opt-in/private SPI persistence; native LED arbitration; Catalog
privacy-aware browse/ACK controls. None were flashed or changed in
this checkpoint. Sotto/API28–31 remain untouched.
