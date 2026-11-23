# TX-15G v3 — pilot edge-fit scoring for fixed-tone gain modulation

**Scorer protocol frozen before v3 RF captures.** TX-15G v2 produced one
passing disabled-word capture and one failed repeat under its center-sample
clock fit. The v2 results remain frozen as captured in the v2 score files.
Inspection showed the 15 ms gain-envelope smoother can make many nearby
symbol clocks look equivalent when the receiver samples only plateau centers.

The v3 scorer uses the same 900-byte TX-15G v2 source image
(`a9c45f05378229325942ba448fcddfce04547dc68469a532b7676ed9b5473793`),
same 1091 Hz fixed tone, same 48 gain events and same pilot/held-out split.
Only the read-only receiver's pilot timing fit changes. It fits the full
smoothed gain-envelope edges against a piecewise-constant pilot template,
with a positive pilot gain correlation to prevent a one-event cyclic alias.
It searches 24.5–27.0 ms symbol periods and -20 to +25 ms relative to the
detected PA edge, then refines the best pilot-only fit. The learned gain
map still uses the 16 known pilot events and predicts the same 32 held-out
events by linear interpolation.

All v2 positive criteria remain: 1.20–1.80 s carrier interval, pilot gain
correlation ≥0.90, duplicate-gain consistency ≤15%, monotone gain response,
held-out normalized RMSE ≤12%, maximum held-out error ≤22%, and disabled-word
leakage ≤10%. V3 adds pilot edge-template normalized RMSE ≤12%. The scorer
change was exercised against deterministic synthetic timing/response cases;
previous RF captures are diagnostic only and do not count as prospective v3
passes. Two new frozen-source captures must pass independently.

Implementation: `tools/k6_tx15g_gain_analyze.py`; tests:
`tests/test_k6_tx15g_gain.py`. The historic v1 zero-residual failure and v2
reports remain unchanged. This still measures FM deviation of an internal
audio tone. It does not establish RF envelope control, arbitrary complex RF
waveform synthesis, or repeater-surviving TX identification.
