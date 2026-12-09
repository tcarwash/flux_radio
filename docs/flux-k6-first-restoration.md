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

**Regression restoration:** the prior reference run on December 9
recorded **130 passed / 4 failed**. All four were real behavioral
problems, and all now pass in the current source:

1. **A/B response during refresh:** SURF had withheld the fall-speed
   key event until *release*, adding the 100-ms hold duration to its
   latency. It now previews the new speed on the debounced press;
   a successful 600-ms long tune reverts that temporary preview.
   A held press without a valid tune advances the speed **only once**.
2. **Pulsed-signal caret:** two wide-FM spectral lobes could resolve
   to two distinct remembered peaks 19 kHz apart even though both
   indicated the same 25-kHz channel. The shared source-level
   policy now reconciles *confirmed* remembered peaks only when
   both raster to that same channel; independently resolved
   adjacent channels remain separate.
3. **HOLD caret preservation:** the first confirmed RF candidate
   has both a quick sweep observation and an independently settled
   read, so it starts at 16 visual pixels instead of 8. This
   preserves the visibility of a short over that is heard during
   only one complete sweep; HOLD freezes its existing caret.
4. **MONITOR caret preservation:** the same verified-once policy
   applies while MONITOR is active; unconfirmed noise bumps remain
   excluded from the caret/side-key list.

The completed **SURF + EXPLORE + VFO + pack/theme/ABI + shared
SURF policy** checkpoint now reports **168 passed / 0 failed**.
Three linked UV-21 emulator tests verify no regression from the
shared peak-policy adjustment; this is not new UV-21 functionality.

The versioned source gate has been **tightened to zero allowed
SURF failures**. The four historical test IDs remain in the
contract only to catch and explain any recurrence: reintroducing
one now fails the gate. Physical-radio RF/timing and input
qualification **are still pending** and remain necessary before
calling the K6 reference fully restored.

## Reproducible, read-only source checkpoint

From the integration checkout:

