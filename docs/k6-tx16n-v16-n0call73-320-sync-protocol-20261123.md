# TX16N v16 — 320 bit/s N0CALL73 with near-payload timing marker

**Protocol, source image, receiver, and acceptance criteria are frozen before
capture.** V15's two 2915 us requests yielded the same five errors at payload
indices 24, 31, 33, 41, and 52 when timing was fitted only to the preamble.
V16 retains the 64-bit `N0CALL73` message, one-symbol stop guard, 2915 us
requested dwell, REG51 polarity source, controls, pilot, and watchdog. It adds
a fixed 16-symbol known marker (`1101010110010010`) between the alternating
preamble and the message. The receiver estimates symbol period and phase from
that marker, immediately before the held-out payload. The message bits do not
train timing, threshold, polarity, or acceptance.

The exact module is 1252 bytes, returns 64 on completion, and has code SHA-256
`3ca5c3174f28565ca4f894b85bea8dfe02c4dd66a30a9b64af701a08a2826033`.
The marker is expected near 1.270 s after PA rise; its fit window is fixed
before capture. The 1.8 s lease remains in force.

Acceptance is unchanged: pilot correlation >=0.48, REG51 level separation
>=500 Hz, control repeat spread <=20%, marker correlation >=0.55, fitted
period 3.05–3.40 ms, PA interval >=0.70 s, and exactly 64/64 correct
`N0CALL73` bits. Both independent captures must pass, firmware must report
result 64, and the module plus radio frequency must be restored. The setup is
conducted FM-domain data on the dummy-load fixture; this does not establish
repeater survival or arbitrary complex-IQ generation.
