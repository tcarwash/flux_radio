# TX16N — prospective one-register 40-bit polarity-FM payload

**Protocol frozen:** November 23, 2026, before RF. Branch `research/tx16-subaudio-modulation`.

## Question

TX16M showed that REG51 polarity changes make a recognizable FM waveform at
commanded 2.5 ms intervals (about 2.710 ms measured). TX16N asks whether that
single-register source can carry a chosen 40-bit user message. This is one
fixed-rate test at a nominal 333 bit/s, with no exploratory rate sweep.

REG07 stays at 0x0AD7. REG08 is set once to the all-one raw DCS word
0x7FFFFF, then remains constant. Each 1 symbol selects REG51=0x8032; each 0
selects REG51=0xA032. The exact chosen payload is the ASCII string `MUSE!`,
MSB first. Source delay is 2790 us per symbol; the TX16M measured ~210 us
write/check overhead predicts an effective 3.0 ms period. This prediction is
not measurement; the known preamble supplies an independent period estimate.

## One guarded transmission

One continuous 433.500 MHz conducted dummy-load transmission, under the
existing 1800 ms module watchdog. The default module is inert. The exact
sequence is: 60 ms source setup with PA off; 40 ms RF baseline; a 200 ms
standard DCS023 pilot; four 100 ms normal/inverted controls `1,0,1,0`; a
24-symbol alternating `1,0` preamble at the same 2790 us setting; the 40
chosen `MUSE!` symbols at that setting; source off and a 60 ms tail. No MCU
firmware flash, raw SPI erase, PLL write, MICIN path, or native FSK FIFO.
The one-shot harness must back up slot 30, validate firmware/chip/channel and
idle SDR/RSSI, use the exact frozen module hash, capture raw IQ, and restore
the trusted signed module and both VFOs on every exit. No automatic retry.

Exact RF-enabled Cortex-M0 module image: **1081 bytes**, SHA256
`7e7cdc8064c23ee1462a516d2f097c3ffaa38f6f754d17998b240203c985a6d2`.
The host harness refuses any image with a different executable hash.

## Frozen receiver and qualification

The offline-only decoder reads the raw complex SDR IQ, measures the received
PA interval, and FM-discriminates to 64 ks/s. The DCS023 pilot qualifies the
source independently. Only the four long controls determine bit polarity,
two level means, and midpoint. Only the known 24-symbol preamble may fit
symbol period and phase; its search is bounded to 2.5–3.7 ms and ±12 ms around
the scheduled preamble. The 40 payload bits use the preamble-derived period
and phase with fixed center windows. No payload bit may tune timing, polarity,
threshold, or filtering. The report records all decisions, pilot score,
control levels, fitted preamble timing, IQ hash, and each error.

Each physical capture qualifies only if the captured PA duration is at least
0.70 s, pilot correlation is at least 0.48, control separation is at least
500 Hz, repeated equal-polarity control spread is at most 20% of that
separation, preamble correlation is at least 0.55, fitted symbol period is
2.8–3.6 ms, and the held-out message is exactly 40/40. The research claim
requires two independent captures to pass. Any failure is retained as a
negative or inconclusive result; thresholds and source are not changed after
seeing payload results. A pass is two captured examples, not a statistical
BER guarantee, arbitrary RF-IQ DAC, on-air emissions qualification, or proof
of a general-purpose radio modem.
