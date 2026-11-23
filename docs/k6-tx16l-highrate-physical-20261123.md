# Flux TX-16L — physically tested binary-FM 250/333/500bps stress limit

**Physical date:** 2026-11-23 PST (~06:52–07:02).
**K6 B-chip, FD6818B/BK4829 0x4829, firmware
`95d6b260d4122287`, 433.500-MHz conducted dummy-load test.**
**Result:** 250bps supported for 40-bit chosen message,
333 and 500bps NOT qualified under this exact REG08
source and fixed-window receiver.

## Critical experiment provenance

- **Commit `7f4fa88` before RF run01:** exact source, binary
  messages, delays, payload decoder and numeric qualification
  criteria frozen. First run emitted valid raw IQ but the
  v1 *PA-envelope detector* rejected a deliberately short
  .976-second source because it was inherited from a
  different ~1.5-second experiment and required >.99s.
  No v1 bit-error verdict is claimed.
- **Commit `8563efa` before RF run02:** new read-only
  `k6_tx16l_binary_highrate_analyze_v2.py` fixes ONLY
  that envelope plausibility check to accept >.90s
  while the original frozen source/RF qualification
  remains >=.94s. The pilot, calibration, bit
  timing, message decoder and pass/fail thresholds
  are functionally and source-identically preserved
  (regression-checked).
- **Run01** was subsequently decoded by v2
  *retrospectively (exploratory)*. **Run02 and Run03**
  were independent *prospective physical RF recordings*
  scored by committed v2 without further changes.

## Results (all three runs show exactly the same bit-error counts)

| Source message | RF symbol interval | Nominal rate | Run01 v2 exploratory | Run02 v2 prospective | Run03 v2 prospective |
|---|---:|---:|---:|---:|---:|
| `SPEED` (`5350454544`) | 4ms | 250bps | **0/40 errors** | **0/40 errors** | **0/40 errors** |
| `K6MOD` (`4b364d4f44`) | 3ms | 333.33bps | 9/40 errors | 9/40 errors | 9/40 errors |
| `PIXEL` (`504958454c`) | 2ms | 500bps | 16/40 errors | 16/40 errors | 16/40 errors |

**Precommitted positive for each tier:** actual RF PA
>=.94s, standard DCS pilot correlation >=.45,
control-only 0/1 level separation >=130Hz,
control repeat variation <=30%, and
**exact 40/40 heldout message bits** at
the frozen sampling clock and threshold.

All three captures satisfied the source/carrier
qualifiers. The highest independently qualified
rate was **250.0bps**, not 333 or 500.
The two prospective 250bps captures total
**80/80 successful bits**; including the
exploratory first would be 120/120,
but do not count that as a third
prospective qualification.

All three runs gave approximately **0.976s**
physical PA-on duration; measured independent
control levels approximately +634 to +638Hz
for bit0 and −584 to −589Hz for bit1.
Every execution returned
`tx16l 120bit 250to500 complete`
with firmware result120/120 and
original module/VFO restoration successful.
**A module completing 120 writes is not
equivalent to 120 correctly received bits.**

### Reproducible, non-random error pattern

The two prospective runs (and exploratory first)
have the **exact same 9 wrong bit indexes** for
`K6MOD`, and the exact same 16 wrong indexes
for `PIXEL`, with identical decoded incorrect
byte strings. Control signals and pilot levels
remain strong.

Independent **exploratory, explicitly post-hoc**
offline analyses of run02 did NOT alter the
committed v2 outcome:
- Simple 130–2500Hz receive-side lowpass
  choices left ~8–9 errors at 333bps and
  ~15–16 at 500bps.
- Shifting the fixed receiver sample windows
  over ±5ms yielded at best 8/40 errors at
  333bps and 11/40 at 500bps.
- Joint posthoc scan of clock period and phase
  (not eligible for qualification) still
  yielded at least 5/40 at 333bps and 11/40
  at 500bps under simple midpoint decisions.

This is consistent with source-transition
latency or analogue DCS modulation
intersymbol interference, and rules out
simple noise alone as an adequate explanation.
It **does not** establish a hard silicon
speed ceiling. A different source actuator,
equalized receiver, or preemphasis might be faster.

## Raw RF IQ evidence and recovery

Active temporary source
`c/k6/mod/tx16l_binary_highrate.c`,
**1059 bytes**, compiled SHA256:
`93895ba4ee7ca4369e166e020b31b26c08123edfa82722992a2e8a6293c20add`.

Raw archive:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`

| Complex RF IQ capture | SHA256 | Scorer |
|---|---|---|
| `tx16l-highrate-run01.npy` | `c7e04fd2e8d59a8465c0feb35655ab240501ad0154f5f5fbd8e07f5d360a5bf8` | `run01-score-v2-exploratory.json` |
| `tx16l-highrate-run02.npy` | `b9a4f0b91d096eabaae800715586306b21ea565f608a7eb995ed1293bb3778d4` | `run02-score-v2.json` |
| `tx16l-highrate-run03.npy` | `aa9cdd04f041fa5febe45d5530a1ce4e19adcdf9955c139388d1ba788cbb8686` | `run03-score-v2.json` |

All IQ hashes were independently recomputed.
Each hardware `tx16l-highrate-runNN.json`
contains source and SDR preflight,
module completion result120, original
signed module and both VFO restoration
receipts, and no automatic retry.
Each run has a complete
`slot30-before-tx16l-highrate-runNN.k6m`
backup of the original signed slot30
executable. The exact trusted original
code SHA256
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`
was restored/readback verified after
each trial. Both VFOs returned to
144.390MHz RX, with TX off.
No MCU flashing, calibration changes
or raw SPI erasure.

## Next independent vector: DCS polarity bit as a faster FM actuator

Current binary source makes **two REG08 halfword writes
plus REG51 write/readback per message bit**.
The B-chip's DCS sign-invert `REG51[13]`
was already physically verified at
slow 350-ms intervals in TX16E.
A potential faster path is to **hold
an all-ones REG08 word constant**
and switch just REG51 between
normal `0x8032` and inverted
`0xA032`, producing two FM
frequency levels with **one
register write per bit**.
The internal modulation filter still
imposes some rate ceiling, so
verify fast polarity toggles on the
actual transmitted RF rather than
infer speed from faster SPI writes.

A dedicated TX16M protocol should
first measure amplitude and inversion
settling at precommitted 10/5/2.5ms
polarity toggles and control RF PA
constant. Successful fast toggles
would justify a distinct TX16N
chosen-message prospective bit-error
benchmark. This is still FM, not
arbitrary complex RF I/Q.
