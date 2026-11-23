# TX16N v9 — 320 bit/s `EAGER` payload did not qualify

**Physical date:** November 23, 2026 PST. TX16N v9 was frozen in
`d794b7f` before the conducted 433.500 MHz transmission. The firmware
completed all 40 symbols and the radio restoration passed, but the held-out
receiver decoded 33/40 bits (7 errors), so this rate is not qualified.

The independent signal checks passed: PA duration was 1.461469 s, the
DCS023 pilot correlation was 0.77466, normal/inverted FM separation was
1221.44 Hz, control repeat spread was 0.585%, and the preamble fit was
3.150 ms at correlation 0.999527. The payload result was `EA.@.`, not
`EAGER`. The first errors appear in the latter half, while source controls
and the training preamble remain strong.

Raw IQ SHA256:

- Run 12: `4f9e53404fa2515317c686819042fe1f7cb5f8b1d0a635ad987f87615608d8ca`

The guarded transaction restored the exact trusted signed slot-30 executable
with readback verification. Both VFOs returned to 144.390 MHz RX; TX was off
and standby idle. No MCU flash, raw SPI erase, PLL, MICIN, or native FSK FIFO
path was used.

This is one negative capture and does not establish a statistical BER
boundary. The IQ, receipt, and frozen score are archived outside Git as
`tx16n-eager-run01.{json,npy}` and
`tx16n-eager-run01-score-v9.json` under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
