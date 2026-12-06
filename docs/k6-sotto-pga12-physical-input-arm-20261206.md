# Sotto GP0 PGA12: physical-input replay through the linked ARM pipeline

**December 6, 2026 — branch** `research/sotto-voice-stack-20261205`.
**Offline research only. No physical RF TX, flashing, SPI writes, or module install.**

## Hardware-safe status checkpoint

Read-only AIOC CDC serial `e6af84bd` over the device's existing port lock,
with **DTR=0 RTS=1 before and after opening**, returned:

- Current physical K6 build `e966028bfd0b617e`, protocol 5, API max 30,
  KUL2 arena **12,800 B**, `sotto=false`.
- Both VFOs FM wide 446.000 MHz; `transmitting=false`, `standby_idle=true`,
  battery **8.04 V** at interrogation.
- USB `1209:7388`, matching `plughw:4,0` capture/playback, and HID device
  discovered. No audio playback, HID GPIO writes or PTT command issued.
- Existing original **2 MiB** SPI backup
  `/home/tyler/flux-bench/sotto-aioc-20261205/backup-before-pga/spi-current-20261205.bin`
  SHA-256 `e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f`.
  This was a file-hash verification, **not** a new live SPI readback.

The separately pinned *research-only*, reduced-catalog ARM host image remains
76,928 bytes, SHA-256
`861e57462ccaa6c456afb50ae2bd424ab0a175ada3f44d4cfbec900d19299bc6`.
It has the 14,976-byte arena, API30 PGA sweep, GP0 fast ISR, empirical
7,500/87,260 PCM clock ratio, packed KUL2 read-only small-stack locator and
native FSK. **It omits ordinary production UI/Inbox/Scan services and must
never be flashed as a replacement for the currently working radio.**

The corrected live PGA12 Sotto module is **9,872 bytes**, with its 196-byte
RAM-micro optimization. It has **4,040 bytes of working scratch** against
3,884 required, a 156-byte research margin in the 14,976-byte arena. It
cannot be installed safely in the current **12,800-byte** on-radio arena:
that would have only **1,864 scratch bytes**, **2,020 bytes short** of the
required encoder workspace. Neither `K6_MOD_KEY` nor any physical library
operation was involved in these virtual tests.

## Recovered genuine radio microphone data

The input traces are **previously recorded radio GP0 PDM popcounts**, injected
through the AIOC at **−12 dBFS** and captured by independent RTL-SDR native
FSK RAW AIR dumps on December 5. `tools/k6_sotto_voice_physical_fixture.py`
re-decodes original complex64 IQ with blind sync + per-frame CRC and accepts
only original sample indices; it does not do RF packet repair, interpolate
missing groups, or write to the original files.

| Physical original | 1 kHz PGA12 | 2.8 kHz PGA12 |
| --- | ---: | ---: |
| Accepted original RF packets | **86/86** | **85/86** |
| Consecutive original groups used | **4096** | **2656** |
| Actual original group indices used | 0–4095 | **1440–4095** |
| Popcount sample SHA-256 | `b296402d9f1dae685e450ced268c04aeaf720299e37ae058aa2620fa51b71873` | `e07b35e61284357ce0afe1afe843e119ef464a52f4d346b2d8688fb6241342c2` |
| Source IQ SHA-256 | `efd553b5f41f4726bd47f022453348d1fa9f63b76a6cd50ae343860b595ab368` | `ba8dd9549045dbce207baa51c74644a1a2accf624dda3ef73f0509ed6b4c3427` |

For 2.8 kHz, **a missing 48-group RF packet was intentionally excluded**;
only the single actual consecutive 2656-group run remained. Repetition is an
explicit **test fixture**: the original physical 4096/2656 groups represent
approximately 44/29 milliseconds, respectively, *not continuous recorded
speech*. The harness fills each virtual 64-sample GPIO DMA group with a
deterministic pattern preserving the actual original **popcount**; it cannot
recreate the radio's lost original individual PDM-bit ordering. The actual
firmware decimator consumes the count rather than the order, and an
independently compiled Rust decimator checks every output PCM sample.

The modeled group clock is **93,050 groups/s**, inferred from historical real
captures rather than freshly measured in this work; `K6_SOTTO_GP0_CLOCK_7500`
is unchanged and production remains default off.

Original measured input quality (physical raw-group sinusoidal fit reported in
`docs/k6-aioc-gp0-voice-band-sweep-20261205.md`) at −12dBFS is still very
noisy: 1 kHz peak signal **0.675 counts** / residual **1.257 counts RMS**,
SNR **−8.41 dB**; 2.8 kHz peak **0.672 counts** / residual **1.254 RMS**,
SNR **−8.42 dB**. Similar band response is encouraging; negative raw
signal-to-residual SNR is *not* good voice intelligibility. No result here
upgrades PGA12 or the existing AGC gate to a default setting.

## Linked-ARM real-PGA12 / independent virtual FSK gates

