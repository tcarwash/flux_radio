# CW: terminal completion acknowledgment and near-carrier spectrum

**2026-12-01, Quansheng K6 FD6818B bench, 446 MHz into operator's dummy load.**

The live CW module completion issue encountered during the earlier dual-SDR
test was a *false host timeout*, not a lost firmware terminal acknowledgment.
The native API-3 **CW KEY** module runs
`ui_tx_end()` → `ui_end()` (in `c/k6/mod/k6ui.h`), which intentionally
retains the radio's final result screen for **up to 15 seconds** before
`k6_main()` returns. The live serial `RUN_EVENT` terminal completion is
emitted *only after* the module has returned. The earlier one-shot harness
specified `run_module(..., timeout=11)`, shorter than the result-screen
hold alone; both final text reports reached the host before the timeout.
The normal `LiveLink.run_module` default is 30 seconds.

A new **one-shot hardware verification** preserved the radio's original
display behavior and changed only the host test's completion deadline to
**35 seconds**. No firmware or system module changes were required.
The same vetted two-dot 20-WPM CW module was installed into temporary SPI
slot 30 after checking all 22 original packed library objects against the
existing 2 MiB SPI snapshot. The desk SDR, fixed manual gain 0 dB, recorded
the fundamental during keying. The resulting terminal completion arrived
and decoded correctly:

~~~text
cw key EE 20wpm rx=446000000
cw sent units=8 ms=789
RUN_EVENT: slot=30 load=2484 returned=true result=8
~~~

A compiled **Cortex-M0 module UI regression** now verifies that the
default end-screen hold is at least 15 seconds and outlasts the old
11-second host timeout; it also verifies TX was already off before the
end-screen hold. Do not interpret an API module's final `say()` line as
a `RUN_EVENT` completion, and never blindly retry a launch after a
timeout. For UI-bearing module tests set an adequate *total module*
deadline including run, end-screen and serial dispatch.

**Restoration verified:** the temporary slot was removed, all original
22 objects byte-equal to snapshot, calibration sector SHA256 unchanged,
the firmware build ID still `60eda3e2ee518cca`, 446 MHz FM VFO restored,
and standby idle with TX off. No radio firmware was flashed. Both desktop
bench and SDR locks were held from staging through restoration.

## Quantitative desk SDR key-click baseline

The validated hardware CW recording is at:

`~/flux-bench/analog-cw-rf-preflight-20261201/cw-ack-35s-20261201/`

Files include `cw-ack-run.json`, `cw-ack-desk.npy`,
`cw-ack-desk.json`, `cw-keyclick-spectrum.json`, and
`cw-ack-postflight.json`. The independently checked raw ADC bytes
have SHA256
`16cb40c3be6e4ba469d1f694caf5525fae8198dba97607461b2744415b14ef50`.

The offline analyzer `tools/k6_cw_keyclicks.py` SHA-checks the recorded
8-bit interleaved IQ and verifies a successful CW terminal result.
It estimates the receive-side carrier center, removes the SDR's apparent
offset, decimates the signal, detects both dot intervals, compares a
**710 ms** keyed segment with an equally long earlier idle segment and
integrates four offset bands around the apparent carrier. It never
accesses a serial cable, SDR or RF chip.

| Offset from apparent carrier | Keyed band versus idle | Raw receiver band versus ±200 Hz carrier | Interpretation |
| --- | ---: | ---: | --- |
| Within ±200 Hz | **39.81 dB** above idle | Reference | Keyed carrier strongly detectable |
| 200–1,000 Hz | **9.83 dB** above idle | **−23.91 dB** | Receiver-resolved near-carrier spectral energy |
| 1–5 kHz | **0.72 dB** above idle | −25.84 dB | **Unresolved**; dominated by receiver background |
| 5–20 kHz | **−0.06 dB** versus idle | −20.93 dB | **Unresolved**; dominated by receiver background |

A background-subtracted near-band ratio was **−24.38 dB** versus
the integrated ±200 Hz receive-side carrier. Values above are uncalibrated
**receiver FFT power ratios**, not harmonic suppression, a conducted
spectral mask, watts, EIRP or regulatory compliance. For the unresolved
bands the analyzer emits `null` instead of inventing a transmitter
out-of-band value.

The same two detected RF dot intervals began approximately **710.8 ms**
and **951.4 ms** after the host module-launch timestamp, lasting
**53.9** and **55.9 ms**, with no receiver ADC clipping.
The prior two-SDR pulse-envelope test had estimated rise times
**0.688–1.875 ms** and fall times **4.5 ms**, but those edges include
the receiver's filters.

The analyzer also calculates the **idealized** 0, 2, 5 and 10 ms
raised-cosine references with identical dot timing. These are
hypothetical ideal baseband signals, **not physical PA response
measurements**. A perfect 5 ms cosine envelope sharply suppresses
the modeled 1–5 kHz sidelobes relative to rectangular keying, but
our physical 1–5 kHz receiver band is below measurement sensitivity.
No specific gain register, bias table or ramp should be enabled from
this comparison alone.

Recompute offline using the pinned capture:

~~~sh
B="$HOME/flux-bench/analog-cw-rf-preflight-20261201/cw-ack-35s-20261201"
python3 tools/k6_cw_keyclicks.py \
  --iq-npy "$B/cw-ack-desk.npy" \
  --meta-json "$B/cw-ack-desk.json" \
  --run-json "$B/cw-ack-run.json"
~~~

The regression suite covers physical-format synthetic IQ, two dot
detection, early terminal ACK guards, corrupted SHA256 rejection,
and the monotonic improvement of ideal smooth envelopes relative
to sharp rectangular edges. The app's 15-second display behavior
is intentionally preserved for operators.

## Next hardware blocker

The amplitude/phase response of the FD6818B low-power PA and its
REG36 driver / APC control remains unqualified. The controlled,
downward-only physical PA response protocol described in
[k6-cw-tx-response-sweep-20261124.md](k6-cw-tx-response-sweep-20261124.md)
is still required before implementing actual timed RF envelope ramps
or microphone-based AM transmitter synthesis. Genuine USB TX
needs independent RF phase/amplitude feasibility analysis. No
AM or USB RF keying was attempted in this test.
