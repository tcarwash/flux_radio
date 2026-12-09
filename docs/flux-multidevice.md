# Flux multi-device architecture — initial display contract

**Architecture goal:** [One Flux userland, multiple hardware backends](flux-portability-goal.md).
Reuse existing Flux applications and feature-pack behavior; target adapters
provide the hardware mechanisms. This document records implementation
checkpoints, some of which describe historical rather than current support.
For current UV-21 progress see the [target parity roadmap](uv21-flux-parity-roadmap.md)
and target manifest. The initial checkpoint below predates physical UV-21
identification and bring-up; it is not a current flash qualification.

## Boundary and migration

Keep a single Flux project. Separate board identity (MCU, memory, bootloader,
pins), device services (display, keys, clock, storage, serial, audio, RF) and
portable behavior (VFO, channel logic, modules, layouts). RF chip capabilities
must be independent of display and board identity. Avoid direct register and
GPIO access in new portable modules; keep it behind board-specific adapters.
Unsupported services must report unavailable, not emulate success. Never infer
TX capability from the screen, RF chip family or an unverified board profile.

Existing K6 modules use a fixed six-line 21-character screen, 128-pixel-wide
monochrome waterfall and custom glyphs. They also may directly scan KD32 GPIO.
Retain all existing API table offsets and level semantics. A legacy display
adapter can preserve the old text canvas, glyphs and waterfall. That alone
does not confer binary compatibility: architecture, relocations, ABI, memory
map and direct peripheral accesses must be checked separately. Keep existing
K6 binaries target-bound; a future portable module manifest must declare
required service capabilities and compatible ABI/target.

## Display service

The new c/common/flux_display.{h,c} contract reports logical width, height,
native pixel format and default font metrics. The board adapter owns rotation,
pixel transport, font rasterization, clipping at glyph level and physical
panel initialization. Logical coordinates start at the top-left. Rectangles
are half-open. Pixel values are canonical mono ink (0/1), gray4 (0..15), or
RGB565 (the driver converts wire byte order if needed). No allocation or
framebuffer is required by the contract.

Portable views use semantic roles for background, text, muted, accent,
selection, RX, TX and warning. Mono retains inverse selection and explicit
labels; never rely on color alone for safety or status. Colors in this initial
palette are provisional. A later theme provider can substitute role colors
without changing the view. The display backend must render text within the
supplied rectangle; text is borrowed for the duration of the callback.

Layout is based on available font cells rather than model name: compact needs
12 columns and 5 rows; expanded needs 20 columns and 9 rows. Both reserve
header, active/secondary VFO and footer; detail gets remaining height and may
be omitted. The sample status renderer is a smoke-test reference, not a
replacement for the current K6 VFO. More sophisticated layouts (side-by-side,
larger frequency fonts, spectrum and waterfall) follow after driver integration.

For a color panel avoid a mandatory full framebuffer: at 128x160 RGB565 it
would cost 40,960 bytes. A single scanline costs 256 bytes; eight rows cost
2,048 bytes. These are example dimensions, not measured UV-21 specifications.
Use tiles/line buffers, dirty regions and bounded display flush scheduling to
protect RF/audio deadlines. Start with opaque rectangle and text primitives;
optional accelerators (blit, palette waterfall, scrolling) can be added once
a target proves them.

Designer themes need a versioned responsive schema: anchors, priority,
minimum size, optional regions and semantic roles. Keep existing fixed K6
theme packages unchanged and reject incompatible packages unless an explicit
compatibility adapter exists. Do not silently reinterpret existing binary art.

## Next integration sequence

1. Build a real K6 adapter around its existing embedded-graphics draw target;
   keep old VFO rendering and module ABI in place until pixel/behavior parity.
   Rust/C boundary and link-size budget are explicit gates.
2. Implement normalized keypad events (press/release/repeat/hold) on a board
   service; move direct GPIO users to adapters. Keep established K6 shortcuts.
3. Add RF/audio/storage/serial service contracts with capability discovery;
   do not put RF register maps into the generic interface.
4. Add target profiles to the emulator, workbench, screenshot protocol,
   Designer and Catalog. Preserve legacy K6 screenshot wire format; negotiate
   dimensions, pixel format, stride and encoding for new targets. Simulated
   color profiles are not hardware evidence.
5. Identify the actual UV-21 MCU, display controller, orientation, RF chip,
   programming protocol and recovery path. No production target profile
   until evidence is available.
6. Validate hardware with RX-only bring-up before enabling any TX path.
   Compare flash/RAM/stack, timing, input semantics and RF/audio regressions.

The initial tests cover 128x64 mono, synthetic 128x160 portrait RGB565,
240x135 landscape RGB565, 96x64 gray4, minimum and invalid geometries,
clipping, legacy line geometry, role mapping, selected VFO rendering and
backend error propagation. None establishes hardware behavior.

## Integration checkpoint — 2026-12-08

