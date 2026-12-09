# Project guidance

## Required architecture direction: one Flux userland

- Read [Flux portability goal](docs/flux-portability-goal.md) before porting
  hardware or refactoring applications. **One shared Flux userland, multiple
  hardware backends.** Preserve existing Flux apps, feature packs, navigation,
  settings, theme model, module lifecycle and workflows as closely as hardware
  permits; extract existing implementation into shared source rather than
  reimplementing Flux independently for each radio.
- Board/chip differences belong in target adapters. Select drivers at build
  time; use capabilities and measured resource limits to gate features.
  Shared source does not imply identical module binaries across ABIs.
- A Flux-branded bring-up shell or upstream app is temporary scaffolding,
  not userland parity. Any unavoidable application divergence requires a
  documented hardware reason and convergence plan. Keep catalog, emulator,
  Designer and build/install tooling target-aware and consistent with the
  same feature model.

## K6-first restoration gate (current priority)

- **Restore and physically qualify the K6 reference experience before
  new UV-21 userland features.** See `docs/flux-k6-first-restoration.md`
  and `config/flux-k6-restoration-baseline.json`. The canonical
  checkout runs `tools/flux_k6_restoration.py --pack <staged-fourpack>`
  to check the FD6818B four-pack, 12 visible K6 catalog bundles,
  original FD6818 RX-only image boundaries and artifact hashes.
- The source restoration checkpoint **does not certify actual radio
  behavior or unlock UV-21**. All four historical K6 SURF regressions
  (refresh key latency, pulsed caret, HOLD and MONITOR caret height)
  now pass in the native emulator. The K6 release gate accepts
  **zero** new or reintroduced SURF failures. Physical K6 RF/key
  qualification and module/catalog install remain outstanding.
  Protect signed module storage, the VFO/settings experience,
  navigation, Designer, Data RX and optional Sotto/PWM behavior.
- New portable abstractions must preserve K6M and K6 firmware linked
  resources and real module behavior first; continue UV-21 emulator
  infrastructure only where it cannot weaken the reference baseline.
  UV-21 must join the existing Flux app/pack/catalog, not implement
  another independent shell.

## Unified portability integration

- Current coordination point: `integration/flux-portability-20261208`
  in `/storage5/dev/flux-portability-integration-20261208`. See
  [`current workstream`](docs/flux-portability-current-workstream.md) for
  verified K6 FD6818B, original FD6818, and UV-21 V0.06 status, the
  combined SURF lens/peak policy, deferred Data/Sotto/OTA and next gates.
- Do not continue separate permanent K6/UV-21 versions of shared Flux
  SURF, VFO, menu, state, settings, theme or module lifecycle. Extract
  common policy from the existing K6 implementation; board-specific
  operations live in adapters. Preserve existing chip ABI and proven RF.
- The older UV-21 and original-K6 worktree branches are historical sources;
  do not reset them or copy generated images across targets. Merge reviewed
  changes into the coordinated worktree and test both families.

## Working conventions

- Work in the intended Flux checkout; inspect Git status and preserve unrelated work.
- Keep the K6 browser workbench (`sim/k6ide.py` and `sim/k6ide_templates/`) aligned with changes
  to the emulator and app UI.
- The workbench should bind to `0.0.0.0:5056` by default so it can be followed from another
  machine. The workbench is unauthenticated; bind to loopback on untrusted networks. Do not expose it publicly.
- Keep simulator outputs, virtual SPI images, radio backups, firmware build outputs, and signing
  keys out of Git. Update `.gitignore` when a new generated path is introduced.
- Commit small, coherent workbench changes as they are completed. Inspect status first and stage
  only files for the current change; preserve unrelated in-progress work.
- Emulator evidence does not establish physical-radio or RF behavior.
- For new firmware/module UI work, consult `docs/k6-ui-conventions.md` and keep key semantics, VFO handoff and simulator interactions consistent; document deliberate exceptions.

## Cross-platform module discipline

- Keep module behavior in shared sources and consume the minimal checked
  `radio_api_t` service prefix through `flux_module_port.h` whenever
  possible. K6M/ABI1 and UV-21 U2M/ABI2 remain distinct native signed
  binaries; never reinterpret or bypass their loader/signer checks.
