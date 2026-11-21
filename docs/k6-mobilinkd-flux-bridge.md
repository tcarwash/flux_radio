# Mobilinkd Quansheng UV-K6 digital-mod research mapped to Flux FD6818B

2026-11-21. **Source recovery, RX-only audit, and later a bounded normal-FM
RF smoke test**. This is not a Mobilinkd firmware port. No experimental
MICIN waveform was transmitted, and **no firmware was flashed**.

## Do not confuse these two $30 radios

Mobilinkd's project targets the **Quansheng UV-K6**, built around a **BK4819
(0x4819)** on the specific PCB documented in Rob Riggs WX9O's guide.
Flux currently runs on a **Baofeng K6/K61-family FD6818B (0x4829)**
board. Their product names look confusingly similar, but their RFIC
registers and circuit placements cannot be taken to be interchangeable.
In particular, component locations in Mobilinkd's photographs are NOT
reference designators validated on our Baofeng radio.

The published Mobilinkd project is an important precedent: a TNC4
plus modified UV-K6 supports **9600-baud GMSK** and **M17 4-FSK at
4800 symbols/s** by applying flat analog baseband to MICIN. It is not
the same as playing 1200/2200 Hz Bell 202 AFSK tones. Mobilinkd's
documented TX->RX turnaround was about 79 ms with its modified
firmware (egzumer ~140 ms, stock ~376 ms). Different boards and firmware
may differ significantly.

## What Mobilinkd actually did

- Changed the **mic input network** of its Quansheng PCB:
  shorted original C77 and replaced original R69 jumper with a 1-uF
  capacitor, to improve low-frequency transmit response. Do not
  transplant those component numbers or changes into the Baofeng
  without tracing its actual circuit.
- Changed **receive output coupling**: additional capacitance across
  C31 in the audio amplifier path; C71 EARO coupling bypassed.
  Distortion at either end of the RX baseband can ruin a 9600-baud
  modem. Again, board-dependent.
- Firmware turned off TX pre-emphasis, 300-Hz HPF, voice LPF and
  TX DC filter; separately disabled **MIC AGC (0x19 bit15)**
  and **ALC (0x4B bit5)**, controlled MICIN ADC (0x30 bit2),
  volume/squelch and RF deviation, and adjusted RX filtering.
  These bit descriptions are documented for the BK4819 fork,
  **not yet established experimentally on FD6818B**.
- Key lesson from the July 7, 2024 firmware change: establish the
  **MICIN DC bias** while the receiver DSP is disabled during startup.
  For the Mobilinkd 1-uF coupling replacement, a ~250-ms MIC ADC
  initialization pause was documented; 10 uF required about 2.5 s.
  An isolated MICIN-enabled TX hold after startup is a plausible
  experiment, but its duration and bias behavior on the Baofeng PCB
  are unknown.
- The described TNC4 example used output level 190, input gain 0,
  Simplex PTT, and a particular polarity setting for M17. **Those
  numeric levels are TNC4/Quansheng calibration, not portable
  digital voltage or deviation targets for Flux.**

Source: https://github.com/mobilinkd/uv-k6-digital-mod/blob/master/UV-K6.ipynb

Firmware diff (includes bias initialization and bypass):
https://github.com/egzumer/uv-k5-firmware-custom/pull/583/files

## Flux 0x4829 bench evidence already established

1. `c/k6/mod/txbprxcheck.c` successfully tested **RX-only**
   REG_2B = 0x0300 -> 0x0307 -> 0x0300 with readback,
   preserved REG_30 and REG_7E, and left radio in RX.
2. The current Flux normal RAM-module TX state is 0xC1FA:
   **MICIN ADC bit2 disabled**. Merely toggling REG_2B in
   the ordinary module TX environment cannot prove any MICIN
   modulation. Do not use the superseded txbp4.c TX path.
3. Experimental `apply-micin-tx-api.py` introduces opt-in API
   level26 `micin_tx` on the dedicated lab build with guarded
   PA-disabled switching, restoring normal state afterward.
   `txmic4.c` is inert by default. No callback has run on
   physical radio, and **the experimental image has not been flashed**.
4. Offline MICIN baseband stimulus exists in
   `tools/k6_micin_4fsk.py`, with 1-kHz control tone and
   known 4-FSK reference symbols; it does not generate RF or audio
   playback by itself.

## Fresh safe physical register check (2026-11-21)

We extended the existing read-only `txpathid.c` module to include
BK4819-identified MIC AGC and ALC registers 0x19 and 0x4B.
The existing K6 live serial radio (VFO A 146.560 MHz FM, idle RX)
executed the temporary API2 RAM module successfully. It returned
26 read-only registers, no GPIO/chip writes and no TX.

| Register | Live RX value | Source for meaning on B chip |
|---|---|---|
| 0x00 | 0x4829 | verified B-chip identity |
| 0x19 | 0x1041 | MIC AGC control bit is *BK4819 lead*, not verified B |
| 0x2B | 0x0300 | B-chip Aura driver defines TX HPF/LPF/pre-emphasis disable bits 0–2 |
| 0x30 | 0xBFF1 | B-chip RX state, MICIN ADC semantics from B driver |
| 0x40 | 0x3516 | B-chip deviation register in existing driver |
| 0x4B | 0x710D | ALC control bit is *BK4819 lead*, not verified B |
| 0x7D | 0xE920 | B-chip driver microphone gain |
| 0x7E | 0x303E | candidate DC filter; B-chip bit semantics unproven |

