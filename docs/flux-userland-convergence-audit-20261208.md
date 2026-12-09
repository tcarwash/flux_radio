# Flux userland convergence audit — first implementation slice

Scope: K6 FD6818B as behavioral reference, UV-21 Pro V4 V01 as experimental
backend. Authority: [portability goal](flux-portability-goal.md). Evidence here
is source inspection and targeted builds/tests, **not** a claim of feature parity.

## Current split, with named implementation locations

| Behavior | Established K6 code | UV-21 today | Convergence requirement |
| --- | --- | --- | --- |
| VFO, navigation, launcher | K6 Aura Rust host and its build overlays in `firmware/k6-aura/`; module UI in `c/k6/mod/` | `radios/uv21-reference/flux_panel.c` uses shared `c/common/flux_vfo.c`, but has its own seven-item menu and input loop | Extract K6 userland actions, modes and navigation into common policy, leaving layout/key events in adapters. Do **not** declare the current UV-21 shell equivalent. |
| Scan/SURF | Full peak-detecting 63-bin logarithmic SURF in `c/k6/mod/surf.c`; additional EXPLORE and IQ paths in K6 source | Upstream UV-21 SURF via disposable overlay plus Flux diagnostic waterfall | Port **actual** Flux SURF behaviors through a board RX/audio/input/display service. Keep SURF, EXPLORE, SURF-IQ distinct. |
| Scan frequency lens | Original K6 Q12 nonlinear 63-bin lens, six spans and ±20-kHz fixed detail region | Previous independent 48-bin 5-kHz linear sweep | **First shared-code slice:** `c/common/flux_surf_lens.h` now supplies precisely the K6 frequency map to both K6 SURF and UV-21 receive-only diagnostic view. No claim of peaks, navigation, or IQ parity. |
| RF/audio | `radios/k6/rf_rx.h` and existing K6 services | `radios/uv21-reference/rf_rx.h`, upstream BK driver and GPIO amplifier | Preserve shared service contracts; finish calibrated signal-quality, audio, demod, power and handoff lifecycle. |
| Theme/Designer | K6 Designer + custom assets through `firmware/k6-aura/` | Shared palette roles/presets on Flux pages only; upstream SURF unchanged | Extract the Designer data model and responsive layout; don't rename preset themes as full Designer. |
| Data | K6 feature pack + module services | No equivalent UV-21 integrated Data apps | Define target capability dependencies and port shared application logic; don't infer IQ or native GP0 acquisition. |
| Memories/settings | K6 packed system/user libraries and settings | RAM-only VFO/theme/backlight; external NOR protected read-only | Build shared versioned persistence API with board mapping and rollback; no factory-region writes without separate validation. |
| Module lifecycle | K6 module ABI, catalog, signing, library | Physical U2M ABI 2 signed RAM diagnostics, no shared catalog install flow | Portable source and manifests, target-native binaries/signatures, capability admission, run/return/error handling. |
| Tools/emulator | K6 builder, module catalog, K6 emulator/workbench | Pinned UV-21 reference builder/emulator/catalog supports diagnostics | One target-selected workflow; keep flash and feature packs gated to evidence. |

## Evidence and limits of the lens extraction

The K6 lens keeps exactly **63** sampling positions, indices 0–62 and center
index 31; offsets are 500-Hz units. Six fixed-point parameter pairs preserve
the K6 geometry: ±100 kHz, ±250 kHz, ±500 kHz, ±1 MHz, ±2.5 MHz and ±5 MHz
with the innermost eight bins covering about 20 kHz. The common routine has
no hardware I/O or dynamic allocation and returns zero for invalid or
out-of-band sample positions.

