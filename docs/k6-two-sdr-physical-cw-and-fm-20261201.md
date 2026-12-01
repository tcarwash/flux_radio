# K6 physical FM baseline and true CW, independently received on two RTL-SDRs

**2026-12-01.** Operator explicitly authorized transmission using a dummy load, SPI writes, firmware flashing and both SDRs. This session did **not** flash MCU firmware and did **not** attempt AM or USB/SSB transmission. This is an RF reception experiment, **not** calibrated conducted power, EIRP or emissions compliance.

## Bench and immutable preflight state

- K6 on tyler-ldesktop via PL2303 /dev/ttyUSB0; live build ID **60eda3e2ee518cca**, API27, storage protocol5; VFO A and B 446.000 MHz FM wide, A master, Low power raw2; 7.26–7.32 V battery. Dummy load reported attached by operator.
- Two independent RTL-SDRs: desktop receiver about **2 ft** away; tyler-surface receiver about **200 ft** away. Both recorded uncalibrated, fixed-gain 0 dB, AGC-off unsigned 8-bit IQ at 1.024 MS/s, receiver center 446.250 MHz.
- 2 MiB physical K6 SPI backup kept PRIVATE at /home/tyler/flux-bench/analog-cw-rf-preflight-20261201/spi-before.bin; SHA256 **aaf0a79398a6c286c6ca4871253fd385ed042bd5a631566264dc80ef4a79728a**. Contains factory calibration and 22 original packed KUL2 library objects. Do not commit/upload it.
- All K6 operations used the canonical whole-bench flock and serial_lock; local RTL-SDR used the shared SDR flock; tyler-surface used rtl-lab's existing nonblocking bench-owner/SDR lease. No unplanned retries.

## Physical FM baseline (second synchronized low-power pulse)

One ordinary 0.35-second requested PTT lease was observed as a longer RF pulse due to host/cable and native 800-ms lease timing; TX then returned to idle. The first trial lacked overlapping far SDR data. The **second** FM pulse was synchronously captured by both RTL-SDRs and produced:

| Receiver | Pre-TX carrier peak/local noise | During TX | Increase | ADC RMS before / during | Saturation |
|---|---:|---:|---:|---|---|
| Desktop ~2 ft | 10.70 dB | 50.84 dB | **40.14 dB** | 0.739 / 3.095 | 0% |
| Surface ~200 ft | 11.21 dB | 46.60 dB | **35.39 dB** | 7.042 / 19.554 | 0% |

Both fell back to the local pre-TX background spectrum afterward. These are **relative, per-receiver detection metrics**, not a calibrated near/far path-loss measurement; antennas, receiver sensitivity, local interference and reference clocks differ. RF was clearly detectable ~200 ft away despite the dummy-load setup, but no measurement localizes the leakage path (load, cable, chassis, antenna).

Evidence (private): desktop-fm2.npy, desktop-fm2-pulse.json, surface-fm2.raw and .json, fm-dual-2ft-200ft-analysis.json. Far raw SHA256 **b9e8fb6b18611b27aaeb535f8fb04f3e907099315d1c8c77c676016c16b1c1b9**.

## Native CW hardware proof, not provider-gated CW TX

The ordinary voice-oriented remote PTT lease **refused CW key-up** with a Radio busy error, even though the remote mode command selected CW. The script restored FM. This was not a CW transmission.

Instead a bounded *native API3 CW keyer* module used existing c/k6/mod/cwkey.c, with private wrapper CW_TEXT="EE", CW_WPM20, CW_HZ=446000000, 300ms PLL lead, 250ms clear guard and firmware TX watchdog ~1.78s. Its compiled 2484B code SHA256 is **65ee67862911a49e121a62401f4eb5004b1a4b825fd9cf6738a72ae1061257dc**. The Cortex-M0 module emulator returned 8 Morse units, PA off and TX off; 14 related tests passed.

