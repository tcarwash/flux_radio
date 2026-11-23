# TX-15G v4 — 50 Hz fixed-tone gain updates

**Prospective scoring and RF source frozen before capture.** V3 established
repeatable REG70 gain shaping at approximately 40 updates/s. V4 changes only
the delay between gain writes from 25 ms to 20 ms. It keeps the same 1091 Hz
oscillator, 48-event gain sequence, pilot/held-out split, disabled zero word,
fixed REG40, RF frequency, PA envelope and 1800 ms independent TX lease.

The compiled conducted-RF image is 912 bytes, entry 0, SHA-256
`20ebac2ae1115f2739ce12937dffe9f83a3cbcdf8c15fb62ec96e63c1359560c`.
The source must explicitly define `TX15G_EVENT_US 20000u`; the RF bench accepts
only this frozen image or the previously frozen 25 ms image. V4 uses a
separate read-only scorer, `tools/k6_tx15g_gain_analyze_v4.py`, so the V3
captures and scorer stay unchanged. Before RF, synthetic data with a 20.2 ms
period and offset passes its pilot-edge timing and holdout criteria.

The score requires 0.90–1.40 s PA duration, a fitted 19.0–21.5 ms event
period, pilot correlation ≥0.90, pilot-edge normalized RMSE ≤12%, repeated
gain-60 difference ≤15%, monotone pilot map, held-out normalized RMSE ≤12%,
held-out maximum error ≤22%, and disabled-word leakage ≤10%. At least two
independent newly captured IQ records must pass before claiming replication.

The RF bench retains its existing controls: operator-confirmed dummy load,
433.500 MHz only, idle-channel/SDR preflight, firmware/build and slot-30
fingerprint checks, watchdog lease, no retry, verified module restoration,
and both VFOs restored to 144.390 MHz with TX off. No MCU flash, calibration
edit, REG40 write, PLL mutation, or unbounded transmission is part of this
test. The experiment measures the deviation envelope of an internal audio
tone, not RF carrier AM, arbitrary IQ, or repeater behavior.