The K6 display descriptor now lives in `radios/k6/display_profile.{h,c}`;
its geometry is taken from the existing C module ABI constants. The generated
Rust K6 legacy module renderers consume compile-time geometry via
`apply-display-profile.py` in the firmware builder. The overlay refuses an
unexpected legacy geometry or missing anchor and is idempotent. The native
SC5260 page path, font, glyphs, waterfall and module ABI remain in place. The
portable status renderer itself is not linked into the production K6 image.

`c/common/flux_input.h` implements the portable single-key press/release/repeat
policy; `c/k6/mod/k6_keypad.h` isolates existing K6 matrix scanning used by
`k6ui.h`. Existing modules still consume only press and repeat events, with
10 ms sample cadence, 400 ms initial repeat and 150 ms repeat interval. A direct
key replacement reports a new press, not a separate release. The native Rust
keypad and custom module scanners (SURF, GW, etc.) remain to be migrated.
Long-press/accelerated-repeat semantics and a safe host-level input service are
follow-up work. No new target should use the legacy K6 GPIO adapter.

Matched default cable-only builds (baseline c00e430a vs this checkpoint):
105,840-byte firmware binary in both; ELF text 105,828 B, data 12 B, BSS 17,204 B
in both. This is not a full-feature pack or stack/timing qualification. The
24 release modules compared against the unchanged develop tree all retain their
exact sizes; 21 are byte-identical, alarm, ft8rx and rtls differ in bytes only.
The combined 33-test display, input, overlay, capability and release-module
suite passed. Hardware and interactive emulator parity remain unverified.

Next: connect portable views to a real display adapter without replacing the
legacy module path; define a target identity/capability manifest and simulated
color display backend; then migrate input consumers and RF/audio services.

## Display lab checkpoint — 2026-12-08

The version-1 profile manifest is `radios/profiles/devices.json`. It separates
profile identity, evidence, execution mode, display geometry and service state.
The established K6 profile describes its known display; RF/audio/storage are
intentionally not asserted by this display manifest. Synthetic profiles are
strictly display-only and cannot claim RF, audio, storage or firmware execution.
This is not yet a hardware discovery, module admission or flashing manifest.

The browser workbench now links to `/display-lab`. It offers five profiles,
VFO selection, frequency editing and explicit idle/RX/TX-preview/warning status.
The preview compiles the checked-in portable C renderer into a temporary host
shared object (requires a C compiler), caches it in-process, and invokes its
layout, semantic palette and draw callbacks using ctypes. The SVG backend clips
text to the native pixel geometry and approximates fonts. It is not a physical
LCD driver or a bit-exact pixel emulator. The K6 Unicorn board and virtual SPI
remain independent; preview routes do not access either. No UV-21 profile is
claimed until hardware evidence exists.

Run on the development host from the worktree (Linux, Python, Flask, Unicorn,
and cc):

    .venv/bin/python -m sim.k6ide --host 127.0.0.1 --port 5056

Open http://127.0.0.1:5056/display-lab on that host. Use the existing trusted-LAN
binding option only on a trusted network; the workbench is unauthenticated.
The temporary loopback server was started and tested, then stopped. All six
HTTP endpoints responded, including the live K6 state (running without a fault)
and portable color preview. The focused 23-test regression suite passed.
No browser visual/physical hardware parity or production firmware size change
is claimed by this host-only checkpoint.

## Adaptive widgets checkpoint — 2026-12-08

`c/common/flux_widgets.{h,c}` adds optional scaled-font rendering, signal
meters, spectrum traces and circular-history waterfalls over the existing
rectangle/text display service. The scaled-text callback is separate from the
previous display ops structure, preserving that contract. Fonts are sized by
integer multiples of native cells, fitting the complete label where possible;
otherwise the default text renderer handles clipping. The dashboard reserves
mandatory radio status and uses optional regions for a meter and graphs; a
separate scan view gives the graphs most of the screen even on small mono
panels. The existing K6 firmware renderer and module ABI are unchanged.

Signals are caller-owned normalized 8-bit intensities, not calibrated power.
Horizontal downsampling max-pools bins to preserve narrow peaks; expansion
uses nearest-neighbor bins. Waterfall history has explicit dimensions, stride,
byte length and newest-row index; successive ring indices contain older rows.
Invalid metadata is rejected before drawing. The history is neither allocated
nor mutated by the widget. Color panels get a 16-step RGB565 intensity palette,
grayscale gets 16 levels, and monochrome uses a fixed threshold of 128.
Adjacent equal-color pixels are coalesced into horizontal runs. A future board
backend can replace individual rectangle transfers with a scanline/tile sink;
no real LCD throughput or RF timing has yet been measured. No calibrated axis,
adaptive noise-floor threshold, or RF acquisition is implemented here.

The display lab now offers basic, adaptive dashboard and dedicated scan views,
a normalized intensity slider and manual time advancement through deterministic
synthetic signal history. All five display profiles render scan mode. The K6
and grayscale dashboards show the meter but omit graphs; the two color profiles
show all three widgets; the minimum profile keeps essential status only. The
SVG backend remains an approximation and the demo does not use real RF samples.

