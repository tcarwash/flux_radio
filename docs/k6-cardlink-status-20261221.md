# CardLink three-target readiness and air-test path (2026-12-21)

Branch: `claude/project-thread-91huty` (worktree `/storage5/dev/flux-cardlink-e2e`, off local `main`).
Nothing is flashed, keyed, pushed or merged into `main`.

## Summary

CardLink firmware, module APIs, and target abstractions now build and pass host/emulator verification across **all three targets**:
1. **Bench K6 (`k6-fd6818b`, `0x4829`)** — `Base+Data` pack + `cardlink.k6m`
2. **Orange K6 (`k6-fd6818`, `0x4819`)** — `fsk_raw` enabled permanently in `config/k6-targets.json`, `K6_ORANGE_FSK=1` and `K6_ORANGE_FSK_TX=1` enabled by default in `build-fd6818.sh` (with cold-worktree staging fixed), and `Base+Data` packable via `tools/k6_pack_build.py --target fd6818`
3. **UV-21 (`uv21-slim` / `uv21-generic`, AT32F421 + BK4829 `0x4829` + ST7735 RGB565)** — U2M API promoted append-only to **Level 3** (`key_identity`, `lcd_rgb565_row`, guarded `tx_on`/`tx_off` under `wdt.c` `txdog` + band-lock, `fsk_configured`, and KUL2 PXK6 `card_count`/`card_read_slot`/`card_store` at IDs `224..233`), plus PIC `-fropi` `cardlink.u2m`

All three targets share the portable `-fropi`-clean CardLink protocol engine in `c/common/cardlink_protocol.h` (stop-and-wait `BEGIN`/`DATA`/`END` + `ACK`/`NAK`, FIFO byte-order tolerance via `c/common/cardlink_rx.h`, whole-record CRC32 verification, passive-RX fallback, and receive-only startup FSK probe) as well as updated `flux_v1_t` shims (`c/common/flux_v1_k6_shim.c` and `radios/uv21-reference/flux_v1_uv21_shim.c`).

## Verified builds (not committed)

| Target | Profile / Artifacts | Flash / RAM Result | Build ID |
|---|---|---|---|
| `k6-fd6818b` (`0x4829`) | `Base+Data` pack + `cardlink.k6m` (~6.9 KB) | 105,284 B / 122,880 B (17,596 B free); RAM0 296 B free; stack reserve 5,656 B | `d91b6a6e08ee4fb7` |
| `k6-fd6818` (`0x4819` Orange) | `Base+Data` pack + `cardlink.k6m` (~6.9 KB) | 104,832 B / 122,880 B (18,048 B free); RAM0 296 B free; stack reserve 5,656 B | `8cdf6b3c4727b6a2` |
| `uv21-slim` (`0x4829` BK4829) | `base.bin` (`UM_LEVEL 3`, `FLUX_UV21_CONFIG_FSK=1`) + `cardlink.u2m` (7,462 B) | 43,136 B / 61,440 B (18,304 B free); >2 KiB static RAM headroom; 4,826 B module scratch | `flux-4e43d3f0` |
| `uv21-generic` (`0x4829` BK4829) | `base.bin` (`UM_LEVEL 3`, stub FSK) | 61,416 B / 61,440 B; startup probe fails closed (`NO CONFIG FSK IN FW`) | `flux-4e43d3f0` |

## Gap resolution status

1. **Shared portable protocol & `flux_v1` shims.** Done. `c/common/cardlink_protocol.h` unifies sender, receiver, startup FSK probe, and `flux_v1_t` execution across K6M (`.k6m`) and U2M (`.u2m`). `flux_v1_k6_shim.c` now wires `fsk_configured` RX polling and `0x190000` PXK6 slot enumeration; `flux_v1_uv21_shim.c` maps U2M Level 3 directly.
2. **Orange K6 (`0x4819`) target & packing.** Done. `fsk_raw` is permanently declared on `k6-fd6818`; `build-fd6818.sh` materializes missing `K6_AURA_WORK` directories before symlink staging and defaults `K6_ORANGE_FSK=1`, `K6_ORANGE_FSK_TX=1`, and `K6_CONFIG_FSK=1` (with `K6_ORANGE_FSK_TX=0` retained for RX-only gating); `k6_pack_build.py --target fd6818` packs `out-fd6818`.
3. **UV-21 (`0x4829` BK4829 + ST7735 RGB565) bidirectional CardLink.** Done in firmware and `.u2m`. `uv21-slim` exposes U2M Level 3 with guarded FSK TX under `wdt.c` `txdog` + band-lock, automatic post-module RF/FSK disarm in `umod.c`, KUL2 card slots `224..233` (`fs list` reports `kind=card`), `key_identity`, and full-color RGB565 row-streaming previews.
4. **4-pack / full-resident flash limits.** Unchanged by design: K6 4-pack (`K6_CONFIG_FSK=0`) and `uv21-generic` (`FLUX_UV21_CONFIG_FSK=0`) both fail closed at entry via the receive-only startup probe (`NO CONFIG FSK IN FW`). Use `Base+Data` on both K6s and `uv21-slim` on UV-21 for air testing.
5. **Earlier `main` host-test comparison.** Completed in the sibling checkout (`wt-old` `0e60528f`: 2,774 passed / 191 failed vs `wt-main` `1b058f30`: 2,850 passed / 191 failed; +76 passing new tests, zero regressions). Local `main` is not pushed yet; RAM0 FM channel table fix is pushed on `origin/claude/project-thread-68y5pz` (`a00639a2`).

## Remaining gates before physical air testing

- Connect UV-21 on dummy load alongside Bench K6 and Orange K6 (both K6 dummy loads already confirmed).
- Review and approve the bounded three-radio dummy-load procedure (`docs/k6-cardlink-two-radio-plan-20261221.md`), acquire `~/.cache/flux/bench.lock`, take SPI/NOR backups and VFO snapshots before any flash or keying, and verify full post-run restoration before releasing the lock.
