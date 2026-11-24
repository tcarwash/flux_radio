# Physical Sotto encoder concurrency diagnostic

On 2026-11-24, `MIC DIAG` (slot 25) reported `B=0013` and `C=1068`.
Those are hex values: 19 10ms blocks (190ms of PCM) and a peak TIM17
ISR duration of 0x1068=4200 96MHz cycles = 43.75 microseconds. The
sampling period is 12000 cycles / 125us, so the measured ISR itself is
~35% of its interval. Capture works in isolation; this does NOT demonstrate
that the live Sotto codec plus SPI lookups can keep up while it is running.

The original SOTTO TX (slot 24) displayed redrawing artifacts and emitted
~10ms RF before closing. The likely source is an early module abort,
possibly a FIFO/codec error, a PCM overrun while SPI is active, or a
PTT/key-state conflict. All original failures mapped to a single -12,
with no `say` output in lean firmware; the artifacts alone don't isolate it.

## ENC DIAG — installed into slot 26

This module uses the *real* relocatable Sotto encoder, pinned SPI codebook,
K6SC search deck, and the existing API29 TIM17 microphone capture service.
It deliberately does NOT enqueue any FSK frames. The host uses a PA-off
transmit lease, and a transition transient remains possible. Keep the dummy
load connected. It is not an on-air modem.

From the Flux module catalog: select `ENC DIAG`, unplug the cable, hold
physical PTT for at least 1.5 seconds, and read the result displayed
for seven seconds after capture ends. Screen fields:

- Second line: `ENCODE OK` means blocks were encoded during the capture
  session; `PCM OVERRUN` means the ISR missed deadlines or the four-block
  ring filled; `SPI / CODEC FAIL` is a codec operation or SPI failure;
  `NO AUDIO`, `MIC INIT ERROR`, `PTT RELEASED`, `PTT API ERROR`, or
  `KEY ABORT` identify earlier failures.
- `B=XXXX` is the **hex count** of 10ms PCM blocks **consumed by encoder**.
  At least 0x0064 (=100) after a 1.1-second hold indicates sustained progress.
- `T=XXXX` is the maximum **elapsed encoder time per 10ms block in
  milliseconds**, hexadecimal. T=000A is 10ms, which consumes an entire
  block budget. A value greater than 0x000A is a possible real-time backlog;
  values below 10ms alone do not prove SPI was continuously preemptible.

The module is readback-verified in KUL2 slot26, has 8,472 code bytes and an
8,496-byte envelope; SOTTO TX (24), MIC DIAG (25), and K6SC deck (15)
were checked byte-for-byte unchanged after installation. No firmware was
reflashed. Its source is `c/k6/mod/sotto_codec_diag.c` on
`fix/sotto-ptt-early-exit`.

Interpretation: if this encoder-only run fails after MIC DIAG succeeded,
focus on encoder CPU time/SPI critical sections and PCM ring loss. If it
passes, focus on the asynchronous FSK packet start/completion/lease and
concurrent RFIC accesses. A future live Sotto module should display exact
staged errors and hold a final screen rather than returning immediately.
