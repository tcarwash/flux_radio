# Upstream backports: SSB and receiver research

Baseline Flux `49de85ee`; upstream `baitisj/blowfang` pinned at `9e41354adb31f166311227d9039b07e32ab0ce82`. MIT reference code; original notice retained in root LICENSE and tools/upstream_ssb/LICENSE. This branch is HOST RESEARCH ONLY: no RF, serial, PTT, firmware build/flash or release integration was exercised. No imported gain/bias table is qualified for Flux hardware. Keep existing firmware safety gates intact.

## Completed

- Import Mini measured reference tables and phase tracker, demodulator, model and tone-grid analyzer into `tools/upstream_ssb/`. Mini data is not K6/UV21 data. The model CLI currently models bias, not the newer gain-code envelope (FS_ENVG); do not interpret it as such. Fix/validate that before comparing gain envelopes.
- Import portable C polar SSB and fractional-frequency FSK model, FFT helper, host tests and sweep tool. Host targets only; no MCU RAM/CPU/ABI budget established. PLL stepping is a model, NOT a claim the K6 PLL can accept live steps.
- Import Python PigFSK, FM repeater simulator and upstream tests. Existing `modem/fec.py` is byte-identical to upstream. The fixed AG7EW identification in the reference vectors is upstream's; before live transmission require an explicit configured local callsign and gated TX provider. Do not use imported bench site frequencies or transmit commands.
- Verified Mini selftest: 1000.0 Hz tone, 68.5 dB tone suppression, 17.1 dB synthetic voice suppression, 1.08 Hz RMS sweep error (simulation). `test_pigfsk.py` + `test_modlab_ssb_iq.py`: 19 passed; `test_ssb_polar.py` + `test_tone_fsk.py`: 25 passed, 1 skipped (missing Sotto codec2 speech fixture). Initial missing soundfile resolved with isolated venv `/tmp/flux-upstream-ssb-venv` (soundfile 0.14.0, pystoi 0.4.1); no system package changes. Strict common Makefile targets compile with -Werror.

## Work queue (not implemented)

| Priority | Upstream source | Flux action / gate |
|---|---|---|
| P0 SSB | `f0a759cf`, `88f92d37`, `8f6c53b6`, branch `docs/bk-ssb-test-plan` | Compare REG_40/held CDCSS and REG_70/held FSK against Flux TX providers. Develop a PA-off-first bounded diagnostic with independent timeouts, restore-on-failure, explicit board ID and dummy load; never run upstream hardcoded probe unchanged. Measure frequency mapping, update latency, dynamic amplitude/phase, and spectral products separately for K6B, orange FD6818 and UV21. Prior Flux TX35 bias null result `7239ff6f` means do not assume envelope control. |
| P0 model | `88f92d37` | Extend offline model to measured gain codes, settling, update-slot holds, two-tone IMD, carrier and opposite-sideband suppression; compare synthetic IQ against ideal Flux SSB and actual captures once available. No live voice promise: native mic acquisition remains unqualified. |
| P1 PigFSK | `0b77a4fd`, `e1a02aa7`, `fd79c478` | Port C receive core behind sample-service PCM provider; fuzz and test clipped/overload inputs, allocation and watchdog recovery. Upstream strong-signal freeze remains unresolved. Integrate decoded payload into Inbox only after CRC checks. |
| P1 RF/SURF | `5c689f95`, `8c6cfd19`, `a3f3d855` | Compare shared receive register sequences and board-specific semantics. Port AM FIX, fine steps and CW receive selectively; use register traces, receive-only assertions, scan/retune cleanup and per-target emulator tests. Preserve Flux K6 vs UV21 hardware distinction. |
| P1 Sotto | `7beff54e`, `d8192385` | Compare dependency pin and SLIM_SUBH/SLIM_RFFT; benchmark codec output, cycles, RAM, flash and compatibility. Do not change current dependency until tested. |

## Reproduce

```sh
python3 -m venv --system-site-packages /tmp/flux-upstream-ssb-venv
/tmp/flux-upstream-ssb-venv/bin/python -m pip install soundfile==0.14.0 pystoi==0.4.1
make -C c/common ssb_polar_host tone_fsk_host
/tmp/flux-upstream-ssb-venv/bin/python tools/upstream_ssb/mini_fmssb.py --selftest
/tmp/flux-upstream-ssb-venv/bin/python -m pytest -q tests/test_pigfsk.py tests/test_modlab_ssb_iq.py tests/test_ssb_polar.py tests/test_tone_fsk.py
```

