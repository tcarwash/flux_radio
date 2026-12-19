# K6T v10 compiled Designer themes (2026-12-18)

## What changed
- `tools/k6_theme_package.py` `pack()` now emits **K6T v10**: fixed offsets for
  metadata, name, marker, pre-baked splash, battery sprites, a 13-step 65x8
  S-meter/mic atlas, digit font, two pre-composited ST7565 page-major frames
  (background + VFO A cursor, background + VFO B cursor), 34 flat widget
  records, optional extended ops, and a zlib source trailer so `unpack()`
  still round-trips v1..v10 Designer tokens losslessly. `pack(..., legacy=True)`
  keeps the old v6..v9 encoder.
- Firmware reader (`theme-reader.rs`) and portable C parser
  (`c/k6/mod/k6_theme_parser.c`) validate v10 only for rendering; v6..v9
  envelopes remain valid for typed cable removal. Older installed themes fall
  back to factory until reinstalled (installer re-packs to v10).
- Renderer (`designer-render.rs`) streams the active frame and blits sprites
  instead of decoding layers, S-meter geometry and splash presets on the MCU.
- Host cable envelope (`modem/k6mod.py`) accepts v10 theme payloads.

## Fixes made while finishing
- **Dropped keys under a theme.** The first v10 renderer re-resolved the packed
  library directory on every SPI read (`designer_slot_read`) and forced a full
  1 KiB LCD flush every pass. Exact-image emulator: ~76 standby frames before
  the first key vs 207 for the v9 renderer, and MENU was missed. Now the slot
  location is cached with the validated theme and only changed columns are
  redrawn: 389 frames in the same window, MENU/Inbox ACK path works.
- `modem/k6mod.py` rejected v10 theme envelopes, so installs would fail.

## Evidence (emulator only, no physical radio)
- 4-pack `tools/k6.py build base scan designer data` (with
  `K6_AURA_RESET_GENERATED=1`): **121,152 B** vs 122,356 B at `15019ac5`.
- `tools/k6_vfo_badge_theme_fullboard.py` on that exact image: passed (themed
  renderer entered, exact unread badge, local MENU ACK clears it, no SPI writes).
- Theme package, C parity, widget pane, Designer SPI inspect, library cache,
  OTA, Inbox and packet tests: 115 passed, 6 skipped. Known failures that also
  fail without these changes: `test_overlay_chain_idempotent_on_fixture`
  (overlay can't import `k6_api_level_guard`) and one
  `test_k6_store_defaults` serial-port session test.
- Not yet run: `test_compiled_designer_install` needs a keyed (non cable-only)
  Designer image; physical theme install/selection on the radio.
