# TX-15G — fixed-tone `REG70` gain as a dynamic FM-deviation vector

**Protocol frozen before physical RF.** The question is whether changing
the B-chip's existing first-tone gain register `REG70` can shape the
deviation of one fixed internal audio oscillator, independently of the
already measured `REG71` frequency and `REG40` global deviation settings.
This is a modulation-vector test, not a claim of direct RF-envelope AM.

## Fixed source and schedule

- One 433.500 MHz conducted dummy-load burst, one 1800 ms firmware TX lease.
- RF source: fixed 1091 Hz internal tone at `REG71=11356`.
- Hold TX PA, APC, `REG40=0x3516`, `REG71`, RF frequency, and all receiver
  settings constant. `REG40` is read and checked but never written.
- Change only `REG70`, with the documented first-tone enable and gain fields:
  `0x8000 | (gain << 8)`. Gain zero is an enabled zero-gain state (`0x8000`),
  not assumed to disable an unrelated tone path.
- Emit 48 fixed 25 ms events. The first 16 are the pilot
  `(0,60,8,52,16,44,24,36,32,40,48,0,56,20,60,4)`; the remaining 32 are
  held out `(0,60,8,52,16,44,24,36,32,40,48,24,16,56,8,32,60,0,40,20,48,12,28,52,4,36,20,56,12,44,28,0)`.
- End with tone gain zero, then restore every saved source register and
  confirm `REG40` still matches its original value.

## Frozen receiver and decision

The read-only scorer mixes the discriminator at the predeclared 1091 Hz
tone and forms a phase-independent 15 ms amplitude envelope. It fits source
period and onset only against the known 16-event pilot, using repeated pilot
gain levels to resolve timing. The pilot alone builds a monotone
gain-to-FM-deviation map. That map predicts all 32 held-out amplitudes by
linear interpolation; held-out events do not train timing or gain response.

Qualification requires a 1.20–1.80 s resolved RF interval, 24.5–27.0 ms
fitted event period, pilot gain correlation at least 0.90, repeated-gain
agreement within 15%, monotone pilot response, held-out normalized RMSE at
most 12% of full-scale response, maximum held-out error at most 22%, and
zero-gain residual at most 10% of full scale. These establish the measured
deviation response of this fixed audio tone, not the accuracy of arbitrary
waveform synthesis.

## Implementation and physical controls

- Source: `c/k6/mod/tx15g_tone_gain.c`; inert by default, with separate
  bench, RF, fixture and watchdog compile gates.
- Exact compiled RF code: 900 bytes; SHA256
  `b68402270cabbd094eec99c08d8b3af9ed6cfe3d818c3f9b6816cd6e612a5fbd`.
- Guarded one-shot harness:
  `tools/k6_tx15g_rf_bench.py`. It requires the expected B-chip/firmware,
  idle 144.390 MHz VFOs, an idle 433.500 MHz channel, an SDR baseline,
  exact test-code hash and trusted slot-30 module. It backs up the module,
  runs one bounded transmission, restores the trusted signed executable,
  and verifies both VFOs and TX-off state.
- Offline scorer: `tools/k6_tx15g_gain_analyze.py`.
- Emulator and synthetic regressions: `tests/test_k6_tx15g_gain.py`.
- No main firmware flash, calibration edit, PA/APC change, PLL write,
  `REG40` write, MICIN input, native FSK FIFO or raw SPI erase is used.

The measured value is modulation of RF instantaneous frequency by a fixed
audio tone. It is not RF PA amplitude, arbitrary complex RF I/Q, an occupied
bandwidth/emission qualification, or proof that a repeater will preserve a
new identification waveform.
