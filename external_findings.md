# External Audit Findings: Overlooked FD6818B / K6 Modulation Control Points & Digital-Mode Leads

**Date:** 2026-11-23  
**Scope:** Cross-worktree forensic audit of all ~25 experimental branches (`research/*`, `experiment/*`, `fix/*`, detached checkpoints) against the FD6818B (`0x4829`) driver (`firmware/k6-aura/build/aura-fd6818b-port/src/drivers/fd6818b.rs`), the BK4819/BK4829 register map, and `upstream/main` (`6bb97ac`). Read-only analysis — no radio, RF, SPI, or firmware changes were performed.

> **Evidence boundary:** Results from `upstream/main` were measured on the original FD6818 (`0x4819`) silicon and must be treated as strong, concrete leads to verify on FD6818B (`0x4829`) under the standard dummy-load/watchdog bench gates — not automatic proof of B-chip behavior.

---

## 1. Untapped Breakthroughs Already Proven in `upstream/main` (`6bb97ac`)

Every Flux `research/*` branch diverged independently of `upstream/main` (`6bb97ac`) and missed four major techniques already demonstrated on-air on the K6 (`0x4819`) right inside this repository's Git history:

### 1.1 True 4800-baud 4-FSK (C4FM / YSF / DMR / FuSotto) via `REG_5F` (Sign) + Symbol-Rate `REG_70[6:0]` (Magnitude)
- **What the `research/*` branches concluded:** The TX-11 audit (`research/native-fsk-pdm:docs/k6-tx11-multilevel-source-audit-20261122.md`) found no native 4-FSK FIFO mode and fell back to 1-bit PDM at 300 sym/s.
- **What `upstream/main` already proved:** `upstream/main:docs/k6-c4fm.md` (`c4probe.c`, `c4lock.c`, `c4dmr.c`, `fusotx.c`) proved you do **not** need a native 4-FSK FIFO:
  - Put each symbol's **sign (`±`)** into the 4800-baud native FSK FIFO (`REG_5F`).
  - Rewrite **`REG_70[6:0]` (FSK / tone-2 gain)** live on symbol boundaries (`78` for `±3`, `20–27` for `±1`; a 117 µs `fd_write` fits inside a 208 µs symbol) locked to the chip's free-running 4800-baud grid.
  - Upstream decoded real YSF calls on a physical **Yaesu FTM-300DR** (displaying callsign `AG7EW`), sent DMR frames, and transmitted **604/610 FuSotto superframes** (24 s of Sotto-1200 voice over YSF VW) on-air.
- **Why this is immediately actionable on `0x4829`:** Flux already proved both primitives separately on FD6818B (4800-baud `REG_5F` native FSK and live mid-TX `REG_70` gain updates in TX-15X), but **never combined them**.

### 1.2 Three Concrete Bugs Behind Flux's Failed FSK FIFO Almost-Empty Refill (`FSK-09` / `FSK-09S-B`)
Comparing `research/native-fsk-pdm:c/k6/mod/fsk_refill.c` and `fsk_status_probe.c` against `upstream/main:c/k6/mod/c4fifo.c` (`d362480`) and `firmware/k6-aura/aura-pager.patch` (`c73e492`):

1. **Wrong bitfield written to `REG_5E`:** `fsk_refill.c` wrote `(24u << 6)` (`REG_5E[11:6]`, from the legacy FD6818 guide). On BK4819/BK4829 — and proven on-air in `c4fifo.c` and `aura-pager.patch` (`FIFO_THR = 0x0204`) — the TX FIFO almost-empty threshold is **`REG_5E[9:3]`** (7 bits, up to 128 words; `c4lock.c` proved the FIFO holds at least **120 words**, not 64). Writing `24 << 6 = 0x0600` placed `64` into `[9:3]` (above the 48 preloaded words) and set bit 10.
2. **Missing clear-before-read on `REG_02`:** `fsk_refill.c` (`await_ae`) read `REG_02` without first writing `0` to `REG_02`. Commit `c73e492` (`aura-pager.patch` `take_irq`) and `c4fifo.c` established that **writing `0` to `REG_02` latches the pending interrupt flags for the subsequent read**; reading before writing returns stale flags, explaining why `REG_02` sat stuck at `0x0800`.
3. **`REG_3F` bit 14 omitted in `FSK-09S-B`:** `fsk_status_probe.c` wrote `REG_3F = 0x8000` (TX-finished only), leaving bit 14 (`0x4000`, FIFO almost-empty IRQ enable) disabled.

