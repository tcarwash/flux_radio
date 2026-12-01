# TX-35: physical RX register census and first PA-step pilot preparation

**2026-12-01 — physical receive-only survey completed. TX envelope test
remains BLOCKED.** This complements
[the bench-only host guard](k6-pa-bias-down-guard-20261201.md) and
[TX-35's registered hardware-deferral issue #38](https://github.com/tcarwash/flux_radio/issues/38).
The queue's latest intake still identifies **DEPENDENCY_BLOCKED**;
nothing in the issue or the survey is a transmitter/flash permission.

## Physical register survey: PASS (RX only)

On the K6 currently running build ID `60eda3e2ee518cca`, a 560-byte
native **API2, read-only** RAM module
(`c/k6/mod/pa_preflight_regs.c`) ran one time via the existing
live-serial RAM module interface. The script held the exclusive bench
lock and serial lock; the radio was 446.000 MHz FM, standby idle,
transmitting false. No TX, SPI writes, library install, RF, or MCU flash
were requested. Four compiled-module emulator cases passed beforehand.

Two genuine module reports returned:

~~~text
TX35 RX-only chip=4829 REG19=1041 REG30=BFF1
TX35 RX-only REG36=0022 REG37=9F1F
~~~

The chip ID **0x4829** and original low-nibble **0x1** in REG19 are
therefore **physical RX observations**, not just source-code
assumptions. REG36 **0x0022** is PA-disabled idle, and REG30
**0xBFF1** is the receiver state. The TX register values after entering
the separately built lab firmware are **still unmeasured**; observing
REG19=0x1041 in RX does not establish the TX-state value, RF power,
thermal behavior, or calibrated 446 MHz amplitude response.

The module returned success code **35** and two complete serial
reports. Postflight was verified in the same exclusive session:

- 22 packed original SPI objects, each **byte-identical** to the earlier
  2 MiB reference image; no temporary library slot was installed.
- Calibration sector **byte-identical** to reference; SHA256
  `bf770e495c9ef3ad3fd7ef7244dbff16e7180b814b2c4fa948153336326785a4`.
- Firmware build ID unchanged. Standby idle, FM 446.000 MHz, TX off,
  battery reported 7.53 V. No keying or flash operation occurred.
- Bench lock released after successful verification.

**Preserved local evidence:**
`~/flux-bench/tx35-rx-preflight-20261201/rx-only-result.json`
with source/image SHA256, run serial, raw reports, before/after
verification and radio state. The one-shot host orchestration script
is in the same directory. This evidence is *not* a conducted IQ or
TX response measurement.

## Virtual first step: PASS, emulator ONLY

A separate explicitly emulator-guarded fixture is at
`tests/fixtures/k6_tx35_step_emulator.c`. It cannot compile unless the
test wrapper defines `TX35_VIRTUAL_BOARD_ONLY`. The C module requests
a **650 ms maximum** TX lease under the experimental firmware guard,
asserts PA off, then records **75 ms** with normal on-air PA, requests
REG19 `0x1041 → 0x1040` for **75 ms**, restores `0x1041` and
continues **75 ms**, then de-keys. The host also enforces its own
PA-off and final complete-register restoration. Every programmed delay
uses 2 ms cancellation/power-switch polling. No virtual instruction
enables physical RF.

The compiled ARM firmware running in K6Board accepted exactly one
downward request and restored the original value under PA-on. It then
wrote the original REG19 again **after the PA was off**, independently
of the guest's attempted cleanup. A trace test verifies ordering,
duration, no over-baseline writes, and standby TX-off. This verifies
host policy and bus sequencing, *not* an FD6818B PA transfer curve.

## Offline IQ measurement path

`tools/k6_tx35_step_analyze.py` consumes independently captured
SHA256-verified unsigned-8 interleaved raw IQ, its LO and sample
rate, explicitly declared same-sample-clock measurement windows
(`off_before`, `baseline`, `down`, `restored`, `off_after`).
It finds a real carrier near nominal 446 MHz using a bounded FFT,
refines the residual CFO from separate baseline coherent means,
then estimates normalized RF-amplitude contrast and residual carrier
phase across the three settled periods. Off-state noise controls
and receiver clipping are scored separately. It validates AGC-off,
fixed receiver gain, file length/hash, interval order and size.

Physical-origin input declarations additionally require dummy load,
verified attenuation path, receiver settings, module completion and
postflight; they are still **operator declarations only**, not
independent proof. Output always contains
`physical_rf_independently_verified=false`,
`no_calibrated_absolute_power=true` and
`independent_command_timebase_confirmed=false`.
The first step cannot measure analog rise/fall or frequency response
from settled segments; edge/chirp qualification needs independent
timestamping and later longer captures.

Synthetic tests recovered a deliberately imposed **−6.02 dB**
amplitude step with a 20° carrier phase change, then rejected a wrong
hash, overlapping windows, AGC-on and incomplete physical safety
declarations. **These are synthetic regression values, not actual RF
results.**

## Explicitly blocked physical readiness manifest

`config/k6-tx35-pa-step-proposed.json` records the fixed frequency,
code bounds and duration of the virtual pilot, **but explicitly
records `physical_tx_authorized=false` and
`auto_start_allowed=false`**. The offline, non-executing
`tools/k6_tx35_readiness.py` returns HOLD (exit 2) until its
currently unknown or unverified prerequisites are resolved. It does
not offer an arm, flash, run or transmit action. Even if someone fills
all declarations, it reports only paper completeness, never hardware
permission.

Unresolved physical prerequisites include an approved exclusive
TX-35 RF lease and reviewed manifest, independently verified 50-ohm
dummy load and coupler, actual attenuation and power measurement,
receiver maximum input level, fixed gain and clock alignment,
thermal/duty budget, physical TX register baseline, independent
watchdog/serial-loss review and original firmware recovery plan.
A free `flock` by itself does not satisfy the issue queue's approval
and instrumentation requirements.

The first reviewed physical sample should be one isolated, bounded
downward bias step while the PA is demonstrably on, with raw RF IQ,
a calibrated receiver path, independent TX-off, full state restoration
and complete objective provenance. **No 10–1000 Hz modulation sweep,
AM, USB, or automatic keying is enabled.** Do not run the emulator-only
fixture on physical hardware.

## Reproduce without any RF

~~~sh
python -m pytest -q tests/test_k6_pa_preflight_regs.py \
  tests/test_k6_tx35_step_analyze.py tests/test_k6_tx35_readiness.py

python tools/k6_tx35_readiness.py config/k6-tx35-pa-step-proposed.json
# Expected: list of unresolved prerequisites and exit 2 (HOLD).
~~~

For the compiled virtual TX step only:

~~~sh
K6_SIM_PA_GUARD_IMAGE=/tmp/flux-pa-bias-guard-lab-fixed-20261201/firmware.bin \
  python -m pytest -q \
    tests/test_k6_pa_bias_bench_sim.py::test_virtual_on_air_bias_step_has_bounded_carrier_on_and_exact_order
~~~

The latter firmware path is from the previous offline lab build; it is
**not a flashed image** or a physical radio instruction.
