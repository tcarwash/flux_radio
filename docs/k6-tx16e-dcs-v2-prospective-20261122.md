# Flux TX-16E v2 — DCS on-air test after physical readback finding

**Date:** November 23, 2026 (PST). This source and this
protocol are **frozen before the v2 PA-on RF trial**.
**Branch:** `research/tx16-subaudio-modulation`.

## Why a second exact code image is needed

The v1 module (frozen in commit `25e81e1`) aborted
with result −14 before PA enable; the raw IQ contains
no detectable carrier. That failure must not be
relabeled a DCS RF result.

The subsequent no-PA diagnostic (C `tx16e_dcs_diag.c`)
finished correctly and emitted:
`r07=0000 r51=8032 r08=0000 w=1111`.

**All four FD register writes succeeded.**
The 134.4bps clock register REG_07 written
`0x0AD7` read back as 0, and the REG_08
two-halfword serial word (0x0813/0x8763) read
back as 0; REG_51 DCS enable/gain
written 0x8032 read correctly as 0x8032.
This is positive evidence that REG_07/08
are not plain readable scalar mirrors **in this mode**.
The B-chip stock Rust driver also performs
REG_07 and REG_08 writes without checking readback.
The earlier pre-PA abort was caused by our
incorrect scalar-readback guard, not by a
rejected FD module API register write.

This **does not yet prove RF modulation**:
only the actual v2 IQ capture can do that.

## One change to hardware source, all thresholds unchanged

The new `c/k6/mod/tx16e_dcs_codeword_v2.c`
retains the exact v1 RF timeline and data words:

`OFF 60ms | 023 normal 350ms | 025 normal 350ms |
023 inverted 350ms | 025 inverted 350ms | OFF 60ms`

- REG_07 set `0x0AD7` via **write success only**;
  do not falsely compare readback with expected.
- REG_08 continues as **two ordered writes** per codeword
  (low then high bit15 flagged); do not falsely readback
  as a complete 23-bit codeword.
- REG_51 still requires exact write **and physical
  readback equality**; confirmed scalar-readable in diagnostic.
- TXON and PA lease retain exact 433.500-MHz load,
  one 1800-ms key, no rekey, original module backup
  and independent SDR/RSSI preflight.
- REG_07/08 original internal latched bank states
  are **not readable** and cannot be exactly restored
  by scalar readback. The source disables REG_51 and
  calls `tx_off()`, then the firmware's normal
  RX initialization and host VFO restoration
  reassert the radio configuration.
- No change to v1's predeclared RF scorer:
  `tools/k6_tx16e_dcs_rf_analyze.py` still uses
  PILOT 023 normal to learn bit ordering/sign,
  then scores three heldout code+polarity states
  on saved complex IQ, with exactly the same
  correlation margins and source-FM gate.

**Compiled v2 module**: 803 bytes,
SHA256
`48565b59ef141cc7ef2ce5cff3e696ebcf26c2d09921103606d568080c030efc`.

Outside-repo armed wrapper:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16e-dcs-v2-enabled.c`.

Host hash-pinned one-shot harness:
`tools/k6_tx16e_rf_bench_v2.py`.
No automatic re-transmission or flashing.
Tests: `tests/test_k6_tx16e_v2.py` plus original
`tests/test_k6_tx16e_dcs.py`
and `tests/test_k6_tx16e_diag.py`.

Expected archived artifacts outside Git:

- `tx16e-dcs-v2-run01.npy/.json`
- `slot30-before-tx16e-dcs-v2-run01.k6m`
- `tx16e-dcs-v2-run01-qualify-v1.json`

Any invalid v2 radio outcome must be recorded as
an abort or incomplete live study; **do not claim
bitstream success merely because the four
`REG_08` writes return 0**.
Only physically recovered DCS RF codeword states
qualify that modulation vector.
