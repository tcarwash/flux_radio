# Live microphone SSB on the K6, 2026-12-22

`c/k6/mod/ssb_live.c` turns the mic signal into USB on the radio itself, 446 MHz, PA on, dummy load only.
Bench K6 (0x4829): works. Orange (0x4819): built, mic tap works, live transmit NOT tested (see below).

## Results, bench K6

Audio went in through the AIOC sound card, output was recorded with an RTL-SDR, 3 s per run. S/D is against ideal
USB in 100 ms blocks, after allowing for the mic input's frequency response and the dial's drift.

| Input | S/D | Opposite sideband | Outside +-1.85 kHz |
|---|---|---|---|
| Compressed speech, -7.5 dBFS rms (two runs) | 7.1, 7.1 dB | 21.2, 20.3 dB down | 15.8, 15.7 dB down |
| Same, amplitude one slot (400 us) early / late | 4.7 / 6.8 dB | 15.0 / 16.8 dB down | |
| Plain speech, about -21 dBFS rms | not scored: the aligner fails; best 100 ms pieces correlate 0.5-0.75 | 20 dB down | 13.5 dB down |

- These rows are from before the second mic gain stage was found (next section).
- The limits are mic hiss (a -6 dBFS tone is only about 16 dB above it in 300-1800 Hz) and the polar method itself
  (10.5 dB on the PC with no hiss). Quiet audio is mostly hiss. A real voice at the mic has not been tried.
- The dial drifts 25-50 Hz during a 3 s transmission. Source (radio or SDR) not separated.
- Time per 400 us slot: worst 195 us before the wait for the half slot. Of 7,500 slots, 3-11 started late.
- Hiss between words is only partly pushed down (`SL_QUIET`).

## Second mic gain stage, same day

REG_18 bits 2-0 are a gain stage of their own that no earlier test here used. The chip leaves them at 5; 7 is full.
Bench K6, PA off, 1 kHz tone at -6 dBFS, amplitude as a share of the converter's full scale:

| REG_18[2:0] | 0-3 | 4 | 5 (default) | 6 | 7 |
|---|---|---|---|---|---|
| Tone | 5 % | 6 % | 8 % | 11 % | 19 % |

The converter's own noise does not move (silence measures the same at 5 and 7), so the gain is all signal to noise:
16.5 dB -> 27.0, 27.1 dB in 300-1800 Hz with the reader `ssb_live.c` uses. `ssb_live.c` now sets it (`SL_REG18`).

On the air into the dummy load, S/D, same audio, 3 s runs in alternation:

| Input | Before | After |
|---|---|---|
| Compressed speech, -7.5 dBFS rms | 7.7 | 7.3, 7.9 |
| Same, 12 dB lower | 2.6 | 7.1 |
| Same, 20 dB lower | 0.7 | 2.8 |
| Plain speech, about -21 dBFS rms | 0.5, 1.5 | 4.5, 4.7 |

Loud speech does not improve: there the polar transmit method is the limit, not the mic. Single runs where one number is
given. The scorer now fits start and drift together (`--start .612 .640` for all of these), because it had put two of the
plain-speech runs 20 ms off.

REG_18 bits 15-11 look like five input resistors in parallel, not a dB scale (7 gives more than 16). Full is still best.
REG_7D's low bits changed nothing at this tap. In REG_18, clearing bit 4 silences the mic; bits 3 and 5-10 did nothing seen.

## Power jumps, and what limits loud speech

`SL_LOG` makes `ssb_live.c` keep the commands of a stretch of slots and print them. Set against the recording, slot by
slot, they showed that at driver code 0xa2, the strongest one, the PA now and then sends about 10 dB too much for exactly
one 400 us slot (9 of 320 such slots; none of 261 at the next code down, 1 of 329 at the one after). The PA loop then pulls the
output 3 to 5 dB low for several ms. It comes when the output is already running a little high. The commands were right, and
writing REG_36 twice did not help, so it looks like the PA snapping to a stronger state. The jumps stay below factory Low: normal
speech peaks are about 18 dB under it, and the highest jump seen was 14.6 dB. Older recordings have them too.

The tables now leave 0xa2 out on the bench K6 (`skip`), which costs 1.6 dB of output. In the nine loud
runs since, the envelope never rose more than 2 dB over its 98 % point (before: 9 to 15 dB). Loud speech, S/D:

| | As scored | Dial wander slower than 12 Hz taken out |
|---|---|---|
| Before, first lab image (2 runs) | 7.3, 7.9 | 10.2, 10.3 |
| Before, faster register writes (3 runs) | 7.7, 7.7, 7.8 | 8.8 (one run) |
| 0xa2 left out, 2500 slots/s (4 runs) | 9.0, 7.3, 9.6, 7.8 | 10.4, 10.0 (two runs) |
| 0xa2 left out, 3000 slots/s (3 runs) | 8.9, 8.5, 8.2 | 10.8, 10.4, 10.6 |