JSON report:
`/tmp/flux-mobilinkd-rx-baseline-20261121.json`. The
post-run live status confirmed no TX, VFO unchanged, ~7.28 V.
No write to 0x19, 0x4B or 0x7E is justified by this baseline.

## Current physical test fixture constraint

The Baofeng K6 accessory interface is documented as a two-pin
speaker/mic jack (small 2.5-mm MIC/PTT connection and 3.5-mm
speaker output). The current live-serial programming lead occupies
those jacks and may bias/touch the mic circuit. To compare
flat-baseband transmit waveforms under host control, we need a
**board-verified split accessory fixture** for simultaneous serial
and isolated MICIN audio, with separate ground/reference checks,
attenuation and DC-blocking/bias plan. Verify with multimeter and
scope before any waveform is connected; a K1-style connector name
alone does not prove this specific board's wiring or safe voltage.

Mobilinkd's demo required SMD board changes for its true flat
low-frequency performance. Before altering a Baofeng board, first
characterize its unmodified external audio path; it may already be
sufficient for AFSK or 4800-sym/s short packets, even if inadequate
for DC-coupled narrowband 4-FSK.

## Reproducible next non-TX experiment

A 128-symbol, 4800-symbol/s, Gaussian-BT-0.5 **reference waveform**
(not a valid M17 frame) was generated at
`/tmp/flux-mobilinkd-4fsk4800-20261121`:
`micin-4fsk.wav`, `micin-1khz.wav`, `micin-4fsk.json`.
The waveform is 48 kHz PCM, 3% digital full-scale (not 3%
RF deviation or specified MICIN volts), with a sync pattern and
separate 40-ms guards. It does not compensate for AC coupling,
pre-emphasis, or chip bias.

Next after the fixture: first characterize a 1-kHz controlled MICIN
tone in a conducted RF test using a rated dummy load, coupler and
attenuated SDR; then compare the 4800-sym/s frequency eye diagram
with and without the *verified* B-chip TX filter bypass.
Measure both RF deviation and out-of-band spectrum. The model's
temporary transmit API is not a certified M17 modem or a
general-purpose SDR transmitter.

**Bench gate before enabled TX:** on-device safe MICIN voltage,
appropriate attenuator/ground/isolation, no shared mic-serial
contention, verified independent TX fail-safe and control firmware
acceptance (a compiled-image cooperative cancellation test still
fails in the experimental build). Do not infer TX safety from
compile/emulator success.

## MICIN level-26 compiled-image acceptance (2026-11-21)

Resolved two independent integration defects found when trying to launch an
inert MICIN lab module in the compiled ARM emulator:

1. `tests/test_k6_live_control_sim.py` had hardcoded packed-KUL2 storage for
   cooperative cancellation. The lab image has fixed 16-KiB module slots;
   the test now selects the appropriate storage layout. The compiled-image
   cooperative cancellation regression passes.
2. The experimental MICIN patch advertised `MOD_API.level=26`, but both the
   cable/live module capability record and the C module verifier retained
   25. The gated `K6_MICIN_TX=1` build now sets **all three to 26**, requiring
   live serial and the independent watchdog build flag. Ordinary builds
   remain at their existing API ceilings.

A fresh cable-only build was compiled from the isolated worktree with
`K6_MICIN_TX=1`, `K6_LEAN_TXDOG=1`, `K6_LIVE_SERIAL=1`,
`K6_RAM0=stack`, and `K6_SERIAL_TRANSPORT=1`. Its binary is at
`/tmp/flux-micin-lab-firmware-v2/flux-fd6818b.bin`, SHA256
`dc11ff8cba661f3a9c956659d4bccd3e77e2c0059571042d6e5d5d67298ea1fe`.
**This image has not been flashed**. It is a development build, not a
validated RF product. The C verifier was rebuilt with cable-only CRC32
and `KM_LEVEL=26` before the final relink.

The emulator verified that the firmware advertises level 26, loads the
95-byte `txmic4` module, and actually executes it. The module returns
`-6` because the generic simulated RF chip is not FD6818B 0x4829; that
is intentional chip-identity fail-closed behavior, not a protocol or
loader error. With a modeled B chip, dedicated module unit tests prove
that the default module stops at the inert fixture gate, without TX.
The compiled cooperative cancellation regression also passes with this
image. Combined targeted regression: **13 passed**.

A second real-radio `txbprxcheck` read-modify-restore test also completed:
`REG_2B: 0x0300 -> 0x0307 -> 0x0300`, with `REG_30` and `REG_7E`
unchanged and no TX. Host trace:
`/tmp/flux-micin-rxfilter-recheck-20261121.json`. The radio remained
idle in RX at 146.560 MHz afterward.

**Next physical gate:** the properly isolated and measured MICIN injection
fixture, load/coupler/attenuated SDR, and validated independent TX timeout.
Do not mistake a passing emulator or bench-filter restore for validated
baseband TX fidelity or safe unrestricted OTA operation.
