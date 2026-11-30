# Flux K6 (`FD6818B` / `0x4829`) — CW Shaping, New Modulations & Arbitrary Transmit Waveform Investigation

**Date:** 2026-11-23  
**Scope:** Read-only silicon-register, PCB-interconnect, and RF signal-processing investigation for the Flux K6 (`KD32F328` 96 MHz Cortex-M0 + `FD6818B` / `0x4829` RFIC + `HTL7G06S006P` LDMOS PA). Synthesizes and extends findings from `firmware/k6-aura/build/aura-fd6818b-port/src/drivers/fd6818b.rs`, `src/board/*.rs`, `docs/k6-rf-expansion-plan.md`, `docs/k6-morse.md`, `docs/k6-extra-low-power-lab.md`, `experiment/cw-low-fallshape:docs/k6-clean-cw-lab.md`, all local `research/*` branches, `upstream/main`, and BK4819/BK4829 register documentation.

**No firmware, radio, SPI flash, serial port, or RF state was modified by this document.**

---

## Evidence Boundary & Verification Classes

Emulator, datasheet, or `0x4819` evidence **never** establishes physical `0x4829` RF behavior. Every control point below is tagged explicitly:

- **`[P-4829]`** — Physically measured on `0x4829` conducted/air-coupled RF IQ.
- **`[P-4819]`** — Physically measured on `0x4819` (strong lead; must be verified on `0x4829`).
- **`[SILICON]`** — Documented BK4819/BK4829 register/bitfield, **untested on `0x4829` TX**.
- **`[PCB/PHYSICS]`** — Mathematical waveform synthesis or verified K6 schematic/pinout path, **untested on `0x4829` RF**.

All physical follow-ups remain subject to Flux bench gates: rated 50 Ω dummy load, calibrated/attenuated SDR capture, independent hardware TX watchdog, single-shot non-retrying execution, and verified readback restore of module slots and VFOs.

---

## 1. Priority Track A — Clean, Click-Free CW & Narrowband CW Operations

### 1.1 What Physical Measurements Already Showed on `0x4829`

Prior CW bench work (`experiment/cw-low-fallshape:docs/k6-clean-cw-lab.md`, `docs/k6-extra-low-power-lab.md`, and `research/tx24b-*:docs/k6-apc-fine-hysteresis-bandwidth.md`) established four critical physical facts:

1. **Asymmetric unshaped CW edges (click source) `[P-4829]`:** On VHF Low (`146.560 MHz`, unshaped key-up safety firmware `aad3207`), natural RF rise is a clean **5.25 ms**, while hard PA-off fall is **0.765 ms** — an abrupt trailing edge that generates key clicks.
2. **External APC loop instability knee `[P-4829]`:** Stepping **`REG_36[15:8]`** (the external APC target) down into intermediate values (`APC = 76–78` on UHF; `Medium` power on VHF) triggers a severe **~90–95 Hz relaxation oscillation** (`27 dB` amplitude ripple, `-3 dBc` sidebands at `±94.5 Hz`, and `150–195 Hz` within-mark frequency sawtooth/chirp). In TX-20, APC also showed **70–80% hysteresis** and a **48–91 Hz** envelope roll-off.
3. **Stable factory-Low carrier baseline `[P-4829]`:** Holding `APC = 180` (UHF Low) gave a rock-solid carrier (**0.2 dB** ripple, `-48 dBc` close-in spurs). Five-step APC shaping on UHF Low improved `500–2000 Hz` integrated sidebands by `5–6 dB` (`-34 → -40 dBc`, `-37 → -42.8 dBc`), but passing through intermediate APC targets on VHF proved fragile and failed field testing (`ce50782`).
4. **Clean independent MCU sidetone `[P-4829]`:** `PA11` (`TIM1_CH4`) 700 Hz square-wave sidetone produced zero measurable RF carrier degradation (`-53/-61 dBc` at 700/1400/2100/2800 Hz offsets).

### 1.2 The Overlooked Solution: Open-Loop Silicon Driver Shaping (`REG_36[5:0]` + `REG_19[3:0]` + Fast SPI) `[SILICON]`

Every prior CW envelope attempt **only varied `REG_36[15:8]` (the external APC target)** while holding the internal silicon RF driver gain fixed (`0x22` UHF / `0x08` VHF) and `REG_19[3:0]` fixed (`0x1`).

`fd6818b.rs` exposes **three open-loop RF amplitude controls inside the BK4829 silicon** ahead of the external PA, plus a fast driver gate:

