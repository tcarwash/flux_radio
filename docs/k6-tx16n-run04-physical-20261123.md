# TX16N run 04 — 200 bit/s source qualified; decoder phase is one symbol early

**Physical capture:** November 23, 2026 PST. TX16N v4 was frozen in
`1c32b9e` before this single conducted 433.500 MHz transmission. The frozen
v4 decoder reports 17/40 correct, so this capture is **not a qualified
payload pass**.

The module returned 40. The trusted signed slot-30 module was restored and
readback verified; both VFOs returned to 144.390 MHz RX, with TX off and
standby idle. Measured PA duration was 1.581453 s. Raw IQ SHA256:
`51599e90835e14eee6ecad7ba77232365dc43690a48fe84e1e57daaa8a44976c`.

All source gates passed: 1220.35 Hz polarity separation, 0.83% repeated
control spread, 0.7821 DCS023 pilot correlation, and a 0.99975 preamble
correlation with a fitted 5.050 ms period. The fixed v4 decoder produced
bits `0010100110100110001001111010101110010000`; these are exactly a leading
zero followed by the first 39 selected `SLOW!` bits. That exact one-symbol
offset is evidence that the alternating preamble's phase fit chose an
ambiguous phase relative to the polarity learned from the controls.

The next receiver-only correction uses the control-derived polarity when
matching the known preamble. It will be tested under a new frozen v5
protocol and new independent captures. This run remains recorded under its
original v4 score, with no retroactive qualification.

The transaction receipt, IQ, and frozen score are archived outside Git as
`tx16n-slow-run01.json`, `tx16n-slow-run01.npy`, and
`tx16n-slow-run01-score-v4.json` under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
