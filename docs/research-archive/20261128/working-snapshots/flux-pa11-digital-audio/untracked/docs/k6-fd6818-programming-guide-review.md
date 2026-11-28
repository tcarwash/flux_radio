# FD6818 Programming Guide review

Reviewed 2026-11-22 from the [Scribd copy](https://www.scribd.com/document/824197904/Document).
The page exposes a 76-page, machine-translated document labeled **FD6818
Programming Guide, REV.1.0.0**. The translation/OCR is imperfect, and the page
does not establish the guide's exact silicon or board revision. Treat it as a
source of hypotheses, not a register recipe for a K6.

## What may be useful

The guide describes an MCBSP/I2S block that can select FM-demodulated audio
or IQ data and route DOUT, frame sync, and clock to the chip's GPIOs. Its
register summary names enable bit REG_04[0], MCBSP framing/control at REG_75,
data selection and clock divider at REG_76, and GPIO output selectors 12, 13,
and 14 for DOUT, frame sync, and clock. If present and correctly mapped, this
would be a digital receive-audio path distinct from both PA11 AF sampling and
GP0's one-bit low-IF output.

The guide also records useful general FD6818 behavior: AFOUT selection and
enable, RX audio filtering and gain, discriminator/baseband routing, and
on-chip FSK FIFO configuration. Those details can inform experiments only
after their register addresses and semantics are matched to the target chip.

## Compatibility against known K6 evidence

| Target | Evidence | Assessment |
|---|---|---|
| Original / non-B, K6 with chip ID 0x4819 | Existing probe found the guide's GPIO, AF, and MCBSP addresses do not consistently match the radio's BK4819-like map. On this radio REG_26 is a distortion setting and REG_75 is an RX audio filter. GP0 selector codes 12–14 produced the same 1-bit low-IF stream, rather than distinct I2S data, frame, and clock signals. | The guide may describe another FD6818 revision or map. It does not provide a drop-in I2S path for the tested 0x4819 radio. The probe argues against that particular mapping; it cannot rule out an undiscovered alias elsewhere. See [FD6818 audio notes](k6-fd6818-audio.md) and [I2S investigation](k6-insights/01-receive-audio-through-the-fd6818s-i2s-port.md). |
| FD6818B, chip ID 0x4829 | The B driver maps REG_75 to its RX 3 kHz audio filter and REG_26 to distortion. Its existing receive-audio experiments use GP0/PB1 as a candidate IF tap; the documented APRS path still needs its own sample-source validation. | Do not write the guide's REG_75/76 MCBSP values on the B chip. The guide is not a B-specific register map. No B-chip MCBSP/I2S proof was found in the checked driver or research notes. See [B-chip APRS audit](k6-aprs-b-rx-audit.md) and [B-chip IF calibration notes](k6-fd6818b-refcal.md). |

## Practical conclusion

This document improves our understanding of what a related FD6818 design may
support, but it does **not** establish compatibility with the tested 0x4819
non-B radio or with the 0x4829 B chip. For the 0x4819 target, keep PA11 AF
capture as the hardware-demonstrated audio route and GP0 as a separate IF
route. For 0x4829, keep GP0/IF work separate from PA11 and require a measured
capture before claiming a usable path. The guide's I2S feature is a future
investigation only if a target-specific map or read-only silicon evidence
identifies safe register candidates.

No register writes, radio operations, or hardware tests were performed during
this review.
