# GP0 Sotto PCM leveler: host replay and guarded live module

Date: December 5, 2026 PT. Branch `research/gp0-pga-compact-arena-20261205`.
This is **offline research**. No K6 firmware install, no on-air Sotto decode,
no radio PTT and no mic waveform reconstruction from missing RF packets.
The independent radio's current experimental GP0 MCU arena is only 12,800B;
this full Sotto candidate needs 14,976B and **has not been installed**.

## Reusable implementation

- `c/k6/mod/sotto_gp0_agc.h` is a single stateful 80-sample (~10ms) integer
  PCM leveler that runs only in the **foreground**, when `sl_engine_tick`
  owns an encoder input block; the interrupt and Sotto wire format remain
  untouched. Uses one 16-bit gain state and two 80-item loops, no float,
  no heap, no FFT, no sample lookahead.
- Controls in host code: `GP0_AGC_TOP=18000`, `GP0_AGC_MIN=128`,
  `GP0_AGC_MAX=1024` in Q8 (0.5x .. 4.0x); quiet average-absolute
  threshold=1100 counts; instant down-gain on peaks and 1/8 exponential
  rise on each 10ms voiced block. Quiet sections lower gain back toward
  unity; a quiet segment following speech can still carry **temporarily
  boosted noise** until gain settles, whereas silence/low-level noise
  from the idle unity state is not amplified. A peak bound
  remains active even for isolated quiet-block impulses.
- `SOTTO_GP0_AGC` and `--gp0-agc` are **default off** in
  `c/k6/mod/sotto_gp0_irq_tx.c` and `tools/k6_sotto_module.py`.
  The old module bytes stay identical. AGC is opt-in only on the plain GP0
  IRQ Sotto module, not the Wiener variant or unrelated modes.
  PGA12 opt-in still demands API30 capability and exact REG18 restore.

## Physical RF samples replayed off-radio

`tools/k6_sotto_gp0_agc_replay.py` takes independent SDR/IQ captures,
validates CRC via the existing packet receiver, extracts the **longest
consecutive original source sample run**, passes it through the **actual
pinned Rust GP0 decimator**, then feeds its PCM to the compiled C AGC.
WAVs and JSON live outside Git under
`/home/tyler/flux-bench/sotto-aioc-20261205/sotto-agc-offline-20261205/`.

| Physical AIOC source (PGA12) | Valid source groups | PCM duration | Before RMS | After RMS | Clipped |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 kHz, -12dBFS | 4,096 | 40ms | -22.85dBFS | **-18.67dBFS** | 0 |
| 1 kHz, -6dBFS | 2,640 contiguous of 4,048 CRC-valid | 20ms | -18.53dBFS | **-16.79dBFS** | 0 |
| 2.8 kHz, -12dBFS | 2,656 contiguous of 4,048 CRC-valid | 20ms | -23.85dBFS | **-20.02dBFS** | 0 |

The sample measurements are **short raw microphone diagnostic captures**.
The higher post-AGC level is *digital multiplication*, not a new analog SNR
improvement or proof of improved voice intelligibility. This is after
PGA12, so an analog noise component is also multiplied during voiced
blocks. Missing packet groups are not filled, spliced or modeled.

## Longer clean reference speech (not radio microphone evidence)

Upstream Sotto original16 speech clips (male ~15s, female ~13.9s)
were converted to 8 kHz and intentionally scaled to 0.25x; no GP0 noise
was added. These are **speech waveform behavior probes**, not a recording
of Sotto over RF. The compiled C gain behavior was:

| Reference input | Before RMS | After RMS | Clipped | Observation |
| --- | ---: | ---: | ---: | --- |
| Male, weak | -34.27dBFS | -31.51dBFS | 0 | Some stronger voiced blocks boosted |
| Female, weak | -39.18dBFS | -38.71dBFS | 0 | Very quiet speech often fails conservative noise gate |

This underscores why GP0 analog gain remains priority: more aggressive
software-level gain would also amplify the physical mic's hiss. Real
full-length K6 microphone speech, noise-only capture and an A/B decoded
Sotto intelligibility test are still required.

## ARM memory gate

The firmware Rust PCM producer, live Sotto encoder and native FSK queue are
unchanged except for a small foreground block operation.
`k6_sotto_module.py` compiled ARM Cortex-M0 modules with:

| Build | Module code bytes | Module scratch margin at 14976B arena |
| --- | ---: | ---: |
| Baseline GP0 Sotto | 9784 | +48B |
| PGA12 + RAM-micro + AGC + fast history copies | 9980 | +48B |
| Same plus fast-divider option | **9968** | **+60B** |

The combined PGA12/AGC build **without** the history-copy optimization
fails the explicit 48B scratch threshold. Existing fast-divider and
history-copy alternatives have independent prior research, but their
combination with AGC has **not** yet been verified against real-time
physical K6 ISR / FSK / live codec scheduling. A 48-60B module scratch
margin is tight; it is not a certification of system-stack or IRQ safety.
The existing 12,800B radio arena is insufficient; no image swap was made.

## Follow-up gates

1. Obtain full-length microphone speech at PGA12 using the real AIOC, and
   compare with gain disabled, while keeping waveform/packet identity.
2. Obtain a quiet microphone noise-only measurement and calibrate the
   silence threshold before raising the gain cap.
3. Physically qualify a larger-arena build with saved recovery and stack
   depth checks; only then launch the default-off gain candidate under
   guarded PTT into the dummy load, monitor 80-sample queue depths,
   `sl_engine_tick` latency and real native FSK completion.
4. Listen to decoded voice from a separate receiver (ideally second K6
   and its AIOC), not just single-tone or encoder output level.

The original submodule pin, calibration, packed KUL2 objects and independent
backups are unchanged by this offline research.

## Combined live K6 module: virtual RF integration gate

`tests/test_k6_sotto_gp0_agc_virtual.py` now tests the **compiled ARM** module
with `--gp0-irq-tx --gp0-pga-code 12 --gp0-agc --ram-micro
--fast-history-copy --fast-div`. The source is an 8,320-sample, 320+870Hz
speech-like waveform (NOT recorded human speech). Its native-reference
Sotto codec consumes the *same compiled C AGC preprocessing* as the ARM
module, while the virtual GP0 producer receives the unmodified PCM.

The opt-in virtual API30 microphone capability reports `0x4750` exactly
while keyed and models the temporary REG18 PGA12 transition, with exact
restoration on `mic_stream(1)`; without the capability, the normal virtual
host rejects the module. This is a mock of the previously physical-tested
API and register restore, **not** an analog PGA simulation.

With the existing K6 virtual-air cost assumptions (CPI=2.5, GP0 producer
4,000 cycles/sample, 6.192us SPI setup + 0.940us/byte, 60us FD bus):

- Full 8,320/8,320 PCM samples consumed, Sotto session complete.
- Independent Python RF-session parser and compiled C wire decoder agree;
  native Sotto codec bitstream is byte-exact against the AGC-preprocessed
  reference. No PCM FIFO overflow; queue depth at most two blocks.
- The module dekeys, the modeled RF lease does not expire, and REG18 is
  restored to the exact original value.
- A host WITHOUT PGA capability fails closed before valid voice emission,
  leaves RF inactive and never claims a completed session.
- Both virtual tests passed. This remains a modeled-time simulation and
  does **not** qualify real K6 ISR timing, RF power or audible quality.
