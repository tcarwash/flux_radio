# Flux 70 cm MICIN API-26 feasibility checkpoint — 2026-11-21

**Outcome: FD6818B module-TX can enable MICIN ADC and the three TX
voice-filter bypass bits while the PA is off, then restore normal RX.
The API-26 live-RAM lab loop works on physical radio without SPI writes.
A 26-ms startup RF pulse is measurable with the RTL-SDR. Actual external
4-FSK injection/modulation has NOT been tested.**

Worktree: `/storage5/dev/flux-modulation-lab`, branch
`research/modulation-micin-70cm` (independent from ongoing CW and GP0).
Built on the shortened FM-tail baseline (`SEND_TAIL_HOLD_MS=60`).
No changes to `research/tx-injection` or its CW algorithm.

## One optional MICIN TX path, not a generic unrestricted API

The pre-existing `apply-micin-tx-api.py` appends API slot 26,
`micin_tx(enable)`: specifically the 0x4829 B chip, only after a
guarded `tx_on`, only when TIM14 independent TX watchdog is ready,
and only with PA disabled when enabling. It toggles MICIN ADC bit2 of
FD6818B `REG_30` between known TX values:

| State | REG_30 |
|---|---|
| Normal RX | 0xBFF1 |
| Normal module TX, mic ADC disconnected | 0xC1FA |
| Lab module TX with MICIN ADC connected | **0xC1FE** |

TX voice-filter bits 0–2 of `REG_2B` disable preemphasis, LPF1 and
300-Hz HPF. On this hardware, RX `REG_2B=0x0300`; an earlier RX-only
physical test validated `0x0300 -> 0x0307 -> 0x0300`.
No undocumented writes to `REG_7E` DC-cancel or to Quansheng
BK4819-specific MIC AGC/ALC addresses were made.

### Restoring the high-API temporary-module dev loop

Normal Flux live RAM accepts only API levels 1–2, even when firmware
has higher-level installed library modules. A new experimental
compile-time `K6_LAB_RAM_API26=1` gate extends `km_live_verify`
to API 1–26 **only in the cable-only MICIN lab build**; ordinary builds
remain 1–2. The builder now requires `K6_MICIN_TX=1`,
`K6_LIVE_SERIAL=1`, `K6_LEAN_TXDOG=1`,
`K6_RAM0=stack`, `K6_SERIAL_TRANSPORT=1`,
`K6_OTA_SERVICE=0`, and no packed user-store mode.
The C verifier, Rust callback table and capability API ceiling align.

The host `LiveLink.run_ram` still rejects level>2 by default.
For experiments, `allow_higher_api=True` requires matching
cable-only firmware and a sufficient API level. The CLI additionally
requires both `--allow-higher-api` and
`--confirm-attended-bench`. The test modules are compiled to
position-independent Thumb and uploaded as one typed
CRC32-checked standalone envelope. Firmware verifies image length,
ABI, serialization/replay and callback permission before one native
execution. No SPI library writes are required. No unsafe options
are enabled in the normal firmware build.

The actual flashed lab image:

```text
Firmware:
  /tmp/flux-modulation-micin-api26-ram-20261121/flux-fd6818b.bin
Build ID: e13e8557d54fdc04 (physical radio matched)
Bytes: 100672
SHA256: ca01cd14268a677beddca0eecc7a6932b8479f935457c35fa33fb8550ce9afd8
```

The saved local rollback image (`API25` with 60-ms voice tail) is
`~/flux-bench/modulation-micin-20261121/rollback-api25-tail60.bin`,
SHA256 `3a9c5743103cb157e5111bda57de7e541b776d512feff4422f5fa46139398f20`.
The external SPI backup remains separately at
`~/flux-bench/tx-tail-20261121/spi-before.bin`. It is a 2-MiB
external SPI image, **not a backup of internal MCU firmware**.
The current API26 firmware copy is
`~/flux-bench/modulation-micin-20261121/api26-micin-lab-ram.bin`.

## Physical experiment 1: RX-only refusal

`c/k6/mod/txmicstate.c` (283-byte RAM module) ran while the live
VFO was temporarily tuned to 433.500 MHz FM and the radio was in RX.
Result=1, reports:

```text
MICIN26: RX gate blocks enable; regs unchanged
MICIN26: RX only; no RF
```

It validated the B chip ID, baseline RX/AF-filter state and verified
that `micin_tx(1)` was refused while not transmitting. It restored
VFO A to 146.560 MHz, left `transmitting=false`. Saved JSON:
`~/flux-bench/modulation-micin-20261121/txmic-rxonly-probe.json`.

## Physical experiment 2: brief TX transition, PA-off MICIN

The deliberately armed wrapper `c/k6/mod/txmicstate_lab.c` (751-byte
RAM module) shares the same RX and RF guards. With a physically
attended, previously working antenna-to-antenna bench and a
300-ms bounded module `tx_on`, the module:

1. Entered **low power** module TX at 433.500 MHz FM (can briefly
   radiate during the transition), then immediately `tx_pa(0)`.
2. Verified PA control off (`REG_36` PACTL flag clear) and
   TX MICIN-disconnected state `REG_30=0xC1FA`.
