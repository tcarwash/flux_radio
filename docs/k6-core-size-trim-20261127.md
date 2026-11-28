# K6 Flux resident firmware cleanup (2026-11-27)

Branch: `trim/compact-ui-20261127`, based on `7e1f3d05`. Isolated worktree: `/storage5/dev/flux-trim-ui-20261127`.

This work intentionally **does not change Sotto, GP0, mic, FSK, TX, or radio control code**. No RF tests, serial interactions, flashing, pushing or mainline merges were performed.

## Changes

- `tools/k6_pack_build.py`: use the 95-character ASCII ProFont subset for all catalog packs instead of only Data. This retains ASCII UI glyphs and does not remove Scan/Designer/Data features. Test non-ASCII theme rendering separately before claiming full parity.
- `firmware/k6-aura/apply-compact-format.py`: replace remaining elementary `write!` formatting for TX time, voltage, and menu labels with existing compact decimal writer/direct string writes. Patch application twice succeeded; the Rust builds compiled.
- `firmware/k6-aura/designer-render.rs`: replace pixel-by-pixel screen clearing and horizontal span generation with `DrawTarget::clear()` and `fill_solid()` with equivalent geometry. Device framebuffer pixel-parity test remains desirable.
- `firmware/k6-aura/apply-native-fm-state-gate.py`, `apply-host-feature-trim.py`, `build-fd6818b.sh`: conditionally omit native FM state and associated UI methods in `k6_no_native_fm` builds, preserving the FM-on Scan configuration and cable record access. The existing Data pack policy **already disables native FM**; this patch does not introduce that policy or disable additional features in the measured full profile.

## Matched measurements

All images built locally using the same source baseline, CE profile and `--no-iq`. All sizes are linked application flash bytes, not SPI/module storage. Build receipts are under `firmware/k6-aura/out-pack-*` in this worktree; historical baseline receipts are under `/storage5/dev/flux-trim-app-20261127/firmware/k6-aura/out-pack-*`.

| Configuration | Before (bytes) | After (bytes) | Flash saved | Other result |
| --- | ---: | ---: | ---: | --- |
| Base+Scan+Designer+Data, native FM off | 117,688 | 117,372 | **316 B** | `.bss` 17,584 to 17,508 B (**76 B saved**) |
| Base, IQ off, font+format changes (before FM gate) | 94,420 | 92,352 | **2,068 B** | Full glyph subset accounts for 2,040 B of this change |
| Base+Scan+Designer, FM on, combined source | — | 114,664 | — | Successful feature-enabled compile, not a measured before/after claim |

Full build A/B of each change: compact-format **28 B**; Designer drawing **192 B**; FM-state gating **96 B**. These increments sum to 316 B in the matched four-pack build. The font subset was already enabled in that full configuration and adds no further savings there.

MCU application hard limit: **122,880 bytes**. Combined four-pack result leaves **5,508 bytes** free. Individual modules and SPI storage have separate budgets.

## Validation

- `python3 tools/k6_pack_build.py scan designer data --no-iq --output firmware/k6-aura/out-pack-final-trim` — successful.
- `python3 tools/k6_pack_build.py scan designer --no-iq --output firmware/k6-aura/out-pack-final-fm-enabled` — successful; native FM retained.
- `python3 tools/k6_pack_build.py base --no-iq ...` — successful before and after font/format changes.
- Repeated source patch application and repeated Data build — successful.
- Focused pytest selection (`test_k6_theme_package`, `test_theme_meter`, `test_theme_splash`, `test_k6_theme_tx_sim`, `test_k6_pack_build`, `test_k6_pack_matrix`, `test_k6_feature_packs`, `test_k6_flash_policy`, `test_k6_host_feature`, `test_k6_scan_service_build`, `test_k6_build_identity`), excluding one preexisting failed test: **49 passed, 1 skipped, 1 deselected**.
- `tests/test_theme_meter.py::test_meter3_invalid_tokens_rejected` fails identically on the original unchanged branch; not introduced by these edits.
- Additional web UI `test_k6_store_profiles.py` tests cannot run here: optional `flask` dependency is missing (12 environment failures).

## Follow-up / do not regress

- Avoid removing shared cable, KUL2, TX watchdog, module ABI, or FM CPS record handlers. Non-ASCII font requirements should be explicitly verified against supported themes and messages.
- Test Designer pixel equivalence on real LCD or a framebuffer fixture before shipping.
- Reconsider separate Scan/Data Native FM policy: `tools/k6_pack_build.py` currently sets `K6_NATIVE_FM=0` when Data is selected, even if Scan is present; this behavior predates these trims.
- Record a current IQ-enabled and live-serial build matrix separately. Do not extrapolate the above `--no-iq` numbers to the experimental Sotto/API31 image.
- The source is preserved on an isolated branch; **no mainline merge or radio flash** is part of this checkpoint.
