# Shared mailbox: trusted host events and linked-RAM gate

**2026-11-28 checkpoint — not installed firmware.** This change adds a
read-only memory-budget gate and a pure-C bridge between *trusted host event
codes* and the previously tested shared notification/standby core. It does
not change the resident Rust firmware, API27/28–31, on-radio VFO, SPI storage,
LED GPIO, PTT, or power switching. There is no real modem receiving messages
into the notification shelf yet.

## Actual linked firmware RAM0 evidence

Read-only command:

```sh
python3 tools/k6_shared_services_budget.py \
  firmware/k6-aura/build/aura-fd6818b-port/target/thumbv6m-none-eabi/release/aura \
  --mode small
```

On the current local compiled image, `k6_ram0_audit.py` reports:

- RAM0 free: **356 bytes**.
- Module arena: **11,776 bytes**; main-stack reservation: **6,232 bytes**.
- Existing 708-byte API27 packet mailbox: **not linked** in this image.
- Additional proposed full `k6ss_bus_t`: **976 bytes**, leaving **−620 bytes**
  of projected RAM0 capacity (rejected).
- Even if an ABI-compatible 708-byte packet mailbox were already allocated
  in RAM0, this new prototype would add **268 bytes**; at 356 bytes free,
  only **88 bytes** would remain. The gate defaults to requiring **256 bytes**
  free after the change, so this hypothetical case is **also rejected**.

The gate returns exit code **2** for a denied or unreadable configuration.
It uses the real ELF SRAM0 symbols and checks for an existing `K6MB_BUS`
allocation; it never assumes that enabling an experimental config flag
actually linked the packet bus. It refuses duplicated or unexpectedly small
packet bus symbols, and does not write to any firmware file. The layout test
asserts the 708/240/24/976-byte sizes in both host C and Cortex-M0 C.

The budget is a *pre-integration screen*, not a replacement for rebuilding
and auditing the actual final image. An acceptable design needs either a
smaller resident queue, moving appropriate data to an audited SRAM bank, or
explicit user-bank SPI storage with crash-consistency and privacy protections.
A build that fits the byte gate must still pass actual stack, flash size,
shared-arena, startup and recovery tests. The gate deliberately does not
quietly shrink the radio's stack or loadable-module arena.

## Trusted host-event bridge

`c/k6/mod/k6_shared_host_events.h` uses fixed numeric reasons and fixed
hardcoded message text for SERIAL BUSY/READY, RX RING FULL, MODEM FAILED,
INSTALL FAILED, LOW BATTERY, MODULE STOPPED and SPI ERROR. These events have
SYSTEM or ERROR classes and an allowlisted ACK or RECHECK *intent*.

- No arbitrary payload text, callsign, or modem-provided event code can become
  a trusted host message. Only resident firmware should ever invoke this
  bridge, after validating the source; it is **not a module API callback**.
- The host supplies a 24-bit context token to distinguish operations. The
  stable `reason + token` identity deduplicates repeated polls and doesn't
  turn acknowledged items unread again. The upper eight bits of a context
  integer are intentionally disregarded; the future host token generator
  must keep tokens unique within that 24-bit window or use TTL expiry.
- `k6ss_report_packet_result()` reads the existing API27 packet bus's
  COMPLETE/FAILED generation/result fields. A failed claim or refused/failed
  delivery can raise an informational MODEM UNAVAILABLE alert; a successful
  send generates no notice. **It never retries a transmit or releases a slot.**
- `k6ss_host_rx()` calls the existing RX packet mailbox and retains its exact
  return codes. If the RX ring is full, it attempts one deduplicated trusted
  alert, but **never accepts the rejected packet**. An unread/preview-limited
  notice shelf cannot turn a successful packet receive into a failed one.
- `k6ss_host_activity_t` expresses the radio's observed TX/PTT, foreground
  module, serial transaction, rigctld, IQ, install and packet-dispatch state.
  `k6ss_poll_host()` forwards the corresponding blockers to display-only
  standby. A **missing activity snapshot fails awake**. Nothing in this
  helper keys RF, drives an LED/LCD or powers off the MCU.

These routines compose actual C mailbox result state with the notification
policy, but are not yet called by the generated host's Rust dispatcher.
They are safe, standalone **building blocks**, not a claim that they
are running on a K6.

## Validation and next integration

The new test suites cover 19 host-event and packet-transition cases and 13
budget/layout cases. They cross-compile for Cortex-M0 and check CRC-safe
packet-ring behavior, denied/authorized gesture intents, per-event dedupe,
full RX backpressure, eight activity blockers, and fail-awake defaults.
The original mailbox, emulator UI and standby suites are included in the
combined regression run.

Next engineering tasks remain: choose a real 256-byte-or-more RAM0 reserve
and no-ABI-conflict storage layout; bind trusted events to actual Rust host
error/result observations; bind RX entries to a qualified installed modem;
wire copied snapshots to the VFO/inbox menu and locally authenticated Catalog
read/ACK; implement LED ownership without clashing with PTT; and perform
opt-in linked firmware and physical idle/wake/battery testing. Automatic
shutdown and over-the-air message actions are intentionally unimplemented.