## Physical preflight and model correction (2026-12-16)

API2 RAM-only census returned 42 on B-chip K6 (build b7e5cd5b7811c8cf, API27), R00=4829, R40=3516, R51=9037, R70=0000, R72=3065. TX off and VFOs unchanged afterward. Evidence: `docs/evidence/k6-ssb-rx-census-20261216.json`. No keyed RF or flash. Draft API3 `ssb_r40_pilot.c` compiled and passed five emulator tests, but is NOT qualified for hardware: REG08 is a two-bank write port (driver `fd6818.rs`), and a single zero read does not establish both prior halves. Do not infer restoration from flat-register emulation. SDR receives samples but logs PLL warning; tested alternate LO offsets around weather and broadcast bands without resolving a stable reference. Surface also has RTL USB hardware, but its default Python lacks SoapySDR. Resolve capture path before keying. Current module TX API may briefly enable PA before tx_pa(0); exact build watchdog and temporary slot cleanup must be reviewed.

Offline `mini_fmssb_model.py` now supports FS_ENVG using an explicit gain map and optional assumed driver bandwidth; rejects unmeasured codes and invalid envelope length. Four tests passed. Calibration is still Mini-only. No native transmitter feature enabled.

## B-chip held-FSK preflight and register bus timing

Physical API2 RAM-only diagnostics: `ssb_fsk_census.c` (535 bytes, return 70) and `ssb_fsk_bus.c` (340 bytes, return 71). Idle R3F=0800, R58=0000, R59=0000, R5A=85CF, R5B=AB45, R5C=5665, R5D=0F00, R5E=3044, R70=0000, R71=0000, R72=3065. 256 reads took 29 ms (8,828/s); 256 no-op R70=0 writes took 33 ms (7,758/s). Timing includes periodic interlocks and loop; millisecond resolution, no RF/flash and not a TX write-throughput guarantee. VFOs unchanged and standby TX off. Eight emulator tests pass. Evidence `docs/evidence/k6-ssb-fsk-bus-20261216.json`.

Held-FSK direction: reuse upstream Mini's held-ones approach but do not assume Mini R72 baud mapping applies to B-chip; compare B-chip `sotto_guard_tx.h` and `apply-configurable-fsk.py` native FSK ownership and guard logic. REG08 is not required. Require idle RX, then snapshot/restoration of R3F,R58,R59,R5A..R5D,R70,R72, with FIFO empty/IRQ ownership and no stale TX-era writes after lease loss. Existing R5A..R5D values differ from the Mini's active setup; never restore constants. First keyed experiment should verify the SDR can see a native low-power reference using a dummy load, then a PA-off held-FSK pilot, and only then evaluate phase update speed. Do not interpret the idle timing as RF modulation bandwidth.

Surface secondary RTL capture binary recovered from prior TX35 package extraction; capture generated raw bytes but ignored -n limit and timed out (exit124), PLL warning remains. Both receivers need reference validation. No radio TX or flash during this pass.

## Relative carrier reference (2026-12-16)

Operator explicitly instructed us to treat the radio as nominal and compensate the RTL offset. One guarded native low-power carrier at 446 MHz, `ssb_carrier_ref.c` (184 bytes, API3, no RF register writes), returned 72; the 650 ms maximum lease contained a ~200 ms carrier. Temporary slot30 removed and all original library objects, standby and VFO pair verified. SDR fixed 0 dB, 1.024 MS/s, LO 446.250 MHz, no stream errors. R820T PLL warning did not prevent a strong switched carrier. Median phase-fit baseband -281228.18 Hz; apparent RF 445968771.82 Hz; offset -31228.18 Hz, correction +31228.18 Hz; 58.25 dB carrier contrast, 12.15 Hz p95-p5 variation over 21 short windows. Treat offset as per-capture relative reference, not absolute calibration or pure SDR oscillator error. Do not extrapolate a fixed offset to other frequencies. `tools/ssb_carrier_offset.py` estimates and optionally corrects offline CF32 IQ; two tests pass. Nine module emulator tests pass. Evidence `docs/evidence/k6-ssb-carrier-reference-20261216.json`. Held-FSK frequency modulation is not yet demonstrated.

## Physical held-FSK frequency-control proof (2026-12-16)

