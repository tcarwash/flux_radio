# Reusable sample acquisition service — research implementation

Baseline 49de85ee, 2026-12-15. Proposed internal contract only; no new published module ABI or radio-capability claim. This branch has not been linked into firmware or flashed.

## Pack allocation

Data owns acquisition, format conversion, DMA and optional serial export. Base retains only capability discovery and an unavailable-service return where needed; keep stable existing APIs. Scan may use the service when available but must preserve RSSI-only operation without Data. Do not add the capability to config/k6-feature-packs.json until a linked implementation and runtime detection exist. No existing APIs renumbered. Prefer a capability bit plus versioned operation table after auditing ABI space. Data is optional, not necessarily enough free MCU flash when all packs are enabled.

## Portable core

c/common/sample_service.{c,h} implements one exclusive owner, lease generation, signed PCM16 / interleaved IQ16, caller-provided host-owned fixed storage, up to four blocks of up to 80 frames, monotonically increasing sample indexes, whole-block drop-newest policy, explicit gap flags/count and clean stop. Rate is nominal for this prototype; timestamps relative to acquisition epoch follow frame index/rate, not a calibrated hardware clock. Absolute epoch, measured rate, RF center/gain and retune metadata belong in future versioned descriptor. Lost-frame counter records producer discontinuities and queue overflow. Producer/consumer calls MUST be serialized; do not call this directly from IRQ while foreground reads. Do not pass overlapping storage/output buffers. Initialize state to zero once per boot. Stop must be called after the actual hardware backend is quiescent, then release storage. No heap or globals.

## Hardware backend migration

Existing firmware/k6-aura/sotto-api30-gp0-capture.rs (DMA1 CH1 IRQ9, raw 1024-byte ring, four 80-sample PCM blocks, TIM17) is a reference, not a drop-in: it ties IRQ mapping to TX watchdog lease, borrows LCD callback-stack region, and conflicts with Inbox LED timer ownership. Extract receive-safe resource manager and dedicated buffer with explicit acquisition/release, IRQ-safe SPSC publication or bounded foreground drain, measured overrun and teardown. Do not disable PTT watchdog or permanently disable LED notifications. Preserve tuning/state, handle module crash/exit and shutdown; verify timer/DMA ownership and rollback. PA11 adapter based on ../flux-pa11-digital-audio commit 94bd21dd, physical 8,192 sample capture at 8904.35 Hz with CRC-valid host decode, not continuous embedded operation. GP0 producer in that branch is offline-tested only. Start with RX-only PCM, then IQ and other boards; raw IF/AF formats distinct from demodulated audio.

## Validation and budget

Host C tests with ASan/UBSan passed: exclusive owner, stale leases, PCM and IQ, FIFO wrap, explicit hardware and software gaps, too-small destination, overflow, stop, generation exhaustion. Cortex-M0 Thumb -Oz object measured 584 bytes reported text including object overhead, zero static data/BSS. Actual linked delta, interrupt backend, module bridge and DMA buffers excluded. Four 80-frame PCM blocks cost 640 bytes, IQ16 1280; metadata/state measured separately. At 8 kHz four blocks hold 40 ms, at 16 kHz 20 ms. Avoid borrowing UI stack. No hardware operation performed.

Next: integrate first read-only host/emulator adapter and prove capture lifecycle, then real RX DMA, gap propagation during UI and serial load, measured CPU/stack/flash on Base/Scan/Designer/Data combinations, capability gate and stable module ABI. Convert APRS and Signal Lab first; retain existing standalone decoder fallback. Separate bench acceptance for continuous PA11/GP0, no data loss, restored state, notification coexistence, and no TX side effects.

## Pass 2 — lifecycle and acquisition replay

Added c/common/sample_capture.{c,h}: foreground backend open/poll/close, one block per pump, explicit unavailable and busy, generation lease, forced owner revoke, failed-close quarantine. Open failure must restore resources itself; close must prove producer stopped before releasing queue/storage. If close fails, fault state retains ownership and buffer, refuses new sessions, and allows retry of teardown. Host must call revoke before freeing module memory or retuning, TX, shutdown; this is an internal contract, not yet connected to radio state transitions. Backend owns a separate interrupt-safe DMA buffer; only foreground publishes into service queue.

Native ASan/UBSan and freestanding compiled Cortex-M0 lifecycle tests under Unicorn passed, including 500 simulated foreground/UI iterations (40,000 frames, zero loss), overload, explicit 200-frame gap, failed close, stale lease, reopen and backend failure. These are isolated machine-code tests, not full firmware emulation, physical timing or actual LCD execution. Lifecycle object 504 bytes; combined two objects 1088 bytes reported text, no static data/BSS. No linked firmware or capability advertising.

Real PA11 capture replay via tools/sample_service_replay.py and tests/c/sample_capture_replay.c: original 8192 unsigned samples converted losslessly to signed PCM16, transported through the C lifecycle/queue in 64-frame blocks, restored to original counts and decoded with BoundedAX25Consumer from the existing PA11 research worktree. Measured rate 8904.347826 Hz retained for decoder. All 8192 samples exact, 0 gaps, 1 CRC-valid frame. Repeat with frame indexes 2816..2879 deliberately omitted: 8128 exact samples, 64 missing, 1 decoder reset, 0 CRC-valid frames. No packet bytes or raw private sample data committed. Fixture is host-only and no real-time CPU claim. Archived input SHA256 4dcbe34b6abf00e6eb3791502dcc57a6f03cfd2146374ee7fb2287bc07933a9a.

Next: audit RX-safe vector mapping independent of TX lease, select a free timing resource or shared clock with wrap-safe checks, reserve non-overlapping DMA memory, and connect close/revoke to actual module and radio lifecycle. Then first full firmware emulator run and linked Base/Data matrix; keep Data capability unadvertised until qualified.

## Pass 3 — receive DMA reduction and resource transaction

New gp0_rx_stage.{c,h} reduces each 512-byte half of a dedicated 1024-byte GP0 DMA ring to eight signed density counts. Validates HT/TC order, TE, NDTR half ownership and post-copy flags; faults latch, caller must stop producer. No direct MMIO or IRQ installation yet. At historically measured 5.71 M reads/s the half deadline is ~89.7 us (~8608 nominal CPU cycles); actual concurrent ISR timing is untested. TIM17 request dependency remains unresolved; Inbox PWM owns it. Receive vector mapping must be coordinated with existing TX watchdog/remap owner, not a fake TX lease. No LCD stack borrowing.

New sample_rx_resources.{c,h} acquires timer/request, clock, route, vector, DMA in order; rolls back in reverse. Failed release retains dependencies. Partial startup failure now also quarantines capture storage via FSC_QUARANTINED. Actual platform callbacks still need implementation and qualification.

12 tests passed: native sanitizer, isolated Thumb execution, existing IF resampling and C reducer against cycle-clocked DMA model (20 halves, 10240 GPIO samples, 160 exact densities; intentionally skipped halves detected). Combined four Cortex-M0 objects 1744 bytes reported text, zero static data/BSS, not linked image size. No hardware, flash or pack capability changes. Next: continuous fixed-point IF-to-PCM and IRQ-safe staging, real RX vector/timer/DMA adapter, full firmware emulator and pack matrix.
