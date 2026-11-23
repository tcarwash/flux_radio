# TX-16L short-PA detector erratum and prospective v2 RF analysis

**2026-11-23 PST.** This correction is prepared and committed
**BEFORE any v2 RF analysis or independent physical run02**.

## Preserved original v1 hardware and analysis state

The source and original read-only scorer
`tools/k6_tx16l_binary_highrate_analyze.py` were frozen in
commit `7f4fa88` before first physical TX.
That source schedules a **~980ms PA-on** signal:
40ms RF-no-DCS control + 180ms pilot +
4×85ms training + 40×(4+3+2)ms payload +
60ms closing RF-no-DCS guard.

The hardware successfully emitted its first TX:
`tx16l-highrate-run01.npy/.json`, complete
`tx16l 120bit 250to500 complete`,
module result120/120, original signed module and
both VFOs restored and readback verified.

However the original analyzer imported
`detect_pa_rise` from TX16A, which hard rejects
RF occupancy **≤990ms**, a reasonable prior
assumption for the ~1.5s TX16A source but
incorrect for TX16L's predefined ~980ms.
The first physical RF interval is ~**976ms**;
the v1 decoder raised:
`ValueError: RF interval implausible 0.976s`
**before it processed any of the 120 payload bits**.
No valid v1 payload BER outcome exists. Do not
report this as a 250/333/500bps RF modulation
failure or as successful messages.

This inconsistency was caught only after
run01 was captured, not before. Preserve the
original source and analyzer unchanged, with
its negative/incompatible test as a regression.

## Single read-only fix in a new file

`tools/k6_tx16l_binary_highrate_analyze_v2.py`
duplicates the existing exact RF magnitude
PA detector but changes ONLY its envelope
*plausibility filter* from
`0.99 < duration < 2.1` to
`0.90 < duration < 2.1`.
The **predeclared independent source
acceptance remains ≥0.94s** exactly as in
the original TX16L protocol.

Every other part of the PA edge:
RF/noise threshold, 6ms smooth envelope,
30ms occupancy integration, 90th percentile
noise floor, 18%-of-peak threshold,
and rising/falling edge interpolation
remains unchanged.

The pilot, controls, symbol bit-periods,
receiver threshold, bit-time margins,
message strings, payload decoding logic
and acceptance thresholds are **byte-identical
as Python function source**, checked in
`tests/test_k6_tx16l_detector_v2.py`.
A synthetic 980ms RF magnitude passes
the new helper and is rightly refused by
the original; a 650/800ms signal is still
rejected. This is a compatibility repair
for known shorter waveform duration, not
a post-capture bit timing or rate optimization.

## Prospective test validity

Once this v2 code and protocol are committed:
- `run01-score-v2.json` may be computed
  **retrospectively as exploratory**.
- A fresh independent `tx16l-highrate-run02.npy`
  physical transmission, from the **unchanged
  exact RF source hash** and the same fixed
  user-selected messages, scored by this
  precommitted v2 algorithm, gives the first
  prospective 250/333/500bps BER verdict.
- A third independent `run03` capture can
  be performed to replicate any apparent
  success or stable negative result.
- No source/receiver parameter adaptation
  between these prospective captures.
- If one or all rates fail, keep actual per-tier
  bit error counts rather than lowering thresholds.

The physical source remains the 1059-byte
module SHA256:
`93895ba4ee7ca4369e166e020b31b26c08123edfa82722992a2e8a6293c20add`,
with the existing confirmed dummy load and
1800ms firmware lease, strict K6 identity,
RSSI/SDR occupied channel check, one-shot
host procedure and exact original slot-30
signed executable/VFO readback restoration.
No RF PA or firmware mutation code changes
are part of this v2 analyzer correction.

This erratum establishes **no** additional
RF modulation capability. It enables
honest prospective physical testing of
TX16L's originally planned shorter data
transmissions without moving any payload
goalposts after analyzing their errors.
