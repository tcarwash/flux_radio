# Flux shared mailbox, notification and standby core — 2026-11-28

**Status: tested host-owned service prototype, not deployed K6 firmware.**
No firmware ABI additions, flash, TX/PTT, SPI mutation, or live radio access
were performed. The real Catalog and radio menu do not expose this queue yet.

## Existing host contract and budget

The experimental API27 `k6_packet_mailbox.h` already defines a host-owned,
inline one-packet TX slot and four-frame RX ring (128 bytes per frame), with
phase separation so a foreground TNC cannot run a provider nested inside it.
The generated firmware's API27 dispatcher/phase ownership is **unfinished**:
its stage path refuses by default, so it is not a working over-the-air modem.
This milestone **does not alter API27 layout, callbacks, identifiers or state**.

The latest documented standard four-pack headroom was only **356 bytes of
RAM0 free**, under one particular firmware configuration; there are other
experimental builds with different RAM/stack allocations. Host C layout on
the tested platform:

| Component | Bytes | Description |
|---|---:|---|
| Existing `k6mb_bus_t` | 708 | Unchanged packet TX/RX mailbox |
| New four-notification `k6sn_box_t` | 240 | Four 56-byte entries + metadata |
| New `k6sd_policy_t` | 24 | Fake-clock, activity and display policy |
| New `k6ss_bus_t` | 976 | All above, plus 4-byte missed-notice counter |

Adding this entire object to the 356-byte headroom **has not been approved or
measured in a real linked firmware image**. It must replace/reuse appropriate
host storage, potentially move notification history to the existing user SPI
bank, and pass linked binary/RAM0/stack gates before firmware integration.
The headers merely declare types and pure functions; they allocate **no
resident static storage** and do not modify the firmware build.

## New code

- `c/k6/mod/k6_shared_notifications.h`: versioned, typed four-item notice
  shelf. Types: SYSTEM, ERROR, MODEM, INBOX. Each has a uint32 nonzero
  sequence, per-source/nonce deduplication, created time, optional expiry
  (bounded to 24 hours), identity/source ID, optional validated 8-byte
  callsign, 24-byte printable-ASCII preview, and one host-approved action.
  Modules have a two-unread quota; the normal shelf reserves at least one
  slot for trusted system events. A full shelf never overwrites an unread
  notice. Old acknowledged entries can be evicted when necessary, and
  rejected/expired counts are retained. Enumeration returns a **copy**, not
  a pointer into host-owned memory. RAM queue resets on host reinit;
  persistence is not implemented.
- The action allowlist is ACK, OPEN, RECHECK, DISMISS. An explicit local
  gesture and exact sequence are required. A modem cannot publish SYSTEM or
  ERROR, choose RECHECK, impersonate source=0, or elevate an OTA text string
  to a command. **Actions only return typed intents.** A future host must
  separately authorize RECHECK and other privileged operations; an OPEN
  result does not execute message text or blindly execute a module.
- LED arbitration only selects an animation, never drives an LED or changes
  the currently tested breathing circuit: **TX > low battery > error > unread
  message > breathing**. A completed ACK removes the unread indicator.
  Actual resident LED ownership and error-latch integration are still open.
- `c/k6/mod/k6_standby_policy.h`: selectable **Off / 5 / 15 / 30 / 60 min**
  *prototype* (not a promised settings menu). After 30 seconds of inactivity
  it requests display DIM, then display standby at the configured inactivity
  timeout. This is **display-only**, not MCU sleep, RX shutdown, APO power-off
  or measured current savings. Normal RX can continue with the display off.
  Any active TX, PTT, foreground module, serial transaction, rigctld session,
  queued packet, IQ capture, or install defers blanking. Releasing a blocker
  starts a fresh idle period. Clock rollover and ambiguous backward time
  changes fail awake. Only an explicit local/authorized host input wakes;
  unsolicited RF messages cannot wake the LCD or prevent standby.
- `c/k6/mod/k6_shared_services.h`: wraps the unchanged packet bus, typed
  events, display policy and missed-notification count into **one host-owned
  service object**. `k6ss_rx_put` accepts a provider RX frame into the normal
  API27 packet ring and tries to add a trusted-classification-limited INBOX
  preview. If the notification shelf is full or preview unsafe, the original
  packet is **still retained**, with a separate loss counter. A full packet
  ring refuses new packets and never creates a phantom notification.

All three headers compile as freestanding Thumbv6-M / Cortex-M0 and plain C,
without heap allocation, modem callbacks or new firmware symbols. This avoids
silently assigning a conflicting API32 extension in the experimental API28–31
Sotto branches.

## Evidence / behavioral checks

`tests/test_k6_shared_notifications_standby.py` builds the real C headers into
an isolated host shim and verifies: cross-source system/modem isolation,
action gating and user gesture, replay/deduplication, timeout and generation
wrap, full-queue backpressure, system slot reservation, quota reclamation,
LED priority, normal RX + idle standby, all eight busy/deferral flags,
unauthorized wake refusal, fake-clock rollover, reset, original packet bus
stage/claim and RX receipt, the case where a notification is lost but the
underlying modem frame survives, and ARM freestanding compilation.

