# CardLink status and path to a real two-radio test (2026-12-21)

Branch: `claude/project-thread-91huty` (worktree `/storage5/dev/flux-cardlink-e2e`, off local `main`).
Nothing is flashed, keyed, pushed or merged into `main`.

## Commits on the branch

- `a1010d80` merge of `claude/project-thread-qfu3h3` (CardLink gates, Orange FSK gate, flux_v1) into main.
- `e541b968` CARD LINK startup FSK probe; shared receiver CRC and byte-order fixes; parity test.
- `efef2a2c` two-radio dry-run plan (`docs/k6-cardlink-two-radio-plan-20261221.md`).
- `22a3b24b` Orange build defaults `K6_SERIAL_TRANSPORT=1` and `K6_NATIVE_FM=0`.

## Built images (scratchpad, not committed)

| Image | Result |
|---|---|
| B-chip `0x4829` Base+Data | 105,284 B firmware, `K6_CONFIG_FSK` compiled in, pack budget passed |
| Orange `0x4819` Base+Data + FSK RX | links; native Inbox link gate allowed; flash 117,068 B (5,812 B free); RAM0 296 B free; `runtime_stack_qualified: false`, `hardware_qualified: false` |

## Where each gap stands

1. **Configurable FSK on the 4-pack.** Still stubbed (`K6_CONFIG_FSK=0`). The CARD LINK probe now reports `NO CONFIG FSK IN FW`, so a stub build fails loudly. Fix: use Base+Data, or cut about 2.8 KB from the 4-pack.
2. **Shared receiver CRC.** Fixed. Both the K6 sender and `tools/k6_cardlink_rx.py` use CRC32 over the whole record. The UV-21 path now matches.
3. **Orange FSK.** Builds and passes the link gate. Not yet on hardware, and the B-chip register sequence is unproven on `0x4819`.
4. **Orange pack receipt.** `tools/k6_pack_build.py` refuses the Orange target for Data (missing `fsk_raw` capability). Decision needed: add the capability for `K6_ORANGE_FSK=1`, or keep Orange as a direct build.
5. **Build script.** `build-fd6818.sh` breaks when `K6_AURA_WORK` points at a missing path (staging symlink collision). Worked around with a pre-cloned tree. Not fixed.
6. **UV-21.** No FSK TX on BK4829. Its RX module is passive, can only observe a K6-to-K6 exchange, and is not connected.
7. **Dummy-load workflow.** Proposed only. No registered two-radio CardLink workflow exists; one must be reviewed before any keying.
8. **Commit trailers.** Earlier commits name Claude Opus 5.5, which conflicts with the no-model-names rule. Left as is per coordinator.

## What's needed to meet the goal

- Decisions from Tyler: Orange capability model (gap 4) and whether to fix the build-script path issue (gap 5).
- Hardware: both K6s on dummy loads (confirmed), and the UV-21 connected if it is to be part of the test.
- A reviewed, bounded two-radio CardLink workflow, with backups, lock and restore checks, before any keying.
- Then the physical run: Base+Data on both K6s, sender and receiver, RTL-SDR as witness, pass or fail as in the plan.

## Stopping point

Software prep is done for review. Physical work is held until Tyler approves the flash, the lock and the workflow.
