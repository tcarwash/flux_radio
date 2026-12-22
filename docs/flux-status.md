# Flux Radio Status

Updated: 2026-12-19 22:14 PT
Repo: /storage5/dev/ag7su-blowfang (tyler-ldesktop)
Primary checkout: claude/project-thread-qfu3h3 (0cc66ed3, clean)
Prior main ref: 01765a70 (origin/main: 0e60528f; local main ahead, not pushed)

## Done
- SURF accelerating UP/DOWN hold on main (0e60528f); log scale in main; SURF IQ dropped.
- UV-21 port (claude/project-thread-9sl9lc) merged into main (e15e57fc); blowfang-uv21-reference-20261208 stays pinned.
- Flash trim (claude/project-thread-i05vfe: 4ce6c87d, 4b92ce7d) merged into main (3daffdcc).
  - Cable-only 4-pack: 122,344 B -> 120,252 B (2,628 B free against 122,880 B limit; 512 B min margin; RAM0 3,528 B used / 312 B free; stack reservation 4,272 B).
  - K6_SIZE_TRIM=1 defaults on for native Inbox builds (K6_SIZE_TRIM=0 restores prior image).
  - Host tests (`pytest tests -k "k6 or theme or flux"`): 2,767 passed, 198 failed on both branch and main (same failing tests). Teardown errors: 98 on branch vs 97 on main; extra error (`test_workbench_audio_status_reboot`) passes its assertions and fails in an unrelated plugin leftover-thread check (reproduces on main when run alone).
  - Emulator checks (`k6_size_trim_compare.py`, `k6_hotkey_fullboard.py`, `k6_surf_launch_fullboard.py`) and `tests/test_k6_size_trim.py` passed. Simulator/emulator only; not flashed to hardware.
  - Pre-existing issues on main (unchanged): non-Data packs hit `RAM0 reserve breached` at native Inbox link gate; `K6_AURA_RESET_GENERATED=0` rebuilds fail with `missing module key_down callback`.
- Module API v1 and level 33 key identity on claude/project-thread-qfu3h3 (pushed through c978fc8d; not in main). Merge note: keep both `apply-size-trim.py` and `apply-key-identity-v33.py` after `apply-flash-dedup.py` in `firmware/k6-aura/build-fd6818b.sh`.
- KUL2 ID 32 identified and level-34 namespace reserved on claude/project-thread-qfu3h3 (e1022405):
  - Bench K6 ID 32 (345 B, SHA-256 `72b775ec5bec`, CRC32 `0x8e222fd3`) is a leftover `K6T` v9 theme (`custom-11-0000000000000000-l0...`) from the 2026-12-11 extended-ID checkpoint (`f958b65c`). It is not a firmware system record; `tools/k6_install.py` and `tools/k6_store.py` label any ID >= 32 as `protected Internal object` / `System record`.
  - Reserved IDs 192..223 (`0xC0..0xDF`) in `c/k6/user_object_ids.h`, `tools/k6_user_object_ids.py`, and `docs/flux-v1-level-map.md` (`KU_OBJECT_MODULE_STORE_BASE = 192u`, `KU_OBJECT_MODULE_STORE_COUNT = 32u`). Verified empty in all 10 SPI backups on tyler-ldesktop; clear of ID 32, Dec 11 emulator test IDs (32, 100, 253, 254), `KU_OBJECT_INBOX` (240), and `KU_OBJECT_MEM_GROUPS` (241).
  - Targeted tests passed: `pytest -q tests/test_k6_mem_groups_c.py tests/test_k6_inbox_store_ownership.py` (16 passed).
