# TX16N v11 — 305 bit/s `EAGER` payload did not qualify

**Physical date:** November 23, 2026 PST. TX16N v11 was frozen in
`c66e36e` before the conducted 433.500 MHz transmission. The firmware
completed all 40 symbols and restoration passed. The held-out receiver
recovered 30/40 bits (10 errors), so this rate is not qualified.

Independent checks passed: PA duration was 1.469906 s, the DCS023 pilot
correlation was 0.77900, normal/inverted FM separation was 1221.78 Hz,
control repeat spread was 0.556%, and the preamble fit was 3.250 ms at
correlation 0.999590. The payload decoded as `E@...`, not `EAGER`.

Raw IQ SHA256:

- Run 15: `27c9da5d1fdbcb2307ee972eb2f4b7f1560fdc1c146a6a3b3906d8020f0eb201`

The guarded transaction restored the exact trusted signed slot-30 executable
with readback verification. Both VFOs returned to 144.390 MHz RX; TX was off
and standby idle. No MCU flash, raw SPI erase, PLL, MICIN, or native FSK FIFO
path was used.

This is one negative capture and does not establish a statistical BER
boundary. The IQ, receipt, and frozen score are archived outside Git as
`tx16n-approach-run01.{json,npy}` and
`tx16n-approach-run01-score-v11.json` under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
