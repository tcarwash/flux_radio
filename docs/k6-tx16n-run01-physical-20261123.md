# TX16N run 01 — RF completed, payload unqualified

**Physical capture:** November 23, 2026 PST. Exact source and v1 receiver
were committed before the single conducted 433.500 MHz transmission in
`7fc558f`. The result is **negative for a qualified payload**.

The B-chip K6 returned `tx16n MUSE! 40bit polarity payload complete` (40),
and the trusted signed slot-30 module plus both VFOs were restored and
readback verified. Final state was TX off, standby idle, and both VFOs at
144.390 MHz. The SDR capture lasted 5.12 s; independently detected PA time
was 0.892156 s. Raw IQ SHA256:
`115f6f8b80eb4c7cf929d430839274b619085a598661acb1f874f12c63403b58`.

The standard DCS023 pilot passed (correlation 0.7533), and the known
alternating preamble correlated at 0.8024 with fitted 2.8 ms symbol period.
However, the four 100 ms normal/inverted controls produced only 24.84 Hz
mean separation and 18.38 control-repeat spread, far below the frozen
500 Hz / 20% criteria. The fixed held-out decoder recovered 20/40 bits and
did not recover `MUSE!`. No message claim is supported.

The v1 controls were shorter than the B-chip's 23-symbol DCS cycle at
134.4 bit/s (about 171 ms), so their phase-dependent means did not establish
stable polarity levels. TX16N v2 lengthens each control to 240 ms so its
fixed measurement window contains more than one complete source cycle. The
payload text, 2790 us source delay, 24-symbol preamble, decoder rules and
zero-error criterion stay as specified in the new v2 protocol, committed
before the next RF capture.

The source was the exact 1081-byte module with SHA256
`7e7cdc8064c23ee1462a516d2f097c3ffaa38f6f754d17998b240203c985a6d2`.
Full one-shot hardware receipt, raw capture and v1 score are archived outside
Git as `tx16n-muse-run01.json`, `tx16n-muse-run01.npy`, and
`tx16n-muse-run01-score-v1.json` under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