- See `docs/flux-portable-modules.md` and
  `tools/flux_module_portable.py`. Generated PIC code/receipts are
  unsigned and non-installable; capability/target identity is mandatory
  before packaging a physical module.
- UV-21 SURF's horizontal UI lives in its pinned source overlay and
  `radios/uv21-reference/uv21_horizontal.inc`. Keep the core scanner,
  RF services and source-portable module behavior independent of screen
  orientation; preserve physical portrait layout and control semantics.

- Use `tools/flux.py catalog --portable` (or its module-specific underlying
  `tools/flux_module_portable.py`) for shared-source module admission.
  Never present the staged `.code.bin` files as installable or signed:
  CPU/ABI, RX capabilities, module-arena budget and physical acceptance
  are separate gates. Preserve the existing native UV-21 catalog path.

## Portable Designer preview and package safety

- `/themes` edits the original 128x64 native K6T design, then previews
  semantic VFO/SURF roles through `theme-target-preview.js` on the real
  K6 and UV-21 device profiles. Do not present the browser UV-21 view as
  physical RF/screen evidence or interpret K6 mono pixels as UV-21 color.
- Portable `.fluxdesign.json` is versioned **design source only**. Keep
  native `.fluxtheme` K6T routes and K6 signed-theme storage unchanged.
  UV-21 native Designer install/runtime is not yet implemented or signed.
  See `docs/flux-designer-portable.md` for validation gates.

## UV-21 Designer runtime safety gate

- Only seven RGB565 palette roles currently have a real UV-21 runtime
  preview. `th set` uses a bounded CRC16-XMODEM checked UART line and
  changes RAM only. `th ?`/`th reset` are safe text commands. They never
  flash or modify the signed U2M loader, calibration, or NOR theme storage.
- Do not claim the K6 bitmap/layout/studio format is installable on UV-21.
  Native SURF still has some hardcoded colors. See
  `docs/flux-designer-portable.md`. The CLI requires explicit `--apply
  --port`, and the editor's copy button does not contact the radio.

## Whole-Flux module portability, not SURF-specific

- Treat SURF as the first integration pilot. Port all eligible named
  modules via shared userland source and explicitly scoped hardware
  adapters. The review ledger and blockers are generated by
  `tools/flux_module_coverage.py` using all 33 curated catalog entries
  and all 156 K6 module source files; update the reviewed blocker table
  when the catalog changes. Never auto-admit unreviewed source variants.
- UV-21 now offers an emulator-validated append-only U2M ABI2 **API level
  2** module text/bar/flush/key-poll interface. Preserve original API1
  offset order, signature/checks and serial fallback in
  `flux_module_view.h`. K6M ABI1 is distinct. Do not expose PA, NOR,
  mutable factory memory or GPIO through module UI callbacks.
- `modules/portable/rflimits.c` is a conservative RX-only subset of K6's
  full RF lab sweep, not a wholesale clone. The original K6 `rflimits.c`
  owns the legacy wide-band/screen behavior; both share the identical
  receive-sampling kernel. RF coverage and stack headroom still require
  physical testing before any unsigned U2M stage can be installed.

## Hardware abstraction rule for new Flux modules

- New or migrated portable applications must NOT call raw `fd_read`,
  `fd_write`, `tune`, GPIO/DMA/MMIO, or K6-native TX functions directly.
  They bind semantic services through `c/common/flux_module_rx.h` and
  use only `c/common/flux_rx_hal.h` for receive algorithms. Driver
  register maps belong in `c/backends/*`; target tune policy belongs
  in `c/k6/*` or `radios/<target>-reference/*` backends.
- Every source-portable catalog entry must list `required_hal_services`;
  target manifests must explicitly advertise them. Admission rejects
  bypassing source and undeclared/missing services. The static check is
  not a substitute for reviewing C includes or running fake-device and
  native K6M/U2M emulator tests. See `docs/flux-hardware-abstraction.md`.
- Do NOT conflate RSSI estimates with calibrated signal power, or BK
  register diagnostics with generic PLL lock. Unknown chip ID does not
  preclude RX MAP signal observation; RF Limits *does* require a verified
  backend diagnostic. All scan frequencies must be prevalidated before
  hardware tuning and before source modules are staged for signing.


