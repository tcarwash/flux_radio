# TX-15G run 06 — first 50 Hz trial

The 912-byte v4 RF module completed all 48 events at the 20 ms programmed
period. Firmware reported success; the trusted slot-30 executable was restored
and read back, and both VFOs returned to 144.390 MHz with TX off. The IQ
capture hash is
`b35a8334b29e89670ab52efe0a6105ad1790d2a3c46adb2b6b328caad40f3fa7`.

The fitted period was 20.265 ms with 3.09% pilot-edge error and 0.9802 pilot
correlation. PA-on duration was 1.021 s. The measured gain-60 response was
about 2424 Hz FM deviation; disabled-state leakage was 4.55%, repeated
gain-60 difference 0.78%, held-out normalized RMSE 3.85%, and maximum held-out
error 12.58%. The pilot map was monotone.

**This run is recorded as a scorer failure, not a pass.** The v4 analyzer
returned `qualified=false` because its code had an additional 6% threshold on
`pilot_fit.repeat_error`; the pre-capture protocol did not document that gate.
The fit error was 7.83%, while the protocol's separately specified repeated
gain-60 limit (15%) and every other written criterion passed. This discrepancy
means the first capture cannot count toward prospective replication. The next
scorer version removes only that undocumented gate and keeps all written
thresholds. New captures must pass independently under that corrected frozen
scorer; run06 remains archived under the original v4 result.

The test remains internal audio-tone FM-deviation shaping. It does not
demonstrate direct RF-envelope modulation, arbitrary complex-IQ generation,
or repeater survival. Raw capture and metadata are archived outside Git under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.