The existing API27 mailbox contract/overlay suites must also pass unchanged.
No claim is made that an installed modem is actually producing these events.

## Follow-on M0 LCD/keypad UI fixture (2026-11-28)

`tests/data/k6/notification_view_emu.c` compiles to a **2,952-byte**
API6 Cortex-M0 test module and is **not** a Catalog module. It seeds the same
`k6sn_box_t` engine with three explicitly synthetic records (host SERIAL BUSY
error, K7ABC inbox message, and modem-ready notice). The real K6 six-line
LCD and matrix keypad APIs are exercised inside the existing Cortex-M0
emulator. The top row makes **INBOX DEMO / NO LIVE** unmistakable.

UP/DOWN choose entries. Key `1` requests ACK, `2` requests OPEN, `3`
requests RECHECK, `4` requests DISMISS, EXIT returns. It uses the actual
`k6sn_user_action` allowlist: RECHECK is permitted only on the trusted host
error, and OPEN is refused for a system error. An accepted request emits only
an **intent** log entry; it never executes an operation, opens a serial port,
keys TX, writes SPI, or changes power state. The host will need an approved
mapping from intent to its real action in a later, resource-audited ABI.

The fixture exposed an important code-generation issue: using whole-struct
assignment in a pure-C notification shelf caused Clang to generate an external
`__aeabi_memcpy` reference, which is unavailable to an independently linked
K6 module. Notification snapshot/compaction now explicitly copy bounded
bytes instead; the fixture links with `--no-undefined`. It also avoids a
dynamic modulo that would require `__aeabi_uidivmod`. Five target tests cover
rendered lines, key navigation, denied OPEN, allowed intents, clean EXIT,
no TX and physical-power-switch exit simulation. These are **screen/UI
emulator results**, not evidence of a live radio-wide event source.

## Trusted host-event mapping and linked-RAM gate

A later incremental checkpoint adds read-only linked-ELF RAM0 checks and a
pure-C adapter for fixed trusted system-event reasons and the actual API27
packet-mailbox COMPLETE/FAILED/RX FULL state. This adapter also maps eight
explicitly observed activity bits to the safe display-standby policy. It
**does not yet run inside the radio firmware**. The current linked image has
356 bytes RAM0 free and no allocated API27 packet bus: adding the proposed
976-byte shared services object would exceed available RAM0 by 620 bytes,
so the gate refuses deployment. See
`docs/k6-shared-host-event-gate-20261128.md` for the verification steps,
limits, tests and next stages.

## Opt-in KUL2 inbox snapshot codec (follow-on)

A small FIN1 codec now serializes **only inbox entries** into a 16–136-byte
payload for a caller-selected KUL2 logical object, with CRC32 and no fixed
NOR address or object ID. The codec does not perform SPI I/O. A read-only
Python decoder requires explicit consent before revealing unencrypted
messages, and C/Python parity tests exercise the real allocator's interrupted
write recovery while preserving unrelated user objects. This is **not yet
connected to resident firmware or Catalog persistence**. See
`docs/k6-inbox-kul2-snapshot-20261128.md` for the on-wire format, privacy
requirements, opt-in behavior and unimplemented storage ownership.

## Explicit next stages and acceptance gates

1. **Host memory and ABI audit:** model storage within the current RAM0 budget;
   evaluate smaller shelf/compact record or user-SPI persistence under explicit
   user-bank ownership. Do not wipe the current packet bus or reassign the
   experimental API28–31 Sotto callback tail.
2. **Trusted host publication:** wire a bounded event bridge to actual RX
   provider completion, system diagnostics, battery/serial/flash errors, and
   rejected mailbox operations. Avoid double publications from KISS and a
   modem. Modules must never be able to call `trusted_host=1` directly.
3. **Safe on-radio inbox UI:** implement a compact read/list/ack view using
   copied host snapshots. OPEN requires local keys; system RECHECK needs a
   host-owned operation mapping, not an OTA command. Clear behavior after
   module removal, full mailbox, power cycle and mode change.
4. **Native status/LED:** arbitrate the top LED with PTT/power ownership,
   preserve existing breathing when no alert, and display a small unread/error
   indicator on VFO standby without turning user content into layout data.
   Catalog may expose only locally authenticated read/ack APIs using the same
   generation numbers; it must not take serial ownership from the rigctld
   bridge or overwrite radio preferences.
5. **Actual standby policy:** map physical power switch, wake interrupts,
   backlight, battery, audio/RX, serial and TX lifecycles. Add settings only
   after reversible display-only idle tests; defer hard APO until a measured
   physical battery/current and PTT-off recovery audit. Physical power switch
   must still use the tested shutdown path, not be intercepted by a module.
6. **Bench qualification:** build audited opt-in firmware with size/RAM0/stack
   budget and test active module/serial/rigctld/packet and RX-to-standby
   transitions. Only then claim any on-radio behavior.

This is a **working pure-C core plus tests** — not a finished radio-facing
mailbox or power-management release. The parent tasks remain unchecked until
those integration and bench gates succeed.
