# UV-21 Pro V4: full Flux target roadmap

Status: experimental Flux target, not yet K6 feature parity.
Real board: factory V0.06 / hardware V01, IDCODE 50020100,
RF register 0 = 0x4829, RGB565 128x160, internal 64 KiB flash,
external 2 MiB NOR. The 2026-12-08 31,308-byte Flux theme image
flashed 31/31 pages, booted into Flux, and retained calibration.

## Goal

Follow the [Flux portability goal](flux-portability-goal.md):
**run the existing Flux userland as closely as hardware permits**, with
native board-specific drivers and capability-gated components.
The UV-21 is a backend of Flux, not a separate Flux-like firmware.
Reuse and extract existing K6 Flux application behavior; a temporary
UV-21 shell and upstream SURF are bring-up steps, not parity.
**Shared source and APIs do not mean identical module binaries.**
Keep working upstream UV-21 hardware drivers for now; avoid reinventing
them, and converge the application layer on shared Flux source.

## Actual split today

- Shared Flux: display widgets, themes, input event mapping, RF sample
  and scan contracts, emulator/display preview, build and catalog tooling.
- Pinned upstream UV-21 implementation: board initialization, RF registers,
  speaker/audio, serial/U2M loader, keypad debouncing, power sensing,
  manufacturer NOR reads, underlying SURF, initial calibration.
- Flux boot home frequency/VFO label is NOT an editable native VFO yet.
  SURF handles most normal receiver controls.
- Theme applies only to native Flux pages, not original SURF; selection
  and backlight override are RAM-only.
- Three catalog modules are diagnostics and not yet physical-verified
  as Flux-installed modules.
- UV-21 is RX-only; TX is not implemented or qualified.

## Milestones and acceptance gates

### P0. Real Flux VFO and app shell — NEXT

Replace the home-only menu with a portable app state machine, VFO A/B,
real editable RX frequencies, band/step/mode display and status, with
complete keyboard semantics. Integrate receiver ownership with SURF
so tuning never forks into contradictory copies. Keep power switch,
backlight and serial module servicing active in every screen.

Acceptance: physical radio and firmware emulator both edit/tune a
frequency, return through SURF unchanged, reject out-of-range edits,
handle long keys, and never activate the PA.

### P1. UV-21 hardware service adapter

Extend common radio services: RX tune/bandwidth/RSSI already exist;
add squelch, demodulator, speaker/AF volume, battery/threshold sensing,
serial, key and clock services. Reuse upstream driver code behind the
shared interfaces rather than porting its register logic again.
Apply common RF ownership/lease and asynchronous scan contracts.

Acceptance: physical RX audio, squelch and volume behave correctly;
battery and frequency diagnostics are trustworthy; all screens
respect shutdown and module handoff. Test against known signals.

### P2. Real module lifecycle and capability catalog

Use common source/API with target-specific K6 Cortex-M0 and UV-21
Cortex-M4 U2M ABI 2 compilation. Add capability-gated manifests,
module launch/discovery, permissions, dependencies, versions,
checksums, signing, size limits, load/run/error/return states.

Acceptance: one nontrivial shared-source RX module builds for both,
appears in each target's catalog and launches/returns on each radio.
Start with physical read-only hello and API-probe tests before
higher-impact modules. No promise of cross-ABI binary compatibility.

### P3. Flux library, memories and persistent settings

Map external NOR partitions first. Keep manufacturer calibration and
factory settings untouched, with a verified backup and rollback path.
Build a versioned, CRC-checked, wear-aware object store for memories,
VFO state, theme/backlight, and installed module metadata. Do not
enable NOR writes until the safety boundary is proven and approved.

Acceptance: corruption, power interruption and wear tests; power-cycle
persistence; factory-area hashes unchanged.

### P4. Feature packs

Integrate Base (VFO, memories, settings, launcher); Scan (SURF/Explore
and spectrum/waterfall); Designer (themes and configurable assets);
then Data (digital receive, serial, IQ only if resource and hardware
limits permit). Optional Sotto/voice and TX are NOT prerequisites
for usable full RX Flux and are capability-gated.

Acceptance: documented manifest matches what menus, emulator, and
physical target actually support; no unsupported feature is implied.

### P5. Separate TX qualification

