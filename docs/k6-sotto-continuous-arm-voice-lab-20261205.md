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

## December 6 follow-up: exact codec + KUL2 callback stack qualified in emulator

**Two distinct defects identified; no radio firmware, physical RF, or library writes.**

### Clock mismatch was an isolated research-build flag omission

The manually linked v11 KUL2 experiment did not include `--cfg k6_sotto_gp0_clock_7500`, but the independent Rust decimator did. A new instrumented joined harness snapshots each 80-sample ring block immediately at the compiled ARM GP0 ISR publication boundary, plus the final partial block before the module pads it. The v11 image produced 375 PCM samples, versus 352 expected at the 7,500-count corrected input rate; naturally its 12-byte codec payload differed despite 3/3 valid virtual RF frames. This was not evidence of a defective KUL2 directory or Sotto codec.

The isolated **v12** with the missing Rust cfg restored produced **352/352 exact ARM PCM samples**, SHA-256 `9a4efb4ce3ff02890ad6d4a59ca83046e4d6d4762afee45793b219c7d83d1ebd` (identical to the independent compiled Rust reference), plus 12/12 exact voice bytes `7451c0ef671374fd398e6437` after 3/3 independent virtual RF packet decodes. Host arena 14,976 B, main-stack reservation 4,160 B, protected RAM0 free 304 B. This `v12` was **not safe**: see the next result.

### Actual KUL2 lookup overflowed its 1,152-byte callback stack

Unicorn's translated-code cache must be invalidated **after simulated firmware boot** before registering a code hook for C routines previously executed by startup. Once this was done, the ARM call trace confirmed the old `kl_locate -> ku_open -> valid -> k6_crc32` chain descended to SP `0x20000ed8`; the callback page buffer begins at `0x20001048`. The 368-byte underflow encroached on the remaining protected RAM0 gap (only ~8 B above the last linked resident). Successful virtual RF does **not** make this safe. The original ~1,064-byte `kl_locate` C stack frame was the cause.

For **read-only lookup only**, `c/k6/user_store.c` now provides `ku_locate_ro`: constant-memory checks of both KUL2 copies with a 16-byte header, 128-byte read window, 16-byte sector-usage bitmap, CRC-32, wrap-safe generation ordering, and full overlap/extent validation. The `KM_USER_STORE` `kl_locate` calls it directly. Existing `ku_open`, `ku_put`, `ku_remove`, directory publication, format, inbox, and themes retain their old implementations and storage wire format. An invalid or unreadable KUL2 directory fails closed without consulting a legacy physical slot.

The corrected **v13** isolated research image, linked with real compiled Cortex-M0 code, shows:

| Gate | Measured result |
| --- | --- |
| `kl_locate` C stack frame (`-O2`) | 8 B |
| `ku_locate_ro` C stack frame (`-O2`) | 280 B |
| `ku_locate_ro` release-equivalent `-Oz` C frame | 264 B |
| Linked arena / main-stack reservation | 14,976 B / 4,160 B |
| Protected RAM0 free | 304 B |
| Deepest instrumented KUL2 lookup stack vs callback buffer bottom | **624 B of headroom** |
| Real ARM GP0 DMA half-interrupts | 512 / 512 |
| ARM PCM vs compiled Rust oracle | **352 exact**, zero differences |
| Decoded voice vs separately compiled Sotto oracle | **12/12 exact** |
| Virtual RF frames | 3 valid / 0 invalid |
| GP0 errors, RF overruns, emulator faults | 0 / 0 / 0 |
| Module return and cleanup | 2; raw/PCM pointers cleared |

The new stack qualification gate **rejects v12**, requires that `kl_locate`, `ku_locate_ro` and CRC were really executed and profiled, and requires at least 256 B observed callback-stack reserve. The ARM run on v13 passes with 624 B. The stack-below-buffer write trace includes legitimate writes to global statics; only the sampled ARM SP minima are used to qualify the lookup margin. This is a bounded *emulated path* check, not a proof for every possible physical IRQ interleaving or callback.

