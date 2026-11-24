# API29 SOTTO TX early PTT exit — MIC DIAG

The November 24 first physical SOTTO TX test exits immediately on PTT,
redraws part of the normal screen, and emits about 10 ms of RF. The first
FDV1 voice packet requires roughly 320 ms of audio, so the short pulse is
an early keyed-lease exit, not a useful codec packet.

The production API29 module currently returns -12 for many distinct failures
and the lean firmware's `say()` callback discards messages. A separate
readback-verified 945-byte diagnostic K6M envelope was installed into
**logical slot 25**, leaving SOTTO TX slot 24 and the K6SC deck in slot 15
unchanged. The actual module code is 921 bytes, name `MIC DIAG`.

## Operation

With a dummy load and test receiver/SDR, open the Flux module list and select
`MIC DIAG`. Unplug the programming cable (PA10 doubles as UART RX and PTT),
then hold physical PTT for about one second. The diagnostic requests a PA-OFF
TX lease, starts the TIM17 PA11 sampler, and observes it for up to 200 ms. It
does not send any FSK packets or turn the PA on, but a TX-state transition can
still emit a short RF pulse. The result screen remains for seven seconds.

Line 2 on the screen is the classification; line 3 `B=xxxx` counts completed
10ms PCM blocks (hex); line 4 `C=xxxx` is the peak measured TIM17 ISR duration
in 96MHz cycles (hex). 0x2EE0 is 12,000 cycles / 125µs, the deadline.

Reported line 2 values:

- `KEY BEFORE PTT`: stale menu keypad press; the diagnostic aborted before TX
- `PTT READ FAIL`: PTT-state API returned a refusal before key-up
- `TX REFUSED`: firmware TX lease was refused (band/state/watchdog)
- `MIC INIT FAIL`: register readback, resource ownership, or SRAM vector mapping rejected the capture start
- `PTT API FAIL` or `PTT DROPPED`: PTT-state API changed during capture
- `KEY WITH TX`: keypad abort falsely detected during capture
- `PCM OVERRUN`: 8kHz timer handler overran its deadline or producer queue
- `NO PCM SAMPLES`: sampler did not publish 15 or more blocks in 200 ms
- `CAPTURE OK`: 15+ blocks arrived; the microphone/IRQ path survived 200ms

In all cases the diagnostic calls mic stop and tx off before displaying the
result. This confirms only hardware acquisition and a short ISR sample period,
not the codec's continuous real-time throughput or on-air packet demodulation.

Compilation:

```sh
PYTHONPATH=tools:. python3 - <<'PY'
from modem import k6mod
from pathlib import Path
code,entry=k6mod.build('c/k6/mod/sotto_mic_diag.c',cflags=[*k6mod.CFLAGS,'-Ic/k6'])
Path('/tmp/mic_diag.bin').write_bytes(code)
assert len(code)+24 < 4096
PY
```

Diagnosis should guide whether to change the capture host or investigate the
full encoder/FSK critical path. Do not reflash firmware based only on the
redraw artifacts; normal Aura redraws the screen whenever a module returns.
