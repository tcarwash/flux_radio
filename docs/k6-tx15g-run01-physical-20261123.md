# TX-15G v1 — dynamic tone gain found; assumed zero state failed

**Physical date:** November 23, 2026 PST. Source, scorer, schedule and
acceptance limits were frozen in `7ef82ce` before this conducted
433.500 MHz capture. The radio completed all 48 gain writes and restored
its original signed slot-30 module and both VFOs.

The fixed 1091 Hz oscillator's FM deviation followed the `REG70` gain
vector with strong repeatability. The 16-event pilot predicted the 32
held-out events with **3.94% normalized RMSE** and **11.83% maximum error**;
the event period fit was 25.05 ms, pilot gain correlation 0.9881, and the
60-gain repeat differed by 0.029%.

The run correctly failed qualification because the protocol treated
`REG70=0x8000` (tone enabled, gain field zero) as a zero-amplitude state.
It was not: the two pilot measurements at gain 0 were 642.47 and 642.48 Hz,
versus 2418.92 and 2418.22 Hz at gain 60. The mean zero-gain residual was
27.68% of the gain-60 response, above the frozen 10% limit. The result
shows that gain-only values shape FM deviation, while a true disabled word
must be measured separately.

| Measurement | Result |
|---|---:|
| PA duration | 1.261484 s |
| Fitted gain-event period | 25.05 ms |
| Pilot gain correlation | 0.988079 |
| Gain 0 enabled-tone response | 642.48 Hz mean |
| Gain 60 response | 2418.57 Hz mean |
| Held-out normalized RMSE | 3.94% |
| Zero-gain leakage fraction | 27.68% — failed |
| Qualification | **failed** |

Raw IQ SHA256: `8e720638bbbdc4a60a230e4bd77592467e8100e830c854cb72a4dfc413b148cb`.

The guarded run returned 48/48. The trusted signed slot-30 executable was
restored and readback-verified; both VFOs returned to 144.390 MHz, TX off
and standby idle. No MCU flash, calibration change, PA/APC update, PLL
write or `REG40` write occurred. The IQ, receipt, signed module backup and
frozen v1 score are archived outside Git under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.

This measurement is FM deviation of a fixed audio tone, not RF amplitude
modulation or arbitrary complex RF-IQ.