- So the gain is small, about 0.7 dB, and runs scatter by 1 dB. Plain speech is unchanged (4.2, 4.4 against 4.5, 4.7).
- Most of the scatter is the dial wandering by about 3 Hz rms, which nobody would hear. Its source (radio or SDR) is not separated.
- What is left comes about equally from the method (the commands, played through the radio model, are 8 to 14 dB from the voice) and from
  the radio's answer to them (12 to 16 dB). In the second part the phase dominates, about 12 degrees rms.
- 3000 slots/s needs `--rate 3000 --k 5` and `SL_TWICE=0`. The model promises 1.2 dB, the air gave little, so 2500 stays the default.
- REG_36 and REG_70 writes in the lab image now take 16 us instead of 51 with the DMA running. All checks are unchanged.

## Where the noise is: not settled

An earlier version of this file said the mic noise is already in the chip's bit stream, so better reading cannot remove it. That is NOT
shown. The edge reader (`ssb_live_edge.h`) behind it loses edges: two DMA transfers per edge take about 34 clocks and two rises can be 29
clocks apart. The lost pairs give an offset, 13 % and 6 % harmonics and a flat noise floor of their own, so its 22 dB on the tone
says nothing about the stream. The reader in use is linear (0.5 % harmonic) and is probably limited by sampling at
random times; a simulation of that gives the 25 to 27 dB that is measured. A reader that loses nothing might still help quiet speech.

Three DMA facts about this MCU, both found the hard way:

- Write a channel's count (CNDTR) before its address (CMAR). An address written first gets the last run's progress added
  on, and the ring then runs over other memory. That was the cause of the edge reader's hangs. `ssb_live_mic.h` had the same order and is fixed.
- A timer's DMA request only ends on an access through its DMAR. A channel that reads anything else runs flat out.
- TIM16 leaves its request standing after `ssb_live_mic.h`: reset it (0x4002100C bit 17) before using DMA channel 3 again.

## How it works

- Mic: REG_18 = saved | 0xF807 is full gain, REG_30 = 0xC1FE turns the mic converter on, REG_34 low nibble 12 puts its 1-bit 6.5 Mbit/s stream on GP0, which is
  MCU PB1. Two free-running DMA channels sample PB1 at 11.3 M/s. A third gives 1-2 dB more but does not fit in RAM.
- DSP (`ssb_live_dsp.h`): complex band-pass 300-1800 Hz, CORDIC, peak gain control, PA-loop planner, phase tracker.
- RF: the held-FSK phase trick (REG_70) and REG_36 of the earlier labs.
- REG_50 bit 15 (TX mute) also silences the FSK path. With it set, the phase never moves and only the
  amplitude follows the voice.
- The stock RFIC write takes 104-117 us while the DMA runs. The lab image clocks REG_36 and REG_70 as fast as the port allows,
  with the same checks (owner, frequency, watchdog, power switch, never above factory Low) and the same read-back.

## Is it really the mic signal?

Bench K6, PA off, `ssb_mic_probe.c`, 1 kHz tone from the AIOC into the mic input, amplitude of the recovered tone in counts:

| Condition | Tone |
|---|---|
| Normal: mic gain 31, converter on, GP0 code 12, tone at -6 dBFS | 2946 |
| Tone 6 dB lower | 1521 (-5.7 dB) |
| No tone | none |
| Mic gain 20 / 10 / 0 (REG_18) | 2193 / 1697 / none |
| Mic converter off (REG_30 = 0xC1FA) | none |
| GP0 code 0 instead of 12 (REG_34) | none |

So the signal passes through the chip's mic amp and converter, not bleed onto the PB1 line. Clearing REG_33 bit 8
made no difference (it was already clear). The built-in mic element was not tested: audio came in through the jack.

## Orange

Every time it keyed (three tries, one without audio) its AIOC fell off USB: the kernel logs
`usb 1-9-port2: disabled by hub (EMI?)`. The previous round's Orange runs did not do this. Check its dummy load, SMA joint and
cable before keying it again. No transmission was recorded.

## Reproduce

    tools/k6_build_ssb_live.sh 4829            # lab image; 4819 for the Orange
    python3 tools/ssb_live_tables.py 4829 t.h
    python3 tools/ssb_live_bench.py --port PORT --build ID --out DIR run=c/k6/mod/ssb_live.c@audio.wav,TABLES=t.h,MIC_CH=2u
    python3 tools/ssb_live_score.py --chip 4829 --audio one_loop.wav DIR/run.cf32
    PYTHONPATH=tools python3 -m pytest tests/test_ssb_live.py

Recordings and images: `~/flux-bench/ssb-live` on tyler-ldesktop. Both radios are back on their cards 4-packs.
