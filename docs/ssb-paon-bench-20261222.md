# K6 SSB with the PA on: bench results, Dec 22 2026

Both K6s on dummy loads (confirmed by Tyler), 446 MHz, factory Low power or below, bursts under 2 s,
one RTL-SDR listening. All levels are relative to the same radio's own Low carrier. Power was not calibrated.

## Result

SSB is not ruled out, and it is not usable yet. Phase control is good on both radio chips. With the PA on,
amplitude control works for a steady two-tone but not cleanly for speech.

| Test | Radio | Result |
|---|---|---|
| 1 kHz tone, phase only, PA on | bench, 0x4829 | -20.7 dB, opposite sideband 43.7 dB down |
| 1 kHz tone, phase only, PA on, full Low | Orange, 0x4819 | products at 1 kHz spacing -42.6 dBc, all else within 8 kHz -32.2 dBc |
| 800/1300 Hz two-tone (0.35 ratio), phase and amplitude | bench | 300 Hz product -22.6 dBc (phase only: -17), 1300 Hz -10.1 (ideal -9.1), opposite sideband 25.7 dB |
| Equal two-tone | bench | poor, 300 Hz product -8.9 dBc |
| Recorded speech, 300-1800 Hz (run g10) | bench | rms -35.2, peak -24.2 dB; signal to distortion 3.7 dB (ideal for this method 13.5); opposite sideband 15 dB; envelope correlation 0.81 |

Live microphone speech was not tried. Amplitude control was not tried on the Orange.

## Why speech is distorted

The chip closes its own loop around PA current (REG_36 high byte is the target).

- Target 0xB4 (stock Low): driver steps change steady power by 0.5 dB or less. Amplitude control is masked.
- 0x58-0xA0: the loop oscillates.
- 0x40-0x4E: driver steps give a fast 22-30 dB range, but after about 2 ms the loop moves the bias and the
  level jumps by 10-20 dB. This is the usable region, and it is 20-35 dB below Low.
- Below 0x40: linear but close to PA-off leakage.

Moving the target ahead of the speech envelope (`--apc-lo 0x38 --apc 0x44`) removes the full-power bursts, but the same
driver code still lands 7-20 dB apart depending on what came before. Iterative correction (`tools/ssb_paon_learn.py`)
made it worse in both regions tried, over 8 and 4 rounds, so a per-sample table is not enough.

Next idea to test: set the PA bias directly instead of letting the current loop do it, if the chip allows the
loop to be frozen or bypassed. That needs its own guarded lab build.

## 160 ms FSK flip

Cause (inferred): the first FIFO word of a second or later run goes out as zeros at the slow FSK clock. Letting it
pass at 1200 baud before switching to the slow clock removed it in the runs that followed.

## Orange specifics

REG_36 reads 0xAAD7 at Low (bench: 0xB4A2) and 0x007F with the PA off, and REG_58/59/70 are not zero in receive,
so the B-chip modules refuse to run on it. `ssb_fd6818_ladder.c` and `ssb_fd6818_phase_tone.c` allow for that.
They run on the normal 4-pack.

## Reproduce

`K6_SSB_PAON_BENCH=1` (with the slow and fast exciter labs) builds the lab image. It refuses anything above factory Low.
Runner `tools/ssb_paon_bench.py`, generator and scorer `tools/ssb_paon_gen.py`. IQ, modules and images are in
`~/flux-bench/ssb-paon-20261222` on tyler-ldesktop. SPI backups are in `~/flux-backups/ssb-tx-20261222`.
