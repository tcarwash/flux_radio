# Large-component flash recovery — 2026-12-09

Baseline: five-page research profile, Base/Designer/Scan/Data + Inbox/PWM,
136024 B, release ceiling 122368 B, deficit 13656 B. Preserve existing
userland, installed module ABI, user/system partition isolation and
independent TX watchdog. Small overlays have demonstrated 4156 B of net
savings vs the resident + installer control, but cannot be the only strategy.
No new feature omissions. No new linked combined firmware in this checkpoint.

## Inventory (actual linked named text, not estimated savings)

`python3 tools/k6_large_component_audit.py /tmp/flux-fourpack-theme-page-guarded.elf --probe-surf`
produces a reproducible report. JSON: `/tmp/flux-k6-large-component-audit.json`.
The chosen disjoint symbol groups are:

| Group | Named bytes |
|---|---:|
| Settings interaction and value dispatch | 5856 |
| Module screen renderer | 2160 |
| Standby and Designer renderer | 4726 |
| Live command dispatch | 3584 |
| Legacy programming and cable sessions (including installer command) | 5572 |
| Main and App construction | 11572 |

These are gross named text bytes, not independent savings; callees, inlining,
rodata and glue affect real linked deltas. Main/construction contains mixed
boot and hot-loop code: do not move as a single block. Never externalize the
watchdog, RF safety gates, basic recovery/cable bootstrap or page verifier.

## Whole SURF sizing experiment

Compile unchanged full resident wide-SURF source as an unregistered standalone
Thumb page, with and without its existing split renderer. In the split probe
only, the draw call is bound to the current ELF symbol; no page is executed.
The build tool emits a size report, not a page artifact. Code+32 B envelope:
10376 B whole, 8352 B split. LTO probe gave 10376/8372 B, no benefit.
Protected arena 11776 minus state 2880 and LCD callback reserve 1040 leaves
7856 B for executable code even with the current 3516 B launcher removed.
Whole engine over by 2520; split over by 496. The split engine with the 3072 B
renderer lease concurrently present is over by 3568; with the 3996 B IQ
frame/UI workspace present is over by 4492. These are optimistic placement
bounds, not a stack high-water qualification. Simple full-engine paging is
not viable without changing code lifetimes. Keep receiver restore in a
resident coordinator; use finite begin/step/end phase callbacks returning to
resident before evicting any code or switching to IQ. No return PC, retained
LCD pointer, live DMA or resource lease may refer into evicted code.

## Prioritized architectural work

1. **Settings and menu subsystem**: make one portable descriptor for item
   names, domains, edit policies and display formats; compile policy into
   compact tables/shared interpreter. Retain typed resident hardware actions
   and persistence, including TX-related validation. Test the same settings
   interactions on both targets. Measure full matched link, not just size of
   a formatting helper. The existing formatter page covers only a subset.
2. **Programming and live control**: factor the common V1/V2 operations and
   legacy cable/CPS data transforms into a stable request/action boundary.
   Preserve protocol compatibility, live remote UI, install, screenshot,
   cancel and watchdog. Cold exclusive cable-session operations are candidate
   pages, but the signed installer/bootstrap must remain resident, and uploads
   already use arena. Reuse staging only where exclusive ownership is proved.
3. **Display engine**: unify repeated widget and module LCD composition around
   a target-independent view model and clipped bitmap/text primitives; keep
   resident LCD transport and active-module screen/callback ownership. Large
   foreground views can use mutually exclusive pages; don't allocate a new
   frame buffer or keep a pointer into the page after eviction. Validate exact
   pixel parity and timing, not merely equivalent text.
4. **Scan application**: convert full wide engine into a resumable state
   machine, using smaller phase-local code leases (bound 3860 B while IQ
   workspace retained even with no launcher). Avoid parallel implementations
   of userland logic. Continue with RX-only emulator tests before hardware.
5. **Boot/application construction**: use source/inline attribution to separate
   true cold boot from main loop, compact static initialization and repeated
   generic glue. Boot must work with erased/mismatched system SPI.

Use matched linked builds after every architectural change; aim at multi-KiB
net improvements, not speculative additive sums. Keep 512 B release reserve,
11,776 B arena, no changes to physical firmware/catalog or UV21 promotion.
Current profile remains intentionally non-installable. No radio access.
