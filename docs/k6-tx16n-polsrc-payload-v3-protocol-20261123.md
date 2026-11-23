# TX16N v3 — restore the raw all-one DCS word after the pilot

**Protocol frozen before v3 RF**, after the two unqualified captures recorded
in the TX16N run 01 and run 02 physical reports.

## Source correction

Run 02 exposed that writing the standard DCS023 pilot replaced REG08, and
the module left that pilot codeword active during all subsequent controls
and payload symbols. TX16N v3 explicitly restores REG08 low/high to
`0x0FFF/0x87FF` immediately after the pilot and before the 240 ms controls.
This restores the intended constant raw all-one DCS source used by TX16M.
The scorer will use only this v3 capture; the run 01 and run 02 IQ and score
reports stay untouched.

The exact RF-enabled Cortex-M0 module is **1101 bytes**, SHA256
`800d4d8f3893bebe46a0513e0f21368c411e6782f4c5b8b59914925ddc56f2c5`.
The one-shot harness rejects any other image. REG07 remains `0x0AD7`; after
the DCS023 pilot, REG08 is explicitly restored to `0x7FFFFF`. Each control,
preamble, and held-out payload symbol changes only REG51. The payload remains
MSB-first ASCII `MUSE!` at 2790 us requested dwell.

## Frozen sequence and acceptance

One 1800 ms watchdog lease, continuous conducted 433.500 MHz PA, and
approximately 1.45 s planned PA-on duration: 40 ms baseline, 200 ms
DCS023 pilot, restore raw all-one REG08, four 240 ms normal/inverted
controls `1,0,1,0`, 24 alternating preamble symbols, 40 payload symbols,
then source off and 60 ms tail. The hardware checks, backup, exact-hash
install, raw IQ capture, unconditional trusted-module/VFO restoration, and
no-retry behavior are unchanged.

The offline v2 scorer's pilot/control/preamble training split, fixed
thresholds, bounded preamble search (2.5–3.7 ms and ±12 ms), central symbol
windows, and held-out payload are unchanged. A pass requires PA duration
≥0.70 s, DCS023 correlation ≥0.48, control separation ≥500 Hz, repeated
control spread ≤20%, preamble correlation ≥0.55, fitted period 2.8–3.6 ms,
and exactly 40/40 payload bits. Two independent passes are required for a
positive research claim. Failure remains failure; no payload-fit adjustments
or threshold changes are allowed.