### 1.3 Slashing the 46.7 ms Inter-Frame Gap (`REG_59` Short Preamble & 2-Byte Sync)
- All Flux FSK branches hardcoded `REG_59 = 0x00F8` (16-byte preamble + 4-byte sync = **160 bits = 33.3 ms** of framing per packet), treating the 46.7 ms gap as an unavoidable silicon wall.
- `upstream/main:c4lock.c` chains packets with **`REG_59 = 0x0000`** (1-byte preamble + 2-byte sync = **24 bits = 5.0 ms**), cutting ~28 ms off every frame boundary even without continuous FIFO refill.

### 1.4 Live On-Radio Sotto-1200 Encoder + Interrupt-Driven DMA (`fmsotto.c`)
- `research/offline-sotto-fsk-dv-20261123` (`docs/k6-sotto-slim-mcu-static-budget-20261123.md`) is still modeling on paper how to squeeze the slim Sotto encoder into the module arena.
- `upstream/main:docs/k6-fm-sotto.md` (`c/k6/mod/fmsotto.c`) already implemented this: offloading `slim_cells.h` into a `K6SC` SPI flash deck, generating DCT rows from 21 values, and remapping SRAM to `0x0000_0000` (`SYSCFG CFGR1 MEM_MODE=3`) to service `DMA1_Channel1` interrupts cleanly.

---

## 2. Completely Overlooked Modulation Control Points (Missed by *All* Branches, Including Upstream)

### 2.1 `REG_51[13, 6:0]` + `REG_08 = 0x7FFFFF` → Single-Write 8-Bit Signed DC Frequency DAC
- On `research/tx16-subaudio-modulation`, two capabilities were proven independently without connecting them:
  - **TX16M/N:** Loading `REG_08` with all-1s (`0x0FFF`, `0x87FF`) turns the DCS modulator into a **constant DC frequency offset** whose sign flips on a single write to `REG_51[13]` (clean up to ~315 sym/s).
  - **TX16B:** `REG_51[6:0]` is a monotonic **7-bit FM deviation gain** (`0..127`).
- **Missed synthesis:** Writing **`REG_51 = 0x8000 | (sign << 13) | (mag & 0x7F)`** in **one 16-bit write** turns `REG_51` into an **8-bit signed (`-127..+127`) direct-to-PLL baseband frequency DAC** with true DC response (zero droop) and continuous carrier phase.
- **Payoff:** At 300 sym/s, one `REG_51` write per symbol moves from 315 bps binary to **4-FSK (600 bps, sufficient for Sotto-600)**, **8-FSK (900 bps)**, **16-FSK (1200 bps)**, or continuous shaped baseband.
- **Untested bandwidth knob:** `tx16m`/`tx16n` left `REG_07` at `0x0AD7` (134.4 Hz DCS clock) and `REG_51[9] = 0` (`auto_cdcss_bw`). Sweeping `REG_07` up to `0x1FFF` (396.6 Hz) and setting `REG_51[9] = 1` may widen the subaudio LPF and raise the ~315 sym/s ceiling.

### 2.2 Hardware 4-State Subaudio Phase Shifter (`REG_52[15:13]`)
- **Zero branches noticed** the built-in CTCSS phase shifter in BK4819/BK4829 `REG_52`:
  - `REG_52[15] = 0`: `0°` (normal)
  - `REG_52[15] = 1`, `REG_52[14:13] = 01`: **`120°` phase shift**
  - `REG_52[15] = 1`, `REG_52[14:13] = 10`: **`180°` phase shift**
  - `REG_52[15] = 1`, `REG_52[14:13] = 11`: **`240°` phase shift**
  - (`00` = 134.4 Hz tail tone in CDCSS mode)