Validation: 56 focused/legacy regression tests passed, including release module
builds. Native raster tests verify max pooling, nearest-neighbor expansion,
ring wrap/stride/length, clipping, font scale, meter endpoints and error
propagation. The native widget test also passed ASan/UBSan. The Cortex-M0
widget object is 2,146 B text with zero data/BSS, before linking; it references
AEABI division and memory-clear helpers. This is not a linked firmware budget or
proof of real-time suitability. The live loopback workbench served dashboard
and scan previews with a running K6 emulator and no reported fault, then was
stopped. Browser visual inspection and hardware tests remain outstanding.

Next: define a real raster/tile backend and budgeted redraw scheduler, move
frequency-axis metadata and normalization into a portable signal-view contract,
and add the board-level RF service and target-aware module admission. Avoid
binding display refresh to RF acquisition cadence.

## Bounded refresh checkpoint — 2026-12-08

`c/common/flux_refresh.{h,c}` introduces a cooperative full-width tile scheduler
and a packed raster backend. The caller owns all tile storage; mono uses MSB-first
row bits, gray4 high-nibble-first, RGB565 little-endian. Rows are independently
byte padded. Drivers must convert to their panel's page/wire format. There is no
mandatory framebuffer. Invalidation clips rectangles and marks intersected
horizontal bands (up to 256, a 32-byte bitmap), coalescing repeated updates.
The round-robin cursor prevents one frequently invalidated band monopolizing
refresh. The scheduler clears a band before drawing so an invalidation during
the callback survives, and restores failed bands for retry.

Each synchronous render+transfer callback needs a conservative worst-case time
estimate. The scheduler only starts work if the estimate fits the remaining
budget and reports overruns after return; it cannot preempt a blocking driver.
It also supports a maximum tile count. The monotonic clock is a wrapping 32-bit
microsecond counter, and callers serialize all operations (not ISR-safe).
A tile should use a stable snapshot for its duration; frame-wide atomicity is
not promised. No RF acquisition or firmware task scheduler is modified here.

Native tests exercise budget rejection, wraparound, retry, reinvalidation,
round-robin ordering, last partial band, clipping, packed byte order, padding,
invalid colors and buffer bounds. Rendering real spectrum, waterfall and meter
widgets through scheduled three-row tiles gives byte-identical output to a full
raster in all three formats. This test replays widgets for each tile; an optimized
region-aware scene renderer and font raster backend remain future work.
ASan/UBSan pass. The Cortex-M0 refresh object has 1,374 B text, zero data/BSS,
and references AEABI multiply/division plus display helpers; not linked firmware
size or real-time qualification. No actual LCD driver is connected.

The display lab's refresh planner invokes this same C scheduler with modeled
transfer time (packed bytes at selected SPI rate plus an illustrative 100 us
fixed overhead per tile). It reports tile RAM, full frame RAM, worst tile cost,
redraw cycles and total modeled transfer time. A 128x160 RGB565 panel at 8 MHz
with 4-row tiles uses 1,024 B and a modeled 1,124 us per tile; 8-row tiles exceed
a 2 ms budget and are refused. No physical LCD timing or RF CPU headroom is
implied; actual rendering, DMA, bus setup and scheduling must be measured.

## Compile-time RF adapter checkpoint — 2026-12-08

The first RX vocabulary lives in `c/common/flux_rf.h`, with a statically
selected K6 implementation in `radios/k6/rf_rx.h`. SURF now calls the adapter
for tuning, settling and RSSI conversion. The adapter inlines into the
existing K6 ABI calls; no second dispatch table or extra RAM is needed.
The matched Cortex-M0 module payloads (same toolchain and checkout) are
byte-identical: SURF 9,104 B, SURFAUTO and SURFKEYS 9,256 B each.
The existing K6 binary module ABI and production host build inputs are
unchanged. This is not a new measurement of linked full-feature firmware.

This is an incremental synchronous RX interface, not a complete RF HAL.
It retains K6 relative filter widths and dBm estimates, and assumes valid
frequencies and the existing tuning service. Mode, gain, audio muting,
keypad GPIO, calibration, capability discovery and tuning error handling
remain target-specific. Do not treat it as a TX API or a UV-21 driver.

Future hardware builds should choose exactly one board/MCU/RF/display
implementation at compile time, with simulator backends separate. Feature
packs remain orthogonal to board selection. Compare matched default and
maximal feature-pack linked binaries (flash, static RAM and free headroom)
before merging production integrations; cross-compiled object sizes alone
are insufficient. Reject unsupported board targets rather than emit an
apparently flashable binary. The virtual display profiles are not firmware
build targets.

### SURF receiver controls migration