- v13 linked ELF: `/home/tyler/flux-bench/sotto-aioc-20261205/firmware-sotto-stack-kul2-smallstack-v13-20261206/flux-sotto-stack-kul2-smallstack-v13.elf`
- v13 linked image SHA-256: `a2359ec9e0df707a1dad4fa20904263b04805d05e8990fb53eb0437e9e73e86a`
- v13 full evidence: `/home/tyler/flux-bench/sotto-aioc-20261205/firmware-sotto-stack-kul2-smallstack-v13-20261206/linked-kul2-smallstack-voice-and-arm-stack-pass-20261206.json`
- v12 negative control: `/home/tyler/flux-bench/sotto-aioc-20261205/firmware-sotto-stack-kul2-clock7500-v12-20261206/negative-stack-gate-20261206.log`

An expanded offline regression run completed **73 passed, 1 skipped**, including all existing KUL2 store/inbox suites and the new small-stack directory/stack-fail-closed tests. The tests do not validate uninterrupted 20-second microphone capture; the fixture carries 4,096 input popcount groups (~44 ms of decoded PCM, not speech). Three virtual FSK bursts take much longer because of protocol overhead.

### Remaining release gates (still blocked)

The v13 host was linked through an isolated direct-C-archive + Cargo research procedure, **not** the reviewed normal firmware build pipeline. The physical K6 remains unmodified, including its 27 existing packed objects. Before considering a dummy-load flash, reproduce the v13 changes through the normal pinned-image build scripts, preserve and independently inventory all 27 SPI objects before/after, confirm the module callbacks and font/UI restrictions, measure the remaining main-stack and ISR stack under stress, verify longer/sustained captures (including silence and noisy input), and repeat actual AIOC microphone/RF measurements with fail-safe RX restoration. Do not enable the opt-in 1,300-count AGC gate by default; 1,100 remains default in the separate AGC research branch.

## December 6 follow-up II: normal pinned builder and longer emulated voice

**No hardware touched.** The experimental KUL2 read-only lookup is now selected by the normal C archive builder whenever Sotto typed resources are enabled, *without* enabling the Rust write-capable User Store UI. Commit `bf194b65` adds that build-profile correction; commits `f7d17ba6` and `c87db05d` extend the real ARM harness and add a guarded reproduction script.

### Pinned, reproducible build

An independent, disposable Flux worktree at
`/storage5/dev/flux-sotto-voice-build-20261206` ran the checked-in
`firmware/k6-aura/build-fd6818b.sh` with:

- Pinned Aura commit `c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac`.
- Pinned Sotto submodule `598f1bce87c22ebada2b9d0d1fcfd89107b33a09`.
- API30 typed resources, packed KUL2 C lookup, native FSK async TX, GP0 ISR with fast reciprocal division, optional GP0 PGA host, **explicit 7,500-count** GP0 correction, live serial/remote UI, independent transmitter watchdog, and packet mailbox.
- Catalog-only research RAM0 layout (no native Inbox, Scan, FSK RX, Designer pack or general Settings/Channel UI). **This cannot be substituted for the user's normal full-feature radio image.**

The normal builder produces **76,928 B** of firmware, 14,976 B module arena,
4,160 B main-stack reservation and 304 B free protected RAM0. The C link
contains `kl_locate -> ku_locate_ro` and preserves the usual packed library
format; the tested virtual KUL2 deck is verified and never installed to a
physical device. ELF/objcopy binary equality, pin and memory-floor checks
pass. The wrapper explicitly sets `safe_for_hardware_flash=false` in its
manifest. A second clean replay using
`tools/k6_sotto_voice_repro_build.sh 20261206`
reproduced the **identical SHA-256**:

`861e57462ccaa6c456afb50ae2bd424ab0a175ada3f44d4cfbec900d19299bc6`

The wrapper must run from a deliberately isolated worktree named
`flux-sotto-voice-build-*`, with a pinned Sotto submodule. For an existing
*throwaway research-generated* Aura tree only,
`K6_AURA_RESET_GENERATED=1` explicitly permits a pinned reset. Never run
that reset on the normal user's generated tree or on a non-disposable checkout.

Manifest and reproducibility record:
`/storage5/dev/flux-sotto-voice-build-20261206/firmware/k6-aura/out-voice-kul2-repro-20261206/manifest.json`

### Compiled Cortex-M0 joined GP0/encoder/virtual RF

