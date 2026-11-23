# TX16N v13 — 48-bit N0CALL payload at 310 bit/s

**Source, receiver, and criteria frozen before RF.** TX16N v12 recovered the
held-out 40-bit `EAGER` payload in two captures with a trailing stop symbol.
V13 keeps the same REG51 polarity source, 3020 us requested symbol dwell,
24-bit alternating preamble, four source-level controls, DCS pilot, 40-bit/s
per-symbol source timing, and one `1` stop symbol. It changes only the held-out ASCII
payload and length to six-character `N0CALL` (48 MSB-first bits).

The exact conducted RF image is 1190 bytes, entry 0, SHA-256
`b17d25c217de553c5cff3f1c83fd2e181120b1c42b6de668e05d5f1ca7b888a1`.
The one-shot bench accepts this exact payload/timing/guard profile and expects
module result 48. The decoder
`tools/k6_tx16n_polsrc_payload_analyze_v13.py` retains the v12 read-only
receiver and freezes `N0CALL` as the held-out payload; only its expected bit
count and byte reconstruction are extended to 48 bits.

All prior score thresholds remain: DCS pilot correlation ≥0.48, normal/invert
separation ≥500 Hz, control repeat spread ≤20%, preamble correlation ≥0.55,
fitted period 3.05–3.40 ms, PA duration ≥0.70 s, and exactly 48/48 correct
payload bits. Two independent captures must pass. The stop bit is excluded
from scoring. Even a pass remains a short FM-domain payload result under the
conducted dummy-load path; it does not establish BER, weak-signal performance,
repeater survival, or arbitrary RF-IQ synthesis.
