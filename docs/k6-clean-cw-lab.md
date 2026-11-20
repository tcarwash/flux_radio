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
