# TX16N v8 — 333 bit/s `QUICK` payload did not qualify

**Physical date:** November 23, 2026 PST. TX16N v8 was frozen in
`19b4f1e` before the conducted 433.500 MHz transmission. The firmware
completed all 40 symbols and the radio restoration passed, but the held-out
receiver decoded 31/40 bits (9 errors), so this rate is not qualified.

The independent signal checks passed: PA duration was 1.453672 s, the
DCS023 pilot correlation was 0.78238, normal/inverted FM separation was
1221.13 Hz, control repeat spread was 0.738%, and the preamble fit was
3.000 ms at correlation 0.999772. The payload result was `PP@..`, not
`QUICK`. Most errors were set bits decoded as zero, despite clear controls
and an excellent preamble fit. This indicates that passing source timing
alone does not establish payload recovery at 333 bit/s.

Raw IQ SHA256:

- Run 11: `6d7a88f6effadcd2a129552f58b0d915d30b8eb1b02668616bb971eb85abd809`

The guarded transaction restored the exact trusted signed slot-30 executable
with readback verification. Both VFOs returned to 144.390 MHz RX; TX was off
and standby idle. No MCU flash, raw SPI erase, PLL, MICIN, or native FSK FIFO
path was used.

This is one negative capture and does not establish a statistical BER
boundary. The IQ, receipt, and frozen score are archived outside Git as
`tx16n-quick-run01.{json,npy}` and
`tx16n-quick-run01-score-v8.json` under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
