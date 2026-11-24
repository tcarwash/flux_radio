# Physical Sotto encoder + FSK concurrent test — DV MIX

Previous live bench evidence, 2026-11-24:

- MIC DIAG: B=0013 (19 × 10ms PCM blocks), C=1068 (4,200 96MHz ISR cycles = 43.75µs, well under 125µs).
- ENC DIAG: B=006D (109 encoded PCM blocks), T=0017 (23ms peak encoding operation; spikes exceed a single 10ms audio block interval).
- FSK DIAG: FSK ACK, B=0014 (20 blocks), R=004D (77, successful native 4.8kbaud FSK completion while microphone capture continued).

The missing combined behavior is encoding during live microphone sampling **while** a native FSK packet is transmitted. `c/k6/mod/sotto_mix_diag.c` implements that exact isolated test. It uses the pinned Sotto slim encoder, SPI codebook and K6SC deck, and builds a single PN9-whitened CRC16 Sotto voice packet (`A9`, message ID 112, 8 × six-byte voice superframes). It starts FSK only after 8 frames have been incrementally produced and continues encoding while RFIC completion is polled. It does **not** buffer the entire recording or transmit all captured speech; this is a one-packet qualification, not a finished modem.

The module is named `DV MIX`, runs on API29, requires dummy load and physical PTT. In the catalog, select `DV MIX`, unplug the cable and hold PTT for approximately 2 seconds. Maximum simultaneous capture is 1.25 seconds, followed by an on-screen result that persists for seven seconds. There is one actual voice packet on the dummy load if encoding produced enough frames.

Display:

- `VOICE ACK`: the RFIC reported completed FSK transmission of a voice packet while the microphone and codec were running
- `PCM OVERRUN`: missed ISR deadline or exhausted four-block PCM ring
- `FSK START FAIL` or `FSK POLL FAIL`: native 4.8kbps TX service rejected start or completion
- `ENCODER FAILED`, `TABLES FAILED`, `MIC INIT FAIL`, `PTT DROPPED`, `PCM STALLED`, etc: failure before packet completion
- `B=XXXX`: hex number of actual 10ms PCM blocks encoded
- `T=XXXX`: hex maximum duration of one `slim_encode10` invocation in milliseconds; `T=000A` represents the 10ms input-block period

Compiled firmware emulator test `tests/test_k6_sotto_mix_sim.py` passed using pinned API29 firmware, a paced PCM host model, a modeled FD6818 FIFO completion, the real KUL2 resource reads and real Sotto encoded wire packet. This is not a radio timing, SNR, or RF-quality measurement; hardware test is still necessary. It preserves the radio's other module slots and firmware.

Install into empty KUL2 slot 29 only when radio status reports `standby_idle=true`, `transmitting=false`, and API29. Do not overwrite existing slots 15,24,25,26,27,28 or31.

## 2026-11-24 physical hard-fault diagnosis and corrected build

The original `DV MIX` installed in slot29 **hard-faulted immediately** on physical hardware and required removing the battery. It was removed from slot29 with exact-binary verification and the rest of the KUL2 library was confirmed unchanged.

Root cause: the `mix_t` state struct is 758 bytes on Cortex-M0, only 2-byte aligned. The module placed `slim_enc_t` directly after it at scratch+758. `slim_enc_t` includes 32-bit state and requires 4-byte alignment. The code therefore issued unaligned word reads/writes that hard fault on Cortex-M0. The earlier Unicorn simulation incorrectly tolerated those memory accesses.

The corrected build is named `DV MIX2`, not `DV MIX`. It computes a 4-byte-aligned encoder offset (`MIX_ENCODER_OFF` = 760) using `_Alignof(slim_enc_t)`, checks the true padded scratch allocation, and refuses to start if the pointer is unexpectedly unaligned. An explicit regression in `tests/test_k6_sotto_mix_sim.py` hooks Cortex-M0 word reads/writes and confirms the original source performs misaligned accesses whereas the corrected source does not. The corrected version also passes the compiled host's single-voice-packet simulated completion test.

Do **not** reuse the original unaligned `DV MIX` image. The corrected `DV MIX2` version still requires a short physical test to prove it does not expose another independent interaction problem. As with all tests, use a dummy load and hold PTT only for the bounded diagnostic duration; do not connect an antenna.
