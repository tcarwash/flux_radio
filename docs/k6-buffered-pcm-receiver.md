# Flux receive PCM: bounded pipeline and hardware producer plan

Research worktree: `research/pa11-digital-audio` (2026-11-21).
**Status: offline architecture demonstration, not background radio RX.**
No firmware flash, GPIO operation, tuning, or transmission is performed by
the stream code introduced here.

## What the saved PA11 capture proves

The K6 captured 8,192 8-bit analog AF counts in 0.920 s (about 8,904
samples/s), with one CRC-valid APRS frame from AG7SU-7 on the
TH-D74's 144.390 MHz beacon. The adaptive Bell 202 decoder acquired
HDLC preamble and recovered the frame between 0.172 and 0.499 seconds.
This validates the **audio information**, not background sampling.

The current PA11 ADC (`c/k6/mod/pa11adc.h`) is not an ordinary
timer/DMA-fed ADC. Software repeatedly changes PA11's GPIO mode and
output to form a one-pin delta-sigma converter, 180 turns per output
sample. The upstream estimate of about 44 + 5 * hold CPU cycles per
turn, with hold=3, implies ~94 million cycles/second at the observed
audio rate, close to the K6's nominal 96 MHz clock. The exact load
and interrupt tolerance have **not** been instrumented, but the
blocking foreground sampler is not an acceptable concurrent
radio/UI/serial implementation. A ring alone does not solve it.

## Completed host-side prototype

`modem/pa11_stream.py` contains two independent parts:

1. `BoundedChunkRing`: numbered PCM chunks, copied into a fixed number
   of queue slots. It never overwrites unread samples. A full queue
   drops the **newest** chunk and counts the number of lost samples.
   Sample indices remain monotonic, including across overflow.
2. `BoundedAX25Consumer`: only concatenates **contiguous** numbered
   samples, decodes overlapping bounded windows through the
   flag-acquired adaptive Bell 202 decoder, deduplicates a single
   reception across windows, and preserves repeated identical
   transmissions at distinct times. A gap finishes the earlier
   contiguous segment, then resets acquisition before later audio.
   Every reported AX.25 packet has a verified FCS.

Defaults: 128-sample producer chunks in the replay CLI, 8 queue slots,
drain every 4 chunks; 8,192-sample decoder window and 1,024-sample
hop. Queue and history are bounded. Windowed re-decoding currently
runs on the host and is **not yet CPU-budgeted for the K6**.
Consumer status distinguishes input-dropped samples from observed
missing-sample gaps. Drops at EOF cannot appear in the consumer's
gap count until another chunk arrives; both counters must be kept.

Run the private **offline** regression:

```sh
cd /storage5/dev/flux-pa11-digital-audio
python3 tools/k6_pa11_stream_replay.py \
  ~/flux-bench/pa11-d74-afsk-20261121/k6-full-packet-03/pa11-d74-01.npz \
  --expect-source AG7SU-7
```

The original recording produces one CRC-valid frame, no lost samples,
no resets, a queue high-water of 4 chunks, and a maximum 8,192-sample
decoder buffer. To deliberately simulate a consumer that cannot keep
up:

```sh
python3 tools/k6_pa11_stream_replay.py \
  ~/flux-bench/pa11-d74-afsk-20261121/k6-full-packet-03/pa11-d74-01.npz \
  --queue-slots 2 --drain-every 5
```

That run dropped 4,864 samples, observed 4,608 missing samples and
12 resynchronizations, and reported **zero** CRC-valid frames. The
difference between loss and missing count is from dropped samples at
the end of the recording. This is an intentionally induced offline
failure, not a hardware buffer-overrun measurement.

The regression suite includes synthetic AX.25 packets, repeated
identical frames, artificial holes *inside* a frame, queue overflow,
input validation, and create-only CLI reporting. Real recordings
remain local and are not added to Git.

## Producer/transport requirements before enabling live RX

A continuous MCU producer must sample **without occupying almost all
CPU cycles**, publish sample indices/timestamps, and expose dropped,
late, and overwritten data explicitly. There is no evidence yet that
PA11's improvised GPIO ADC can do this using existing peripherals.

The more credible initial producer is the independent **GP0 DMA IF**
path already researched in `c/k6/mod/gp0dma.c` and
`docs/k6-fd6818-audio.md`. It acquires a digital IF on PB1,
demodulates on the MCU, and has previously shown idle CPU time.
A production design must also resolve:

- Exclusive ownership of DMA1 channel 1, TIM17, GP0 mode,
  speaker/PWM resources, and the receiver configuration. No
  overlap with other modules until arbitration is implemented.
- Fast producer-side decimation and FM-to-PCM conversion before
  queuing bytes. GP0's raw ~5.5–5.8 million DMA reads/s cannot be
  passed straight through a host serial link.
- A short raw DMA ring: 1,024 samples at 5.5 MHz represent about
  0.19 ms. Scheduling stalls and wrap detection must be measured
  independently of the larger downstream audio queue.
- Transport capacity. At ~8.9 kSa/s of 8-bit PCM the payload alone
  is ~8.9 kB/s; a 115,200-baud 8N1 UART can carry at most 11.52
  kB/s before packet framing, status and other radio functions.
  The current hexadecimal `api->say` reports **cannot** be used
  for uninterrupted PCM. On-MCU decoding or a validated high-speed
  binary transport is required.
- Audio sample-rate estimation, independent producer sequence
  counters, CRC/framing for the transport, and explicit
  discontinuity records. Never hide a gap via zero-padding or
  interpolation when attempting CRC-verified packets.
- Bounded live stop/cancel, RX-only checks, monitor register
  restoration on **all** error paths, PTT safety, battery/current
  measurements and responsiveness of the regular radio UI.

## Next implementation gate

An initial **isolated, receive-only GP0 DMA-to-PCM RAM producer** is
now implemented and compiles, with modeled-IF decoder tests and a
strict sample-report parser. See [GP0 DMA PCM producer](k6-gp0-dma-pcm-producer.md)
for its guarded, operator-attended hardware trial plan. It has **not**
been executed on a physical radio and is still a bounded foreground
capture, not a continuous/background service.

Next measure raw-ring continuity, PCM quality, sample-rate stability,
CPU budget and live resource restoration on a verified compatible
K6 firmware image. Only then join a hardware producer to the
sample-indexed consumer and repeat CRC-valid on-air tests with an
attended authorized RF source. Until that hardware gate passes,
this branch demonstrates safe loss accounting and offline decode,
**not a resident decoder**.