`tools/k6_sotto_voice_module_smoke_arm_gate.py` now accepts the exact offline
PGA12 module variant. The linked host's real API30 `mod_sotto_mic_stream` C/Rust
code handles `op11` capability (`0x4750`), `op7` apply (code12), and `op1`
route-stop/restore, with real emulated RFIC register reads/writes.
The virtual RFIC's initial **REG18=0x4525** is the value measured on the
physical B-chip prior to TX, not a new physical measurement. To avoid stale
ARM return hooks falsely claiming a restore, the gate records **exactly three
fresh, matching return events** (op11, op7, op1). It requires the expected
register transitions: `0x4525 → 0x6525 → 0x4525` and all successful results.

Both physical-input cases were repeated to **32,768 half-buffer interrupts**
(262,144 captured GP0 popcounts = **2.817 seconds at the modeled rate**).
These are NOT 2.817 seconds of distinct physical audio.

| Compiled Cortex-M0 GP0 + Sotto + FSK | 1 kHz measured source | 2.8 kHz measured source |
| --- | ---: | ---: |
| All 32,768 ISR halves, zero DMA error | **PASS** | **PASS** |
| Actual ARM PCM samples | 22,531 | 22,531 |
| PCM vs. independent compiled Rust reference | **exact** | **exact** |
| RF-decoded Sotto vs. independent C codec | **exact** | **exact** |
| FDV1 frame CRC/complete session | **11/11, complete** | **11/11, complete** |
| Maximum PCM queue depth | 2/4 | 2/4 |
| Positive module return | +71 | +71 |
| PGA capability/apply/restore & REG18 | **PASS** | **PASS** |
| Callback-stack margin against page floor | **640 bytes** | **640 bytes** |

Recorded IQ, raw groups, full linked ARM/virtual RF JSON, and logs are private
under `/home/tyler/flux-bench/sotto-aioc-20261205/physical-gp0-voice-replay-20261206/`.
No user-originated RF IQ or private audio bytes were added to Git.

Tests include rejecting modified SHA, out-of-range popcounts, lost source
indices, missing frames without explicit opt-in, non-consecutive islands, and
reusing a previously exported filename. The focused KUL2/Sotto/fixture suite
reports **103 passed, 1 skipped**. Code commit: `852c803f`.

## Remaining safety gates

- Establish a release-equivalent **14,976-byte-arena** K6 firmware profile
  without removing Base+Designer+Scan+Data+Inbox and validate exact on-radio
  27-object packed library/calibration backup/restore before any flash.
- Capture actual continuous human speech and quiet microphone baseline with
  PGA12 and measure input SNR/clipping, PCM pitch and native FSK.
- Only then compare decoded Sotto voice over the second K6/AIOC and evaluate
  bounded AGC or filters. **Current 1,100-count AGC quiet gate remains the
  default and AGC itself remains opt-in.**
- The old physical **−3dBFS** 1 kHz run stopped RF around 10s (46/86 valid)
  despite a 19s intended PTT hold; root cause is still unknown and should
  not be attributed to microphone clipping without fresh RFIC/host traces.
- Verify real host PTT behavior after automatic 20s Sotto capture cutoff:
  linked emulator dekey alone does not establish safe physical key behavior.

**No physical user-store write, radio firmware flash, module install, PTT or
RF transmission occurred in this follow-up.**

## Full 20-second held-PTT PGA12 qualification — PASS

A **separate full-duration** end-to-end experiment ran the **same compiled
9,872-byte PGA12 module** against the same pinned normal-builder research
host. Virtual PTT remained held; **no operator release was required**. Actual
GP0 capture stopped at the configured 20,000-ms boundary, the codec flushed,
all FDV1 frames were sent, and the host restored the analog gain register
while safely dekeying within the unchanged 25-second lease.

The source of the virtual 20 seconds was a **repeated 4,096-group original
~44ms 1-kHz radio recording**: despite actual GP0 input noise fidelity per
64-sample popcount group, this is **not 20 seconds of independent physical
voice**, actual raw GPIO timing, or an on-radio test.

| Full 20-second ARM metric | Independently verified result |
| --- | --- |
| Modeled GP0 group rate | 93,050 groups/s (historically inferred; no new direct clock measurement) |
| Virtual PTT on at automatic cutoff | **Yes; never released** |
| Actual IRQ DMA half-buffer executions | **232,625 / 232,625** |
| Modeled capture length | **20.000000 s** |
| Compiled ARM PCM samples | **159,953** |
| ARM PCM SHA-256 vs. separately compiled Rust | `9f5963bc3ddcb1f1c9fd6ad6a022ccee7b6befa3ea6f6a75e5296ddc3370cd70`, **exact** |
| Decoded codec bytes vs. native independent encoder | **3,000 / 3,000 exactly** |
| Virtual RF FSK packets | **65 CRC-valid, 0 invalid, complete BEGIN/VOICE/END** |
| Encoded Sotto frames / module return | **500 / +500** |
| GP0 DMA fault / max PCM queue depth | **0 / 2 of 4** |
| Full RF FIFO overflows/underflows, aborts | **0** |
| REG18 PGA transition and restoration | **`0x4525 → 0x6525 → 0x4525`**, from 3 freshly observed linked ARM host callbacks |
| KUL2 resource callback stack margin | **640 B** |
| Teardown | **TX off**, GP0 PCM and raw pointers cleared, no CPU faults |
| Successful module exit | **21.381 s from module entry**, including startup/settle and final RF drain |

