# K6 GP0 microphone input level: one-radio AIOC bench and opt-in PGA candidate

Date: December 5, 2026 | Bench: `tyler-ldesktop` | K6 B-chip | antenna on dummy load.

## Main finding

The earlier GP0 DMA mic route used `REG_7D[4:0] = 31`, yet the older physical RF-verified GP0 raw-group captures had poor **15–17dB pre-vocoder tone-to-residual** at a strong nominal 0.1Vpp mic input. Raw popcounts were about **3.2–3.5 of 64 counts peak** above a nominal mean 32 and around **1.3 counts residual RMS**. More digital gain after popcount/decimation cannot independently improve signal/noise. Existing strong AA3 prefilters lost 4.62dB of 2.8kHz speech-band signal and worsened its tone-to-residual SNR; they are not a complete solution.

A **new receive-only actual K6 register census** over the new AIOC cable used the opt-in API2 *transient RAM-only* probe `c/k6/mod/gp0_gain_rx_regs.c` and `tools/k6_aioc_gp0_regs.py`, with DTR=0 RTS=1 and a held serial-port lock:

| Physical register | RX result | Cautious interpretation |
| --- | --- | --- |
| Chip ID | 0x4829 | Verified B-chip |
| REG18 | **0x4525** | High five bits = **8**, matching the documented default mic PGA code for the FD6818 register family |
| REG19 | 0x1041 | Configuration only; its mic AGC semantics for this B-chip unverified |
| REG7D | 0xE923 | Low five bits = 3 *in RX*; not the old TX GP0 override of 31 |
| REG30 | 0xBFF1 | RX mode, ADC/TX state irrelevant to a later GP0 capture |
| REG47 / REG48 | 0x6040 / 0x82DF | RX audio route |
| REG64 | 0x00A3 | RX VOX/status reference only |

The short RAM module reported a normal return value 18 and the K6 remained standby idle. Source `REG18[15:11]` is identified as **analog microphone PGA** in the FD6818 programming guide, *but its exact B-chip behavior under the GP0 TX route is still unverified*. It may be another gain stage *upstream* of the sampled PDM noise. It is a better lead than blindly increasing post-decimator PCM.

Private RAM probe evidence: `/home/tyler/flux-bench/sotto-aioc-20261205/gp0-idle-registers.json`. No firmware or SPI library mutation and no PTT occurred during this operation.

## External microphone stimulus: actual AIOC-to-RF baseline

The radio's current firmware is **`d51e645b7196bbc0`**, API max 27, `sotto=false` and no Sotto GP0 capture service. The radio was in FM wide at 443.500MHz with the dummy load. The AIOC's volume was 0dB, capture was at 48kHz/16bit mono, and fixed-gain RTL-SDR at 443.375MHz center monitored the carrier with 20dB tuner gain. AIOC PTT was applied for only a finite one-second 1kHz tone, with a 5s software watchdog and explicit DTR=0, RTS=1 on exit.

These readings **measure standard analog FM output**, not GP0 capture quality:

| AIOC injected tone level | Coherently recovered FM deviation peak | RTL ADC near clipping | Notes |
| --- | ---: | ---: | --- |
| -30dBFS | 26 Hz | 0% | First low-drive baseline |
| -24dBFS | 38 Hz | 0% | First low-drive baseline |
| **-18dBFS** | **193 Hz** | 0% | Distinct carrier and audio |
| **-12dBFS** | **296 Hz** | 0% | Distinct carrier and audio |
| **-6dBFS** | **554 Hz** | 0% | Half-scale digital peak, no SDR clipping |

The relationships are not perfectly linear across all five attempts. AIOC hardware DAC voltage and mic-jack input volts were **not independently calibrated**, so do **not** label a particular dBFS as physically 0.1Vpp or directly compare its gain to the old external generator. The −6dBFS output and all earlier captures are private under `/home/tyler/flux-bench/sotto-aioc-20261205/`. Every PTT command was released. No source recording was added to git.

## Isolated development candidate — NOT installed

