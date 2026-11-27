# K6 GP0 Sotto 1200: RAM-micro plus SPI timing gate

**2026-11-26, research only. No radio access, no RF, no firmware flash.**

The exact-RAM encoder optimization is now run through the *actual
compiled ARMv6-M Sotto GP0 module* in `tools/k6_sotto_virtual_link.py`,
which simulates an 8kHz microphone DMA producer and 4x80-sample PCM
queue, external SPI resource reads, real Sotto 1200 encoder, 4FSK
packets and independent virtual RF receiver. The host service delays
and sample interrupt workload are **assumed model parameters**,
not measured K6 values.

## Modeled GP0 timing envelope

Fixture: 3280 8kHz 16-bit samples (410ms), a 320Hz tone.
Both modules use `cpi=1.5`, 2400 synthetic ISR/ADC cycles per PCM
sample, a fixed 34us penalty per SPI resource read and a varied
additional penalty **per byte**. These are intentionally pessimistic
sensitivity scenarios. The module also simulates 800ms initial
mic-bias settling before PCM capture, and the RF modem and decoder
are real implementations within the virtual link.

| Added SPI byte penalty | Standard module | RAM-micro module | Peak PCM depth |
|---|---|---|---:|
| 1.50 us/B | 11 codec frames, 4 RF packets, full session | Same | 3/4 |
| 1.55 us/B | Complete | Complete | 3/4 |
| 1.65 us/B | Complete | Complete | 3/4 |
| 1.75 us/B | Complete | Complete | 3/4 |
| 1.85 us/B | Complete | Complete | 3/4 |
| 1.95 us/B | **PCM lost**, abort at 1280 samples | **Same failure** | 4/4 |
| 2.00 us/B | **PCM lost**, abort at 1280 samples | **Same failure** | 4/4 |

**The micro build does not improve the SPI-bound bottleneck.**
At 1.5us/B, each version made 2562 total SPI resource-read calls,
2288 while keyed, and 62,170 bytes of keyed reads; all 11
decoded codec frames were bit-exact to the reference on both variants.
At 2us/B, both fault at 1280 captured samples (~160ms after capture
began), with zero CRC-valid RF packets. The module has an 800ms
mic-bias delay, which superficially resembles the earlier physical
~1 second abort, but this similarity **does not prove the K6 cause**.
The model's passing/failing threshold is between 1.85 and 1.95us/B;
it must not be used as a hardware speed guarantee.

## What is ready vs. not ready

- The `--ram-micro` option added to `tools/k6_sotto_module.py`
  reduces exact encoder state **3148 to 2952 bytes** and improves
  conservatively estimated module scratch headroom **48 to 264 B**
  without changing the pinned Sotto submodule or packet bitstream.
  Source and integration tests are independently reproducible.
- The current Flux tree already contains the **opt-in streaming SPI
  reader** under `firmware/k6-aura/apply-sotto-fast-spi.py` and
  `K6_SOTTO_FAST_SPI=1`. Prior research linked both firmware
  variants, tested the fail-closed SPI reader and showed only 144
  additional flash bytes in an older specific firmware configuration.
  **Its real speedup is not yet measured**; this test does not
  assert that enabling it on radio will cure the queue loss.
- Physical timing of codebook (20B) and centroid (128B) reads,
  worst IRQ9 DMA interrupt latency and PCM producer/consumer backlog
  is still the decisive gate. The separate **read-only** diagnostic
  is in `tools/k6_sotto_spi_bench.py` and requires a compatible
  diagnostic firmware image; that image must not be installed
  while another user/session owns the bench. The streaming reader
  is not silently enabled in this research branch.

At the time of this investigation the shared bench owner was
`sotto-rx31-synth-20261126`; the hardware, shared lock, UART and
all occupied radio catalog slots were deliberately left alone.

## Reproduce offline

```sh
cd /storage5/dev/flux-k6-codec-micro-20261126
python3 tools/test_sotto_ram_micro.py
/home/tyler/.local/share/flux-rf-venv/bin/python -m pytest -q \
  tests/test_k6_sotto_micro_virtual_timing.py \
  tests/test_k6_sotto_gp0_spi_latency_budget.py

/home/tyler/.local/share/flux-rf-venv/bin/python \
  tools/k6_sotto_micro_timing.py \
  --out /tmp/sotto-k6-micro-20261126/gp0-micro-timing.json \
  --samples 3280 --bytes-us 1.5 1.75 1.85 1.95 2.0
```

Both module variants are generated from the pinned upstream Sotto
`598f1bc` to **temporary** source, the original when `ram_micro=False`,
the optimized when `ram_micro=True`. The emulator verifies a
real complete BEGIN/VOICE/END session, CRC-valid decoded packets,
matching Sotto 1200 byte stream when successful, cleanup, no
false-positive success on queue overflow, and unchanged
independent receiver behavior.

Evidence: [`docs/data/k6-sotto-micro-gp0-spi-model-20261126.json`](data/k6-sotto-micro-gp0-spi-model-20261126.json)
contains 7 complete control-versus-micro comparison records, including
module hashes, queue status, sample counts, SPI reads, and receiver
results. The 5 passing settings match decoded codec bytes exactly;
the 2 failed settings are explicitly *unverified*, not described as
equal. New timing regressions and the existing SPI budget suite passed
**8/8 tests**; separate existing GP0 end-to-end, module and virtual
link regressions passed **27/27 tests**. The on-the-fly module build
still passes its independent source-preservation test.

These are controlled comparisons, not proof of a complete
physical microphone-to-RF path.

## Next safe hardware experiment (requires an unoccupied bench)

1. Confirm bench ownership available and existing K6 returned to
   known-good VFO; preserve full SPI backup, calibration and exact
   module slot readbacks.
2. Review a non-transmitting SPI benchmark firmware candidate that
   matches the currently fielded image and performs only checked
   read-only 20B and 128B resource reads. Check RAM0, boot/startup
   margin, build-ID changes and rollback before any flash.
3. Capture **real** old/new read timings (same buffers and bytes)
   without PTT, decode the SPB1 record, and restore known-good
   firmware. If read timings are not substantially below the
   modeled failure window with additional headroom, improve the
   SPI service rather than repeating GP0 TX.
4. Only after that should a controlled GP0+FSK dummy-load/SDR
   test use the RAM-micro module. Keep IRQ ownership, short bounded
   TX and dekey-on-fault guards intact.

No work on another session's hardware has been attempted.
