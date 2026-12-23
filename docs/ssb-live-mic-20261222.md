# Live microphone SSB on the K6, 2026-12-22

`c/k6/mod/ssb_live.c` turns the mic signal into USB on the radio itself, 446 MHz, PA on, dummy load only.
Bench K6 (0x4829): works. Orange (0x4819): built, mic tap works, live transmit NOT tested (see below).

**Next: `ssb-usb-module-20261223.md`, SSB in the normal firmware, on 2 m and on the Orange too. It replaces the Orange
section here.**

**The numbers below were improved twice the same day: see "Second mic gain stage", then "Where the noise was" and
"4,000 slots a second" for the current state.**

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

## Where the noise was: in how the pin was read

The converter's stream is clean. In transmit it runs at 6.5 Mbit/s, and with every bit recovered from a
raw capture its noise at 20 to 40 kHz is 43 dB below random bits. Every reader that sampled the pin
missed bits and took others twice, because the MCU's clock and the RF chip's drift past each other, and
that folds the converter's shaped noise into the voice. The bench K6's two clocks differ by 0.17 %.

The KD32F328 has comparators (`COMP` in the SVD, not used by the base firmware). Tyler proposed them, and
probing with the PA off (`ssb_mic_probe.c`, MP_COMP and MP_ROUTE) found:

| Comparator | Input that is PB1 | Output that is TIM1's input 1 | Output that is TIM3's input 1 |
|---|---|---|---|
| 1 | 4 | 1 | 3 |
| 2 | 3 | 2 | 6 |
| 3 | 1 | none found | none found |

`ssb_live_gate.h` lets comparator 1 gate TIM3, which counts CPU clocks while the stream is high, and reads
it in the same moment as TIM15, which runs free. No DMA, no sample memory. PB1 is analog with its pull-up
off. The reference was swept from code 48 to 118 of 127; 112 is used.

| 1 kHz tone at -6 dBFS, PA off | SNR 300 to 1800 Hz | 2nd harmonic |
|---|---|---|
| Two DMA channels sampling the pin | 26.7 dB | |
| Comparator, code 48 | 34.5 dB | |
| Comparator, code 112 | 45.5 dB | -43 to -44 dB |

With the reader in place, REG_7D bits 4-0, REG_4B bit 5, REG_7E bits 5-3 and REG_2B bits 2-0 change neither
the level nor the noise. REG_19 bit 15 (mic AGC) was not tried, because the host refuses writes to REG_19.
The level follows the input exactly from -12 to -3 dBFS, so that AGC looks idle.

DMA facts about this MCU, found the hard way:

- Write a channel's count (CNDTR) before its address (CMAR). An address written first gets the last run's progress added
  on, and the ring then runs over other memory. That was the cause of the edge reader's hangs. `ssb_live_mic.h` had the same order and is fixed.
- A timer's DMA request only ends on an access through its DMAR. A channel that reads anything else runs flat out.
- TIM16 leaves its request standing after `ssb_live_mic.h`: reset it (0x4002100C bit 17) before using DMA channel 3 again.

## 4,000 slots a second, and loud speech

The reader leaves most of the CPU free, so the tables now default to 4,000 slots a second with 4 samples each
(it was 2,500 with 6). On air that is worth 1 to 1.5 dB; 5,000 is no better and 6,000 is worse. Reading the
keypad takes 95 us and makes a mic sample late, so it is now done about 16 times a second.

Signal to distortion on the bench K6's dummy load, slow frequency wander removed, two runs each, against the
file that was played:

| Setting | Loud, -12 dB | Loud | Plain speech | Loud, not limited |
|---|---|---|---|---|
| Clip 3 dB | 11.7, 12.2 | 11.5, 11.7 | 8.2, 8.2 | 10.0, 10.0 |
| Clip 0 (now the default) | 11.9, 12.1 | 12.9, 12.7 | 8.3, 8.2 | 10.5, 11.4 |
| Clip -2 dB | 12.3, 12.1 | 11.9, 12.5 | 8.6, 8.8 | 10.2, 10.1 |

- `loud_one.wav` is itself a limited copy of the plain speech and scores 5.1 dB against it, so it sounds
  distorted before it reaches the radio. Use `clean_loud_one.wav` to judge loud speech by ear.
- Mic overload is not a cause: at most 2 of about 38,000 samples a run were too large.
- A slower attack in the level control makes it worse.
- Amplitude timing between 1,740 and 1,980 us makes no clear difference; 1,860 is the default.
- Not tested: the built-in mic element, and the Orange K6 with this reader.

## The built-in mic is quieter

Nobody has recorded the built-in mic with this reader yet. The nearest evidence is the Sotto session of
Dec 6 (`~/flux-bench/sotto-aioc-20261205`), where a hand-keyed voice clip follows a 1 kHz, -12 dBFS AIOC tone
minutes later. Both went through the lossy Sotto codec, 40 ms frames, 250 to 2800 Hz:

