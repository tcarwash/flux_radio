# Sotto voice on the Orange K6 (FD6818, chip 0x4819), Dec 23, 2026

State: WORKS on the Orange K6 (dummy load, 446.000 MHz, RTL-SDR receiving), 6:00 to 6:23 PM PT.

- 3 recorded-speech overs over the cable (`m8.bin`): 27/27 packets each, words right.
- 2 overs by hand, real PTT, the radio's own mic, cable unplugged (`mptt.bin`, gain 256): 30/30 and 28/28 packets,
  words right, decoded -28 dBFS (the encoder expects about -26).
- FSK tone separation 1790 to 1840 Hz; the bench K6 gives 1960 to 2000. Gain 0x98 could go up about 9 %. Not changed.
- Lab firmware only. Not received on another radio from the Orange yet.
- `session.py` missed the first two hand-keyed overs: it watched 446.000 as the RTL reads it, 31.6 kHz off. Fixed.

    K6_SOTTO_TARGET=fd6818 K6_SOTTO_EMBED=1 K6_AURA_RESET_GENERATED=1 K6_SOTTO_GP0_GATE=1 sh tools/k6_sotto_voice_repro_build.sh orangeemb

- 111,972 B, 14,976 B module memory, 4,128 B stack. It is a lab firmware without the normal menus.
- `K6_SOTTO_EMBED=1` puts the codebook (30,752 B) and search deck (4,182 B) in the image. The Orange has neither in
  SPI: 0x100000 holds something else there (probably the stock voice prompts), and this leaves it alone.
- The mic route uses REG_30 bit 2 only (no REG_47/48), as proven for SSB on this chip.
- FSK gain is 0x98 for the bench chip's 0x95, scaled from a held-FSK deviation of 0.863 times. Measure it on the air.
- Emulator (speech, counted mic, encoder, FSK, decoder), chip 0x4819: 12/12 packets, session complete, codec bits
  exact, TX off afterwards. The bench K6's image still passes too.
- `tools/sotto_gate_bench/preflight_orange.py`: install, boot, run, back to build 37092b9a66457a25, on the Orange's own
  SPI backup. Settings, calibration and other modules unchanged. The module returns -19602 (no interrupt vector in
  that simpler emulator run); the bench K6's returns the same error there and works on the real radio.
- Hardware scripts: `K6_BENCH=orange` before `bench.py` / `session.py`. Files: `~/flux-bench/sotto-orange`
  (`fw.bin`, `m8.bin` = 8 s cable-started over, `mptt.bin` = PTT, `rollback-37092b9a.bin`).

Main at 2f5ac7fd could not build the sotto lab firmware for either K6: the Inbox reply sender was compiled without
Inbox, and the settings trim borrowed the settings twice. Both fixed here.

## Next to the everyday menus (limit 122,880 B, fcc profile, `K6_SOTTO_MODE=1`)

| Orange pack | Bytes | |
|---|---|---|
| base scan designer ssb | 123,684 | 804 over (612 over without the sotto mode) |
| base scan ssb | 117,384 | fits |
| base designer ssb | 109,976 | fits |
| base ssb | 103,668 | fits |

`K6_SOTTO_MODE` is only the VFO mode and PTT launcher. Real sotto transmit also needs the mic, FSK and table services,
and 14,976 B of module memory where the everyday build has 12,800 (k6-sotto-full-feature-memory-feasibility-20261206.md).