`K6_SOTTO_GP0_PGA_SWEEP=1` is a **default-off** opt-in host build flag, requiring API30 mic services, expanded RAM0, fast GP0 ISR and no GP0 anti-alias prefilters.

In that **experimental-only** firmware, the already existing API30 `mic_stream(op=7, ptr=0, n=...)` route-only contract accepts:

- `n=0`: old behavior, **no write to REG18**.
- `n=8,9,10,11,12`: request exactly that code in `REG18[15:11]`, preserving the other 11 bits. The host captures the original full 16-bit register, verifies exact readback and **restores it on microphone route teardown**. Unexpected values fail before any RFIC route mutation, and an unsupported/mismatched register write invokes the existing cleanup path.

The ordinary API30 op0 PCM path and the default firmware build remain unchanged. No global register changes or indefinite gain setting are added.

The existing bounded `GP0 RAW AIR` C diagnostic now supports **`-DGPRAW_PGA_CODE=0/8/9/10/11/12`**. Its default remains code0, with the original module name and behavior. Nonzero variants advertise `GP0 PGA RAW` and **first require an opt-in API30 `mic_stream(op=11)` capability response of `0x4750`** (no RFIC mutation; older hosts reject the operation). Only then do they request a bounded code through op7, verify actual REG18 state after applying the route and **verify restoration after stopping it**. The capability check avoids falsely treating an old host whose register happened to match the requested value as a successful gain experiment. It retains the same 800ms mic bias settling, 4096 genuine group counts and 86 bounded FSK packets. This is still a long on-radio test and requires explicitly held PTT and a dummy load.

ARM C compilation (with the capability handshake): default code0 **1,881 bytes**, code9 **2,025**, code11 **2,026**, code12 **2,026**; all are below the available module-size threshold, but size alone does not qualify production RAM and firmware flash. The new Rust snippet parsed with rustfmt, the build flag passed `bash -n`, and focused source/host tests passed (no physical GP0 invocation).

**Important:** current physical firmware is API27 and has no API30 GP0 service. Neither the new host gain profile nor a PGA diagnostic module was flashed or installed. This is a staged experiment with a verified analog FM stimulus and actual RX register evidence, **not proof of improved GP0 signal level**.

## Next controlled hardware qualification

1. Build the opt-in host in a new isolated working tree, while preserving the currently fielded API27 firmware and exact SPI/library catalog. Verify complete linked ARM flash/RAM0/main-stack/IRQ gates; explicitly refuse firmware deployment on low headroom or a regression.
2. Validate the first no-write `PGA_CODE=0` GP0 capture before enabling any gain experiment. For code9, then code11, compare **the same AIOC sine level** (start conservatively around -18dBFS), modulation frequency and real PCM/payload/CRC. Do not change the codec or anti-alias prefilter in this experiment.
3. Calculate raw group tone peak and residual RMS versus gain, count dynamic range/clipping, GP0 group rate, and which PCM-band frequencies change; require meaningful tone-to-residual improvement *without* compression. Confirm that `REG18` restores exactly even on errors or PTT release.
4. Determine whether the source noise is **pre-PGA** (gain boosts speech and noise equally) or **post-PGA/quantization** (gain improves SNR), rather than assuming gain is the cure. Only if analog PGA is real and favorable should we adjust its default.

## Remaining workflow complication

AIOC serial DTR/RTS PTT is verified. The independent AIOC HID interface is present at `/dev/hidraw8`, but user access is root-only and `sudo -n` is unavailable; a narrow udev permission rule is needed for an unprivileged HID PTT helper. The AIOC's serial can still be used for controlled analog FM tests, but **do not claim that an open live-serial session can coexist with an API30 GP0 lease** until its physical PTT and UART exclusion behavior is qualified. No permission changes were attempted.

References:
- Historical physical GP0 popcount evidence: `docs/gp0-raw-popcount-physical-20261127.md`
- Sample-rate/quality evidence: `docs/sotto-gp0-pre-vocoder-physical-results-20261126.md`
- FD6818 programmer reference: https://www.scribd.com/document/824197904/Document
- AIOC firmware and PTT: https://github.com/skuep/AIOC/wiki/Getting-Started