A separate post-integration original-PGA0 regression again passed the earlier
512-half mini-session, with **352 exact PCM samples, 3 valid FDV1 packets,
0 DMA errors, 2 encoded frames and positive return**. Research host firmware
and packed KUL2 builder source were not modified.

The complete original 76-MiB JSON and machine-generated log are retained on
the user's workstation, with a hash-verified 3-KiB summary for convenient
review (neither is committed to Git):

`/home/tyler/flux-bench/sotto-aioc-20261205/physical-gp0-voice-replay-20261206/arm-pga12-physical-1000-held-ptt-20s-v1-summary.json`

Full evidence SHA-256:
`430db2235f4071e581462263e23cd09fb1161afb2c6aac7b821ac6396f7259b0`.

### Host-arena mismatch now fails closed before artifact output

The newly added explicit `--host-arena N` option to
`tools/k6_sotto_module.py` accepts only a module that leaves the required
code/codec scratch space **plus at least 48 bytes reserve**, and does not
create an output directory when this gate fails. The 9,872-byte real PGA12
module requires **3,884 bytes scratch** with the 196-byte RAM-micro state.
At 14,976 bytes it has **4,040 bytes** available (156-byte margin); at the
actual physical 12,800-byte arena it has **1,864 bytes** (short by **2,068
bytes** including the required 48-byte margin). A build specifying the
actual 12,800-byte fielded radio is **rejected**. The compatible research
build and default compilation output remain byte-identical to their prior
9,872-byte module.

One historical 4-way fast-loop optimization without RAM-micro now has only
**12 bytes scratch margin** after the 20-second timeout fix increased code
by 36 bytes. Rather than lowering the existing 48-byte safety floor, its
regression test now correctly **expects rejection**. The RAM-micro equivalent
has **232 bytes** spare; the linked ARM/virtual RF tests continue to exercise
that variant. No ability to run arbitrary modules in the smaller on-radio
arena is inferred from this build-only gate.

**Next physical milestone** requires a release-equivalent, complete-feature
firmware profile that preserves the everyday K6 modules, packed library,
calibration, enough flash/RAM/main stack headroom, and a 14,976-byte arena.
Do not flash the 76,928-byte reduced-catalog research host merely because
these virtual tests passed. The earlier −3 dBFS run's premature RF stop
remains an independent, unresolved real hardware anomaly.

### Optional AGC and legacy fast-codec regression boundaries

The wider native/ARM regression sweep exposed older expected module hashes
that predated the **36-byte 20s automatic-capture/drain fix**. Tests now pin
the *current* compiled module bytes instead of mistakenly asserting that the
old 9,784-byte module was still unchanged. The earlier hash remains available
in Git history; no physical K6 was updated in this process.

The fast_div+history+codebook **non-micro** configuration now leaves only
**40 bytes** of scratch margin (8 bytes below the 48B gate); adding the
paired lag loop leaves **12 bytes** (36 bytes below). Both are **explicitly
rejected** and their new RAM-micro equivalents remain qualified for virtual
ARM/FSK timing comparisons, with **260B / 232B** scratch margins respectively.

Combining the optional **PGA12 with AGC** now needs another **24 bytes** even
with RAM-micro, fast history-copy and fast division optimizations; variants
with fewer optimizations are 36–76 bytes short. **No PGA12+AGC module is
currently authorized to install or transmit.** AGC-only (no PGA12) and
PGA12-only (no AGC) continue to have independent virtual codec/Fsk regression
coverage; gain-12 versus other PGA values remains a future measurement task.
The original 1,100-count AGC quiet gate is unchanged, opt-in and still not
recommended as physical voice-ready on this evidence.

Virtual FSK/ADC contention experiments explicitly distinguish a moderate
PGA12 CPU model (CPI=2.0 / 4,000 ADC cycles, Sotto CRC/codec exact and clean
REG18 restoration) from a harsher model (CPI=2.5 / 4,000 ADC cycles) that
**fills the four-block PCM queue and intentionally returns -12**. The latter
still dekeys and restores `0x4525`; it is *not* reported as a passing voice
link. These are model assumptions, not measured physical MCU instruction
costs or peripheral latencies. Regression tests must not silently increase
RF lease, bypass the fail-closed behavior or pretend that this input gain
improves SNR.

The `--host-arena` module CLI has direct test coverage for **refusal before
creating a ZIP/module directory** with the live physical **12,800B** capacity
and correct manifest fields when explicitly selecting the offline **14,976B**
research capacity. This gate refuses unsafe install candidates regardless of
whether earlier codec benchmarks used a smaller safety reserve.
