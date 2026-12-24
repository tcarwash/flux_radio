# SSB frequency on the K6s, Dec 23 2026

Measured on dummy loads with an RTL-SDR, a 1000 Hz tone into the mic jack, and local TV stations' pilot carriers
as the frequency reference, read before and after each over. Errors below are to true frequency at 446 MHz,
good to about 30 Hz. Before:

| Radio | Crystal, as FM and receive use it | USB transmit |
|---|---|---|
| Bench K6 (0x4829) | 160 Hz high | 185 Hz low |
| Orange K6 (0x4819) | 40 Hz low | 380 Hz low |

`ssb_usb.c` took hz / 1300000 (343 Hz) off for a bench K6 that seemed high against a TH-D74. Neither radio is that far
off, so the module no longer corrects the crystal. `K6_XTAL_TRIM` (tenths of a ppm, build option, no flash) does it in
the firmware, for receive and every mode: -4 for the bench K6, none for the Orange.

After: the bench K6 is 28 Hz low at 446 and 441 MHz and 36 Hz high at 144.25, the Orange 41 Hz low at 446. A 1000 Hz tone
sent from one K6 comes out of the other at 1025 Hz (bench to Orange) and 1002 Hz (Orange to bench).

The Orange also put a tone out for 0.15 s before the voice, 21 dB under it, and a 5 ms pop at the end, 7 dB over it. Both
were the PA's off value, 0x7f, which leaks. It mutes with the lowest gated word now, and neither shows.

Trap: an RTL-SDR tunes in 220 Hz steps (110 Hz below about 440 MHz) and rounds down without saying so, so two
tunings can disagree by that much. The scripts in `~/flux-bench/ssb-freq-20261223` (`one.py`, `cal.py`) take it out.