```bash
# K6 FD6818B reference build
python3 tools/flux.py build --target k6-fd6818b \
    base scan designer data \
    --output /tmp/flux-k6-restoration-fixed-20261209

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
# current SURF regression budget: ZERO failures.
python3 tools/flux_k6_restoration.py \
    --pack /tmp/flux-k6-restoration-fixed-20261209 \
    --surf-results /tmp/flux_k6_restoration_regression_fixed.log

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

## December 9 follow-up: preserve original FD6818 build evidence

The two K6 variants previously **shared one mutable Aura source staging
checkout** (`firmware/k6-aura/build/aura-fd6818b-port`). Building the
FD6818B four-pack after the original FD6818 overwrote the staged
original-chip API-23 guard. A later source inspection then read the
B-chip's generated `pager.rs`, even though the **actual original-chip
firmware image and receipt were preserved**. This was a tooling
cross-contamination bug, not evidence of a radio RF or NOR failure.

The original-chip build now uses the **same exclusive build lock** as
the FD6818B pack builder, and immediately after generating its RX-safe
image it saves eight relevant source files (including `build.rs`,
NOR/PA guards, pager ABI, FM launcher gates) into
`firmware/k6-aura/out-fd6818/source-evidence/`. The snapshot
includes a SHA-256 manifest bound to the **exact firmware image hash**,
radio target and source revision, and is copied with the candidate
profile. `tools/flux_k6_fd6818_full.py.inspect()` and the full
original FD6818 safety suite now read this independent evidence,
never the other chip's mutable generated source. Tampering with the
source snapshot or swapping the image is detected before accepting
inspection. The unified K6 restoration gate verifies the same
image-bound source manifest. A subsequent B-chip build no longer
invalidates the original inspection: **16 cross-variant emulation
tests passed, 4 skipped** after rebuilding FD6818B. There is no
change to radio firmware, NOR policy, TX policy, calibration or
bootloader from this packaging fix.

Two consecutive B-chip builds differed in **only eight bytes of
embedded GNU build ID** at offset 0x1d2cc. Their linked application
content and sizes matched, but the complete firmware binaries were
not bit-identical. Each release must retain its own SHA-256; full
reproducibility requires separately stabilizing the build ID.

This is a deliberately limited evidence snapshot: older Aura overlay
scripts still write to their established shared generated checkout.
Do not compile the two variants concurrently outside the unified
locked build entrypoints, and do not treat a source-only hash check as
physical proof. Long-term separate compilation sandboxes remain a
possible cleanup, but must not bypass the pinned Aura overlay scripts.

The source-level K6 SURF regression gate now requires **zero failures**.
The original FD6818 image is still RX-only; UV-21 remains locked
pending physical K6 qualification.

## December 9 afternoon: first live FD6818B preflight (no radio changes)

User reported the **orange original FD6818 K6 is off**. Prior physical
hardware records map its AIOC serial `2bbaa2ec` to `ttyACM2` and the
main **FD6818B** K6 AIOC `e6af84bd` to `ttyACM1`. Both USB AIOC
interfaces remain enumerated even when their radios are off; their
presence is **not** evidence of an active RF device.

Read-only Flux cable handshake on `e6af84bd` **ACKed**, with protocol
**5**, **32** slots and **11,776-byte** module arena. The B-chip radio
advertised module API max **25**, scanner **yes**, Designer **no**,
FSK RX **no**, Sotto **no**, OTA **no**, cable-only **yes**, firmware
build ID **`773cac6cbea9e419`**. This differs from the freshly built
FD6818B Base + Scan + Designer + Data firmware (`20d0958dd20432e2`)
and therefore **does not demonstrate physical operation of the new
four-pack, the repaired SURF module, Designer or FSK RX**.

The existing KUL2 slot directory was readable: SURF slot **0**,
EXPLORE slot **8**, Card Link **17**, TNC **18**, GPS SYNC **19**,
4FSK TEXT **21**, FSK LAB TX **22**, FSK TEXT **23**, RF FSK RX
**24**, GP0 PGA MTR **25**, SOTTO GP0 **26**; theme entries in
**16** and **20**, with card records in **15** and **31**.
Installed module presence alone does not prove the firmware exposes
all required services (notably FSK RX). **No TX was exercised.**

The *existing* B-chip slot-0 SURF image was read twice, compared
byte-for-byte, and privately backed up at
`~/radio-backups/k6-fd6818b-pre-surf-fix-20261209/slot00-surf-original.k6m`.
Size **3,180 bytes**, SHA-256
`26c57b95404d9c07ddf3ddfc8e0df93e0c027a395b157bf2698ddd76e23d841b`.
The adjacent `receipt.json` records the read-only operation. There
were **no CMD_END/restart, flash, erase, module install, SPI write,
or PTT commands** in this preflight, and the orange K6 cable was
not accessed. The newly built SURF module is staged and tested in
source/emulation **but not physically installed**.

The next physical qualification must compare the actual installed
core/capabilities and signed module dependencies against the staged
candidate and preserve existing radio state before any install.

## December 9: physical SURF FIX trial and live-reference regression

The full 2 MiB SPI backup and independent calibration/module-bank rereads
were verified before the non-replacing slot-27 SURF FIX installation.
The private receipt records 9,644 installed bytes, 28 existing objects
preserved, original slot 0 preserved, and unchanged calibration. The
trial tool is committed as `64cff154`; no firmware flash or TX occurred.

A non-rebooting status query after installation reported 7.89 V, TX off,
idle standby and VFOs 146.560/446.000 MHz. The older, hardware-tested
`research/scan-dsp-20261207` live tools confirmed build `773cac6cbea9e419`
supports 21 live features, including cooperative native-module UI.
Using that branch's bounded `k6_module_ui_lab.py`, slot 27 launched and
five 1024-byte physical LCD frames were captured (start, 1, 2, UP, DOWN).
The first two keys changed the image; UP/DOWN did not show a confirmed
change. EXIT was acknowledged, but the RUN completion event was not
observed within the harness timeout (exit code 2). A subsequent status
query confirmed TX off, idle standby and both original VFO frequencies.
Do not count this as full module lifecycle, RF, pause/caret or IQ acceptance.
Frames: `/tmp/flux-k6-surf-fix-trial-20261209/` on the bench workstation.
The original FD6818 radio was not accessed.

**New blocker:** this integration branch forked before much of the live
serial work (`d3ddd6b1` merge base with `research/scan-dsp-20261207`).
Its simple live CLI does not preserve already-working remote LCD/keypad,
cooperative module UI/cancellation, authenticated live library mutation,
RAM execution, high-speed SPI, VFO/mode CAT and leased remote PTT. These
are existing reference functionality, not new UV-21 features. The live
reference research firmware itself has only 40 bytes of flash headroom;
copying its binary is not an acceptable four-pack restoration. The source
checkpoint now distinguishes artifact integrity from full reference parity
and reports missing CLI commands; candidate-linked live capability evidence
is still required even when the CLI inventory is complete.

Recover the reviewed live-control commits and their dependencies from the
research/main history, keeping the shared SURF work and original-chip
safety gates intact. Reconcile the normal Base defaults (`e2e376c2`),
remote module UI (`0d96a046`), catalog and rigctl, then rebuild at the
512-byte headroom floor and verify exact candidate capability evidence.
Do not flash the older four-pack as a supposedly restored reference.

## December 9 afternoon: hardware SURF FIX installed, core deliberately unchanged

Following the verified 2 MiB SPI backup of the FD6818B on AIOC
`e6af84bd`, the complete original KUL2 bank (512 KiB) and calibration
sector were reread and compared byte-for-byte. Private backup:
`~/radio-backups/k6-fd6818b-pre-surf-fix-20261209/full-spi-before-surf-restoration.bin`,
SHA-256 `d6699a6e867e83a6b3699fc6f757b8e2177f73cd853de22723cf15e28ba5f957`.
The old slot-0 SURF module is separately backed up. All 28 existing
KUL2 records are preserved.

`tools/k6_surf_trial.py` was created for a **backed-up, opt-in,
non-replacing** installation of the exact corrected SURF source with
launcher name `SURF FIX`. The installed K6M1/API16 module has 9,620 B
of native code and occupies **slot 27** (9,644 B serialized envelope).
The radio reported `K6 LIB put slot=27 r=9644`; direct readback matched
the installed image exactly. All 28 prior KUL2 objects and calibration
were still byte-identical afterward. A subsequent cable handshake
showed 29 records, the original SURF still in slot 0, SURF FIX still
in slot 27, and firmware build ID unchanged. See private
`surf-fix-slot27-trial.json` next to the SPI backup for receipt.

The running firmware has advanced live serial with module-native
LCD screenshots, virtual keys and native run/cancel. The first remote
trial of slot 27 captured three LCD frames (lit pixels 1187, 955, 989),
accepted virtual keys `1` and `2`, and returned to
`standby_idle=true`, `transmitting=false` after `EXIT`. **That did
NOT establish successful SURF execution.** A direct, independently
collected `RUN 27` completion subsequently returned **-4**, with
`load=9620`, `returned=true`, no module reports. The earlier
screenshots and keys therefore exercised the host UI transport, not a
running SURF scanner. The radio remained safe, and both VFOs were
unchanged. Repeated native-module tests must capture an explicit
return code, not infer success from screenshots or standby alone.

The cause is a confirmed **runtime scratch deficit** on the existing
live-UI firmware `773cac6cbea9e419`: module arena 11,776 B, reserved
LCD callback/host stack area 1,040 B, aligned SURF FIX image 9,644 B,
leaving **1,092 B scratch**. The required `sf_t` alone is **1,500 B**,
before allocating any remembered peaks (8 B each). Reproduction in
the Cortex-M0 emulator with that exact scratch limit also returns
**-4** before generating module reports. The current 9,620-B code
therefore cannot run usefully in that build, even though the KUL2
installer accepts its image. See the now fail-closed runtime budget
gate in `tools/k6_surf_trial.py`. The trial remains isolated in
slot 27; original SURF slot 0 and calibration are preserved.
**Do not count the four historical SURF fixes as physically
qualified until a size/scratch-safe variant runs, exits with an
explicit success code, and passes actual RF tests.**

The same live control and bounded module UI code are now restored in
the integration checkout:

- `tools/k6_live.py`, `tools/k6_live_v2.py`, `tools/k6_mic_result.py`;
  existing `cw-watchdog` host command preserved.
- `tools/k6_module_ui_lab.py` runs receive-only SURF slots 0/27 by
  default, requires an **explicit port** and an opt-in for other slots,
  validates logical keys **before** opening any cable (rejects PTT),
  checks no transmitting/sleeping and idle state before launching,
  and requires a module completion event **or** separate TX-off idle
  status after EXIT. Output is a real screenshot, not an emulated one.
- The live transport and safety tests cover v2 binary-safe framing,
  CRC/sequence/partial screenshot rejection, virtual-key policy,
  UART read bounds, module-UI completion and the conservative CLI.

**Six parity tests are explicitly marked strict expected failures**,
not silently skipped or deleted. Four cover missing native live
installer/reporting routes (`k6_install.live_ready`, `live_load`,
`report_library`); one covers the missing K6 C `km_live_verify` RAM
module envelope verifier; one covers opt-in native-module remote UI
**firmware** overlay wiring. The high-level host CLI can expose a
command while the underlying integration firmware lacks it, so these
remain acceptance blockers. The old live hardware candidate image
at 122,840 B had only **40 B** flash headroom; it is not releasable
under the usual 512-B rule, but its presence proves the earlier K6
experience must be preserved. It has build ID `773cac6cbea9e419` and
SHA-256 `324e153d451d5a39111e36de6af04492ae57e20f2b1505e1a0b3b6fb356c8450`;
a provenance-marked rollback *candidate*, not MCU readback, is saved
at `~/radio-backups/k6-fd6818b-pre-surf-fix-20261209/`.

The new 119,584-B Base/Scan/Designer/Data four-pack has 3,296 B of
headroom, but its binary **does not contain** the previous firmware's
`FLXLV1`, `FLCP` or `FLSC` command/screenshot signatures. The source
restoration gate records these negative observations and **refuses
core promotion** until linked firmware, host flows, device capability
records and real RF/UI behavior have been independently verified. The
absence of a binary signature proves a needed framing path is missing;
its presence alone would NOT establish functional parity. The original
FD6818 orange K6 was **powered off and never accessed** during this
hardware pass. No new K6 core firmware was flashed, and no radio TX
was performed.