The K6 adapter now owns FM/AM/DSB register selection, receiver snapshot
and restore, gain register mapping, monitor squelch and speaker routing.
SURF still owns the scan policy and uses the original K6 gain indices,
keypad, display, and module API. The snapshot preserves the legacy scratch
layout and restore order; no new runtime dispatch table or TX service.
Matched module sizes: SURF 9,104 -> 9,060 B; SURFAUTO and SURFKEYS
9,256 -> 9,288 B each. All three still fit the module arena.
The focused adapter/SURF/release suite had 66 passes and four failures.
The four failing cases (A/B response timing, pulsed signal caret, and
paused caret height in hold and monitor) also fail on the original
byte-verified 9,104-byte SURF baseline. These existing issues remain open.
The host adapter tests verify mode, register restore, gain and monitor
behavior; physical radio and full-feature linked firmware are not tested.

## Explicit hardware target and memory gates

`radios/profiles/targets.json` separates board/CPU/RF identity, build support,
legacy module ABI, flash application limit and known RX adapter services
from the display-only preview profiles. The UV-21 remains unidentified.
UV-380 remains an experimental separate Makefile/QEMU research project;
neither target nor the display lab can emit a firmware pack through the
new selector. The K6 pack builder and lockfile target ID remain unchanged.

    python tools/flux.py targets
    python tools/flux.py target k6-fd6818b
    python tools/flux.py plan --target k6-fd6818b base scan
    python tools/flux.py build --target k6-fd6818b base scan designer data

The selector requires an explicit board and routes only the supported K6
target to its existing feature-pack builder. No hardware access occurs.
The starter CI build matrix now uses that selector; tooling CI tests its
routing and memory-gate logic. A second target needs an actual compiler,
linker and board backend, not just a new JSON record.

`FLUX_RF_RX_CAPS` is a compile-time adapter mask. SURF declares its required
services and compilation fails if its backend lacks them. The mask describes
implemented adapter operations, not a connected radio's live service state,
calibration, TX authorization or cross-target binary module compatibility.
The check preserves the exact three compiled module binaries from the
previous checkpoint. Runtime capability negotiation remains separate work.

To compare matched builds, retain each ELF section report (size.txt) before
another build overwrites it, then run:

    python tools/flux.py size-check --target k6-fd6818b \
      --baseline before/size.txt --candidate after/size.txt

Default limits: zero added linked flash, zero added static RAM and at
least 512 bytes free in the K6's 122,880-byte application region. Explicit
growth overrides are available for intentional changes. It rejects missing
core sections and malformed reports. Static RAM sums data/BSS/uninit/RAM0;
it does not measure stack, heap, DMA timing or per-bank headroom. The
caller must supply matched target, toolchain, features and linker reports.
The check is a callable gate, not yet an automatic matched-build CI job.

Historical matched default reports from the earlier K6 geometry checkpoint
pass: 105,840 B flash, 17,216 B combined static RAM (including 12 B data),
17,040 B free. No new full-feature host firmware rebuild was run here.

## Virtual receive backend and shared sweep

`radios/virtual/rf_rx.h` implements the same compile-time tuning, relative
bandwidth, wait and RSSI vocabulary as the K6 adapter, with caller-owned
state and a synthetic clock. It intentionally advertises only these three
receive capabilities. It models continuous and periodic signals, ideal
rectangular filters, a fixed noise floor and linear settling in dB. The
strongest in-band signal wins; this is not power summation, IQ, calibrated
RF, or a model of the UV-21. It has no audio, gain control, TX or physical
device access.

`c/common/flux_scan.h` implements a bounded one-bin-per-call linear sweep,
compiled against either adapter. It checks arithmetic bounds, but the
caller still validates the board's frequency range and chooses dwell time.
SURF retains its existing nonlinear lens, peak memory, keyboard polling
and audio parking; it has not been switched to this new linear sweep.

The display lab now draws normalized rows acquired by the C virtual
receiver (96 bins, 5 kHz steps, 3 ms dwell, 48 history rows, 500 ms
simulated frame spacing). The synthetic scene is fixed around 100 MHz
and is not tied to the editable VFO frequency labels. Time advance retains
a continuous deterministic prehistory; no connection to the real K6
emulator or physical radios. It remains a host-only preview, not a new
firmware target. The K6 firmware and module build inputs are unchanged.

### Configurable virtual receiver

The display lab independently selects a synthetic signal scene (mixed,
adjacent carriers, or intermittent carrier), modeled settling time
(0–20 ms), per-bin dwell (0.1–20 ms), filter half-width (0.5–25 kHz)
and waterfall history (1–48 rows). These values are validated at both
the HTTP and C boundaries (history is managed by the Python host).
The API reports modeled 96-bin acquisition time, frame spacing
(at least 500 ms and never shorter than one sweep), history payload RAM
(96 bytes per row), and whether the dwell is shorter than settling.
The dashboard meter now uses the strongest measured simulated bin,
not the input intensity slider directly. The default sweep is 288 ms;
8 history rows require 768 bytes versus 4,608 for 48 rows.
History is regenerated deterministically from the selected settings;
changing configuration does not preserve earlier settings' observations.
The synthetic scene remains independent of the VFO labels.
This does not yet simulate audio/demodulation, total device memory,
actual LCD/RF contention, or a specific physical transceiver.

### Adaptive resource and feature policy

