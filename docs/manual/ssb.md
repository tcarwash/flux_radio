# Talking on SSB

Flux can send upper sideband (USB) voice from the radio's own microphone. The K6's radio chip has no SSB
transmitter, so the radio works the signal out itself and steers the chip's phase and power 4,000 times a second.

It is experimental. **Output power and harmonics have not been measured.** Use a dummy load, or put a filter you
trust on the antenna and check the signal first. You need an amateur licence for these bands.

## What works where

| Radio | 70 cm | 2 m |
|---|---|---|
| UV-K6/K61 with the FD6818B (0x4829) | yes | yes |
| UV-K6/K61 with the original FD6818 (0x4819, "Orange") | yes | no, the radio refuses |

It is upper sideband only, and always low power: never above the radio's factory Low setting, whatever POWER says.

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
3. Hold PTT and wait about half a second for the green light, then talk.
4. Let go to listen.

An over ends by itself after 30 seconds. Let go of PTT and press again to go on.

You can also start it from the menu, under CATALOG > SSB USB. There you can hold PTT for one over after another,
and any other key leaves.

Speak at a normal distance. The radio evens out the level, but a very quiet voice drowns in the microphone's hiss.
Your signal goes out on the frequency on the screen, not on a repeater's input, and without a tone.

## When it does not transmit

PTT in USB mode sends SSB or nothing. It never falls back to FM.

| Screen | Reason |
|---|---|
| TX PROHIBITED | Not an SSB band on this radio, outside your band lock, or the SSB USB module is not installed. PTT pressed over the cable is refused too |
| Not on this band | Closer than 3 kHz to the band edge, or a band this radio cannot send SSB on |
| Channel busy | Something stronger than about -90 dBm is on the frequency |
| TX locked here | Transmit is turned off in the settings, or part of the signal would fall outside your band lock |
| Wrong radio chip | The module was built for the other K6. Build with the right `--target` |
| Did not send | The radio stopped the over. Try again; if it stays, reinstall the pack |

## How good is it

Measured on the bench into a dummy load, on the FD6818B:

- Readable speech from the built-in microphone, heard on a TH-D74 on 70 cm. On 2 m, only speech played in over
  the cable has been checked, also readable.
- The other sideband is about 20 dB down.
- Two tones together leave distortion only about 12 dB down, on both bands. That is the limit of this way of making SSB.
  A normal SSB transmitter does much better, so expect some splatter next to your signal: 3 to 6 kHz away it is about
  17 to 20 dB down.
- 2 m is a little rougher than 70 cm.
- Frequency was set against one receiver at 446 MHz. It may be some 100 Hz off, more on 2 m.
- On the original FD6818 the transmitter stays on, faintly, between words. The FD6818B switches it off.

Not measured: output power on 2 m, harmonics on either band. How it was made, with the numbers, is in
[the engineering notes](../ssb-usb-module-20261223.md).
