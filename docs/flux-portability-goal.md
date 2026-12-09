# Flux portability goal: one userland, multiple hardware backends

**Project direction, 2026-12-08.** This document defines the architectural
goal for all radio ports and refactoring work. It is not a claim that
all targets already meet it. It takes precedence over historical
bring-up plans when interpreting the intended end state.

## The goal

Flux is one radio operating environment, not a family of independently
implemented custom firmwares with the same name. A new supported radio
should run **the existing Flux userland, as nearly unchanged as its
hardware permits**, on a different hardware backend.

Use the established K6 Flux experience as the behavioral reference:
the same applications, features, feature-pack names and meanings,
navigation, settings, module lifecycle, and configuration model.
When a feature is improved in shared code, every capable target should
benefit from that improvement without a second port of the application.
Differences in screen size, color, keys, CPU, memory, RF silicon and
peripherals are reasons to adapt the backend or presentation, not to
create another product or duplicate the application layer.

The K6 is not a requirement to preserve every implementation detail
forever. Extract its existing behavior into common code incrementally,
and improve that common code for all targets. Do not independently
reimplement an approximation of Flux on each board. A standalone
diagnostic, upstream firmware with a Flux splash, or new minimal
Flux-looking shell is useful bring-up scaffolding, **not full Flux support**.

## Architectural boundary

| Layer | Shared or target-specific? |
|---|---|
| Userland: VFO, memories, menu, settings, launcher, app/module lifecycle, application state, workflows, protocols | Shared source and semantics by default |
| Feature packs: Base, Scan, Designer, Data, optional Sotto and OTA where supported | One shared feature model and implementation wherever feasible; explicit target capability requirements |
| UI: navigation, actions, theme roles, Designer model, status meaning, app views | Shared; adapt layout, font, glyphs, color, and physical key mapping to panel and input capabilities |
| Radio services: RX/TX tuning, mode, bandwidth, RSSI, squelch, gain, audio, sample streams, storage, clock, input, display, serial | Shared contracts and common policy; board/chip adapters implement mechanisms |
| Board and chip implementations: pin mappings, initialization, registers, buses, DMA, interrupts, power, calibration, bootloader, physical flash layout | Target-specific, with reusable chip drivers when hardware really matches |
| Build artifacts: startup, compiler target, linker map, module ABI and relocation, memory budget, signed packages and flash procedure | Target-specific output of common tooling |
| Catalog, emulator/workbench, Designer, build/install/update tools and documentation | One coherent target-aware workflow; adapters and target metadata, not unrelated tools per radio |

A different processor or ABI can require recompilation or a target-specific
module shim. Shared userland means shared source, behavior and service
contracts, **not** identical firmware bytes or universal loadable module
binaries. Keep current K6 ABI and behavior working during migration.
Do not assume a legacy module that touches K6 registers or GPIO is
portable simply because it compiles.

A target is selected at build time. Prefer static binding, compile-time
capability checks, and dead-code elimination on constrained radios.
Runtime capabilities and service availability govern optional behavior;
they do not select or load another board's drivers.

## What counts as a successful port

- Boot into recognizable Flux, with its normal VFO and application
  navigation, not an alternate permanent shell. Match key/action semantics
  and application handoff; adapt to different physical controls.
- Run the same shared applications and feature-pack source, including
  the existing Flux Scan experience (SURF, EXPLORE and SURF-IQ where
  the relevant acquisition path is available), Designer and Data.
  Keep different SURF implementations/diagnostic variants distinct;
  do not use an upstream SURF port as proof of parity with Flux SURF
  or SURF-IQ. Optional Sotto and OTA are not initial RX parity gates.
- Use real board-specific service implementations rather than stubbed
  successes. Expose supported features through the same launcher,
  settings, install and module lifecycle; make omissions explicit.
- Reuse the common theme and layout model. A color screen should use
  additional space and color meaningfully; a monochrome or smaller
  screen should preserve actions, information and familiar navigation.
  Pixel identity between differently sized displays is not the goal.
- Integrate the target into the same catalog and emulator/workbench.
  Build target-specific artifacts from common sources and manifests.
  Catalog admission, emulator capabilities, installed feature packs and
  actual device behavior must agree. Do not offer incompatible binaries.
- Demonstrate hardware behavior, not just a working emulator or menu.
  Record parity per feature and per tested board revision, and distinguish
  implemented, emulated, physically verified, unavailable and deferred.
  Compare linked flash, static RAM, bank/stack headroom and timing against
  matched builds; avoid adding unused backend code to constrained targets.
  Never infer TX or safe flash support from RX or UI success.

## Rules for implementation agents

1. Before creating a new app, menu, state machine, protocol or service,
   inspect the existing Flux implementation and common abstractions.
   Prefer extracting or extending that source. If a shared implementation
   cannot yet be used, document the blocker and a convergence path.
2. Put physical differences in a board/chip adapter; put common behavior
   above that adapter. Do not put target-name branches throughout userland
   or create a permanent per-radio fork of features.
3. Reuse working upstream hardware drivers behind Flux contracts when
   appropriate. Upstream application code may be retained temporarily for
   bring-up or diagnostics; migrate the application layer toward Flux,
   rather than rebuilding Flux around each upstream application.
4. Preserve real resource limits. Gate optional features and compile
   unused code out; reduce buffers or adapt layouts when necessary.
   Prefer a smaller common implementation over duplicate implementations.
   Explicitly record actual hardware constraints instead of declaring
   a feature impossible merely because the current adapter lacks it.
5. Test shared policy on at least the relevant native targets or virtual
   backends, maintain K6 regression and module ABI coverage, and verify
   the hardware-specific behavior separately. Do not count a stub,
   synthetic preview, or upstream app as complete target support.
6. Track every intentional target-specific userland exception with its
   reason, affected features and tests; remove temporary exceptions once
   the backend supports the shared behavior. If architectural constraints
   genuinely require separate implementations, explain why shared source
   is impractical before treating the divergence as permanent.

## Migration and priorities

**Current user-selected sequencing (December 9, 2026):** first finish
the reusable multi-radio architecture, restore the K6 FD6818B and
original FD6818 to the intended working Flux baseline, and verify the
complete K6 catalog/installer and on-device behavior. **Only then**
resume feature-level UV-21 porting using the very same Flux userland.
See [K6-first restoration gate](flux-k6-first-restoration.md) for the
versioned build/catalog contract, historical SURF failures, physical
acceptance and explicit UV-21 rollout boundary.

Keep the existing K6 working while porting the original Flux userland
incrementally. The UV-21 Pro V4 and additional K6 revisions are hardware
backends for the same platform, not separate applications. Future radios
should join this model. For early port validation, prioritize Base and
Scan, then Designer and Data; capability-gate optional Sotto, OTA and TX.
The precise order can depend on actual hardware and current work.

A temporary target-specific entry point is acceptable to bring up a board,
validate a service or bridge existing drivers. Its completion criteria
must be stated in terms of the shared Flux applications and user workflows
it enables. The ultimate acceptance test is that a user who knows Flux
on one radio can use Flux on another, with only hardware-justified
differences in available features and presentation.

See [multi-device architecture](flux-multidevice.md) for implementation
contracts and historical checkpoints, and [UV-21 parity roadmap](uv21-flux-parity-roadmap.md)
for target-specific progress. The current target manifest and physical
validation records, rather than old design notes, describe hardware evidence.
