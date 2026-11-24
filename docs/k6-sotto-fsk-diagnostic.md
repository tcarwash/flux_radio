# Sotto first-packet TX isolation (API29)

**Physical evidence (2026-11-24):** MIC DIAG (slot25) returned `B=0013 C=1068` (19 PCM blocks, peak TIM17 ISR 4200 cycles / 43.75us). ENC DIAG (slot26) returned `B=006D T=0017` (109 PCM blocks encoded in about 1.1s, with a peak 23ms encoder step). Neither diagnostic observed a PCM overrun, but a 23ms encoder step exceeds the 10ms PCM production interval and requires bounded buffering.

The original SOTTO TX exited after a brief RF pulse. The 1.1s encoder-only pass narrows the next isolation to combined capture plus asynchronous FSK startup/poll/completion (while retaining the possibility of a combined-workload overrun).

## FSK DIAG — firmware API29, no voice encoder

`c/k6/mod/sotto_fsk_diag.c` compiles to 1,329 code bytes / 1,353-byte live envelope, module name `FSK DIAG`. It produces one PN9+CRC-valid FDV1 BEGIN control packet (33 native FD6818B FIFO words) on an explicit physical PTT request after starting TIM17 microphone capture and collecting five 10ms blocks. It uses `fsk_async(0)` to start, nonblocking `fsk_async(1)` to poll for hardware completion, and dekeys on all exits. It does not run any codec or transmit a voice frame, but **does turn on RF PA for approximately one guarded 4,800-baud packet**. Use the dummy load with air-coupled SDR, not an antenna.

Success is `FSK ACK`, with B= the number of captured PCM blocks (hex) and `R=004D` (+77, decimal). `FSK START FAIL` (R=FFFE, -2) isolates hardware startup; `FSK POLL FAIL` (R=FFFE) isolates completion/guard; `FSK TIMEOUT`, `PCM OVERRUN`, `MIC INIT FAIL`, `PTT DROPPED`, and `KEY ABORT` identify earlier exits. The result screen stays for seven seconds. Transmit lease 1.8s maximum. No module writes SPI or changes the firmware image.

## Installation boundary

KUL2 logical slot **27** is the proposed destination, only if empty. Verify API29, exact existing slots 15 (typed resource), 24 (SOTTO TX), 25 (MIC DIAG), 26 (ENC DIAG), no TX, and **standby_idle=true** before staging. The radio reported `standby_idle=false` during the first installation preflight, so **no library writes were attempted and FSK DIAG was not installed at that time**. Return the radio to its ordinary VFO standby page before installing. Never force a mutation from the catalog/module screen.

If FSK DIAG passes on real hardware, reintroduce Sotto codec incrementally with per-stage error reporting and monitor queue occupancy. If it fails, investigate the existing API29 `fsk_async` implementation in the compiled firmware, particularly RFIC mode/readback and TX watchdog ownership.
