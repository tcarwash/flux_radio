# Flux K6: native Inbox UI sharing follow-up (2026-11-29)

## Scope and measured result

An isolated, **opt-in** full-feature FD6818B K6 build (Base + Designer + Scan + Data, native Inbox, TIM17_CH1N PB7 flashlight breathing, FSK configuration controls, raster splash, API27 mailbox, KUL2 and remote UI) was rebuilt from the pinned Aura source. No features were removed; the normal Base default and physical radio were not changed.

| Matched profile | Flash used (122,880-byte ceiling) | Flash free | Delta |
| --- | ---: | ---: | ---: |
| Prior consolidated build, `50c21865` | 121,608 B | 1,272 B | Baseline |
| Native Inbox shared text helper | 121,540 B | 1,340 B | 68 B saved |
| Shared text helper + direct `DrawTarget::fill_solid` background clear | **121,524 B** | **1,356 B** | **84 B saved** |

Only `firmware/k6-aura/native-inbox.rs` changes. Its twelve `Text::new(...).draw(lcd)` labels now use a single non-inlined `put_line` helper. All labels, fonts, coordinates, order, native UI events, the C-backed notification copy/validation and the local-only ACK/delete action boundary are retained. Replacing the old styled Rectangle clear with the existing `fill_solid` path recovers the last 16 bytes. The helper does not add an allocation or new API.

RAM0 free remains **352 B**, shared C resident remains **976 B**, module arena **11,776 B**, reserved main stack **5,344 B**, and there are still **six API27 callbacks**. The release budget remains short of the 1.5 KiB preferred minimum by **180 B**, or 2 KiB by **692 B**. The 512-byte laboratory gate is comfortably passed but the 1.5–2 KiB release goal remains open.

## Reproduce and qualification

Run in this worktree, without hardware access:

```sh
K6_C_LTO=2 K6_RASTER_PAGE_RENDER_OPT=1 K6_RASTER_PACKBITS=1 K6_TEXT_DRAW_ITER_OPT=1 \
  sh tools/k6_inbox_c_lto_build.sh inbox-shared-clear
```

- Full image: `.local/inbox-base-cost/inbox-shared-clear/flux-inbox-base-inbox-shared-clear.bin`.
- SHA-256: `7a93a8be786141aa464fa242ce1d72fea721097d9ad3239f85b427a3110118c7`.
- Build ID: `a91420d8da2d9010`.
- Exact linked ELF: `firmware/k6-aura/build/aura-fd6818b-port/target/thumbv6m-none-eabi/release/aura` (this path is overwritten by subsequent full builds).
- Exact-image audit evidence: `.local/inbox-base-cost/inbox-shared-clear/exact-image-audit.json`.
- Focused `pytest` sweep: **30 passed**, including `tests/test_k6_native_inbox_compact_draw.py` and existing native Inbox/builder, raster, compact text, C LTO and TIM17 regression suites.
- `k6_firmware_readiness.py` exact-image audit (run with the preexisting `~/.local/share/flux-rf-venv/bin/python` to access Unicorn): **PASS** for physical-key Inbox ACK/# dismiss with no virtual SPI mutation, trusted packet failure deduplication, all six compiled API27 module scenarios, and virtual cable KUL2 install/readback/remove. Module main-stack margin 2,680 B; cable 2,176 B. All link ownership/layout/ELF-byte identity checks passed.
- Independent `tools/k6_hotkey_fullboard.py` against the same image: **five cases PASS**, including default BAND/SURF, reassigned BAND/Scan, installed SIDE1 module, MENU/CATALOG, and missing SURF protection. Evidence: `.local/inbox-base-cost/inbox-shared-clear/hotkeys.json`.

## Rejected bounded experiments

The TIM17 animation's arithmetic-only rewrites preserved all 40,000 phase steps and all 131,071 possible two-u16 sums, but **increased** the full image to 121,624 B and 121,640 B, respectively; both changes were reverted. Compiling the native Inbox's C copy/action object with `-flto=full` similarly increased the shared-text build to 121,564 B; that change was reverted. Sharing the ordinary boot and FLASH? headline frame compiled at 121,508 B, just 16 B smaller than the selected release candidate, but required an extra generated-overlay script, builder option, and special branding/relink handling. It was reverted as too much maintenance for that saving; both normal and manually inlined variants were measured. A separate read-only Antigravity code-reduction review timed out without verified findings; no worker changes were accepted.

## Release boundary and follow-up

**Simulator-qualified; not hardware-qualified or release-ready.** No TX, flashing, physical SPI, radio configuration, signing or Base-default change was made in this pass. Still to verify on physical radio: boot/VFO/Designer/Scan/Data, unread VFO badge missing in prior tests, native Inbox MENU ACK/# dismiss and TIM17 LED-off/manual LIGHT override, settings and KUL2 persistence, serial ownership, RX/audio, PTT/TIM14 watchdog/interrupt timing and power-cycle recovery. These remain open in the main checkout's ignored `plan.md`.
