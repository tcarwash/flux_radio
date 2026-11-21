# GP0/PB1 digital injection: isolated research plan

Original 2026-11-20 checkpoint (now superseded): the digital input path was **unvalidated** on `research/gp0-injection` based on `develop` `b3cf087`. Current branch `research/gp0-live` now contains positive physical digital-input tests; the CDCSS/TX modulation path is still unknown. See the latest checkpoint below.

## Evidence from this tree

- `c/k6/mod/gp0dma.c`, `gp0rx.h`, and `gp0tone.c` already use RFIC GP0 -> MCU PB1 as a **receive** bitstream; code 13 on REG_34 is the existing output route. These consumers assume PB1 is an input.
- `docs/k6-fd6818-audio.md` warns that the translated FD6818 guide register addresses do not always match the actual B chip; do **not** blindly apply BK4819 GPIO/CDCSS bit definitions.
- The proposed BK4819 REG_51 bit 14 external CDCSS source remains **unconfirmed** on the FD6818B. The REG_0A bit-0 input state was confirmed in the later physical experiments below. REG_51 is used for tone-scanning by `c/k6/xdmr.c` and `c/k6/mod/ctcssprobe.c`; preserve it.

## Critical distinction

Reading RFIC GPIO input status with no controlled source **does not** prove MCU-to-RFIC input routing. The later successful experiment used **only weak PB1 pull-up/down** in MCU input mode, after disabling the RFIC GP0 output, and confirmed REG_0A[0] followed the weak pulls. This is sufficient to establish digital input correlation, **not** to certify push-pull/timer output drive. A stronger MCU output test must first disable and independently verify the RFIC's electrical GP0 output state; two active outputs could contend through the board's ~100-ohm series resistor. That resistor is not an adequate contention interlock.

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

## Live physical input checkpoint — 2026-11-20

**Latest status: GP0 digital input verified, not TX modulation.** This
section supersedes the pre-live historical statements above that the
radio could not execute a module over serial. The current continuation
is `research/gp0-live`, branched from verified `main` at `c1ffa61`;
the original `research/gp0-injection` and CW worktrees are untouched.
Stable `K6_LIVE_SERIAL` is the primary host development loop.

The physical radio was on firmware build `f693147e70527a58`, in
awake RX standby, with original VFOs and 26 logical library objects.
The two previously installed modules were CRC-verified and compared
byte-for-byte with the newly compiled source prefixes:

- Slot **24**: `gp0input`, API-2, read-only; 577-byte envelope.
- Slot **25**: `gp0loop`, API-2, guarded weak-pull; 913-byte envelope.

### Read-only baseline, slot 24

The module ran and returned **0** over live serial in **0.407 seconds**,
without reboot, flash mutation or transmission:

| Observation | Value |
| --- | --- |
| REG_33, output enable | `0x9000`, GP0 output enabled (bit 8 clear) |
| REG_34, GP0 selector | `0x0000` |
| REG_51, subaudio | `0x9037` (bit 14 clear) |
| REG_0A, candidate input status | `0x0000` |
| MCU PB1 high / changes | **0/256 samples; 0 transitions** |

This baseline is not evidence against an input path: the RFIC is still
configured to drive GP0.

### Guarded weak-pull loopback, slot 25

The module requires FD6818B ID `0x4829`, TX/PA off, PB1 in MCU input
mode, free TIM17/DMA ownership, and exact REG_33 GPIO0 output-disable
readback. It never drives PB1 in output mode or changes REG_51.
On 16 consecutive 2 ms weak-pull settings it reported:

```text
gp0loop high and=0001
gp0loop high or=0001
gp0loop low and=0000
gp0loop low or=0000
gp0loop correlated=0001
```

Return **1**, run duration **0.174 s**. **REG_0A[0] consistently
followed the MCU PB1 weak pulls**. This establishes a functional,
controllable MCU-to-RF-chip **GPIO digital input path**. It is not
electrical verification of an output tri-state, nor proof that
REG_51[14], CDCSS, TX baseband or RF modulation use GP0.

A fresh read-only slot-24 baseline **after** loopback verified complete
restoration: REG_33=`9000`, REG_34=`0000`, REG_51=`9037`,
REG_0A=`0000`, zero PB1 edges, no TX and unchanged VFOs.

### Temporary RAM GP0 step and observed readback throughput

New module `c/k6/mod/gp0step.c` uses only **weak internal MCU pull
changes**; PB1 is never configured as an output. Its guards refuse
non-RX/TX/PA, GPIO/DMA/TIM contention, key/power interruption,
unexpected RFIC register changes and failed GPIO0 output disable.
It restores PB1 pulls **before** REG_33, and reports cleanup failures.
`REG_51` is read but **never written**, and there is no TX API.