Remain RX-only until full receiving/service stability. On explicitly
authorized dummy load, validate TX band/power/PTT/watchdog/audio,
no stuck transmitter, calibration and rollback. Transmit features
remain fail-closed without qualification for the specific board.

### P6. Unified tooling and release path

Make a reproducible build, true target-aware signed catalog, emulator,
physical smoke tests, preflight/identity check, verified bootloader
flash, recovery documentation and release process. When the interfaces
settle, replace fragile upstream string-patch overlays with a maintained
UV-21 HAL integration. Keep the original custom bring-up image.

## Resource gates

- Current image: 31,308 bytes / 61,440-byte app region.
- Static SRAM: 13,688 / 16,384 bytes; **only 2,696 bytes before stack**
  and interrupt/runtime headroom. RAM/stack, not flash, is the urgent gate.
- External NOR: 2 MiB; contains manufacturer calibration/settings;
  factory area remains protected and read-only.
- Original stock first app page was replaced by diagnostic dumper:
  preserve verified backups, never assert byte-identical stock recovery.
- V0.06/V01 was tested; do not generalize to all UV-21 revisions.

## Recommended next coding slice

1. Build the shared editable RX VFO state machine, with dedicated
   UV-21 binding and no new duplicated RF control.
2. Integrate native squelch/speaker/volume and battery capability
   discovery; preserve upstream drivers as implementations.
3. Emulator tests for real edit/tune, power-off, SURF roundtrip,
   U2M coexistence, and theme/backlight behavior.
4. K6 regression tests plus UV-21 physical RX-only smoke test;
   commit changes by feature and flash only after verification.

### P0 first slice: new candidate, physical test pending

Shared code in c/common/flux_vfo.c and flux_vfo.h defines two receive-only
VFOs, bounded step changes and six-digit keypad frequency edits, with
MENU confirmation, EXIT cancellation, '#' backspace and invalid-band
rejection. No UV-21 driver duplication and no heap allocation.

The UV-21 home screen now uses that shared state and the existing
receive-only RF adapter:

- A/B key: select VFO A (default 439.500 MHz) or B (146.520 MHz).
- VFO/MR key: toggle TUNE versus MENU navigation. UP/DOWN tunes only
  in TUNE; otherwise UP/DOWN navigate the app menu.
- * key: cycle 5 kHz, 10 kHz and 25 kHz tuning increments.
- Numeric keys: six digits MMMmmm enter a candidate frequency.
  MENU saves after all six valid digits; '#' backspaces and EXIT cancels.
- EXIT from Flux starts SURF at the selected VFO frequency. Long 0
  returns from SURF and adopts its current center into the selected VFO.
  U2M module handoff uses the current selected frequency.

The first allowed RX windows are 108–174, 220–260 and 400–520 MHz,
matching the earlier bounded scan interface. This is not a claim that
the physical receiver is calibrated across every window. Numeric
entry is 1 kHz resolution; VFO state is RAM-only.

The radio still runs the previously validated theme firmware.
Do not flash a new VFO candidate until emulator tests and real RX
bring-up gates pass. This completes frequency editing, NOT the
full P0 app shell, audio, settings and memories milestones.

### Reproducible firmware identity

Every lean UV-21 build now prints a content-derived Flux build ID in the
UART boot banner. The ID hashes the pinned upstream revision plus the
Flux overlay, panel adapter, shared VFO, display, theme and RF service
source. Earlier builds all printed the upstream hash and were impossible
to distinguish by UART banner alone. The new build ID also appears in
the candidate bundle receipt alongside the complete SHA-256.
This is identification, not an authorization or secure signature.

### P1 receiver service slice: battery and manual audio monitor

The Flux UV-21 adapter now exposes a portable receive-health snapshot:
raw 12-bit battery ADC counts, 0–4 bars derived from the radio's six
ascending factory thresholds, a validity indicator and the current manual
monitor state. It intentionally makes no volts or percentage claim because
the battery divider has not been measured. If the threshold record is blank,
nonascending or ADC invalid, battery bars are unavailable rather than
inventing a full battery. The observed factory V0.06 table from the private
backup is [125,132,138,146,160,185], all ascending. The earlier
upstream SURF helper tested its thresholds in the wrong order; the overlay
now delegates that calculation to the same shared Flux health helper.