One native low-power B-chip dummy-load test at nominal 446 MHz, API3 `ssb_fsk_hold_pilot.c` (1405 bytes), using the existing B-chip 1200-baud FSK path (R58=00E1, R72=3065), 33 all-one FIFO words, gain sequence 0/16/21/16/0, 650 ms host lease. No REG08 writes and no direct PA register writes. Module returned 73. Slot30 removed; original library hashes, VFOs, idle TX-off and all 14 RX census registers matched exactly before and after. Captured 1,327,104 complex samples at 1.024 MS/s with no stream errors; 0 dB fixed receiver gain.

Relative to the native unmodulated reference in the SAME capture (baseband -281237.88 Hz, inferred receiver offset -31237.88 Hz):

| Plateau | Relative frequency | Relative IQ amplitude |
| --- | ---: | ---: |
| Native carrier | 0 Hz | 0 dB |
| Gain 16 | +1093.92 Hz | +0.138 dB |
| Gain 21 | +1204.31 Hz | +0.148 dB |
| Gain 16 repeat | +1089.32 Hz | +0.179 dB |
| Gain 0 (held symbol) | +723.62 Hz | +0.163 dB |

Gain 16 repeat delta -4.60 Hz. Phase slope 95th–5th percentile spreads about 2.4–5.7 Hz within selected plateaus. The held-symbol zero gain is not the same as the unmodulated carrier. Early FSK preamble/window transitions are not suitable for calibration. This demonstrates hardware frequency control with the held-FSK route, not phase-update bandwidth, phase continuity across transitions, calibrated full gain map, or actual SSB voice. Do not copy Mini gain calibration into B-chip firmware. Next: measure more gain codes and settling, calibrate a monotonic inverse map, compare frequency-only test tone sideband suppression and then investigate envelope control. Raw CF32 and runner evidence archived under `/storage5/dev/flux-ssb-evidence/held-fsk-20261216-1797471193/`, metadata and SHA256 in `docs/evidence/k6-ssb-held-fsk-20261216.json`. `tools/ssb_held_plateaus.py` measures selected IQ plateaus with same-capture carrier offset subtraction; explicit windows are not independently time-aligned to register edges. 13 pilot emulator tests and 4 offset/plateau tests pass. No firmware flash.

## Coarse gain calibration and actual keyed update speed

Two physical dummy-load runs (both success, full library/VFO and all 14 RX registers restored) at nominal 446 MHz. Ladder API3 module 1351 bytes, return 74; selected plateau offsets, Hz relative native reference: 0=719.81, 8=899.95, 16=1080.89, 21=1192.05, 32=1441.10, 48=2165.35, 64=2889.97, 96=5792.31; repeat 16=1073.01, 0=709.22. Coarse calibration `tools/upstream_ssb/data/k6b_fskhold_coarse.json` is B-chip-only; intermediate codes are interpolated and no absolute frequency or repeat-temperature qualification. Step timing module 1517 bytes returned 75. With requested half-period delays 5000/1000/250 us, measured square-wave frequency 95.7/420.4/1139.2 Hz, i.e. ~191/841/2278 register updates/s; p90-p10 instantaneous frequency spread ~754/754/770 Hz (including estimator noise; not exact plateau swing). No appreciable roll-off at fastest tested rate; higher rates and actual phase continuity remain unproven. No firmware flash. Evidence metadata and raw IQ SHA256 in `docs/evidence/k6-ssb-{ladder,timing}-20261216.json`, raw captures and runners in `/storage5/dev/flux-ssb-evidence/`. 15 module emulator tests passed. First SSB tone remains simulation only, next actual test needs a deadline-driven gain sequence with measured slot timing rather than delay-only scheduling.

## Deadline-driven physical phase tone

Physical low-power dummy-load run, API3 module 1736 bytes, result 76. The precomputed calibrated 200-slot sequence uses gains 35/36, tick-grid 500 us (2,000/s); abort on missed deadlines, no catch-up bursts, bounded TX lease. Emulator normal/overrun checks pass. Native reference and same-capture +600 Hz virtual dial: selected settled 84 ms window yielded 1004.079 Hz (target 1000 Hz), phase-fit p95-p5 8.316 Hz, relative amplitude +0.162 dB. Hann-window integrated USB/LSB power ratio 45.80 dB over 300–2700 Hz; single tone only, not proof of complex SSB or regulatory spectral compliance. Module passed its timing check (allows limited one-tick lateness; no independently timestamped register edges). SDR capture had no read errors. Original library, VFOs, and 14 RF registers verified restored; no firmware flash. Raw IQ archived under `/storage5/dev/flux-ssb-evidence/phase-tone-20261216-1797474887/`, evidence `docs/evidence/k6-ssb-phase-tone-20261216.json`. Next test: unequal two-tone phase-only synthesis, then characterize envelope control separately.

