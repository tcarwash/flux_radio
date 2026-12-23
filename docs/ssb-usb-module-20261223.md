# SSB USB in the normal firmware, 2026-12-23

Follows `ssb-live-mic-20261222.md`, which covers the mic reader, voice filter and level control. This is what changed when
the lab module became one that runs in a normal build, and what the bench showed. Everything here was measured into dummy
loads with an RTL-SDR, unless it says otherwise.

## What there is

- Firmware built with `K6_SSB_TX=1` (`firmware/k6-aura/apply-ssb-tx.py`, off by default) lets a keyed module write the PA
  word, the phase register and the mic converter bit. The PA target is clamped to what factory Low set for that key-up.
- `c/k6/mod/ssb_usb.c` is the module. It is not part of a pack: install it once with `tools/ssb_bench/install.py`.
- PTT in USB mode runs the module from its library slot: 420-450 MHz on both K6s, 144-148 MHz on the 0x4829 only.
  The band lock still applies. Overs are limited to 30 s. The menu entry works too.

| Radio | Tables | 70 cm | 2 m |
|---|---|---|---|
| Bench K6 (0x4829) | `ssb_usb_tables.h` | works, also with the built-in mic | works on the dummy load |
| Orange K6 (0x4819) | `ssb_usb_tables_4819.h` | works, also with the built-in mic | not done: no PA curve |

The amplitude table was measured at 446 MHz and is used for the whole of 70 cm.

## Bugs that shaped it

- **5 kHz jump after about 5 s.** The held FSK packet that carries the phase ran out. Setting REG_72 to 0x0080
  (`SL_FSK_BAUD`) makes it last; a 30 s over stays on frequency. Check frequency over time, not only level.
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
   target alone carries the voice, up to 127, where factory Low is 180.
2. The phase correction still used the code that would have been sent, which jumped the phase by up to 120 degrees within
   each audio cycle. It now uses the code that is sent (`SL_PM`).

Tones over the cable, after both fixes:

| | 70 cm | 2 m |
|---|---|---|
| One tone over everything else | 31 dB | 29 dB |
| Two tones over everything else | 7.4 dB | 6.6 dB |

## Settings sweep

About 35 variants, one transmission each: `docs/evidence/ssb-usb-settings-sweep-20261223.txt`. None is clearly better, so the
defaults stayed.

- `SL_LATE` = 8 is a sharp optimum on 70 cm. One step either way costs 2 to 4 dB with seven tones.
- More PA bias scores about 1 dB better on 70 cm, but the 6 dB cut is what stops the PA's power jumps, heard as a buzz.
- 2 m scores about 5.5 dB with seven tones against 7.8 dB on 70 cm, and no setting moves it. The likely reason is that the PA
  target alone is too slow for the voice's envelope. That is an inference, not a measurement.
- Two-tone intermodulation, roughly 12 dB down, looks like the limit of the method on both bands.
- 30 s overs hold level and frequency on both bands.

Narrowing the voice band to 300-2100 Hz lowered the 3-6 kHz spill from -16.7 to -20.3 dB. It has not been judged with a real
voice, so the tables use 300-2800 Hz.

## Not known

- Power on 2 m, and harmonics or spurs on either band. **Measure both before using an antenna.**
- Frequency is calibrated against one receiver at 446 MHz only.
- PTT by hand on 2 m.
- The code in this branch as merged. The results above are from the same module on a neighbouring branch, with the older hiss
  suppression and mic filter code. The filter gives the same numbers by construction and the module builds, but this exact
  build has not been on a radio.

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

    K6_SSB_TX=1 K6_AURA_RESET_GENERATED=1 python3 tools/k6_pack_build.py base scan designer data \
        --target k6-fd6818b --tx-profile unlocked --output .local/ssb
    K6_PORT=/dev/serial/by-id/... python3 tools/ssb_bench/install.py ssb_usb_tables.h

For the Orange, install `ssb_usb_tables_4819.h`. On this branch only the direct Orange build works, not the 4-pack, which needs
the CardLink branch's `build-fd6818.sh`. Clone the Aura source to `firmware/k6-aura/build/aura-fd6818-port` first:

    K6_SSB_TX=1 K6_SERIAL_TRANSPORT=1 K6_NATIVE_FM=0 sh firmware/k6-aura/build-fd6818.sh

The rest of `tools/ssb_bench` transmits: dummy load only, with an RTL-SDR near it.

    K6_PORT=... bash tools/ssb_bench/sweep.sh 70 "SL_LATE=7" "SL_UP*0.6 SL_DOWN*0.6"
    K6_PORT=... SRC=ssb_pa_dyn.c RG=49 python3 tools/ssb_bench/tx.py 144.25e6 any.wav dyn_144_1.cf32 \
        APCS=68,70,72,74,76,80,84,88,92,96,100,104,108,112,116,120
    python3 tools/ssb_bench/tables_2m.py 3 1 8     # rewrites the 2 m block of ssb_usb_tables.h
    CLIPS=speech.wav python3 tools/ssb_bench/model_sweep.py base: narrow:hi=2100     # PC only