The RX home header shows BAT X/4 or BAT -/4, and RX STATUS reports
ADC counts and bars. Serial health diagnostics do not write settings.
The menu now has RX AUDIO: OFF/MON, deliberately defaulting OFF.
Selecting MON unmutes FM receive only, reuses the shared BK4829 squelch
save/open/restore helper, and gates the physical speaker amplifier.
Disabling monitor mutes REG_47, disables the amplifier and restores
chip squelch registers to saved values. The waterfall suspends the
monitor and restores it on return; SURF and U2M release Flux audio first.
SURF may then independently enable its own speaker for a valid signal.

This is a manual squelch-open monitor, not automatic calibrated squelch,
software volume/ALC, AM voice mode or audio recording. No PA or TX register
is set. Capabilities remain emulator-tested and physical test pending.
Further work: voltage calibration, automatic FM squelch, audio levels,
sound device binding, common ownership/leases, physical bench validation.
Factory NOR remains read-only.

### P1 follow-up: experimental automatic RSSI squelch (offline iteration)

The common C radio services now contain flux_rx_squelch.c and
flux_rx_squelch.h, a receive-only no-heap squelch state machine
independent of UV-21/K6. It opens after two consecutive RSSI samples
above a threshold, closes after three samples below threshold minus
6 dB, and fails closed on out-of-range RSSI. Open/close decisions are
separate from the hardware amplifier driver; the existing BK4829
squelch save/restore and PB2 AF amp gate implement the UV-21 transition.

The UV-21 Flux audio menu cycles OFF -> MON -> AUTO -> OFF. OFF is
the cold boot/default and always mutes the amplifier. MON manually opens
FM reception for diagnostics. AUTO is experimental RSSI-only receive
gating, not CTCSS/DCS, voice-activity detection or factory squelch.
Its initial threshold is -100 dBm (an uncalibrated RSSI estimate).
In AUTO, the # key cycles -110 / -100 / -90 dBm presets, closing and
rearming the audio gate on every change. RSSI samples occur at about
300 ms on home, 400 ms on RX status, and 300 ms on device-info screens.
The gate stays closed during waterfall scanning. Retunes close/rearm
the gate before changing VFO; SURF or U2M releases Flux audio ownership.

Only simulated RSSI/noise, amplifier switching and BK register restoration
have been tested so far. Real false-open thresholds and volume behavior
require physical bench work after charging. RSSI calibration, CTCSS/DCS,
FM/AM switching, AF gain, volume pot versus chip control, and shared
receiver leases remain future work. This stays RX-only with no NOR writes.

#### Offline squelch threshold research

Run the deterministic model with:
python tools/flux_rx_squelch_lab.py --seconds 120

The simulator links the exact shared C gate into ctypes and feeds
seeded synthetic Gaussian RSSI samples every 300 ms. At sigma=3 dB,
its 120-second seeded model found:
- floor -125 dBm: 0% open without a signal at all three presets.
- floor -115 dBm: 5% false-open time at -110; 0% at -100/-90.
- floor -105 dBm: 99.8% open at -110, 5% at -100, 0% at -90.
- floor -95 dBm: 99.8% open at -110/-100, 5% at -90.
- an isolated 6-second -95 dBm signal over a -125 dBm floor was
  open for about 95% of its duration at -110/-100, but never at -90.

This is NOT hardware measurement, nor a validation of absolute RSSI
accuracy. Noise and interference may be non-Gaussian and correlated,
and the RSSI values may be biased; calibration must use actual radio
levels. Adjustable presets prevent locking all boards to a threshold
that could leave the speaker open continuously. Real field behavior,
hysteresis timings, voice quieting and receiver gain still need tests.

### Physical UV-21 boot and RX partial-validation checkpoint (2026-12-08)

A signed-keyed 34,032-byte Flux image (build flux-c71902a8) was
flashed into the UV-21 Pro V4 HW V01 using the KDH serial bootloader;
34/34 pages ACKed. UART confirmed RF ID 4829, factory calibration
applied, boot done and Flux home. Factory NOR remained read-only.
A signed Cortex-M4 U2M module ran on actual hardware (ABI 2), reporting
20 successive 162.550 MHz RSSI values centered at -72.5 dBm and
restoring SURF. Additional signed modules measured off-channel
VHF/UHF RSSI and a four-mode front-end path comparison; default
mode 1 was restored after the diagnostic. A second read-only module
confirmed hardware BK PA control REG_36=0x0022 (OFF), AF output
REG_47=0x6040 (muted) and the front-end still in mode 1. This does
not qualify radiated RF output. A new emulator regression
checks the receive front-end module and safe return through SURF.