The normal-builder image initially failed before encoder startup because the
18-million-instruction emulator boot cutoff was too early for its simulated
SPI startup. At 18 million instructions, NOR read reported success with
zero-filled output even though the virtual flash contained the correct K6CB.
At 24 million instructions, the real firmware initialized K6CB, opened the
packed KUL2 resource and proceeded normally. **The harness boot cutoff was
extended to 24 million instructions for packed images; no on-radio SPI
readiness timing was changed.** This is an emulation-harness limitation.

The updated harness replays a bounded, repeatedly patterned deterministic PDM
popcount fixture and captures each 80-sample block at the linked GP0 ISR
publication boundary. Actual linked foreground code performs Sotto encoding,
loads the codebooks from virtual SPI, frames the packets, and transmits over
an independent virtual-FSK receiver. Full PCM and decoded codec bytes are
compared with separately compiled native Rust and Sotto references. The
module itself detects released PTT, flushes and cleans up.

| Normal-build test | 44 ms | 188 ms | 751 ms | 3.004 s |
| --- | ---: | ---: | ---: | ---: |
| Actual compiled ARM GP0 DMA halves | 512 | 2,048 | 8,192 | **32,768** |
| Correct PCM samples | 352 | 1,408 | 5,632 | **22,531** |
| Published/consumed full PCM blocks (before final padding) | 4/4 | 17/17 | 70/70 | **281/281** |
| Maximum observed queue depth | 1 | 2 | 2 | **2** |
| Independent virtual RF bursts | 3 | 3 | 5 | **11** |
| Actual ARM PCM == separate Rust decimator | exact | exact | exact | **exact** |
| Actual RF codec == separate native Sotto encoder | exact | exact | exact | **exact** |
| GP0 DMA error / RF overrun / CPU fault | 0 | 0 | 0 | **0** |
| Module return | 2 | 5 | 18 | **71** |

The 3.004-second result crosses the **8-bit producer and consumer counter
rollover** (281 block publications) without losing any PCM or introducing any
codec discrepancy; ring depth remains two of four blocks. Both GP0 pointers
clear on normal exit, virtual TX goes idle and KUL2 lookup stack retains
**640 bytes observed free** above the 1,152-byte callback-buffer bottom.
The input waveform is *synthetic* and repeated; duration uses the nominal
87,260 popcount groups/s. Real K6 GP0 hardware has measured a different
high-rate input cadence, so this is **not an observed physical 3-second
microphone or 8-kHz actual sampling test**.

A separate standalone linked-ISR test on the *same normal-built image*
validated positive foreground PCM exactness at 512 halves, then intentionally
starved foreground draining. It triggered GP0 overflow error code **3** at
half 466, marked the ring lost and **disabled DMA**. This is evidence of a
fail-closed firmware handler, not proof of hardware watchdog behavior.

Evidence (outside Git):

- `.../out-voice-kul2-repro-20261206/normal-builder-24m-joined-gp0-20261206.log`
- `.../out-voice-kul2-repro-20261206/normal-builder-2048halves-20261206.log`
- `.../out-voice-kul2-repro-20261206/normal-builder-8192halves-20261206.log`
- `.../out-voice-kul2-repro-20261206/normal-builder-32768halves-20261206.log`
- `.../out-voice-kul2-repro-20261206/normal-builder-isr-foreground-20261206.json`
- `.../out-voice-kul2-repro-20261206/normal-builder-isr-starved-20261206.json`

### Explicit blockers still open

1. This profile removes major UI/pack features and **cannot be flashed as a
   daily-use Flux replacement**. Production-equivalent Base+Designer+Scan+Data
   still lacks the room to load the 14,976-byte voice module arena and preserve
   all current runtime services.
2. The integrated ARM run currently covers ~3 s deterministic PDM, not the
   full 20-s voice window or arbitrary PTT/key-release timing. More long-run
   queue stress, noise/silence waveforms and interrupt-jitter cases remain.
3. Unicorn uses synthetic IRQ injection, a virtual SPI flash model and
   independent virtual RF; it does not reproduce actual SPI bus contention,
   DMA IRQ preemption, RFIC MICIN/PGA gain, physical microphone hiss, PA or
   receiver audio. The main stack's exact hardware worst-case watermark is
   also not qualified.
