# Flux TX-16A — physically verified independent CTCSS FM generator

**Physical date:** November 22, 2026 Pacific / November 23 UTC.
**Hardware:** K6 B-chip, FD6818B / BK4829 ID `0x4829`,
expected running Flux firmware `95d6b260d4122287`,
433.500-MHz transmitted RF into confirmed dummy load,
air-coupled RTL-SDR at 1,024,000 complex samples/s.

**Status: CONFIRMED by two independent physical recordings.**
The TX-16A guarded code, waveform and read-only SDR
frequency discriminator were committed as
`4e08cfd` BEFORE the first TX-16A transmission.
The original live firmware image was unchanged;
only the temporary signed module was installed
in slot 30, then replaced with the exact
trusted original executable after each capture.

See [the precommitted protocol](k6-tx16a-dynamic-ctcss-protocol-20261122.md).

## Core finding

**REG_51 enables the B-chip's second internal
CTCSS generator and REG_07 primary frequency
word can be changed on the fly WITHOUT
rekeying the transmitter.** We observed
all five programmed enabled tones on the
RF carrier, including three consecutive
`REG_07`-only retunes while `REG_51`
remained enabled. Neither native tone oscillator
`REG_70/71` nor the PLL frequency
`REG_38/39` was used to effect this result.

### Two physical 8-window trials

Each captured approximately 1.50 s of
continuous transmitted RF, within the
1,800-ms host/module firmware lease;
the module reported `tx16a 8 steps 185ms;
CTCSS test complete`, with return 8
and no error, twice. Three windows with
CTCSS disabled served as real
same-transmission no-audio controls.

| Step | Intended subaudio | Run 01 measured | Run 02 measured | Typical FM deviation |
|---|---|---|---|---:|
| 0 | off | no significant CTCSS | no significant CTCSS | 1–3 Hz residual |
| 1 | 100.0 Hz | **100.0 Hz** | **100.0 Hz** | 561 Hz |
| 2 | 67.0 Hz, `REG_07` only | **67.0 Hz** | **67.0 Hz** | 564 Hz |
| 3 | 151.4 Hz, `REG_07` only | **151.8 Hz** | **151.8 Hz** | 557 Hz |
| 4 | 100.0 Hz, `REG_07` only | **100.0 Hz** | **100.0 Hz** | 561 Hz |
| 5 | off | no significant CTCSS | no significant CTCSS | 1–3 Hz residual |
| 6 | 203.5 Hz, `REG_51` re-enable | **203.5 Hz** | **203.5 Hz** | 559 Hz |
| 7 | off / de-key guard | no significant CTCSS | no significant CTCSS | 1–3 Hz residual |

All five enabled windows on BOTH RF captures
meet the fixed ±8-Hz frequency accuracy
test. All three direct `REG_07` retunes
on BOTH captures meet their fixed criteria.
The median enabled-to-disabled
CTCSS tone amplitude ratio is
**475.8×** for run 01 and **199.1×**
for run 02, far exceeding the
precommitted **4×** threshold.

Importantly, the exact low-level
CTCSS frequency generator is visibly
different from the `REG_70/71`
TX-15 source: `REG_07` expects
`trunc(tenths_hz * 206489/100000)`
and has bank selector bits, while
`REG_71` is a different, substantially
higher-frequency tone oscillator.
This first CTCSS test operates around
67–203.5 Hz, not native 600-baud FSK
and not an audio DAC.

### Physical integrity / recovery

- K6 radio preflight: module API level 26,
  firmware `95d6b260d4122287`,
  both VFOs 144.390 MHz, idle RX,
  trusted original slot-30 source code
  SHA256 `6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.
- SDR channel preflight above local median
  **2.82 dB** for run 01; no occupied
  channel or ADC clipping warning.
- Active RF module size **772 bytes**,
  SHA256 `733286f29f9c770dd9c45a7a91c4df35b89933d18a0e2ed7a8048c22f64cabfc`.
  Source and acceptance criteria frozen in
  commit `4e08cfd` before first RF.
- Both K6 module runs completed and
  returned result 8, with their own
  independent raw SDR recordings and
  original signed slot backups.
- Both module slot-30 images were restored
  to the trusted original executable and
  verified by CRC/readback. Both VFOs
  returned to 144.390 MHz and TX off.
  No main firmware flash, PLL trim
  calibration or other SPI sectors touched.

Raw RF captures:

| File | SHA256 |
|---|---|
| `tx16a-subaudio-run01.npy` | `7b0817e3f262eea42987d61cd6f54c96fe753800d8cb7a733b67adb47905dca8` |
| `tx16a-subaudio-run02.npy` | `560b5429c972f1e96e5e59ba2e69d6042ab58a9b4f7da2273f17f8a65170a07c` |

All files live outside the Git worktree under:

`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`

For each run there is an accompanying `.json`
hardware transaction with actual firmware
and restoration receipts,
`slot30-before-tx16a-subaudio-runNN.k6m`
signed full original slot backup,
and `tx16a-subaudio-runNN-analysis-v1.json`
containing the eight frequency windows,
reference levels, and raw IQ SHA256.

## What this proves and what it doesn't

**Proved by direct real RF:** this K6
physically supports two independent
programmable sources capable of frequency
modulating its carrier: the previously
verified `REG_70/71` higher-frequency
internal tone oscillator, and the B-chip
`REG_51/07` subaudio oscillator
documented here.

**Not yet proved:** that both can
operate **simultaneously** or that
their excursions add linearly; controlled
subaudio phase continuity during word
changes; directly selectable signed
carrier frequency offset; independently
programmable complex RF I/Q; or
spectrally qualified general-purpose
phase modulation. Tests are
receiver-conditioned, and reported
deviations are not a calibrated
transmitter-power measurement.

The next decisive combination test is
**TX-16C**, an independently frozen
single-carrier module alternating
`REG_70/71` alone, `REG_51/07`
alone, both together, and neither,
while the RF PA stays keyed. A real
FM-discriminator two-frequency
spectrum can test modulation-source
superposition without confusing
different successive transmissions.
TX-16B/16D/16E/16F subaudio gain,
phase, digital DCS and tail generator
hypotheses remain separately tracked.

### Reanalysis (no hardware access)

```sh
cd /storage5/dev/flux-tx16-subaudio-modulation
python3 tools/k6_tx16a_subaudio_rf_analyze.py \
  --iq ~/flux-bench/tx-injection-20261122/tone-oscillator/tx16a-subaudio-run01.npy \
  --out /tmp/tx16a-run01-recheck-unique.json

PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
  tests/test_k6_tx16a_subaudio_probe.py \
  tests/test_k6_tx16a_subaudio_rf_analyze.py
```