| Register & Bits | Field | Range / Function | Why It Matters for CW |
| :--- | :--- | :--- | :--- |
| **`REG_36[5:3]`** | `padrv_gain` | 3 bits (`0..7`), internal PA driver stage 1 | Open-loop RF drive attenuation ahead of external PA; zero external APC RC pole |
| **`REG_36[2:0]`** | `pa_gain_vreg` | 3 bits (`0..7`), internal PA driver stage 2 | Combines with `[5:3]` for **64 open-loop drive codes** |
| **`REG_19[3:0]`** | `pabias_out` | 4 bits (`1.3 V .. 2.8 V` in `0.1 V` steps) | Internal PA bias DAC; never stepped dynamically |
| **`REG_30[3]`** | `padrv_en` | 1 bit (`1` = on, `0` = off) | Hard internal RF driver cutoff after ramp completes |
| **`REG_37[9, 5]`** | `RF LDO` 2.4V/2.7V & bypass | 2 bits | Secondary RF driver supply step |

**Why pairing this with Fast SPI (TX-28, ~4–5 µs/write vs. stock 117 µs) is transformative for CW:**

- **Click-free raised-cosine falling (and rising) edge without hitting the APC knee:** Keep `REG_36[15:8]` at its stable factory-Low operating point (never dwelling in the unstable `70–78` APC region), and smoothly step `REG_36[5:0]` down over **4–5 ms** (matching the 5.25 ms natural rise) using a calibrated monotonic LUT, *then* cut `REG_30[3]` / `REG_36[7]` (`PACTL=0`) for zero inter-element leakage.
- **Testable APC interaction hypothesis:** Because the external APC loop has a ~48–91 Hz (~2–3 ms) time constant, a 4–5 ms ramp-down on `REG_36[5:0]` could cause the APC loop to temporarily boost `PACTL` as RF drive drops ("APC windup"). Three falsifiable strategies handle this cleanly:
  1. **Driver-only / QRP CW mode (`REG_36[7] = 0`, `PACTL` off):** Pure open-loop silicon CW with **zero external APC loop** (mW-class QRP exciter; also tests whether QRP CW has clean key-up isolation with PLL locked).
  2. **Open-loop clamped-bias mode:** Hold `REG_36[15:8]` clamped/fixed while ramping `REG_36[5:0]` and `REG_19[3:0]` together.
  3. **Coordinated fall:** Ramp `REG_36[5:0]` down to minimum over 4 ms while stepping `REG_36[15:8]` downward only *after* RF drive is already attenuated, avoiding sustained dwell in the oscillating APC band.
- **Full Break-In (QSK) & Leakage Path:** Measure carrier leakage with `REG_30[3]=0` (`padrv_en=0`) + `REG_36[7]=0` (`PACTL=0`) while keeping PLL locked (`REG_30[7:4]=1111`), versus full `enter_rx()` switching (`docs/k6-tx-tail-cw-feasibility-20261121.md`). Note that Aura's `tx_on()` takes `1.4–1.9 s` from cold RX, whereas keeping PLL/TX armed or shortening `enter_tx()`/`enter_rx()` turnaround is essential for real CW break-in.

### 1.3 True Narrowband A1A CW Receive Synergy `[P-4819 / SILICON]`

Currently `c/k6/mod/morse.c` (`docs/k6-morse.md`) decodes **FM MCW** via the hardware tone detector (`REG_0B`), not true A1A carrier CW. Combining three existing pieces enables a real narrowband CW HT receiver with zero hardware mods:

1. **Zero-IF product detector:** `REG_3D = 0x0000` + `REG_47` USB bit (`0x0400`) + `REG_73[4] = 1` (AFC off) — already implemented in `fd6818b.rs` (`apply_modulation(Modulation::Cw)`).
2. **Full-sensitivity (`-120 dBm`) digital audio capture via `PA11`:** Proven at `17.5 kS/s` on `0x4829` (`research/pa11-digital-audio`, `RX-01`), avoiding the ~40 dB deaf GP0 1-bit IF tap.
3. **Software narrow CW DSP filter (200–500 Hz) + envelope/Goertzel Morse decoder** running on the 96 MHz Cortex-M0, driving the scrolling tape in `morse.c` on real A1A CW signals!

### 1.4 Bench-Only Bessel-Null CW `[PHYSICS]`

Holding the PA completely steady at stable factory Low (`APC=180`, 0.2 dB ripple) and ramping tone oscillator `REG_70` from $\beta = 2.4048$ (first zero of $J_0(\beta)$, where carrier power at $f_c$ vanishes identically) down to $\beta = 0$ yields a mathematically exact, zero-hysteresis raised-cosine carrier envelope at $f_c$. **Bench / IF-filtered / dummy-load only** — during key-up the RF energy is shifted into FM sidebands at $f_c \pm n f_d$ rather than extinguished.

