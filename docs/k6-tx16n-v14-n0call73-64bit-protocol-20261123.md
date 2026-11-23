# TX16N v14 — 64-bit N0CALL73 payload at 310 bit/s

**RF source, receiver, and criteria frozen before capture.** TX16N v13
decoded the six-character 48-bit `N0CALL` payload in two independent runs.
V14 keeps its REG51 polarity source, 3020 us requested dwell, controls,
pilot, preamble, one-symbol stop guard, and receiver. It extends only the
held-out ASCII payload to eight-character `N0CALL73` (64 MSB-first bits).

The exact RF module is 1208 bytes, entry 0, SHA-256
`8ed9c4321f5ec12035811ec9865e4d659d12967201e9aac84b1144678bfb50a4`.
The bench binds this profile to module result 64 and rejects other source
hashes. The read-only receiver is
`tools/k6_tx16n_polsrc_payload_analyze_v14.py`; it changes only the frozen
expected message and bit count from v13. All 64 payload decisions remain
held out from pilot, controls, and preamble timing training.

Acceptance criteria remain DCS pilot correlation ≥0.48, normal/invert
separation ≥500 Hz, control repeat spread ≤20%, preamble correlation ≥0.55,
symbol period 3.05–3.40 ms, PA interval ≥0.70 s, and exactly 64/64 correct
payload bits. Two independent captures must pass. Run18–19 measured 1.4975 s
PA-on for 48 bits; the extra 16 symbols should add about 52 ms, leaving the
1.8 s watchdog margin to be checked by firmware completion and the receipt.
The experiment is still conducted binary-FM payload evidence, not repeater
survival, BER statistics, or arbitrary RF-IQ generation.
