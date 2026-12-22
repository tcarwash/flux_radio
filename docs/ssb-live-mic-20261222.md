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

- The limits are mic hiss (a -6 dBFS tone is only about 16 dB above it in 300-1800 Hz) and the polar method itself
  (10.5 dB on the PC with no hiss). Quiet audio is mostly hiss. A real voice at the mic has not been tried.
- The dial drifts 25-50 Hz during a 3 s transmission. Source (radio or SDR) not separated.
- Time per 400 us slot: worst 195 us before the wait for the half slot. Of 7,500 slots, 3-11 started late.
- Hiss between words is only partly pushed down (`SL_QUIET`).

## How it works

- Mic: REG_30 = 0xC1FE turns the mic converter on, REG_34 low nibble 12 puts its 1-bit 6.5 Mbit/s stream on GP0, which is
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
