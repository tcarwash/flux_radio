# K6 linked-size recovery — 2026-12-09

Preserve the full Flux experience; size must not be solved by dropping Designer,
Data, Scan, live install/control or PWM notification behavior. This checkpoint
restores previously proven size reductions as an explicitly opt-in research
profile. Normal builds and their default flags are unchanged. Catalog staging
is blocked until profile-aware receipts and linked acceptance are implemented.

## Recovered reductions

- `K6_C_LTO=2`: C-only whole-program LLVM LTO; retain the assembly-called
  `km_run` symbol, no Rust linker-plugin LTO. Default 0; thin LTO is option 1.
- `K6_COMPACT_UI=1`: reuse the existing transparent bitmap fonts, compact
  text drawing, glyph/page compositor and supported UI formatting paths.
  Requires existing ASCII font subset, not arbitrary full Unicode.
- `K6_RASTER_PACKBITS=1`: shared page renderer for default and stored boot
  logos and lossless built-in bitmap compression. Original built-in asset
  1,024 bytes becomes 340 bytes; decoder uses a 128-byte row.
  Requires compact UI and raster boot. No change to stored theme/logo format.

Late overlay function runs before first link and after branding regeneration.
Refuse a previously generated Aura source tree rather than silently mixing
non-reversible transforms. No automatic resets. Keep this separate from the
original FD6818 preservation profile and existing four-pack artifacts.

## Measured links, not released firmware

All builds used the isolated lab worktree from the prior link checkpoint,
with protected RAM0 stack, KUL2, live serial/remote UI and Scan DSP. The
four-pack additionally enabled Designer and FSK/Data (including configurable
FSK), using the existing Data pack's no-native-FM setting. No Inbox/PWM in
these measurements: native Inbox restoration and its TIM17 coexistence with
IQ are still outstanding. The link limit is 122,368 B (512 B reserve).

| Profile | Flash used | Over release ceiling | Main stack reservation | Module arena |
|---|---:|---:|---:|---:|
| Guarded Base + Scan, before reductions | 130,956 | 8,588 | — | 11,776 |
| Optimized Base + Scan | 124,404 | 2,036 | 6,672 | 11,776 |
| Optimized Base + Designer + Scan + Data | 132,972 | 10,604 | 6,288 | 11,776 |
| Same four-pack + experimental channel/settings system pages | 132,976 | 10,608 | 6,288 | 11,776 |

The Base+Scan optimization saves 6,552 bytes. The four-pack adds 8,568 bytes
relative to that profile; this is a combined link delta, not a direct per-pack
size attribution. All three optimized links passed the existing protected-RAM
layout audit: RAM0 used 3,560 B, 280 B unused; stack sizes are static reservation,
not physical high-water measurements. All exceeded the flash gate. No installable
candidate was produced and no radio contacted.

Channel/settings pages shrink the two renderer symbols by about 1,324 B, but
page loader, dispatch and installer overhead erase this benefit in the combined
profile (+4 B). The lab-only change accepting RAM0 stack for channel-page build
was not committed. Do not promote the external pages simply for size savings.

Logs: `/tmp/flux-base-scan-compact-link.log`, `/tmp/flux-fourpack-scan-link.log`,
`/tmp/flux-fourpack-scan-pages-link.log`. Four-pack ELF snapshots in `/tmp/flux-fourpack-scan-compact.elf`
and `/tmp/flux-fourpack-scan-pages.elf` for further symbol attribution.

## Validation and remaining work

47 focused tests pass, including actual Rust compact renderer and optimized
renderer pixel/cursor parity against embedded-graphics with four fonts, ASCII
characters, multiple geometries/inks, newlines and non-ASCII fallback; glyph
page and raster model parity; real formatter tests; theme/Designer source and
native theme package regressions; fail-closed size profile gates. This does
not establish on-radio LCD, runtime latency or stack high-water parity.

The four-pack budget needs structural work, not merely another small compiler
flag. Largest symbols include foreground key/UI dispatch, module rendering,
theme reader, resident Scan and its IQ acquisition. Next isolate per-service
linked costs and look at shared host rendering and code placement; preserve
existing functions and ABI. Restore native Inbox/PWM and timer ownership
explicitly. Do not gate out Data/Designer to label a reduced image a release.
