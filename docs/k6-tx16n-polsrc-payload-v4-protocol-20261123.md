# TX16N v4 — 200 bit/s single-register polarity-FM payload

**Protocol frozen before v4 RF**, after run 03 verified the control levels
and 333 bit/s timing but decoded only 20/40 selected `MUSE!` bits.

## Bounded change

Run 03 confirms the one-register source now uses the intended all-one REG08
word, with 1222.49 Hz polarity separation and a 3.000 ms preamble period.
The held-out 333 bit/s payload failed under the frozen midpoint decoder.
This test changes only the selected message and symbol dwell: payload is
ASCII `SLOW!`, MSB first, with 4790 us requested delay. TX16M measured about
210 us of per-symbol write/check overhead, so the target is 5.0 ms (200
bit/s). The known 24-symbol alternating preamble uses this same dwell.

All other TX16N v3 controls remain fixed: REG07=`0x0AD7`; REG08 is restored
to the raw all-one word `0x7FFFFF` after the DCS023 pilot; four 240 ms
normal/inverted controls `1,0,1,0`; and only REG51 changes during preamble
and payload. One 1800 ms lease carries an approximately 1.58 s continuous
433.500 MHz conducted capture, followed by source off and restoration.

Exact RF-enabled 1101-byte module SHA256:
`4f05fe22c96b427b71cf2bf8c261245ec9678721eba702467a308f2aeaec6822`.
The one-shot harness refuses any other code image and retains the previous
chip/firmware/channel/idle checks, original module backup, watchdog, SDR
capture, no-retry behavior, and trusted-module/VFO restoration.

## Fixed receiver and pass rule

The offline scorer continues to derive the two FM levels and threshold from
the four controls, qualify DCS023 separately, and fit timing/phase only from
the known preamble in a bounded 4.4–5.8 ms / ±12 ms search. The payload uses
fixed center windows and cannot tune the receiver. The frozen acceptance
limits remain PA ≥0.70 s, pilot correlation ≥0.48, polarity separation
≥500 Hz, repeat spread ≤20%, preamble correlation ≥0.55, and zero errors in
all 40 held-out bits. The accepted fitted symbol-period range for this
200 bit/s trial is 4.8–5.4 ms. A pass is one observed 40-bit example; a
positive research claim requires an independent second capture with this
same source, settings, and criteria. No statistical BER or arbitrary RF-IQ
claim follows from two examples.