This source was built as a standalone API-2 module, streamed into
**temporary RAM** over live serial (no SPI-library installation) and
executed with structured reports. The first run matched **168/168**
input statuses, 24 alternating levels per programmed settling delay,
with zero PB1 or REG_0A[0] mismatches; return **1** in **1.416 s**.
A second run measured the elapsed time of each 24-step sweep:

| Requested hold (µs) | Observed 24 steps | Verified reads/s* | Errors |
| ---: | ---: | ---: | ---: |
| 2000 | 64 ms | 375 | 0 |
| 1000 | 41 ms | 585 | 0 |
| 500 | 28 ms | 857 | 0 |
| 250 | 22 ms | 1091 | 0 |
| 125 | 19 ms | 1263 | 0 |
| 64 | 18 ms | 1333 | 0 |
| 32 | 17 ms | 1412 | 0 |

*These are **guarded GPIO input-status readback rates, NOT transmit
symbol rates, actual pin-edge frequencies or a chip bandwidth ceiling**.
Each test includes multiple RFIC SPI state checks; elapsed timing
is quantized to milliseconds. Independently driven timer/DMA output
and oscilloscope timing are a separate experiment.

The final slot-24 read-only run again proved REG_33/34/51/0A were
`9000/0000/9037/0000`, with zero input edges. VFOs and all 26
library objects were unchanged. **No RF TX, power switching, flash
write, or push-pull drive** occurred. Private full machine-readable
reports are at `~/flux-bench/gp0-20261120/` on the development machine.

To repeat on a verified radio in RX, with the same module sources:

```sh
python3 tools/k6_live.py --port /dev/ttyUSB0 run 24 --timeout 10
python3 tools/k6_live.py --port /dev/ttyUSB0 run 25 --timeout 10
python3 tools/k6_live.py --port /dev/ttyUSB0 run-ram \
  c/k6/mod/gp0step.c --cable-only --timeout 20
python3 -m pytest -q tests/test_k6_gp0_loop.py tests/test_k6_gp0_step.py
```

The host mock covers normal operation, pin/RF status mismatches,
wrong chip, active PA/TX, occupied timer/DMA, refused/ignored writes,
power/key aborts and restoration failure. These do not model analog
electrical behavior.

### Next experiment and outstanding evidence

1. Determine whether `REG_51[14]` on **FD6818B ID 0x4829** selects
   GP0 for the external CDCSS data path; BK4819 documentation is
   revision-dependent, sometimes naming GPIO0 and sometimes GPIO6.
   Before any write, identify a usable *internal observable* with RF
   PA disabled and an independently verified register restore.
   Repeating the REG_0A observation alone will **not** prove
   modulation.
2. Instrument PB1/GP0 electrically, especially the actual RFIC
   output-disable behavior, before attempting timer/DMA **output**
   drive. Weak pulls following register values does not guarantee
   push-pull contention safety.
3. For a modulation-path claim, use a separately approved and
   monitored RF-isolated bench with a proper dummy load and
   independent spectrum/RF-power capture. Start with CDCSS's
   subaudio-domain bit timing, not a supposed arbitrary I/Q path.
   No transmit experiment was performed in this checkpoint.
4. Compare digital coupling/noise and jitter against a timed
   reference rather than inferring spectral purity from SPI reads.

**Map caution:** The translated FD6818 guide calls GPIO direction
`REG_25H` and select `REG_26H`. The working K6/BK48xx driver uses
`REG_33` and `REG_34`; see `docs/k6-fd6818-audio.md` and
`c/k6/mod/i2sprobe.c`. REG_0A[0] input correlation is now
**empirically demonstrated on this B-chip**. This does not establish
that the older guide's CDCSS source selector is compatible.

## FD6818B external-CDCSS selector investigation — 2026-11-20 continuation

**Outcome: REG_51[14] retains writes, but GPIO0-to-modulator routing is NOT
established.** See physical radio result stored at
`~/flux-bench/gp0-20261120/gp0sel-reg51-ram.json` and independent read-only
postflight at `gp0input-after-reg51.json`.

### Register-spec discrepancy

Two published register maps describe different functions for the same bit:

- **FD6818 REV.1.0.0 programming guide**, register summary, printed
  page 63: `REG_51H` bit 14 is marked *reserved*. The subaudio section
  describes bits 15, 13, 12, 11 and gain bits 6:0, but no external
  input selector. See `https://www.glaver.org/blog/UV-17/FD6818.pdf`.