The module was installed in previously empty temporary SPI slot30, after exact preflight verification of all 22 original KUL2 objects. First remote launch refused because native live dispatch **defaults to API1–2 modules**. The host source expressly permits higher versions with allow_higher_api=True. This first module was removed, with 22 originals restored. A separately serialized copy of the same 2484B code was installed, verified and launched **once** with that explicit API3 option. Firmware emitted two text reports:
- cw key EE 20wpm rx=446000000
- cw sent units=8 ms=789

The client used an 11s completion timeout and **did not receive the final live module completion event**. Subsequent static source analysis found ui_tx_end -> ui_end retains its completion screen until a key or UI_HOLD_MS=**15000ms**. The client timed out before the deliberate screen hold. The absent completion frame is **consistent with this UI policy**, not evidence of ongoing RF; do not re-run TX just to recover the acknowledgment. A fresh live post-status proved awake standby, TX OFF, FM 446MHz.

### Raw CW RF detector results

Using each receiver's own 8ms FFT-window carrier/noise baseline and an 18dB relative threshold:

| SDR | First dot | Second dot | Carrier-off gap | Peak-to-noise marks / baseline |
|---|---:|---:|---:|---|
| Desktop ~2 ft | **56ms** | **64ms** | ~184ms | 52.1 / 10.5dB |
| Surface ~200 ft | **56ms** | **64ms** | ~176ms | 47.7 / 11.1dB |

These independently captured physical on/off RF envelopes match the nominal 60ms dots + 180ms gap at 20 WPM. The signal falls back near its local carrier-off floor between dots, validating PA-gated **true CW**, not merely FM-audio Morse. After IQ mixing and a receiver-side 1kHz lowpass, plateau-to-gap complex-envelope amplitude ratio was ~**88:1** at the desk and ~**64:1** at the surface. Neither receiver clipped.

Preliminary receiver-filtered 10–90% rising edge estimates were ~0.7/1.9ms desk and ~0.8/1.7ms surface; 90–10% falling estimates ~4.5/4.5ms desk and ~4.0/4.7ms surface. These are **NOT** calibrated PA timing or spectral-mask results and differ from the direction of earlier K6 CW edge estimates: require a conducted synchronized follow-up before changing envelope shaping. Different USB/host timestamps put the two receiver events ~0.24s apart; **not a propagation delay**. Do not compare absolute sample epoch without independent clock calibration.

Evidence (private): desktop-cw-module2.npy, desktop-cw-module-run2.json, surface-cw-module2.raw/.json, cw-two-sdr-analysis.json, cw-rf-envelope-edges.json and offline analyzer sources in the same private session folder. Surface CW raw SHA256 **4e165bc81f40b7c320d0eac12ace0897b1024f6164c56964c1da9**.

## Final restoration and outstanding gates

The second temporary slot30 module was removed by the supported live installer without reboot. Postflight physical readback report physical-postflight-cw.json gave **PASS**:
- All **22 original logical library objects** byte-for-byte identical to backup; slot30 absent.
- Factory calibration SHA256 **bf770e495c9ef3ad3fd7ef7244dbff16e7180b814b2c4fa948153336326785a4**, identical to backup.
- MCU build ID unchanged, VFO A/B 446MHz FM wide, master A, radio awake/idle, TX false, battery 7.32V; locks released.
- Do **not** assert the entire 2MiB SPI is bit-identical: packed KUL2 metadata/free sectors can change after temporary install/erase; only logical objects and calibration were compared.

**Physical qualifications:** stock FM RF emitted and detected by both SDRs; actual native API3 CW PA-keyed two dots independently detected and radio restored.

**Not qualified:** the separate experimental SPI **provider-gated CW TX** (not the path tested here), measured conducted PA rise/fall/chirp/harmonics or full 10–1000Hz response [CW TX-35 issue 38](https://github.com/tcarwash/flux_radio/issues/38), safe downward-only REG36 driver / REG19 bias control, or true AM/USB/SSB TX. The latter remain disabled; simulated ideal complex-IQ waveforms are not usable as RF on the FM-only stock TX path. The far receiver's detection reinforces the need for a suitably attenuated conducted spectrum test.