---

## 2. Priority Track B — The "Holy Grail": Arbitrary Complex Waveforms (SSB, AM, QAM, OFDM)

Any arbitrary bandlimited complex baseband waveform $z(t) = I(t) + jQ(t)$ transmitted at carrier $f_c$ is mathematically identical to a **polar signal**:

$$s(t) = A(t)\cos\!\bigl(2\pi f_c t + \phi(t)\bigr), \qquad A(t) = \sqrt{I(t)^2 + Q(t)^2} \ge 0, \qquad \Delta f(t) = \frac{1}{2\pi}\frac{d\phi(t)}{dt}$$

Because the `FD6818B` has **no Cartesian I/Q upconverter mixer**, achieving true narrowband **SSB, AM, QAM, and OFDM** on unmodified hardware requires solving **Axis 1 (wideband signed instantaneous frequency $\Delta f(t)$)** + **Axis 2 (fast open-loop RF envelope $A(t)$)** simultaneously (a **Polar / Kahn EER / uSDX-style** transmitter), calibrated with bench-measured **AM-AM and AM-PM LUT predistortion**.

```
                        KD32F328 MCU (96 MHz)
              +----------------------------------------+
              | I(t), Q(t) -> CORDIC -> A(t), df(t)    |
              +-------------------+--------------------+
                                  |
             Fast 3-wire SPI (~4-5 us, ~200 kWrites/s)
               +------------------+------------------+
               v                                     v
   [AXIS 1: INSTANTANEOUS FREQ df(t)]     [AXIS 2: ENVELOPE A(t)]
   - REG_5F = 0xFFFF (wideband +1 DC)     - REG_36[5:0] (64 open-loop drive states)
   - Sign: REG_59[9] TX invert            - REG_19[3:0] (16 PA bias DAC steps)
     OR static -D via REG_51/REG_08       - REG_30[3] padrv_en (1-bit / dither)
   - Mag: REG_70[6:0] & REG_40[11:0]      - 100-200 kHz Delta-Sigma dithering
   - PLL BW: REG_1F charge-pump/loop-R    - AM-AM & AM-PM LUT predistortion
               |                                     |
               v                                     v
       Fractional-N PLL VCO  -------------->  RF Driver -> External PA (HTL7G06S006P)
               |                                     |
               +--------------> s(t) = A(t) cos(w_c t + phi(t))
```

---

### 2.1 Axis 1 Breakthrough: The Wideband Signed DC Frequency DAC `[SILICON]`

*(Not explored in any prior branch or `external_findings.md`)*

`TX-27` (`REG_51[13, 6:0]` + `REG_08 = 0x7FFFFF`) operates on the **subaudio path**, which may remain capped near ~300 Hz unless `REG_51[9]`/`REG_07` widens its LPF. By contrast, the **native FSK modem** (`REG_58[15:13] = 000`, raw FSK, scrambler OFF) injects directly into the **wideband FM path** (already proven clean at 4800 baud on `0x4829`).

Streaming **`REG_5F = 0xFFFF` (all ones)** at a slow baud rate (`REG_72`, with `REG_5D[7:5]` + `[15:8]` set to max 2,048 bytes = 16,384 bits = **13.6 s continuous** at 1200 baud even without FIFO refill, or indefinitely with the `REG_5E[9:3]` refill fix) produces a **constant DC `+1` level on the wideband modulator**.

Two novel ways turn this into a **full signed wideband arbitrary $\Delta f(t)$ DAC at up to ~200 kS/s** (with TX-28 fast SPI):

1. **Path 1A — Live `REG_59<9>` TX Polarity Invert (0 hits across all branches):**
   - BK4819 `REG_59<9>` is **`Invert FSK Data (TX Mode)`** (`0` = normal, `1` = inverted).
   - If toggling `REG_59<9>` acts immediately mid-transmission (analogous to `REG_51<13>` in TX-16N), combining `REG_59<9>` (sign) with **`REG_70[6:0]`** (7-bit magnitude) and/or **`REG_40[11:0]`** (12-bit global deviation multiplier, already `[P-4829]` in TX-24) yields an **8-bit to 13-bit signed wideband DC frequency DAC**.
