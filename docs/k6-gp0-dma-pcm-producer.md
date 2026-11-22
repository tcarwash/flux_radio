# Flux GP0 DMA → FM PCM: first bounded producer

Status: **compiled and offline-tested only**. Hardware operation of
`c/k6/mod/gp0pcm_rx.c` is not yet verified. Kept on
`research/pa11-digital-audio`, separate from PA11 and CW/serial work.

## Why GP0, rather than continuous PA11 GPIO audio?

The TH-D74 → Flux K6 test has already recovered a CRC-valid APRS
frame from **PA11**. But PA11 is an improvised one-pin delta-sigma
ADC; its software loop likely occupies nearly the whole 96-MHz CPU
at the observed 8.9-kHz audio sample rate. A chunk queue cannot
change that. GP0 uses the FD6818B's 1-bit IF stream on MCU PB1 and
a separately characterized DMA channel 1 capture, demonstrated in
`c/k6/mod/gp0dma.c`. That work reports ~5.5–5.8 million GPIO reads
per second with software demodulation and measurable idle time.

The current module is **not** a resident/background receiver.
Its CPU polls the fast raw DMA ring during a finite capture; normal
foreground/UI scheduling cannot be assumed to continue unhindered.

## Module architecture

The module receives only. It does not change the selected RF frequency,
key PTT, write flash, change PA11, or send packets.

1. Verify PB1 input, radio power switch, API level, DMA1 channel 1
   and TIM17 not currently owned. **Refuse** a receiver whose
   REG_33 bit 8 would require a protected write. This may block
   experiments on some firmware builds; do not bypass the guard.
2. Estimate current RSSI floor and wait up to 30 seconds for a
   rising edge of at least 10 receiver RSSI units, with key/power
   abort. Print `gp0wait armed` before the manual test transmission.
3. Switch FD6818 REG_34's GP0 selection to IF code 13 and start
   the previously characterized 1,024-byte PB1 circular DMA,
   with TIM17 providing elapsed MCU cycles.
4. Reduce each group of 64 input bytes to one signed IF density
   sample (nominally ~85–92 kHz). Detect interpolated IF zero
   crossings, estimate instantaneous FM frequency, filter the
   slowly varying IF center and emit **8-bit PCM at nominal 8 kHz**
   using a 12,000-tick phase scheduler at a nominal 96-MHz clock.
   The host-side modeled IF test exercises this arithmetic.
5. Stop after either 4,096 or 6,144 output samples, depending on
   scratch availability. The longer 6,144-sample option records
   0.768 nominal seconds. The short one is 0.512 seconds; it is
   not guaranteed to contain a full APRS transmission.
6. Abort on a possible DMA overrun, a TIM17 interval longer than
   8,000 cycles, or a gap of two 100-us ticks on independent TIM14.
   That second clock guard helps detect stalls that alias a wrap of
   TIM17's short 16-bit counter. Also abort on key/power or hard
   overall cycle timeout.
   Never decode, export or claim a packet from such a run.
7. Restore DMA channel registers, TIM17 registers, RCC clock
   ownership and REG_34; only **after** stopping DMA, emit indexed
   text rows. This avoids serial stalls during acquisition.

The module reports its raw DMA samples consumed, captured MCU timer
cycles, busy-poll wait cycles, IF crossing count and bad IF periods.
**Busy-poll wait is not CPU idle time**. The timer-derived PCM clock
is nominal, not independently calibrated against a frequency standard.
The `IF_FS_EST=89000` frequency scale is a prior bench estimate
used for audio amplitudes; it is not calibrated RF frequency.

### Simulator / offline tests

`tests/test_k6_gp0_pcm.py` compiles the Thumb RAM module and a
native shared-library wrapper around the exact C DSP header. Synthetic
Bell 202 audio modulates a modeled 16.9-kHz IF; its ~89-kHz
post-density samples go through the C decoder. The resulting 8-kHz
PCM must recover a **CRC-valid** AX.25 frame through the existing
adaptive-clock receiver. Tests vary FM deviation and modeled DMA
output rate (85/89/91 kHz). This **does not** validate the actual PB1
digital stream, peripheral timing, serial report integrity, or radio
scheduler on real hardware.

The strict offline parser `tools/k6_gp0_pcm.py` accepts only a
complete RAM result: exact 4,096/6,144 unsigned sample bytes,
monotonic index rows, coherent timers, no producer loss, proper
RSSI trigger, and a matching returned length. It creates NPZ,
metadata and a normalized listening WAV without overwriting files.
The NPZ is compatible with `k6_pa11_replay.py`'s offline raw-count
decoder. WAV amplitudes are **individually normalized**, so
they cannot establish absolute receive levels.

Run software tests:

```sh
cd /storage5/dev/flux-pa11-digital-audio
pytest -q tests/test_k6_gp0_pcm.py tests/test_k6_pa11_stream.py \
  tests/test_k6_bell202_clock.py tests/test_k6_pa11_pcm.py
```

### Proposed first attended, RX-only hardware experiment

Only with the operator present, a compatible already-running
live-serial firmware and a verified recoverable radio:

```sh
cd /storage5/dev/flux-pa11-digital-audio
python3 tools/k6_live.py --port /dev/ttyUSB0 caps
python3 tools/k6_live.py --port /dev/ttyUSB0 status

# Explicit opt-in, one RAM-only capture; never flash:
python3 tools/k6_gp0_pcm_capture.py \
  --port /dev/ttyUSB0 --expected-hz 144390000 \
  --acknowledge-experimental-hardware \
  --out-dir ~/flux-bench/gp0-pcm-first
```

Leave the TH-D74 unkeyed until the on-device **`gp0wait armed`**
line appears, then send one authorized manual APRS beacon at low
power. Do not run simultaneously with GP0/IF DMA work from
another agent. A failed or uncertain RAM operation must **not**
be retried blindly. The RAM module may refuse early on GP0
gating or resource ownership without affecting normal RF operation.
This has not been attempted during this implementation session.

### Remaining hardware gates

- Check that the actual GP0 IF stream on the user's K6 is correctly
  captured at the new module's code-13 setting and monitor path.
- Measure raw DMA ring loss, clock drift, PCM spectral fidelity,
  room/stack use, actual CPU budget, UI responsiveness and
  coexistence with the radio's normal receive services.
- Validate full resource restoration using live status and
  readback **without overwriting firmware**.
- If an attended on-air CRC-valid frame is recovered, compare
  PCM and independent SDR captures; repeated controlled trials
  will be needed to quantify packet reliability.
- Replace the foreground polling loop with an actually scheduled
  cooperative or interrupt-driven producer and a bounded consumer
  before calling this a continuous/resident modem.

No hardware tests, transmissions, firmware flashes or merges to
`main` are performed by the offline code.