The host lab now calls a portable, allocation-free C resource planner
(`c/common/flux_resources.c`). Independently of the display and RF
settings, choose total modeled RAM, a system reserve, preferred tile
height, and spectrum/history availability. This is a buffer budget,
not an estimate of all linked firmware, stack, driver or codec RAM.
The planner prioritizes one display line, a current spectrum trace,
additional tile rows up to the requested height, and as many history
rows as fit. No trace means status-only rendering; no history means
spectrum-only rendering; insufficient memory for one display line
means the host preview reports a display failure. Selecting no RF
service suppresses live-looking receive information. The display
transfer timing planner remains independent.

For the 128x160 RGB565 virtual panel, 1,024 bytes total with 512
reserved permits a 256-byte tile, 96-byte spectrum and one 96-byte
history row, leaving 64 bytes. With 65,536 total and 8,192 reserved,
eight tile rows and all 48 history rows fit, leaving 50,592 bytes.
These configurations are illustrative, not claims about any physical
radio. Host allocations are not capped by the simulated device budget;
the renderer uses the selected effective widgets and history depth.
The portable policy is not linked into the K6 firmware yet.

### Cooperative deadline dispatcher and timing lab

`c/common/flux_scheduler.{h,c}` is a caller-owned, allocation-free dispatcher
for up to eight tasks. Periodic jobs have implicit deadlines at their next
release and are selected earliest-deadline first; best-effort work is
round-robin and admitted only when its declared bound fits before the next
periodic release. It runs at most one synchronous callback per dispatch,
counts expired releases without catch-up bursts, and exposes deadline misses,
callback overruns and maximum periodic response time. Time arithmetic supports
32-bit microsecond wrap within the documented half-counter interval. The
caller must serialize operations, bound callbacks and provide a suitable clock.
The scheduler is not preemptive, is not an admission proof for periodic loads,
and does not guarantee background progress when a work unit is too long.

The display lab's timing model runs the actual C dispatcher and dirty-band
LCD refresh scheduler against assumed costs: audio every 2 ms (12,000 CPU
cycles), input every 10 ms (1,200 cycles), tune/sample each 2,400 cycles,
and tile transfer at configured SPI rate plus 100 us and eight CPU cycles
per byte. It compares blocking per-bin dwell with a modeled split tune,
wait and sample, and assumes independent RF and LCD resources. This is a
one-second host-only simulation, not actual audio, RF acquisition, LCD traffic,
measured CPU overhead or bus contention. The resource planner is independent.

At 48 MHz, 8 MHz SPI, 3 ms dwell, 128x160 RGB565 and 4-row tiles, both
strategies service 500 audio and 100 input jobs without deadline loss;
blocking RF is starved (0 bins), split RF obtains 265 bins, and both send
400 tiles. With 8-row tiles the LCD cannot fit before an audio release and
stays dirty. At 16 MHz even four-row tiles are too long under these assumptions;
two-row tiles restore progress. This demonstrates a scheduling tradeoff,
not a measured K6/UV-21 speed claim. The split RF path is modeled here;
production RF service still needs an actual asynchronous tune/sample state
machine and ownership arbitration. No production firmware build inputs changed.

Cortex-M0 scheduler object: 676 bytes text, zero data/BSS, before linking.

### Nonblocking RF scan and cooperative resource ownership

`c/common/flux_lease.h` provides allocation-free, all-or-nothing leases for
receiver, audio, display and shared bus. A monotonically allocated ticket
identifies each ownership group; stale tickets and partial releases fail.
ID exhaustion fails closed. The arbiter is serialized and cooperative, not
an IRQ lock, security boundary, preemption mechanism or hardware enforcer.
Every hardware client must participate before resource protection is effective.
There is no priority inheritance or automatic TX/foreground takeover.

`c/common/flux_scan_async.h` holds RF ownership across a sweep, tunes once,
returns control to the scheduler while settling, then samples on a later poll.
It never invokes the blocking wait adapter. Optional bus leases cover only
individual tune/sample/restore calls, leaving the bus free during settling.
The caller must arrange a board-specific snapshot under ownership and supply a
restoration callback. Completion/cancellation restores the receiver before
releasing ownership; failed restoration retains the receiver lease for retry.
Poll intervals must obey wrapping 32-bit clock rules. The caller validates
board frequency ranges, and the existing synchronous tune and read adapter
must itself be bounded; it cannot yet report hardware I/O errors. No TX path
or production foreground preemption is introduced.

The virtual display preview uses the new state machine and advances a virtual
clock externally. The timing lab split strategy now runs the actual virtual
receiver and scan state machine, with LCD and RF using the same cooperative
bus lease. It reproduces the previous modeled 265 bins, 400 LCD tiles, 500
audio jobs, 100 input jobs and no missed deadlines in the default scenario.
The blocking comparison still uses an assumed blocking cost. No physical bus,
real audio, interrupt contention or hardware timing is measured.

