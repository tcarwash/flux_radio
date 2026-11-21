# Flux FD6818B / RTL-SDR hardware checkpoint: normal FM carrier, not MICIN 4-FSK

Date: November 21, 2026. Research checkout
`/storage5/dev/flux-mobilinkd-bypass-audit`;
branch `research/mobilinkd-bypass-audit`.

**Experiment result:** Real VHF RF transmission, SDR I/Q recording,
and confirmed de-key through Flux live-serial PTT. Discovered the
stock 300-ms voice-tail hold, directly confirmed by the 55.1-Hz
tail-elimination subaudio in captured RF. **Not** a test of external
MICIN audio, flat modulation, or a Mobilinkd 4-FSK packet.

## Radio and safeguards

- Real chip: FD6818B 0x4829, VFO A 146.560 MHz FM/WIDE.
- Current physical image advertises module API **25** and leased remote
  PTT, **not** experimental MICIN API 26.
- The new compiled API26 image at
  `/tmp/flux-micin-lab-firmware-v2/flux-fd6818b.bin` was NOT flashed.
  The attempt to invoke remote flashing was blocked by connected-computer
  safety controls; no workaround was attempted.
- The previously documented November 19 setup was antenna-to-antenna
  SDR reception, not a calibrated RF coupler, dummy-load attenuation
  path, power meter or SWR measurement. We cannot verify the physical
  antenna's present connection from software. For **future** RF tests,
  the single-shot script requires a second explicit load confirmation.
- One 150-ms live-serial PTT burst requested using the 800-ms
  token-bound lease; no retries. The host attempted the matching
  release and verified `transmitting=false` and `standby_idle=true`.
  The receiver subsequently settled to approximately -90 dBm.
- Radio reported 7.35 V before and 7.34 V immediately after the key-up;
  7.36 V in subsequent idle status. No current, PA temperature,
  antenna match, harmonics or absolute RF power were measured.

## Original-radio SPI preservation

The existing non-rebooting Flux live-serial path read all 2,097,152
bytes from the connected radio, including radio-specific calibration:

```text
/tmp/flux-micin-bench-20261121/spi-before.bin
SHA256 ab356d396b01f23440d513eda429e33f5edfc326d2cafd6837c39af3158ec619
```

This is *external* SPI data, **not** a snapshot of the currently
flashed internal MCU firmware. Do not check it into source control or
assume that it can itself restore the running firmware.

## RTL-SDR control/baseline

Attached Realtek RTL2838/R820T, `librtlsdr.so.0`, manual tuner gain,
1.024 MS/s, 8-bit interleaved I/Q. No Soapy Python or `rtl_sdr`
executable was required; `tools/k6_sdr_rx_baseline.py` uses ctypes.
Read-only IQ baselines were saved for 146.560, 433.500, 162.550,
and 100.700 MHz at 0 dB; separate 29-dB trials at the final two.
Those recordings showed no clipping or strong carrier at the specified
times; do not mistake that for an authoritative clear-channel survey,
nor infer the antenna input is calibrated or sensitive. The NOAA
signal previously heard on the K6 was not independently decoded by
the SDR during this session.

Raw captures and JSON metadata:
`/tmp/flux-micin-bench-20261121/rtl-baseline-*.{npy,json}`

## Single VHF PTT test

Source: `tools/k6_sdr_ptt_smoke.py`. The hardware trial used the
program's original `--one-shot-ptt` gate. Future reruns additionally
require `--confirm-antenna-load`. It refuses non-FM/wrong VFO,
busy/transmitting/squelch-open or low-battery states, rejects
pre-existing output captures, and never retries TX after a failure.

```text
Requested PTT hold:                  150 ms
SDR-received RF burst >10 dB:      ~400 ms (0.560–0.960 s in 4.5-s IQ)
Carrier peak from SDR center:      -10,125 Hz
Strongest FFT bin over baseline:   +40.3 dB
Integrated narrow-band power rise: +30.2 dB
SDR ADC clipping:                  none
Radio after test:                  RX, no TX, VFO unchanged
```

The observed frequency offset is that of **the combined RF system**
and SDR local oscillator; it is not an independently calibrated
transmitter error. Relative dB here is **not dBm, watts, deviation
or FCC emission-mask evidence**.

The remote PTT protocol released normally. Its **RF ON time**
lasted longer than the requested 150 ms because the ordinary
voice-FM `App::set_ptt(false)` calls `Radio::end_tx()`, which has:

```rust
if self.tail_elimination {
    self.fd6818.send_tail(syst, true);
    delay::ms(syst, SEND_TAIL_HOLD_MS); // 300 ms
    self.fd6818.send_tail(syst, false);
}
self.enter_rx(syst);
```

`SEND_TAIL_HOLD_MS=300` and `tail_elimination=true` by default.
The FD6818B driver programs `SEND_TAIL_WORD=0x0471` as the **55.1-Hz
subaudio tone**, held during that delay. The measured 150+300ms
predicted carrier time is consistent with the ~400ms active interval
within an 8ms FFT window and serial/main-loop timing uncertainty.

To cross-check the audio behavior, a separate read-only FM phase
demodulation of the recorded carrier, decimated to 16 kHz, found the
late (0.72–0.91s) modulation's strongest low-frequency components
at about 53–58 Hz. Relative power near 55 Hz was ~180-fold the
early (0.58–0.68s) carrier reference. This strongly corroborates
that **tail-elimination modulation is physically transmitted**.
It does not characterize the entire RF output spectrum.

Raw capture:
`/tmp/flux-micin-bench-20261121/rtl-single-ptt-146560000.npy`

Metadata:
`/tmp/flux-micin-bench-20261121/rtl-single-ptt-146560000.json`

Offline reproducibility:

```sh
cd /storage5/dev/flux-mobilinkd-bypass-audit
python3 tools/k6_sdr_burst_analyze.py \
  /tmp/flux-micin-bench-20261121/rtl-single-ptt-146560000.npy
```

The analyzer passes three noise-only, synthetic carrier-burst,
and invalid-input tests. All code paths in the offline analyzer
are **receive/analysis-only**.

## Implications for Flux digital modes

1. Add a **digital TX end path** that immediately gates PA/RF and
   returns to RX without voice roger/beep, tail-elimination 55-Hz
   subaudio, or the repeater tail delay. Preserve standard FM
   voice behavior separately and still enforce the independent
   TX watchdog and host lease. An RF test should then measure
   transmitter shutdown to within the SDR time resolution.
2. The experimental `txmic4` API26 path is intentionally not
   exposed on the radio's current API25 firmware. Its module's
   normal `tx_off` cleanup is distinct from `end_tx`, but not yet
   physically verified on this chip. The level26 compiled-image
   tests pass, not real TX.
3. No audio-output lead to MICIN, ADC bias setup, or B-chip
   component/coupling verification has been demonstrated.
   The cable mechanically isolates the built-in microphone
   according to the preceding micvoice research; don't claim
   plugging a USB audio capture device enables TX injection.
4. For flat-baseband experiments, verify a reversible K-plug
   splitter and safely attenuated external audio path while
   retaining programming serial and a controlled RF load.
   Generate a 1-kHz tone first, then the
   `/tmp/flux-mobilinkd-4fsk4800-20261121` reference.
   Measure CTCSS/AGC/ALC and voice-filter influence before
   pursuing DC-cancel bypass or running on-air 4-FSK.

**State on exit:** existing firmware retained; RX at
146.560 MHz, approximately 7.36 V, no TX. No SPI write,
calibration write, firmware flash or module install.
