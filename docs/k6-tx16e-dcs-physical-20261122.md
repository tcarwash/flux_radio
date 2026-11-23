# TX-16E — B-chip DCS generator physically transmits changed codewords and polarity

**Physical date:** 2026-11-23, approximately 04:04 PST.
**Verdict: CONFIRMED and independently replicated** on two
guarded dummy-loaded K6 RF emissions.

Source, timeline and RF Golay-pattern discriminator were
frozen in two commits **before physical RF**:
- `25e81e1`: original 4-state DCS and pilot-heldout
  scorer (unchanged throughout both v2 physical trials).
- `e41d88c`: v2 source update to avoid incorrect
  scalar readback of REG07/08, plus exact v2 image hash.
- `a2afdb6`: intervening REG07/08 readback diagnostic;
  early attempt preserved and original abort not hidden.

## Confirmed B-chip digital RF capability

The B-chip's *internal DCS/codeword generator*
accepts **live REG_08 two-halfword Golay words**
and REG_51 polarity changes, producing a physically
decodable 134.4-bit/s frequency-modulated code stream
on the same continuously keyed carrier. No native
REG_5F FSK FIFO, MICIN, TX-state or PLL-frequency
change is necessary between source updates.

The physically transmitted states were:

| Step | DCS code | Inverted? | Run01 corr | Run02 corr |
|---|---|---|---:|---:|
| Pilot1 | 023 | no | 0.771 | 0.737 |
| Heldout2 | **025** | no | **0.750** | **0.707** |
| Heldout3 | **023** | yes | **0.790** | **0.748** |
| Heldout4 | **025** | yes | **0.762** | **0.715** |

All three heldout states scored the correct
code **and polarity** using the first pilot's
fixed bit-order and SDR discriminator sign.
Every heldout best-correct-vs-next competitor
margin was >0.27 (precommitted threshold
0.09). No post-hoc source, timing or threshold
change was made after the v2 recordings.

The first pilot independently selected
LSB-first codeword serial ordering and
negative SDR FM-discriminator sign in BOTH
runs. The source codewords are standard
DCS Golay(23,12) outputs:
- 023: 23-bit `0x763813`, REG08 lower
  `0x0813`, flagged high `0x8763`.
- 025: 23-bit `0x6B7815`, REG08 lower
  `0x0815`, flagged high `0x86B7`.

The test lasted ~1.52 seconds after PA onset:
60-ms DCS-off control, four 350-ms codeword
windows, 60-ms DCS-off guard. The frozen
DCS source FM-band RMS on/off ratio was
**8.05×** (run01) and **10.26×** (run02).
The physical RF module returned
`tx16e 4 DCS code/polarity states complete`
with result 4/4 **twice**.

The SDR decoder's correlation supports
*actual serial DCS codeword and polarity
changes*; it does NOT claim arbitrary raw
unframed bitstream ingress, high baud
performance, RF carrier amplitude DAC,
spectral-mask compliance or a complex RF
I/Q DAC.

## Critical register-map correction discovered on actual hardware

The v1 RF attempt aborted *before PA* with
`tx16e abort; DCS TX disabled`, return -14,
due to a false safety premise:
the original source required REG07 readback
to equal the just-written DCS baud word.
The archive `tx16e-dcs-run01.npy` contains
**no resolved RF PA carrier**, and the result
is preserved as aborted rather than
reinterpreted as a negative DCS capability test.

The subsequent PA-off register probe
`tx16e-dcs-diag-paoff-run01`
reported **`r07=0000 r51=8032 r08=0000 w=1111`**.
Therefore on this physical B-chip in DCS
mode, write acceptance succeeds for
REG07/08 and both *read as zero* instead of
reflecting the most recent write, whereas
REG51 *does* reflect the written control.
This is a new, independent hardware fact
that prevents future false readback-guard
failures in CTCSS/DCS experiments.

The revised v2 source only verifies the
REG51 scalar control and relies on the
stock firmware TXOFF and RX reinitialization
to reclaim banked REG07/08 state.
The original TX16E v1 C source, raw IQ
and RF abort receipts remain unmodified.

## Integrity, provenance and recovery

Radio: Flux K6 B-chip 0x4829,
firmware build `95d6b260d4122287`,
433.500-MHz dummy-load bench,
air-coupled RTL-SDR raw U8
complex RF IQ at 1,024,000 samples/s.
The exact v2 compiled temporary module
was **803 bytes**, SHA256
`48565b59ef141cc7ef2ce5cff3e696ebcf26c2d09921103606d568080c030efc`.

All raw files and full metadata exist under:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`

| Raw complex-RF IQ file | SHA256 |
|---|---|
| `tx16e-dcs-v2-run01.npy` | `312af80e7820fc602a993ec6f623aa55ed423668bd10b9f49f184b008f56216d` |
| `tx16e-dcs-v2-run02.npy` | `02fa62b3654686750cbfd639242be5fca41d209b3a320336dc264e0046c070a6` |

Each physical emission has:
`tx16e-dcs-v2-runNN.json` with full firmware,
module completion, occupied-channel/SDR preflight
and successful signed-module/VFO restore;
`slot30-before-tx16e-dcs-v2-runNN.k6m`
containing the original signed executable;
`tx16e-dcs-v2-runNN-qualify-v1.json`
containing pilot convention, all four codewords
and competitor scores, physical carrier and
raw IQ SHA.

The original slot 30 executable code SHA256:
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.
It was restored and readback-verified after both
separate v2 trials. Both 144.390-MHz VFOs
restored, radio TX idle. No MCU firmware
flash, raw SPI sector erase, native FSK
FIFO, MICIN or PLL writes.

## Next decisive vector TX16F: nonstandard 23-bit source words

The RFIC appears to serialize already-encoded
23-bit patterns. The Rust driver performs
Golay coding *in firmware* and then writes
the raw word halves. **Hypothesis:** REG08
can transmit *arbitrary nonstandard 23-bit
patterns*, perhaps 23-bit repeated chunks
with B-chip DCS framing but no enforced
Golay validity.

Do not overstate: direct raw word control
would still transmit only a low-rate periodic
FM bitstream, not general I/Q, and may
be constrained by reserved bits.

Predeclare two non-Golay 23-bit words,
including bit11=1 framing compatibility,
interleave with the 023 pilot, and score
heldout raw serial word bits with fixed
orientation/sign against standard-code
and wrong-word alternatives in a fresh
guarded physical RF recording. This
distinguishes silicon bitstream injection
from stock standard-DCS-only mode.
