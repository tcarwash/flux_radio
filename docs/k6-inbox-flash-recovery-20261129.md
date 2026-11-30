# Flux K6 native Inbox flash recovery — 2026-11-29

## Scope and size target

Goal: retain every normal Base + Designer + Scan + Data capability, including FSK configuration, raster splash, TIM14 watchdog, KUL2 and the smooth TIM17 notification flashlight, and create at least 1.5–2 KiB of actual spare application flash.

The maximum KD32F328 app image is 122,880 bytes. The standard feature set with native Inbox + TIM17 builds to **122,892 B** (12 bytes over). The standard build does not need Inbox's serial test injector, and it was disabled for all comparisons. All experiments are offline; **the physical radio has not been flashed or used**.

## Experimental flash measurements (matched full feature set)

| Configuration | Linked bytes | Free | Change from baseline |
| --- | ---: | ---: | ---: |
| Base + Inbox + TIM17 baseline | 122,892 | -12 | 0 |
| LLVM function merging | 122,892 | -12 | 0 |
| LLVM machine outlining | 122,892 | -12 | 0 |
| Merge and outlining | 122,892 | -12 | 0 |
| Linker --icf=safe | 122,892 | -12 | 0 |
| Many cold UI/settings noinline calls | 123,296 | -416 | +404 |
| Settings adjust noinline alone | 122,940 | -60 | +48 |
| Settings group noinline | 123,008 | -128 | +116 |
| Standby UI noinline | 123,020 | -140 | +128 |
| UI screen noinline group | 122,908 | -28 | +16 |
| Key handling noinline group | 122,972 | -92 | +80 |
| Serial CPS noinline | 122,892 | -12 | 0 |
| Inline threshold 0 vs baseline 12 | 125,312 | -2,432 | +2,420 |
| Inline threshold 4 | 124,668 | -1,788 | +1,776 |
| Inline threshold 8 | 123,764 | -884 | +872 |
| Inline threshold 16 | 123,012 | -132 | +120 |
| **C ThinLTO** | **122,768** | **112** | **-124** |
| **C full LTO** | **122,632** | **248** | **-260** |

A follow-up opt-in source-formatting experiment was also measured on top
of C full LTO: compact chip hex **+52 B** (122,684 used), DCS octal
**+68 B** (122,700), APRS coordinates **+72 B** (122,704), all
replacements together **+184 B** (122,816), while the tiny About-screen
change saved only **8 B** (122,624). Numeric-equivalence tests for all
16-bit DCS codes and sample coordinates passed, but the source-formatting
changes were **rejected**: three lose flash, and the single 8-byte saving
is not worth another compiled UI variant and release-test burden.

All negative or effectively zero-saving experiments are rejected. A linked image below the physical flash limit but with less than the 512-byte laboratory safety margin remains **unqualified**. To reach 1.5–2 KiB genuinely free, the full C LTO candidate still needs **1,288–1,800 B** further savings without removing capabilities.

## Cross-language C LTO safety finding

The native module loader has a naked Thumb assembly wrapper, km_run_on_stack, which invokes km_run by textual assembly symbol. Compiler LTO doesn't see the edge and discards km_run, producing a linker error. An opt-in-only __attribute__((used,retain)) on km_run resolves it; normal builds are unaffected. Adding Rust linker-plugin-lto caused undefined __aeabi_mem* runtime helpers and is rejected. C LTO with Rust's runtime built normally successfully links.

Use K6_C_LTO=0 (default), 1 (thin), 2 (full) in the guarded builder; never silently enable C LTO for an unqualified firmware.

## Offline qualification of exact full-LTO diagnostic

A smaller native Inbox/TIM17 diagnostic image with FSK configuration controls and raster splash disabled (as in the existing physically known-good diagnostic), and the serial test injector enabled, **successfully compiled** under C full LTO:

- Image 121,660 B, 1,220 B free, RAM0 free 352 B, module arena 11,776 B.
- Build ID 1ab4cb9ead7e10d0.
- SHA256 a531b418bf5f08ae668f63516efd9da585838d5bc685347c2a0168a010832222.
- Full five-suite native Inbox exact-image emulator audit **PASSED**: local Inbox keys, trusted failed-packet events, six API27 module workloads, virtual KUL2 cable install/readback/removal and five hotkey/menu cases.
- Minimum measured emulator stack margin: modules 2,680 B; virtual cable 2,176 B.
- Independent compiled TIM17 hardware-register / manual LIGHT / ACK / resource arbitration test **PASSED**.
- Independent serial Inbox create/dedup and local-only ACK/delete test **PASSED**.
- No RF, physical hardware, SPI user-data changes or flash during these tests.

Evidence: Git-ignored .local/inbox-base-cost/c-full-lto-diagnostic/ (binary, ELF validation JSON, compiled test outputs and logs).

This diagnostic is **not a full feature Base image** and the test results are not physical release qualification. The existing physical K6 remains on known visually improved TIM17 diagnostic build e40d3d2f221b84f3.

## Next savings targets

- Source-level reduction in duplicated UI, settings and resident rendering paths with exact-value/pixel compatibility testing.
- Move truly cold optional functionality into SPI-loaded system modules only when the on-radio integration preserves the user-facing capabilities.
- Restore complete normal options and require >=1.5–2 KiB spare flash, the exact-image emulator matrix, RAM0 and stack qualification, and a separate physical acceptance before promoting Inbox into Base.

Release decision: **do not enable native Inbox by default or flash the near-limit full-image experiment yet.**
