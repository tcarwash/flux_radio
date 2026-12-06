# K6 Sotto continuous voice ARM laboratory integration (Dec 5–6, 2026)

**Research only; not a firmware release or authorization to flash.** The bench radio and its 27 packed library objects were not touched in this test sequence. The tested audio originates from deterministic synthetic PDM, not from a physical microphone or over-the-air RF.

## Established baseline: linked ARM module and actual virtual RF

Worktree `research/sotto-voice-stack-20261205`, previously linked `firmware-sotto-stack-catalog-v10-20261205` image:

- 14,976-byte module arena; 4,160-byte main-stack reservation (64-byte nominal margin); 296-byte protected RAM0 free. This is linked **reservation**, not proof of worst-case runtime stack depth.
- Real Cortex-M0 firmware boot, API30 cable loader, Sotto 9,764-byte code, real GP0 DMA ISR, foreground encoder and asynchronous native FSK transmission. The emulator explicitly mirrors the firmware-controlled SRAM vector table into address zero. It does not model exact physical DMA, bus arbitration or IRQ latency.
- 512 DMA half-buffers injected at the nominal fractional PDM cadence. The actual ARM firmware recorded 512 interrupts, produced four complete 80-sample PCM blocks, and Sotto consumed all four without overflow (max queue depth one, GP0 error zero). Partial terminal PCM was padded to 80 samples for the independent reference.
- Three virtual RF frames transmitted, independently FSK-received, parsed as a complete FDV1 start/voice/end sequence with **three valid, zero invalid**, no RF overrun, a clean module return value of 2, no emulator CPU fault and both capture pointers cleared.
- The **12 received voice bytes were byte-exact against a separately compiled native Sotto encoder** driven by compiled Rust decimator PCM. This is an end-to-end, short synthetic test, **not** a 20-second continuous speech test.

Immutable successful evidence (outside Git):
`/home/tyler/flux-bench/sotto-aioc-20261205/sotto-voice-gp0-full-arm-virtual-fsk-exact-20261205.json`

Baseline runnable validation (requires the local emulator virtualenv):

```sh
PY=/home/tyler/flux-bench/sotto-aioc-20261205/unicorn-test-env/bin/python
D=/home/tyler/flux-bench/sotto-aioc-20261205/firmware-sotto-stack-catalog-v10-20261205
"$PY" tools/k6_sotto_voice_module_smoke_arm_gate.py \
  --elf "$D/flux-sotto-stack-catalog-v10.elf" \
  --image "$D/flux-sotto-stack-catalog-v10.bin" \
  --library-layout legacy --halves 512 --quanta 30000
```

## Packed KUL2 investigation

**Important discrepancy:** The baseline v10 linked `kl_locate` calculates fixed 16 KiB physical slot addresses; it is **not compatible** with the radio's existing packed KUL2 library. `kl_locate` in the isolated v11 test ELF was built with `KM_USER_STORE` and linked to real `ku_open` / `ku_lookup` C functions. It was not flashed. The C-only `kl_locate` frame is ~1,064 bytes; a linked stack reservation alone does not validate its peak use.

The **isolated experimental v11 build**, with corrected TX-only Rust cfg gates, links with 14,976-byte arena, **4,160-byte stack reservation** and **304 bytes free RAM0**, passing static layout floors. This generated image is a **special reduced-function bench build**, not a production-equivalent feature configuration. The image is only ~83.7 kB and has not passed normal release gates. Its source and package are outside Git:
`/home/tyler/flux-bench/sotto-aioc-20261205/firmware-sotto-stack-kul2-v11-20261205/`.

Emulator startup required a longer boot window for the packed library. The original six-million-instruction boot began module work while KUL2 catalog scanning and SPI were still in progress, producing an apparent successful read of zero-filled codebook data. Increasing the offline boot window to 18 million instructions resolved that test-harness problem; **this is not a firmware timing fix**.

With the longer boot, isolated v11 executed the complete ARM GP0/encoder/virtual RF chain: 512 actual GP0 IRQs, four produced/consumed blocks, max depth one, no GP0 error, three complete RF frames with zero receiver errors, clean module exit and no emulator fault. **But the independent codec oracle FAILS**:

- Decoded from actual virtual RF: `72518a60671772f938d8647a`
- Separately compiled native reference: `7451c0ef671374fd398e6437`

This is a genuine reproducible **bit-exact regression or harness-state mismatch**, not a qualified KUL2 voice pass. Evidence:
`/home/tyler/flux-bench/sotto-aioc-20261205/firmware-sotto-stack-kul2-v11-20261205/linked-kul2-voice-codec-mismatch-20261206.json`.

## Required before attempting a radio flash

1. Determine whether v11's divergence comes from its linked ARM GP0 decimator PCM, emulator timing/state after expanded boot, or encoder behavior. Compare complete PCM independently (not just frame counts). **Retain exact-oracle failure as a hard stop.**
2. Reproduce the KUL2 image through the reviewed reproducible build path, with verified full radio API and library preservation. The direct-cargo/C-archive v11 build is a bench experiment, not a release artifact.
3. Measure module and main-stack high-water during actual service, preserving the dedicated LCD/module callback stack, mailbox and protected SRAM0; the linked 64-byte nominal margin is not enough by itself.
4. Run speech-length real GP0 plus Sotto encoding/virtual receive with dropped-IRQ, silence and noise cases; then an attended dummy-load/AIOC hardware procedure with pre/post image and library snapshots.
5. Preserve GP0 AGC quiet threshold 1,100 by default. The 1,300 setting remains explicitly opt-in research from the separate `research/sotto-agc-noise-20261205` branch. Do not conflate the threshold experiment with this memory-path qualification.

For this iteration, no physical flash, PTT, radio firmware change, or library mutation occurred.
