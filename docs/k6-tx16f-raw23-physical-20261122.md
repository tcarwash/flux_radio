# Flux TX-16F — raw non-Golay 23-bit digital FM patterns physically verified

**Physical date:** 2026-11-23 PST, approximately 04:15–04:17.
**Evidence:** two independently executed, dummy-loaded B-chip K6
433.500-MHz transmitted RF recordings.
**Frozen source, data words and acceptance criterion:**
Git commit `f0d9a2d` BEFORE either physical TX.
**VERDICT: CONFIRMED — 3/3 heldout non-Golay/polarity states in BOTH trials.**

## New modulation capability

The K6 FD6818B/BK4829 chip's REG08 DCS serializer **transmits
arbitrary-programmed 23-bit words even when those words are NOT
valid stock Golay(23,12) DCS codewords**, and it responds to word
and polarity updates during ONE uninterrupted RF transmission.

This is stronger than ordinary CTCSS or valid standard-DCS
selection. The low-rate digital codeword serializer is an independent
RF modulation path at **134.4 bits/s**, using REG07 = 0x0AD7,
REG08 two 12-bit halves per 23-bit word, and REG51 for
source enable/gain/inversion.

The tested source stayed in DCS mode throughout four
350-ms codeword regions, bracketed by 60-ms OFF
controls. There was no TXON/TXOFF rekey, mic input,
native FSK FIFO or PLL frequency register change
between codewords. The PA stayed keyed continuously.

| Source stage | Exact programmed word | Golay validity | Run01 correlation | Run02 correlation |
|---|---|---|---:|---:|
| 023 standard **pilot** | `0x763813` | Valid | 0.758 | 0.776 |
| **RAW A normal** | `0x2EAA77` | **Invalid Golay** | **0.885** | **0.904** |
| **RAW B normal** | `0x0F4A48` | **Invalid Golay** | **0.825** | **0.839** |
| **RAW A inverted** | `0x2EAA77` | **Invalid Golay** | **0.898** | **0.901** |

These two custom 23-bit words were generated with
an independent seeded search `20261123` and
frozen before RF. Both preserve bit11 high but are
**not in the set of all 2048 stock Rust Golay-encoded
source words**. Their max absolute cyclic 23-bit
correlations to the pilot and one another are
0.3024, 0.3024 and 0.2778 respectively.

The read-only complex-RF FM discriminator trained
LSB-first serial bit ordering and sign −1 using
**pilot only**; both runs independently selected
those same conventions. The three heldout windows
then independently selected the correct raw word
and inversion with margin ≥0.334 in run01 and
≥0.361 in run02, far exceeding frozen threshold
0.09. All heldout correlations exceed the fixed
minimum 0.42. The source FM-band ON/OFF ratio
was 3.76× run01 and 13.13× run02
(min required 3×). Both full physical runs
returned `tx16f raw 23-bit n=4 complete`,
module result4/4, and met all frozen RF tests.

This is **not** continuous arbitrary streaming yet:
each RFIC pattern was held ~350ms, so its
23-bit serial waveform repeated about twice.
There is no tested per-word refresh deadline,
FIFO capacity, buffer swap atomicity at high
update rate, cross-word phase continuity or
spectral-mask compliance yet. It is also
NOT a direct complex RF I/Q DAC.

## Actual artifact provenance

Source `c/k6/mod/tx16f_raw_dcs23.c`;
exact RF-enabled module **791 bytes**, compiled SHA256:

`134b5505851d58d310b88585ea61c3ddc007e8f4f76a83be4e7d361be7896575`.

Frozen protocol:
[k6-tx16f-raw23-protocol-20261122.md](k6-tx16f-raw23-protocol-20261122.md).
Offline decoder `tools/k6_tx16f_raw_dcs_rf_analyze.py`,
safe one-shot bench `tools/k6_tx16f_rf_bench.py`,
Unicorn/synthetic/physical regressions
`tests/test_k6_tx16f_raw_dcs.py`.

All physical artifacts archived outside Git:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.

| Raw IQ capture | Verified SHA256 |
|---|---|
| `tx16f-raw23-run01.npy` | `7ee0a0ae891e660f6e2105079ef1d18b3d095641f405afa460cf411bd9668af1` |
| `tx16f-raw23-run02.npy` | `366080c6b2f6cd8b59043d5d32d6df20d5ac5f3c22972b6d6f0343bf66f52efa` |

Each `tx16f-raw23-runNN.json` receipt contains
firmware completion, source verification, RSSI/SDR
preflight, installed and restored slot-30 metadata
and dual-VFO RX restoration. Each trial also saved
`slot30-before-tx16f-raw23-runNN.k6m`
(full signed original module) and
`tx16f-raw23-runNN-qualify-v1.json`
(per-state raw word decode scores and raw IQ digest).
Both restores read back exact original signed
slot30 executable SHA256:
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.
Both VFOs returned to 144.390 MHz and TX off,
without any main MCU firmware flashing or raw SPI erase.

## Next test TX-16G: live raw-word streaming

REG08 raw pattern writes succeed, but the silicon may
latch new halves only at the 23-bit codeword boundary
or restart the sequence with each high-half write.
At 134.4bit/s, one 23-bit frame is ~171ms. The
current 350ms holds cannot distinguish these.
Freeze and transmit a sequence of source-selected
raw words at **e.g. 175ms, 100ms, 45ms** dwell
including a known pilot and heldout, with actual
SDR bit alignment and error scoring. Establish:
- Minimum reliable word-update interval;
- Does the B-chip only transition on 23-bit boundaries?
- Does high-half update reset the bit clock?
- Are whole raw 23-bit sequences reproducible when
  words change before their complete serial output?
- Can continuous useful payload bits be encoded
  across update boundaries without RF phase breaks?
- Does DCS polarity and REG51 gain coexist with
  the other ordinary REG70 tone source?

Do not use the TX16F result to claim arbitrary
continuous bits or more than the physical 134.4bps
DCS source clock. True independent RF-IQ remains
unsupported absent a new hardware sample ingress.