3. Called firmware-owned `micin_tx(1)` and read back **0xC1FE**.
4. Set and read back TX voice-filter bits
   `REG_2B |= 0x0007`; waited 20 ms with PA disabled.
5. Verified MICIN remained enabled and PA remained off,
   restored the exact filter, switched MICIN off, called
   `tx_off`, verified RX `REG_30=0xBFF1`, original filter
   and `REG_7E` unchanged.

The first probe and one later instrumented repetition both returned
result=1 with:

```text
MICIN26: RX gate blocks enable; regs unchanged
MICIN26: PA OFF, MIC+AF toggled, RX OK
```

Live status after each: idle RX, transmitter off, original 146.560 MHz
VFO restored. Reports saved under
`~/flux-bench/modulation-micin-20261121/txmic-paoff-probe.json`
and `txmic-paoff-rfcheck.json`.

No analog microphone source, test tone, PCM signal or 4-FSK waveform
was supplied. This test proves the B chip register/control path, not
M17 viability, audio bandwidth or modulation response.

## SDR pulse measurement: avoiding a false negative

First concurrent SDR capture requested 8 seconds but the capture
utility enforces 0.25–6 seconds; that attempt recorded **no IQ**.
The separately guarded repeat used 6 seconds at RTL2838/R820T
1.024 MS/s, tuned to 433.750 MHz and gain 0 dB,
recording 12 MiB of interleaved unsigned byte IQ.
SDR capture succeeded with **no clipping**.

The legacy 8192-FFT-window wide-search analyzer detected no
long burst and only ~3.15 dB maximum wide-search bin elevation,
which would misleadingly suggest silence. Our targeted
`tools/k6_micin_rf_edge_analyze.py` evaluates **2-ms** Hann FFT
windows, searches near the known nominal 433.500-MHz radio carrier
as observed by this RTL-SDR (about -280.375 kHz from SDR center),
and compares with local spectral flanks ±35–65 kHz.

| RF-edge measurement | Result |
|---|---:|
| FFT time window | 2 ms |
| Local threshold | 15 dB vs adjacent flanks |
| Consecutive bins meeting threshold | 13 |
| RF event duration | **26 ms** |
| Event interval in IQ file | 3.040–3.066 s |
| Peak local bin rise | **+22.51 dB** |
| Apparent offset, uncalibrated | -280.500 kHz (2-ms FFT bins) |
| SDR clipping fraction | 0 |

The old 433.500-MHz FM capture showed the corresponding signal
near -280.375 kHz. The relative offset is consistent to the
500-Hz short-FFT resolution; **neither reading calibrates the
K6's actual RF frequency**. Only one burst segment met the
minimum contiguous detection threshold. The data support a
brief startup key-up while module TX transitions to PA-off, then
**no sustained detectable RF at this SDR sensitivity**.
They do NOT prove that PA-off leaks absolutely zero RF,
that the antenna impedance/SWR is correct, or that another
harmonic or sideband is absent.

All artifacts retained persistently on the developer's computer:

```text
~/flux-bench/modulation-micin-20261121/
    txmic-paoff-rfcheck.json
    txmic-paoff-rfcheck-sdr-iq.npy
    txmic-paoff-rfcheck-sdr-metadata.json
    txmic-paoff-rfcheck-rf-edge-analysis.json
```

Raw RF IQ SHA256:
`398f8e4bc9c736f92e762a74757897540e7d2277455d077d90163e055dbcf038`.

## Tests and limitations

- New short-burst analyzer synthetic tests: **7 passed**
  including 26-ms positive, noise-only, isolated-spike rejection,
  malformed files and frequency-offset validation.
- High-API lab source/host gates and MICIN/timing integration:
  **41 passed** in the focused initial suite.
- Opt-in compiled-firmware emulator: **3 passed**, including
  direct RAM execution of an API-26 module. The emulator's default
  model is not a real FD6818B; the probe fails closed on chip identity.
- RAM module C builds (283 and 751 bytes), unchanged non-lab ABI.
- Physical RX-only and PA-off experiments returned 1; no unexplained
  TX hang or SPI library mutation occurred.

The radio's existing microphone jack and current USB programming
lead share a 2-pin accessory interface, and **there is no verified
isolated MICIN analog injection fixture**. The PC has HDA analog
playback but the JMTek USB PnP audio device is capture-only.
There has been no measured MICIN bias, voltage limit, DC coupling,
AC-frequency response, modulation index, harmonics or occupied
bandwidth in this experiment.

**Next feasibility gate:** connect a reversible, measured and
isolated MICIN input signal. Use the 1-kHz reference tone and
attenuated SDR on a rated load/coupler before a 4800-symbol/s
Gaussian BT=0.5 signed 4-FSK baseband waveform. Examine whether
real radio audio coupling passes symbol plateaus and whether
TX filter bypass improves the recovered frequency eye.
Don't claim a working M17 radio mode until those real IQ
measurements exist. If the MICIN path can't pass low-frequency
baseband, revisit alternative TCXO/2-point modulation and
native-chip approaches.

**End-of-session radio expectation:** 146.560 MHz FM idle RX
on experimental build ID e13e8557d54fdc04, battery ~7.46–7.48V.