- Bench K6 runs level-33 build (build ID 61b6fc2c41497ca4).
- CardLink cross-radio step 1 on claude/project-thread-qfu3h3: added `pxk6_card_render_rgb565_row()` (RGB444-to-RGB565 row-streaming renderer for UV-21 color panels) in `c/k6/card_record.h`/`c/k6/card_record.c` plus host test `tests/host_flux_v1/test_pxk6_rgb565_row.c` (passed; `tests/test_k6_cardlink_receiver.py` passed).
- Raised `KM_LEVEL` to `33` under `K6_KEY_IDENTITY` in `c/k6/k6_mod.h` on claude/project-thread-qfu3h3 (`39fa1bed`; mode/mailbox/OTA tests passed). `tools/k6_build.sh` and `tools/k6_build.py` now forward `-DK6_KEY_IDENTITY=1` (`cc -E` verified `KM_LEVEL == 33`).
- Added passive UV-21 CardLink RX reassembly + RGB565 row-render host test (`tests/host_flux_v1/test_uv21_cardlink_rx_color.c`, passed; `test_k6_targets.py` and `test_k6_cardlink_receiver.py` passed).
- Added opt-in Orange K6 (`0x4819`) FSK capability gate (`firmware/k6-aura/apply-orange-fsk.py`, `build-fd6818b.sh`, `build-fd6818.sh`, and `tests/test_k6_orange_fsk_gate.py`; 55 passed); TX stays gated behind `K6_ORANGE_FSK_TX=1` and 4800 TX stays `fd6818b`-only.
- Extracted shared passive CardLink RX reassembler (`c/common/cardlink_rx.h`) and drafted UV-21 RGB565 RX module (`radios/uv21-reference/mod/cardlink_rx_color.c`); dry-merged `main` and `claude/project-thread-qfu3h3` in a temp worktree keeping both `apply-size-trim.py` and `apply-key-identity-v33.py`.
- Dry-integrated K6 4-pack build with `K6_SIZE_TRIM=1` + `K6_CONFIG_FSK=1` linked at **125,180 B** (exceeds 122,880 B limit by **2,300 B**; `.ram0` 3,604 B); `build-fd6818.sh` (`K6_ORANGE_FSK=1`) hit a staging symlink collision (`rc=128`) in the temp worktree.

- Fixed `build-fd6818.sh` staging symlink guard on `claude/project-thread-qfu3h3` (`0f73eeae`); slim Base+Data CardLink profile recommended for the 2,300 B 4-pack overrun.

## In Flight
- Level 34 storage (`store_read` / `store_write`): optional `flux_v1_k6_set_store()` backend wired in `c/common/flux_v1_k6_shim.c` and verified with `test_flux_v1_k6_shim.c` + `test_level34_kul2_store.c`; Aura Rust `k6_api_t` level-34 binding still pending.

## Blocked
- Live key probe / mutation error -103 (corrected from "bad tag"): `c/k6/k6_lib.c:125` shifts `km_live_lib_verify()` errors by -100, so -103 is `KM_BAD_HDR` (-3), not `KL_BAD_TAG` (-3 unshifted) or `KM_BAD_TAG` (-104). Observed in `.local/keyid/load2.log` (slot 1) and `.local/keyid/load3.log` (slot 18).
  - **No `K6_OTA_SERVICE=1` or SipHash required:** `K6_OTA_SERVICE=1` and SipHash are only for the `ota` pack (over-the-air RF module uploads and nonce-based key proofs). Level-33 `key_identity`, live serial module installs (`LIB_COMMIT`), CardLink, and level-34 storage work in the default cable-only (`-DKM_CABLE_ONLY`, CRC32) build. Both `.local/keyid/load2.log` and `.local/keyid/load3.log` passed the live handshake (`live serial: 7168 B staging, API 33, storage protocol 5`) before hitting `-103`.
  - Fix required:
    1. `c/k6/k6_mod.h` already raises `KM_LEVEL` to `33` under `K6_KEY_IDENTITY` on `claude/project-thread-qfu3h3` (`39fa1bed`). Next: forward `K6_KEY_IDENTITY=1` as `-DK6_KEY_IDENTITY=1` in `tools/k6_build.sh` and `tools/k6_build.py` (not applied yet).
    2. Keep the normal cable-only build with `K6_NATIVE_INBOX=1` and `K6_SIZE_TRIM=1` (no SipHash overhead needed).
    3. Use a `KM_F_LIB` envelope for `LIB_COMMIT` (0x7b); `flags = 0` probe images belong to the legacy cable path.

