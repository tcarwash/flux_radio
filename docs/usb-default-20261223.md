# The default USB setup, 2026-12-23

What USB mode does on a K6 with this firmware, and why. It joins the parts of the SSB receive work (PR 49) and of the
transmit ideas (PR 50) that have been shown to work on a radio. The rest stays in those pull requests.

## In

| | Default | Evidence |
|---|---|---|
| Receive filter | Narrow (REG_43 0x4048) in USB and CW, whatever the VFO's W/N setting | Bench K6, FD6818B: audio ends near 3 kHz instead of 5; on a weak carrier 5 dB less hiss above 3.2 kHz |
| Squelch-tail detector | Does not mute USB and CW. It looks for a 55 Hz tone that SSB never carries | From the code; runs on the radio |
| STEP | 10, 50, 100 and 500 Hz added, below 2.5 kHz. 10 kHz after a restart, as before | Simulated radio, set in the menu and tuned with UP and DOWN |
| Transmit | PTT in USB mode sends SSB or nothing, never FM. Needs the `ssb` pack | PR 48: dummy load, and by ear |
| Transmit frequency | Exact, instead of the nearest crystal step (up to 43 Hz off at 446 MHz) | PR 50, dummy load: 432.100 moved 32 Hz, 36 expected |

The receive part is in every K6 pack build; `K6_SSB_RX=0` leaves it out. It takes 48 bytes of flash. The transmit part
comes with the `ssb` pack.

## Not in

| | Why |
|---|---|
| Software USB receiver (`ssb_rx_live.c`, PR 49) | It removes the other sideband, but no speech has been heard through it, and it is a module that takes over the radio |
| Hiss suppression on transmit (`ssb_usb_quiet.c`, PR 50) | Gain within the noise of the model, no real voice tried, and the module loses its menu screen |
| LSB (`SL_LSB=1`, PR 50) | Works, but no way to choose it on the radio |
| Full power on 70 cm (`SL_FULL=1`) | Heavily distorted a real voice |

## The Orange K6 (FD6818, 0x4819)

Same settings, same code. The narrow value is the one its driver already uses for narrow FM. How its USB audio sounds with
it has not been measured. Transmit is 70 cm only, as in PR 48.

## Adding another voice mode

The receive settings follow the VFO's modulation (`rx_ssb()` in the driver), not the pack. For transmit, PTT looks at the
modulation (`tx()` in `apply-ssb-tx.py`) and `ssb_ptt()` runs the library module with that mode's name, under the firmware's
band lock, power and time-out checks. So a mode such as Sotto needs its own modulation entry, its own module name in that
search, and its own pack; USB does not change.

What stands in the way today is flash: a full build with five packs leaves about 1.1 KB of 120 KB.
