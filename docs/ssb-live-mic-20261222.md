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

## Where the noise is

All earlier work read PB1 flat out and then filtered. `ssb_live_edge.h` instead times every edge of the stream with TIM3
capture (both edges of PB1, DMA through TIM3_DMAR), so no bit is missed or doubled: in seven captures of about 7,800 bits
every run was a whole 1 to 4 bits. The stream itself still has a flat noise floor, 9 to 12 dB below a random bit stream from 2 kHz
to 400 kHz. So the noise comes out of the chip, reading it better cannot remove it, and a flat floor is why better
decimation filters only ever gained about 1 dB. The edge reader measured 22 dB on the tone that the old reader measured at 27 (reason
not found), so `ssb_live.c` keeps the old reader. `ssb_mic_probe.c` has it as `MP_EDGE`.

Two DMA facts about this MCU, both found the hard way:

- Write a channel's count (CNDTR) before its address (CMAR). An address written first gets the last run's progress added
  on, and the ring then runs over other memory. That was the cause of the edge reader's hangs. `ssb_live_mic.h` had the same order and is fixed.
- A timer's DMA request only ends on an access through its DMAR. A channel that reads anything else runs flat out.

## How it works

- Mic: REG_18 = saved | 0xF807 is full gain, REG_30 = 0xC1FE turns the mic converter on, REG_34 low nibble 12 puts its 1-bit 6.5 Mbit/s stream on GP0, which is
  MCU PB1. Two free-running DMA channels sample PB1 at 11.3 M/s. A third gives 1-2 dB more but does not fit in RAM.
- DSP (`ssb_live_dsp.h`): complex band-pass 300-1800 Hz, CORDIC, peak gain control, PA-loop planner, phase tracker.
- RF: the held-FSK phase trick (REG_70) and REG_36 of the earlier labs.
- REG_50 bit 15 (TX mute) also silences the FSK path. With it set, the phase never moves and only the
  amplitude follows the voice.
- The stock RFIC write takes 104-117 us while the DMA runs. The lab image clocks REG_36 and REG_70 at about 4 MHz,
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
