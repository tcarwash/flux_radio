# Upstream Sotto and BlowFang review for Flux/K6 live voice

Date: December 5, 2026 PT. This is a **read-only upstream audit**; no MCU flash,
module install, PTT, pinned submodule update, or integration is claimed. Fresh
isolated upstream clones live outside the checkout at
`/home/tyler/flux-bench/upstream-sotto-blowfang-audit-20261205`.
Uncommitted local GP0 mailbox work remains untouched.

| Source | Audited commit | Flux reference |
| --- | --- | --- |
| https://github.com/baitisj/sotto | `d98494bb40419733713310a3b10dede9635fd420` (2026-11-30) | pinned `598f1bce87c22ebada2b9d0d1fcfd89107b33a09` (2026-11-20) |
| https://github.com/baitisj/blowfang | `c98d7eeba70e9237a0821050c55eff6b3c783a7d` (2026-12-05) | BlowFang ancestry; Flux additionally builds a patched Aura FD6818B tree |

## Relevant findings, ranked

1. **Worth borrowing: K6 live voice AGC design.** `blowfang/c/k6/mod/micsotto.c`
   has a simple 80-sample block peak controller: lower gain immediately when
   the peak would exceed `AGC_TOP=16000`, recover incrementally otherwise,
   constrain to `AGC_MIN=64`..`AGC_MAX=8192` (Q8), then saturate to 16-bit.
   Its microphone source is *not* our GP0 route, so test on authentic GP0
   PCM and real speech, with a limiter and encode/queue monitoring. A block
   gain control cannot fix pre-ADC input noise. Do not ship its thresholds
   unmodified without a loudness/pumping/clipping speech comparison.

2. **Useful alternative—not an automatic improvement: PA11 audio sampling.**
   BlowFang's `micsotto.c`, `micgain.c`, `pa11adc.h` and
   `docs/k6-mic-probe.md` verify microphone audio via the AF output attached
   to the PA11 beep pin, sampling by one-pin sigma-delta converter under
   TIM17 at 8 kHz. A physical K6 run with W_IRQ=48 took 28% IRQ CPU and
   lost zero blocks versus W_IRQ=96 consuming 54% CPU and losing ~20%.
   Audio was originally weak (a high `REG_7D` sensitivity helped); the path
   requires special PA-off state and cable-out/quiet bench handling. This is
   a bona fide **second sampling topology**, but needs independent FD6818B
   verification and SNR measurements against our GP0+REG18 PGA12 path.
   The mic-to-PA11 path is NOT a transparent drop-in replacement for GP0 DMA.

3. **Already have or have gone further: analog gain.** BlowFang's micgain
   tests `REG_7D[4:0]` from 0 to 31 and finds roughly +15..17 dB along
   PA11 at a given bench level; its `REG_19` mic-AGC bit did not materially
   change the keyed path. Flux's GP0 TX already requests `REG_7D` gain 31.
   The physically verified `REG_18[15:11]` PGA sweep and code12 result are
   **separate** Flux research, not a feature this upstream K6 mic code
   appears to have. Our AIOC input-level SNR improvement must not be
   conflated with BlowFang's different PA11 ADC measurements.

4. **Defer on this MCU: latest joint Sotto slim coder.** Sotto commit
   `e892f18` (2026-11-28) adds peak-weighted shape selection using the B
   frame before and after an A frame and 40ms more look-ahead. Upstream
   documents about +0.036 PESQ on its 35-voice evaluation, with a reported
   ~3MHz more CPU, +188B state, +160B stack and +700B code. BlowFang commit
   `13d72b1` actually tested it on K6: ~94% real-time throughput with 5-6%
   audio blocks lost; its K6 Sotto modules deliberately use `SLIM_JOINT=0`.
   An upgrade is therefore NOT safe until we free encoder CPU/stack and
   verify the GP0 IRQ + FSK + encode simultaneous workload.

5. **Potential isolated optimization: Sotto SPI lookup hooks.** Commits
   `981484c` (`SLIM_IVF_VEC`, `SLIM_IVF_END`) and `a3cf2a5`
   (`SLIM_DCT_MAG`) permit a cell-ordered bulk SPI read and lower-cost
   DCT lookup. They may reduce table access cost without enabling the
   resource-heavy joint coder. Our existing `sotto_tx_codec_io.h` has
   `SLIM_IVF_CELL`/`SLIM_CB_FETCH` with per-vector reads; benchmark a bounded
   host-only path with exact codebook CRC and identical encoded bytes. The
   latest Sotto source is **not** compatible with Flux's current adapter:
   a read-only call to `tools.k6_sotto_module.adapt` on the new source
   fails closed with `ValueError: Unexpected upstream cb_sub: 5`.
   Updating the submodule directly would break our encoder build.

6. **Useful infrastructure, not a mic fidelity fix.** BlowFang commit
   `2c79883` introduced module execution from the cable (`mod.run`), and
   `1647fdb`/`ecd0f26` improved SoapyFang unattended keys/screens.
   A read-only serial meter after the GP0 lease ends could make our AIOC
   amplitude/frequency sweeps dramatically quicker; do not assume a live
   serial runner can coexist with GP0 mic capture, because our physical
   API30 mic_stream/PTT path currently excludes that state.

7. **Arena insight but different firmware trade-off.** BlowFang commit
   `fcb6370` documents a physical 16,688B K6 level-16 arena after reducing
   pager/core stack usage (a measured ~516B free stack on one live operation).
   The installed GP0 test image has a 12,800B arena; our isolated live
   PGA12 Sotto module needs 14,976B and has 192B predicted scratch headroom
   after its micro-RAM optimization. BlowFang's optimized arena is worth
   studying **for a controlled Flux profile**, not mechanically applying
   to a full-featured image without ISR, stack, flash and library gates.

8. **Do not confuse receive loudness with microphone gain.** BlowFang's
   `3e809e2` adds +8dB speaker playback loudness on a **UV-21** decoder,
   with -1dB peak limiting. This is not the K6 mic input or Sotto TX capture.

## Priority for the next Sotto work

- Keep pin `598f1bc` and current GP0/PGA12 research stable; stage and
  qualify the fast MIC_RESULT mailbox without disturbing the user's
  uncommitted mailbox artifacts.
- Add an optional, non-radiating host **speech replay** with block AGC on
  the CRC-gated GP0 recordings; then test pumpiness and near-clipping at
  500, 1000 and 2800Hz before trying live hardware.
- Profile Sotto encoder plus 8kHz GP0 IRQ and native FSK on the B-chip;
  baseline with the older `SLIM_JOINT=0` design. Only after the budget gate
  evaluate new SPI hooks or peak-weighted coder.
- Keep PA11 on a parallel evidence path as a fallback, not the default.
  No hardware opening is required, but audio line/ADC and cable behavior
  must be tested independently.

All observations above derive from the audited cloned repositories and
this research branch's already documented physical PGA12 bench data.
