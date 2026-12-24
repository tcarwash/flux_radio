# Talking on SSB

Flux can send upper sideband (USB) voice from the radio's own microphone. The K6's radio chip has no SSB
transmitter, so the radio works the signal out itself and steers the chip's phase and power 4,000 times a second.

It is experimental, and on 2 m it goes out at the power FM uses. **Harmonics have not been measured.** Use a dummy load, or put a filter you
trust on the antenna and check the signal first. You need an amateur licence for these bands.

## What works where

| Radio | 70 cm | 2 m |
|---|---|---|
| UV-K6/K61 with the FD6818B (0x4829) | yes | yes |
| UV-K6/K61 with the original FD6818 (0x4819, "Orange") | yes | no, the radio refuses |

It is upper sideband only. Power, as compared on the bench with the radio's own FM carrier:

- **2 m:** the voice's peaks reach the FM carrier of your POWER setting and never pass it.
- **70 cm:** about 25 dB below FM on the FD6818B, and far below FM Low on the original FD6818, whatever POWER says. The
  transmitter cannot hold the levels in between, and full power heavily distorted a real voice.

## Install

SSB is the `ssb` feature pack. Add it to the packs you normally build, on the command line or in the Catalog's
firmware builder:

```sh
python3 tools/k6.py build base scan designer data ssb --tx-profile fcc --output my-pack
python3 tools/k6.py flash-install-pack my-pack --port /dev/ttyUSB0 --yes
```

Choose the TX profile for your country, because the default (`ce`) allows less. The install puts the firmware and the
SSB USB module on the radio together.

For the original FD6818, add `--target k6-fd6818` to **both** commands. The installer cannot see which chip a radio
has, so check first ([how](install.md)). The Catalog builds for the FD6818B only.

If you put SSB USB on the radio by hand before, remove that copy. PTT uses the one in the highest slot.

## Use

1. Tune to a frequency, at least 3 kHz inside the edge of the band and of your band lock.
2. Set the mode to USB. A side key set to MODE steps through FM, AM, USB and CW.
3. Hold PTT and wait about half a second for the green light, then talk. The screen is the same as when you transmit FM,
   but its timer and meter stand still during the over.
4. Let go to listen.

To tune in a voice, set STEP in the menu to 10, 50, 100 or 500 Hz and use UP and DOWN. The radio goes back to 10 kHz
steps when you switch it off. In USB and CW it always listens through its narrow filter, whatever the WIDE or NAR sign
says. It hears the lower sideband as well as the upper one.

It works from the VFO as FM does: your transmit frequency (a repeater offset or reverse counts too), your POWER setting
and your transmit time-out. With the time-out off or longer than that, an over ends by itself after 2 minutes.

You can also start it from the menu, under CATALOG > SSB USB. There you can hold PTT for one over after another,
and any other key leaves. That way uses the frequency on the screen and has a screen of its own.

Speak at a normal distance. The radio evens out the level, but a very quiet voice drowns in the microphone's hiss.
No tone (CTCSS or DCS) goes out with it.

## When it does not transmit

PTT in USB mode sends SSB or nothing. It never falls back to FM.

| Screen | Reason |
|---|---|
| TX PROHIBITED | Not an SSB band on this radio, outside your band lock, or the SSB USB module is not installed. PTT pressed over the cable is refused too |
| Not on this band | Closer than 3 kHz to the band edge, or a band this radio cannot send SSB on |
| Channel busy | From the menu only: something stronger than about -90 dBm is on the frequency. With PTT, your busy lock setting decides, as in FM |
| TX locked here | Transmit is turned off in the settings, or part of the signal would fall outside your band lock |
| Wrong radio chip | The module was built for the other K6. Build with the right `--target` |
| Did not send | The radio stopped the over. Try again; if it stays, reinstall the pack |

## How good is it

Measured on the bench into a dummy load, on the FD6818B:

- Readable speech from the built-in microphone, heard on a TH-D74 on 70 cm. A listener has also reported a
  background noise there, whose cause is not known yet. On 2 m, one short over has been recorded, mostly readable.
- The other sideband is about 20 dB down.
- Splatter: 3 to 6 kHz above your signal it is about 14 to 17 dB down, and below it 19 dB or more. A normal SSB
  transmitter does much better.
- Speech recognition software read played-in speech correctly on both bands.
- Frequency: within about 40 Hz at 446 MHz on the two K6s measured. Another radio can be a few hundred Hz off, its
  crystal's error; `K6_XTAL_TRIM` corrects that when building. It follows the frequency on the screen exactly.
- On the original FD6818 the transmitter stays on, faintly, between words. The FD6818B switches it off.

Not measured: power in watts, and harmonics on either band. How it was made, with the numbers, is in
[the engineering notes](../ssb-usb-module-20261223.md).
