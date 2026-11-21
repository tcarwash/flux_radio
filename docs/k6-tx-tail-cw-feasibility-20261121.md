# Flux K6 voice-tail and CW break-in timing feasibility — 2026-11-21

**Live result: 70 cm carrier duration fell from ~408 ms to ~160 ms,
with the 55.1-Hz FM tail still present and the radio returning to RX.**

Research worktree: `/storage5/dev/flux-tx-tail-feasibility`
Branch: `research/tx-tail-cw-feasibility`, based on 70 cm RF
checkpoint `c7349e4`. This is not yet merged into main or CW worktrees.

## Source audit: is the 300ms tail from Flux?

Yes. In the pinned Aura FD6818B port's
`src/device/radio.rs`:

```rust
const SEND_TAIL_HOLD_MS: u32 = 300; // baseline
pub fn end_tx(&mut self, syst: &mut SYST) {
    // optional roger tone omitted
    if self.tail_elimination {
        self.fd6818.send_tail(syst, true);
        delay::ms(syst, SEND_TAIL_HOLD_MS);
        self.fd6818.send_tail(syst, false);
    }
    // optional repeater release delay omitted
    self.enter_rx(syst);
}
```

The FD6818B driver programs `SEND_TAIL_WORD=0x0471`,
documented as a **55.1-Hz subaudio tail tone**, rather than
instantly dropping the RF power. The normal FM `App::set_ptt(false)`
calls `radio.end_tx()`. On both the earlier 2 m and 70 cm captures,
150 ms of requested PTT led to ~400 ms of received RF, with
a strong 55.1-Hz tone near shutdown.

The *ordinary CW* path does not call this method.
`app/tx.rs::set_cw_key(false)` calls
`radio.cw_carrier_off()` (FD6818B `pa_off`) immediately, then
`radio.cw_key_off()` (RFIC tone off and IDLE). The independent CW
break-in hang permits later keystrokes to reuse the TX configuration
before returning to RX. Its baseline constants were:

| Mode | Original source | Research build |
|---|---:|---:|
| FM tail tone hold | 300 ms | **60 ms** |
| CW Full break-in | 120 ms | **60 ms** |
| CW Semi break-in | 800 ms | **300 ms** |

CW times are `TICKS_PER_SECOND=100` units. The CW Full and
Semi values are post-key-up **TX/RX state hangs**, not necessarily
radiated carrier delay. They can affect turnaround feel.

In *CWF*, the release branch calls `keyed_tone_off()`, whose
FD6818B `tx_single_tone_off(syst,true)` restores the TX RF path.
Therefore a CWF signal can keep an RF carrier up between tone
elements for the full break-in hang: a separate plausible cause
of the user's long holdover observations. This needs a future
mode-specific RF capture before asserting exact time on air.

CW envelope clicks, distortion, oscillation, and sawtooth
behavior observed in the parallel `research/tx-injection`
experiments are **not** fixed or retested by merely changing
the tail/hang constants. That branch was not touched.

## Experimental source and build

Added a repeatable, offline-applicable source patch
`firmware/k6-aura/apply-tx-tail-timing.py` and wired it into
`build-fd6818b.sh` immediately after the established
`apply-cw-hang-timing.py` overlay. It is isolated in this
research branch; it does not write flash, and it is
idempotent over a rebuilt source checkout.

Default parameters:
`K6_FM_TAIL_MS=60`,
`K6_CW_FULL_HANG_MS=60`,
`K6_CW_SEMI_HANG_MS=300`.
All values can be altered at compile time in 10-ms increments
within validated bounded ranges. This is **not** a user-facing
runtime setting, and is not yet a final design recommendation.

Build (from this checkout):

```sh
K6_OUT=/tmp/flux-tail-lab-build-20261121 \
K6_LIVE_SERIAL=1 K6_RAM0=stack K6_SERIAL_TRANSPORT=1 \
K6_SCAN_SERVICE=0 K6_LEAN_TXDOG=1 K6_MICIN_TX=0 \
K6_OTA_SERVICE=0 \
K6_FM_TAIL_MS=60 K6_CW_FULL_HANG_MS=60 \
K6_CW_SEMI_HANG_MS=300 \
sh firmware/k6-aura/build-fd6818b.sh
```

The pinned upstream revision, C/Rust toolchain and independent
TX watchdog remained in the existing Flux build configuration.

```text
Image: /tmp/flux-tail-lab-build-20261121/flux-fd6818b.bin
Bytes: 100508
SHA-256: 3a9c5743103cb157e5111bda57de7e541b776d512feff4422f5fa46139398f20
Build ID: 3dde476427b9af8a
```

A standard `k6_install.py flash` from the research worktree
was explicitly performed. It reached 99/99 KB, reported success,
and the radio rebooted into live serial. The reported
build ID **exactly matched** the newly compiled image.
No new module was installed, and no direct SPI flash write
was performed as part of the timing experiment.

**Backup/recovery:** Existing external SPI backup, including
factory calibration, stored persistently at
`~/flux-bench/tx-tail-20261121/spi-before.bin`
(SHA-256 starts `ab356d396b01f234`; complete checksum in
preceding MICIN report). The backup does not include the previous
internal MCU firmware. The old running MCU build ID was
`cf263869cc4f6d7e`; a matching archived binary was not located
among 308 candidate images, so **exact original-image rollback
was not established**. A different known-good build would be
needed if a firmware restore were necessary.