- **BK4819v3 register-list/application notes**: bit 14 is described as
  external GPIO input selection for CDCSS. Some transcribed variants say
  GPIO0; others say GPIO6/PIN2. These are **not equivalent pins**.
  See `https://alfaexploit.com/files/BK4819V3Registers_List_20201218.pdf`
  and the BK4819v3 driver definitions in
  `https://github.com/OneOfEleven/uv-k5-firmware-custom/blob/main/driver/bk4819-regs.h`.

We must not infer that FD6818B ID `0x4829` implements the BK4819v3
mapping, nor infer a transmit-signal path from the earlier REG_0A
digital-input correlation.

### Minimal guarded physical test

New `c/k6/mod/gp0sel.c` uses API level **2** and runs in **temporary
RAM**, without an SPI library/MCU firmware update. The module explicitly
requires the previously characterized radio's exact starting registers:
`REG_33=0x9000`, `REG_34=0x0000`, `REG_51=0x9037`, MCU PB1
input with weak pull-up, and transceiver ID `0x4829`. It requires
idle RX, PA off, no key/power interruption, and unused TIM17/DMA.
It first disables the RFIC GP0 output and verifies the register readback.
It then changes **only bit 14** of REG_51, reads it back, briefly
checks whether REG_0A[0] still follows eight alternating MCU weak
pull-up/down inputs, and restores everything in reverse safety order:

1. Restore the original MCU PB1 weak pulls (never output mode).
2. Restore original REG_51 before RFIC GP0 may drive again.
3. Restore original REG_33 output enable and verify REG_34, REG_51,
   REG_33 and PB1 pull settings.

It makes **no PA, PTT, TX block, frequency, TIM17, DMA, persistent
storage or firmware changes**. The host checked the exact running
firmware `f693147e70527a58`, RX status, and library inventory.
Mocked host tests cover allowed/denied writes, masked register bits,
wrong chip/config, occupied pin/timer/DMA, TX/PA state, aborts, input
mismatches and failed restoration.

The actual radio returned:

```text
gp0sel r51 old,new=9037 d037
gp0sel matched,rx60=0008 0000
gp0sel restored,result=9037 0001
```

The module completed in **1.109 s**, returned **1**, and reported
zero digital-input mismatches in 8/8 checks. Crucially:

- **Bit 14 is writable/readable** in the FD6818B register block:
  `0x9037` -> `0xD037` -> `0x9037`.
- REG_0A[0] continued to follow MCU PB1 weak pulls under bit14=1.
- The sampled **RX** subaudio detector REG_60 was `0x0000`;
  it is *not* an independent **TX** modulator observable and
  must not be treated as proof of modulation.
- A separate later execution of the older **read-only** `gp0input`
  module verified `REG_33=0x9000`, `REG_34=0x0000`,
  `REG_51=0x9037`, `REG_0A=0x0000`, and PB1 edges=0.
  The radio remained in RX, its VFOs were unchanged, and all
  26 library objects remained indexed.

This is evidence that a **reserved/undocumented register bit can latch**,
not evidence that it has the *BK4819v3 external CDCSS* function. In
particular, we have **not** established whether it selects GPIO0,
GPIO6 or another signal source, whether it changes the CDCSS waveform,
or how much modulation bandwidth would be available.

### Repeatable tools and hard stop

On the verified bench radio in RX, with the original PTT/power/USB
setup and a known good full SPI backup:

```sh
python3 -m pytest -q tests/test_k6_gp0_selector.py
python3 tools/k6_live.py --port /dev/ttyUSB0 run-ram \
  c/k6/mod/gp0sel.c --cable-only --timeout 15
python3 tools/k6_live.py --port /dev/ttyUSB0 run 24 --timeout 10
```

**Do not automatically repeat a run that returns -7**, loses its
completion acknowledgment or changes the initial radio state.
An uncertain execution is not grounds to retry native code.

**Next external validation gate:** independent electrical measurement
of PB1/GP0 and RFIC output disable, then a separately approved
RF-isolated modulation-path test with a dummy load, independent SDR
or RF spectrum measurement, and a hard power/PTT stop. A receiving
radio's `REG_0A` readback, a stored `REG_51` bit and a zero RX
detector reading cannot close that gate. No RF test or stronger
MCU output drive was authorized or performed here.

## Next supervised physical phase

The electrical scope, dummy-load and independently monitored RF-modulation
acceptance plan is in
[gp0-modulation-bench-plan.md](gp0-modulation-bench-plan.md).
Note the prior baseline `REG_51=0x9037` has **CTCSS** bit 12 set;
the disputed external-data selector is documented for **CDCSS**.
