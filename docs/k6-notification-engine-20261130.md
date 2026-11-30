# Flux K6 notification engine (2026-11-30)

## Design and scope

The standard Base Inbox, shared API27 mailbox, VFO unread indicator,
serial diagnostics, and TIM17 flashlight PWM now share a single
facility/severity notification-routing policy. This is a **single-engine
first version**: it reuses the existing 4-entry C-owned notification
shelf (`K6_SHARED_RESIDENT.notifications`), with no additional notice
queue, no new module ABI, no default SPI writes, and no additional RF
transmission or control authority.

`c/k6/mod/k6_notification_engine.h` defines six fixed facilities:
`SYSTEM=1, RADIO=2, MODEM=3, POWER=4, STORAGE=5, SERIAL=6`. Severity
levels are `DEBUG=0, INFO=1, NOTICE=2, WARNING=3, ERROR=4, CRITICAL=5`.

Each event is evaluated against four destinations:

| Severity / origin | Serial diagnostics | Native Inbox | VFO unread | TIM17 LED |
| --- | --- | --- | --- | --- |
| DEBUG (all facilities) | Yes | No | No | Off |
| INFO (all) | Yes | Yes, quiet | No | Off |
| NOTICE from RADIO | Metadata code only | Yes | Yes | 4 s breathing |
| NOTICE from other facilities | No | Yes | Yes | 4 s breathing |
| WARNING | Yes | Yes | Yes | Double pulse |
| ERROR / CRITICAL | Yes | Yes | Yes | Rapid repeating pulse |

The policy is intentionally compiled-in, not yet user-configurable. A
future settings screen can offer per-facility sink thresholds after
real-world usage establishes useful defaults.

### Trusted provenance and source metadata

A trusted *resident* host reason is mapped to a facility and severity by
a fixed reason table; its reason is already encoded in the high byte of
the existing notice nonce, so no notice ABI changes are required.

- SERIAL BUSY: SERIAL/WARNING
- SERIAL READY: SERIAL/INFO
- RX QUEUE FULL: MODEM/WARNING
- MODEM FAILED: MODEM/ERROR
- INSTALL FAILED: STORAGE/ERROR
- LOW BATTERY: POWER/WARNING
- MODULE STOPPED: SYSTEM/INFO
- SPI ERROR: STORAGE/ERROR

A nonzero-source notice, even one carrying a forged error nonce, is
always RADIO/NOTICE if its Inbox or MODEM kind is permitted. No modem,
RF payload, or serial user can impersonate a trusted system notice by
selecting a severity or inventing an event reason. The source ID is
unchanged and the existing local-key-only ACK/DISMISS gate remains.

### Accepted modem RX

The actual `mod_mb_publish_rx` host callback now offers a C resident
notification **only after the provider's RX packet was accepted into its
existing mailbox ring**. The notice is kind MODEM, source=mode ID,
text exactly `RX FRAME`, no fabricated callsign, original generation
nonce, and a one-hour TTL. Notification quota or backpressure does not
alter the successful RX packet admission. The same producer has at most
two unread notifications; four-entry shell retains a reserved trusted
host slot. There is **no parsing of the on-air payload** as a notice,
no automatic UI action and no retransmission.

This is deliberately a **frame-received notification**, not a full
decoded directed message. Future approved decoders may publish
validated station callsigns and text via the existing authenticated
RX-to-notice bridge; do not present current generic packet metadata as
a message from a known sender.

### Serial output

Only a short facility/level/reason (or radio mode ID) is emitted by the
normal Rust main loop. The resident C queue holds an 8-bit coalesced
trusted-reason bit mask and the last radio mode ID; no message text,
callsign or payload is copied to the UART. The emitter is polled in
the existing 100 ms scheduler path, not inside the RF callback.
The serial sink can report a warning even when the Inbox is full.

Example event line:

`NOTIFY facility=4 level=3 code=6` means a resident POWER/WARNING
low-battery event. `facility=2 level=2 code=512` means an accepted
radio-mode frame (mode `0x0200`). Identical events may coalesce
between polls by design; this is not a durable serial event journal.

### Inbox and VFO

Native Inbox is still RAM-only and limited to four records; the
`k6_inbox_status` count and unread count retain their original
semantics. The Inbox detail card displays trusted facility/severity,
for example `POWER WARN`, `MODEM ERROR`, or `SERIAL INFO`,
and labels mode-origin records `RADIO NOTICE`. The actual stored
event text is preserved and shown separately.

VFO factory and Designer badges now count only unread notices whose
policy selects the VFO sink. An informational but unread SERIAL READY
record can remain in Inbox without unnecessarily illuminating the
VFO/flashlight.

### LED ownership and priorities

The PB7 flashlight remains TIM17_CH1N hardware PWM. The existing
Flashlight owner exclusively handles the timer, PB7 alternate
function, CCR updates, power state and module preemption. It now takes
a policy pattern ID instead of a boolean `unread`:

- 0 OFF: release TIM17, no unread visual notification.
- 1 BREATHE: original four-second quadratic ramp, 20% maximum duty.
- 2 DOUBLE: two 140 ms windows, 30% duty, every four seconds.
- 3 URGENT: repeated 120/260 ms flashes, 40% duty.

Highest unread pattern wins (urgent above warning above breathing).
Pattern changes reset their phase immediately. Manual LIGHT remains
steady and higher priority; PTT, TX, CW, display power save or running
modules suppress/release notification PWM. The red TX LED is not
repurposed. Timer ownership and serial/GPIO safety guards remain.

### Memory and release constraints

The implementation has no second queue and adds a few bytes of C
state for coalesced serial logging and the last active LED pattern.
It retains the Scan-only 12,800-byte arena and the existing native
Inbox flash/link gates.

Measured against the standard Base + Designer + Scan + Data image,
including native Inbox, TIM17 PWM and the signed SURF module:

| Metric | This build |
| --- | ---: |
| Firmware used | 122,012 bytes |
| Flash remaining | 868 bytes (>=512 byte link gate) |
| RAM0 free | 356 bytes |
| Module arena | 12,800 bytes |
| Reserved main stack | 4,316 bytes |
| Native C-owned resident | 976 bytes, one queue |

The compiled Cortex-M0 low-battery test reports native
POWER/WARNING -> Inbox `LOW BATTERY` -> VFO indication -> TIM17 double
pulse with duty cycle **0 or 300/1000**, and emits
`NOTIFY facility=4 level=3 code=6` through the release UART.
All 92 sampled warning windows used the approved PWM levels. The
virtual SPI image remained unchanged and the radio never transmitted.
`tools/k6_notification_led_fullboard.py` reproduces this test.

The full-feature build is required to pass a simulator release-readiness
audit before physical deployment; no hardware qualification is claimed.

No radio flash, module reinstall, SPI write, origin push or RF
transmission was performed. Physical timing/brightness/stack testing
is still pending; text previews and durable Inbox journaling remain
separate future work.
