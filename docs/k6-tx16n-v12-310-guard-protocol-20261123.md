# TX16N v12 — 310 bit/s EAGER with a trailing stop symbol

**RF source and receiver frozen before capture.** TX16N v10 recovered
`EAGES` (39/40 bits) on two independent captures, with the sole error in the
last held-out payload bit. V11 lowered the rate to 305 bit/s but recovered
only 30/40 on its single trial. V12 returns to the v10 requested 3020 us
dwell and adds one known `1` stop symbol after the unchanged 40-bit `EAGER`
payload. The payload decoder is unchanged. The stop symbol tests whether the
last-bit failure is associated with disabling the source immediately after
the data burst; it is excluded from payload scoring.

The source uses one REG51 polarity write per symbol, with REG08 held at raw
all-one DCS. The 24-symbol alternating preamble, four 240 ms source-level
controls, 200 ms DCS pilot, and payload remain unchanged. The postamble adds
one requested 3020 us dwell plus one polarity write. There are no per-bit
readbacks or payload-trained receiver decisions.

The exact conducted RF module is 1181 bytes, entry 0, SHA-256
`316171474eb530de1606662b987c9c5aaa856e17835ace94368d2bc2ecc9de17`.
The one-shot bench accepts this exact 3020 us / one-stop-symbol wrapper or
the prior default 3050 us / no-postamble image. It retains the 1800 ms TX
lease, 433.500 MHz dummy-load confirmation, idle-channel/SDR preflight,
trusted slot-30 comparison, no retry, and verified module/VFO restoration.

The v10 held-out receiver is copied unchanged to
`tools/k6_tx16n_polsrc_payload_analyze_v12.py`. Acceptance remains: control
level separation ≥500 Hz, control repeat spread ≤20%, DCS pilot correlation
≥0.48, preamble correlation ≥0.55, fitted period 3.05–3.40 ms, PA interval
≥0.70 s, and exactly 40/40 `EAGER` payload bits. Two independent captures
must pass before calling the guard effective. Even a pass demonstrates
two-level FM payload only, not arbitrary RF IQ, a statistical BER limit,
weak-signal performance, emissions compliance, or repeater survival.
