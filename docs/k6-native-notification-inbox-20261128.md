# Native on-radio notification inbox: emulated end-to-end checkpoint

**Follow-on:** The native inbox can now be built by the opt-in standard
FD6818B builder with a C-owned packet-failure event source and strict
post-link gate. See
`docs/k6-native-inbox-builder-20261128.md`. The measurements below
remain the original hand-assembled prototype checkpoint, not the
new 121,864-byte builder image.

**November 28, 2026.** Experimental, opt-in native screen integrated with
the single C-owned API27 mailbox/notification resident. This is not a
flash-ready radio image, not a Catalog interface, and not a message
persistence implementation. The prior Designer SPI lease is not involved.

## What works

The normal radio app menu now has **INBOX** after CHANNELS. In a compiled
Cortex-M0 full-board simulation, a real scanned sequence of
`MENU, DOWN, DOWN, MENU` opens it. The UI draws the **existing resident
notifications**, not synthetic copies in a module. It shows the selected
notice's kind and optional callsign, its first 24 ASCII text bytes,
entry and unread counts, and a minimal key legend.

- **UP/DOWN** scroll the bounded four-entry queue (wrapping).
- **MENU** locally acknowledges the selected sequence. It does not execute
  the notice's OPEN or RECHECK intent, and does not mutate SPI.
- **#** dismisses the selected sequence. The cursor clamps after removal.
- **EXIT** returns to the normal app menu. Another EXIT returns to VFO.
- Merely displaying a notice never ACKs or dismisses it.

A real low-battery event produced by the resident sampler (three low
samples) was used for the full-board acceptance. The sequence's
C-owned queue state was observed at each step:

| Stage | Resident count | Resident unread |
|---|---:|---:|
| Low-battery event | 1 | 1 |
| Open inbox | 1 | 1 |
| Press MENU (ACK) | 1 | 0 |
| Press # (dismiss) | 0 | 0 |
| Exit to VFO | 0 | 0 |

The real linked C `k6_inbox_local_action` was called exactly twice,
with `(sequence=1, action=1)` and `(sequence=1, action=4)`.
No normal module callback, virtual NOR flash mutation, RF or physical
radio interaction was involved.

## Ownership and privacy

The new `c/k6/mod/k6_native_inbox_host.c` exposes just three **private
resident firmware symbols**, not any additions to API27/28–31:

- `k6_inbox_status` returns the bounded count and unread count, or
  denies corrupt bookkeeping.
- `k6_inbox_copy` validates text length, kind, action, printable ASCII
  and optional callsign, then copies one notice by value. It does not
  return pointers into resident RAM and refuses malformed records.
- `k6_inbox_local_action` takes an **exact sequence** and only ACK (1)
  or DISMISS (4); the existing allowlist performs gesture and sequence
  validation. It is called from the newly added native KeyEvent handler
  after a physical-key event, never by a packet payload.

No serial response, Catalog bridge, modem ABI, GPIO, TX/PTT, SPI read/write
or persistence path is added. Native modules are **not sandboxed** on the
K6, so these private interfaces are only a cooperative application
boundary, **not a security or confidentiality guarantee against malicious
trusted native modules**. Do not expose sensitive inbox content through
Catalog until a trusted local-authority design and permissions are
reviewed. Messages are RAM-only and lost across power cycles.

No OPEN/RECHECK implementation is included, since there is no
approved host-owned command mapping and such intents must not be
triggered merely by the message text.

## Flash and RAM0

The selected image includes native Designer, C-owned API27 packet
resident, VFO unread marker, Base+Data/serial/KUL2 services, and the
previous opt-in inline-threshold/headroom tuning.

| Metric | Pre-inbox | Inbox enabled |
|---|---:|---:|
| Firmware bytes | 119,996 B | **121,648 B** |
| Flash remaining, 122,880 B limit | 2,884 B | **1,232 B** |
| Native UI/adapter flash cost | — | **1,652 B** |
| RAM0 remaining | 356 B | **356 B** |
| Shared C resident | 976 B | 976 B |
| Module arena | 11,776 B | 11,776 B |
| Reserved main stack | 5,244 B | 5,244 B |
| API27 callbacks | 6 | 6 |

This leaves small flash and RAM margins. Do not ship, and do not claim
physical PTT or worst-case DMA/ISR timing qualification yet.

## Emulator and unit evidence

- Actual compiled full-board virtual K6, battery-low trusted host event,
  Side/keyboard matrix scanned key path; enter/read/ACK/dismiss/exit all
  passed; no automatic ACK and no SPI data modification.
- Six compiled native API27/KISS/AFSK/serial-stress module scenarios
  all passed; sampled main-stack margin **2,628 bytes**.
- Virtual serial cable V5 exact 252-byte five-chunk module installation
  and readback passed with Designer retained; sampled stack margin
  **2,956 bytes**.
- VFO unread badge pixel simulator passed with five expected marker
  pixels for the low-battery case.
- Related tests: **202 passed, 5 skipped**, including direct host C
  action validation, corrupted count, text and length rejection,
  sequence mismatch rejection and null callsign handling. The final
  C change was followed by a 9-test targeted pass and another
  successful full-board acceptance.
- Real hardware, an installed native module with an arbitrary signer,
  interruption during a notice copy, inbox under packet bursts, and
  actual SPI persistence/restore are **not yet qualified**.

## Implementation and opt-in reproduction

The reproducible source lives in:

- `tools/k6_native_inbox_probe.py`: strict isolated-tree overlay,
  patches App mode, launcher, key dispatch and renderer; assembles
  one C adapter into the existing C resident static library.
- `c/k6/mod/k6_native_inbox_host.c`: owned queue read/action helpers.
- `firmware/k6-aura/native-inbox.rs`: six-row local LCD screen with
  no dynamically allocated memory.
- `tools/k6_native_inbox_fullboard.py`: key-scanned, linked full-board
  low-battery/ACK/dismiss acceptance test.
- `tests/test_k6_native_inbox.py`: source/privacy and pure-C boundary
  regression suite.

The isolated generated working image is
`/storage5/dev/aura-native-inbox-copy-20261128/target/thumbv6m-none-eabi/release/aura-native-inbox.bin`.
Its construction is **opt-in**, using the previously measured
`-C llvm-args=-inline-threshold=12`, four key-dispatch
`#[inline(never)]` hints and `--cfg k6_native_inbox`.
The baseline renderer remains intact. This is an offline laboratory
image assembled from an already generated C-owned API27 prototype,
not an automatically packaged image from the normal build script.
Physical flash is NOT authorized by this checkpoint.

The next integration step is to make native inbox selection and the
C-owned resident an explicit, size-gated production-builder option,
then test worst-case TX/RX safety and complete the authenticated
Catalog privacy model. KUL2 FIN1 persistence, LED arbitration and
notifications from additional providers remain separate follow-on work.
No Sotto code or API28–31 offsets were changed.

Machine-readable measurements and scenario results:
`docs/evidence/k6-native-notification-inbox-20261128.json`.
