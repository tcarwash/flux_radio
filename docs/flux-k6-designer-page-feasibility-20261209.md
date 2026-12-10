# Designer parser system-page feasibility — 2026-12-09

The existing `theme-reader.rs` validates K6T packages at boot, rendering,
selection, installation and removal. Do not introduce a second parser or
weaken validation to externalize it. `theme-page-probe.rs` wraps that same
reader with a C-ABI bounded read callback and explicit 48-byte metadata
record (no Rust-layout assumptions or retained pointers). On rejection it
leaves output untouched. The offline Cortex-M0 staticlib links independently
of resident firmware; its panic trap is a research harness, not a qualified
physical recovery mechanism. No page ID 23 registry entry, no installable
K6S file and no firmware build changes. Run `python3 tools/k6_theme_page_probe.py`
to reproduce. Native/ARM metadata parity, truncated/corrupt/read failure
checks and the existing theme package regressions: 12 tests passed.

Initial opaque Rust-struct probe was 3172 bytes; explicit wire result probe
3592 B including table and compiler helpers. With 32 B K6S overhead it
would be 3624 B. The full 8192 B package +24 B signed upload envelope leaves
only 3560 B in the protected 11776 B arena, so even without a stack the
page and maximum envelope exceed the arena by 64 B. With a conservative
4096 B borrowed-stack guard the deficit is 4160 B. Individual live upload
paths already have their own size/stack gates; this is a worst-case design
budget, not a claim that every path currently accepts an 8192 B theme.
Moving the same parser only for foreground would leave the install/boot
implementation resident, defeating the expected saving. Do not silently
reduce the accepted theme format or evict verified upload bytes.

Next architecture candidates: an explicitly reserved, non-executable SPI
staging transaction for authenticated uploads, or a target-specific disjoint
stack/arena lease proved by high-water measurement; reduce duplicated
compiler helpers using build-bound host imports only if they are stable and
verified. Either needs end-to-end validation and interrupted-write recovery,
not a shortcut around the signed module/theme admission boundary. The four
registered research pages and the 136768 B combined link remain unchanged.
No new measured resident flash savings from this Designer probe.
