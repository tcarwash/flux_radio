# Sotto voice on the K6 with the live SSB mic reader (Dec 23, 2026)

Experimental. Mic -> Sotto 1200 encoder -> FDV1 packets -> 4800 baud FSK, now fed by the comparator + timer mic
reader from live SSB instead of the DMA popcount reader that made the November voice noisy.

## Measured on the bench K6 (446.000, dummy load, speech over the cable, picked up by the RTL-SDR)

- Three 8 s overs. Every packet on the air passed its CRC (25 of 25 in each).
- "The Navy attacks the big task force" was transcribed correctly from the decoded audio, also with the input 12 dB lower.
- Decoded level -28 dBFS for the clean clip at gain 256 (the encoder expects about -26). Near-silent input: -48 dBFS.
- The last voice packet and END never went out: stopping the mic put REG_30 back and took the carrier down. Fixed in
  the firmware after that run. The fix passes in the emulator (it never showed the fault) and has NOT been on the radio.
- Not tested: real PTT, the built-in mic, any receiving radio.

## Squeaky, choked voice (heard off air, Dec 23) and its fix

Two causes, neither in the radio link or the player:

- The mic path loses about 10 dB at 100 Hz, 8 dB at 200 Hz and 5 dB at 325 Hz (like one pole at 450 Hz).
- The slim encoder's pitch search then takes a deep voice's first formant for its pitch: 37 % of the voiced frames of
  the test clip came out near 380 Hz instead of 88 Hz. Upstream lists this weak spot in docs/sotto-slim.md.

`voice_fix()` in tools/k6_sotto_module.py patches the pinned encoder for gate builds only; packets are unchanged:
bass lift (+12 dB below 160 Hz), highest pitch 400 Hz, a short lag is marked down when its correlation is gone at its
double, and a stronger pull to the talker's usual pitch.

18 voices on the PC through a model of the mic path, against the full encoder on clean audio:

| | pitch too high | too low | PESQ |
|---|---|---|---|
| before | 4.4 % | 1.5 % | 2.07 |
| after | 1.7 % | 2.1 % | 2.13 |

The test clip itself: 25 % to 6 %. The PTT module is 9972 B, 4 B under the limit. The emulator's packets match the
patched encoder on the PC exactly. NOT yet on the radio, and the built-in mic's tone balance has not been measured.

## Build

    K6_AURA_RESET_GENERATED=1 K6_SOTTO_GP0_GATE=1 sh tools/k6_sotto_voice_repro_build.sh gate
    python tools/sotto_gate_bench/mk.py OUT GAIN BENCH_MS     # BENCH_MS 0 = the PTT module

`tools/sotto_gate_bench/bench.py` does the whole bench session and puts the radio back; `dec.py` turns a recording
into audio; `preflight.py` rehearses it on virtual radios.

## Traps

- This firmware is a lab image without the normal menus. Full menus plus Sotto still don't fit
  (k6-sotto-full-feature-memory-feasibility-20261206.md).
- The module is 9.9 KB, over the 7168 B live install limit, and this firmware can't write the packed library. Install it
  with the everyday firmware's cable session first, then flash.
- Everyday firmware refuses API level 30 modules. It is installed as level 23, and the lab firmware raises level 23 to 30
  when it starts a module.
