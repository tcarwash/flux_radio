# TX16N v2 — prospective one-register 40-bit polarity-FM payload

**Protocol frozen after the unqualified v1 capture and before v2 RF.**
The original v1 protocol remains in the repository; v1 evidence is not
re-scored under these v2 settings.

## Single change from v1

TX16N run 01 completed the literal 40-bit source but its four 100 ms
normal/inverted control windows yielded only 24.84 Hz mean separation and
18.38 repeat spread. At the fixed 134.4 bit/s DCS clock, a 23-bit sequence
is about 171 ms long, so the v1 windows did not contain a full cycle. This
v2 protocol lengthens each control to **240 ms** and measures a fixed 200 ms
interior region. This supplies more than one complete source cycle per level.
No payload bits, source rate, symbol timing, preamble, receiver method, or
pass criteria are changed.

The RF-enabled 1081-byte Cortex-M0 module is frozen at SHA256
`b6651933b37a21a92d85e9ceff8ccec186970fa97f03c2d50a83ba12520627eb`.
The one-shot harness refuses a different executable hash. It still uses
only REG51 writes during the 24-symbol preamble and chosen 40-bit `MUSE!`
payload; REG07 remains 0x0AD7 and REG08 remains at the raw all-one word
0x7FFFFF after setup. Per-symbol delay remains 2790 us.

## Fixed timing and thresholds

After 60 ms PA-off setup, the single 433.500 MHz conducted transmission has
40 ms baseline, a 200 ms DCS023 pilot, four 240 ms controls `1,0,1,0`, the
same 24-symbol alternating preamble, the same 40-bit payload, and a 60 ms
tail. Planned PA duration is about 1.45 s under the 1800 ms lease.

Only the controls determine the FM level midpoint and polarity. Only the
known preamble may fit bit period and phase, in the same 2.5–3.7 ms and
±12 ms bounded search. The unchanged protocol criteria require PA duration
at least 0.70 s, pilot correlation at least 0.48, control separation at
least 500 Hz, control repeat spread at most 20%, preamble correlation at
least 0.55, fitted period 2.8–3.6 ms, and exactly 40/40 held-out bits.
Two independent passes are required for the research claim. Any failure is
preserved without changing thresholds or fitting the payload.

The v1 offline detector reused a helper that rejected RF intervals shorter
than 0.99 s, although the frozen v1 minimum was 0.70 s. Before the v1 IQ
was scored, a detector-only correction was frozen to use the declared
0.70 s minimum and the 1.8 s lease ceiling. It does not alter payload
measurements or thresholds. The v1 report and result are preserved under
their original names and in `k6-tx16n-run01-physical-20261123.md`.
