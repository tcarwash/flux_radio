# Flux as a general-purpose SDR receiver (SoapyK6 proposal)

Status: design note, not an implemented or calibrated SDR interface.

## Goal
Expose Flux/K6 as a receive-only SoapySDR source for SDRangel, OnAir, sig_id,
SigMF recording and optionally SoapyRemote. Keep the device-specific transport
and DSP separate from applications. Preserve normal handheld operation and
avoid changing the ongoing Sotto/CW bench experiments.

## Starting point
See [serial IQ lab](k6-serial-iq-lab.md) and [IF streaming](k6-if-streaming-wspriq.md).
Historical passing captures: ~11.6 kcomplex/s (8-bit, ratio 8, 500 kbaud),
~22 kcomplex/s (packed 6-bit, ratio 4, 500 kbaud), ~2.9 kcomplex/s (115200).
These are measured throughput results, not calibrated usable RF bandwidth.
The physical A6 extension (0x70 request, 0x69 samples) differs from the host-only
K6IQ framing prototype. Reuse the actual capture parser and regression fixtures.
Current lab sessions are bounded to 10 seconds, may restart the radio, and
measure an imperfect source clock. Do not stitch sessions and claim continuity.

## Proposed stages
1. Host parser and finite capture/replay adapter, with CRC, sequence, source
   index, timestamp wrap and gap validation. Preserve measured rate, capture
   metadata and explicit loss status. Synthetic and historical fixture tests.
2. Firmware RX-only continuous acquisition, explicit start/stop, status and
   watchdog cleanup, exclusive lease of serial/GP0/DMA/timer/RF resources.
   Restore prior tuning/filter/UI state on stop or disconnect, never key PTT.
   Avoid flash or firmware changes while other bench work owns the radio.
3. Stable output sample clock via timestamp-driven host resampling; characterize
   drift/jitter, clock wrap, filter droop, alias/image rejection, spectral
   orientation, usable bandwidth, phase fidelity, dynamic range and clipping
   using controlled RF test signals. Prefer 8-bit mode for fidelity and
   packed 6-bit when throughput matters. Benchmark AIOC serial independently
   of the previously qualified Prolific cable.
4. SoapyK6 driver: explicit stable serial path, RX-only stream, CF32 conversion
   and truthful supported sample rates/bandwidth, retune discontinuities,
   timeout/overflow handling, frequency and filter settings with readback.
   Report unsupported capabilities rather than fabricate gain or timestamps.
5. Optional scanner/spectrum sweep/RSSI controls and telemetry (noncoherent
   sweep data separately from IQ), pause/resume arbitration, portable network
   serving through SoapyRemote and sig_id acquisition integration.
6. Validate multi-minute streams, stop/reconnect/retune and other Flux module
   coexistence; test SDRangel/OnAir at narrow sample rates. No changes to
   default firmware bundles until resource budgets and regression gates pass.

A narrowband SDR cannot reconstruct spectrum outside its physical IF passband.
Do not conflate audio-derived analytic signals with the GP0-derived IF stream.
