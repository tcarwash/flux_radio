# Flux K6: full-feature native Inbox reaches 1.5 KiB flash reserve (2026-11-29)

## Scope and final linked result

This checkpoint continues `71c04a1c` in isolated worktree
`/storage5/dev/flux-hotkey-stability-20261129`. The all-feature FD6818B
image retains **Base, Designer, Scan, Data, FSK configuration controls, live
serial, remote UI, KUL2, native Inbox, TIM17 PB7 breathing, built-in raster
splash, TX watchdog, and the API27 packet mailbox**. No end-user feature,
packet ABI, SPI structure, boot-logo pixels, settings layout, radio firmware,
or normal Base default was removed or changed.

Flash ceiling: **122,880 bytes**. Reproduced full-image measurements:

| Candidate | Used bytes | Free bytes | Increment saved |
| --- | ---: | ---: | ---: |
| Previous native UI-sharing checkpoint `71c04a1c` | 121,524 | 1,356 | baseline |
| Avoid `Peekable<Chars>` using the same UTF-8 suffix | 121,492 | 1,388 | 32 |
| Share smaller native-only ACK/delete branch | 121,464 | 1,416 | 28 |
| Share stock 5x7 / fallback 4x6 LCD page compositor | 121,400 | 1,480 | 64 |
| Replace stock glyph's nested iterators with one column-major stream | **121,224** | **1,656** | **176** |

Total incremental recovery **300 bytes**. The original over-limit candidate was
122,892 B, so the aggregate all-feature recovery is **1,668 bytes**.
The preferred 1.5 KiB reserve is passed by **120 bytes**. A 2 KiB reserve
would require another **392 bytes**. The 512 B laboratory floor is comfortably
passed. RAM0 free remains **352 bytes**, the module arena **11,776 bytes**,
and reserved main stack **5,344 bytes**.

The changes are explicitly opt-in, except the code inside the existing
opt-in native Inbox C host source. No standard Base default changes.

## Source changes and safety

1. `firmware/k6-aura/apply-compact-text-draw-opt.py`: for the already opt-in
   glyph-stream text path, iterate `Chars` directly and check
   `chars.as_str()` for the unconsumed suffix instead of using
   `Peekable<Chars>`. Both the Unicode mapping and original CR/LF behavior
   are retained. Width/spacing and pixel order are unchanged.
2. `c/k6/mod/k6_native_inbox_host.c`: specialize only its local,
   gesture-initiated ACK or DISMISS path; generic `k6sn_user_action`
   remains unchanged for other consumers. The native entry point still
   rejects zero sequences, all requests except 1/4, corrupt queue count,
   and missing sequences. Matching notices are acknowledged or erased by
   the same `k6sn_erase` routine. No module, serial or remote API is
   exported to invoke this local-only path.
3. `firmware/k6-aura/apply-glyph-page-share-opt.py`: opt-in patch for the
   pinned generated Aura tree only. The 5x7/4x6 page routines had identical
   copy/clip/OR/AND operations with only `glyph(c, small)` differing; the
   patch compares normalized complete original function bodies and
   **refuses mismatches** before sharing a single non-inlined compositor.
   The independent text-byte renderer's nested column/row iterators
   become one equivalent column-major `from_fn` stream.
   There is no change to glyph assets, text positions, LCD geometry,
   custom logos, storage, or the font source.
4. `firmware/k6-aura/build-fd6818b.sh`: two guarded,
   opt-in `K6_GLYPH_PAGE_SHARE_OPT=1` installation points, including
   branding/metadata relinks; all default builds keep the original source.

## Reproduction and evidence

Run from this isolated worktree (offline, no radio/serial access):

```sh
K6_GLYPH_PAGE_SHARE_OPT=1 K6_C_LTO=2 K6_RASTER_PAGE_RENDER_OPT=1 \
K6_RASTER_PACKBITS=1 K6_TEXT_DRAW_ITER_OPT=1 \
sh tools/k6_inbox_c_lto_build.sh glyph-page-stream
```

- Image: `.local/inbox-base-cost/glyph-page-stream/flux-inbox-base-glyph-page-stream.bin`.
- Exact SHA-256:
  `32c25e8ad308fd1598167c82e439efcdfbe03fd2125a714b1deac0d73f9b68dd`.
- Embedded build ID: **`e1fc036083e8d4de`**.
- Linked ELF (overwritten by future builds):
  `firmware/k6-aura/build/aura-fd6818b-port/target/thumbv6m-none-eabi/release/aura`.
- 36 focused tests passing, including exhaustive compact masks,
  randomized glyph pixel/order and page compositing parity,
  150,000 deterministic randomized native-C reference comparisons,
  existing Inbox/TIM17/raster/text/builder and link-flag checks, and
  generated-source idempotence and fail-closed tests.
- Independent compiled hotkey suite passed all five cases:
  BAND default, BAND custom Scan, SIDE1 module, MENU→CATALOG, and absent SURF.
  Evidence `.local/inbox-base-cost/glyph-page-stream/hotkeys.json`.
- The **diagnostic-only** matching image (`K6_INBOX_SERIAL_TEST=1`, optional
  `K6_CONFIG_FSK=0`) linked at **120,264 B / 2,616 B free**.
  Its independent compiled UART/Inbox and TIM17/PB7 ownership checks both
  **PASSED**: serial creation/dedupe, denied remote ACK/delete, local
  MENU/# ACK/delete, no virtual SPI/RF mutations; timer clock/CH1N AF2,
  foreign-owner fail-dark, no IRQ/DMA, manual LIGHT priority, TIM17 release
  for an API1 module and resume afterward, and LED-off on ACK.
  Evidence: `.local/inbox-base-cost/glyph-diagnostic/serial-fullboard.json`
  and `.local/inbox-base-cost/glyph-diagnostic/tim17-fullboard.json`.
  This smaller diagnostic number is **not** the full-feature margin.

The full exact-image Cortex-M0 Inbox/API27/KUL2 audit **PASSED** and is saved
at `.local/inbox-base-cost/glyph-page-stream/exact-image-audit.json`.
It verified local Inbox ACK/delete and zero virtual SPI mutations, trusted
failed-packet notice deduplication, all six host/KISS/API27/AFSK module paths,
and virtual KUL2 install/readback/remove with Designer enabled. Linker gates
confirmed one 976-B C owner and six API27 callbacks. Main stack margins
were **2,680 B** for modules and **2,176 B** for virtual cable. It reported
`simulator_qualified=true`, `hardware_qualified=false` and
`release_ready=false`. A simulator pass does **not** qualify physical RF
or SPI endurance.

## Rejected experiments

- The equivalent u8 Inbox-selection loop replacing `% count` produced
  **no additional image saving**; reverted.
- Alternative bitmap-page XOR preprocessing expanded the PackBits asset;
  no raster input or pixel path changed in the retained candidate.
- Earlier TIM17 phase-arithmetic and boot-frame sharing trials grew the
  linked image or saved negligible bytes relative to their complexity
  and remain reverted (see previous recovery notes).

## Release boundary

**Do not promote this candidate to default Base or flash hardware based on
emulator evidence alone.** Physical release gates still include exact-image
boot/VFO, Scan/Designer/Data, speaker RX/squelch, live serial and library
operations, real Inbox MENU ACK/# delete, unread VFO badge (previously missing
on hardware), manual LIGHT takeover and LED-off, TIM17 ownership and PWM,
PTT/TIM14 watchdog and interrupt behavior, and power-cycle recovery.

The standard Base build, existing physical TIM17 image, SPI memory, calibration,
and signed-loader choices have not been modified.
