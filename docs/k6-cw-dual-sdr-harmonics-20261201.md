# Keyed CW: synchronized fundamental and second-harmonic observation

**2026-12-01 — physical radio, dummy load, no MCU flash.** The operator
authorized TX, SPI module installation and SDR use. An exact 2 MiB SPI
snapshot was already preserved at
`~/flux-bench/analog-cw-rf-preflight-20261201/spi-before.bin`
(SHA256 begins `aaf0a79398a6`).

This test reused the previously simulated **two-dot (EE), 20 WPM** CW bench
module using the existing native API-3 PA keyer at **446.000 MHz**. The
module was temporarily installed into reserved slot 30, its authenticated
image read back, and the original 22 KUL2 objects were compared to the
snapshot before installation. The installed firmware remained
`60eda3e2ee518cca` throughout; no bootloader/MCU flashing occurred.

The desktop RTL-SDR captured the near-carrier waveform at 446.250 MHz,
manual 0 dB receiver gain. In parallel the RTL-SDR on **tyler-surface**,
approximately 200 ft away, recorded 18.5 s centered at **892.200 MHz**,
manual tuner gain **20.7 dB**. Both recorded lossless 8-bit IQ and their
timestamps, sample rates and SHA256 checksums. The surface receiver was
armed before module launch, and overlap was verified.

## Results

The desk SDR independently detected **exactly two keyed RF intervals**,
each 56 ms long using 8 ms FFT windows, at approximately
**445.968625 MHz indicated** (uncalibrated RTL-SDR clock). Peak-to-local-
noise levels were **52.0** and **52.4 dB**, with no ADC clipping.
Thus the RF carrier actually keyed; the module's text reports were
`cw key EE 20wpm rx=446000000` and `cw sent units=8 ms=790`.

The distant receiver showed **no matching two-dot 892 MHz component**
above its background under this sensitivity threshold:

- Expected second harmonic from the earlier surface CW fundamental:
  approximately **891.952 MHz** on its uncalibrated receiver clock.
- Median 8 ms receiver peak-to-local-noise background: **8.46 dB**.
- Maximum searched 8 ms peak in the module's 0–2.5 s window:
  **12.57 dB**; no continuous two-dot intervals exceeded the
  background by 12 dB.
- RTL-SDR clipping fraction: **0.0**.

This is a *non-detection*, not a suppression measurement. Two ~56 ms
bursts contain far less integration energy than the ~350 ms FM test
previously producing a weak repeatable 892 MHz candidate. Antenna
response, path loss, receiver harmonic generation, time synchronization
and frequency calibration remain uncontrolled. No third-harmonic CW
measurement was attempted in this trial.

**Separate firmware issue:** After the module's two correct text reports,
the live serial client did not receive the terminal module completion
event, and correctly raised `Module completion not received; it may
still be running. Do not retry blindly.` This is a control-plane
completion/acknowledgment defect or visibility problem, **not evidence
that TX stayed on**. The script did *not* retry the command; the
module's native bounded TX lease remained the independent protection.

**Follow-up resolution (2026-12-01):** the missing terminal ACK was
caused by the bench client's 11-second timeout versus the CW module's
intentional 15-second result-screen hold. A 35-second host timeout
successfully returned the authentic `RUN_EVENT` (result 8), with the
radio and SPI content fully restored afterward. See
[CW completion and key-click follow-up](k6-cw-completion-and-keyclick-20261201.md).
No firmware protocol correction was needed.

## Physical cleanup

The reserved slot 30 was removed using the normal verified live
library-removal command. The postflight verification confirmed:

- Firmware build unchanged, module slot 30 absent.
- All **22 original SPI objects byte-for-byte identical** to the
  backup after cleanup.
- Original calibration sector SHA256 unchanged:
  `bf770e495c9ef3ad3fd7ef7244dbff16e7180b814b2c4fa948153336326785a4`.
- Radio on VFO A 446.000 MHz in **FM**, standby idle, TX **off**.
- Desktop bench and surface SDR leases released.

No default feature packs, operator's channels, firmware image, or
calibration were modified by this test.

## Artifacts / repeatability

The raw captures and run receipts are on tyler-ldesktop in:

`~/flux-bench/analog-cw-rf-preflight-20261201/cw-harmonics-20261201/`

Important files:
`desktop-cw-h2.npy`, `desktop-cw-h2-run.json`,
`cw-h2-desk-key-intervals.json`,
`surface-cw-h2-20261201.raw`,
`surface-cw-h2-20261201.json`,
`cw-h2-gate-validated.json`,
`cw-h2-postflight.json`.

The surface original IQ remains in its local
`~/dev/rtl-lab/.local/flux-dual-rf-20261201/`.
Use `tools/k6_cw_harmonic_gate.py` to re-run the SHA-checked, 8ms
window two-dot detection without accessing either radio:

~~~sh
B="$HOME/flux-bench/analog-cw-rf-preflight-20261201/cw-harmonics-20261201"
python3 tools/k6_cw_harmonic_gate.py \
 --raw "$B/surface-cw-h2-20261201.raw" \
 --meta "$B/surface-cw-h2-20261201.json" \
 --run "$B/desktop-cw-h2-run.json" \
 --fundamental-hz 445976000
~~~

Synthetic acceptance tests verify the detector reports a two-dot RF
signal while rejecting noise-only captures and altered SHA256 metadata.

## Next qualification gates

1. Repair or instrument the live module completion event on an opt-in
   emulator image, then verify on hardware without blind replay.
2. Calibrate / directly measure CW key-up envelope symmetry and sideband
   spectral energy. The earlier **desk rise 0.688–1.875 ms versus fall
   4.5 ms** estimates include receiver filtering; quantify before
   changing PA modulation/driver gain.
3. Improve harmonic sensitivity with a preselector, calibrated coupler,
   filtering, or independently characterized receiver. The FM second
   harmonic candidate is a useful reference, but it remains impossible
   to attribute the entire observed peak to the transmitter itself.
4. Pursue actual AM RF amplitude synthesis and genuine USB phase /
   amplitude feasibility separately; the current physical tests are
   CW and FM references, not AM/SSB TX qualification.
