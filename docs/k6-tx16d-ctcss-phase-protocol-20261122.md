# Flux TX-16D — precommitted CTCSS oscillator phase-memory test

**2026-11-22 PST / 2026-11-23 UTC.**
**Stage:** design and test freeze BEFORE physical RF.
**Target:** K6 BK4829/FD6818B B-chip ID 0x4829, confirmed 433.500-MHz
dummy-load conducted TX; existing 1.024-MS/s air-coupled RTL-SDR.

## Which independent hardware control are we testing?

Earlier TX16A established REG_07 CTCSS frequency retuning during keyed RF.
TX16B established dynamic REG_51 gain transfer, and TX16C established
simultaneous 1100-Hz REG_70/71 audio and 100-Hz REG_51/07 subaudio FM.

**TX16D tests whether the CTCSS oscillator advances its internal phase
clock while its RF modulation contribution is disabled** by writing
REG_51=0, without changing REG_07 or rekeying the radio. We compare
three mutually exclusive oscillator hypotheses:

1. **Free-running:** source phase continues clocking through OFF windows;
   reenabled 100-Hz audio-FM phase should predict from earlier ON pilot
   at the *same global sinusoid phase*.
2. **Frozen:** source phase stops while REG_51 disabled, then resumes;
   model subtracts the known total OFF durations from continuous phase.
3. **Reset at each enable:** source always restarts with the same phase
   following each REG_51 ON; model reanchors to the new ON start.

These may constrain a SECOND controllable FM phase trajectory or
discount subaudio gating as a phase reset. They do NOT by themselves
demonstrate independent RF carrier IQ sampling/phase DAC.

## Exact locked source waveform

One TXON and PA-on constant RF transmission, nominally 1.328 s after
initial PA rise, 60 ms pre-PA preparation, max 1800-ms firmware TX
watchdog; no frequency, native-FSK, MICIN, I2S, PLL or REG_70/71 writes.

Source `c/k6/mod/tx16d_ctcss_phase_gate.c`.
CTCSS frequency locked to `REG_07=2064` = 100.0 Hz,
`REG_51=0x9032` when enabled, `REG_51=0` when gated.
The PA remains enabled across every ON/OFF step.

| Source stage | Nominal length | Use |
|---|---:|---|
| ON0 | 210 ms | Pilot: effective frequency |
| OFF0 | 57 ms | Pilot gating |
| ON1 | 167 ms | Pilot phase anchor |
| OFF1 | 73 ms | Holdout gating 1 |
| ON2 | 167 ms | First heldout phase |
| OFF2 | 89 ms | Holdout gating 2 |
| ON3 | 167 ms | Second heldout phase |
| OFF3 | 111 ms | Holdout gating 3 |
| ON4 | 167 ms | Third heldout phase |
| OFF guard | 120 ms | Gate off before dekey |

The four OFF durations have different fractional CTCSS cycles; 167-ms
ON periods likewise deliberately avoid whole cycles. The decoder must
not make a model indistinguishable by accidentally choosing integer
cycle ON/OFF durations. The analyzer uses two pilot ON windows ONLY
to fit effective CTCSS frequency ±3 Hz around 100 and phase anchor.
ON2/3/4 remain entirely held out.

Signal segmentation uses detected actual RF PA onset from the
received complex-IQ magnitude, not the host command time.
Source OFF/ON nominal boundaries allow 17-ms margin at each edge
for analog settling. No timing parameter is fitted to heldout phase.

## Independent predeclared success/negative scoring

Read-only SDR analyzer:
`tools/k6_tx16d_ctcss_phase_analyze.py`.
Convert raw IQ to 64k/s FM-discriminator audio. For each ON window,
least-squares fit sin+cos+DC at **pilot-only** effective tone frequency.
Record amplitude, actual audio phase and residual RMS.
OFF windows measure AC RMS noise/settling.

Reject recordings with median ON sinusoidal deviation less than
120 Hz or less than 5× OFF-window AC RMS. Compare heldout 3
global sinusoid-phase residuals for free-running, frozen or reset
models. A selected model is **qualified** only when its RMS
error is at most **30°** and the nearest competing model is
at least **25° RMS worse**. Otherwise **inconclusive**.
No source gain/frequency is changed post capture.

The phase is inferred from FM-discriminator *audio*, not calibrated
RF carrier phase. A successful free-running result means this
oscillator does not restart on REG_51 gating; not that absolute RF
phase can be commanded.

Three synthetic positive cases and strong negative cross-model
discrimination were passed before RF. Cortex-M0 emulation checks
the exact gate pattern, no other modulator registers, one TX lease,
PA state, original RFIC-register restoration, B-chip/FW guards,
and RF acknowledgment compile checks.

## Fixed physical safety and capture identifiers

The default source is **inert**. RF is enabled only by compiling
with `TX16D_BENCH_ENABLE=1`, `TX16D_RF_ENABLE=1`,
`TX16D_FIXTURE_ACK=1`, `TX16D_WATCHDOG_ACK=1`.
Both PA-on and PA-off variants can leak RF when TXON; dummy load
remains required. The resulting module is held to 433.500 MHz and
1,800-ms maximum key lease.

Fixed source wrapper outside repository:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16d-phase-enabled.c`.

Compiled RF module: **895 bytes**.
SHA256:
`512974a8ab250ea0cca30aa0860b2dc4a3d9b7ed9dbaf0246b17c6eaf6797b27`.

`tools/k6_tx16d_rf_bench.py` performs an exact code SHA check,
expected firmware build `95d6b260d4122287`, signed trusted
original slot30 executable, locked /dev/ttyUSB0, dual VFO
144.390 MHz and RX idle, RSSI & SDR occupancy checks,
no automatic RF retry, then raw 5-s IQ capture, original slot
backup and CRC/signature/readback-verified restore of original
module and both VFOs.

Planned immutable archives:
`tx16d-phase-run01.npy/.json`,
`tx16d-phase-run01-analysis-v1.json`,
`slot30-before-tx16d-phase-run01.k6m`
under
`~/flux-bench/tx-injection-20261122/tone-oscillator/`.

Run tests without hardware:

```sh
PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
 tests/test_k6_tx16d_phase.py
```

## After TX16D

If CTCSS also free-runs during output gating, test **TX16D2**
REG_07 change while disabled (is phase carried, recomputed, or reset?),
then **TX16E** custom DCS source words REG_08 and polarity bit.
No claim about arbitrary complex RF IQ should be promoted without
direct RF-carrier target and heldout EVM tests.
