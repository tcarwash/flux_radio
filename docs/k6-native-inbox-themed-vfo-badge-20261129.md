# Flux K6 native Inbox: Designer VFO unread badge fix (2026-11-29)

## Fault reproduced with the exact previous firmware

At prior checkpoint `304b4225`, the Base+Designer+Scan+Data+FSK+raster
full-feature image `32c25e8ad308fd1598167c82e439efcdfbe03fd2125a714b1deac0d73f9b68dd`
still had the earlier hardware symptom: unread indicator absent on VFO.

The real compiled Cortex-M0 simulator provided a decisive controlled comparison
with a **valid selected Designer theme** (K6T in packed KUL2 slot 31; settings
`theme_selection=33`), a trusted LOW BATTERY notice, and measured LCD
controller RAM:

- Factory standby, healthy: unread=0; zero marker pixels.
- Factory standby, low battery: unread=1; exactly five `!` marker pixels.
- Designer-selected standby, healthy: unread=0; zero marker pixels.
- Designer-selected standby, low battery: unread=1, but **zero marker pixels**.
  The instrumented Designer draw routine ran **137 times**, while the resident
  unread accessor was called with positive unread 291 times. The notification
  data was correct: the bug was not in the API27 C owner or LED policy.

The root cause is in `ui::draw`: a successfully rendered Designer theme
returns `true`, bypassing `draw_standby`, where the unread badge was the
only draw path. Previous factory-only badge emulator tests could not find it.

Evidence: `.local/inbox-base-cost/glyph-page-stream/vfo-badge-baseline.json`
and `.local/inbox-base-cost/glyph-page-stream/vfo-badge-themed-baseline.json`.

## Fix

`firmware/k6-aura/apply-native-inbox-build.py` now installs one private,
non-inlined `standby::draw_unread_badge` helper in the generated/opt-in native
Inbox build. Both the factory standby renderer and the successful Designer
branch invoke it **after** painting the background and widgets.

On unread count > 0, the helper clears a fixed 7×8-pixel gap
(`x=73..79, y=0..7`) in the existing status strip, then paints the same
white `!` at x=74 using `FONT_5X8`. On zero unread it does nothing, letting
the next regular full VFO redraw restore original theme pixels. It uses the
same C-owned read-only `k6_shared_vfo_unread` accessor. No queue copies,
SPI writes, remote ACK, module ABI, persistent state, TX or GPIO hooks were
added. If a custom theme places art in that status-strip gap, those seven
pixels are temporarily reserved for unread indication until ACK.

Changes remain isolated to `K6_NATIVE_INBOX=1` and
`k6_shared_vfo_badge` opt-in builds. Normal Base default is untouched.
The generated-source installer validates both anchors, rejects foreign partial
overlays, and is idempotent.

## Reproduction

From the isolated Flux worktree:

```sh
K6_GLYPH_PAGE_SHARE_OPT=1 K6_C_LTO=2 K6_RASTER_PAGE_RENDER_OPT=1 \
K6_RASTER_PACKBITS=1 K6_TEXT_DRAW_ITER_OPT=1 \
sh tools/k6_inbox_c_lto_build.sh vfo-themed-badge

/home/tyler/.local/share/flux-rf-venv/bin/python \
  tools/k6_vfo_badge_theme_fullboard.py \
  .local/inbox-base-cost/vfo-themed-badge/flux-inbox-base-vfo-themed-badge.bin \
  firmware/k6-aura/build/aura-fd6818b-port/target/thumbv6m-none-eabi/release/aura
```

Measured full-feature image: **121,260 bytes used**, **1,620 bytes free**
under the 122,880-byte limit. The fix costs **36 bytes** vs `304b4225`,
retains **84 bytes above the 1.5 KiB flash reserve goal**, and leaves RAM0
free **352 bytes**, module arena **11,776 bytes**, reserved stack **5,344
bytes**, shared resident **976 bytes** and six API27 callbacks.

- New build ID: **`fb280066a8bf9664`**.
- Image SHA-256:
  `06456ad79d0225b6d80a6c90465d494c2956886dd9c50713c57a50d959a11b07`.
- Full binary:
  `.local/inbox-base-cost/vfo-themed-badge/flux-inbox-base-vfo-themed-badge.bin`.

The fixed image's independent compiled Designer and factory LCD framebuffer
checks passed: zero badge pixels with unread=0 and **five exact pixels** with
unread=1, and no virtual SPI mutation or CPU fault. Under the valid Designer
theme, the **entire physical-key virtual-radio transition also passed**:
MENU→Inbox, local MENU ACK, EXIT to VFO changed resident unread **1→0**
and the display from **five badge pixels to none**, with no SPI changes.
All five compiled hotkey scenarios passed. 42 source/unit/host-C focused
tests also passed, including generated overlay negative/idempotent tests
and prior optimization suites. The exact full-feature linked-image readiness
audit **PASSED** for native Inbox local ACK/# dismiss, failed-packet notice
deduplication, six API27 modules and virtual KUL2 install/readback/removal;
module stack margin 2,680 B and virtual cable margin 2,176 B. It reports
`simulator_qualified=true`, `hardware_qualified=false`,
`release_ready=false`.

Additional exact-image evidence is kept at:
- `.local/inbox-base-cost/vfo-themed-badge/vfo-themed-verified.json`
- `.local/inbox-base-cost/vfo-themed-badge/vfo-factory-verified.json`
- `.local/inbox-base-cost/vfo-themed-badge/hotkeys.json`
- `.local/inbox-base-cost/vfo-themed-badge/exact-image-audit.json`
- `.local/inbox-base-cost/vfo-themed-badge/vfo-themed-ack.json`

An independent **diagnostic-only** image with the serial Inbox injector and
FSK controls disabled (120,300 B / 2,580 B free; **not** the all-feature
image) passed both further compiled suites. The serial suite verified
create/dedupe, rejection of remote ACK/#, local physical MENU/# action,
no virtual SPI changes and no RF. The TIM17 suite verified CH1N/PB7 AF2,
foreign-owner fail-dark behavior, correct timer clock/PWM without IRQ/DMA,
releasing the timer for a module, manual flashlight override and return,
and timer/LED shutdown on Inbox ACK. Evidence:
`.local/inbox-base-cost/vfo-themed-diag/serial-fullboard.json` and
`.local/inbox-base-cost/vfo-themed-diag/tim17-fullboard.json`.

## Release gate

This is an **emulator-only** fix. Physical confirmation is still required:
badge appears with the user's *actual* selected theme; local MENU ACK and
# delete, theme selection and status bar placement, flash LED manual priority,
boot/VFO/Designer/Scan/Data, audio and squelch, live serial, KUL2 persistence,
TIM14/PTT watchdog, and power cycling. No radio flash or real TX was made.
The larger "Native Inbox as standard Base" backlog item remains open.
