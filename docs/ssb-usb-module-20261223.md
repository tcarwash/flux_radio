# SSB USB in the normal firmware, 2026-12-23

Follows `ssb-live-mic-20261222.md`, which covers the mic reader, voice filter and level control. This is what changed when
the lab module became one that runs in a normal build, and what the bench showed. Everything here was measured into dummy
loads with an RTL-SDR, unless it says otherwise.

## What there is

- The `ssb` feature pack builds and installs all of it. The user guide is [manual/ssb.md](manual/ssb.md).
- The pack sets `K6_SSB_TX=1` (`firmware/k6-aura/apply-ssb-tx.py`, off without it), which lets a keyed module write the PA
  word, the phase register and the mic converter bit. The PA target is clamped to what FM uses at the VFO's power setting.
- `c/k6/mod/ssb_usb.c` is the module. The pack builder picks the tables for the target's chip.
- PTT in USB mode runs the module from its library slot: 420-450 MHz on both K6s, 144-148 MHz on the 0x4829 only.
  Anywhere else it sends nothing. The band lock applies to the whole signal, dial +/- 3 kHz, from the menu too.
  Transmit frequency, power and time-out are the VFO's, and so is the screen. Without a time-out an over ends after 119 s.
- Hiss suppression (`SL_DENOISE`) stays off: on the air it was mixed. The mic is the radio's own.

| Radio | Tables | 70 cm | 2 m |
|---|---|---|---|
| Bench K6 (0x4829) | `ssb_usb_tables.h` | works, also with the built-in mic | works on the dummy load |
| Orange K6 (0x4819) | `ssb_usb_tables_4819.h` | works, also with the built-in mic | not done: no PA curve |

The amplitude table was measured at 446 MHz and is used for the whole of 70 cm.

## Bugs that shaped it

- **5 kHz jump after about 5 s.** The held FSK packet that carries the phase ran out. Setting REG_72 to 0x0020
  (`SL_FSK_BAUD`) makes it last; a 2 minute over stayed within 50 Hz. Check frequency over time, not only level.
- **Carrier in the pauses.** REG_36 = 0x22, the host's PA-off value on the 0x4829, still leaks a carrier about 18 dB
  under the voice. 0x02 does not. The module mutes with it at key-up and after 0.4 s of quiet (`SL_MUTE`, `SL_HANG`).
- **The Orange is the other way round.** The off value of the 0x4819, 0x7F, leaks more than its gated PA puts out, so the PA
  stays on and gated between words there.
- **Tone at key-up.** The host keys with a plain carrier for about 10 ms before a module can mute it. Bit 31 of `tx_on`'s
  time now keys with the PA off. Older firmware reads it as a very long time, clamps it, and keys as before.
- **Mic hiss muting is easy to get wrong.** Muting levels set from audio played over the cable distorted a real voice at
  the built-in mic badly, and were reverted. The current ones come from the built-in mics. On the Orange, in level-control
  units: hiss 110-129, voice peaks 149-159, muting under 139. `SL_SWEEP=1` shows the held mic level on screen.
- **Key-up delay.** About 250 ms shorter than before, mostly by not waiting twice for the mic bias to settle.

## 2 m

The 70 cm table gives almost no output at 144 MHz, and bending it to fit gave mostly hiss: pauses only 8 dB under the voice,
against 25 dB on 70 cm.

1. `c/k6/mod/ssb_pa_dyn.c` sends pseudo-random PA targets and driver codes, and `tools/ssb_bench/pa_fit.py` fits the PA loop's
   model to the recording. At 144.25 MHz the driver codes hardly change the level. So one code (154) goes out and the PA
   target alone carries the voice. The first table went up to 127, where factory Low is 180; see the next section.
2. The phase correction still used the code that would have been sent, which jumped the phase by up to 120 degrees within
   each audio cycle. It now uses the code that is sent (`SL_PM`).

Tones over the cable, after both fixes:

| | 70 cm | 2 m |
|---|---|---|
| One tone over everything else | 31 dB | 29 dB |
| Two tones over everything else | 7.4 dB | 6.6 dB |

## FM's power

The first version peaked far below FM: on 70 cm about 24 dB under the FM carrier. Levels here are from the RTL-SDR near the
dummy load, so they compare signals but say nothing about watts.

**2 m.** Output rises smoothly with the PA target from about 72 to 130 and is flat above that: targets 140, 160, 180 and 250
all give the same FM carrier. A new fit up to 250 (`fit_144.json`, 1.7 dB rms) lets the voice's peaks reach 90 % of FM's
target. They match the FM carrier within 1 dB, and seven tones, spill and the other sideband are as before.

