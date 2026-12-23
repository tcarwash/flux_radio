# SSB transmit ideas, checked, 2026-12-23

A list of ways to improve SSB transmit on the K6, each checked against the code, a PC model of the transmitter and
bench recordings that already existed. **Nothing here has been transmitted yet.** Follows
[ssb-usb-module-20261223.md](ssb-usb-module-20261223.md).

"Model" runs the module's own C code on recorded speech and tones, then the fitted PA loop of the bench K6 (0x4829). S/D is the
wanted voice over everything else in the voice band. The model scores 2 to 5 dB better than the air on seven tones, so only its
differences count.

## Result

| Idea | Verdict | Evidence |
|---|---|---|
| Exact frequency instead of crystal steps | Built, not yet on a radio | Up to 43 Hz of rounding at 446 MHz, 14 Hz at 144 MHz, now under 0.1 Hz |
| LSB | Built as `SL_LSB=1`, no menu or mode | Model: as clean as USB on both bands |
| Half the filter tables are unused | Done | 192 bytes less |
| Hiss suppression (`SL_DENOISE`) | First to try with a real voice | Model, voice 20 dB down: words right 0 to 42 % on 70 cm, 31 to 36 % on 2 m; normal level unchanged |
| Voice band 300-2100 Hz | Cleaner, but only for a loud voice and a strong signal | Model: 3-6 kHz spill 4 dB lower on 2 m, 1.7 dB on 70 cm. 2 m words right 31 to 17 % with a quiet voice, 19 to 0 % with a weak signal |
| 2 m: peaks at 200/256 of FM's target, 5-slot smoothing | Skip | Model: seven tones 7.8 to 10.1 dB, but quiet speech 31 to 0 % and a weak signal 19 to 1 % |
| Fill the driver-code gap, 0x88 to 0x82 | Skip | Model: +0.3 dB |
| 2 m phase against power | Skip | Model: 0.1 dB |
| REG_40 instead of REG_70 | Skip | REG_70 has nothing left to fix but a fixed delay |
| Peak limiting | Only as a loudness trade | Model, 6 dB of clipping: S/D falls 1 dB on both bands |
| PA power jumps at 0x9a / 0xa2 | Needs the bench | Model: no S/D from it, only up to 5 dB more level |
| Orange: 2 m, tighter model, silent pauses | Needs the bench | Not started |
| Harmonics, watts | Needs an attenuator and filters | Not measured |

## What was built

- **Exact frequency.** The voice sits 1200 Hz above the carrier, and the crystal register that lowers the carrier moves it in
  steps of hz / 5200000. `SL_RAMP` turns what is left into a steady advance of the voice's phase, one addition a slot. No
  firmware change is needed, unlike moving the offset into REG_38/39. The clock error of one bench radio (hz / 1300000) is still
  built in, and the Orange was about 170 Hz low with it, so that needs a value per radio. At exactly 446.000 the rounding was
  only 0.8 Hz. At 432.100 it was 36 Hz.
- **LSB.** The list proposed the carrier 1200 Hz above instead of below. The chip's phase can be pushed about 3500 Hz one way
  and 450 Hz the other, so that would need the FSK held on its other symbol. Instead the voice's phase runs backwards, the same
  ramp lifts it by 3100 Hz, and the carrier goes 3100 Hz lower. That is 54 crystal steps at 446 MHz.

## Why the others don't pay

- **What limits the signal.** With a perfect envelope the model's speech goes from 8 to 14 dB on 2 m, and from 10 to 12 dB on
  70 cm. With perfect phase it gains about 1 dB on both. So the envelope on 2 m is the one thing worth work.
- **Driver-code gap.** The list is right about the hole, 12.5 dB wide. Three made-up codes spread across it gained 0.3 dB. The
  firmware also blocks 0x83-0x87.
- **2 m phase against power.** From the recording used for the 2 m fit: the carrier turns 24 degrees over 17 dB, but under 4
  degrees in the top 7 dB, where the power is.
- **REG_70.** In recordings made with known commands, a new frequency is on the air within about 0.25 ms, with no overshoot or
  slow tail. The list expected a filter that blurs fast phase reversals. Its 2 ms is a plain delay and is already corrected.
  Commands decoded from an air recording rebuild the received signal to within 1 dB. This holds for the wide transmit filter
  only: narrow (REG_43 0x4048) turns speech into noise.
- **Cutting the carrier in the voice's nulls** at 70 cm FM power: at most 1 dB, with more splatter.

## Clock spurs

From existing recordings of a 1 kHz tone, power within 150 Hz of each offset, under the tone:

| | 4 kHz | 8 kHz | Receiver floor |
|---|---|---|---|
| 70 cm at FM power (now off) | -50 to -54 dB | -52 to -55 dB | about -56 dB |
| 2 m at FM power | -42 to -45 dB | -43 to -45 dB | about -44 dB |
| 70 cm at the low power in use | -31 dB | -31 dB | about -31 dB |

The last two only say that the spurs are under the receiver's noise.

## Readability

Three recorded speakers, 132 words, through the model with the bench K6's level of mic hiss added as white noise, then a
receiver with its noise 40 or 8 dB under the peak power. Words right by speech recognition (small.en), one decode each, so
differences under about 10 points mean nothing.

| | 70 cm, 40 dB | 70 cm, voice 20 dB down, 40 dB | 2 m, 40 dB | 2 m, voice 20 dB down, 40 dB | 2 m, 8 dB |
|---|---|---|---|---|---|
| Today | 86 % | 0 % | 87 % | 31 % | 19 % |
| Hiss suppression | 85 % | 42 % | 86 % | 36 % | 26 % |
| 300-2400 Hz | 87 % | 19 % | 88 % | 20 % | 17 % |
| 300-2100 Hz | 86 % | 0 % | 84 % | 17 % | 0 % |
| 2 m peaks at 200/256, 5 slots | | | 86 % | 0 % | 1 % |

- On 70 cm nothing is readable at 8 dB, with 6 % at best.
- Hiss suppression agrees with the one good round on the air on Dec 22 (50 to 77 % at 20 dB down). The real mic's hiss is
  stronger towards 3 kHz than the white noise used here.
- Tones alone pick the wrong winner: the 2 m change that scores best on them ruins quiet speech.

## Next

1. Dummy load: LSB on both bands, and frequency at 432.100.
2. Hiss suppression on and off with a real voice at the built-in mic. The current module builds with it (9.3 kB
   instead of 6.5), but its timing has to be checked on the dummy load first: the slot has little time left.
3. A clock correction per radio.