Post-flash read-only checks compared three regions against the
saved SPI: `0x8000..0x807F` VFO records,
`0xF000..0xF1FF` PA/calibration, and
`0x100000..0x1000FF` external user sector;
**all byte-for-byte unchanged**. Radio retained memories,
VFO A 146.560 MHz and VFO B 147.180 MHz. No full 2-MiB
post-flash SPI comparison was performed.

## Physical controlled UHF FM RF trial

Used existing tested one-shot capture tool
`tools/k6_sdr_ptt_70cm.py`, on 433.500 MHz FM.
For the previous image and shortened image,
identical nominal 150-ms leased live-serial PTT,
RTL2838/R820T center 433.750 MHz,
1.024 MS/s fixed gain 0, no SDR ADC clipping.
The receiver's combined frequency offset was
again -280,375 Hz from the SDR LO, consistent with
the earlier 70-cm bench but not a calibrated
transmitter frequency measurement.

| Result | Earlier baseline | Short-tail firmware |
|---|---:|---:|
| Requested PTT hold | 150 ms | 150 ms |
| Compiled FM tail constant | 300 ms | 60 ms |
| Measured RF >10dB | **408 ms** | **160 ms** |
| Measured peak band power over baseline | +45.15 dB | +44.97 dB |
| SDR ADC clipping | 0 | 0 |
| Post-test transmitter state | Off / RX | Off / RX |

Reduction of approximately 248 ms (61%) is consistent
with the **240-ms reduction in the programmed tail**.
Do not equate the SDR-detected burst duration
with the exact PTT hold + delay sum: the leased
radio/main-loop start and release timing, RF threshold
and FFT windowing differ from the host's requested
150-ms hold. The important evidence is the
side-by-side change under a matched script.

Additional offline instantaneous-frequency
analysis (carrier-mixed and decimated to 16 kHz)
of the **final 60ms**:

- Old 300-ms voice tail: ~617 Hz fitted 55.1-Hz
  frequency-deviation amplitude; initial 60ms ~3 Hz.
- New 60-ms voice tail: ~466 Hz fitted 55.1-Hz
  frequency-deviation amplitude; initial 60ms ~3 Hz.

These are short-window fit estimates, not
spectrum-analyzer-grade modulation measurements.
They do establish that the characteristic
55-Hz tail remains on-air in the new build.

All raw recordings and JSON summaries have been
copied from `/tmp` to a private, persistent
directory on the developer desktop:

```text
~/flux-bench/tx-tail-20261121/
  70cm-original-300ms-tail.npy
  70cm-original-300ms-tail.json
  70cm-new-60ms-tail.npy
  70cm-new-60ms-tail.json
  spi-before.bin
```

The actual RF load, SWR, forward power, calibrated
output deviation, and TX harmonics have not been
measured remotely. The prior session's desk
arrangement was antenna-to-antenna RTL reception,
not a certified attenuated conducted RF bench.
Only one new UHF burst was transmitted. RX VFO
was immediately restored and live status read
successfully after the test.

## Acceptance and caveats

- Source-patch tests passed **9/9** and confirm
  60/60/300, idempotency, invalid setting rejection,
  and separate CW/FM paths.
- Broad compiled-image + CW test run:
  **44 passed, 1 skipped, 1 failed** with the API26
  inert test deselected. The one failure,
  `tests/test_k6_cwid.py::test_listener_screen`,
  raised a Unicorn `UC_ERR_READ_UNMAPPED` and
  reproduced *identically* on the untouched baseline,
  not introduced by this timing patch.
- Host PTT and related tests run separately:
  **19 passed, 3 skipped** when the optional compiled PTT
  image was not supplied. A further run with
  `K6_SIM_PTT_IMAGE` pointed at this compiled
  firmware passed **3/3** hardware-state PTT
  simulation tests (token ownership, explicit release,
  autonomous lease expiry).
- The compiler emitted numerous existing dead-code,
  unknown-cfg and static-mut warnings, but
  successfully linked the complete 100,508-byte image.
- Physically: image boots, live build ID matches,
  short PTT works, RF turns off, VFO restored,
  selected SPI records byte-identical.

The next *CW-specific* physical experiment should
capture the actual hand key or paddle in both
CW and CWF, with an SDR simultaneously recording
the RF envelope and 55-Hz tail. Check that
ordinary CW PA is truly off between elements,
that CWF carrier stays up only for the intended
short hang, and that TX watchdog and frequency
change remain safe. Do not conflate these
carrier timings with CW clicks/shape/distortion:
those require separate short-window IQ waveform
and audio spectral inspection.

## Exit state

Running experimental image **3dde476427b9af8a**
on the physical FD6818B K6. VFO A at
146.560 MHz FM, VFO B at 147.180 MHz stored
memory, idle RX, `transmitting=false`, battery
approximately 7.43 V. All local research
worktrees are independent of ongoing CW
`research/tx-injection` and GP0 work.