UV-21 diagnostic scan uses that same curve at ±100 kHz in place of its prior
independent linear sweep. It now records 63 bins × 12 rows (756 B) instead of
48 × 16 (768 B), with 63 B instead of 48 B for its current spectrum.
This changes the history-plus-spectrum static allocation by **+3 bytes**.
The offset table uses 64 B of stack while the diagnostic view runs. None
of this substitutes for the real K6 SURF application or implements its
peak detection, auto-park, axis annotation, frequency controls, repeater
overlay, waterfall semantics, or audio behavior.

The shared source is deliberately statically compiled into each target:
there is **no** cross-ABI module binary, and no K6 radio-specific register
access in the common lens.

## Successive acceptance gates

1. **Lens source parity:** Native unit tests compare all 63 positions and six
   spans against the original K6 fixed-point policy; invalid-range tests;
   K6 module build and emulator regression.
2. **UV-21 backend integration:** Pinned lean firmware builds within 60 KiB
   flash / 16 KiB RAM, emulator runs a receive-only scan, restores RF/AF
   state and never transmits. Then compare against physical capture,
   separately from a firmware flash.
3. **Application convergence:** Map K6 launcher actions and VFO behavior to
   target-independent transitions rather than bolting more commands into
   `flux_panel.c`. Maintain input/exit and U2M handoff during migration.
4. **SURF parity:** Shared policy for tuning lens, peaks, settle/RSSI quality,
   auto/monitor, selection and scan state; platform operations for RF,
   audio, display, keys and clock. K6 remains golden behavior.
5. **Pack parity:** Base and Scan workflows real on both targets; Designer
   and Data follow with explicit memory/service constraints. Optional
   Sotto/OTA/TX do not block initial receive parity.

Full feature parity remains **unverified**. This audit is a migration map,
not a declaration that the temporary UV-21 UI is Flux-complete.

## Historical source review and resource constraints

