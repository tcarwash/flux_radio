# TX16N run 03 — waveform controls passed; 333 bit/s payload failed

**Physical capture:** November 23, 2026 PST. TX16N v3 was frozen in
`5771e1b` before this single conducted 433.500 MHz transmission. The
controls and timing qualified, but the user payload did **not**.

The module returned 40 and restored the trusted signed slot-30 executable
with readback verification. Both VFOs returned to 144.390 MHz RX; final
radio state was TX off and idle. Measured PA duration was 1.452953 s. Raw
IQ SHA256:
`e1f8ed53d6dd4ed8221246964b3243bbbb616fb708ffd3f9defd730d6b50660d`.

After restoring the all-one REG08 word following the pilot, the intended
polarity levels became clear: normal mean +656.37 Hz, inverted mean
−566.12 Hz, separation 1222.49 Hz, and repeat spread 0.96%. The DCS023
pilot passed at correlation 0.7553. The known preamble passed at correlation
0.9968 with a fitted 3.000 ms period. Despite those source and timing gates,
the fixed held-out center-window decoder recovered only 20/40 `MUSE!` bits.
The result is not a payload pass.

This isolates the unresolved issue to data-symbol response/decoding at the
333 bit/s target: long controls and preamble establish the source levels and
timing, but the fixed center windows do not recover the selected message.
The next bounded test is a new 40-bit `SLOW!` payload at 200 bit/s, using
the same REG51-only polarity source, 240 ms controls, and training split.
It tests a slower symbol period without refitting this capture or changing
the v3 outcome.

The transaction receipt, raw IQ, and frozen score are archived outside Git
as `tx16n-muse-run03.json`, `tx16n-muse-run03.npy`, and
`tx16n-muse-run03-score-v3.json` under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