2. **Path 1B — Differential Static Subaudio Bias (Works EVEN IF `REG_59<9>` is latched):**
   - Hold `REG_08 = 0x7FFFFF` + `REG_51` inverted at a **static negative DC offset** $-D$ (`[P-4829]` DC-stable in TX-16N).
   - Simultaneously stream `REG_5F = 0xFFFF` (constant `+1`) while updating **only `REG_70[6:0]`** (`0..127` → $0 \dots +2D$) in a **single 4–5 µs SPI write**:
     $$\Delta f(t) = -D + k \cdot \text{REG\_70}[6:0](t) \in [-D, +D]$$
   - Because `REG_51` is **static DC**, the subaudio LPF never touches the dynamic waveform! Only the **wideband** `REG_70` path moves — giving **zero sign-flip glitch, zero baud-grid quantization, true DC response, continuous carrier phase, and up to ~200 kS/s update rate**.
   - **Zoomable resolution via `REG_40[11:0]`:** Setting `REG_40` low zooms full scale down to $\pm 50\text{ Hz}$ (**~0.8 Hz/LSB**) for native direct-RF **WSPR (1.465 Hz), FT8 (6.25 Hz), JT9, Q65, JS8**; setting `REG_40` high scales to $\pm 5\text{ kHz}+$ for **M17, DMR, YSF, MSK144, LoRa-CSS, and Polar SSB/QAM/OFDM phase trajectories**.