**2 m between words.** With that table a voice at the built-in mic came out as "basically just static" (Tyler, 23 December). In
short pauses the PA target rested at 76, which still sends a carrier only about 22 dB under full output, moved by the mic's
hiss. It now rests at 62, below the bench receiver's noise, the map reaches down to it, and the peaks are clipped a
little (`SL_CLIP` 1536). Played-in speech with added hiss, old against new: pauses 10 and 26 dB under the loud parts, other
sideband 14.6 and 17.2 dB down, spill 14.0 and 16.5 dB down. One over with the real voice and the built-in mic was partly
transcribed, with pauses at the receiver's noise, at least 20 dB under the voice. Quieter speech with this table is not checked.

**70 cm.** The PA is steady for targets up to about 80, which is 15 dB below Low, and from about 150. In between it swings by
itself at some 210 Hz, with every driver code, at 421, 432 and 446 MHz. There is no linear way up. So with `SL_FULL` the
carrier is FM's own, on or off, and only the phase follows the voice.

| 446 MHz, seven tones | Peaks | Average | Tones over the rest | 3-6 kHz spill |
|---|---|---|---|---|
| Amplitude and phase, as before | -47.7 dB | -52 dB | 7.8 dB | -12.7 dB |
| Phase only, FM's carrier | -21.9 dB | -24 dB | 5.0 dB | -15.7 dB |
| FM carrier | -24.5 dB | -24.5 dB | | |

- Farther out the phase-only signal is cleaner, because its level never moves: 20-30 kHz away -52 dB, against -30 dB.
- **It kept itself on in silence.** The mic hears the carrier switch. That passed for voice, switched it again, and so on,
  in some runs and not in others. The carrier now stays on for 40 ms after the voice (`SL_STAY`) and then off for at least
  10 ms (`SL_REST`). Mic level in silence: 142 with the bug, 114-117 without, voice peaks about 154.
- **A real voice came out heavily distorted** with the built-in mic, so `SL_FULL` is off and 70 cm keeps the old low power.
  The cause is not measured. Likely ones are the lost loudness and the transmitter reaching the built-in mic.
- **Readability drops.** Speech recognition on the received audio, three speech files each: all right with the old way. With
  phase only, `SL_STAY` of 15, 40 and 100 ms gave 0, 2 and 2 of 3, with a wrong word here and there. 40 ms is used. One run
  each, so this is a rough guide.
- Cutting the bias by 4 dB instead of 6 gives 3 dB more in the old way, and a slightly better score, but the PA's jumps come
  back now and then.

Not done: the 0x4819, which needs its own measurements and keeps the old low-power way.

## Settings sweep

About 35 variants, one transmission each: `docs/evidence/ssb-usb-settings-sweep-20261223.txt`. None is clearly better, so the
defaults stayed.

- `SL_LATE` = 8 is a sharp optimum on 70 cm. One step either way costs 2 to 4 dB with seven tones.
- More PA bias scores about 1 dB better on 70 cm, but the 6 dB cut is what stops the PA's power jumps, heard as a buzz.
- 2 m scores about 5.5 dB with seven tones against 7.8 dB on 70 cm, and no setting moves it. The likely reason is that the PA
  target alone is too slow for the voice's envelope. That is an inference, not a measurement.
- Two-tone intermodulation, roughly 12 dB down, looks like the limit of the method on both bands.
- 30 s overs hold level and frequency on both bands (2 minutes were checked later, on 70 cm at low power).

Narrowing the voice band to 300-2100 Hz lowered the 3-6 kHz spill from -16.7 to -20.3 dB. It has not been judged with a real
voice, so the tables use 300-2800 Hz.

## Not known

- Power in watts, and harmonics or spurs on either band. **Measure both before using an antenna.**
- Frequency is calibrated against one receiver at 446 MHz only.
- **70 cm background noise, open.** A listener heard "some kind of oscillation in the background" of a real voice at the built-in
  mic. Played-in speech does not show it, and no recording of it exists yet, so the cause is unknown. Next step: record a real
  voice on 446 MHz with the cable unplugged, and look at the pauses. Muting faster between words (`SL_HANG`, fade) made
  pauses 32 instead of 20 dB down, but garbled quieter speech in one test, so it was left out.
- How the new 2 m table sounds to a listener. Only a recording of one short over has been checked.
- The Orange on the air since the VFO change, beyond one short over on 70 cm. It has no 2 m, and its filter setting is not checked.

## Ideas from other projects

Surveyed on 2026-12-22. No project looked at has a cleaner K6 mic path or a proven fix for the PA current loop.

