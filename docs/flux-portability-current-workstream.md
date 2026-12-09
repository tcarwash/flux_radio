# Flux portability — unified working checkpoint

> **Latest work priority (December 9, 2026):** K6-first reference
> restoration before more UV-21 application work. See
> `docs/flux-k6-first-restoration.md`; its validated FD6818B
> Base+Scan+Designer+Data package, restored native K6 catalog and
> original FD6818 RX-only safety checks are the active source gate.
> The four historical SURF regressions are now resolved in
> source/emulator (168 current K6 + shared-policy tests pass).
> Physical K6 acceptance remains open. This takes precedence
> over earlier "next UV-21 SURF" notes
> below; preserve them as research history, not current instructions.

**Active coordination:** this Flux portability conversation and
`integration/flux-portability-20261208`, at
`/storage5/dev/flux-portability-integration-20261208`.

**Architectural authority:** [`flux-portability-goal.md`](flux-portability-goal.md),
original [portability discussion](https://chatgpt.com/share/6b18dfa9-b5ec-83e8-b6c2-bd50c1d80ce6),
and [`flux-userland-convergence-audit-20261208.md`](flux-userland-convergence-audit-20261208.md).
This is a workstream checkpoint, **not** a replacement for those contracts.

## One product, not parallel implementations

- **Shared:** Flux VFO/menu/launcher/navigation/settings, feature-pack
  semantics, module lifecycle, Designer/theme model, scanner behavior,
  policies for timing/ownership, catalog and emulator/workbench.
- **Hardware adapters:** radio registers/RF acquisition, audio, GPIO/keys,
  LCD geometry and transfer, flash layout, chip initialization, reset and
  bootloader, target-specific module build/relocation and signature.
- **One source, multiple build artifacts:** K6 FD6818B and FD6818 both
  compile the real Flux K6 userland; UV-21 V0.06 and its emulator must
  converge on that same source and actions rather than maintaining a
  second permanent application shell.
- **No fake parity:** a SURF-looking UV-21 diagnostic or an RSSI waterfall
  does not establish Flux SURF/SURF-IQ parity. Emulation does not establish
  physical RF/audio behavior. Full Data, Sotto and OTA are **deferred**
  per current owner priorities, regardless of earlier RX-only Data work.

## Existing target evidence

| Target | Verified so far | Work remaining |
|---|---|---|
| K6 FD6818B | Established Flux source/ABI and K6 module ecosystem | Preserve module semantics and memory budgets across refactors |
| K6 original FD6818 (0x4819) | Full Flux UI/audio RX; real SURF and Explore repeaters; Designer theme and both modules installed/persisted on KUL2; serial UPDATE demonstrated | Shared userland regression, nonrebooting Live Serial, SURF-IQ acquisition and any TX validation; Data deferred |
| UV-21 V0.06 | Physical signed boot and RF register/RSSI measurements; UV-21-specific bring-up service adapters | Shared Flux VFO, memory, launcher, module lifecycle; real audio and UI parity; physical validation of new SURF policy |
| UV-21 receive-only linked candidate | Shared 63-bin K6 lens, confirmed peak/caret helpers and settled candidate checks; carrier/no-carrier tests in emulator | K6's full `pm_push`, pulsed-signal confirmation, fine-bin sub-sampling, peak selection and navigation, session ownership and nonblocking acquisition |

### Shared SURF extraction

Five UV-21 development commits, through `98fdc496`, were merged into the
integrated source tree after original FD6818 integration commit `1ee301d7`.
They include the K6 frequency lens (`c/common/flux_surf_lens.h`),
K6 peak/plateau/caret policy (`c/common/flux_surf_peaks.h`), K6 use of
those helpers, and UV-21 receive-only scanner integration.
The lens and peak logic are common **application policy**;
RF retuning/readback, analog audio and display transfer remain hardware
services. Existing SURF/SURF-IQ differences stay explicit.

The UV-21 **linked, not flashed** candidate from that workstream is
35,144 B application flash and 13,816 B static RAM, leaving 2,568 B in
the 16 KiB modeled SRAM region **before** stack/ISR requirements.
The emulated 439.500-MHz -70 dBm carrier produced one confirmed/retained
peak; no-carrier produced zero. Both scenarios kept the PA and audio
amplifier off. These are simulated RF scenarios driven through actual
linked Cortex-M4 firmware, *not* physical RX calibration.

The previously observed K6 SURF module regression baseline is **39
passes and four known failures** in the K6 source/emulator tests; these
must be tracked and not hidden under a blanket "all tests passed".
Previous UV tests confirmed no additional K6 failures. Preserve K6
module ABI and monitor code size, stack and timer behavior.

## Unified integration evidence

- Latest original FD6818 original-chip Base+Scan+Designer linked image:
  **110,880 B**, **12,000 B headroom** in the isolated integration tree.
  Module API 23, TX disabled and only the bounded KUL2 region writable.
- Four-million-instruction original-FD6818 emulator run against an actual
  post-install KUL2 flash capture: LCD/RF activity, no fault, no NOR write
  or sector change, no TX-register activation. Wrong-chip RF initialization
  blocked.
- After merging the UV-21 SURF lens and peak commits, **103 focused
  cross-target regressions passed, 12 skipped**. Historical immutable
  physical flash candidates absent from the integration worktree are
  skipped rather than fabricated; negative updater safety tests still run.
- No radios have been flashed from the integration worktree. The older
  original-K6 and UV-21 branch worktrees have been left intact.

## Next implementation order

1. **Finish shared SURF policy**, extracting the remaining K6 `pm_push`
   pulse/confirmation, sub-bin sampling, remembered peak selection and
   refinement into common code. Feed it *real bounded receiver callbacks*
   under existing radio leases/async scan/resource scheduler. Avoid a
   second UV-21-specific SURF state machine.
2. **Converge Flux userland actions** (VFO/menu/input/navigation,
   memories/settings and module lifecycle) via common source and device
   adapters. Treat UV-21's current reference shell as temporary.
3. **Unify catalog, emulator and installation entrypoints** with real
   per-target capabilities, module ABI and memory/flash budget validation.
   KUL2 ARMv6-M binaries and UV-21 U2M binaries are not interchangeable.
4. **Designer/layout parity:** responsive color and mono presentation
   from the same theme and action model, not a separate set of menus.
5. **Physical hardware gates:** actual RF/audio behavior, module load
   and exit, screen/key semantics and crash/restart resilience before
   updating support claims. Do not enable TX implicitly.

## Coordination / branch policy

This integration branch is the *single working merge point* for the
portability refactor. Continue new cross-target work here (or through
small reviewed topic branches merged back here), not two independent
K6 and UV-21 application forks. Preserve the existing
`feat/multidevice-display-20261208` and
`research/k6-orange-dumper-20261208` branch refs for recovery and
historical evidence. Do not force-reset their checkout directories.
Before building or flashing, check the selected **physical radio ID**,
firmware target, source revision, flash/NOR policy, signed-module ABI,
existing owners of the port and test evidence. Physical writes are
separate actions requiring exact-image and board verification.

## New checkpoint: one shared SURF peak-state machine (next slice)

Both K6 and UV-21 now call the same
`flux_surf_peak_offer/finish/confirm_rise` policy. The shared return
value can request a settled RF read without embedding any chip-specific
code or blocking delay in common userland. K6 retains the original
raster and RF services; UV-21's receive-only diagnostic can request
immediate settled confirmation during a rising bin. K6 peak jumping
uses the shared target-raster-based selection function.

K6 SURF full regression: **39 pass, four previously known failures**
(no new cases). K6 module images now measure 9,288 / 9,620 / 9,508 B
(SURF / SURFAUTO / SURFKEYS) with the unchanged K6 ABI.
UV-21 *linked-emulator* validated carrier/no-carrier and synthetic
rising-signal-onset followed by unkey, with remembered peak still
present and no PA/speaker activation. UV-21 resource receipt:
**35,680 B flash, 13,880 B static RAM, 2,504 B remaining before stack**.
No radios flashed. Source and detailed evidence live in
[`userland convergence audit`](flux-userland-convergence-audit-20261208.md).

**Next:** adapt wide-bin sub-sampling and peak-refinement in common
policy via bounded asynchronous receiver requests, then app-level
navigation and repeater overlays. Retain the temporary UV-21 panel
until the actual shared Flux SURF application is usable. Do not label
this as full SURF parity.

## December 9 checkpoint: common wide-bin sample scheduling

- `c/common/flux_surf_sampling.h` now owns K6's half-open bin coverage,
  <=20-kHz single-read rule, and 20-kHz-spaced wide-bin sampling plan.
  No RF tune, wait, PTT, speaker, interrupt or receiver-lease behavior is
  embedded in this shared policy. Every sample is separately cancellable.
- K6 `sweep_bin()` consumes the shared sample cursor and retains the
  original read/settle, early pulse confirmation, key cancellation and
  center-frequency fallback. SURF, SURFAUTO, SURFKEYS module images are
  **9,364 / 9,696 / 9,584 B**, +76 B each versus the prior shared-peak
  commit, with the unchanged K6 ABI and 11,776-B arena.
- The UV-21 reference scanner consumes the same plan and retains the
  strongest *actual read position* for post-sweep plateau placement.
  It stores those positions as signed 250-Hz offsets, exact for K6's
  500-Hz lens and half-step sampling, saving 126 B compared with 32-bit
  positions. The current UV-21 diagnostic still exposes only the narrow
  +/-100-kHz span; wider-span sample plans have native tests but **no
  physical RF validation or interactive UI yet**.
- K6 full SURF suite: **39 passed, four previous known failures**
  (input during refresh, pulsed caret, HOLD/MON pause height); the new
  native lens/peak/sampling tests also pass. These four remain unresolved.
- UV-21 pinned linked-image emulator: **2/2** carrier/no-carrier and
  onset/unkey retention tests passed, with PA and speaker amplifier off.
  Latest candidate **35,920 B flash**, **14,008 B static RAM**,
  **2,376 B before stack/interrupts**; no device flashed.
- UV-21 reproducible build overlay copies the new common header and
  fingerprints it in the image's build ID, avoiding stale artifact names.

Next: extract K6's `refine_lens` decision policy into common code while
keeping tune/ownership/retune timing in adapters. Continue shared Flux
navigation/VFO and module lifecycle after SURF refinement; Data/Sotto/OTA
remain deferred. Physical radio gates still apply to every release image.

## December 9 checkpoint: common detail-lens peak refinement

- `flux_surf_peak_refine_bins()` in `c/common/flux_surf_peaks.h` now owns
  the original K6 `refine_lens` *decision* to choose the strongest
  significant neighboring bin within the bounded +/-20-kHz detail lens
  and expand its +/-2-dB plateau. It returns bin indices, allowing each
  target to store its own strongest-received-frequency representation.
  This policy performs no retuning, RF reads, waits or audio changes.
- The real K6 SURF keeps the original raster check, `recentre()`,
  `moved()` and receiver operations unchanged around this helper. New
  K6 SURF/SURFAUTO/SURFKEYS module sizes are **9,392 / 9,724 / 9,612 B**
  (+28 B over the preceding shared-sampling checkpoint). Existing K6
  module ABI and store-layout limits remain unchanged.
- The UV-21 *reference diagnostic* consumes the same refinement decision
  and logs a receive-only candidate (on change and periodically while it
  remains stable); the hint never retunes or opens audio. A linked ARM
  emulator scenario with the carrier 15 kHz away from the center observed
  the candidate in the expected neighborhood and verified PA and speaker
  stayed disabled. The UV-21 reference shell **does not yet offer the
  actual K6 side-key jump/interactive refinement workflow**.
- Native shared lens/peak/sampling/refinement policy tests: **35 passed**.
  K6 full SURF emulator: **39 passed, same four historical failures**;
  they remain unresolved. UV-21 shared-SURF linked-image emulator tests
  cover carrier/no-carrier, controlled onset/unkey and the off-center
  receive-only refinement hint. These tests cannot substitute for real RF.
- Latest linked UV-21 candidate: **36,200 B flash**, **14,008 B static
  RAM**, with **2,376 B before stack and interrupts**; no flash performed.
  This is still a narrow application budget, especially for stack.

Next: replace the UV-21 temporary diagnostic with actual shared Flux SURF
navigation/actions under common receiver-ownership services, while keeping
hardware-dependent RF/audio/display in adapters. Data/Sotto/OTA remain
explicitly deferred. Do not label emulated diagnostics as physical parity.

## December 9 checkpoint: portable modules and horizontal UV-21 SURF

- **Portable native modules:** `c/common/radio_api.h` and
  `c/common/flux_module_port.h` expose the common receive-only prefix
  plus checked target-selected entrypoints. A single source,
  `modules/portable/rx_status.c`, builds as K6M/ARMv6-M for both K6
  chip variants and U2M/ARMv7E-M for UV-21. The unsigned target build
  and per-target receipt entrypoint is `tools/flux_module_portable.py`.
  The loader, signature and binary format stay target-native; there is
  no cross-ABI executable or installable bundle yet. No signing secrets
  are read or changed by this build tool. See [portable module design]
  (flux-portable-modules.md).
- **UV-21 SURF presentation:** the upstream rotated-frequency view is
  replaced at overlay time by a horizontal 63-bin/126-pixel frequency
  axis. Bars grow upward; newest-to-oldest history rows grow downward.
  Frequency and messages stay upright on the 128x160 portrait panel.
  The stock pinned source remains untouched. Core scan state, RF, wake,
  key and module-lifecycle behavior are not copied or refactored in
  this UI slice. This is not a 90-degree LCD hardware rotation.
- **Validation gate:** the linked firmware emulator sees an offset
  carrier on the right-hand side of the horizontal spectrum and
  frequency-aligned history beneath it, without enabling the PA.
  The receive-only module source is compiler-checked against both ABI
  prefixes and run on the emulated native machines. This is not a
  physical test. No radios flashed.

Next: source-port an actual K6 feature module through this common
service boundary and add capability-based catalog/installer admission.
Keep per-target memory/stack checks and revalidate real hardware before
calling the UI or modules physically ready.

## December 9 checkpoint: RX MAP shared acquisition and portable catalog

- `c/common/flux_rxmap_core.h` extracts the **real K6 RX MAP** quick
  ranking, settled four-read peak/floor and register sampling into a
  target-neutral, bounded RX service. The original K6 `rxmap.c` uses it
  for map readings; its chart, calibration, patchable parameters and
  K6 module ABI remain native. The full historical RX MAP emulator
  suite passes **8/8** after this refactor.
- `modules/portable/rx_survey.c` uses that same kernel to survey a
  conservative +/-80-kHz receive window on either CPU/loader ABI.
  Both K6 CPU variants compile identical source to their K6M artifact;
  UV-21 compiles it for its distinct U2M loader. No RF TX, speaker or
  raw PA writes are part of the shared module.
- `modules/portable/catalog.json` records per-module RX capabilities,
  target eligibility and RAM/PIC budgets. `tools/flux_module_portable.py`
  now checks them against the existing target registry and offers
  `--list`, `--plan` and `--target all` for reproducible, unsigned builds.
  No signing key, cable port or physical device is accessed.
- Hardware and physical module lifecycle **still require validation**;
  neither a synthetic U2M test-key execution nor a K6 emulator is a
  physical acceptance result. See [portable module design]
  (flux-portable-modules.md) for scope, command examples and blockers.

Next: shared in-module view/action services, signed-package admission
without copying ABI bytes between CPUs, and physical receiver/stack
validation on the user-approved bench radios. Data/Sotto/OTA remain
outside the current scope.

### Shared catalog CLI follow-up

`tools/flux.py catalog --portable --target <k6-fd6818b|k6-fd6818|uv21-v006>
<list|plan|stage>` is now the unified entrypoint for portable source
admission and unsigned target-native staging. It retains the existing
`flux.py catalog --target uv21` U2M-only commands unchanged. The
portable staging path publishes atomically and refuses occupied output
folders, with negative tests for simulated late compiler failure.

## December 9 checkpoint: target-aware Designer web UI

- Existing K6T token, native `.fluxtheme` data format, 128x64 mono editor,
  custom glyph/layer authoring, named library and K6 builder are preserved.
  The editor now reads the real K6 B, original K6 and UV-21 display profiles
  and offers a separate **responsive preview** for each target.
- The UV-21 preview reflows shared VFO/status widgets at its observed
  128x160 RGB565 portrait geometry; its synthetic SURF view has a
  horizontal frequency axis with a waterfall beneath, not a rotated
  K6 screen or an image of the physical radio.
- Seven semantic RGB roles are user-editable and browser-persisted.
  `tools/flux_theme_design.py` validates/version-controls a portable
  `.fluxdesign.json` **source** file with the original K6 token and
  explicit `native_installable=false`, `signed=false`, and
  `physical_tested=false`. The old K6 native package endpoints are
  unchanged. The UV-21 has no theme installation/runtime adapter.
- Flask/Designer/K6 package tests: **26 passed**. A real headless Chrome
  browser test covers both K6 preview targets, the UV-21 VFO/SURF geometry,
  palette changes, source file export/import and retention of the exact
  original K6 token after import. See `docs/flux-designer-portable.md`.
- No firmware, module, theme or radio was flashed/installed in this slice.

Next: a shared target-neutral module view/action service with a safe
serial-only fallback on the UV-21 U2M ABI, then implement an actual
UV-21 runtime Designer palette/theme renderer behind a versioned service.

### Shared module view/action follow-up

`c/common/flux_module_view.h` introduces checked title, line, progress,
flush and optional cancel functions. It calls the existing K6 native
LCD service only on ABI1 level>=6 and never assumes an LCD or key API
exists in the UV-21 U2M ABI2 table. RX Survey uses these optional
wrappers: K6 has a module title, eight-bin progress/results screen and
key cancellation; UV-21 keeps serial reporting and a bounded receive
loop. Neither native loader ABI, signed module format, theme runtime
nor physical radio firmware is modified. Tests include K6 LCD and
cancel behavior and UV-21 native-machine execution.

## December 9 checkpoint: UV-21 native palette live preview

- Shared `flux_theme` now supports a checked RAM-only seven-role Designer
  RGB565 override while preserving native K6 mono, four built-in UV-21
  palettes, and an existing 16-color native waterfall interface.
- Versioned, bounded UART command `th set HEX CRC16` is handled by the
  existing UV-21 module-console line dispatcher; `th ?` reports state
  and `th reset` returns to the built-in theme. Complete checksum and
  palette validation must pass before any color changes. K6M/U2M ABI,
  signed uploader and firmware flash paths remain unchanged.
- Flux home/status watches a theme generation and repaints after a
  command, outside the UART ISR. The Designer UI generates/copies the
  volatile command; `tools/flux_theme_uart.py` is dry-run by default,
  requiring `--apply --port` for an explicit physical cable action.
- Linked UV-21 Cortex-M4 emulator verified visible pixels, checksum
  failure with no color change, reset, native theme cycling, U2M console,
  and RX-only RF guard. Full K6 Designer layout, mono bitmap assets and
  the hardcoded upstream native SURF colors are NOT installed on UV-21.
- New linked resources: 37,072 B application flash (24,368 B free),
  14,064 B static RAM (2,320 B left before stack/ISR); up 1,392 B flash
  and 184 B RAM from the earlier baseline. Development flash alarm is
  raised only to 37,500 B, with 2-KiB RAM reserve still enforced.

Next: get browser, native UV-21 module/GUI and K6 integration tests green;
then work toward a versioned physical theme runtime (layout and color
roles, controlled storage, signed admission and flash/stack gates).

## December 9: explicit *all-module* portability workstream

SURF was the initial hardware-integration test, **not the limit of Flux**.
The source/catalog audit now tracks **every one of the 33 named K6 catalog
modules** and the complete **156-file** K6 `c/k6/mod` source directory,
including 123 research-only variants. A reviewed blocker is required for
all curated modules, rather than implicitly regarding files with no
obvious platform dependencies as ready. The report is generated by
`tools/flux_module_coverage.py` at
`docs/flux-uv21-module-coverage.md`. Inspect via
`python3 tools/flux.py module-coverage --target uv21 --format markdown`.

**First non-SURF actual port:** the original K6 `RF LIMITS` RX
measurement algorithm (40-ms settle, 0x0c status, four RSSI reads at
1-ms intervals) is now shared in `c/common/flux_rf_limits_core.h`. The
full original K6 laboratory module is preserved. The UV-21-safe module
`modules/portable/rflimits.c` limits its survey to the original VFO and
three validated-in-range center frequencies (145, 223.5, 433.5 MHz);
it makes no out-of-band PLL claims. It builds as K6M for both K6 variants
and native U2M for UV-21; emulators verify RX-only execution, reporting,
frequency restore and no PA activation. The existing shared `RX Survey`
(RX MAP acquisition subset) likewise works across the three target
builds, but neither survey should be labeled full RX MAP UI parity.

**Shared module UI, not a SURF dependency:** the UV-21 linked firmware
now exposes **U2M ABI2 API level 2**, an *append-only* extension to the
existing level-1 native module-service table: `lcd_text`, `lcd_bar`,
`lcd_flush`, `key_poll`. It uses existing ST7735S RGB565 portrait
panel and debounced key drivers, with small bounded six-line text and
bar buffers. The shared `flux_module_view.h` checks `abi==2, level>=2`
before reading the appended fields and continues to report to serial
on older U2M1 host firmware. K6M ABI1 remains unchanged. Native linked
Cortex-M4 emulator verifies both RX Survey and RF Limits write real
module LCD screens, retain U2M2 signatures/loader behavior and do not
key PA or speaker. Host services have not been validated on physical
UV-21 hardware or published as radio-installable signed modules.

**Runtime cost:** U2M2 module UI, with existing live Designer themes:
37,488 bytes flash, 14,208 bytes static RAM, leaving 23,952 bytes flash
and 2,176 bytes RAM **before** stack and interrupts. Preserving 2 KiB
runtime headroom is a narrow gate; new module services should avoid
large static allocations. The 12 KiB shared module/SURF arena is
independent of this static-RAM margin, not additional free memory.

**Priorities (33 catalog apps):** cross-platform module catalog and
lifecycle/UI admission; chip-independent VFO/scanner/EXPLORE actions and
RF measurements; portable games, graphics, keys and audio output; UTC
clock and safe K6-style memory journals; authentic AF/IF and FSK data
paths for APRS, CW, FT8, AIS, POCSAG, DMR and SAME. TX modules require
separate native capability and on-air safety qualification, not a
silent translation of K6 direct-register recipes. The status ledger
names the specific blocker per app so future work can proceed across
all modules, rather than repeatedly polishing SURF.

## December 9: first enforceable hardware abstraction boundary

The common receive algorithms and **all three** shared portable modules
now access only `flux_rx_hal_t`, a typed, opaque receiver service table
(`c/common/flux_rx_hal.h`). BK48xx/FD6818 register access is isolated
in `c/backends/bk48xx_rx_backend.h`; independent target adapters choose
K6 lab vs UV-21 conservative tune windows and verify their respective
K6M1/U2M2 ABI identities. Legacy K6 RX MAP and RF Limits use the **same
semantic measurement kernels** without changing user-facing telemetry,
calibration blocks or K6's full bench sweep.

Chip identity and raw register diagnostics are distinct from RSSI
sampling: RX MAP can continue with an unknown chip ID (historical K6
behavior), while RF Limits requires the backend's explicit diagnostic
validation. RX MAP preflights the entire frequency plan and 32-bit
bounds *before any tune*, and target adapters enforce their known-safe
frequency windows. No source-portable app names RF registers, chip IDs,
board GPIO or TX controls.

`tools/flux_module_portable.py` now checks `required_hal_services`
against a target's declared `rx_hal_services` and rejects direct
register access/target-only includes from portable source before any
code compilation or staging. A fake non-BK receive backend is tested
natively against both common acquisition algorithms, in addition to
real K6 and UV-21 native emulator tests. The static lint is a boundary
tripwire, not a full C parser or a hardware safety proof.

The K6 RX MAP PIC grew from its previous ~4.6-KiB range to **5,016 B**
with the explicit receiver service table and frequency validation; the
small-module test cap is **5,120 B** while retaining >=6 KiB module
scratch/working room. This change does not consume additional base
firmware flash. K6's original image patch block and telemetry remain
valid, and neither signed module loader ABI changes.

This abstraction pass is one domain, **not whole-Flux parity**. Full
module parity still depends on rich UI, audio and timed IF sample
acquisition, packet/FSK, persistent storage, clock, tone and TX
services; see `docs/flux-hardware-abstraction.md` and the 33-module
coverage ledger. No radios flashed.


## December 9: timed input and first shared decoder

- Introduced `c/common/flux_timed_rx_hal.h`: typed bounded
  AF PCM16 / IF1 / IQ16 frames, explicit timebase provenance,
  drop/discontinuity/synthetic flags and strict metadata validation.
  **This is not an installed PCM capture API on UV-21.**
- Added `flux_tone_gate_hal.h` and a real **K6-only** FD6818
  `flux_k6_tone_backend.h`. Existing CW LISTEN now consumes
  timed marks + tone indices and no longer accesses RF registers
  directly; its K6 host still owns receiver restore and output UI.
  K6 M0 historical over-air CW ID replays, exact 4ms duration
  comparisons and screen tests preserve original behavior.
- Extracted K6's pure Morse decoder to shared
  `c/common/flux_cwid.h/.c`. Compatibility wrapper files preserve
  `c/k6/cwid.h/.c` for existing K6 binaries and make the same
  source compile and execute under U2M2 **with synthetic input only**.
- U2M lacks a physically qualified receive tone/PCM/IF sample
  service. The manifest lists `timed_rx_services=[]`; the
  module catalog rejects a new app demanding one at admission.
  Speaker monitoring is not sample acquisition.
- Fixed a K6 CW screen *emulator* omission: mapped native PA15
  power-switch input. The unchanged baseline CW listener also
  faulted at the previously unmapped GPIOA. This does not affect
  radio firmware, key scan implementation or on-air RF.
- Details and next evidence gates:
  `docs/flux-timed-receive.md`. No radios physically touched.

## December 9: UV-21 sample-path evidence, not fabricated PCM

The native UV-21 build now contains a bounded observational UART
command, `rxp ?` / `rxp snap`, plus a host dry-run/explicitly opted-in
read-only collection CLI. It reads only the existing VOX ADC0 input
and BK4829 raw diagnostic registers and restores ADC configuration.
The current board pin census identifies PA0 as VOX (possibly mic
activity), *not* proven receive AF; no digital audio, IF or tone stream
is advertised. The linked native emulator exercises command dispatch,
RF/PA inactivity, ADC state restoration and refusal when GPIO
preconditions are invalid. No physical radio was flashed, retuned
or read. Evidence and next hardware qualification gates are in
`docs/flux-uv21-acquisition-evidence.md`.

## December 9 K6 source evidence and cross-variant isolation

Original FD6818 and FD6818B historically reused the same patched Aura
staging checkout, so building B after the original changed what the
original inspector read (without changing its compiled image). The
original-chip builder now serializes on the shared pack lock and
archives eight safety-critical generated source files with the exact
image SHA-256. Its `inspect()` and tests read only that image-bound
snapshot, not the volatile B-chip stage. See
`docs/flux-k6-first-restoration.md`. This makes the two K6 build
checks independently reproducible while preserving the actual shared
Flux host and CPU/ABI policy.