The originating multi-device discussion (shared by the operator at
<https://chatgpt.com/share/6b18dfa9-b5ec-83e8-b6c2-bd50c1d80ce6>)
was reviewed in addition to the current goal document. It established:
- Extract the **existing** K6 userland, not only UI lookalikes or new
  reference applications, and preserve the existing Rust/C firmware behavior.
- Respond to screen size and color through semantic roles and adaptive
  layout instead of scaling the K6 image wholesale.
- Preserve current K6 behavior/ABI with static target binding and resource
  gates; original milestones had identical K6 binaries or zero linked growth.
- Reuse the already-established common resource planner, cooperative scheduler,
  RF leases and async scan instead of creating a second concurrency system.
- Advance emulator/catalog/feature-pack workflows together with firmware.

The baseline before this slice compiled K6 SURF/SURFAUTO/SURFKEYS to
9,060/9,288/9,288 code bytes. Current shared lens compile gives
9,068/9,296/9,296 bytes (+8 B each), no change to the module ABI.
The K6 linked **host firmware** itself has not changed in this slice.
K6 SURF's four known historical failures remain the same as the
previous source baseline: key response during refresh, pulsed caret,
and paused caret height for HOLD and MON; they are not evidence of new
regression. See `docs/flux-multidevice.md` for earlier baseline evidence.

UV-21 previous 34,032 B candidate vs shared-lens 34,128 B (96 B increase);
static RAM changes from .data 72 + .bss 13,672 to .data 72 + .bss 13,680
(+8 B, including alignment). The earlier candidate predates the shared lens,
and neither build authorizes flashing. RX-only physical tests apply to the
previous flashed image, **not** this new candidate.

## Second convergence slice: shared SURF peaks and settled candidate evidence

The original K6 peak/caret policy has been partially extracted into
`c/common/flux_surf_peaks.h` and consumed by **both** the K6 SURF module
and UV-21's temporary diagnostic view. It preserves K6's 8-byte peak record
layout, RSSI encoding (dBm+174, 0=unknown), right-hand equal-level peak
selection, lower-quartile noise-floor calculation, ±20-kHz plateau grouping,
confirmed record matching, and time-driven caret decay. Caller-owned buffers;
no heap, hardware register access, runtime backend selector, or binary ABI
unification. Existing board-specific RF tuning/settling remains in adapters.

The K6 uses the common functions for is_peak, floor_q, plateau grouping,
`pm_heard`, `pm_good`, and the decay phase of `pm_fall`. The remainder of
`pm_push`, including *immediate* confirmation of rising bursts, high-resolution
sub-bin acquisition, retry policy and peak selection/refinement, is still in
the original K6 source. Do not mistake this partial extraction for full
SURF convergence.

The UV-21 diagnostic lens now retains up to eight shared peak records. After
its 63-bin acquisition it applies the common candidate/floor/plateau policy,
performs up to four additional 12-ms settled readbacks to validate candidate
frequencies, and marks surviving confirmed records above the waterfall. Its
rechecks happen **after** a sweep, not during a rising bin as in the actual
K6 SURF. It can miss short pulsed signals. The current noise floor is a
relative estimate rather than a calibrated, hardware-comparable measure. No
SURF peak-jump/selection workflow, gain, audio parking, scan zoom, repeater
overlay, or SURF-IQ acquisition is claimed. The diagnostic remains receive-only
and returns tuning to the selected VFO.

A real linked UV-21 Cortex-M4 image in the emulator, with a synthetic
439.500-MHz carrier at -70 dBm, reported `flux scan peaks
floor_absdbm=125 confirmed=1 remembered=1`; a marker appeared at bin 31
and the speaker/PA remained off. This is simulated RF + actual compiled
firmware, **not** new physical RF evidence. A second no-carrier emulator
run at the same -125-dBm floor produced `confirmed=0 remembered=0`,
without speaker or PA activation. The physical radio still runs
the previous verified image and has not been flashed for this change.

Current linked UV-21 diagnostic candidate: **35,144 bytes** flash,
`.text=35,072`, `.data=72`, `.bss=13,744`; 2,568 B of static-SRAM
headroom in the 16,384 B region **before runtime stack and ISR usage**.
Compared to the prior 34,128-B lens checkpoint, peak tracking added
1,016 B flash and 64 B BSS. Native shared-policy tests exercise record
layout, negative/edge cases, floor quantile, plateau ties, confirmation,
expiration and replacement. The K6 SURF variants compile as
9,032/9,368/9,252 bytes (SURF/SURFAUTO/SURFKEYS). These are module
payload sizes, not production host firmware size; the SURFAUTO increase
needs stack/headroom verification before using that bench variant on hardware.

Next convergence step: move K6's *entire* `pm_push` candidate/confirmation
state machine, variable-width sub-read acquisition and peak-jump/refinement
into the shared app policy, supplied by bounded RF callbacks and the common
resource owner. Avoid expanding UV-21 diagnostic-only UI logic into a second
permanent SURF application. Preserve the K6's established module ABI and
existing four baseline simulator issues independently.

### Validation checkpoint for the second slice

- Native shared SURF lens and peak-policy regression: **15 passed**.
- K6 SURF full regression: **39 passed, four existing baseline failures**.
  Those failures are exactly the previously recorded key timing, pulsed
  caret and paused HOLD/MON caret assertions; no additional failures.
- Final K6 module code sizes: SURF **9,032 B**, SURFAUTO **9,368 B**,
  SURFKEYS **9,252 B**. Full-feature linked K6 host firmware and actual
  module stack limits were not requalified in this slice.
- Linked UV-21 Cortex-M4 firmware emulator: **three integration tests passed**
  (boot/module handoff, theme/waterfall, settled peak + no-carrier case).
  Catalog tests also passed; a follow-up run of the updated peak regression
  passed after the final shared constants were aligned.
- The UV-21 scanner's new candidate has **not** been flashed or tested on
  physical hardware. Its flash and static-RAM margins do not constitute
  safe ISR/stack or audio-timing qualification.

## Third convergence slice: shared `pm_push` state, rising-bin confirmation and directional selection

The original K6 **record matching, lowest-caret replacement, bad-record
countdown/retry, settled confirmation, caret lifting and selection** have
been extracted from `pm_push()` / `jump()` into the same
`c/common/flux_surf_peaks.h` used by the UV-21 diagnostic.
The shared `flux_surf_peak_offer()` returns a **read-needed action**
instead of tuning or blocking inside common policy. The target owns
its receiver lease and can complete it with `flux_surf_peak_finish()`
when a settled result is available. K6 executes the read synchronously
for now, exactly as before; a future nonblocking acquisition service can
honor the same action in phases. `flux_surf_peak_confirm_rise()` is
shared and used **during the sweep** by both targets. The directional
`flux_surf_peak_select()` accepts a raster callback so K6 can retain
its compact existing `udiv()` routine instead of accidentally linking
`__aeabi_uidivmod` into the constrained module.

The UV-21 foreground **receive-only** diagnostic now retains one prior
sweep of unscaled RSSI (63 B), shares the K6 four-per-sweep settled
confirmation budget between immediate and after-sweep requests, and
tries to confirm a rising bin with an additional **9 ms** settle after
its existing **3 ms** read. Candidate records use a **provisional**
30-kHz uncertainty when immediately heard through the BK chip's wide
filter, to limit nearby duplicate candidates; the ordinary plateau
probe can refine it later. `immediate=N` appears in the diagnostic
serial receipt. The remaining UV-21 display, VFO, module handoff,
nonblocking scheduler and RF-ownership integration are *not* yet the
full K6 Flux SURF application.

### Tested evidence

- Native C policy tests exercise the real shared header: **8 passed**,
  including staged two-phase settled reads, noise rejection, bad-record
  retry scheduling, matching/replacement, directional selection, no ABI
  growth and immediate/rising conditions. Peak records remain **8 B**.
- K6 SURF, SURFAUTO and SURFKEYS Cortex-M0 module images still link,
  with the old ABI and resource bounds: **9,288 / 9,620 / 9,508 bytes**.
  This is a **+256 / +252 / +256-byte** payload cost compared with the
  previous shared-peak implementation (9,032 / 9,368 / 9,252 B).
  K6 module arena is 11,776 B; these remain within the project's
  module-store constraints, but physical stack headroom should be
  checked before distributing new modules broadly.
- K6's *full* SURF emulator suite remains **39 passed, four historical
  failures**, exactly the previous known input-refresh/pulsed-caret/
  paused-caret cases; no new failures. Those four are **not fixed**.
- The newly linked UV-21 Cortex-M4 candidate passed carrier/no-carrier
  actual-image tests and a **controlled signal-onset** test: starting
  from one completely quiet sweep, a strong 439.500 MHz simulated
  carrier was turned on, `immediate>0` was observed before the end of
  the next sweeping cycle, and a remembered confirmed peak remained
  after unkeying. Audio amplifier and PA remained off. This is not
  physical RF evidence and does not establish true 250-ms packet
  reception or calibrated noise handling on the real board.
- Latest UV-21 linked diagnostic image: **35,680 bytes flash**,
  **13,880 bytes static RAM**, leaving **2,504 bytes SRAM before stack
  and ISR allocation**. Compared with the earlier 35,144-byte,
  13,816-byte second-slice image, growth is **536 B flash and 64 B RAM**.
  No physical flash was attempted; **physical deployment is not
  approved on static-memory margin alone**.

### Remaining SURF convergence

K6's **wide-bin sub-reads** (20-kHz spacing), post-jump
`refine_lens()`, settled-floor calibration, selectable gain/demod/audio,
frequency-raster navigation and saved repeater overlays are still
K6-specific. UV-21 uses the common source for peak/caret decisions but
retains a temporary waterfall diagnostic. Continue extracting real K6
behavior behind the existing resource scheduler and receiver-session
ownership; do not build a second permanent SURF state machine on UV-21.
