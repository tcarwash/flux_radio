# Flux TX-16K — precommitted 100/143/200bps raw DCS binary-FM payload-rate trial

**Protocol freeze:** November 23, 2026, approximately 06:40 PST.
**Branch:** `research/tx16-subaudio-modulation`.
**Stage:** Cortex-M0 and synthetic IQ receiver passed; **no TX16K physical RF yet**.

## Goal and prior evidence

Prior `TX16H` demonstrated a continuously advancing internal DCS bit clock
with 48-ms raw-word changes, and `TX16J` actually transmitted the literal
ASCII word `RADIO`, two independent 40/40-bit zero-error RF recordings
at 50bps, through REG08 all-zero/all-one raw words with REG51 DCS enabled.

TX16K attempts **120 heldout message bits across three independent rates**:
100bps, 142.857bps, and 200bps. Each tier has a new, fixed five-byte
MSB-first ASCII payload and the *same* control-only receiver. These are
three contiguous message regions inside ONE bounded radio transmission.
The experiment distinguishes a genuine RF BER/result per rate, not just
the module report saying that 120 words were programmed.

REG08 source raw codewords remain `0x000000` for bit 0
(`fd_write(0x08,0x0000);fd_write(0x08,0x8000)`)
and `0x7FFFFF` for bit 1
(`fd_write(0x08,0x0FFF);fd_write(0x08,0x87FF)`).
REG51 = 0x8032 DCS mode/gain50 throughout source.
REG07 = 0x0AD7 134.4bps source clock. A stream of
static all-ones/all-zeros words produces two frequency
deviation levels under the chip's lowpass filtering
regardless of 23bit codeword phase.

The source compensates the **605μs per word**
SPI/source-readback overhead learned on the earlier failed
TX16I recording, *not* from TX16K.
TX16J used that independent compensation to pass at 50bps.
No source clock or threshold is fitted to TX16K's payload.

## Frozen RF timeline

One continuously keyed, PA-on, conducted dummy-load
433.500-MHz carrier, max 1800ms firmware TX lease.
The RFIC is prepared for 60ms after TXON, then
programs the following 1500ms PA-on signal:

| Segment | Source | Nominal TX duration |
|---|---|---:|
| DCS disabled / negative control | REG51=0 | 40ms |
| Pilot | Standard DCS023 `0x763813` | 180ms |
| Control bits | `1/0/1/0`, each 85ms | 340ms |
| Tier 1 | ASCII `HELLO` = `48454c4c4f`, 40 bits at 10ms | 400ms |
| Tier 2 | ASCII `RADIO` = `524144494f`, 40 bits at 7ms | 280ms |
| Tier 3 | ASCII `FLUX!` = `464c555821`, 40 bits at 5ms | 200ms |
| DCS disabled / shutdown guard | REG51=0 | 60ms |

**Fixed software delays** inside the source are
9400/6400/4400 microseconds for the 10/7/5ms tiers.
These represent 600us less than each nominal wall-clock dwell
for the measured register overhead. The source sends
MSB-first payload bytes and does NOT inspect SDR feedback
or adapt between tiers.

All transmitter writes use REG07/08/51 only, plus ordinary
PA on/off API and unchanged scalar-reg restoration;
the native FSK FIFO, PLL frequency words, MICIN and
main MCU firmware are untouched. REG07 and REG08 read back
zero even on accepted writes in the prior actual
B-chip readback diagnostic; their attempted readback
is not treated as a scalar verification requirement.

The default C source is inert; RF-armed code requires
`TX16K_BENCH_ENABLE=1`,
`TX16K_RF_ENABLE=1`,
`TX16K_FIXTURE_ACK=1`,
`TX16K_WATCHDOG_ACK=1`, fixed 433.500-MHz frequency,
B-chip0x4829, no PTT pressed, RSSI channel idle,
and a firmware TX watchdog. Both PA OFF variants may
leak RF via TXON; keep the dummy load attached.

## Frozen RF analysis and criteria

The receiver `tools/k6_tx16k_multirate_binary_analyze.py`
reads raw 1.024-MS/s RTL-SDR complex IQ, physically acquires
the PA rising edge, demodulates FM to 64ks/s and lowpass
filters the resulting instantaneous-frequency trace.

- **Only the standard DCS023 pilot** selects serial
  LSB/MSB bit order and FM discriminator sign.
- **Only four known controls 1/0/1/0** establish the two
  RF FM frequency-deviation levels and their midpoint.
- Subsequent 120 heldout payload bits use FIXED absolute
  10/7/5ms windows at the programmed source schedule.
  There is NO payload-based time offset, clock-rate fit,
  sign inference, threshold training or bit alignment.
- Within bit windows the fixed margins are
  3ms/2ms (10ms), 2ms/1ms (7ms), and
  1.2ms/0.8ms (5ms), avoiding switching transients.
  Bit decision uses the mean FM discriminator value
  versus control-only midpoint.
- Individual bit BER is computed against exact
  known payload bits, but those expected bits never
  enter the decoder's calibration process.

**Source qualifier:** RF PA duration >=1.45s,
pilot correlation >=0.45, control
frequency-deviation separation >=130Hz,
same-control repeat difference <=30%
of control separation.

**Rate qualifier:** each independent tier must pass
all source qualifiers and **zero bit errors in
its own 40-bit payload** to qualify the nominal
rate. No partial-rate tier is silently promoted
and the highest zero-error rate is reported.
A complete result with high BER is a real
negative/inconclusive **for that tier**, not
evidence that the RFIC cannot be operated
at other timings.

No absolute carrier IQ envelope control,
uncoded error-free long transmissions,
high-speed modem robustness, or
emission-mask compliance is implied.
A 40-bit message at 200bps is not
statistically sufficient to claim a
production 200bps modem.

## Artifacts, integrity and verification

Default-inert C source `c/k6/mod/tx16k_multirate_binary.c`.
Exact *armed* module: **1065 bytes**, code SHA256
`754af82ad2fee5858c4163cb22c001ebb73010d47664061d809c51fe64aff2fd`.
External RF wrapper:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16k-multirate-enabled.c`.

Exact-hash-pinned one-shot bench harness:
`tools/k6_tx16k_rf_bench.py`.
It checks expected K6 firmware
`95d6b260d4122287`, module API3+,
trusted signed original slot30 executable,
both RX VFOs idle at 144.390MHz,
dummy-load acknowledgment, channel RSSI and
SDR clipping/occupancy, one TX module transaction,
raw RF IQ recording, and restores original signed
slot and both VFOs with readback verification.
The existing serial-exclusive lock prevents
concurrent modification. **No automatic retry**,
MCU firmware flash, or raw SPI erase.

Frozen offline tests:
`tests/test_k6_tx16k_multirate_binary.py`.
Cortex-M0 exact 120-bit and four controls
REG08 sequence, one PA-on/off and watchdog,
compile-time safety gates, wrong radio/chip
refusal, synthetic zero-error 3-rate positive,
three separate stuck-zero negative-tier tests
and read-only analyzer checks.

Reserved unique raw files outside Git:
`tx16k-multirate-run01.npy/.json`,
`slot30-before-tx16k-multirate-run01.k6m`,
`tx16k-multirate-run01-score-v1.json`;
run02 is an independent new transmission.

Raw IQ files and signed module backups live under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`
and are never overwritten. The original trusted
module executable SHA256 is
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.

Run offline tests without radio:

```sh
PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
 tests/test_k6_tx16k_multirate_binary.py
```