**Gate checks required:** Verify (1) zero DC droop during sustained `REG_5F = 0xFFFF` (partially covered by TX-26 P2's 240-zero/240-one check), (2) that `REG_70[6:0]` multiplies after any FSK baseband filter, and (3) clean linear summing of `REG_5F` + `REG_51`.

### 2.2 Untapped Silicon Bypass, Gain & PLL-Bandwidth Registers `[SILICON]`

Zero hits across all ~25 branches for every one of these documented BK4819/BK4829 registers:

| Register & Bits | Documented Function | Modulation / Waveform Payoff |
| :--- | :--- | :--- |
| **`REG_47<0>`** | `AF Tx Filter Bypass All` (`1` = bypass all) | Bypasses the *entire* TX AF filter bank in one bit (prior MICIN audits only toggled `REG_2B[2:0]`). |
| **`REG_30<8>`** | `DISC Mode Disable` (`0` = enable DISC mode; `STATE_TX_ON=0xC1FE` holds it `1`) | Raw discriminator/baseband bypass mode; completely untested on TX. |
| **`REG_43<8:6>`** | `AF TX LPF2` bandwidth select | Secondary TX baseband LPF cutoff knob. |
| **`REG_2E<9:8>`** | `CTCSS/CDCSS Tx Gain2` (`00`=+12 dB, `01`=+6 dB, `10`=0 dB, `11`=-6 dB) | Gives TX-27 (`REG_51`) **18 dB (8×)** range scaling: +12 dB unlocks full ±4–5 kHz deviation; -6 dB halves the LSB step for sub-Hz FT8/WSPR. |
| **`REG_1F<11:8, 7:4, 3:0>`** | PLL charge-pump current (`pll_cp_bit_0/1`) & loop resistor (`pll_r_bit_0/1`) | **PLL loop bandwidth is the hard physical ceiling on FM/polar phase modulation bandwidth.** Widening loop BW via `REG_1F` can push modulation bandwidth from a few kHz to tens of kHz (test RX-only first!). |
| **`REG_1F<15:12>`** | `vco_regvco_vbit` (4-bit VCO LDO voltage) | Direct analog **VCO pushing** — sub-µs perturbation of VCO frequency/phase bypassing DSP (PLL corrects after $1/f_{\text{loop}}$, yielding an impulsive phase kick). |
| **`REG_37<9, 5>`** | `RF LDO` voltage (`2.4V`/`2.7V`) & bypass | Direct RF driver supply rail stepping (auxiliary open-loop AM knob). |

### 2.3 Axis 2: Fast Open-Loop Envelope & ΔΣ Polar Modulation `[SILICON / PHYSICS]`

To achieve **SSB voice (2.4–2.7 kHz BW)**, **AM (3–6 kHz BW)**, **QAM-16**, or **narrowband OFDM**, envelope $A(t)$ needs **>3–10 kHz bandwidth** — far above the ~48–91 Hz external APC loop. Four techniques unlock fast envelope control on unmodified silicon:

1. **Direct 6-bit silicon driver modulation (`REG_36[5:0]`) + 4-bit bias (`REG_19[3:0]`):** Zero external APC RC pole; updated at up to 200 kS/s via fast SPI.
2. **Driver-only QRP mode (`REG_36[7]=0`) vs. Split-Band (Two-Point) AM (`REG_36[7]=1`):**
   - With `PACTL=0`, the RFIC driver operates strictly open-loop (mW-class bench exciter, zero APC loop fighting and zero external PA saturation).
   - With `PACTL=1`, holding `REG_36[15:8]` fixed at a Class-AB bias point (or letting slow APC handle `<50 Hz` average power) while `REG_36[5:0]` modulates fast AC envelope `>50 Hz` bypasses the slow APC pole.
3. **100–200 kHz 1st-Order ΔΣ Noise-Shaped Envelope Dithering (`REG_36[5:0]` or `REG_30[3]` `padrv_en`):**
   - Even if only 8–16 codes of `REG_36[5:0]` are smooth and monotonic, dithering between adjacent codes with a 1st-order ΔΣ loop at 100–200 kHz pushes quantization noise out to 50–100 kHz while delivering **>40 dB dynamic range inside 3 kHz**.
   - **uSDX / QCX-SSB precedent:** A saturated FET PA with 3–4 bits of envelope resolution + bench-calibrated **AM-AM and AM-PM predistortion LUTs** produces intelligible, clean narrowband SSB.
   - **Mandatory spectral gate:** Because the external `HTL7G06S006P` PA is biased for FM and ΔΣ dithering generates out-of-band switching products, **every polar mode must be verified on an RSPduo/spectrum analyzer for adjacent-channel splatter (ACLR) before ever leaving a dummy load**.
4. **Lead-Lag Pre-Emphasis on `REG_36[15:8]`:** Within the hysteresis-free 80–100% APC zone (94% at 48 Hz → 40% at 91 Hz), digital lead pre-emphasis can flatten slow AM response out to ~300–400 Hz as a low-risk intermediate step.

### 2.4 Constant-Envelope Complex $I(t)+jQ(t)$ Synthesis — Works Today on Proven `REG_70`/`REG_71` `[PHYSICS]`

Two exact mathematical techniques synthesize arbitrary complex $A(t)e^{j\theta(t)}$ inside a receiver passband **on a 100% saturated PA with zero amplitude hardware**:

1. **Narrowband FM $n=+1$ Sideband Complex Synthesizer (`REG_71` + `REG_70`, both `[P-4829]`):**
   Modulating the carrier at $f_c$ with tone oscillator `REG_71` at $f_d + \frac{1}{2\pi}\dot\theta(t)$ and peak deviation $\Delta f(t) = \beta(t) f_d$ via `REG_70[14:8]` produces:
   $$e^{j\,\beta(t)\sin(2\pi f_d t + \theta(t))} = J_0(\beta) + \underbrace{J_1(\beta(t))\,e^{j\theta(t)}}_{\text{Exact } I(t)+jQ(t)}\,e^{+j 2\pi f_d t} - J_1(\beta(t))\,e^{-j\theta(t)}\,e^{-j 2\pi f_d t} + \cdots$$
   - At $f_c + f_d$, an SSB/SDR receiver sees an **exact, carrier-free, linear complex waveform** $J_1(\beta(t))e^{j\theta(t)}$ with `0.097 Hz` / `<0.2°` phase precision (`REG_71`, TX-15U/V/W) and monotonic amplitude from exact `0.000` to `0.582` (`REG_70`, TX-15X).
   - At $n=0$ ($f_c$), $J_0(\beta)$ sweeps smoothly from **`+1.000`** through **exact zero** ($\beta=2.4048$) to **`-0.403`** ($\beta=3.8317$, instant 180° BPSK inversion).
2. **Time-Domain Phase Outphasing (PDAM):** Using Axis 1's fast wideband frequency DAC, adding an out-of-band phase dither $\phi(t) = \theta(t) + \arccos(A(t))\cdot\operatorname{sgn}(\cos 2\pi f_d t)$ synthesizes exact $A(t)e^{j\theta(t)}$ at $f_c$.

> **Hard Regulatory & Spectral Warning:** Neither Bessel sideband synthesis nor PDAM suppresses out-of-band energy on the air — Method 1 radiates the carrier ($J_0$, unless nulled near $\beta=2.405$ for DSB-SC) plus the mirror sideband ($J_{-1}$) and higher FM orders; Method 2 pushes $(1-A^2)$ power to $f_c \pm f_d, \pm 3f_d$. Restrict these to **dummy-load/conducted testing**, **intentional DSB/FM-mask experiments**, or **driving an external narrowband IF crystal filter + transverter**.

---

## 3. Additional Untapped Digital Modes in Existing Silicon

Consolidating `external_findings.md` with newly identified register extensions:

| Mode / Capability | Silicon Path | Status |
| :--- | :--- | :--- |
| **True 4800–6348 baud 4-FSK (M17, DMR, YSF/C4FM, FuSotto)** | `REG_5F` sign + symbol/oversampled `REG_70[6:0]` mag + TX-28 Fast SPI (4×–8× RRC: `-45 to -49 dB` ACPR, `<2.5%` EVM); `REG_72=0xFFFF` reaches 6348 baud (12.7 kbps gross) | `[P-4819]`, offline TX-26/TX-28 |
| **Continuous 2,048-byte FSK frames & 5 ms gaps** | Fix `REG_5E[9:3]` threshold + `REG_02` write-0-before-read + `REG_3F[14]` IRQ + `REG_5D[7:5]` 11-bit length + `REG_59=0x0000` (1B preamble + 2B sync) | `[P-4819]` |
| **Hardware FFSK-1200/1800, FFSK-1200/2400, NOAA SAME + Scrambler** | `REG_58[15:13]` + `REG_59[13]` (repeater-compatible 2400 bps audio-band MSK directly from FIFO) | `[SILICON]` |
| **Direct-RF Weak-Signal Modes (true WSJT-X FT8, FT4, WSPR, JT9, Q65, JS8, MSK144, LoRa CSS)** | Axis 1 (`REG_5F=0xFFFF` + `REG_70`/`REG_40`) or TX-27 (`REG_51[13,6:0]` + `REG_2E[9:8]`) with `REG_40` zoomed for sub-Hz steps | `[SILICON]` |
| **Hardware 4-State Subaudio PSK (`0°/120°/180°/240°`)** | `REG_52[15:13]` on `CTCSS0` (low-rate repeater-transparent signaling under voice; also prime lead for TX-16D phase behavior) | `[SILICON]` |
| **3-Oscillator Simultaneous FM / Chordal MFSK** | `REG_71` + `REG_72` (`REG_3F=0x0800`, TX-15Y) + `REG_51/07` (CTCSS) | `[P-4829]` (2 of 3) |
| **Zero-SPI Hardware Timer/DMA 1-Bit ΔΣ Modulation** | `PB1` (`TIM3_CH4`/`TIM14_CH1`/`TIM1_CH3N`) → `GP0` with `REG_51[14]=1, [12]=0` (TX-30 settles GP0 vs. GPIO6 routing on `0x4829`) | `[P-4829]` (RX GP0 only) |
| **TX Voice Scrambler Baseband Mixer** | `REG_31[1]` + `REG_71` programmable frequency-inversion mixer on TX audio | `[SILICON]` |

---

## 4. Tier 2 Build Guide — Zero-Soldering External K-Jack Loopback Plug (`PA11` → `MICIN`) `[PCB/PHYSICS]`

When you are ready to build a ~$1 passive plug (no opening the radio, no soldering on the PCB), the K6's unmodified Kenwood K1 side jack exposes both an MCU DMA-driven 96 MHz PWM DAC and the RFIC's `MICIN` pin:

- **`PA11` (`TIM1_CH4`, DMA Ch 5):** Already passes through a 2-pole RC reconstruction filter (`4.7k / 3.9nF / 4.7k / 22nF / 22k / 1uF`) to the speaker audio path (**2.5 mm Tip `SPK`** on standard K1; verify on your unit!).
- **`PA9` (`USART1_TX` / `TIM1_CH2`):** Available on the **3.5 mm Ring `TXD`** (alternative single-plug option if serial is not needed).
- **`MICIN`:** Exposed on the **3.5 mm Tip `MIC`** (standard K1; verify on your unit!).

**Using `PA11` (`SPK`) → `MICIN` keeps live serial UART (`PA9`/`PA10`) 100% free on the bench** while turning the K6's own Cortex-M0 into a standalone 16-bit DMA arbitrary baseband modulator for **M17, DMR, YSF, 9600-baud G3RUH packet, FreeDV, VARA-style OFDM-over-FM, SSTV, APRS, PSK31, RTTY, Olivia**, and **AC-balanced polar phase trajectories**!

### 4.1 Critical Safety & Pinout Verification (MUST Measure Before Connecting)

> **CRITICAL PTT TRAP:** On standard Kenwood K1 radios, the **2.5 mm Sleeve is `GND`** while the **3.5 mm Sleeve is `PTT` (active-low)**. **Shorting the 2.5 mm Sleeve to the 3.5 mm Sleeve keys the transmitter continuously!** Never tie the two sleeves together without an intentional PTT switch/isolation.

> **CRITICAL LEVEL & BIAS TRAP:** `MICIN` carries an internal electret DC bias (~1.3–2.0 V) and expects **~10–50 mVpp** audio. Driving it directly from the speaker amp (`PB2=1`) without DC blocking and attenuation will clip or stress `MICIN`.

Verify standard K1 contacts on your specific K6 unit with a multimeter (radio OFF for continuity, then ON in idle RX for DC voltages) before connecting:

| Standard K1 Contact | Typical Signal | Bench Pre-Check |
| :--- | :--- | :--- |
| **2.5 mm Tip** | `SPK` (audio out, `PA11` + `AF_OUT`) | Play beep/tone with `PB2=1`; confirm AC signal on scope |
| **2.5 mm Ring** | `RXD` (`PA10`, UART RX / shared PTT detect) | Do not load if using live serial |
| **2.5 mm Sleeve** | `GND` | Continuity to battery negative / antenna shield |
| **3.5 mm Tip** | `MIC` (`MICIN`) | Radio ON (or keyed PA-off): expect ~1.3–2.0 V DC bias through kΩ pull-up |
| **3.5 mm Ring** | `TXD` (`PA9`, UART TX / `TIM1_CH2`) | Leave free for live serial (or optional alternate PWM source) |
| **3.5 mm Sleeve** | `PTT` (active-low to `GND`) | **LEAVE OPEN** (do NOT tie to 2.5 mm Sleeve!) |

### 4.2 Conservative Passive Attenuator Schematic (~40 dB Starting Pad)

```
2.5mm Tip (SPK / PA11) ---[ C1: 4.7 uF NP ]---+---[ R1: 47 kOhm ]---+---[ C2: 4.7 uF NP ]---> 3.5mm Tip (MICIN)
                                                                     |
                                                                [ R2: 470 Ohm ]
                                                                     |
2.5mm Sleeve (GND) --------------------------------------------------+  (3.5mm Sleeve / PTT LEFT OPEN!)
```

- **Why two `4.7 µF` non-polarized caps (`C1`, `C2`):** Blocks both the speaker-amp DC offset (~VCC/2) and `MICIN`'s electret DC bias independently; keeps low-frequency roll-off near ~10–35 Hz into typical kΩ `MICIN` impedance.
- **Why `47 kΩ` / `470 Ω` (100:1 = −40 dB):** Presents a harmless high-impedance load to the speaker amp and scales a 1–3 Vpp `PA11` waveform down to a safe **10–30 mVpp** at `MICIN`. (If `AF_OUT` is muted via `REG_47` and `PA11` runs at controlled duty, trim `R2` between `220 Ω` and `2.2 kΩ` after measuring actual RF deviation on a dummy load with a 1 kHz test tone!)
- **Full silicon bypass stack during `MICIN` TX:**
  - `REG_30 = 0xC1FE` (`micin_en = 1`, `afout_en = 0` or muted via `REG_47` so RX audio cannot feed back into `SPK`!)
  - `REG_47[0] = 1` (`AF Tx Filter Bypass All`)
  - `REG_2B = 0x0307` (disable TX 300 Hz HPF, LPF1, pre-emphasis)
  - `REG_7E[5:3] = 000` (bypass TX DC-cancel filter)
  - `REG_4B[5] = 1` (disable ALC)
  - `REG_19[15] = 1` (disable MIC AGC)
  - `REG_43[8:6]` swept for widest `AF TX LPF2`
- **Acoustic/electrical feedback guard:** Always mute `AF_OUT` (`REG_47 = AfOutState::Mute`) during TX so the BK4829 cannot feed anything onto the speaker node while `PA11` drives it.

---

## 5. Tier 3 (Minimal Reversible PCB Mods) & Tier 4 (Hard Silicon Limits)

| Tier | Approach | What It Unlocks | Physical Boundary |
| :--- | :--- | :--- | :--- |
| **Tier 3A** | **1-cap `MICIN` DC bridge** (Mobilinkd `C77`-style mod + `REG_7E[5:3]=000`) | True **DC to >10 kHz flat FM** from `PA11`/`PA9` or external DAC (direct-RF FT8/WSPR/M17/DMR/MSK144/LoRa/polar phase) | Constant envelope unless paired with Axis 2 envelope |
| **Tier 3B** | **External 26 MHz VCXO / Si5351 ref pulling** (`XTAL` pad + `REG_40=0`, per FD6818 DMR guide) | Sub-Hz ultra-stable direct RF frequency modulation (PLL BW tunable via `REG_1F`) | Constant envelope; requires external clock source |
| **Tier 3C** | **uSDX-style PA Drain/Gate EER Mod** (MCU `TIM` PWM + LC filter → `HTL7G06S006P`) | **True 5 W linear Polar/EER SSB, AM, QAM, OFDM** with full efficiency and zero APC hysteresis | Narrowband (~3–15 kHz, set by EER filter & PLL BW) |
| **Tier 4** | **External Cartesian I/Q Front-End / SDR** (PlutoSDR, AT86RF215, quadrature mixer) | **True broadband (>20 kHz – MHz) arbitrary complex I/Q** with `-50 dBc` ACLR | Hard wall of BK4829 silicon (no I/Q mixer, no linear PA) |

---

## 6. Prioritized Falsifiable Bench Experiment Roadmap

Ordered specifically for **CW + SSB/AM/QAM/OFDM first**, with every step designed to be inert-by-default, single-shot, dummy-loaded, and independently scored on raw SDR IQ:

| Order | Experiment | Target Control Points | Falsifiable Pass Criteria | What It Unlocks |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **EXP-A (CW & Envelope Grail — extends `TX-29` / `#22`)** | `REG_36[5:0]` (64 codes), `REG_19[3:0]` (16 codes), `REG_30[3]` (`padrv_en`), `REG_37[9,5]` + TX-28 Fast SPI | Measure RF amplitude, AM-PM phase shift, step rise/fall time, and APC-windup behavior in both `PACTL=0` (driver QRP) and `PACTL=1` (factory Low) modes; then test a **4–5 ms raised-cosine CW falling edge** on VHF/UHF Low with zero ~90 Hz oscillation and reduced `500–2000 Hz` key-click sidebands | **Click-free CW** on VHF & UHF + **Axis 2 (fast envelope)** for Polar SSB/AM/QAM/OFDM |
| **2** | **EXP-B (Frequency Grail)** | `REG_5F=0xFFFF` + `REG_59<9>` TX invert + static negative `REG_51`/`REG_08` + fast-SPI `REG_70[6:0]` & `REG_40[11:0]` | Confirm (a) zero droop over sustained `0xFFFF`, (b) live vs. latched `REG_59<9>`, (c) clean signed `[-D, +D]` sweep via single-write `REG_70[6:0]` against static `-D` `REG_51`, and (d) `-3 dB` modulation bandwidth up to 50 kS/s | **Axis 1 (wideband signed DC frequency DAC)** → direct-RF FT8/WSPR/MSK144/M17/DMR/LoRa + Polar phase axis |
| **3** | **EXP-C (First True Zero-Mod Polar Complex TX)** | Joint **EXP-A + EXP-B** with calibrated AM-AM & AM-PM LUTs (+ optional 100 kHz ΔΣ envelope dithering) | Conducted dummy-load SDR capture of (a) two-tone SSB test (measure opposite-sideband & IMD3 suppression), (b) 1 kHz AM (modulation depth & THD), and (c) held-out 16-QAM / 4-subcarrier OFDM frame with pilot-only equalizer EVM + RSPduo ACLR check | **True zero-mod narrowband SSB, AM, QAM, and OFDM on an HT** |
| **4** | **EXP-D (Zero-Risk Complex Pipeline Proof)** | Already-proven `REG_71` + `REG_70` (`n=+1` FM sideband $J_1(\beta)e^{j\theta}$ & $n=0$ Bessel null $J_0(2.405)=0$) | Dummy-load held-out 16-QAM decode at $f_c + 2\text{ kHz}$ plus carrier-null depth measurement at $\beta=2.405$ | Immediate end-to-end complex IQ/EVM verification before any new registers are armed (dummy-load / DSB / IF-filter only) |
| **5** | **EXP-E (Zero-Solder Standalone Arbitrary Baseband)** | Passive K-jack loopback plug (§4.2: `PA11` → `MICIN`) + `REG_47[0]=1`, `REG_2B=0x0307`, `REG_7E[5:3]=000`, `REG_4B[5]=1`, `REG_19[15]=1`, `REG_43[8:6]` | Swept frequency response `10 Hz – 15 kHz` isolating each silicon filter bit vs. PCB coupling cap, then standalone DMA-generated M17 / FreeDV / OFDM-over-FM capture | Standalone PC-free arbitrary baseband TX with live UART preserved |
| **6** | **EXP-F (PLL Bandwidth & Auxiliary Silicon)** | `REG_1F` (RX-only first: `pll_cp_bit`, `pll_r_bit`, `vco_regvco_vbit`), `REG_2E[9:8]` + TX-27, TX-30 GP0 routing (`REG_51[14]=1,[12]=0`) | Measure PLL loop-BW change and VCO pushing safely in RX before any TX; verify `REG_2E` 18 dB subaudio scaling and GP0 vs. GPIO6 routing | Wider modulation ceiling for all modes + zero-SPI hardware-DMA 1-bit ΔΣ option |