- Provides a hardware **BPSK/QPSK-like phase modulator** on `CTCSS0` (potentially usable for low-rate repeater-transparent signaling beneath FM voice, and relevant to explaining `TX-16D`'s unexplained CTCSS phase behavior).

### 2.3 Open-Loop RF Amplitude / Envelope Control (`REG_36[5:0]` + `REG_19[3:0]`)
- **Zero hits across all 180 experimental docs.**
- Both the APC polar envelope track (TX-20/TX-21: `apc_staircase.c`, `apc_fast_envelope.c`) and the CW edge-shaping branches (`experiment/cw-low-fallshape`, `experiment/cw-manual-envelope`) **only** modulated `REG_36[15:8]` (the **closed-loop APC target**), hitting the external analog APC loop's **70–80% hysteresis and ~48–91 Hz bandwidth ceiling**.
- `fd6818b.rs` documents **three open-loop RF amplitude controls** that were left fixed (`0x22` and `0x1041`):
  - **`REG_36[5:3]` (`padrv_gain`, 3 bits, 0..7)** — internal PA driver stage 1
  - **`REG_36[2:0]` (`pa_gain_vreg`, 3 bits, 0..7)** — internal PA driver stage 2
  - **`REG_19[3:0]` (`pabias_out`, 4 bits, 1.3 V–2.8 V in 0.1 V steps)** — PA bias voltage DAC
- Varying `REG_36[5:0]` (64 codes) and `REG_19[3:0]` with `PACTL` fixed/off or rail-clamped bypasses the slow external APC detector — directly relevant to **click-free CW envelope shaping** and **faster polar AM / SSB / QAM**.

### 2.4 Unbridged Silo: GP0/PB1 External CDCSS Modulation (`REG_51[14]`) + Hardware Timer/DMA
- `research/gp0-live` proved **PB1 → GP0 digital input works** (`REG_0A[0]` followed PB1 168/168 times) and **`REG_51[14]` latches on `0x4829`** (`0x9037 → 0xD037`), then stopped in RX-only mode (with `REG_51[12]=1` CTCSS instead of `0` CDCSS) and never tested TX.
- Meanwhile, the exhaustive TX ledger (`research/tx16-subaudio-modulation:docs/k6-rf-modulation-vector-ledger-20261122.md`) **never even listed GP0 / `REG_51[14]`**.
- Because **PB1 supports hardware timer outputs (`TIM3_CH4`, `TIM14_CH1`, `TIM1_CH3N`)**, if `REG_51[14]=1` with `REG_51[12]=0` routes GP0 (rather than GPIO6 — the key revision ambiguity to settle in one guarded TX check) into the CDCSS modulator, the MCU can drive **hardware-timed FSK or MHz-rate 1-bit ΔΣ/PDM with zero SPI bus overhead**.

### 2.5 25–40× Faster RFIC SPI Writes (`BIT_DELAY_US = 1` Bottleneck) — Force Multiplier for Every Control Point
- **Zero hits across all 180 experimental docs.**
- Every register-rate ceiling across the project (`117 µs` per `fd_write`, `~210 µs` in TX16M/N, 1 write/symbol in `c4lock`) comes from `fd6818b.rs` (`BIT_DELAY_US = 1`) calling SysTick `delay::us(1)` **48 times per register write**.
- The BK4819/BK4829 3-wire SPI supports up to **8 MHz SCK** (`docs/k6-fd6818-audio.md`). A guarded fast-SPI routine in firmware RAM on the 96 MHz Cortex-M0 can complete a 24-bit register write in **~3–5 µs (~200 kWrites/s)** while preserving all `MOD_NO_WRITE` and TX-watchdog guards.
- **What 4–5 µs writes unlock:**
  - **Oversampled RRC / Gaussian pulse shaping at 4800 baud:** Writing `REG_70[6:0]` **4–8× per symbol** (19.2–38.4 kHz) alongside `REG_5F` sign bits — fixing `c4dmr`'s unshaped-pulse errors and meeting real **M17 / YSF / DMR** spectral masks with zero hardware mods.
  - **Near-atomic multi-register updates** (`REG_70` + `REG_71` + `REG_72` + `REG_51` + `REG_36[5:0]`) in <25 µs total.
  - **Audio-rate (`8–16 kHz`) register modulation** on whichever internal gain/DAC path has sufficient analog bandwidth.

### 2.6 Untested Native FSK & Auxiliary Silicon Controls on `0x4829`
- **6,348 baud TX (`REG_72 = 0xFFFF`):** All Flux TX trials stopped at 4,800 baud (`0xC194`). `REG_72` reaches `0xFFFF` (**6,348 bps**, +32% raw throughput; combined with `REG_70` 4-FSK = **12.7 kbps gross**).
- **11-bit Hardware Frame Length (`REG_5D[7:5]` + `REG_5D[15:8]`):** Supports up to **2,048 bytes (1,024 words)** in one hardware frame (3.4 s uninterrupted at 4800 bps once `REG_5E[9:3]` refill is fixed), not just 128 words.
- **Built-in Hardware FSK Scrambler (`REG_59[13]`):** Free silicon DC-balance / clock-recovery whitening.
- **Built-in Hardware FFSK 1200/1800, FFSK 1200/2400, and NOAA SAME TX (`REG_58[15:13]`):** Direct audio-band MSK/FFSK from the FSK FIFO (2400 bps audio-band MSK compatible with voice repeaters, no MCU tone scheduler).
- **Unfinished TX-24 (`REG_40[11:0]` TX Deviation):** `research/tx24-reg40-deviation-offline-20261123` has **0 commits** ahead of `research/native-fsk-pdm`. Upstream's `c4probe` P2 confirmed `REG_40` scales deviation live mid-packet (~0.70× at 1/6 code), making it a secondary global deviation multiplier.
- **TX Voice Scrambler Mixer (`REG_31[1]` + `REG_71`):** Programmable frequency-inversion mixer on the TX audio path (`fd6818b.rs`), untested as a frequency-agile baseband shifter/modulator.
- **TX DC-Cancellation & ALC Bypass (`REG_7E[5:3]=000`, `REG_4B[5]=1`, `REG_19[15]=1`):** Audited only in RX on `research/mobilinkd-bypass-audit`; untested during TX on `0x4829` (key for flat MICIN M17/4-FSK and droop-free baseband).
- **3-Oscillator / Cross-Mode Coexistence:** `TX-15Y` (dual-tone DTMF `REG_71` + `REG_72` via `REG_3F=0x0800`) is staged offline on `research/tx15y-dual-tone-offline-20261123`; if verified on RF, `REG_71 + REG_72 + REG_51/07` yields **three simultaneous independent FM oscillators**. Native FSK (`REG_5F`) + subaudio (`REG_51/07`) coexistence is also untested.

---

## 3. High-Value RX & Digital-Voice Misses

### 3.1 Full-Sensitivity (`-120 dBm`) 4-FSK / 9600-Baud / DV Receiver via `PA11` + Flat Discriminator (`REG_2B = 0x0700`)
- GP0's 1-bit IF tap is ~40 dB deaf (`-79 dBm` usable floor vs `-122 dBm` chip sensitivity, `docs/k6-characteristics.md`).
- `research/pa11-digital-audio` proved `PA11` digitizes RX audio at **17.5 kS/s** on `0x4829`, and `upstream/main:docs/k6-mic-probe.md` found `REG_47` select 4 outputs **pre-discriminator raw baseband** — yet **no branch combined `PA11` with `REG_2B = 0x0700` (bypass RX 300 Hz HPF + 3 kHz LPF + de-emphasis)** to get a **flat, full-sensitivity discriminator tap** for **YSF / DMR / M17 / Sotto 4-FSK and 9600-baud packet** with zero hardware mods.
- Moving the PA11 1-bit delta-sigma sampler onto a **timer interrupt** (upstream estimated ~16% CPU at 200 kHz for ~40 dB in 3 kHz) frees the CPU to run Sotto/4-FSK demodulation concurrently.

### 3.2 Concrete Root-Cause Lead for the `0x00F8` Leading-Word Anomaly (`FSK-09S-G` / `FSK-12` / `FSK-13`)
- **Mod-2 (2-word) FIFO parity pattern (updated with live FSK-13 result `ecfad13`):**
  - `FSK-10B` (32-word **even** frames): offsets `0, 0, 0, 0, 0, 0, 0, 0` (stayed in phase 0).
  - `FSK-12` (32-word **even** frames): offsets `2, 2, 2, 2` (stayed in phase 1).
  - `FSK-09S-C` (49-word **odd** frames): offsets `0, 2` (flipped on odd count).
  - `FSK-13` (33-word **odd** frames): offsets **`2, 0, 2, 0, 2, 0, 2, 0`** (flipped every single odd frame!).
  - This strongly points to a **mod-2 (2-word / 32-bit) internal FIFO pointer/alignment parity** that survives `REG_59 = 0x80F8` clears.
- Additionally, in `fsk_preload60_control_armed.c` and `fsk_sotto_l8_burst_armed.c`, **`REG_59 = 0x00F8` is the exact register write immediately preceding the first `REG_5F` FIFO write**, with **zero settle delay** after `REG_59 = 0x80F8` (TX FIFO clear) and **zero settle delay** before `REG_59 = 0x08F8` (TX enable). By contrast, both `fd6818b.rs` (`mdc1200_tone_tx`) and `upstream/main:c4lock.c` (`arm()`) write **`REG_5D` *after* `REG_59 = CTRL_BASE`** and insert a **20 ms settle delay** before `TX_EN`.
- **One-shot falsifiable discriminator:** Change `REG_59` base from `0x00F8` to `0x00E8` (15-byte preamble). If the stray leading word shifts from `0x00F8` to `0x00E8`, the SPI/FIFO-clear latching mechanism is directly proven.

---

## 4. Queued GitHub Issues (`tcarwash/flux_radio`, coordinated via `#11`)

*(Note: `#17` TX-24 `REG_40` + auxiliary `REG_74/44/45` & `REG_31` scrambler was already completed offline in `df13b4d`; root-cause findings were posted to `#7`, `#9`, and `#15`.)*

| Issue | Experiment | Target Hardware / Control | Status (2026-11-23) |
| --- | --- | --- | --- |
| `#19` | **TX-26:** Port `c4probe` (`REG_5F` sign + symbol-rate `REG_70[6:0]` magnitude) | Native FSK + `REG_70[6:0]` | **OFFLINE COMPLETE** (`research/tx26-c4fsk-bchip-offline-20261123`, `b86ff7a`, 9/9 Unicorn + pytest) |
| `#20` | **TX-27:** `REG_51` 8-bit signed DC frequency DAC (`REG_08=0x7FFFFF`, `REG_51[13, 6:0]`) + `REG_07`/`REG_51[9]` BW sweep | `REG_51`, `REG_08`, `REG_07` | **OFFLINE COMPLETE** (`research/tx27-reg51-signed-dac-offline-20261123`, `b8b634e`, 10/10 Unicorn + pytest) |
| `#21` | **TX-28:** Guarded fast-SPI `fd_write` (~4–5 µs vs 117 µs) for oversampled RRC 4-FSK | Firmware SPI driver (`fd6818b.rs`) | **OFFLINE COMPLETE** (`research/tx28-fastspi-rrc-offline-20261123`, `b856f443`, 8/8 Unicorn + pytest) |
| `#22` | **TX-29:** Open-loop `REG_36[5:0]` / `REG_19[3:0]` RF envelope stepping | `REG_36[5:0]`, `REG_19[3:0]` | Open / unclaimed (`OFFLINE`) |
| `#23` | **TX-30:** Close `gp0-live` silo — `REG_51[14]=1, [12]=0` external CDCSS TX discriminator | GP0 / PB1 (`TIM3_CH4` / `TIM14_CH1`) | Open / unclaimed (`OFFLINE`) |
| `#24` | **RX-01:** Full-sensitivity (`-120 dBm`) 4-FSK / DV RX via `PA11` + `REG_2B=0x0700` / `REG_47` select 4 | `PA11`, `REG_2B`, `REG_47` | **OFFLINE COMPLETE** (`research/rx01-pa11-flat-4fsk-offline-20261123`, `5001ef46`, 10/10 Unicorn + pytest) |
| `#25` | **TX-31:** Hardware CTCSS phase shifts (`REG_52[15:13]` `0°/120°/180°/240°`) & `REG_72=0xFFFF` (6348 baud) / `REG_58` FFSK-2400 TX | `REG_52`, `REG_58`, `REG_72` | Open / unclaimed (`OFFLINE`) |
