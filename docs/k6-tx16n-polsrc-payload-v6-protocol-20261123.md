# TX16N v6 — 250 bit/s polarity-FM payload

**Protocol frozen before v6 RF.** Two new v5 captures decoded `SLOW!` 40/40
at 200 bit/s. An exploratory re-score of the earlier corrected-source
333 bit/s run using the control-aware phase fit recovered only 28/40 bits.
That 333 bit/s result remains unqualified. TX16N v6 tests the next bounded
rate, 250 bit/s, with a new held-out `FAST!` payload.

## Frozen source

Payload is ASCII `FAST!`, MSB first. The requested per-symbol delay is
**3790 us**; based on the measured ~210 us write/check overhead, the intended
period is 4.0 ms (250 bit/s). The same known 24-symbol `1,0` preamble uses
this dwell. The B-chip registers remain REG07=`0x0AD7` and REG08 restored
after the DCS023 pilot to raw all-one `0x7FFFFF`. The four 240 ms controls
remain `1,0,1,0`; preamble/payload symbols each make one REG51 write.

The exact RF-enabled Cortex-M0 module is **1101 bytes**, SHA256
`4b6fc3962e5053bfd09011d2e0011f4e074469e179d70a5be83a481499b872dd`.
The one-shot harness rejects any other image. It uses a single 1800 ms
watchdog lease, the 433.500 MHz conducted dummy-load path, existing
firmware/chip/channel/SDR checks, full original-module/VFO restoration, and
no automatic retry. Planned PA-on time is about 1.52 s.

## Frozen receiver and criteria

The v5 polarity-aware preamble fit is unchanged: independent controls define
the FM threshold and bit polarity, and only the known preamble fits timing
and phase in a bounded 3.4–4.6 ms / ±12 ms search. Payload bits use fixed
center windows and cannot train or adjust the receiver. Acceptance requires
PA duration ≥0.70 s, pilot correlation ≥0.48, polarity separation ≥500 Hz,
control repeat spread ≤20%, preamble correlation ≥0.55, fitted period
3.8–4.2 ms, and exactly 40/40 held-out bits. A positive rate claim requires
two new independent captures with this exact source, receiver, and criteria.
Neither a pass nor two short samples establishes statistical BER, weak-signal
performance, emissions compliance, or arbitrary RF-IQ synthesis.
