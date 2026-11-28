# Flux TX-16M — single-register DCS polarity FM source physically verified twice

**Physical date:** 2026-11-23 PST (~07:19–07:21).
**Positive verdict:** `polarity_FM_toggle_through_2p5ms_verified`
in **TWO independent conducted RF captures**.
The physical source, exactly compiled module image, SDR
spectral scorer and acceptance thresholds were frozen in
commit `45c648e` **BEFORE the first RF transmission**.

## Discovery: much faster two-level FM actuator

The K6 B-chip's ordinary DCS generator transmits
an unchanging raw 23-bit **all-one word**
(`REG08=0x0FFF/0x87FF`) at internal 134.4bps,
while **REG51[13]** selects the opposite sign
of the emitted FM deviation:

- `REG51=0x8032` — normal DCS;
- `REG51=0xA032` — inverted DCS.

Unlike TX16K/TX16L's repeated two-halfword
REG08 plus REG51 write/readback per payload bit,
**TX16M changes only one scalar RFIC register
for each new signed-FM symbol**. The real RF
shows stable opposite frequency-deviation levels
and alternating FM spectral components up
to the tested 2.5ms commanded delay.

### Physical measured source response

| Fixed programmed polarity bit dwell | Run01 FM peak | Run02 FM peak | Run01 recovered deviation | Run02 recovered deviation | Qualification |
|---|---:|---:|---:|---:|---|
| 10ms (nominal 50Hz alternating fundamental) | **49.0Hz** | **49.0Hz** | **773.8Hz** | **773.2Hz** | **PASS** |
| 5ms (nominal 100Hz) | **96.0Hz** | **96.0Hz** | **697.6Hz** | **696.0Hz** | **PASS** |
| 2.5ms (nominal 200Hz) | **184.5Hz** | **184.5Hz** | **337.8Hz** | **337.8Hz** | **PASS** |
| 1.25ms (nominal 400Hz) | 300.0Hz search edge | 300.0Hz search edge | 19.0Hz | 19.1Hz | **EXPLORATORY only; attenuated** |

The two separately captured controls establish
REG51 normal−invert frequency difference
of **−1222.53Hz** (run01) and **−1223.88Hz**
(run02). Both satisfy the fixed >=500Hz
separation and repeatability criteria.
The 10ms/5ms/2.5ms signals each exceeded
the precommitted RF deviation amplitudes
and 3–4× control-band spectral references,
by enormous margins.

**Critically:** the 1.25ms stage was
deliberately NOT a criterion for positive
qualification. Its 19Hz measured amplitude
and a peak at the bottom edge of its 300–430Hz
search range do **not** establish usable
800 symbols/s or 1.25ms polarity decisions.

### Per-register software timing determined from actual RF

The free-running hardware and K6 module's
write/keypress overhead extend each
requested polarity hold by a small amount.
From the observed alternating fundamental
and the source's single-state toggling rate:

| Delay requested | Actual RF-implied bit period `1/(2 f_peak)` | Extra overhead |
|---|---:|---:|
| 10.000ms | 10.2041ms | **+204μs** |
| 5.000ms | 5.2083ms | **+208μs** |
| 2.500ms | 2.7100ms | **+210μs** |

This near-constant **~210μs per
polarity transition** is independently
measured on TX16M **before any prospective
new payload TX16N**. A new module may
reduce each bit's source `delay_us`
by ~210μs to approach its intended
effective 3/2.5/2ms wall-clock periods.

These frequency-domain intervals are
measured on alternating source patterns,
not a full asynchronous bitclock recovery
or error-free arbitrary chosen payload.

## Safety, artifacts and independent restoration

Both physical tests ran on the operator-confirmed
433.500MHz dummy load, with actual
BK4829 ID 0x4829, K6 firmware build
`95d6b260d4122287`, SDR complex RF IQ
sampling 1.024MS/s, idle RSSI/SDR preflight,
and one firmware 1800ms watchdog lease
each. Both temporary module executions
returned `tx16m 88 DCS polarity toggles complete`,
result **88/88**, with no firmware flash,
raw SPI erase, TX synth/PLL writes, MICIN,
APC, or native FSK FIFO intervention.

PA-on duration was **1.09831s / 1.09814s**.
The original trusted signed slot30 executable,
code SHA256
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`,
was backed up, replaced and readback-verified
after each transmission. Both VFOs restored
to 144.390MHz RX and TX off.

Source `c/k6/mod/tx16m_polsrc_toggle.c`
is **inert by default** and its exact RF
module is **932 bytes**, compiled SHA256
`5f7ea2482693f44afd4014901cef6caa1cd44d447f6fc256a162cb7bf0fd288c`.
Offline scorer
`tools/k6_tx16m_polsrc_rf_analyze.py`;
safe exact-hash one-shot bench
`tools/k6_tx16m_rf_bench.py`;
Cortex-M0/synthetic/physical regressions
`tests/test_k6_tx16m_polsrc.py`.
[Precommitted protocol](k6-tx16m-polsrc-protocol-20261123.md).

Raw RF artifacts and full hardware receipts are
outside Git under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.

| Raw SDR IQ | Independent SHA256 |
|---|---|
| `tx16m-polsrc-run01.npy` | `80d063760a7260482049d4368695a66f3e4b02a95780714f007b6f19a1752371` |
| `tx16m-polsrc-run02.npy` | `d4534dd6a323ffabcf0a60d8a440eb91f9eef0d0049b5a152319503ecb6b86d4` |

Each run also has `tx16m-polsrc-runNN.json`
full firmware/SDR/restore receipt,
`slot30-before-tx16m-polsrc-runNN.k6m`
signed original module backup, and
`tx16m-polsrc-runNN-score-v1.json`
fixed four-burst spectral analysis
plus raw IQ SHA.

## Next TX16N — actual chosen user-data bits via polarity only

To establish a useful new digital-FM
modem path, freeze a **separate**
one-shot payload module and receiver
that select REG51 normal/inverted
per chosen bit, leaving REG08
static at 0x7FFFFF, with source
`delay_us` independently
compensated by TX16M's **210μs**
overhead estimate.

Promising exact test rates:
**333bps (3ms), 400bps (2.5ms),
500bps (2ms)** with 40-bit new
messages and independent pilot/long
source controls. The receiver must
infer polarity and optional timing
only from known non-payload controls,
and leave every chosen payload bit
entirely held out. A successful
spectrum in TX16M is NOT itself
an error-free payload at any rate.

Ultimately this is FM-domain
frequency-level control, **not**
independent baseband I/Q samples,
calibrated RF power envelope, or
spectral-mask compliance.
