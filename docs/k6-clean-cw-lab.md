# Clean CW research (experimental, not qualified)

Opt in with K6_CLEAN_CW=1, K6_EL_POWER=1, K6_LEAN_TXDOG=1.
True CW disables TX tone, subaudio and microphone ADC, leaves PLL enabled
between elements, and waits 15 ms before first PA enable. CWF is unchanged.
There is no local sidetone while transmitting. Envelope shaping is not yet implemented.

Legacy cable command 0x7c, address 0: LE32 frequency (433500000 only),
WPM (12–30), uppercase Morse text (1–24 bytes, <=6 s). Signed LE32 reply:
nonnegative APC target; negative refusal. No retries. Address 1 with empty
payload gives TX inhibit, physical PTT, watchdog ready, band lock. Address 2
gives five LE32 words: watchdog init stage, boot CFGR1, vector check bits,
current CFGR1, remap feature. These diagnostics do not transmit.

Hardware checkpoint: SPI backup (2 MiB) saved locally; initial clean CW image,
automated sender and diagnostic images flashed and cable session accessible.
Initial automated request refused (-1); SDR capture contained no confirmed TX.
Subsequent read-only diagnostics showed watchdog_ready=0, TX inhibit/PTT=0.
Initial stage 0, current CFGR1=2, feature enabled. After fixing the boot App
stack overlay's self-matching guard, stage/readback became corrupt-looking
(0xc0c0c000/0xc0c0, boot CFGR1 0xc0000000). Suspect stack/static corruption;
not yet proven. Do not key until watchdog state and actual timeout behavior
are independently verified. No RF purity claim or live CWID qualification.

No physical SPI backups, key material or raw SDR captures in git.

## Hardware results: 2026-11-20

The K6_RAM0=stack layout relocates App, RX ring, and screen, keeps the original
11776-byte arena, and reserves 6312 bytes for the main stack in the proof build.
The physical radio reported watchdog stage 4, vector checks 0x307, boot/current
mapping 2. Live serial 0x63 returns readiness without entering the loader.
The explicit RF-off watchdog proof (0x64) verified PA=0x0022 and TX-state off,
then armed a 100 ms deadline; the reboot note was (2,5767,100). Timer wrap
granularity permits up to about 6.55 seconds of lateness. This is a recovery
backstop, not a precision transmit timer.

Bench command 0x7c address 3 adds a profile byte after WPM: 0=capped EL
(min(derived EL,76)), 1=original EL, 2=factory Low. Address 0 uses profile 0.
All use the existing lock, TX inhibit, PTT checks, valid factory calibration,
and watchdog. Never retry a TX request. The host requires explicit --confirm-tx
and uses a port lock. Do not select factory Low without a rated load, coupling,
and attenuation appropriate for that power. No absolute output power measured.

Same 433.500 MHz, AG7SU at 20 WPM, RTL center 433.750 MHz, 1.024 MS/s, gain 0:
APC 78: 16 elements, median held-dash 10th-to-90th power ratio 27.2 dB,
94.5 Hz ripple, strongest adjacent sidebands about -3.4 dBc.
APC 76: 16 elements, ratio 27.3 dB, ripple 89.8-90.6 Hz, sidebands about -3 dBc.
APC 180 (factory Low): 16 elements, ratio 0.2 dB, +/-94.5 Hz windows typically
around -48 dBc (worst observed -45.8 dBc). No endpoint clipping in any capture.
All captures local only, under serial-test-output/clean-cw. Analyzer script
reports held-dash and timing metrics. The threshold-based pulse durations are
biased by envelope shape and noise; do not interpret them as calibrated WPM.
The apparent carrier frequency was ~433.46955 MHz, not calibrated against a
frequency standard. Do not attribute this absolute offset to the transmitter
alone. No wideband harmonic or absolute power measurement.

Conclusion: strong evidence of a power-dependent amplitude instability.
Earlier FSK captures also exhibited it at intermediate APC settings; exact
knee varies with conditions/mode. Factory Low is the qualified bench baseline
for CLOSE-IN carrier stability only. Low APC 76 is not a reliable stable CW
profile despite the name stable-el; do not assume capped EL fixes native CW.
Next: measure keyed edge envelope at factory Low, test shaping without dwelling
in the unstable intermediate APC region, then test VHF and power/temperature
dependence. Keep tests bench-only; no production default changes yet.
