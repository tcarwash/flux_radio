# Live control and screenshots while a module runs (2026-12-19)

## Why it did not work
A foreground module (SURF, EXPLORE, ...) runs synchronously and owns the CPU,
so the main-loop live detector never saw a cable request until the module
returned: the Catalog got "No live response". The normal screenshot reads
`MODULE_PAGE_BUFFER_STORAGE`, but while a module runs that RAM is the module's
own stack (module drawing goes page by page straight to the LCD), so even a
reply would have been garbage.

## What changed
- `firmware/k6-aura/live-serial.rs`: a module-time service (remote-UI builds
  only). At checkpoints the module already makes, it drains up to 64 UART
  bytes and answers passive requests: STATUS (flag bit 6 = module running,
  never idle), CAPS, INFO, SCREENSHOT (same 16-chunk wire format, each page
  drawn from `MOD_SCREEN` with `draw_mod_page`, exactly what lcd_flush shows)
  and VIRTUAL_KEY. Everything else gets error 4 ("A module is running").
  Each byte feeds the token-bound cancel detector first, so cooperative
  cancel is unchanged; exclusive KISS (binary UART) is never touched.
- `firmware/k6-aura/apply-module-live.py` (run after apply-remote-ui.py):
  calls the service after every lcd_flush (on the LCD callback stack) and,
  only when a UART byte is waiting, from key_down / key_poll / cancel_poll
  (switching to that same stack). Skipped entirely while the module is keyed.
  `module_begin` / `module_end` bracket each run so no key outlives it.
- Virtual keys reach a module as a "key held" pulse on key_down/key_poll,
  returning `2 + N` (N = `k6_live.py` KEY_NAMES index); a physical key is
  still 1, and every in-tree module tests the result as nonzero. The pulse
  lasts 150 ms (800 ms long press) and at least two reads, at most 2 s.
  V/M and A/B also return to Aura's VFO screen, as physical ones do there.
  A module that never calls a firmware key function gets error 5.
  No module API field or level was added.
- SURF (`c/k6/mod/surf.c`) scans the keypad GPIO itself, so it now also asks
  key_down at its 10 ms key cadence (never mid-sweep) and maps 2 + N to its
  own key letters. +54 B code; scratch margin 2066 B for 1836 B state.
- Host: `decode_status` has `module_running`; errors 4/5 have messages; the
  Catalog's radio-state badge shows "Module".

## Bench evidence (tyler-ldesktop, AIOC /dev/ttyACM1, bench.lock held)
- Pre-flash 2 MiB backup kept privately on the bench host
  (`~/flux-backups/k6-spiflash-pre-modlive-20261219T020702.bin`).
- First flash (service only): build `56ac437ff61412e6`; post-flash read had
  calibration and library byte-identical, no 4 KiB sector differed.
- Final 4-pack: 122,344 B, build `43d132dddec26105` (radio reports it); SURF
  updated in place in slot 0 with `k6_install.py load --legacy --verify`
  (9,734 B envelope).
- With SURF launched over the cable: status `module_running: true`,
  `standby_idle: false`; screenshots in 140-200 ms showing SURF's spectrum;
  two virtual `3` presses zoomed the span from +-500k to +-5M on the next
  screenshot; a flash READ was refused with error 4; virtual EXIT stopped
  SURF and the radio returned to the identical standby screen, idle, TX off.
- Not yet tried: the Catalog page in a browser while a module runs (same
  `LiveLink` calls as the bench script), modules other than SURF, and a
  module that transmits (the service is skipped while keyed by design).
