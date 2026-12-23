# SSB transmit ideas, checked, 2026-12-23

A list of ways to improve SSB transmit on the K6, each checked against the code, a PC model of the transmitter and
bench recordings that already existed. The new code was then sent into a dummy load from the bench K6. Nobody has listened to
it yet, and nothing has gone out on an antenna. Follows
[ssb-usb-module-20261223.md](ssb-usb-module-20261223.md).

"Model" runs the module's own C code on recorded speech and tones, then the fitted PA loop of the bench K6 (0x4829). S/D is the
wanted voice over everything else in the voice band. The model scores 2 to 5 dB better than the air on seven tones, so only its
differences count.

## Result

| Idea | Verdict | Evidence |
|---|---|---|
| Exact frequency instead of crystal steps | Works on the radio | Up to 43 Hz of rounding at 446 MHz, 14 Hz at 144 MHz, now under 0.1 Hz by calculation. On the air at 432.100 the voice moved 32 Hz, 36 expected |
| LSB | Works on the radio as `SL_LSB=1`, no menu or mode | Dummy load: 2 m about as clean as USB, 70 cm a little worse (below) |
| Half the filter tables are unused | Done | 192 bytes less |
| Hiss suppression (`SL_DENOISE`) | Fits and keeps up on the radio; needs a real voice | `ssb_usb_quiet.c`: 7075 bytes, was 9332. Worst slot 228 of 250 us, none late. How much it helps depends on how strong the mic's hiss is (below) |
| Level limits 10 dB lower (`SL_DEEPER`) | Only with hiss suppression, or a mic with weak hiss | Model, below |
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
| Hiss suppression, limits as now | 85 % | 42 % | 86 % | 36 % | 26 % |
| 300-2400 Hz | 87 % | 19 % | 88 % | 20 % | 17 % |
| 300-2100 Hz | 86 % | 0 % | 84 % | 17 % | 0 % |
| 2 m peaks at 200/256, 5 slots | | | 86 % | 0 % | 1 % |

- On 70 cm nothing is readable at 8 dB, with 6 % at best.
- Hiss suppression agrees with the one good round on the air on Dec 22 (50 to 77 % at 20 dB down). The real mic's hiss is
  stronger towards 3 kHz than the white noise used here.
- Tones alone pick the wrong winner: the 2 m change that scores best on them ruins quiet speech.

## On the dummy load

Bench K6, nine overs of 7 to 11 s, one per row plus two of quiet speech, recorded with an RTL-SDR next to the radio. In dB: S/D on
seven tones, two tones and one tone, then power 3-6 kHz out and on the wrong side of the carrier, both under the wanted voice.
Single runs, so differences of 1 or 2 dB mean nothing.

| | 1 kHz tone lands at | Seven / two / one tone | 3-6 kHz out | Wrong side |
|---|---|---|---|---|
| 446.000 USB, before | +970 Hz | 7.7 / 9.5 / 29.6 | 13.7 | 20.4 |
| 446.000 USB, now | +980 Hz | 7.8 / 10.2 / 32.4 | 13.8 | 20.6 |
| 446.000 LSB | -1026 Hz | 8.1 / 6.9 / 28.3 | 17.6 | 14.8 |
| 432.100 USB, before | +956 Hz | | | |
| 432.100 USB, now | +924 Hz | | | |
| 144.250 USB, now | +994 Hz | 5.2 / 7.8 / 33.7 | 16.8 | 17.9 |
| 144.250 LSB | -1008 Hz | 5.3 / 8.5 / 30.4 | 16.4 | 18.1 |

- The receiver's own clock is only roughly known, so the change at 432.100 is the result there, not the absolute frequency.
- On 70 cm, LSB is 3 dB worse on two tones and 6 dB worse on the wrong side.
- The code used 96 to 101 us of each 250 us slot, and no slot was late.
- The module of that morning with `SL_DENOISE=1` was refused by the loader for its size.

## Hiss suppression in a module slot

`c/k6/mod/ssb_usb_quiet.c` is the SSB module with hiss suppression and without the menu screen, so it works from PTT in USB
mode only. It is not in any pack. What made it fit: one transform stage serves both directions, the band gains work in place,
the sine table is made at start, two tables became short formulas, and `-Oz`. On a test clip its sound is the old version's to
45 dB or better, and the normal module's transmit commands are unchanged bit for bit. The work of a frame is now in 27 parts
over 32 slots. In 11 to 17 s overs on both bands, every frame was done in time.

**It is not what helps a quiet voice when the hiss is weak.** The level control gives nothing under a mic level of 141 dB full
output. With the hiss assumed until now (113 dB), lowering that limit and the muting limit by 10 dB does as well alone as with
suppression. Model, words right, clean receiver:

| | 70 cm, 0 / -10 / -20 dB | 2 m, 0 / -10 / -20 dB |
|---|---|---|
| Today | 86 / 77 / 0 % | 87 / 79 / 31 % |
| Limits 10 dB lower | 91 / 86 / 62 % | 92 / 82 / 56 % |
| The same with suppression | 91 / 79 / 55 % | 90 / 84 / 55 % |

A quiet voice today also sits close to the carrier that stays on between words: 5 dB over it on 2 m, 10 dB on 70 cm. With the
lower limits it is 17 and 27 dB.

**With strong hiss it turns round.** Notes from the built-in mic put its hiss at about 123 to 128 dB, with the voice at 148 to
153. Model on 2 m with the settings now being tried there (resting target 62, 6 dB clipping), hiss 125 dB, voice peaks 150 dB,
then 6 and 12 dB quieter. Gap: the first pause after speech, under the voice's peaks.

| Full-output / muting limit | Words right | Gap |
|---|---|---|
| 141 / 134 dB, as now | 72 / 50 / 17 % | 19 / 23 / 25 dB |
| 131 / 134 | 77 / 43 / 20 % | 18 / 16 / 17 dB |
| 131 / 124 | 73 / 39 / 7 % | 5 / 2 / 2 dB |
| 131 / 124 with suppression, noise ceiling 60 dB | 82 / 51 / 22 % | 19 / 17 / 19 dB |
| 131 / 134 with suppression, noise ceiling 60 dB | 74 / 48 / 14 % | 22 / 26 / 28 dB |

So the normal module keeps its limits, and `ssb_usb_quiet.c` uses 131 / 124 and a ceiling of 60 dB. With weak
hiss that ceiling costs nothing seen (52 to 53 % against 55 % at -20 dB, 91 % at normal level). The gain with strong hiss is
within the noise of one decode. White noise throughout; the real hiss level at the built-in mic decides which table applies.

## Next

1. Measure the built-in mic's hiss and a real voice there, then try `ssb_usb_quiet.c` against the normal module with that voice.
2. A clock correction per radio.
3. A way to choose LSB on the radio.
