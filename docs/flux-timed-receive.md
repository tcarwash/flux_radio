# Flux timed RX input — contract and first backend

**Checkpoint: December 9, 2026. No RF hardware touched in this pass.**
The goal is to make every feasible Flux module source-neutral, not to
retrofit another SURF-specific stream.

## Two related, deliberately separate services

1. `c/common/flux_timed_rx_hal.h`: a *future-ready*, pure-C bounded
   block interface. Source formats:
   - `FLUX_TIMED_AF_S16`: mono, little-endian signed 16-bit audio.
   - `FLUX_TIMED_IF_1BIT`: packed one-bit discriminator/IF, MSB-first.
   - `FLUX_TIMED_IQ_S16`: interleaved signed 16-bit I/Q pairs.
   - `FLUX_TIMED_TONE_GATE`: asynchronous 0/1 tone-present observations,
     **not PCM**; its sample rate is necessarily 0/0.

   Every source specifies a rational sample rate where meaningful,
   count/byte bounds, monotonic timestamps and an explicit *clock
   provenance*: host-poll, estimated rate, sample counter, or disciplined.
   Each frame marks discontinuities, overruns, synthetic test data and
   timestamp uncertainty. A consumer MUST reset phase/symbol state at a
   gap. The fake native provider test exercises format rejection,
   wraparound, sequence increments and discontinuity handling.

   This is a **contract**, not a claim that an AF/IF/IQ source is
   available on the UV-21 or K6 module API. Production backends must
   define acquire/release arbitration, bounded buffers, timing,
   diagnostics, error handling and evidence before catalog admission.

2. `c/common/flux_tone_gate_hal.h`: an immediately usable semantic
   input for timed **CW tone-present events**. It gives the userland a
   mark, tone-bank index, poll start timestamp and uncertainty flags,
   never direct FD6818 register access or MCU timers.

   The first implementation is
   `c/k6/flux_k6_tone_backend.h`, extracted from the real K6
   `CW LISTEN` module. It uses the exact 16-tone FD6818 setup
   (REG09 coefficient bank, REG24, REG3F, REG02, optional REG47 speaker
   monitor) and the established REG0B mark/tone and REG0C/REG02
   interrupt-poll flow, now private to the K6 backend. Restore remains
   the K6 signed-module host's responsibility. This is read-only RF
   monitoring except for the permitted receive-detector setup writes:
   **no TX and no persistent flash**.

`c/k6/mod/cwlisten.c` now binds that tone service, polls a typed
observation, and feeds the *same* CW decoder. The pure decoder was
moved to **`c/common/flux_cwid.h/.c`**; existing paths
`c/k6/cwid.h/.c` are compatibility wrappers preserving the module
source tree, existing native loader ABI, and common firmware links.

### Real validation versus unavailable services

- **K6 FD6818B:** CW LISTEN was already based on actual field-captured tone
  events. The refactored M0 PIC module is exercised against the
  historical recorded November 6, 2026 K6 CW traffic plus synthetic
  signals. Decoder messages and durations are compared with the
  recorded observations. This qualifies the K6 tone **poll** path only,
  not K6 analog PCM, IQ or sample-clock integrity.
- **Original K6 FD6818:** The same K6M source can compile, but its
  own tone hardware path has not been physically verified. It therefore
  advertises **no** timed RX input service yet.
- **UV-21:** Native U2M compilation/execution of the *same common CW
  decoder source* with **synthetic, explicitly labeled test input** is
  allowed in the emulator. This demonstrates CPU/ABI source portability
  of the decoder, **not actual CW reception**. The physical UV-21
  currently has a speaker/AF monitor but no verified module-accessible
  timed PCM/IF/tone-gate producer. `timed_rx_services=[]` remains
  empty in its target profile. No tone decoder should be enabled as
  live/receive-capable there yet.
- **Other targets:** The UV-380's separate HR-C6000/I2S research is
  not a validated Flux sample provider. Any other receiver must
  explicitly implement and test its own acquisition path.

`tools/flux_module_portable.py` now validates optional
`required_timed_rx_services` (among tone-gate-poll, af-pcm-s16,
if-onebit, iq-s16), against the selected target profile. Missing
services fail closed **before** module compilation or signing. The
tool's receipt records both available and required services and
remains `signed=false, installable=false`. Existing three
receive-only portable modules do not claim a sample requirement.

### K6 LCD test-harness fix

The original CW LISTEN screen regression accessed PA15 through
`km_power_switch_off()` from the *existing* K6 keypad UI. Its test
emulator previously omitted GPIOA IDR and faulted with the original
unchanged 5388-byte module too. The test now maps GPIOA with the knob
on/low, permitting the same real K6 UI to finish. This fixes a harness
omission, **not** a firmware change or a new radio capability. K6's
existing stack limits remain in effect.

## Priority next implementation

1. Characterize and physically verify where the UV-21 receiver's AF
   actually travels to the MCU, independently of the speaker amplifier.
   An available speaker does not imply digitizable audio.
2. If acquisition is demonstrated, implement a scoped, bounded sample
   producer with timestamps, restore, overruns and audibility/level
   evidence; qualify through independent recordings, not just chip
   noise or coupled GPIO edges.
3. Expose the producer to U2M modules with a **versioned optional host
   capability** (or another audited backend mechanism) without
   changing existing U2M1/U2M2 entries. Add real on-device negative
   and positive tests before enabling APRS, CW LISTEN, SAME, FT8 etc.
4. In parallel, migrate the actual shared protocol decoders and
   graphics/inputs independent of chip services; keep unsupported
   modules marked as such in the 33-module coverage ledger.

No physical radio was keyed, flashed, retuned or otherwise modified
during this checkpoint.

## December 9 follow-up: UV-21 observational acquisition probe

A bounded read-only native `rxp ?` / `rxp snap` UART diagnostic now
samples the board's existing PA0/ADC0 VOX input and BK4829 raw
REG6F/REG0B/RSSI status. It refuses non-analog PA0/PA1, checks the
actual RF chip identity, restores ADC sample-time and channel setup,
and reports **32 low-rate, unsynchronized diagnostics** as
`rxp status samples=NOT_AUDIO`. This is not a PCM or IF implementation.

`tools/flux_uv21_rx_probe.py --snap` is dry-run. On physical hardware,
`--apply` requires an explicitly verified `/dev/serial/by-id/` cable
and firmware handshake. This checkpoint was tested only in the real
linked Cortex-M4 emulator; no serial device was opened. The user's
connected Prolific cable cannot yet be uniquely associated with UV-21.

See `docs/flux-uv21-acquisition-evidence.md` for reproducible evidence
collection, source provenance, safety checks and physical validation
conditions before advertising any timed RX sample capability.
