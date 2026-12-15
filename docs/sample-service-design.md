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
