# MDC1200 roger-tone removal from Flux K6 — 2026-11-30

## Why this inherited feature is a candidate for removal

MDC1200 is Motorola's legacy 1200-baud in-band FM digital signaling,
often used for PTT/unit identification, selective calls, status, and
dispatch alerts. It is **not voice scrambling or encryption**. The
upstream Aura-derived `ROGER = MDC1200` selection sent a fixed MDC1200
burst at end of transmission. It provided no Flux packet-message,
SURF, Inbox, APRS, or KISS capability.

References:
- Motorola EP350MX User Guide, MDC-1200 features:
  https://www.motorolasolutions.com/content/dam/msi/docs/support/manuals/lac/68012000071-c-ep350mx-lacr-non-keypad-user-guide.pdf
- Tait MDC1200 signaling definition:
  https://manuals.repeater-builder.com/2006/TECHNOTE/TN-1103_Definition%20of%20MDC-1200%20Signalling%20in%20the%20TM8100.pdf

## Changes

- Remove the `MDC1200` roger selection and the dedicated fixed-burst
  encoding, FIFO programming and ACK-wait from both FD6818 drivers.
- Retain `ROGER = OFF` and the ordinary audible roger beep.
- Keep persistent setting byte 10 at the same address. Old value `2`
  loads as OFF and is subsequently serialized as `0`; no later SPI
  setting offsets or unrelated user records shift.
- Retain DTMF ANI, repeater access tones, FSK packet modems, voice,
  Inbox, module ABI, and other signaling services.
- Run the idempotent post-overlay removal in reused Aura checkouts.
  `apply-el-power.py` recognizes both the legacy 0..2 state and the
  complete 0..1 reduced state, so repeated builds do not fail.
- Update settings presentation for the removed `ROGER=MDC1200` value.

## Flash measurements, same four-pack profile

| Profile | Application flash used | Free |
| --- | ---: | ---: |
| Scrambler already removed; MDC1200 enabled; API32 off | 121,756 B | 1,124 B |
| Scrambler and MDC1200 removed; API32 off | 121,380 B | 1,500 B |
| Scrambler and MDC1200 removed; API32 on | 122,488 B | 392 B (rejected) |

**Incremental saving: 376 B.** The experimental SPI workspace
still fails the 512-byte native Inbox safety-margin gate with 392 bytes
free, and API32 remains off in the default pack.

## Validation

- Base + Designer + Scan + Data pack linked and packaged with native Inbox,
  SURF, Explore Scan, Cardlink and FluxTNC.
- API32-on matched build linked but correctly failed the native Inbox
  flash-reserve gate.
- Focused tests cover idempotence, legacy stored value, ordinary roger
  beep preservation, and retained FSK receive path.
- No physical flash, system-bank SPI write, or RF transmission performed.

This is an offline simulator/build-level milestone pending hardware
verification after an explicitly authorized firmware flash.