## Physical unequal two-tone phase-only waveform

API3 module 1734 bytes, 200 slots at 2,000/s, return 77, desired tones 800 and 1300 Hz with 0.35 input amplitude ratio, virtual dial +600 Hz. Gain codes 25/26/33/34. Same capture native reference and 84 ms settled analysis window: main 801.27 Hz, second 1299.80 Hz at -17.52 dBc, distortion 302.25 Hz at -17.44 dBc, 1798.34 Hz at -39.75 dBc, integrated USB/LSB 35.61 dB (300–2700 Hz). Simulated phase-only prediction -17.08 dBc for second and -17.06 dBc for 300 Hz, 35.53 dB USB/LSB. Close agreement establishes multi-component phase synthesis; does not establish linear SSB. Ideal independent envelope simulation predicts -10.13 dBc desired second tone and -31.44 dBc 300 Hz spur, with required 6.35 dB peak-to-trough RF amplitude range. Ideal linear second tone -9.12 dBc. Faster phase sampling and envelope correction may be needed for additional distortion reduction. Existing API27 blocks REG36 writes; previous REG19 bias experiment showed negligible change. Next step is a narrowly reviewed host-owned downward-only driver gain characterization, preserving PA limits, hardware watchdog and cleanup. No raw register-write bypass, no flash in this run. Original library, VFOs and all 14 RX registers restored; no capture read errors. Raw IQ archived and evidence in docs/evidence/k6-ssb-twotone-20261216.json.

## Exciter-only envelope lab (offline build, not flashed)

Revisited historical TX35 evidence rather than repeating known APC failures. At stock PA-on, A2→9A showed negligible RF amplitude change; at reduced APC=0x94, deeper A2→92/8A produced substantial command-correlated depth but strong 125 Hz subharmonic on 250 Hz commands (commit 6c210c89 in TX35 research). With PACTL off, 22→1A gave mean -0.822 dB coherent change, roughly -43.78 dB received carrier level relative to the PA-on reference, and faster callback tests gave modest 4% fitted envelope depth to ~983 Hz (1309 Hz tentative; commit 39813351). Existing data does NOT establish 6.35 dB exciter range, independent phase/envelope response, or useful-power RF. Thus characterize the full bounded PA-off ladder before attempting combined polar modulation.

Dedicated opt-in K6_SSB_EXCITER_BENCH=1 patch, mutually exclusive with K6_PA_BIAS_BENCH, only accepts REG36 0022/001A/0012/000A/0002 under live slot30, chip 4829, 446 MHz, TX C1FA, stock bias 1041, ready watchdog, PACTL/APC already off. No REG19 changes, no enabling PA following first gain write, normal PA-off/RX restoration. Lab TX lease capped at 650ms; independent watchdog tightened to lease+100ms but TIM14 fallback may wait until wrap. The policy exhaustively tests all 65536 requested values and invalid ownership/state. Ladder module 560 bytes, nine descending/ascending 30ms plateaus; tests verify refusal in normal host model, restore/dekey, wrong-frequency refusal. Build-only script creates isolated 106984-byte image; 15896 bytes flash free. 21 Thumb tests and 2 Rust policy tests passed. The initial build failed on an ambiguous overlay anchor, then missing pinned Sotto dependency; fixed both and rebuilt. No flash, RF, calibration, or module-library changes this pass. Artifact hash and status in docs/evidence/k6-ssb-exciter-build-20261216.json. Before physical use independently review generated guard and deadline, verify exact original recovery image and backup, obtain bench qualification. Do not infer a clean SSB envelope from this offline work.

### Exciter preflight and guard revision

Original four-pack image b7e5cd5b7811c8cf matched archived build receipt and SHA256. Read-only 2 MiB SPI backup completed, calibration reread matched, all 18 module hashes and both VFOs unchanged. Backup and original firmware saved under ~/flux-bench/ssb-exciter-lab-20261216/preflight/. Independent Antigravity review 132612edac7d timed out without verdict; do not treat it as approval. Direct inspection tightened the lab's module TX entry to one live slot30 invocation at 446 MHz with nonzero lease <=650 ms, blocks keyed retune, and checks cooperative lease immediately before and after the REG36 write as well as the power switch before writing. Rebuilt lab ID 911d523bf1f53858, 21 Thumb and 2 Rust policy tests passed. Independent fallback still checks TIM14 wrap; it is not a hard 650ms RF cutoff. No flash or RF test. See docs/evidence/k6-ssb-exciter-preflight-20261216.json.
