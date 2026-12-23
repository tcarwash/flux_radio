# K6 SSB with the PA on: bench results, Dec 22 2026

## Round 2 (morning): speech works on both radios

Two things were wrong in round 1, and both are fixed.

1. **Timing.** REG_70 (phase) reaches the air about 2.0 ms after REG_36 (amplitude), measured on both radios at
   0.96-0.99 correlation (`tools/ssb_paon_latency.py`). Round 1 sent them together, so the voice's amplitude was 2 ms early.
   A 500 Hz two-tone hides this because 2 ms is one full beat.
   Round 1's level tables and learning runs were also read 2 ms off, so its "same code lands 7-20 dB apart" and
   "learning does not converge" conclusions do not hold. Repeating one run gives the same levels within about 1-2 dB.
2. **PA loop.** The loop can't be switched off from REG_36, but it can be left with nothing to correct: APC target and
   driver code move together along the line where the gate bias stays put. A small fitted model of the loop
   (`tools/ssb_paon_model.py`) picks the APC target and compensates the driver code for the bias it still predicts
   (`--plan`). It needs only a few ms of look-ahead, so it does not depend on knowing the utterance in advance.

Signal to distortion (S/D) below has carrier wander slower than about 20 ms removed. That wander is a few Hz.
Round 1's best speech scores 4.9 dB on the same measure. The ceiling is what perfect hardware would reach at this slot rate.

| Test | Bench K6 (0x4829) | Orange (0x4819) |
|---|---|---|
| Recorded speech, three 1 s pieces, S/D | 10.0, 9.7, 15.0 dB | 5.9, 4.4, 7.2 dB |
| Same, opposite sideband down | 17.5, 18.5, 24.5 dB | 17.1, 15.3, 19.7 dB |
| Best 1.2 s piece | 13.3 dB (ceiling 16.2) | 8.9 dB (ceiling about 13) |
| 800/1300 Hz two-tone (0.35), 300 Hz product | -35.4 dBc (round 1: -22.6) | -25.8 dBc |
| Equal two-tone, 300 Hz product | -11.7 dBc, still poor | not run |
| Speech peak level, re factory Low carrier | about -18 dB | about -20 dB |

3.3 k slots/s works on the bench K6 (S/D 11.2-11.8, opposite sideband 22 dB). Audio to 2400 Hz also works (8.4-8.9 dB).

Per-radio constants matter: the clock stretch is 1.00204 on the bench K6 and 1.0002 on the Orange (a 0.2 % error slides the
two paths apart by 2 ms over a second), and the Orange's held-FSK frequency table is 0.863 times the bench one.
The Orange's loop model still misses by about 1.5 dB (bench: under 1 dB), which is the main reason it sounds rougher.

Not done: live microphone audio, on-radio generation of the commands (they are computed on the PC and loaded
in pieces of about 1.2 s), other frequencies, calibrated power, and any spectral-mask check for on-air use.

Orange lab image: `tools/k6_build_ssb_paon_orange.sh`, limited to its own factory Low word 0xAAD7.

---

## Round 1 (night before)

Both K6s on dummy loads (confirmed by Tyler), 446 MHz, factory Low power or below, bursts under 2 s,
one RTL-SDR listening. All levels are relative to the same radio's own Low carrier. Power was not calibrated.

### Result (superseded by round 2)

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
