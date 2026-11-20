# GP0/PB1 digital injection: isolated research plan

Status: **hypothesis, not validated on FD6818B**. Branch: `research/gp0-injection`, based on local `develop` at `b3cf087`. No live-radio access required for this stage.

## Evidence from this tree

- `c/k6/mod/gp0dma.c`, `gp0rx.h`, and `gp0tone.c` already use RFIC GP0 -> MCU PB1 as a **receive** bitstream; code 13 on REG_34 is the existing output route. These consumers assume PB1 is an input.
- `docs/k6-fd6818-audio.md` warns that the translated FD6818 guide register addresses do not always match the actual B chip; do **not** blindly apply BK4819 GPIO/CDCSS bit definitions.
- The proposed BK4819 REG_51 bit 14 external CDCSS source and REG_0A input status are **unconfirmed** on the FD6818B. REG_51 is used for tone-scanning by `c/k6/xdmr.c` and `c/k6/mod/ctcssprobe.c`; preserve it.

## Critical distinction

Reading RFIC GPIO input status with PB1 left in its normal input mode **does not** prove that MCU PB1 can drive GP0. A valid loopback test requires temporarily making PB1 an output, and must first disable RFIC GP0 output drive. Otherwise the two outputs can contend through the schematic's ~100-ohm series resistor. A resistor is not an adequate contention interlock.

## Safe sequence / stop conditions

1. **Offline first:** inspect actual Aura FD6818B GPIO configuration and REG_51/REG_0A semantics; compare upstream attempts and reported noise, recording precise revision and test method. No transmitter or firmware writes.
2. Build an opt-in module that snapshots REG_33, REG_34, REG_51, PB1 mode and relevant timer/DMA ownership. Refuse to start if GP0 DMA, IF capture, DMR, or other PB1 consumers are active. Refuse if RFIC output disable cannot be confirmed by readback.
3. With RF PA disabled and the chip's GP0 output explicitly tri-stated, drive PB1 at **static low/high only**; sample the RFIC input-status register if its B-chip semantics are confirmed. Restore PB1 to input before restoring RFIC output selection. Use a watchdog and unconditional cleanup for abort/error paths.
4. Only after static loopback is demonstrated, test a timer-driven low-rate pattern in RX/no-TX mode; compare software-toggled edges against timer/DMA edges for jitter and coupling. Characterize with external measurement if available.
5. Test whether CDCSS external-input selection actually routes modulation, initially **without RF PA enabled** and with a verifiable internal monitor. RF TX tests require a separate deliberate test plan and suitable load/measurement equipment.

## Noise hypotheses to discriminate

- Software-timed GPIO jitter (compare timer/DMA).
- Ground/supply coupling from MCU switching (compare edge rates and quiet windows).
- Internal CDCSS filtering/clock recovery (compare bit rate and modulation bandwidth).
- Contention from GP0 output not disabled (stop immediately if direction cannot be proven).
- RFIC subaudio path intrinsically narrowband (do not interpret a clean low-speed test as arbitrary waveform support).

## Separation from CW

Keep changes confined to this branch and a standalone opt-in module; no edits to CW keyer, PA envelope, or default TX configuration. No automatic activation on boot. Integration requires host tests for snapshot/restore and refusal paths before any radio test.

## Offline checkpoint (2026-11-20)

`gp0input.c` is the read-only baseline (529 bytes). `gp0loop.c` (865 bytes,
including its module name) implements a more conservative first loopback than
step 3 above: PB1 stays an input throughout, using only its weak internal
pull-up/pull-down. No push-pull or open-drain drive, no timer/DMA changes, no
REG_51 write and no TX API. Requires B-chip ID 0x4829, idle RX with PACTL and
TX-related state bits off, PB1 input, TIM17 and RX DMA channel 1 unowned, and
an exact REG_33 output-disable readback. Alternates 16 static pull settings,
2 ms each; PB1 must follow every setting before REG_0A is sampled. Reports
raw per-level AND/OR and a consistently correlated bitmask (including inverted
correlation). A nonzero mask is candidate GPIO input evidence, not proof of
CDCSS modulation. Return 1=correlation, 0=no correlation, -2=abort, -3=chip/API,
-4=busy/unsafe initial state, -5=guard/write failure, -6=pin didn't follow,
-7=restoration failure. On every path after an attempted change restore PB1
pulls before restoring REG_33. If restoration fails stop further experiments.
No electrical output-disable claim from register readback alone.

`python3 -m pytest -q tests/test_k6_gp0_loop.py` passed all 3 tests. Both
modules linked identically at two addresses using the real module builder.
The host mock exercises successful correlation, absent correlation, refused or
ignored writes, a stuck pin, key/power abort, busy GPIO/DMA/timer, active TX/PA,
wrong chip, and failed restore. This does not model silicon or analog coupling.
No module uploaded, firmware flashed, serial opened, or RF transmitted.
No verified upstream evidence yet identifies the cause of its reported noise;
jitter and electrical coupling remain separate hypotheses. Next: local cable
launch only when the radio is released by the CW experiment; capture the raw
REG_0A correlation and stop before stronger drive if ambiguous.

## Physical setup checkpoint (2026-11-20)

Confirmed `/dev/ttyUSB0` on the desktop using live status: standby RX, 147.790
MHz on VFO A, battery 7.28 V. Both standalone diagnostic bundles were installed
via the legacy cable loader (protocol 5, negotiated 500 kbaud reads), using
verified automatic free slots, then the radio returned to standby with its
original VFO configuration. Slot 24 is the unnamed baseline (`SLOT 24` in the
firmware menu); slot 25 is `GP0 LOOP`. Signed/integrity envelopes read back
correctly (577 and 913 bytes respectively). No MCU firmware replacement.

The legacy `PROGRAMBF-K6BLWF` cable protocol remains separate from FLXLV1.
Its `M`/0x4d handler calls `cable_chunk`, installs only KM_F_LIB images, then
calls `km_reset` even for standalone images. The original patch explicitly
says standalone images are dropped, never executed; the later erase patch
retains that behavior. `tools/k6.py radio` delegates to the legacy installer,
which does not expose a launch command. The live dispatcher likewise has no
module launch in this branch. Do not try guessed opcodes or the OTA lib action
as a substitute. Use the on-radio Catalog and capture its reporting UART for
baseline and loopback, or separately implement/test a guarded host launch.
Install/readback is not execution evidence; no GP0 hardware correlation yet.

## Live execution tooling

User confirmed the legacy install/execute/read workflow is important. Prior
GPS SYNC bench records (2026-11-17 Pacific) show `K6 MENU run row=15`,
`K6 LIB load/run slot=28`, module report lines and return codes; these establish
execution through the Catalog dispatcher but do not identify the initiating
host command. The recoverable legacy cable code explicitly refuses standalone
execution. Added a deferred live launch and framed reports/completion path
using the same Catalog queue. See `docs/k6-live-serial.md`. The module API
level is a capability declaration, not an electrical or RF interlock.