Validation: 67 focused regression tests passed; ASan/UBSan passed the native
lease/scan test. A before/after comparison of 1,458 virtual sweep rows across
scenes, signal levels, settling/dwell/filter parameters and clock wraps was
byte-identical. The Cortex-M0 wrapper around K6-adapter begin/poll/cancel is
754 B text and zero static writable data/BSS, before linking; caller-owned
state costs RAM when instantiated. Existing surf (9060 B), surfauto (9288 B),
and surfkeys (9288 B) rebuilt with identical SHA-256 to the prior checkpoint.
The new path is not linked into production firmware. Next: integrate a
host-level owner and explicit foreground handoff/restore with a real board
adapter; add fault-reporting and measured callback bounds before deployment.

### Foreground/background receiver lifecycle

`c/common/flux_radio_session.h` coordinates one continuous background scanner
and one foreground RF client, optionally requiring audio. The session uses
existing resource leases and nonblocking scan primitives. It snapshots the
current receiver under RF and optional bus ownership before each sweep.
Snapshot callbacks are read-only: on failure the unmodified receiver is
released. A foreground request cancels any scan, waits for restoration and
then requests RF/audio together. A failed restore retains the scan lease;
no foreground grant occurs until recovery. A pending request can be withdrawn
without undoing cancellation. After the foreground owner explicitly releases
its resources (only after quiescence), an enabled scanner starts a new sweep
with a fresh snapshot. A monotonically increasing epoch identifies sweeps;
consumers must discard old partial rows, and no epoch is reused on exhaustion.
Disabling background scanning completes restoration before reaching idle.

The Display Lab's foreground handoff scenario exercises this C implementation
with a virtual receiver. It starts at 146.520 MHz, scans, takes foreground
ownership, changes to 443.500 MHz, resumes scanning and restores 443.500 MHz.
An optional single restoration failure shows ownership retained until retry.
No PTT, actual TX authorization, physical receiver access, or general-purpose
module loader/lifecycle is implemented. Other clients must cooperate; the
foreground request has priority over this scanner, not arbitrary unrelated
resource holders. A board-specific host integration must enforce all access,
provide bounded fault-aware callbacks, and ensure transmitter quiescence.

Native tests cover snapshot failure, bus/audio contention, failed restoration,
request withdrawal, restart epochs, completed sweeps, disable/stop, and changed
foreground tuning. The Cortex-M0 wrapper for configure/enable/request/withdraw/
release/poll (including inlined scan/lease code) is 1,704 bytes text, zero
static writable RAM, before linking. Caller-owned state uses RAM when allocated.
The existing K6 firmware does not link this implementation.

The combined 70-test regression suite and native ASan/UBSan checks passed;
SURF, SURFAUTO and SURFKEYS SHA-256 hashes are unchanged.

### Pinned UV-21 reference build (no digital voice by default)

The physical V0.06 UV-21 Pro V4 remains unidentified; its CPS and KDH replies
match the upstream V0.07 board, not a proof of identical hardware. No
physical flash target is enabled. The new `uv21-at32f421-reference` target
builds a pinned Blowfang snapshot (e8de83fa0574040a6309ad1a6a295b3977690027)
without merging divergent upstream common files into the K6 tree.

Use a separate clean upstream checkout at that revision:

    python tools/flux.py plan --target uv21-at32f421-reference base
    python tools/flux.py build --target uv21-at32f421-reference --source /path/to/reference base
    python tools/flux.py emulate --target uv21-at32f421-reference --source /path/to/reference

The reference emulator defaults to loopback port 5057. It uses the upstream
board model and synthetic signals. The portable Display Lab has a matching
128x160 RGB565 reference profile, not a physical LCD test.

The default build extracts the relevant upstream files to a temporary tree
and applies the checked-in lean overlay; it never changes the pinned source
or links Sotto. The signed serial module loader and its 12 KiB shared arena,
SURF and board drivers remain. The Sotto console command explicitly refuses
the request; no DV receive or DV-mediated over-air module delivery. Optional
`--sotto` on build/emulate selects the unchanged upstream full base and
requires the pinned Sotto submodule. The lean output goes to the separate
ignored build/flux-lean directory in the reference checkout. Neither path
offers flashing. The underlying upstream tools are not a recovery guarantee.

Measured using the same toolchain: full 43,372 B flash / 13,260 B static
RAM, lean 24,456 B flash / 12,864 B static RAM; 36,984 B flash and 3,520 B
RAM remaining in the lean linker budget (not measured runtime stack margin).
The lean emulator boots SURF, refuses Sotto, and runs a signed cable hello
module with the emulated chip ID 4829 and receive-state register check.
The optional regression test requires FLUX_UV21_REFERENCE pointing to the
pinned checkout. Physical compatibility and original V0.06 startup-page
reconstruction remain outstanding.

### Native UV-21 reference display and receiver adapters

