# Flux Radio Status (2026-12-20)

TL;DR: Branch `claude/project-thread-qfu3h3` (`33f33645`, 16 commits ahead of origin) is clean and green on host tests (17 pytest cases + C shim suites), with `CARD LINK` live-loaded into KUL2 slot 1 on `tyler-ldesktop:/dev/ttyACM1` (build `61b6fc2c41497ca4`). Orange K6 (`0x4819`) on `tyler-thinkpad:/dev/ttyACM1` has not been flashed yet due to SSH port-22 refusal and missing `pyserial`/checkout on that host.

## Compatibility Layer & Catalog State
- Shared `flux_v1_t` contract (`c/common/flux_mod_v1.h`) and K6 shim (`c/common/flux_v1_k6_shim.c`) scoped to K6 (`0x4829`) and Orange K6 (`0x4819`); `FLUX_CAP_RGB565_ROW` removed from the shared layer.
- UV-21 (`U2M`) row-blit adapter isolated in `radios/uv21-reference/flux_v1_uv21_shim.{h,c}` (`flux_v1_uv21_rgb565_row()`).
- `c/k6/mod/cardlink.c` gates RX, TX, and `card_store` via capability helpers; TX on Orange K6 stays behind opt-in `K6_ORANGE_FSK_TX=1`.
- `required_caps` metadata added to `config/flux-catalog.json` and `radios/uv21-reference/catalog.json`; `tools/flux_catalog_filter.py` wired into `ModuleStore.catalog()` and the CLI `list` command.

## Bench & Hardware State
- `tyler-ldesktop:/dev/ttyACM1` (B-chip K6, `0x4829`): Lock held via `~/.cache/flux/bench.lock`; KUL2 `53,248 / 516,096 B` allocated (`462,848 B` free); `CARD LINK` in slot 1 (6,271 B); last live probe reported a module actively running.
- `tyler-thinkpad:/dev/ttyACM1` (Orange K6, `0x4819` via AIOC): Lock created; idle; not flashed/loaded; no `pyserial` or repo checkout; SSH port 22 refused.

## Verification
- `pytest -v tests/test_catalog_required_caps.py tests/test_k6_orange_fsk_gate.py tests/test_k6_cardlink_receiver.py`: 17 passed in 6.61s.
- Host C shim tests (`test_flux_v1_k6_shim.c`, `test_flux_v1_uv21_shim.c`): compiled with `-Wall -Wextra -Werror` and passed.

## Remaining Work
1. Push `claude/project-thread-qfu3h3` (and reconcile `main`) to `origin`.
2. Transfer `firmware/k6-aura/out-fd6818/flux-fd6818.bin` + `cardlink` bundle to `tyler-thinkpad` (or attach Orange K6 to a host with `pyserial`), flash under `bench.lock`, and run RX-before-TX CardLink pair tests.
3. Prune stale worktrees/branches after confirming backups.
