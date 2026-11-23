# TX-15G v5 — protocol-aligned 50 Hz scoring

**Scorer frozen before the next RF captures.** TX-15G run06 completed its
48-event 20 ms vector and showed a monotone response with good held-out
prediction. The v4 analyzer marked it unqualified solely because of an
additional 6% `pilot_fit.repeat_error` gate that was not listed in the v4
protocol. This version corrects that mismatch by removing only that hidden
gate. Run06 remains a v4 failure and is diagnostic only; it does not count
toward v5 prospective replication.

The RF source is unchanged: 912-byte module SHA-256
`20ebac2ae1115f2739ce12937dffe9f83a3cbcdf8c15fb62ec96e63c1359560c`,
20 ms interval, 1091 Hz oscillator, same 48-event vector, PA controls and
1800 ms watchdog. The v5 scorer is
`tools/k6_tx15g_gain_analyze_v5.py`. It retains the written limits: 0.90–1.40
s PA interval, 19.0–21.5 ms fitted period, pilot correlation ≥0.90,
pilot-edge error ≤12%, repeated gain-60 difference ≤15%, monotone pilot map,
held-out normalized RMSE ≤12%, maximum held-out error ≤22%, and disabled
leakage ≤10%. The full pilot-edge fit error remains reported as a diagnostic;
the repeated gain-60 and held-out limits remain explicit consistency gates.

Two new independent captures must each pass every criterion to establish
replication. The source and hardware safeguards are unchanged: operator-
confirmed dummy load, conducted 433.500 MHz bench, idle-channel and SDR
preflight, firmware/build and slot-30 fingerprint checks, no retry, verified
module restoration, and both VFOs restored to 144.390 MHz with TX off.
This experiment measures internal audio-tone FM deviation shaping only; it
does not establish carrier AM, arbitrary complex-IQ generation, or repeater
behavior.
