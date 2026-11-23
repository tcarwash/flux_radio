# Flux TX-16F — precommitted non-Golay raw 23-bit DCS serializer RF trial

**Freeze date:** 2026-11-23 PST. **Status:** designed, source-emulated
and synthetic receiver-tested, protocol frozen **before physical TX**.

## Question

TX-16E v2 physically verified two standard DCS codeword and polarity
updates through the B-chip's REG08 23-bit subaudio serializer at a
134.4-bit/s clock. TX-16F asks a strictly stronger question:
**does the RFIC transmit the 23-bit words exactly as written, even when
the words do not satisfy the stock firmware's Golay(23,12) code?**

A successful result would support a low-rate serial
custom-bit-pattern RF actuator. The source repeats each 23-bit
word, however: it does NOT provide sample-by-sample baseband, a
general high-speed bit FIFO or direct RF complex I/Q.

## Independently chosen source data

The stock Rust driver computes DCS Golay in *firmware* before
writing two REG08 12-bit halves. We chose two additional
**non-Golay** words with retained bit11 framing, using a seeded
offline search `default_rng(20261123)` before RF. Neither belongs
to the entire set of 2048 stock Golay possibilities.
Their maximum absolute correlation across cyclic 23-bit rotations
is below 0.31, which makes them easy to distinguish independently.

| ID | Full 23-bit raw word | REG08 low | REG08 high | Golay valid? |
|---|---|---|---|---|
| PILOT standard DCS023 | `0x763813` | `0x0813` | `0x8763` | Yes |
| RAW A | **`0x2EAA77`** | **`0x0A77`** | **`0x82EA`** | No |
| RAW B | **`0x0F4A48`** | **`0x0A48`** | **`0x80F4`** | No |

C source `c/k6/mod/tx16f_raw_dcs23.c` sends four
350-ms states within the *same uninterrupted 433.500-MHz
dummy-loaded transmitter*:
standard DCS023 normal (pilot), RAW A normal, RAW B normal,
RAW A inverted; 60-ms DCS-OFF controls before and after.
The RF PA stays continuously keyed. REG07=0x0AD7 is the
fixed 134.4-bit/s clock, REG51=0x8032 normal/0xA032 inverted.
REG08 gets exact low and flagged high halves.
No native FSK FIFO, PLL frequency retune, MICIN or RF PA
amplitude changes; no automatic retry.

The source is inert by default and only enables RF when
TX16F_BENCH_ENABLE, TX16F_RF_ENABLE, TX16F_FIXTURE_ACK
and TX16F_WATCHDOG_ACK are all 1. Firmware TX lease is
1800 ms. Original slot, VFO and RFIC scalar state
are safeguarded as in the validated TX16E v2 bench.
REG07 and REG08 are *not scalar readback registers*
on the real K6 B-chip and are reclaimed by
core TXOFF/RX initialization. We do not falsely
interpret their 0x0000 readback as rejected writes.

## Frozen RF scorer and falsification gates

`tools/k6_tx16f_raw_dcs_rf_analyze.py` reads saved raw
1,024,000 complex IQ samples/s, estimates actual RF PA rise,
FM-discriminates to 64k, filters 18–360Hz, decimates to 2k,
and tests 23-bit repeating raw templates at exactly 134.4bps.

**Pilot source only** learns the bit order (LSB/MSB)
and FM discriminator sign (+/−), then those conventions
remain frozen on all three heldout raw/polarity states.
Per-state cyclic word-frame phase may be optimized
(0.25-bit grid) for each candidate, since REG08 may
restart its internal serializer. It must not change
clock rate, sign or source bit order after the pilot.

**Positive requires**:
- visible PA-on carrier for at least 1.43 seconds,
  on/off bandpass RMS ratio at least 3×;
- pilot template correlation at least 0.48;
- exactly 3/3 heldout states (RAW A normal,
  RAW B normal, RAW A inverted) recovered with
  correlation ≥0.42 and winning margin ≥0.09
  against **all** wrong word/polarity candidates.

If RF FM exists but heldout raw words do not pass,
verdict must remain `dcs_fm_present_but_raw_bits_unverified`.
If insufficient PA/source RF exists, record
`no_qualified_raw_dcs_fm_transmission`.
A false-positive synthetic repeating pilot,
an RF-noise source, and alternate MSB/LSB/sign
cases are included in tests.

## Safety, provenance, expected artifacts

The compiled, exact RF module is **791 bytes**.
**SHA256 `134b5505851d58d310b88585ea61c3ddc007e8f4f76a83be4e7d361be7896575`.**

Exact RF enabled C wrapper (outside Git):
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16f-raw23-enabled.c`.

Guarded exact-hash bench script:
`tools/k6_tx16f_rf_bench.py`, derived from the proven
TX16E v2 transaction. Prior to run it checks
build `95d6b260d4122287`, chip ID 0x4829,
trusted original slot30 code, idle
RX dual VFOs 144.390 MHz, cable-only API,
RSSI and SDR baseline, the confirmed dummy load
and the active firmware TX watchdog. It saves
original signed module, one 5-second raw RF IQ
capture, receipt and verifies restored slot/VFOs.

Planned unique immutable artifacts in
`~/flux-bench/tx-injection-20261122/tone-oscillator/`:
`tx16f-raw23-run01.npy/.json`,
`slot30-before-tx16f-raw23-run01.k6m`,
`tx16f-raw23-run01-qualify-v1.json`.
Any second capture is an independent separate trial,
not an automatic retry.

Prior physical evidence:
[TX16E DCS codeword/polarity RF](k6-tx16e-dcs-physical-20261122.md),
[TX16E REG07/08 readback anomaly](k6-tx16e-dcs-readback-diagnostic-20261122.md).

## Tests before RF

```sh
PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
  tests/test_k6_tx16f_raw_dcs.py
```

This is not direct arbitrary RF-IQ. Even if the new
serializer accepts all 23-bit patterns, phase/frequency
trajectory must still be recovered from its filtered
low-rate FM waveform and the entire 23-bit word repeats.
