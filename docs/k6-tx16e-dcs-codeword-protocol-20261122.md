# Flux TX-16E — prospective DCS digital codeword/polarity live RF experiment

**Design frozen before RF:** November 23, 2026 (PST).
**Branch:** `research/tx16-subaudio-modulation`.
**Hardware:** actual K6 FD6818B/BK4829 B-chip, 433.500-MHz
dummy-load conducted RF, RTL-SDR recording raw 1.024-MS/s IQ.

## Hypothesis and limits

The B-chip has a **second digital codeword source** using the
subaudio generator at 134.4 bits/s: DCS/CDCSS
Golay(23,12)-encoded 23-bit serial bitstream written as two
12-bit halves to `REG_08` (low then high with bit15 set),
`REG_07=0x0AD7` for 134.4 baud, `REG_51=0x8032`
normal or `0xA032` inverted.

Prior physical TX16A/B/C confirmed B-chip subaudio CTCSS FM.
They did **not** verify the DCS serial words, update semantics,
codeword inversion or live arbitrary bitstream programming.

This first TX16E attempts **two standard Golay-encoded DCS
codes**, rather than arbitrary 23-bit unframed payload.
Even a full positive result proves only on-the-fly DCS
codeword control at 134.4bps; it is not fast SDR I/Q
baseband, arbitrary OOK/QAM or unsupported high-baud FSK.

Source evidence:
`firmware/k6-aura/build/aura-fd6818b-port/src/drivers/fd6818b.rs`
in the B-chip build worktree. Its `dcs_encode` uses
`DCS_GOLAY_POLY=0x0C75`, ORs bit11 `0x0800`,
then outputs low/high DCS halves.
The actual precomputed words are:

| DCS code | 23-bit Golay word | REG_08 low | REG_08 high |
|---|---|---|---|
| 023 octal | `0x763813` | `0x0813` | `0x8763` |
| 025 octal | `0x6B7815` | `0x0815` | `0x86B7` |

## Frozen RF source

One `tx_on(1800)`, 60-ms prep, one RF PA enable,
four 350-ms coded windows bracketed by 60-ms DCS-OFF windows,
constant carrier 433.500 MHz. No rekey while changing
`REG_08` serial code or `REG_51` DCS polarity.

| RF segment | Duration | Source / predicted bitstream |
|---|---:|---|
| OFF0 | 60 ms | `REG_51=0`; negative reference |
| PILOT1 | 350 ms | DCS 023, normal `0x8032` |
| HELDOUT2 | 350 ms | DCS 025, normal |
| HELDOUT3 | 350 ms | DCS 023, inverted `0xA032` |
| HELDOUT4 | 350 ms | DCS 025, inverted |
| OFF5 | 60 ms | DCS off and shutdown guard |

The four source regions each span approximately
47 bits, enough to observe about two repeated 23-bit
codewords, before margin trimming.
The module does not synthesize a GPIO/PWM waveform,
use MICIN, touch the native FSK FIFO or write PLL
frequency or APC controls.

REG_08 is an unusual **two-halfword serial
latch**, not a plain 16-bit scalar register;
a readback of its most recent half does NOT prove
both 12-bit halves were accepted or that the RF
waveform is correct. Accordingly, the source
disables REG_51 and calls TXOFF on all exit paths,
restores the readable scalar REG_07/51/52/70/71
state, and leaves RX initialization to the
running core. Do not falsely claim direct
readback verification of both REG_08 halves.

## Predeclared independent RF discriminator

`tools/k6_tx16e_dcs_rf_analyze.py` is **read-only**
and uses saved raw complex RF IQ. It detects actual
PA rise/fall via RF magnitude, demodulates FM to
64-kS/s instantaneous-frequency audio, filters
18–360 Hz, decimates to 2kS/s, and compares
the bitstream within each programmed DCS region
(excluding 27ms at each boundary to reject
transients) to repeating 23-bit Golay templates.

Because B-chip bit ordering, FM discriminator
sign and codeword frame reset are unknown, it
uses the **PILOT1 state only** to choose one of
two serial bit orders (LSB/MSB) and one of
two discriminator signs. Both are then FROZEN
for heldout states 2/3/4.

The start phase of the 23-bit cycle may change
at each REG_08 halfword update, so the scorer
searches 0..23 bits at fixed 0.25-bit resolution
separately for each candidate. This permits
unknown codeword framing, but NEVER retunes baud,
bit order or modulation sign on heldout.
It scores the intended code/polarity against all
four 023/025 normal/inverted alternatives,
including a codeword with incorrect polarity.

**Full positive:** PA duration ≥1.43s,
DCS-window median FM subaudio band RMS ≥3×
same-capture OFF reference, pilot normalized
Golay bit template correlation ≥0.48, and
**all three heldout** code+polarity states
each match with normalized correlation ≥0.42
and ≥0.09 margin against the best wrong
code/polarity. No post-capture threshold edits.

**Intermediate:** if the DCS FM generator
is detected but the strict decoder fails,
report `dcs_fm_present_but_bitstream_unverified`.
**Negative:** absent DCS FM under the source
settings is `no_qualified_dcs_fm_transmission`.
Neither intermediate nor negative proves there
is no alternate DCS mode; they bound this exact
fixed test.

Synthetic validation before actual RF includes
four bit-order/discriminator sign combinations,
independent word-frame start phases, fixed-code
negative control and pure-noise negative control.
Cortex-M0 emulation verifies exactly four
codeword and polarity states and no other
TX-modulator register intervention.

## RF bench safety and provenance

**Source default is INERT.** RF PA enable requires
all compile-time macros: `TX16E_BENCH_ENABLE=1`,
`TX16E_RF_ENABLE=1`, `TX16E_FIXTURE_ACK=1`,
`TX16E_WATCHDOG_ACK=1`. Fixed source frequency
is 433.500 MHz, single 1.8s TX lease.
The existing occupied-channel, chip ID,
key and watchdog checks remain in place.

Exact RF active module size: **863 bytes**.
SHA256:
`9275d117c800a1b45ecded0837875f9ca4fb626a8b4d66bb272b8ace373282e2`.

Wrapper outside Git:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16e-dcs-enabled.c`.

Guarded host one-shot tool:
`tools/k6_tx16e_rf_bench.py`. It checks exact
compiled hash, known firmware build
`95d6b260d4122287`, signed old slot-30
executable, both VFOs 144.390 MHz idle, RSSI
and SDR preflight, makes one temporary
module transaction, saves 5s IQ and original
module backup, then restores original signed
slot and both VFOs. **No unattended retry**,
main firmware flash, or SPI table erasure.

Planned immutable files:
`tx16e-dcs-run01.npy/.json`,
`tx16e-dcs-run01-qualify-v1.json`,
`slot30-before-tx16e-dcs-run01.k6m`.

Tests (no RF hardware required):

```sh
PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
 tests/test_k6_tx16e_dcs.py
```

**Next:** if verified, test nonstandard raw REG08
23-bit bitstreams and live bit changes (DCS framing
may enforce standard codewords). If inconclusive,
inspect actual RF 134.4bps spectrum and bit
mapping (including inversion/NRZ filter),
then predeclare a new blinded receiver before
another physical experiment.
