# K6 Scan/live firmware link recovery — 2026-12-09

This checkpoint restores the newer Rust live dispatcher, bounded native module
RUN/cancel, RAM staging, typed KUL2 module install/removal, CAT/PTT lease,
normal UI screenshots/keys, resident Scan API32/33 and cooperative API34 module
UI. The matching C loader/library functions and shared legacy/live capability
record were recovered. The old CRC implementation is preserved. The reference
module screenshot implementation renders on the host LCD stack; the queue is
now explicitly cleared at both module entry and completion.

All new resident functionality is opt-in. `K6_SCAN_DSP=1` requires FD6818B,
Scan, live serial, remote UI, RAM0 stack and no Sotto, and live serial requires
SPI library, FD6818B and the TX watchdog. The Scan ABI declares 34 but reserves
26–31 without implementing their optional callbacks: the C loader explicitly
refuses those image levels, preserving older ordinary modules and API32–34.
The original FD6818 preservation profile is not enabled with this live host.
The normal catalog builder refuses Scan DSP until its compatible bundle path
is implemented. The Scan build refuses a generated checkout containing prior
Scan overlays and requires clean pinned Aura; it cannot emit a binary with less
than 512 bytes of application flash reserve.

## Linked results

Isolated worktree `/storage5/dev/flux-scan-link-lab.5QDxOO`; the canonical
checkout's generated Aura and its existing firmware/pack outputs were not
modified. Local clones pinned Aura c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac
and Sotto 7715cecc0e6b3f2fbacdd17260026e12a952037a. The first two attempts
found a missing Sotto submodule in the lab and then a missing shared capability
record helper; both were corrected. The link-test profile was Base+Scan, not
the full four-pack and not a signed release:

```
K6_SCAN_DSP=1 K6_LIVE_SERIAL=1 K6_REMOTE_UI=1 K6_RAM0=stack \
K6_USER_STORE=1 K6_MEMORY_BANK=1 K6_SERIAL_TRANSPORT=1 \
K6_FONT_SUBSET=1 K6_RASTER_BOOT=1 K6_LEAN_TXDOG=1 K6_TX_PROFILE=fcc \
K6_IMAGE_NAME=flux-scan-link-guarded sh firmware/k6-aura/build-fd6818b.sh
```

| Link | Flash bytes | Over 122,880 | Over 122,368 release ceiling |
|---|---:|---:|---:|
| First integrated link | 130,944 | 8,064 | 8,576 |
| Isolated size experiment | 125,188 | 2,308 | 2,820 |
| Final guarded canonical-source link | 130,956 | 8,076 | 8,588 |

The size experiment used reference C-only full LTO, compact text/ascii UI,
glyph draw iteration, shared page compositor and font-output optimizations
from `research/scan-dsp-20261207`. Those changes were **not** promoted to
canonical source: they need separate regression work for existing Designer,
rendering and portability behavior. Logs are `/tmp/flux-scan-link-lab-unoptimized.log`,
`/tmp/flux-scan-link-optimized.log`, `/tmp/flux-scan-link-guarded.log`.
The final link intentionally exits 1 with the 512-byte reserve gate; the
ELF is a research measurement, not an installable binary. No flash, serial
connection, module install or transmit was performed.

## Tests and open issues

Final focused suite: 32 passed (Scan admission and ABI holes, native module
UI checkpoints, live envelope validation, KUL2 signed mutation and interruption
recovery, resident Cortex-M0 regressions, scanner ABI/build). A broader initial
run reported 97 passes, 32 skips, four expected failures, and three failures
because the Python environment lacks capstone; several host fixture binaries
also were not built. Do not claim full-suite success or physical parity.

Next: qualify the reference size reductions, compare linked symbol sizes and
RAM/stack layout, integrate the compatible API34 pack/catalog module selection,
then restore full Base/Designer/Scan/Data and optional Inbox/PWM features. The
existing working four-pack artifacts remain untouched. No new release or UV-21
admission is justified by this link. Real remote module UI and RF tests still
require the exact qualified build on hardware.
