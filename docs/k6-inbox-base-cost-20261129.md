# Native Inbox Base-image cost audit — 2026-11-29 PST

**Decision:** Native Inbox is a suitable *core feature* but not a safe
unconditional default in the current full Base+Designer+Scan+Data build.
With all standard features preserved, the native Inbox plus the
physically improved TIM17 LED implementation exceeds the FD6818B
application flash ceiling by **12 bytes**. The Inbox without LED
barely fits, leaving only **560 bytes free**, just 48 bytes above
our 512-byte *laboratory minimum*. Target at least **1.5–2 KiB
of free flash** before enabling both by default.

## Strict matched-source comparison

Built all three variants from the same pinned generated Aura checkout
using the same core configuration:
`K6_LIVE_SERIAL=1 K6_REMOTE_UI=1 K6_USER_STORE=1
K6_MEMORY_BANK=1 K6_RAM0=stack K6_CONFIG_FSK=1
K6_FSK_RX_SERVICE=1 K6_LEAN_TXDOG=1 K6_NATIVE_FM=0
K6_FONT_SUBSET=1 K6_RASTER_BOOT=1 K6_SERIAL_TRANSPORT=1
K6_MODE_REGISTRY=1 K6_PACKET_MAILBOX=1
K6_DESIGNER_SERVICE=1 K6_INBOX_HEADROOM=1
K6_SOTTO_SERVICE=0 K6_SOTTO_RESOURCES=0 K6_SOTTO_MIC=0`.

The diagnostic serial Inbox injector was **disabled** in all variants
(`K6_INBOX_SERIAL_TEST=0`). No image was flashed, no actual serial
radio connection was used in this cost audit.

| Feature configuration | Flash bytes used | Flash remaining | RAM0 free | Stack reserved |
| --- | ---: | ---: | ---: | ---: |
| Standard, no native Inbox, no LED PWM | 120,160 | 2,720 | 356 | 5,520 |
| Native Inbox only, no LED PWM | 122,320 | **560** | 356 | 5,240 |
| Native Inbox + TIM17 hardware breathing | 122,892 | **−12** | not final-gated | not final-gated |

Maximum application size: **122,880 bytes**.
The failed full-feature variant reached the final linked-size check
and stopped with `image needs 122892 bytes; KD32F328 application
limit is 122880 bytes`. Because it did not produce a valid binary,
do not report it as a flashable build.

Precise *linked* incremental flash costs:

- Native Inbox: **+2,160 B** versus otherwise identical standard.
- TIM17 hardware LED breathing: **+572 B** versus otherwise identical
  Inbox-only firmware.
- Both: **+2,732 B** total versus standard.

On the SRAM side, the preexisting **708-byte API27 bus** is
*replaced*, not duplicated, by a combined **976-byte shared
mailbox + notification resident**: net **+268 B** for that owner.
The firmware layout accommodates this partly by reducing reserved
main stack from **5,520 B to 5,240 B** (−280 B);
the 11,776 B module arena is preserved. RAM0 free is **356 B**
without LED in both matched profiles; prior qualified TIM17
diagnostic with LED had **352 B free**, reflecting another 4 B.
Do not interpret equal RAM0 free as zero total SRAM cost.

## Why the working physical diagnostic fits

The proven, physically flashed TIM17 Inbox diagnostic
`e40d3d2f221b84f3` uses **122,004 B**, with **876 B free**;
it includes the serial test injector but explicitly *omits* the
optional FSK configuration controls and raster boot splash
(`K6_CONFIG_FSK=0`, `K6_RASTER_BOOT=0`). The normal Base
feature profile has both enabled. Therefore comparing its
122,004 B to the 120,160 B standard (only +1,844 B) would
**understate** actual incremental default-image cost. Keep the
matched comparison above as the reference.

## Other costs and release caveats

- Notification shelf is **four entries, RAM-only**, lost on reboot.
  There is no flash/SPI message persistence or mailbox encryption.
- Trusted native event sources presently include low battery and
  failed API27 packet completion; not every future modem/plugin is
  automatically wired in.
- UI and local ACK/dismiss use the native menu, no SPI writes.
  The VFO **unread badge still fails to appear on actual hardware**,
  despite passing simulator checks.
- TIM17 maintains a ~1 kHz PWM carrier; duty envelope updates
  periodically in the foreground. The driver borrows TIM17
  only when free and releases it for installed/RAM modules,
  user manual flashlight, TX, sleep or ACK. No extra IRQ/DMA,
  but timer coexistence still deserves full hardware regression.
- The operator reported visibly improved white flashlight breathing
  with TIM17 after physical probing of PB7 AF2; manual LIGHT
  override and local ACK/LED-off are not separately logged as
  individually confirmed.
- The experimental images passed exact-image Cortex-M0 simulator
  tests. App-wide hardware stability/stack/timing, real modem
  failure events, packet concurrency and module ownership matrix
  need release testing. Existing 512 B flash gate is only an
  emergency minimum, *not* good engineering headroom for Base.

## Recommendation

Integrate **native Inbox + TIM17 breathing** into the architectural
Base roadmap, but leave `K6_NATIVE_INBOX=0` the build default
for the existing full four-pack until at least **1.5–2 KiB free
flash** can be demonstrated for an all-features-preserved build.
That needs about **1,548 B** reclaimed for a 1,536 B reserve or
**2,060 B** reclaimed for a 2,048 B reserve, relative to the
current 122,892 B full feature linked result.

Prefer recovering flash by deduplicating resident/UI strings,
moving optional catalogs/graphics or nonessential feature
surfaces to SPI, or splitting core and optional views.
Do **not** silently delete functional FSK controls, raster boot,
Scan, Designer or Data to pretend the default still has the
same capabilities. Do **not** remove proven modem watchdog and
RX safety. Keep the serial test injector opt-in for lab images.

Retest the exact complete release image, TIM17/manual-LIGHT,
Inbox ACK and read/unread, VFO badge, low-battery / modem events,
module runs, stack and flash gates before changing the default.

### Artifacts (Git-ignored)

- `.local/inbox-base-cost/standard/` — successful standard build
  with size and RAM0 audit.
- `.local/inbox-base-cost/inbox-no-led/` — successful native
  Inbox-only build with size and RAM0 audit.
- `.local/inbox-base-cost/full/` — failed native Inbox + TIM17
  full-feature build with final `size.txt` and `build.log`.

No SPI snapshots were created by the cost audit and no firmware
was written to the radio.