The lean overlay now compiles Flux's own display renderer against the upstream
ST7735 panel driver, with immediate RGB565 rectangle fills and clipped native
6x10 text. There is no full-screen framebuffer. SURF's tuning callback uses the
portable RX adapter; its existing custom rendering, gain and demodulation logic
are unchanged. The adapter implements tuning, relative bandwidth and RSSI only.
Holding 0 requests the foreground Flux launcher after SURF yields. Menu offers
RX STATUS (the common one-bin scan samples the selected centre after 3 ms,
then the shared renderer presents live RSSI), WATERFALL (a compact 48-bin,
16-row ring using actual BK4829 RSSI samples, guarded receive bands, the
shared spectrum/waterfall widgets, and a retune to the original centre on exit),
RADIO INFO, and RETURN TO SURF.
EXIT from a child screen returns to the launcher; EXIT again returns to SURF.
A 60-second failsafe leaves the launcher. Power-switch checks continue. A pending cable module takes
precedence. This is a bounded native launcher, not a complete VFO/memory editor or a
concurrent scheduler; SURF reinitializes its scan state when it returns.

The first native status adapter linked at 26,156 B, and the launcher at
26,908 B. With the shared receive waterfall the image is 29,724 B
(31,716 B application flash remaining), with 13,684 B occupied static RAM
including alignment (2,700 B remaining before stack/runtime). The emulator boots, opens the launcher via long 0, measures a synthetic -70
dBm carrier at 439.500 MHz from RX STATUS, opens RADIO INFO, and returns to the
same SURF centre. Signed
cable modules still run and the RX-only register-state guard passes. 75 focused
regressions passed; all three existing K6 SURF binaries are byte-identical.
No physical radio was flashed; panel timing, hardware RF and recovery remain
unverified.

### UV-21 V0.06 physical target, native catalog and real-image emulator

The hardware bring-up on the actual UV-21 Pro V4 V0.06 succeeded: the bootloader
accepted eight pages of receive-only diagnostic firmware, the LCD displayed
the color test pattern, and the serial banner identified MCU IDCODE 50020100,
RF register ID 4829, a 64 KiB internal flash and a 2 MiB NOR (JEDEC C46015).
The external crystal did not start in that diagnostic. The two-pass firmware,
system-area, option-byte and NOR backups agreed with zero bad frames and are
private. The first 1 KiB of the factory application was overwritten by the
dumper and has not been reconstructed; these observations do not guarantee
stock restoration.

Use the physical, still-experimental target instead of mislabelling it
unidentified:

    python tools/flux.py plan --target uv21 base
    python tools/flux.py build --target uv21 --source /storage5/dev/blowfang-uv21-reference-20261208 base
    python tools/flux.py catalog --target uv21 list
    python tools/flux.py catalog --target uv21 stage --source /storage5/dev/blowfang-uv21-reference-20261208 --output /tmp/uv21-catalog
    python tools/flux.py emulate --target uv21 --source /storage5/dev/blowfang-uv21-reference-20261208 --host 127.0.0.1 --port 5057

The new target delegates compilation to a pinned separate upstream checkout
while linking the Flux LCD and receive-service adapters. The build does **not**
flash the radio. The display preview is synthetic, whereas the emulator executes
the linked Cortex-M4 image against upstream's simulated UV-21 hardware.

The UV-21 catalog uses U2M ABI 2, **not** the K6 module ABI. It currently
includes three small modules: hello, apiprobe and a one-second RSSI monitor.
The `stage` command writes raw position-independent code and a receipt with
checksums, source revision, ABI and compatibility information. It does not
sign or install anything; these files cannot be uploaded to a radio as-is.
Neither this CLI nor the emulator accesses a serial port. In the emulator
only, the menu runs the same source modules signed with a public **test**
key, via the real firmware's serial U2M loader, with asynchronous result
and rejection reporting. It exposes read-only `/api/flux/build`,
`/api/flux/catalog`, `/api/flux/job`, and a controlled
`/api/flux/run-module` for allowlisted entries only. No K6 modules are
admitted. The HTTP workbench has no authentication: keep its default
loopback bind unless intentionally exposing it on a trusted LAN.

The working, read-only bring-up image remains on the physical UV-21.
The full Flux build is **not yet proven on V0.06 hardware**. Future work:
on-device app launcher/menu and physical validation, board-specific
receiver calibration, audio paths, module packaging and installation.

### UV-21 self-contained candidate bundle

To produce a portable, target-bound candidate (no radio writes):

    python tools/flux.py build --target uv21 --source /storage5/dev/blowfang-uv21-reference-20261208 --output /tmp/uv21-candidate base

The new directory contains `firmware.bin`, matching `firmware.elf`, and
`receipt.json` with the pinned source revision, target, raw SHA-256,
application-flash/RAM budget, U2M ABI, and explicit warnings that factory
startup-page restoration and live-module signing are incomplete. Existing
bundle directories are never overwritten. This is suitable for offline
review, emulator inspection and manual, explicitly authorized bench flashing;
it is not a safe unattended installer or a firmware release package.


### UV-21 Flux first-screen / backlight pass