| Idea | From | Fit for the K6 |
|---|---|---|
| Suppress steady mic hiss per band, before level control | [Speex preprocessor](https://android.googlesource.com/platform/external/speex/+/a2133f5/libspeexdsp/preprocess.c) | Built as `SL_DENOISE`, off by default. One good round on air is not proof |
| RF off in pauses, with a hang time | [Hiram](https://github.com/rad950-mode/hiram/blob/6847fb0d4901c955a5369dd0ac9e46ccf0fe1f6c/docs/hiram-user-manual.md), [uSDX](https://github.com/threeme3/usdx/blob/f49d227aff14ce9365f22f9f59e9d8a2b469711f/usdx.ino#L1967), [QMX](https://qrp-labs.com/qmxp/ssbbeta) | Done on the 0x4829 (above) |
| Change the driver code less often, smoother envelope | [blowfang](https://github.com/baitisj/blowfang/blob/68c3c1bf901236c8e9f09b642548bc13b2300454/docs/ssb-course/04-the-envelope.md) | Not tried on 70 cm. Their radio has no K6-style current loop |
| Tune phase and amplitude timing per radio | [QMX](https://qrp-labs.com/qmxp/ssbbeta) | Possible with the bench SDR, most useful for the Orange |
| Steer phase with REG_40 instead of REG_70 | [Hiram](https://github.com/rad950-mode/hiram/blob/6847fb0d4901c955a5369dd0ac9e46ccf0fe1f6c/firmware/src/tasks/radio/afskbk_hiram.rs), [signal chain notes](https://github.com/bastetfurry/bk48x9-knowledge-base/blob/fde5cfff79683a9d14e48fba2f926bbc95beb1fe/docs/signal-chains.md) | A guess: it may shorten the 2 ms phase lag |
| Flatten peaks while staying in band | [blowfang plan](https://github.com/baitisj/blowfang/blob/68c3c1bf901236c8e9f09b642548bc13b2300454/docs/uv5rmini-ssb-next-plan.md), [gr-cessb](https://github.com/drmpeg/gr-cessb) | Cleaner signal, but less readable in their model |

blowfang measured amplitude reaching the air [about 1.75 ms before phase](https://github.com/baitisj/blowfang/commit/43c417f1081bbe16f70b1f0586ff616367b58fcc),
which supports the 2.0 ms found here.

Checked by simulation and not worth doing: a wider REG_43 audio filter at 4,000 updates a second (23.5 against 23.7 dB), and
finer frequency steps (0.2 dB).

Not worth copying: Hiram's mic capture (it uses the RT-950's second radio chip), blowfang's K6 beeper-pin mic (39-41 dB
against 45.5 dB here), uSDX's phase step limit, and the UV-K5 ["SSB TX" firmware](https://github.com/sfotis/uv-k5-firmware-ssbtx),
which only changes FM deviation.

Licences: blowfang and the 101Things Pico transmitter are MIT and Speex is BSD style, so their code can be used with
attribution. Take ideas only, no code, from Hiram and [Ferrite](https://github.com/ferritefw/ferrite) (PolyForm Noncommercial) and
the [SX1280 transmitter](https://github.com/sp8esa/sx1280_qo100_ssb_tx) (CC BY-NC). The licences of uSDX, gr-cessb and the BK48x9
notes were not confirmed.

## Reproduce

    python3 tools/k6.py build base scan designer data ssb --tx-profile fcc --output .local/ssb
    python3 tools/k6.py build base scan designer ssb --target k6-fd6818 --tx-profile fcc --output .local/ssb-orange
    K6_SIM_SSB_PACK=.local/ssb python3 -m pytest tests/test_k6_ssb_ptt_sim.py      # PTT on the simulated radio

The Data pack is not available for the Orange here: its raw FSK support is part of the CardLink work.

`tools/ssb_bench/install.py` puts one test build of the module in slot 29, which PTT then prefers over the pack's copy.
Remove it afterwards. The rest of `tools/ssb_bench` transmits: dummy load only, with an RTL-SDR near it.

    K6_PORT=... bash tools/ssb_bench/sweep.sh 70 "SL_LATE=7" "SL_UP*0.6 SL_DOWN*0.6"
    K6_PORT=... SRC=ssb_pa_dyn.c RG=49 python3 tools/ssb_bench/tx.py 144.25e6 any.wav dyn_144_1.cf32 \
        ONE=154 APCS=...16 targets...
    python3 tools/ssb_bench/tables_2m.py tools/ssb_bench/fit_144.json floor=62 span=31 clip=1536     # rewrites the 2 m block of ssb_usb_tables.h
    CLIPS=speech.wav python3 tools/ssb_bench/model_sweep.py base: narrow:hi=2100     # PC only