4. Hardware issue #30 DV-SESSION-01 is still **DEPENDENCY_BLOCKED**, and
   hardware issue #39 SOTTO-TAIL-01 still needs a pinned harness. Do not
   bypass the registered reviewed bounded bench workflow, even with a dummy
   load already attached. Before physical work, snapshot and restore every
   packed library object and calibration sector and verify PTT off/RX idle.
5. The experimental `--gp0-agc --gp0-agc-quiet-avg 1300` is a *separate*
   branch. Preserve the 1,100 quiet gate as baseline until the physical
   noise-floor-aware AGC is independently qualified.

The radio firmware, SPI KUL2 library and dummy-load bench state were **not
modified** by these December 6 normal-builder and emulator tests.

## December 6 follow-up III: staged 20-second GP0 session and expiry boundary

**Physical hardware untouched; experiment issues #30 and #39 remain gated.**

The same pinned 76,928-byte **catalog-only** firmware image (SHA-256
`861e57462ccaa6c456afb50ae2bd424ab0a175ada3f44d4cfbec900d19299bc6`)
was run with the *real compiled Cortex-M0* GP0 ISR, real ARM module encoder,
virtual SPI KUL2, independent virtual RF TX/RX, and separately compiled Rust
PCM / native Sotto codec reference.

The extended deterministic popcount fixture holds five successive stages:
true 32/64 silence, quiet tone, seeded wideband count noise, loud synthetic
tones driving 16-bit PCM saturation, and mixed tone+noise. Foreground ARM
quantum size jitters between 256 and 4096 instructions. A 3-second version
passes: **32,768/32,768 ISR halves**, **22,531 exact PCM samples**, 11
complete virtual FSK bursts, exact decoded Sotto payload, 2/4 maximum PCM
queue depth, no GP0 errors, positive module return (71), dekey and cleanup.

**Important input-rate qualification:** The physical K6's earlier RF-derived
PCM timing suggests **approximately 93,050 popcount groups/s** even though the
firmware fractional divider uses `fs=87260`. With the existing opt-in
`k6_sotto_gp0_clock_7500`, the independent compiled decimator produces
**159,953 PCM samples for 20 modeled seconds** at 93,050 groups/s, or
**7,997.65 Hz**. The PDM group clock has **not** been directly remeasured;
this is a model using historical physical captures, not newly validated audio
sampling rate. Reference 20-second PCM SHA-256:
`ec6c356f5fed24487b4813ce4ba46f0d1b9d0f60e71b41b4aaa2096578b49f29`.

### Hard failure detected at the 20-second boundary

The original real ARM module had `while(a->ms()-t0<20000u)`, where `t0`
is recorded after the required 800-ms MICIN settling delay. With PTT held,
there was no chance to close the capture, flush the encoder, send the FDV1
END frame and await RF completion once 20,000 ms elapsed. On the 20-second
staged/foreground-jitter experiment it exited **-12**, stopped DMA, dekeyed
and aborted an in-flight virtual RF burst after **232,613/232,625** scheduled
IRQ halves. Its queue did not overflow (max 2/4), there was no DMA fault,
and 62 RF bursts were complete; the truncated session must **not** be
reported as a success. Evidence:

`/storage5/dev/flux-sotto-voice-build-20261206/firmware/k6-aura/out-voice-kul2-repro-20261206/staged-jitter-inferred93050-20s-20261206.log`

The source-only fix in `c/k6/mod/sotto_gp0_irq_tx.c` separates **20 seconds
maximum live capture** from **23.5 seconds maximum total time after capture
start** to allow pending Sotto frames and the real FDV1 END to drain. The
existing `tx_on(25000u)` RF lease stays intact, and the original 800-ms
MICIN settling delay occurs before the capture-start timestamp, maintaining
an explicit lease margin. Failures including the drain timeout continue to
call `stop()` and `tx_off()`; no automatic retries or extended PTT lease.
A 3-second linked ARM end-to-end test of the compiled modified module passed,
with identical exact PCM/codec, 11 RF bursts, no DMA errors, normal dekey and
clean exit. Source regression tests guard the distinct limits and watchdog.