## Timed capture integrity and shared Morse decoder

- Do not equate K6 GP0 DMA/1-bit IF, FD6818 tone detector and
  UV-21 speaker FM monitor. They are different resources. A speaker
  route is NOT a digital sample provider.
- `c/common/flux_timed_rx_hal.h` declares formats and explicit
  timebase/overrun/source-quality flags. The first backend is K6-only
  `c/k6/flux_k6_tone_backend.h`; its polls carry uncalibrated host
  timestamps (uncertain), not a disciplined ADC sample clock.
- CW decoder is now pure common `c/common/flux_cwid.h/.c`, with
  compatibility K6 wrappers. Keep the recorded-air M0 replays
  green. UV-21 synthetic U2M decoder tests demonstrate codec
  source portability, NOT live audio acquisition.
- Use `required_timed_rx_services` with target-profile
  `timed_rx_services` for any module depending on a sample source.
  UV-21 presently advertises ZERO such sources. Never infer
  availability or introduce dummy/noise fallback to make a module
  'work'; obtain physical ADC/AF/IF evidence and verify capture
  provenance first. See `docs/flux-timed-receive.md`.

### UV-21 acoustic/sample acquisition evidence guard

The UART `rxp ?` / `rxp snap` diagnostic observes raw ADC0 (stock VOX),
REG6F, REG0B and RSSI. All are *unqualified diagnostic inputs*, not
PCM, IF, IQ or a confirmed tone-gate decoder source. Never set UV-21
`timed_rx_services` based solely on `rxp` data, an emulator's synthetic
ADC, audio audible through PB2 or raw REG0B status. The host CLI
`tools/flux_uv21_rx_probe.py` is dry-run by default; physical runs
must require a known radio, the exact stable cable path and explicit
`--apply`. Never infer the UV-21 port from a ttyUSB number. Source,
safety and evidence gate: `docs/flux-uv21-acquisition-evidence.md`.

### K6 generated source evidence: do not inspect another chip's stage

Original K6 FD6818 and B-chip use the same historic generated Aura
patch worktree. The original builder now takes `exclusive_build()`
and snapshots generated safety-critical sources under
`out-fd6818/source-evidence`, with SHA manifest bound to image hash,
source pin and target. Its `inspect()` uses the snapshot. DO NOT change
this to inspect `build/aura-fd6818b-port` after another variant's
build; the latter may contain B-chip API/guards, which is NOT the
original build's source. Preserve separate original-chip KUL2/PA
safety checks. See `docs/flux-k6-first-restoration.md`.

### FD6818B hardware SURF FIX trial and live UI restoration

The FD6818B on stable AIOC `e6af84bd` has an extra RX-only `SURF FIX`
API16 module in **KUL2 slot 27**, installed with `tools/k6_surf_trial.py`
after verified full 2-MiB SPI backup. Original SURF slot 0 and all other
28 pre-existing objects remain unchanged; private backup and install
receipt live under `~/radio-backups/k6-fd6818b-pre-surf-fix-20261209/`.
The original orange FD6818 AIOC `2bbaa2ec` was not contacted.
The restored live-serial CLI and `tools/k6_module_ui_lab.py` can
screenshot, queue keys and confirm TX-off standby. **This does NOT
prove a module actually executed.** A direct physical RUN of the
9,620-byte SURF FIX in slot 27 returned **-4**: 11,776-B arena minus
1,040-B live LCD reserve minus 9,644-B image leaves only 1,092-B
scratch, less than the 1,500-B SURF state. Current trial CLI refuses
reinstallation of an image that cannot meet the scratch budget.
Do not promote the current 119,584-byte four-pack as a replacement for
firmware `773cac6cbea9e419`: it lacks the verified live serial,
LCD and native module UI path. The existing running 122,840-byte
firmware also has only 40 bytes flash headroom, below the production
512-byte limit. The strict xfailed integration tests intentionally
track the missing installer, C envelope and firmware UI paths.
See `docs/flux-k6-first-restoration.md` for measurements and gating.