After the first physical full-port boot showed upstream SURF rather than the
Flux identity, the UV-21 overlay now launches the native **Flux RX dashboard
at boot**. Its dark RGB565 presentation uses the shared Flux palette, a
large 439.500 MHz frequency line, receive-only status and RSSI/meter, and
menu entries for RX STATUS, WATERFALL, DEVICE INFO, ENTER SURF and BACKLIGHT.
SURF remains the established full receiver: select ENTER SURF or press
EXIT from Flux to reach it. Holding 0 in SURF returns to Flux. Serial module
uploads are serviced from either screen and still use the existing guarded
SURF U2M loader; there is no transmit or SPI flash write.

The upstream factory settings byte supports only 0 (always on) or 1-4
(5/10/15/20 seconds); with the radio's factory setting 1 the display
backlight turned off after about 5 seconds. Flux leaves the factory setting
untouched and defaults to **60 seconds** in RAM (12 x 5-second ticks). On
the Flux dashboard use UP/DOWN to highlight BACKLIGHT, then MENU to cycle
60 seconds -> ALWAYS -> 30 seconds -> 120 seconds -> 60 seconds. The chosen
timeout applies to both the Flux front page and SURF, with keypad events
waking the screen and resetting inactivity for the current boot. It intentionally does not
persist across power cycles; an eventual settings store must use a separate,
safely designed settings migration rather than overwriting factory SPI flash.

The original 29,724-byte first-flashed firmware remains available for
recovery. This updated image is a new, separately tested candidate and
must not be described as running on the physical UV-21 until flashed.

### Portable Flux RGB565 theme system

The shared C display/widget renderer has an opt-in FLUX_ENABLE_RGB565_THEMES
backend with no additional dependency in the existing K6/monochrome builds.
c/common/flux_theme.c and flux_theme.h define four named RGB565 palettes:

* **Flux Dark** retains the exact earlier Flux semantic colors and waterfall.
* **Amber** uses warm amber and orange on dark brown.
* **Arctic** uses pale cyan/ice on midnight blue.
* **High Contrast** uses black/white selections and explicit bright RX/TX
  and warning colors.

Themes cover *all* semantic roles (background, primary/muted text, accent,
selection, RX, TX and warning) plus a 16-step waterfall gradient. All existing
mono/gray layouts, values and binaries are unaffected when the feature macro
is omitted. The UV-21 build opts in without changing the K6 target.

The UV-21 Flux home menu now contains THEME immediately above BACKLIGHT.
Highlight with the arrows and press MENU to cycle through four palettes.
The current color selection affects the home dashboard, RX status, spectrum,
waterfall and all native Flux widgets immediately. The LCD redraw uses the
theme's own selection foreground rather than hard-coded white, preserving
legibility in High Contrast. The current theme is RAM-only and resets to
Flux Dark on reboot, exactly as the current backlight selection resets to
60 seconds. Neither changes factory calibration, nor NOR/SPI settings.

The browser Display Lab's color-theme selector previews the shared RGB565
renderer and synthetic waterfall for any RGB565 geometry. All choices are
ignored visually on K6 mono/gray profiles, and simultaneous preview requests
serialize theme setting plus drawing to avoid cross-request color mixing.
The emulator executes the actual linked Flux firmware and can validate theme
menu key events and LCD pixels; unlike Display Lab, this models the native
ST7735 controller and the radio's keypad.

This is a preset-based foundation for a future user-designer/editor/pack
workflow. No custom theme file is accepted or stored on the physical UV-21 yet,
and there is no unsafe SPI settings write.

## Original FD6818 K6 joins the shared multidevice target registry

Integration checkpoint (December 8–9, 2026). The orange LCD K6 V0.22,
chip `FD6818`/REG00 `0x4819`, now uses **the existing K6 Flux userland**
with an original-chip RF adapter rather than a replica shell. Physical
proof includes full-Flux VFO/menu operation, analog receive audio, shared
SURF and Explore modules running, and a KUL2 library that preserves
both modules and a Designer theme across reboot. The complete physical
NOR readback proves the stock-calibration and non-library sectors were
not modified during conversion/installation.

The shared pack resolver and hardware matrix are in
`config/k6-feature-packs.json`, `config/k6-service-gates.json`, and
`config/k6-hardware-pack-support.json`. The target-aware wrapper and
actual-chip firmware builder are under `tools/flux.py` and
`tools/flux_k6_fd6818_full.py`. The `k6-fd6818` board profile exists
alongside `k6-fd6818b` and the physically observed UV-21 V0.06, with a
common portable display preview. Unlike UV-21, the original K6 retains
the K6 Cortex-M0 module ABI, but the chip ID and board need specific
validation; binary parity is not assumed from nominal ABI alone.

**Not parity yet:** original-chip Data has only a physical RX-service
capability and module install—not verified packet reception. It is
**deferred** along with optional Sotto and OTA at the owner's direction.
SURF-IQ and nonrebooting live-serial/screenshot operation on the
original chip remain unverified; the radio has working regular SURF.
This integration is an isolated worktree, not a claim that the other
active UV-21 firmware or physical radios were changed. See
`docs/k6-fd6818-feature-pack-qualification.md` and
`docs/flux-portability-goal.md` for evidence and criteria.
