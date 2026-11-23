# Flux TX-16M — precommitted single-register DCS polarity-FM bandwidth probe

**Protocol freeze:** November 23, 2026 PST, before any TX16M physical RF.
**Branch:** `research/tx16-subaudio-modulation`.

## Motivation and scope

TX16K physically transmitted chosen binary-FM data at 100/143/200bps.
TX16L found **250bps SPEED correct 40/40 in two prospective
conducted RF captures**, but **333bps K6MOD 9/40 errors** and
**500bps PIXEL 16/40 errors** in the same two captures
plus the exploratory first. Those bit errors were identical
in all recordings, and simple receiver filter and phase shifts
did not recover them.

The TX16K/L source requires **three REG08/51 source register
writes plus one REG51 scalar readback per bit**, with
~605us measured source overhead. The B-chip's
REG51 **DCS invert bit13** was already physically proven
functional at slow ~350ms state transitions in TX16E.

**TX16M isolates a potentially faster independent FM actuator:**
program *once* a constant raw 23-bit all-one DCS word
`0x7FFFFF` via REG08 low `0x0FFF`, high
`0x87FF`; keep DCS baud REG07 `0x0AD7`;
then change only **REG51 between 0x8032 normal
and 0xA032 inverted**, with one register write
per fast source state. Do not assume polarity
can be toggled at every source rate until
physical RF confirms it.

This is a static controls plus alternating
RF **spectral/transition-rate** experiment,
**NOT** any arbitrary user-message payload,
statistical BER, or general RF-IQ claim.

## One guarded RF waveform

One 1800ms firmware TX lease,
one constant PA-on 433.500MHz dummy-load RF signal;
60ms preparation before PA. The RF PA remains
continuously enabled throughout source controls
and every subsequent polarity burst.

| Stage | Source commands | Nominal PA-on duration |
|---|---|---:|
| DCS source off | REG51=0 | 60ms |
| Control 0 | REG51 normal `0x8032` | 160ms |
| Control 1 | REG51 inverted `0xA032` | 160ms |
| Control 2 | REG51 normal | 160ms |
| Control 3 | REG51 inverted | 160ms |
| Burst A | normal/inverted, **12 alternations**, 10ms per bit | 120ms |
| Burst B | normal/inverted, **20 alternations**, 5ms per bit | 100ms |
| Burst C | normal/inverted, **24 alternations**, 2.5ms per bit | 60ms |
| Burst D | normal/inverted, **32 alternations**, 1.25ms per bit | 40ms |
| DCS source off | REG51=0 | 60ms |

Programmed RF PA duration approximately **1.080s**,
within the independent 1800ms lease even with
per-register write/key scanner overhead.
When all stages complete the module returns **88**,
not a bitstream BER success.

Each fast source symbol performs **one** REG51
`fd_write`, with error check, plus one finite
delay/key-up check. It does *not* repeatedly
write the REG08 data halves or request a
register readback **per bit**. A single REG51
readback after each finite burst confirms
the final commanded inverted state.

The source is **inert by default**. RF requires
all explicit TX16M_BENCH_ENABLE, TX16M_RF_ENABLE,
TX16M_FIXTURE_ACK and TX16M_WATCHDOG_ACK flags,
known B-chip ID `0x4829`, target 433.500MHz,
idle channel RSSI/PTT preflight and a 1.8s lease.
REG07/08 are not scalar-readable in DCS
mode on this real chip; TXOFF/core RX
initialization reclaims them. Other
readable scalar RFIC registers are
restored and PA always disabled before TXOFF.
No MCU flash or SPI erasure/PLL/MICIN writes.

## Fixed actual-RF spectral scoring

`tools/k6_tx16m_polsrc_rf_analyze.py` reads raw
1.024MS/s RTL-SDR complex RF IQ, estimates
actual RF PA rise/fall from received RF
magnitude (the original TX16A >.99s PA
plausibility gate applies because this
waveform is >1.03s), then FM-discriminates
to 64ks/s.

The two repeats of normal/inverted 160ms
controls establish:
- signed mean FM separation normal−invert
  of at least **500Hz**;
- repeated equal-polarity controls agree
  within **20%** of the FM separation.

The alternating source bursts are
evaluated by projecting the actual FM
discriminator on **fixed separate frequency
search bands**, broad enough to permit
unknown per-register RF write/key overhead
without searching for unrelated signals:

| Programmed bit delay | Nominal alternating FM fundamental | Frozen search band | Qualification |
|---|---:|---|---|
| 10ms | 50Hz | 44–53Hz | FM amplitude ≥100Hz and ≥4× same-capture static-control band reference |
| 5ms | 100Hz | 89–107Hz | FM amplitude ≥80Hz and ≥4× control reference |
| 2.5ms | 200Hz | 165–215Hz | FM amplitude ≥45Hz and ≥3× reference |
| 1.25ms | 400Hz | 300–430Hz | **Exploratory only**; report amplitude/ratio, not required for positive verdict |

Per burst discard first/last 11/10/7/6ms
respectively to minimize source transition
and inter-burst edge effects.
Control baselines discard 22ms on both ends.
The scorer has NO radio, serial, SPI,
flash or SDR device handles: it only
opens saved RF IQ and creates a unique
JSON report.

**Frozen positive verdict:**
physical PA duration >=1.03s,
both normal/invert control conditions
above, and **ALL** first three
spectral burst thresholds pass.
Otherwise preserve the
`polarity_two_level_FM_verified_but_burst_rate_unproven`
intermediate if controls passed,
or `no_qualified_dcs_polarity_RF`.
A spectral burst pass only demonstrates
that a strong timed binary FM waveform
is transmitted; it is NOT evidence
of arbitrary chosen-message bits,
zero BER, spectral emissions compliance,
or independent complex RF I/Q.

Offline tests `tests/test_k6_tx16m_polsrc.py`
verify exact 88 register toggles,
one PA lease and complete cleanup,
compile-time safety gates, wrong B-chip
and channel refusals, constant REG08
word, synthetic FM spectral positive,
static-polarity negative and
no-alternation negative.

## Frozen source and archives

Source:
`c/k6/mod/tx16m_polsrc_toggle.c`.
Exact armed module **932 bytes**,
SHA256:
`5f7ea2482693f44afd4014901cef6caa1cd44d447f6fc256a162cb7bf0fd288c`.

Outside Git RF-armed wrapper:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16m-polsrc-enabled.c`.
Strict hash-pinned one-shot host:
`tools/k6_tx16m_rf_bench.py`.
Expected firmware build
`95d6b260d4122287`, original trusted
signed slot30 executable SHA256
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`,
both original RX VFOs at 144.390MHz,
exclusive serial, RSSI/SDR occupancy,
dummy-load confirmation, full signed
original module backup and verified
restoration, no automatic RF retry.

Non-overwriting archive names:
`tx16m-polsrc-run01.npy/.json`,
`tx16m-polsrc-run01-score-v1.json`,
`slot30-before-tx16m-polsrc-run01.k6m`
under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
An independently executed second transmission,
if any, uses the run02 suffix.