| | Old reader's noise | Tone | Voice, loudest 8 of 96 frames | Other voice frames |
|---|---|---|---|---|
| Clip 044300, full mic gain | -31 dB | -23 | -21 to -24 | about -31, lost in the noise |
| Clip 043344, before that gain step | -31 dB | -27 | none above the noise | about -31 |

So its loudest syllables may reach the AIOC at about -16 dBFS rms, like `speech_one.wav` (90 % point -15.7),
or stay under -21. Which mic, and how close, was not written down. The level control now covers 20 to 30 dB
less than `speech_one.wav`: `peak_min` 131 (was 141) and `quiet` 126 (was 136). The old values were set
for the DMA reader's hiss, about 18 dB higher. Model only, S/D and mean output, mic noise 111 dB:

| Speech level against `speech_one.wav` | 0 dB | -10 | -20 | -30 | Hiss alone |
|---|---|---|---|---|---|
| Before | 11.3 (-16) | 11.1 (-16) | 10.9 (-21) | 0.8 (-33) | -33 |
| Now | 11.3 (-16) | 10.8 (-16) | 9.3 (-16) | 7.2 (-20) | -33 |

On the air, bench K6, dummy load, `speech_one.wav` turned down, one run each (two at -20), slow wander removed,
mean level relative to the first column:

| | 0 dB | -10 | -20 | -30 |
|---|---|---|---|---|
| Before | not repeated | 9.2 (-1 dB) | 7.7 (-6 dB) | 0.7 (muted) |
| Now | 9.0 | 8.5 (0 dB) | 7.0, 8.6 (-1 dB) | 6.5 (-6 dB) |

Runs scatter by 1 to 1.5 dB. With silence at the input the output stays at the SDR's noise, so the mic input
is not noisier with the PA on. The AIOC was plugged in: the built-in element and room noise are still not measured.

## Readable quiet speech: a wider filter, and less muting

Tyler found the -20 dB run above hard to read and heard only a few consonants at -30, although its S/D was fine.
S/D can't see what the filter and the muting take away. A speech recognizer can (faster-whisper base.en, local):
in the model it got 65 % of the words at normal level and none at -20. Three 15 s passages, model, mic noise 111 dB:

| Voice filter, `quiet` / `peak_min`, `comp` | 0 dB | -20 | -30 |
|---|---|---|---|
| 300-1800 Hz, 126 / 131, 0 | 65 % | 0 % | 0 % |
| 300-2400 Hz, same | 85 % | 47 % | 6 % |
| 300-2800 Hz, 116 / 126, 0 | 89 % | 55 % | 0 % |
| **300-2800 Hz, 116 / 126, 0.3 (now the default)** | 93 % | 55 % | 11 % |
| 300-3200 Hz, 116 / 126, 0.3 | 92 % | 52 % | 0 % |
| Same as the default plus 3 dB of clipping | 90 % | 11 % | 0 % |
| No transmitter at all, just the mic noise and a 300-2800 Hz filter | 95 % | 72 % | 14 % |

`comp` lifts a weak syllable by that share of its distance to the loudest one (at most 15 dB). It counts for little.
A treble boost, more `comp` and a filter from 200 Hz did not help the recognizer.

On the air, bench K6, dummy load, one 15 s passage (`male_ve9qrp_15s`, played from the AIOC) in five 3 s bursts:

| | Normal level | -20 dB | -30 dB |
|---|---|---|---|
| Before | 81 % | 0 % | 0 % |
| Now | 95 % | 70 % | 3 % |
| Now, but from 200 Hz | not run | 51 % | 3 % |

One passage of 37 words, so a few words more or less mean nothing. At -30 dB the mic input's noise is the
limit, not the transmitter: both analog gain stages are already full. The price is hiss: with nothing said for a
few seconds the gain is all the way up and hiss goes out about 13 dB under full output (model).

## How it works

- Mic: REG_18 = saved | 0xF807 is full gain, REG_30 = 0xC1FE turns the mic converter on, REG_34 low nibble 12 puts its 1-bit 6.5 Mbit/s stream on GP0, which is
  MCU PB1. Two free-running DMA channels sample PB1 at 11.3 M/s. A third gives 1-2 dB more but does not fit in RAM.
- DSP (`ssb_live_dsp.h`): complex band-pass 300-2800 Hz, CORDIC, peak gain control, PA-loop planner, phase tracker.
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

## Hiss suppression ahead of the level control (helps on air since the reader fix, one round so far)

`c/k6/mod/ssb_live_dn.h`, built in with `-DSL_DENOISE=1`: 256-point frames every 8 ms, each 62.5 Hz band turned
down by up to 10 dB while it holds only steady noise. The noise level is capped 1 dB above the modelled mic hiss,
so held vowels are not taken for noise. It needs a table made with `--quiet 110 --peak-min 120`.

Eleven clips (ten LibriSpeech readers and `male_ve9qrp_15s`), 405 words, two noise runs each, C code and
fitted PA-loop model, mic noise 111 dB white, faster-whisper base.en. The two runs differ by up to about 5 points:

