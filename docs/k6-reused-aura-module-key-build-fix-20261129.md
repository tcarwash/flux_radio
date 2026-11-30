# Reused Aura module-key overlay build repair (2026-11-29)

A normal local `main` invocation of `python3 tools/k6_pack_build.py base designer scan data --no-iq` failed after "Applied callsign and dual-watch status labels":

```
app/settings_ops.rs: missing or ambiguous module key anchor
```

The root cause was a mismatch between the older generated Aura sources in the reused, ignored `firmware/k6-aura/build/aura-fd6818b-port` checkout and three tracked overlay patchers. The reused source already had module labels in compact `w.write_str` form and a **two-argument** `keyfn::step_assignment(cur, up)`; the current `apply-module-key-actions.py` only recognized unpatched `clamp_step`/format anchors or its new **three-argument** SURF-aware helper.

Fixes:
- `apply-module-key-actions.py` now upgrades the known old two-argument settings call and corresponding `app/keyfn.rs` helper to pass `item == SettingItem::BandShort`, preserving the installed-SURF-only BAND=9 option. It inserts the missing legacy-SURF display guard into already compact-formatted settings labels; accepts the complete current guard; and rejects duplicates, partial guards and unknown source layouts.
- `apply-action-beep.py` recognizes the earlier action-beep hook after module key extensions have changed its long-press availability arm. It rejects malformed or duplicated hooks.
- `apply-host-feature-trim.py` recognizes both two- and three-argument module-key calls, rather than incorrectly reapplying an upstream clamp-step rewrite.

The source patcher was run twice successfully against the reused generated checkout. `tests/test_k6_module_key_reused_generated.py` isolates the actual tracked patcher transformations into synthetic source fixtures and checks fresh, older compact, already-upgraded, malformed/duplicate and rerun cases without touching physical hardware or requiring an ignored generated checkout. Existing hotkey and pack tests remain in scope.

Repro:

```sh
cd /storage5/dev/ag7su-blowfang
python3 -m pytest -q tests/test_k6_module_key_reused_generated.py \
    tests/test_k6_hotkey_fullboard.py tests/test_k6_pack_build.py tests/test_k6_pack_matrix.py
python3 tools/k6_pack_build.py base designer scan data --no-iq \
    --output /tmp/flux-k6-module-key-pack-20261129
```

Three successive full pack builds succeeded in the same reused Aura checkout. Output: `/tmp/flux-k6-module-key-pack-20261129`, with `firmware.bin` size **119,584 bytes**, **3,296 bytes** free within 120 KiB, and the four included modules SURF, Explore Scan, Cardlink and FluxTNC. First hash: `2d506bc25ad958ea923eedc47eed08eb39fd97fc4c395c25993475cf6f36159e`; second hash `654d2da05594598aee7c522b89076a9b6da251493cd949bd4597389f4042e6fb`; third/final hash `15ad8f636cb23d97b1dce599db6ed2bb6c25518a8d2b97a19c58a17538f5ce3c`.

**Residual repeatability note:** comparison of the second and third binaries shows **8 differing bytes at offset `0x1d2c0..0x1d2c7`, the embedded build-ID field**. All remaining 119,576 bytes are identical. The generated (ignored) `app/keys.rs` and `app/pager.rs` source hashes continue to change between builds, while `app/settings_ops.rs`, `app/keyfn.rs` and `flash_map.rs` remain stable. Resolving that source-churn/build-ID reproducibility is separate from this fatal build repair. The compiled hotkey emulator harness is not applicable to this lean cable-only pack image: its profile verifier expects a linked Rust `K6MB_BUS` (native-Inbox profile) and rejects the image before exercising scenarios; this is not a hotkey test failure.

Regression tests in the Flux Python virtual environment: 34 passed, 1 skipped, and one unrelated existing web-catalog expectation failed. `tests/test_k6_build_jobs.py::test_theme_used_by_build_job` expects a Scan-only profile to request `--iq`, whereas the pack planner intentionally requests `--no-iq`. It is outside this build-anchor fix and was left unchanged. With that one test deselected, the complete selected regression run is green. The first attempt with system Python lacked Flask; the installed Flux virtual environment provides it.

The issue was in build-time patch reuse, **not** the already flashed Inbox candidate. No radio flash, RF transmission, SPI storage modification or origin push was performed during this repair. Previous unrelated uncommitted changes in the main checkout were preserved.
