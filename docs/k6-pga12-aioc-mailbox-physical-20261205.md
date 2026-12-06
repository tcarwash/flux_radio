# K6 PGA12 AIOC serial meter: real hardware qualification

**December 5, 2026 PT — completed physical bench work.** Radio K6
FD6818B B-chip, AIOC `e6af84bd`, K6 on the operator-confirmed dummy load,
446.000 MHz, independent prior RTL-SDR measurements. No opening the radio.

## Why this changes the experiment loop

The previous raw-GP0 diagnostic transmitted 86 native-FSK packets carrying
4096 samples, taking about **19 seconds** of key-down and a long separate SDR
recording. The new `GP0 PGA MTR` **does not transmit raw samples**. It
captures the same 4096 64-bit GP0 popcount groups, summarizes them inside the
radio, cleans up the GP0 DMA and mic analog route, dekeys and then saves a
CRC16-bound Base64 reply in its boot-local `MIC_RESULT` serial mailbox.
The host polls command `0x86` **only after leaving Catalog for VFO standby**.
Each new measurement here used an independently watched **1.8-second HID
PTT hold**, less than the module's 2.4-second transmitter lease. The
actual 4096-sample acquisition was about **44 milliseconds**; the rest of
host PTT time was a launch/settling/cleanup margin. No SDR RF payload was
needed. The operation is not zero RF risk: PTT and the bounded TX lease are
asserted, but no native-FSK raw payload is sent.

The new meter is **not** continuous 8-kHz voice and cannot reveal speech
intelligibility, time variation, live encoder throughput, or queue loss.

## Physically installed module and preservation

Module source: `c/k6/mod/gp0_pga_mailbox.c` (API 30); source SHA256
`6a0391ea856f770ad07941b90c19e7dd1ac09cb2a0570c0f1bd70545dcd89b55`.
The installer replaced *only* previously verified KUL2 slot **25**
(`GP0 PGA RAW`) with `GP0 PGA MTR`, physically read back the complete signed
1732-byte envelope (SHA256
`ce2809b2a6c859836f35c38dd00e186972ccf88ef2a932ae720ef3407737af39`).
The radio retained **all 27 original packed library entries**, and an
independent comparison of the factory calibration block matched the full
2MiB previously backed-up SPI image. Total installed objects now: 28.
**Firmware was unchanged:** build ID `e966028bfd0b617e`, 12,800B arena.

## Actual AIOC-fed RF-bench results

Each row: 4096 genuine GP0 groups, PGA gain code 12, exact pre-route RFIC
REG18 value `0x4525` saved and later verified restored by the module,
physical HID PTT ON->OFF readbacks, and final K6 VFO standby. No samples
invented, no RF decoder errors relevant to this mailbox method.

| Stimulus at AIOC DAC | Captured duration | 1-kHz fit (counts peak) | 2.8-kHz fit (counts peak) | GP0 raw std dev | Raw min..max |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 kHz -6 dBFS | 44.7 ms | **1.293699** | 0.028202 | 1.581559 | 27..37 |
| 2.8 kHz -12 dBFS | 44.0 ms | 0.064044 | **0.654755** | 1.368216 | 28..36 |
| 48 kHz digital zeroes | 44.0 ms | 0.023167 | 0.059186 | **1.225694** | 28..36 |

The 1-kHz mailbox number closely matches the **1.293673** raw amplitude
previously obtained using full raw FSK/SRD data. The 2.8-kHz result agrees
with the prior **0.672321** count tone to about 2.6%, subject to capture
noise/short duration. These are *raw popcounts*, not volts at the mic input.
The silence measurement is a genuine **analog-microphone path noise**
baseline with USB DAC zero samples, not the acoustic noise of a live
microphone and not the post-decimator 8-kHz PCM RMS; it cannot directly set
an AGC threshold without a longer, properly timed PCM capture.

Saved private raw results (no downloaded user artifact):

- `~/flux-bench/sotto-aioc-20261205/backup-before-pga/gp0-pga12-meter-1000hz-m6db-20261205-03.result.json`
- `~/flux-bench/sotto-aioc-20261205/backup-before-pga/gp0-pga12-meter-2800hz-m12db-20261205-02.result.json`
- `~/flux-bench/sotto-aioc-20261205/backup-before-pga/gp0-pga12-meter-digital-silence-20261205-02.result.json`

## New guarded procedure and an important UI lesson

`tools/k6_gp0_pga_mailbox_one_radio_trial.py` enforces an immutable
per-test marker before PTT, exact radio build/USB identity/module and LCD
screen match, correct 446MHz VFOs, 7.8V minimum battery, complete SPI
snapshot and original 27 library entries, no concurrent AIOC serial owner,
HID hardware-off PTT verification and a host watchdog. It will **never
automatically repeat a consumed PTT test**.

Catalog holds the firmware's module/SPI service busy. Initial attempts to
read library and mailbox in that UI correctly returned busy. One 1-kHz
run was safely recovered **without retransmitting** by sending EXIT and
reading command 0x86 from VFO standby. The guarded runner was corrected to
support the persisted top-level menu cursor and persisted Catalog 11/12
selection; it never guesses unknown screen states. If a test ends on an
unexpected LCD it refuses instead of blindly launching a different module.

## 14,976B live Sotto host memory gate: BLOCKED

Built a full firmware candidate without flash or install:

- Build ID `0fd11c996541c6a2`, SHA256
  `e637da240efcb49f65f8204beabfd1d8de6b54dacb3f91363f3223d2be4430ec`
- Linked ELF and 110920-byte `.bin` verified **byte-exact**.
- Arena 14,976B; PGA12+AGC+RAM-micro+fast divider+history copy
  Cortex-M0 voice module 9968B; calculated encoder scratch headroom 60B.
- **Main stack reserved only 2780B** (strict floor: 4096B).
- **RAM0 free only 60B** (strict floor: 256B).

`tools/k6_sotto_large_arena_preflash_gate.py` verifies this exact ELF/image
pair, read-only SPI backup and rollback firmware checksums, module scratch,
main stack and RAM0; it returns **BLOCKED** (exit code 3) and writes its
immutable report under the candidate firmware directory. Disabling packet
mailbox to improve headroom was rejected by an existing API31 resource
build dependency. This firmware is **not approved to flash**; weakening the
stack or RAM0 safety threshold to make it installable is not acceptable.
No live Sotto speech audio was transmitted or received in this experiment.

## Next engineering targets

1. Reclaim at least 196 bytes of protected RAM0 and 1316 bytes of main
   stack reservation **without reducing the required 14976B module arena**.
   This requires memory-layout profiling and linked-ELF tests rather than
   simply shifting static buffers into the already occupied protected RAM.
2. Re-run full ARM/interrupt/stack stress suites on a repaired image, then
   controlled attended physical boot with existing stock recovery method.
3. Run recorded AIOC speech through PGA12 GP0 into continuous Sotto,
   quantify producer/codec/FSK queue losses and listen to decoded speech
   using the second receiver. No claims of human-speech quality yet.
