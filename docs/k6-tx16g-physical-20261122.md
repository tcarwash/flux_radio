# Flux TX16G — 105-ms raw DCS word changes physically verified, 48-ms ambiguous

**Physical date:** November 23, 2026 PST.
**Status: POSITIVE at 105ms under frozen qualification, twice.**
**Exact source and offline scorer frozen in commit `6162299`
BEFORE first RF.** The 48ms region remains **exploratory and
NOT proven** in both real recordings.

## Research question

TX16F had already demonstrated two non-Golay raw 23-bit
source words on physical RF under 350-ms held periods.
TX16G keeps the RF keyed, REG07 at fixed 134.4bps, and
changes the REG08 pair of 12-bit halves at three speeds
to investigate whether the data-word update response is
faster than one complete 23-bit frame (~171ms).

Both actual K6 B-chip RF transmissions completed eleven
programmed states while the RF PA remained continuously
enabled on the confirmed 433.500-MHz dummy load.
No MCU firmware, calibration, PLL or native-FSK changes.

## Receiver results

Read-only RTL-SDR IQ is demodulated to the FM-discriminator
134.4bps waveform. Only the first 240-ms *standard 023 pilot*
learns the bit order and sign. Each heldout update gets
one unknown cyclic 23-bit framing phase search, but cannot
change serial bitrate, sign, or ordering.

| Source word dwell | Run01 | Run02 | Frozen interpretation |
|---|---:|---:|---|
| 240ms standard 023 pilot | passes | passes | Calibrates LSB-first / negative sign |
| 220ms RAW A and B | **2/2** | **2/2** | Two full/near-full-frame words verified |
| 105ms alternating RAW A/B four times | **4/4** | **4/4** | **All four partial-frame word identities verified** |
| 48ms alternating RAW A/B four times | 1/4 | 1/4 | Exploratory, **not** qualified / unsupported as reliable full-word classification |

Run01 normalized RF correlations at 105ms:
RAW A **0.938**, RAW B **0.872**,
RAW A **0.930**, RAW B **0.733**.
Run02: **0.935**, **0.864**, **0.912**, **0.718**.
Each was the strongest candidate with margin
at least 0.242. The frozen acceptance requirement
was at least 3/4 partial-window correct with
correlation >=0.32 and margin >=0.05,
plus 2/2 full words, pilot ≥0.48 and
same-capture RF/source ON/OFF strength ≥3x.
**Both runs passed every fixed 105ms gate**.

In each 48-ms window only ~6.45 bits can emit,
less than one-third of a 23-bit word. The
unknown framing phase makes otherwise high
short-excerpt correlations ambiguous: the fixed
scorer picked the wrong pilot word in 3/4
short windows in both physical captures.
Those are NOT acceptable evidence for
48ms full-word control. The actual
sub-frame RF bit transitions may still be
observable with a different bit-clock model
and training, but that requires a distinct
precommitted experiment. Do NOT relabel
the failed 48ms classification as a pass.

**Interpretation:** REG08 programming can
produce identifiable new source patterns in
105ms even though a complete 23-bit frame
takes ~171ms. This **does not** prove
continuous unframed bitstream output,
payload concatenation without gaps, exact
bit-edge deterministic latency, or arbitrary
complex RF I/Q. The physical receiver
only confirms code identity within a short
portion of a periodic 134.4bps source.

## Provenance and hardware restoration

The exact source `c/k6/mod/tx16g_dynamic_raw23.c`
compiled to **912 bytes**, SHA256:
`f136f6391ea7decd31fb485453bbffb6ce04a6e7d7b3eb217f82a54132c58497`.
Guarded one-shot host harness:
`tools/k6_tx16g_rf_bench.py`.
Frozen offline scorer:
`tools/k6_tx16g_dynamic_raw23_analyze.py`.
Emulator/synthetic/physical tests:
`tests/test_k6_tx16g_dynamic_raw23.py`.
[Precommitted full protocol](k6-tx16g-dynamic-raw23-protocol-20261122.md).

Both transmitted RF captures are saved in the outside-Git
archive:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.

| Raw complex RF capture | SHA256 |
|---|---|
| `tx16g-dynamic-run01.npy` | `09dde6e387a5e1606f22615c378e721d3f8e0b85a4b5d192f72f88c731fa0eff` |
| `tx16g-dynamic-run02.npy` | `006685ac7925e02bb7483565620f37c713b625faa515b14bed4bb1a45347e62e` |

For each run:
`tx16g-dynamic-runNN.json` full firmware/SDR,
register transaction and restored original module/VFO
receipt; `slot30-before-tx16g-dynamic-runNN.k6m`
original signed module backup; and
`tx16g-dynamic-runNN-score-v1.json`
per-window RF signal and source scorer plus raw IQ
SHA. Both firmware executions returned
`tx16g dynamic raw23 n=11 complete`, result 11/11.
Both restored the original trusted slot30 executable,
SHA256
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`,
and both original RX VFOs 144.390MHz.
No firmware flash or raw SPI erase.

## Next experiment vector: TX16H

Rather than just decreasing hold times again,
test serial **bit-clock/latch alignment** of REG08.
One source design could use pilot-only measured
timing, then a heldout 2-symbol A→B switch
at 130/150/170/200ms dwell to distinguish:
- next-bit immediate update versus
  wait-for-codeword-boundary latch;
- serializer clock phase reset versus free-run;
- mixed bit sequences at sub-frame
  update rates;
- source audio conditioning and
  shaping latency.

Evidence must include raw SDR FM-discriminator
bit timing and a model trained only on pilot
transitions, frozen on prospective heldout
patterns. A 105-ms recognizably changed
word is useful but is NOT continuous arbitrary
bitstream throughput.
