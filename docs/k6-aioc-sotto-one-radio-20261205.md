# One-K6 AIOC bench and Sotto restart — December 5, 2026

## Objective / limits

One Quansheng K6 (B-chip) connected to an AIOC (`1209:7388`, USB serial `e6af84bd`), antenna port connected to an operator-confirmed **dummy load**. A separate RTL-SDR monitors radiation/leakage from the dummy load. No second K6 and no conducted RF splitter/attenuator installed. Do not interpret the AIOC's analog mic-to-FM path as proof of native Sotto GP0 or 4800-baud 2FSK.

**No MCU/SPI flash, library mutation, radio opening, or changes to the transmitter firmware were performed.**

## Current radio (live serial over AIOC, DTR=0 RTS=1)

Read-only interrogation through the AIOC's stable by-id serial port and the existing `tools/k6_live.py` `LiveLink`, with `serial_lock` and explicit no-PTT modem signals, returned:

- Protocol 5, build ID `d51e645b7196bbc0`.
- VFO A 443,500,000 Hz, FM/wide; VFO B 446,000,000 Hz, FM/wide.
- `transmitting=false`, `standby_idle=true`, battery 8.31 V at query.
- Firmware module API max **27**, module arena **11,776B**, `sotto=false`.
- Library slot24 = `RF FSK RX`, serial 1796232519, level10; slot25 empty.
- Capability service advertises live serial status, module run, cancellation and remote keys, **but not the API30/31 services required by older Sotto GP0 TX/RX firmware**.

**Do not launch historical SOTTO GP0 modules on this radio or substitute an old firmware just to conduct this test.** Legacy November evidence described a completely different physical firmware/profile and module catalog.

## Physical AIOC audio and FM-transmit qualification

- AIOC capture `plughw:4,0` passed 48kHz/16-bit/mono. With the K6 volume knob reduced from clipping, RX-only six-second capture measured **-27.92 dBFS AC RMS, -10.06 dBFS peak and 0 clipped samples**. This confirms a working audio receive path.
- AIOC serial PTT uses the firmware's DTR=1, RTS=0 asserted combination, and deasserts DTR after a bounded test. The exact live USB AIOC firmware version was not interrogated. We explicitly set DTR=0, RTS=1 *before opening* the serial port, acquire a port lock, and use a five-second software watchdog. PTT exits to OFF in `finally`.
- FM reference test 1: digital audio **1kHz at -30 dBFS**, 1 second, with 12ms ramp. RTL-SDR received 5 seconds at center 443,375,000 Hz, sample rate 1,024,000. IQ file and JSON retained privately. A 1kHz FM-demodulated spectral line appeared while audio was playing and disappeared afterward. Measured carrier ~93,750Hz above SDR center (~443,468,750), consistent with the previously characterized ~31.3kHz tuning offset. It is an *RF/audio-system offset*, not independently proven radio RF calibration.
- FM reference test 2: identical run at **-24 dBFS**, again with PTT off at the end, SDR 5-second file complete.
- Repeatable receive-only analyzer results:

| Measurement | -30 dBFS drive | -24 dBFS drive |
| --- | ---: | ---: |
| RF-on / RF-off band power | 53.30 dB | 53.34 dB |
| FM-demodulated tone frequency | 1,000 Hz | 1,000 Hz |
| Tone / local noise PSD prominence | 38.50 dB | 32.50 dB |
| Coherently fitted 1kHz peak FM deviation | 26.16 Hz | 37.81 Hz |
| RTL ADC samples near rail | 0% | 0% |

These are **low-deviation reference audio TX tests**, not optimized voice/AFSK deviation or distortion. The two drives do not imply a reliably linear input-to-deviation calibration; AGC, mic audio path, discriminator phase noise and windowing remain confounders. No inference about GP0 Sotto quality or native FSK should be made from these FM tests. AIOC output level was 0dB ALSA mixer gain throughout.

### Tools / evidence

```bash
cd /storage5/dev/flux-tx35-driver-20261201
python3 tools/k6_aioc_probe.py --serial e6af84bd --capture-seconds 6
python3 tools/k6_aioc_tone_tx.py --serial e6af84bd # PREVIEW ONLY, never transmits
# Attended dummy-load test ONLY, after the RTL-SDR capture has reported READY:
python3 tools/k6_aioc_tone_tx.py --serial e6af84bd --execute --dummy-load-confirmed \
  --frequency 1000 --level-dbfs -30 --duration 1
python3 tools/k6_aioc_fm_iq.py \
  --iq /home/tyler/flux-bench/sotto-aioc-20261205/rtl-aioc-fm-tone-01.c64
```

The raw IQ, WAV and output JSON files live only in `/home/tyler/flux-bench/sotto-aioc-20261205/`, never in Git. Tests: `tests/test_k6_aioc_bench.py` (3 passing software-only checks).

## Sotto baseline reproduced

The correctly pinned historical worktree `/storage5/dev/flux-gp0-pcm-clock-7500-20261126` passed **32 focused tests** for GP0 PCM, fast divider, archived clock replay and virtual Sotto end-to-end. Running the latter against the current research worktree fails at setup because its Sotto submodule is at `7715cecc`, not the historical pinned `598f1bce`; this is a **test fixture / version mismatch**, not a GP0 runtime failure. We did not rewrite either pin or mutate the Sotto submodule.

Using the *actual* RF-verified 1kHz GP0 pre-vocoder WAV from Nov 26:

- 1,600 original PCM samples nominally labeled 8k, but captured over 187.6ms => **8,528.785 samples/s**.
- Original WAV's measured 1kHz signal was **937.5Hz** when interpreted at 8kHz.
- Offline fractional re-rate to true 8k produced **1,501 samples** with tone **999.451Hz**, no clipping or fabricated samples.
- Corrected playback remains noisy; the old input had approximately 16.2dB tone-to-residual SNR. Correcting the clock cannot remove aliased high-frequency noise that already entered the PCM.
- Private corrected WAV: `/home/tyler/flux-bench/sotto-aioc-20261205/clock-replay-1000-clock-8k.wav`.

## Next single-K6 implementation work

1. Reconstruct a **separate** modern Sotto-capable firmware profile with API28–31, GP0 capture, clock calibration and room for the pinned codec's state, without replacing this fielded build or its library. The current API27/11,776-byte configuration is not a drop-in Sotto host. Audit RAM0, main stack, flash and timer/serial ownership.
2. Use the already compiled GP0 clock correction, tested offline, as one isolated controlled variable. Requalify its ISR cycle budget and prevent PCM producer ring overflow. Do not conflate clock correction with anti-alias filtering.
3. After staging a known-good backup and exact firmware identity, qualify one new **single-radio** 500/1000Hz test via AIOC mic input, GP0 PCM AIR / Sotto over dummy-load RF and RTL-SDR. Preserve the RF IQ, PCM, packet CRC and GP0 fault/timing results. It requires the appropriate on-radio Sotto service and guarded module launch; merely keying ordinary FM is not that test.
4. Later, a second K6/AIOC can provide true radio-to-radio AFSK tests. Traditional 1,200-baud Bell 202 AFSK does not fit the existing real-time 66-byte/320ms Sotto native 4,800-baud framing; use re-framing or a suitable faster modem rather than claiming direct compatibility.

## References

- Hardware PTT semantics and serial: https://github.com/skuep/AIOC/wiki/Getting-Started
- Existing Sotto hardware evidence: `docs/sotto-gp0-first-intelligible-voice-20261126.md`, `docs/sotto-gp0-pre-vocoder-physical-results-20261126.md`, `docs/sotto-gp0-clock-7500-offline-20261126.md`.
