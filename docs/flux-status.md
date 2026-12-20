# Flux Radio Status

Updated: 2026-12-19 20:35 PT
Repo: /storage5/dev/ag7su-blowfang (tyler-ldesktop)
Primary checkout: claude/project-thread-qfu3h3 (c978fc8d, clean)
Prior main ref: df172eb7 (origin/main: 0e60528f; local main ahead, not pushed)

## Done
- SURF accelerating UP/DOWN hold on main (0e60528f); log scale in main; SURF IQ dropped.
- UV-21 port (claude/project-thread-9sl9lc) merged into main (e15e57fc); blowfang-uv21-reference-20261208 stays pinned.
- Flash trim (claude/project-thread-i05vfe: 4ce6c87d, 4b92ce7d) merged into main (3daffdcc).
  - Cable-only 4-pack: 122,344 B -> 120,252 B (2,628 B free against 122,880 B limit; 512 B min margin; RAM0 3,528 B used / 312 B free; stack reservation 4,272 B).
  - K6_SIZE_TRIM=1 defaults on for native Inbox builds (K6_SIZE_TRIM=0 restores prior image).
  - Host tests (`pytest tests -k "k6 or theme or flux"`): 2,767 passed, 198 failed on both branch and main (same failing tests). Teardown errors: 98 on branch vs 97 on main; extra error (`test_workbench_audio_status_reboot`) passes its assertions and fails in an unrelated plugin leftover-thread check (reproduces on main when run alone).
  - Emulator checks (`k6_size_trim_compare.py`, `k6_hotkey_fullboard.py`, `k6_surf_launch_fullboard.py`) and `tests/test_k6_size_trim.py` passed. Simulator/emulator only; not flashed to hardware.
  - Pre-existing issues on main (unchanged): non-Data packs hit `RAM0 reserve breached` at native Inbox link gate; `K6_AURA_RESET_GENERATED=0` rebuilds fail with `missing module key_down callback`.
- Module API v1 and level 33 key identity on claude/project-thread-qfu3h3 (pushed, not in main). Merge note: keep both `apply-size-trim.py` and `apply-key-identity-v33.py` after `apply-flash-dedup.py` in `firmware/k6-aura/build-fd6818b.sh`.
- Per-module storage design in docs/flux-v1-level-map.md (1 KiB per module).
- Bench K6 runs level-33 build (build ID 61b6fc2c41497ca4).

## In Flight
- Level 34 storage (`store_read` / `store_write`): design only. No patch, branch, stash, or host test exists on disk yet (`c/common/flux_v1_k6_shim.c` still returns `FLUX_E_UNSUPPORTED`; `c/k6/user_object_ids.h` only defines 240 and 241).

## Blocked
- Live key probe / mutation error -103 (corrected from "bad tag"): `c/k6/k6_lib.c:125` shifts `km_live_lib_verify()` errors by -100, so -103 is `KM_BAD_HDR` (-3), not `KL_BAD_TAG` (-3 unshifted) or `KM_BAD_TAG` (-104). Observed in `.local/keyid/load3.log` on slot 18.
  - Fix required (not applied yet):
    1. Raise `KM_LEVEL` in `c/k6/k6_mod.h` from max 32 to 33 (or pass `-DKM_LEVEL=33` when `K6_KEY_IDENTITY=1`). `apply-key-identity-v33.py` currently raises only Rust's `module_api_max`.
    2. Build keyed instead of cable-only: `out-fd6818b/` uses `K6_OTA_SERVICE=0` (`-DKM_CABLE_ONLY`, 0 placeholders, `km_capability_proof()` returns `KM_NO_KEY`). Build with `K6_OTA_SERVICE=1` (via `K6_MOD_KEY_FILE` or placeholder + `k6_install.py flash`) and confirm the keyed 4-pack still fits in 122,880 B.
    3. Use a `KM_F_LIB` envelope for `LIB_COMMIT` (0x7b); `flags = 0` probe images belong to the legacy cable path.
- KUL2 ID 32 collision on bench K6: `.local/keyid/load3.log` shows `slot 32 protected Internal object 345 B code, serial 0`. Proposed `KU_OBJECT_MODULE_STORE_BASE = 32` (32..63) collides on slot 0 (SURF). Identify the ID 32 object or choose a verified free base ID before implementing level 34.

## Decisions
1. Merged claude/project-thread-9sl9lc into main (e15e57fc).
2. Merged claude/project-thread-i05vfe into main (3daffdcc).
3. Back up flux-live-default Catalog edits; prune 35 worktrees and 121 local branches.
4. Resolve KUL2 ID 32 collision before writing level 34 storage firmware.

## Next
- Apply `KM_LEVEL=33` on claude/project-thread-qfu3h3, combine with `K6_SIZE_TRIM=1` and `K6_OTA_SERVICE=1`, confirm flash fit, back up bench K6 under `~/.cache/flux/bench.lock`, flash, and verify level-33 `key_identity` on hardware.
- Inspect protected KUL2 ID 32 (345 B) or pick a free base ID, then implement level 34 storage and host test.
- Push local main to origin/main when ready.
- Virtual keys, sound, themed screen, inbox_post, SURF and POCSAG pilots.