| | 0 dB | -20 | -25 | -30 | Hiss alone, below full output |
|---|---|---|---|---|---|
| As it was | 88 % | 58 % | 32 % | 11 % | 12.9 dB |
| Only the lower thresholds (6 dB) | 87 % | 59 % | 31 % | 7 % | not run |
| **Suppression, 10 dB, capped, 6 dB lower thresholds** | 88 % | 66 % | 44 % | 17 % | 15.8 dB |
| Suppression, 15 dB, capped, 10 dB lower | 90 % | 62 % | 42 % | 19 % | 15.2 dB |
| Suppression, 15 dB, not capped, 6 dB lower | 87 % | 60 % | 42 % | 15 % | 21.6 dB |
| Suppression, 10 dB, not capped, thresholds as they were | 81 % | 53 % | 38 % | 14 % | not run |
| No transmitter, no suppression, just hiss and the filter | 96 % | 71 % | 50 % | 17 % | |

The row in bold is the best of 14 settings tried, so expect a little less. The gain at -25 dB showed up with every setting.

Cost: 2.6 KB of RAM, 3.1 KB of code (module 7.5 KB instead of 4.3), 24 ms more delay. An instruction count of the
Cortex-M0 code (single-cycle multiply assumed) gives 62 us a slot on average and 95 us at most; a slot is 250 us and the
rest took 120 us at worst on the bench. The mic polling is not in that count. Not checked: the real timing, the module's RAM
limit, and the real hiss level and spectrum, which the cap depends on.

### On the bench K6, dummy load, 446 MHz (Dec 22, evening)

The numbers above are the first version's. On the radio it overran the slot, so it was rewritten for 8 kHz (128-point
frames, 1.6 KB of state then, more with the double output buffer now). The host reads REG_36 back every 16th write,
which takes 80 us more, so the work is done in 24 parts out of 32 slots and skips those slots. Worst slot 223 us of 250,
nothing late in 40 bursts. In the model it does as well as the first: 89 / 64 / 49 / 18 % at 0 / -20 / -25 / -30 dB,
against 88 / 58 / 32 / 11 % without.

On air it does not help. One passage (37 words) in five 2.8 s bursts, two rounds, plain and suppressed alternating,
six decodes each by faster-whisper small.en, and ESTOI against the clean clip:

| | 0 dB | -20 | -25 | -30 |
|---|---|---|---|---|
| Plain (`w28h.h`), words, round 1 / 2 | 90 / 92 % | 66 / 26 % | 9 / 5 % | 0 / 0 % |
| Suppressed (`dn28.h`), words, round 1 / 2 | 88 / 90 % | 26 / 14 % | 0 / 9 % | 2 / 0 % |
| Plain, ESTOI | 0.495 | 0.285 | 0.178 | 0.038 |
| Suppressed, ESTOI | 0.493 | 0.222 | 0.095 | 0.030 |

The same bursts in the model with 31 rms of hiss: 0.577 / 0.396 / 0.309 / 0.205 plain, 0.563 / 0.447 / 0.346 / 0.243
suppressed. The hiss measured with the PA off is 30 to 32 rms from 300 to 2800 Hz (46 in the model). Plain speech on air
fits a model with about 65 rms best, and the pauses do not get quieter with suppression. So more, or less steady, mic noise
while transmitting is the first suspect; it has not been measured. White noise alone does not explain why suppression
is worse than nothing. Leave `SL_DENOISE` off until then.

### Why it did not help, and the fix (same evening)

The table above is void for the suppressed rows: that build had a faulty mic reader. To fit the 7,168 bytes, `GT_SMALL`
had left out the exact division that corrects samples taken late, and a late sample then clicked (the clicks grow with the
comparator's offset; simulated at 2 % they make 78 rms of 34). Read out inside the radio, 34 rms of hiss went in
(300 to 2800 Hz) and 35 to 39 came out. `GT_SMALL` now uses a short series, exact enough up to 0.8 sample late, and
12 and 21 rms came out in two 37 ms readings. The plain build always had the division.

Not the cause: noise from the PA. The mic's whole noise is 91 and 103 rms with the PA on, 96 and 94 with it off.
It rises toward 8 kHz; about 34 rms is in the voice band.

Power jumps (driver code 0x9a) are in the recordings above too: at -20 dB 1 to 29 a burst plain, 0 to 3 suppressed. The
rounds below use tables with 6 dB less PA bias. One round, five bursts each, words by small.en and ESTOI:

| -20 dB | Plain | Suppressed |
|---|---|---|
| Faulty reader (round 3) | 61 %, 0.292 | 19 %, 0.252 |
| **Fixed reader (round 4)** | 50 %, 0.277 | 77 %, 0.313 |

base.en, round 4: 11 % and 71 %. ESTOI was higher with suppression in all five bursts. Round 4 was stopped partway: three
pairs at -25 dB, nothing at normal level, so whether the fixed build leaves normal speech alone on air is not known.
Plain rounds at -20 dB range from 26 to 66 %, so one round is not proof. `SL_DENOISE` stays off by default.
