# Remove selectable analog voice scrambling from Flux K6 (2026-11-30)

## Reason

Flux is intended for amateur radio use. The stock-derived settings menu included
`SCRM`, a three-level FD6818/FD6818B analog voice-inversion feature.
47 CFR §97.113(a)(4) prohibits messages encoded to obscure their meaning,
except as otherwise provided. Voice inversion is not useful to our amateur
service-oriented default image, so remove the control and its associated code.

This change does **not** disable normal, documented digital modem
framing/whitening, nor alter packet modes. The separate FSK REG59 behavior is
unrelated to the analog voice-inversion control.

## Implementation

`firmware/k6-aura/apply-no-voice-scrambler.py` runs after generated Aura
overlays and removes:
- `SCRM` from the settings menu, selection enumeration, and formatters;
- its application, radio state, and driver-selectable groups 1-3;
- repeated `set_scramble` calls after tone, TX, and RX transitions;
- the stored settings field, **without shifting later settings bytes**.

Persistent settings offset 11 is still written as zero; any old nonzero
value is ignored on load. The FD6818 and FD6818B chip initialization still
**clears voice-inversion enable bit 1 of REG31** after reset.
The reserved settings-page field ID 20 is deliberately not renumbered;
the optional native settings page does not expose it. The read-only module
settings constant is renamed to `KM_SETTINGS_RESERVED_11` (formerly
`KM_SETTINGS_SCRAMBLE`), so the public API no longer advertises voice inversion.

The transform is idempotent for reused generated Aura checkouts. It does not
reset the generated checkout or touch user SPI content.

## Measured full-feature impact

Profile: Base + Designer + Scan + Data, native Inbox and TIM17 enabled,
SURF 12,800-byte arena; same local main toolchain / pack configuration.

| Configuration | MCU image | Free application flash |
|---|---:|---:|
| Before removal, API32 off | 122,264 B | 616 B |
| After removal, API32 off | 121,756 B | 1,124 B |
| After removal, API32 on | 122,868 B | 12 B (rejected) |

The removal saves **508 B of application flash**. The API32-on image
links, but the native Inbox release gate requires **at least 512 B of free
flash**, so the combined image is correctly rejected. API32 therefore remains
off by default until more flash is recovered. No reserve gate was weakened.

## Verification

- Full-feature package builds with the scrambler removed and with API32 off.
- The API32-on size probe was rejected by the existing 512-byte safety gate.
- A focused test verifies transform idempotence, menu removal, retired
  driver calls, preserved settings byte 11, preserved field ID 20, and
  retained reset-time bit clearing.
- Companion settings-page formatting tests pass.

No physical radio was flashed, no SPI bank was written, and no RF transmissions
were made. Normal image remains simulator/build-qualified pending hardware
verification.