## Decisions
1. Merged claude/project-thread-9sl9lc into main (e15e57fc).
2. Merged claude/project-thread-i05vfe into main (3daffdcc).
3. Identified bench K6 KUL2 ID 32 as leftover Dec 11 K6T v9 theme and reserved IDs 192..223 for level-34 module storage on claude/project-thread-qfu3h3 (e1022405).
4. Back up flux-live-default Catalog edits; prune 35 worktrees and 121 local branches.

## Next
- Forward `K6_KEY_IDENTITY=1` as `-DK6_KEY_IDENTITY=1` in `tools/k6_build.sh` and `tools/k6_build.py` on claude/project-thread-qfu3h3; rebuild cable-only with `K6_NATIVE_INBOX=1` and `K6_SIZE_TRIM=1` (no `K6_OTA_SERVICE=1` or SipHash needed), back up bench K6 under `~/.cache/flux/bench.lock`, flash, and verify level-33 `key_identity` on hardware.
- Implement level 34 `store_read`/`store_write` using base ID 192 (192..223) with collision/bounds guards, 4 KiB sector accounting, and a host test; update `tools/k6_install.py` and `tools/k6_store.py` labels for IDs 192..223.
- Push local main (and claude/project-thread-qfu3h3) to origin when ready.
- Virtual keys, sound, themed screen, inbox_post, SURF and POCSAG pilots.

## qfu3h3 branch snapshot (2026-12-20, merged)


TL;DR: Branch `claude/project-thread-qfu3h3` (`33f33645`, 16 commits ahead of origin) is clean and green on host tests (17 pytest cases + C shim suites), with `CARD LINK` live-loaded into KUL2 slot 1 on `tyler-ldesktop:/dev/ttyACM1` (build `61b6fc2c41497ca4`). Orange K6 (`0x4819`) on `tyler-thinkpad:/dev/ttyACM1` has not been flashed yet due to SSH port-22 refusal and missing `pyserial`/checkout on that host.

### Compatibility Layer & Catalog State
- Shared `flux_v1_t` contract (`c/common/flux_mod_v1.h`) and K6 shim (`c/common/flux_v1_k6_shim.c`) scoped to K6 (`0x4829`) and Orange K6 (`0x4819`); `FLUX_CAP_RGB565_ROW` removed from the shared layer.
- UV-21 (`U2M`) row-blit adapter isolated in `radios/uv21-reference/flux_v1_uv21_shim.{h,c}` (`flux_v1_uv21_rgb565_row()`).
- `c/k6/mod/cardlink.c` gates RX, TX, and `card_store` via capability helpers; TX on Orange K6 stays behind opt-in `K6_ORANGE_FSK_TX=1`.
- `required_caps` metadata added to `config/flux-catalog.json` and `radios/uv21-reference/catalog.json`; `tools/flux_catalog_filter.py` wired into `ModuleStore.catalog()` and the CLI `list` command.

### Bench & Hardware State
- `tyler-ldesktop:/dev/ttyACM1` (B-chip K6, `0x4829`): Lock held via `~/.cache/flux/bench.lock`; KUL2 `53,248 / 516,096 B` allocated (`462,848 B` free); `CARD LINK` in slot 1 (6,271 B); last live probe reported a module actively running.
- `tyler-thinkpad:/dev/ttyACM1` (Orange K6, `0x4819` via AIOC): Lock created; idle; not flashed/loaded; no `pyserial` or repo checkout; SSH port 22 refused.

### Verification
- `pytest -v tests/test_catalog_required_caps.py tests/test_k6_orange_fsk_gate.py tests/test_k6_cardlink_receiver.py`: 17 passed in 6.61s.
- Host C shim tests (`test_flux_v1_k6_shim.c`, `test_flux_v1_uv21_shim.c`): compiled with `-Wall -Wextra -Werror` and passed.

### Remaining Work
1. Push `claude/project-thread-qfu3h3` (and reconcile `main`) to `origin`.
2. Transfer `firmware/k6-aura/out-fd6818/flux-fd6818.bin` + `cardlink` bundle to `tyler-thinkpad` (or attach Orange K6 to a host with `pyserial`), flash under `bench.lock`, and run RX-before-TX CardLink pair tests.
3. Prune stale worktrees/branches after confirming backups.
