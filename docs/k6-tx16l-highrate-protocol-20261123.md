# Flux TX-16L — predeclared 250/333/500bps raw-DCS binary-FM rate limit

**Frozen before physical RF**, November 23, 2026 ~06:50 PST.
**Status:** source compiled, 16 Cortex-M0 and synthetic RF tests passed;
two actual RF capture tests pending.

## Purpose and background

Physical TX16K transmitted three independent 40-bit ASCII messages
`HELLO` at 100bps, `RADIO` at 142.857bps and `FLUX!` at 200bps,
with **0/120 payload bit errors in each of two separate conducted captures**.
This establishes real selectable-bit binary FM but not the maximum usable
REG08 programming rate or the analogue bandwidth of the DCS modulator.

TX16L tests **three NEW independent 40-bit ASCII payloads** at
250, 333.333 and 500bps, without fitting bit timing, receiver
threshold, FM polarity or samples against any of the new messages.

The hardware source is still the BK4829/FD6818B `REG_08` DCS
raw word entry:
0 -> word `0x000000` (REG08 0x0000/0x8000),
1 -> word `0x7FFFFF` (REG08 0x0FFF/0x87FF).
Control REG51=0x8032 produces low-frequency FM deviation;
REG07=0x0AD7 is the ordinary 134.4bits/s internal DCS bit clock.
The dynamically written all-zero/all-one words produce two
measurably different mean FM frequency levels regardless
of the sequencer's 23-bit phase.

## Fixed hardware waveform

One transmitter key / 1800ms independent firmware lease,
constant RF PA at 433.500 MHz on operator-confirmed dummy load.
Preparation 60ms before RF PA; total programmed RF PA
~980ms, within the 1.8s watchdog. No TX PLL frequency,
native FSK FIFO, MICIN, main MCU flash or calibration writes.

| Stage | Program | Duration |
|---|---|---:|
| DCS disabled / negative control | REG51=0 | 40ms |
| Pilot | Standard DCS 023, raw `0x763813` | 180ms |
| Controls (no message data) | 1/0/1/0, 85ms each | 340ms |
| Tier 1 | ASCII `SPEED`, `5350454544`, 40 bits | 4ms/bit, 250bps |
| Tier 2 | ASCII `K6MOD`, `4b364d4f44`, 40 bits | 3ms/bit, 333.333bps |
| Tier 3 | ASCII `PIXEL`, `504958454c`, 40 bits | 2ms/bit, 500bps |
| DCS disabled / TX shutdown guard | REG51=0 | 60ms |

The on-module per-bit delays are exactly **3400/2400/1400µs**.
These anticipate ~600µs per source-bit SPI/write/readback overhead,
derived from a *previous* TX16I physical recording (and
prospectively validated by TX16J/K), not from new TX16L
data. The source does not learn from the SDR or adapt
time periods. Every one of the 120 bits is programmed,
with module completion result 120 expected.

The C module `c/k6/mod/tx16l_binary_highrate.c`
is **inert by default** and requires explicit
TX16L_BENCH_ENABLE, TX16L_RF_ENABLE,
TX16L_FIXTURE_ACK, TX16L_WATCHDOG_ACK,
B-chip 0x4829, 433.500MHz dummy-loaded fixture,
idle channel/PTT check and 1.8s lease. The module
returns PA off, disables DCS, verifies readable
scalar RFIC registers, and calls TXOFF. Banked
REG07/08 are handed back to the core RX setup.

## Precommitted RF scoring

`tools/k6_tx16l_binary_highrate_analyze.py` reads
the raw IQ capture; it estimates PA rise from actual
RF magnitude, FM-discriminates at 64k/s and
applies the same fixed **260Hz low-pass filter**
used on the prior TX16K RF traces.

The first standard DCS023 pilot is the only data
used to identify serial bit ordering and FM
discriminator sign. The four known 1/0/1/0
control windows alone determine the two FM
levels, separation and threshold. The payload
bytes, codeword transitions and expected bit
values play NO part in receiver calibration.

Every payload bit is sampled at its source
**nominal** wall-clock start with these
fixed start/end discard margins:

| Tier | Bit period | Start margin | End margin |
|---|---:|---:|---:|
| SPEED | 4ms | 0.8ms | 0.6ms |
| K6MOD | 3ms | 0.55ms | 0.45ms |
| PIXEL | 2ms | 0.35ms | 0.25ms |

Physical source qualification:
- RF PA-on >=**0.94s**;
- standard 023 DCS pilot normalized correlation >=**0.45**;
- control-only 0-vs-1 source FM level separation >=**130Hz**;
- repeated controls' deviation discrepancy <=**30%** of separation.

**Each rate earns an independent positive verdict
only if all 40 heldout bits are correct**, plus all
source qualifiers. The reported upper-rate
is the highest tier with exact message recovery,
or zero if all fail. A lower-rate success
does not rescue an incorrect higher-rate bit.
Do not loosen any criteria after RF.

Critically, even if 500bps works once,
that is not statistical BER/sensitivity
qualification, general robust modem operation,
emissions-mask compliance, independent
carrier amplitude, arbitrary RF baseband IQ,
or an RF DAC. The 260Hz filtered FM level
may be too slow to preserve 2ms symbols;
that failure is a valid outcome.

## Frozen artifacts and restoration

RF-armed source module size **1059 bytes**,
SHA256
`93895ba4ee7ca4369e166e020b31b26c08123edfa82722992a2e8a6293c20add`.

RF wrapper outside Git:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16l-highrate-enabled.c`.

One-shot strict hash and backup harness:
`tools/k6_tx16l_rf_bench.py`;
source emulator/synthetic tests:
`tests/test_k6_tx16l_binary_highrate.py`.

Before actual TX the host verifies exact code hash,
firmware build `95d6b260d4122287`, B-chip0x4829,
module API3+, signed original slot30 executable
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`,
idle RX at both original 144.390MHz VFOs,
RSSI, SDR occupancy/ADC saturation and
the dummy-load acknowledgment. The run makes one
temporary module transmission, saves real SDR
IQ, restores signed original slot and VFOs
with readback and no automatic retry.

Non-overwriting RF captures reserved under the
external archive
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`:

- `tx16l-highrate-run01.npy/.json`
- `slot30-before-tx16l-highrate-run01.k6m`
- `tx16l-highrate-run01-score-v1.json`

An independent second transmission, if performed,
uses run02 filenames. Raw SDR RF IQ hashes,
per-bit decisions and original radio restoration
receipts are preserved even if one or every
higher-rate tier fails.
