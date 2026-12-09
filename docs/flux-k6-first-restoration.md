# K6-first restoration gate — foundation for adding UV-21

**Priority set December 9, 2026.** The K6 is the **working Flux
reference**, not a sacrificial testbed for UV-21. First finish the
target-independent architecture and regression tooling; then restore
and verify the complete K6 experience; only then extend that same
userland to UV-21. This direction supersedes older plans that put
UV-21 bring-up ahead of K6 usability.

## Architecture is ready for another target when

- There is one shared application/userland model for VFO, menu,
  settings, memories, navigation, module lifecycle, SURF/EXPLORE,
  Designer and Data (plus optional Sotto/OTA); target-specific
  backends own RF, audio, input, display, NOR, bootloader and
  signed-module CPU/ABI.
- The native K6M1 module loader and KUL2 catalog remain functional.
  U2M2 remains a **different binary ABI**, not interchangeable K6
  code; source sharing is the requirement.
- Capability declarations are accurate and tested on each physical
  board. A missing UV-21 IF/PCM/tones service is never a fake
  success or a reason to remove K6 functionality.
- The same pack/catalog/emulator/workbench workflows can select a
  target and refuse incompatible packages. K6 must work **today**;
  routing the old K6 catalog into the generic `flux catalog` CLI
  is an outstanding UX integration item, not grounds to delete or
  replace its existing `k6.py catalog` workflow.

## Reference source baseline, verified on Dec 9

| Target | Pack reference | Linked source result | Safety |
|---|---|---|---|
| K6 FD6818B, RF-ID 0x4829 | Base + Scan + Designer + Data | **119,584 B** flash, **3,296 B free**; SURF, EXPLORE, Card Link bundles; catalog regenerated | Capability receipt **unattested**; automatic install off |
| Original orange K6 FD6818, RF-ID 0x4819 | Base + Scan + Designer (RX-focused) | **110,900 B** flash, **11,980 B free**; module API 23; SURF and EXPLORE staged separately | TX, factory formatting and calibration writes forbidden; KUL2-only 0x110000–0x190000; no automatic hardware flash |

The original K6 build command intentionally rejects `--output`
or IQ/Sotto-specific flags without hardware validation; run the
target's safe build command and inspect its own receipt instead.
**Do not relax this guard just to make the commands symmetric.**

**Catalog and source verification:** All **13** local starter
module packages rebuilt. **12** visible via the existing K6
catalog; the legacy standalone VFO module is deliberately archived.
The 12 include 4 historically hardware-tested entries, 2 Flux
targeted entries and 6 explicitly experimental entries. Metadata
contains **57** historical/research entries and does **not** mean
57 production-ready modules. `k6.py catalog` has a local Flask
web UI, automatic slot selection, descriptions, compatibility gates
and explicit cable installation. Packaging the separate unsigned
portable K6/UV-21 three-module catalog is a different workflow.

**Regression status:** 36 catalog/installer/pack tests passed.
The selected reference SURF, EXPLORE, VFO, feature-pack,
theme and ABI suite yielded **130 pass / 4 fail**. All four
are already documented K6 SURF regressions:

1. Input during refresh misses the <100 ms latency target;
   the measured first failure was **134.67 ms**.
2. Pulsed signal's caret is absent after a sweep that actually
   heard the burst.
3. HOLD pause doesn't retain the intended caret height.
4. MONITOR pause has the same caret-height defect.

These failures are **not** dismissed as expected. They must be
fixed, or explicitly accepted by the owner after physical testing,
before UV-21 application parity is treated as a new priority.

## Reproducible, read-only source checkpoint

From the integration checkout:

```bash
# K6 FD6818B reference build
python3 tools/flux.py build --target k6-fd6818b \
    base scan designer data \
    --output /tmp/flux-k6-restoration-fourpack-20261209

# Separate original FD6818 RX-safe build (no --output)
python3 tools/flux.py build --target k6-fd6818 \
    base scan designer

# Restore the K6 module store for this checkout.
# Generated bundles live in Git-ignored local-modules/, not git history.
python3 tools/k6_make_local_catalog.py --output local-modules

# On subsequent runs, VERIFY rather than overwriting KUL2 packages.
python3 tools/k6_make_local_catalog.py \
    --verify-existing --output local-modules

# Validate B-chip + original K6 artifacts, module hashes and the
# historical SURF test failure budget (or 0 fails when fixed).
python3 tools/flux_k6_restoration.py \
    --pack /tmp/flux-k6-restoration-fourpack-20261209 \
    --surf-results /tmp/flux_k6_restore_regression.log

# Inspect the K6 catalog without contacting any radio.
python3 tools/k6.py catalog list

# Install only the web UI's local dependencies (no radio access).
uv venv .venv --python python3
uv pip install --python .venv/bin/python -r tools/k6_store_requirements.txt

# Web UI with a local Flask-enabled environment:
.venv/bin/python tools/k6.py catalog serve --host 127.0.0.1 --port 5055

# No radio write commands are used by the checkpoint or by any
# build, catalog-list or catalog-server command.
```

The checker enforces FD6818B-vs-FD6818 targets, module hashes,
manifest integrity, pack completeness, flash headroom, no
automatic installs, original-chip TX/flash restrictions and the
catalog's mandatory modules. It always reports
`k6_physical_restoration_verified=false` and
`uv21_rollout_unlocked=false` until separate evidence is gathered.
The source gate cannot be mistaken for a hardware attestation.

## Physical K6 restoration acceptance (still pending)

**FD6818B K6**: identify 0x4829; back up module/NOR data; verify
firmware image and native signing key are for this unit; then
intentionally install and verify Base/Scan/Designer/Data; launch
and exit signed modules without reboot or orphaned PTT; confirm
VFO A/B, menus, memories/settings, theme, PWM notification LED,
SURF frequency/zoom/peak/pause/receiver lease, SURF-IQ waterfall
with a *known* real signal (not only noisy deflection), EXPLORE
repeater detection/list navigation, direct FSK/Data RX, audio
input/provenance and serial transport. Validate restart and
reconnect behavior and verify NOR contents after installation.

**Original FD6818 K6**: identify 0x4819; keep RX only; verify KUL2
storage and factory calibration boundaries; user-confirmed VFO,
SURF, EXPLORE and Designer behavior should still match, without
borrowing FD6818B register assumptions or TX permissions. Data
is RX-research-only, Sotto/OTA deferred until validated.

The corresponding full physical acceptance inventory is versioned
in `config/flux-k6-restoration-baseline.json`.

No part of the baseline audit flashes, transmits, chooses a
serial cable, installs modules or asks the radio to format storage.
Only explicit radio-specific actions after identity and backup
checks should change a physical device.

## UV-21 work allowed before K6 is green

- **Allowed:** shared-source refactoring that keeps K6 tests and
  firmware sizes stable; module capability contracts, emulator
  fidelity, catalog routing, docs, tests and preserving research
  artifacts behind non-production targets.
- **Deferred:** UV-21 feature claims, new independent app shells,
  unrelated SURF work and live RF/PCM assertions without physical
  evidence. UV-21 has no verified module-accessible IF/PCM stream.
- **UV-21 roll-in gate:** K6 physical restoration evidence, fixed
  or explicitly dispositioned SURF regressions, reproducible
  signed-module catalog/pack installation, shared UI lifecycle
  tests and target-specific resource budgets.
  Then implement UV-21 as another backend for the **same apps**
  and qualify each feature on physical hardware.

See `flux-portability-goal.md` for the authoritative architectural
goal. This file sets implementation **sequence and acceptance gates**,
not a competing definition of Flux.
