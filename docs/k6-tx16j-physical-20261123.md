# TX16J — prospective literal 40-bit ASCII RADIO successfully sent and decoded at 50 bps

**Hardware:** K6 B-chip 0x4829, firmware `95d6b260d4122287`,
433.500 MHz user-confirmed dummy-load fixture, RTL-SDR complex RF IQ.
**Physical date:** November 23, 2026 PST.
**VERDICT: 40/40 precommitted message bits correct in TWO independent RF trials.**

## A real chosen payload rather than only repeating DCS words

`REG_08` was reprogrammed under one continuously keyed PA
every approximately **20ms** to one of two 23-bit raw DCS words:
- data0: `0x000000` (all zero raw codeword);
- data1: `0x7FFFFF` (all one raw codeword).

The output waveform is an actual measurable **binary FM
frequency-level stream**, sourced internally by the B-chip's
DCS serializer, without serial-cable audio, MICIN, native
FSK FIFO, PLL stepping, or repeated PTT/rekey.
A standard-DCS pilot and four 95ms nonpayload controls
trained the receiver; 40 subsequent MSB-first ASCII
bits carried the arbitrary chosen literal `RADIO`
(0x52 0x41 0x44 0x49 0x4F).

The exact TX16J C source and receiver,
all thresholds and new `RADIO` bytes
were committed in `78072c1` before
either physical transmission.
Prior TX16I did NOT pass its original
`FLUX!` decoder: 14/40 errors
from accumulating nominal-timer lag.
The TX16I actual RF edges separately
estimated ~605µs per register-write/
readback sequence of overhead. TX16J
prospectively reduced the source
`delay_us(20000)` to **`delay_us(19400)`**,
predicting an effective ~20ms symbol
period. The new 40bit message was
independent of those earlier failed
source bytes, and the receiver used
the unchanged nominal 20ms bit
windows. **No timing, threshold,
sign or phase fit to either new payload.**

| Measured RF result | Run01 | Run02 |
|---|---:|---:|
| Literal decoded ASCII | **RADIO** | **RADIO** |
| Literal decoded bytes | `524144494f` | `524144494f` |
| Payload errors / 40 | **0** | **0** |
| Source FM one−zero levels | −1223.30Hz | −1222.35Hz |
| Pilot DCS023 correlation | 0.7808 | 0.7551 |
| RF PA-on duration | 1.47936s | 1.47931s |
| Module result | **40** | **40** |
| Signed original module + both VFO restored? | **Yes** | **Yes** |

All frozen physical qualification gates passed:
pilot ≥0.48, level difference ≥130Hz,
repeatable control levels with spread
≤30%, PA-on ≥1.46s, and
**40/40 exact source-independent
ASCII payload bits**.

**Cosmetic metadata erratum:** The
frozen TX16J Python scorer retained the
literal verdict key string
`exact_40bit_FLUX_message_recovered_from_raw_DCS_NRB`
from its TX16I parent. It actually compares its
`MESSAGE=b"RADIO"` constant against all 40
received bits and decoded `524144494f`,
and has `chosen_message="RADIO"` in
the result data. That leftover verdict
*identifier* is not a claim that
TX16J transmitted FLUX. It does not
affect the scoring algorithm or the
two raw results. The original frozen
reports are preserved, without
post-capture source/threshold edits.

## Artifacts and full safe restoration

Original 1002-byte RF source code hash:
`8235c4a080ba32b8dd066d45dbb8836283b318165c1b29f180d657faf9db0687`.

External immutable archive:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.

| Raw received RF IQ | SHA256 |
|---|---|
| `tx16j-radio40-run01.npy` | `ed2377ac2377f4e5c13ffcc9316fdd5f061d1bf6604ff546e4358090736627cb` |
| `tx16j-radio40-run02.npy` | `7616bb5bb2c046759057b95c6004c3f8f64945e7cb9be9325a2f76aa148affe0` |

Each run includes:
`tx16j-radio40-runNN.json`
full radio firmware return, single TX transaction,
SNR/SDR preflight and independent restored
original module/VFO flags;
`slot30-before-tx16j-radio40-runNN.k6m`
the original signed module backup;
`tx16j-radio40-runNN-score-v1.json`
the *frozen* pilot/control calibration,
all 40 sampled receiver bits, exact
ASCII payload and raw IQ SHA256.

Original trusted slot30 executable was
restored and independently readback-verified
after both, code SHA256
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.
Both VFOs returned to original
144.390MHz RX, TX off. No main
firmware flashing or raw SPI sector erase.

## What this does and does NOT prove

**Proves** user-selected 40bits can be
carried by changing raw REG08 words
while the DCS hardware sources
binary FM, at effective **50 payload
bits/s** in this specific fixed-message,
dummy-loaded conducted experiment,
with zero recorded bit errors over
80 total received bits across two trials.

**Does not prove:** arbitrary coherent
RF carrier I/Q samples, audio samples,
wideband modems, 0 BER over long
channels/noise, emission-mask compliance,
or arbitrary-rate continuous data.
The NRZ source is approximately two
RF frequency levels, with internal
DCS FM shaping and finite software
register writes. Two controlled
40bit bursts are a real capability
finding, not a production modem.

**Next TX16K:** test a new literal
40bit message at shorter symbol
dwells (10/7/5ms) with the same
two source levels, original
control-only calibration and exact
bit-by-bit RF receiver. Any faster
candidate must be predeclared and
physical BER measured, not inferred
from module completion.