The long-session virtual FSK receiver's default **4,096-byte scratch** only
retains 61 frames; the ~65-frame complete 20-second session requires more.
The *offline emulator only* now offers optional 16,384-byte scratch (247
66-byte frames), with 4,096 bytes still the untouched default. No radio MCU
RAM, boot image, RF packet ABI or physical resource limits were enlarged.
The affected independent FSK/Sotto tests report **79 passed**.

The new `--auto-cap` ARM test keeps **virtual PTT held** and requires the
module to stop capture itself at 20.0 seconds, flush/finish and dekey. It
also compares the final partial PCM block at the actual capture cutoff with
independent Rust output rather than inventing samples after the radio has
already stopped capturing. The final qualification record is attached below
only if that end-to-end run succeeds.

### Compiled Cortex-M0 full 20-second held-PTT result — PASS

After splitting capture from the bounded transmit/codec drain in
`c/k6/mod/sotto_gp0_irq_tx.c`, the *compiled* Cortex-M0 ARM module and pinned
host image complete a **20-second staged voice test with virtual PTT still
held**. This is a new compiled module (9,800 bytes, SHA-256
`0085b2a9362484c8a20d555fb278ea67ace071d5590119f2ced02efd5b25f63c`);
the pinned 76,928-byte **host firmware is unchanged**. The module stops GP0
capture automatically at 20 seconds, drains the existing codec/FSK queues,
transmits the FDV1 END, and dekeys without exceeding `tx_on(25000u)`.

| Offline ARM+FSK validation (inferred 93,050 popcount groups/s) | Result |
| --- | --- |
| Virtual PTT during auto-stop | **Held the entire session**; no operator-release event |
| Scheduled GP0 DMA half-buffer interrupts | 232,625 |
| Actual compiled ARM ISR executions before automatic stop | **232,614** |
| Modeled captured-input duration | **19.999054 seconds** |
| Exact ARM PCM samples | **159,945**, SHA-256 `29023e1d2c481f4bdb5813892f591fd7b945a4f09e10b7763673a5a76a3ed55f` |
| ARM PCM vs independently compiled Rust GP0 decimator | **100% exact**, zero differing samples |
| Independent native Sotto vs RF-decoded codec | **3,000/3,000 bytes exact** |
| RF session | **65/65 valid, zero invalid, BEGIN/VOICE/END complete** |
| Virtual RF TX errors | **zero overflows, zero aborted or rejected frames** |
| RF receive errors | **zero gaps/overruns/underflows** |
| Linked GP0 DMA errors | **0** |
| Maximum PCM queue depth | **2 of 4 blocks** |
| Observable KUL2 callback-stack headroom | **640 bytes** |
| Module return | **+500** (encoded Sotto frames), about 21.379 seconds from module entry |
| Output and capture teardown | **TX off; raw/PCM IRQ pointers cleared; no emulator faults** |

The run stopped 11 half-buffer events before the nominal target because the
real *module* checked `ms()` and cut off at 20 seconds; the oracle uses the
**actual** 232,614 captured ISR halves, not invented zeros for the final
~0.95 ms. The separately compiled Rust decimator agrees on all 159,945
resulting samples and the transmitted 3,000 codec bytes agree exactly with
an independently compiled Sotto encoder. The return is **positive**, unlike
the earlier `-12` failure, and all 65 FDV1 packets are decoded.

Machine-readable evidence, including the complete virtual RF decoding stats,
RUST/ARM PCM hashes, C encoder output, linked stack trace and module metadata:

`/storage5/dev/flux-sotto-voice-build-20261206/firmware/k6-aura/out-voice-kul2-repro-20261206/staged-jitter-auto-cap-drainfixed-v2-20s-20261206.json`

**Remaining critical limitation:** This does *not* qualify RF output on the
physical K6, actual mic/PDM gain and noise, physical DMA bus contention, or
real-life post-return behavior when the user's PTT button is still held.
In particular, an emulator stopping its module while PTT is held does not
prove the *Aura host* will not respond to that held PTT after the module exits.
That interaction requires a reviewed, guarded bench workflow. Existing
firmware/27-object packed KUL2 storage/calibration and the on-radio profile
were not modified; **this test is not flash authorization**.
