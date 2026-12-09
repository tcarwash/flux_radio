# Flux portability integration: evidence-based checkpoint

**Branch:** `integration/flux-portability-20261208` (isolated worktree).
**Source of architecture decisions:** original [Compare UV21 Custom Firmware discussion](https://chatgpt.com/share/6b18dfa9-b5ec-83e8-b6c2-bd50c1d80ce6), concluded with explicit shared-userland requirements, and authoritative [`flux-portability-goal.md`](flux-portability-goal.md).

## Why this integration exists

The original portability design work began with the UV-21 hardware question and consciously shifted to **one Flux OS across multiple hardware backends**. Its specific early invariants were: 128×64 mono K6 and color displays share semantic widgets but have responsive layouts; keypad inputs normalize to logical actions; existing K6 module ABI and packet/feature-pack behavior stay stable; acquisition, input, audio and display work obey cooperative scheduling; RF settle should be nonblocking; device profiles distinguish simulated vs physical evidence; size impact is measured on real linked binaries, not inferred from added source-code lines. It distinguished upstream SURF, K6 Flux SURF and SURF-IQ. The target is *not* a Flux-branded replica of an upstream radio shell.

The orange FD6818 (REG00 `0x4819`) work had a physically working shared-Flux host but lived on `research/k6-orange-dumper-20261208`; UV-21 and core portability progress lived on `feat/multidevice-display-20261208`. Those are separate Git branch histories with concurrent work. Their best-known source trees must converge without overwriting either active agent's worktree.

## Per-target state after this integration

| Target | Integrated implementation | Verified boundary | Not yet verified |
|---|---|---|---|
| K6 FD6818B | Existing Flux host and feature-pack toolchain | Existing established K6 firmware/module ABI and physical bench history | Cross-target UI parity after shared userland extraction |
| K6 original FD6818 | **Actual shared Flux host**, original RF driver, target-aware pack resolver, KUL2 safety rules, physical target profile and original-chip emulator | Previously physically booted and receiving; SURF and Explore launch; Designer theme and two modules survive reboot. Fresh integrated Base+Scan+Designer builds and emulates. | Live Serial/SURF-IQ; new *integrated binary* not flashed. Data deferred after RX-only research. TX locked. |
| UV-21 V0.06 physical | Active multidevice branch's actual MCU/RF board identification and input/display/RX adapters | Hardware startup, screen and RF ID confirmed by UV-21 team; first shared UI components and emulator | Full Flux userland, module lifecycle, memories, settings, catalog parity, physical TX |
| UV-21 reference | Pinned upstream reference backend | Build, emulation, reference catalog | Not a substitute for the physical V0.06 Flux userland |
| Display Lab | Shared C renderer, semantic palette and refresh/scan simulation | Synthetic profiles, geometry and timed refresh tests | Physical LCD timing and true RF sample sources require drivers |

## Integration test evidence (no hardware touched)

- Original FD6818 was added to the existing multidevice **target and display registries** without removing the V0.06 UV-21 physical profile, UV-21 catalog, or shared theme/refresh renderer.
- The common `tools/flux.py plan --target k6-fd6818 scan designer` resolves a shared Base+Scan+Designer pack with `surf` and `explore_scan` as installable modules; `tools/flux.py plan --target uv21 base` continues to address the physical UV-21 target.
- A source-pipeline compatibility fix accepts both known shapes of Aura API 23's fallback expression. It changes the generated **original-FD6818** host only; shared FD6818B and UV-21 source is not altered by the original-chip patch.
- Rebuilt **Base + Scan + Designer original FD6818** against the integrated source: **110,880 bytes**, 12,000 bytes flash headroom, API 23. SHA-256 `93350a01406596298872570548c223f93e5fe9e13fc1541bb434d34a0c360617`.
- Emulator executed **4 million instructions** on the FD6818 image and physical, post-install 2 MiB KUL2 NOR capture: LCD operations present, RF chip accessed, KUL2 directory opened, *zero NOR differences*, zero NOR write opcodes, zero TX-state register writes. Wrong RF chip ID `0x4829` blocked before RF writes.
- **99 common/target/compatibility tests passed; 13 skipped**. Historic pinned bench-flash image tests are skipped in this clean worktree where their immutable image artifacts are not present; negative SHA mismatch and active-radio abort tests still execute.

## Next architectural steps (Data, Sotto and OTA deferred)

1. Bring the existing Flux VFO, menu state, memory/settings persistence, navigation and module lifecycle into shared userland; avoid building another permanent shell on the UV-21. Keep K6 behavior as the functional reference.
2. Make **catalog and module installer** target-aware in one command and schema. Do not offer K6 `KUL2` ARMv6-M modules on UV-21 (`U2M`/ARMv7E-M) merely because application names match. Distinguish source portability from byte-identical binary portability.
3. Bring original FD6818 emulator into the same workbench target selection and resource/instruction-level tests; preserve the precise distinction between simulated waveform and hardware-proven RF acquisition.
4. Compare and gradually unify **SURF, Explore and SURF-IQ** only where acquisition and memory budgets support their real functions. Do not conflate classic RSSI SURF with SURF-IQ.
5. Enforce resource budgets and measured nonblocking acquisition, audio, and display work before declaring complete userland parity. Include physical module execution, keypad, and response-time tests.

This branch is a **merger/integration checkpoint**, not a new production flash release. No serial ports were opened, no radios flashed, and the active UV-21 worktree's uncommitted changes were neither overwritten nor staged here.

## Unified follow-up: UV-21 shared SURF lens and peak extraction

The latest five commits of `feat/multidevice-display-20261208`, through
`98fdc496`, are now reconciled with the original-FD6818 integration.
No cherry-picked or hand-copied variant of SURF was introduced: both
radio targets consume `c/common/flux_surf_lens.h` and
`c/common/flux_surf_peaks.h` directly where their hardware permits.
The new UV-21 view is still a **diagnostic**, not the complete Flux SURF.
The full K6 `pm_push` state machine and more source-level VFO/menu work
remain the next convergence tasks.

Cross-target merged tests: **103 passed, 12 skipped** for the focused
shared Flux/K6/UV-21 suite; K6's separate full SURF emulator suite has
four known historical failures that are not counted as passing.
UV-21 linked candidate: **35,144 B flash and 13,816 B static RAM**,
2,568 B static margin before stack and interrupts; no flash has been
performed from this integration worktree.

For the current authoritative status, future priorities and the
single working branch, see [`flux-portability-current-workstream.md`](flux-portability-current-workstream.md).
