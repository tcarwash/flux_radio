# K6 native Inbox + TIM17 full-pack flash recovery (2026-11-29)

## Objective and result

Restore substantial headroom to **Base + Designer + Scan + Data + native Inbox + TIM17 notification breathing** without disabling FSK configuration, raster boot splash, API27 packet mailbox, KUL2, remote UI, TX watchdog or normal module loading. Application flash ceiling **122,880 B**.

New best measured image: **121,608 B used; 1,272 B free**. This recovers **1,284 B** against the original 122,892-B full-feature build. RAM0 free **352 B**, module arena **11,776 B**, reserved main stack **5,344 B**. The minimum 512-B laboratory flash gate is passed. The preferred 1.5–2 KiB reserve is *not* met: still need 264–776 B with all features retained.

| Matched full-feature configuration | Flash used | Free | Incremental savings |
| --- | ---: | ---: | ---: |
| Original native Inbox + TIM17 (overflow) | 122,892 B | -12 B | baseline |
| Guarded full C LTO, including naked assembly entry preservation | 122,632 B | 248 B | 260 B |
| Shared built-in/stored raster renderer, nested iterator | 122,424 B | 456 B | 208 B |
| Shared raster renderer with compact scan iterator | 122,232 B | 648 B | 192 B more |
| Lossless PackBits built-in boot bitmap | 121,688 B | 1,192 B | 544 B |
| Single glyph-stream compact text renderer | **121,608 B** | **1,272 B** | **80 B** |

All four steps are additive with no disabled end-user features.

## Optimization details and safety

1. Common LCD bitmap-page renderer: the normal built-in raster and SPI-stored user logo previously implemented separate, inlined pixel expansion loops. The new function retains the exact bytes, page/column/vertical-bit ordering and 128x64 geometry. A single scan iterator produces the same ordered pixels for every 8-bit bitmap byte, all eight pages and the real asset. No changes to SPI permissions or existing user stored logo data.
2. Only the **built-in** Flux boot splash is encoded in PackBits at build time: 1,024 -> **340 bytes**, reconstructed with one 128-byte page buffer. The encoder verifies exact decompression before writing a generated asset. User-installed boot logos, Designer themes, their logical storage format, and splash-mode semantics remain unchanged. The generated patch is reapplied after each three-stage branding/sizing rebuild to prevent stale raw raster restoration. Bit and LCD pixel parity were tested on the actual raster, randomized data, zero/FF runs and 128-byte boundaries.
3. The compact text renderer's glyph pixels are supplied through one row-major draw iterator rather than a separate draw_iter call for each lit pixel. Font atlas/glyph mapping, all styles, newline handling and coordinates are untouched. Pixel-order equivalence was checked exhaustively on small masks and randomized ProFont-like, 4x6, 5x8 and 6x10 glyphs.
4. All patches are **opt-in and generated-tree-only**; normal build defaults and normal source checkouts are unchanged. The existing guarded C full LTO optimization from commit 6eebfecb is required for this matched result.

Reproduce offline, from this isolated Flux worktree, with:

    K6_C_LTO=2 K6_RASTER_PAGE_RENDER_OPT=1 K6_RASTER_PACKBITS=1 K6_TEXT_DRAW_ITER_OPT=1 sh tools/k6_inbox_c_lto_build.sh consolidated-release

The builder will verify a pinned, detached generated Aura checkout before resetting it; it never touches serial, the physical radio or user SPI. Full image path: .local/inbox-base-cost/consolidated-release/flux-inbox-base-consolidated-release.bin.

- Build ID **c9a0bfc2e0588a42**.
- Exact SHA-256 **8d1abbc8d954959bafdecdde7370b8a0259511a6da7ac93a316a6cfdce6dca73**.
- After deleting failed experimental variants and consolidating patchers, a clean build reproduced this SHA **byte-for-byte**, still 121,608 B.

## Tests and evidence

15 new focused tests passed: exact raster byte/pixel order, compressed decoder and page crossing, generated-source opt-in boundaries, and glyph pixel traversal. A further 17 existing native Inbox, badge, TIM17 and theme-splash unit tests passed (32 focused tests total). Compiled exact-image five-suite native Inbox audit **PASSED** for the final full-feature image: native local Inbox, trusted packet-failure notice deduplication, six API27 module scenarios, KUL2 virtual install/read/remove and native hotkeys. Measured main-stack margins **2,680 B** for module workloads and **2,176 B** for virtual cable. There is one 976-B shared C resident, one API27 owner and six callbacks. No radio TX/SPI mutations in emulator.

Evidence: .local/inbox-base-cost/text-glyph/exact-image-audit.json; .local/inbox-base-cost/consolidated-release/; source tests tests/test_k6_raster_page_renderer.py, tests/test_k6_raster_packbits.py, tests/test_k6_compact_text_draw_opt.py, and tests/test_k6_c_lto_opt_in.py.

The exact final-option diagnostic profile (all three UI optimizations, raster on, serial test on, FSK controls off) linked at 120,648 B with 2,232 B flash free and passed independent compiled TIM17 hardware-resource lifecycle and serial Inbox create/dedup/local ACK/delete tests. Both used the same exact diagnostic binary, SHA256 f30d88bdac12cf252459d2023436aa69ba3779f4270e60e05808b704bc60119c; evidence in .local/inbox-base-cost/consolidated-diagnostic/{tim17-fullboard.json,serial-fullboard.json}. Its extra flash margin is diagnostic-only: the full all-features build still has 1,272 B free. None of this proves RF, physical clock timing, watchdog interrupt behavior, real SPI wear/power-cycle, physical keys or signed module identity.

## Rejected experiments

- Bitmap direct-to-display PackBits stream versus 128-byte page decoder: **121,688 B** versus 121,608 B with text optimization (80 bytes larger); reverted. It preserved pixel order but used more flash.
- Compact text iterator per-glyph-row: no size saving; only the glyph-stream option was kept.
- C scanner module optimization -Os increased size by **116 B**; -O2 bloated image to **137,468 B**. Both reverted to original -Oz with unchanged module ABI and scanner code.
- Rust inline threshold 11/13/15 matched 121,688 B in the pre-glyph image; 17/18/20 made it **136 B larger**. Retained original 12.
- Earlier no-inline/group/ICF experiments all failed to recover useful space and remain reverted.

## Release boundary

No physical radio was accessed or flashed. The existing TIM17 diagnostic image remains installed. **Do not turn on native Inbox by default or promote to field release** until we have a safer 1.5–2 KiB reserve and independently run physical tests: boot/VFO/splash, Designer/Scan/Data, local Inbox MENU/#, unread VFO badge, serial/cable, KUL2 user library, RX/audio, PTT/TIM14 and interruption/power-cycle recovery.