Detailed data: docs/uv21-flux-rx-hardware-20261208.md.
Physical bench checklist: docs/uv21-flux-rx-bench-checklist.md.

This is evidence for boot, RX chipset interface, module loader,
key continuity and front-end mode handling, NOT evidence for
hardware-tested audio/squelch VFO controls, long-term stability,
battery voltage, microphone, or TX functionality. The source
manifest correctly retains physical_tested=false for those.

### Shared SURF lens extraction — development checkpoint, not physical release

See [userland convergence audit](flux-userland-convergence-audit-20261208.md).
The original K6 SURF geometric frequency lens is now in
`c/common/flux_surf_lens.h`, consumed by K6 SURF and the UV-21's
**temporary diagnostic** spectrum/waterfall. UV-21 uses 63 nonlinear bins
instead of its independent 48-bin linear sweep. This is shared source,
not a reimplementation of the Flux SURF application.

The K6 SURF policy still owns peak/caret maintenance, channel raster,
zoom/input navigation, receiver settle/floor tracking, audio parking and
repeater overlays. The UV-21 does **not** yet implement those workflows.
The next Scan milestone should extract/port this existing behavior under
the shared receiver-session and bounded acquisition services, retaining
target-specific radio/panel operations. Keep the native upstream UV-21
SURF behind a separate temporary entrypoint until that parity is tested.
Do not label the diagnostic waterfall as SURF or SURF-IQ in a release.

### Shared SURF candidate/confirmed-peak policy (second convergence slice)

`c/common/flux_surf_peaks.h` now provides reusable K6 SURF peak and caret
policy. The UV-21's temporary 63-bin lens has up to eight caller-owned
confirmed peak records and checks at most four candidates per sweep by
settled RF readback. Its UI draws confirmed markers; no TX/audio paths are
activated. K6's original SURF consumes the same peak/floor/plateau and
caret-record helpers; the source is not a separate UV-21 reimplementation.

This still does **not** qualify the UV-21 as K6 SURF parity: the K6
immediately rechecks rising bins, samples wide bins at multiple frequencies,
tracks peaks across changed lens positions, supports caret jumps/refinement,
parked monitoring, gain/demod controls and repeater overlays. These remain to
be extracted under the shared nonblocking radio/session contracts.

Emulated linked-image evidence: carrier at 439.500 MHz produced one confirmed
retained peak and a visible center marker; a no-carrier scene returned
zero peaks. The amplifier and PA remained off in both cases.
No firmware flash or physical new-image test has been performed. The current
candidate uses 35,144 B flash and 13,816 B static RAM, leaving just 2,568 B
before stack/interrupt allocations. Treat the candidate as test-only.

Validation: native lens/peak tests 15 passed; K6 full SURF 39 passed +
4 known baseline failures; UV-21 actual linked-image integration tests
passed, including the no-signal case. Flash remains separately gated on
stack/ISR headroom and receiver audio/UX verification.

### Shared SURF `pm_push` action policy and immediate-confirmation checkpoint

The unified integration branch extracted K6's peak record match/retry,
confirmation budget decision and directional peak selection into
`c/common/flux_surf_peaks.h`. The temporary UV-21 diagnostic now
checks rising samples *inside* each sweep (up to four additional settled
probes per sweep), stores prior-sweep RSSI separately from display ink,
and remembers a confirmed pulse after unkey. This uses the same shared
policy as K6; RF tuning and waiting remain in each chip adapter.

Linked emulator results with synthetic -70 dBm 439.500-MHz receiver
input: carrier/no-carrier tests passed; controlled quiet -> carrier on
-> off verified `immediate>0` and remembered peaks. PA and speaker
amplifier stayed off. K6's full SURF test results did not regress:
39 passed, four known failures. **This is not a full SURF or SURF-IQ
port**, and short on-air pulsed-signal, real audio and packet tests
remain open. The additional source adds no K6 host driver and does not
change the UV-21's physical flashed firmware.

New UV-21 linked test candidate: 35,680 bytes flash, 13,880 bytes static
RAM; only 2,504 bytes SRAM remain *before* stack/interrupt use.
Respect that headroom and the firmware's RX-only constraints; do not
flash solely on the basis of these emulator tests.
