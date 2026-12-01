# TX-29 / TX-35: guarded REG19 B-chip bias-step prototype

**Date:** 2026-12-01. **Status:** offline firmware prototype, compiled Cortex-M0
image and virtual-radio verification. **NOT a measured RF/AM response; not
hardware qualified; never flashed.** Parent TX-35 [issue #38](https://github.com/tcarwash/flux_radio/issues/38)
still requests an exclusive reviewed RF test procedure. Legacy TX-29 [#22](https://github.com/tcarwash/flux_radio/issues/22)
is archived/migrated; that does not mean the hardware passed.

## Safety finding

An earlier test-only API3 module, `c/k6/mod/tx29_openloop_env_probe.c`,
performed eleven REG19 bias steps from 0 to 15, including requested values
**much higher** than FD6818B's firmware initialized **REG19=0x1041** (low
nibble=1). It had no firmware-side REG19 ceiling: ordinary
`mod_fd_write` blocked REG36, REG30 and REG37, **but not REG19**.
Running this historical RF-enabled module on the actual K6 would be
incorrect. It remains inert at normal compile defaults.

The proposed fix is deliberately two layers:

1. **Every ordinary Flux build:** direct generic module writes to REG19
   are denied, alongside the already protected REG36/REG30/REG37. Built-in
   radio driver controls remain unchanged. Ordinary modules that
   legitimately used unsafe PA bias register access must be explicitly
   reviewed/migrated; no shipped module call site currently uses direct
   REG19 writes according to the source audit.
2. **Explicit bench firmware only:** `K6_PA_BIAS_BENCH=1` gates a special
   host-owned REG19 interception. The build requires FD6818B,
   Blowfang-host, SPI library, live serial and independent
   `K6_LEAN_TXDOG=1` (with the Cargo `txdog`/ `txdog-quiet` feature).
   The single permitted experiment is:
   `0x1041 → 0x1040 → 0x1041`, preserving REG19 upper twelve bits.
   This only works during a verified live-cable **slot 30** module
   invocation, while TX is active on **446.000 MHz**, with the original
   bias **read from the physical register after entering low-power TX**.
   Host refuses unrecognized register initialization, wrong REG36 UHF
   driver bits, REG30 not in TX, another frequency, or a request at
   **1500 ms or more** since module start. No REG36 low-bit writes are
   offered. Code cannot increase above the captured low-power baseline.

The host marks the register dirty before the first successful SPI write
so a post-write readback mismatch still forces TX shutdown/restore.
On normal module TX-off, module exit or watchdog-triggered host TX-off,
the host calls **PA off first**, restores REG19's saved complete 16-bit
word, verifies readback and enters RX. A failed restore is logged; it
must be treated as a **HOLD** in any eventual physical bench trial.

**Remaining limitations:** This is not a full module trust/sandbox
boundary. A malicious native Cortex-M0 module can attempt direct MCU
memory-mapped 3-wire control instead of the API; the legacy authenticated
library tag is CRC-style, not an RF safety trust primitive. Bench-only
permission therefore must never be enabled for general plugins or
arbitrary code. The proposed lab image is not production-ready, and
its guard does not replace independent TX watchdog, calibrated
attenuation, read-back, thermal and RF spectrum checks.

## Offline verification

Opt-in lab build (Base + Data, not full four-pack):

~~~sh
K6_AURA_RESET_GENERATED=1 K6_PA_BIAS_BENCH=1 \
K6_NATIVE_INBOX=0 K6_LIVE_SERIAL=1 K6_LEAN_TXDOG=1 \
python3 tools/k6_pack_build.py base data \
  --output /tmp/flux-pa-bias-guard-lab-20261201
~~~

To build the normal, REG19-denying image:

~~~sh
K6_AURA_RESET_GENERATED=1 K6_PA_BIAS_BENCH=0 \
K6_NATIVE_INBOX=0 K6_LIVE_SERIAL=1 K6_LEAN_TXDOG=1 \
python3 tools/k6_pack_build.py base data \
  --output /tmp/flux-pa-bias-guard-default-20261201
~~~

Verified 2026-12-01 on the pinned generated Cortex-M0 Aura source:

| Build configuration | Actual linked firmware bytes | Flash left of 122,880 B |
| --- | ---: | ---: |
| Base + Data, ordinary REG19 protection | **103,692** | **19,188** |
| Base + Data, opt-in down-only PA-bias bench | **104,164** | **18,716** |
| Base + Designer + Scan + Data, ordinary protection | **122,204** | **676** |

The normal four-pack clears the local **512-B minimum flash headroom**
by **164 B**, but remains a tight release build. The opt-in guard was
*not* included in that four-pack, and its +472-B footprint would exceed
the permitted four-pack budget without further optimization.

Both builds leave normal production defaults unchanged. Generated
images are stored **only** in temporary paths; neither is flashed
by these commands. The original four-pack's flash and ISR headroom
must be separately tested before any release.

Pure Rust policy checks compile and exercise the same
`firmware/k6-aura/pa-bias-down-guard.rs` source that the generated
firmware includes. They reject higher/downward-then-overshoot bias,
mismatched high bits, changed live register, wrong UHF driver,
RX state, missing host ownership, expired budget and wrong frequency.

The compiled-firmware test uses a special **EMULATOR-ONLY**
`tests/fixtures/k6_pa_bias_bench_sim.c` module, loaded into virtual
KUL2 slot 30, never real SPI. The adversarial module tries to
write REG19 in RX, raise it to `0x104f` and `0x1042` during TX,
modify upper bits, write REG36, then write the bounded `0x1040`.
Additional compiled-firmware Unicorn cases prove that slot 24 cannot
obtain the slot-30 live guard, and a module that returns without calling
`tx_off()` is forcibly de-keyed by the host, REG19 restored to its full
saved 16-bit value, with PA-off written **before** restoration. The test
module refuses or returns in virtual RAM; its code is never installed
on a physical radio.

**Validation:** final emulator + pure policy selection **7 passed**;
separate existing CW/TX-29/PA regression **26 passed, 2 skipped**.
The original stock module-run test passes under the normal guard.
Both guarded and ordinary images passed their complete release link.
All simulations use virtual SPI; no actual RF was emitted.

The host refuses prohibited operations and restores `0x1041` on
TX-off; only the permitted full-register write appears in the
virtual chip's register log. An ordinary compiled image refuses
even the downward write. The guest source is **never** a reviewed
physical bench test or radio-installable module.

## Physical next gate

The operator has expressly authorized controlled dummy-load
transmission and access to both RTL-SDRs; that is not by itself proof
of calibrated attenuation, approved TX-35 manifest or independent
PA hardware state. Before flashing this experimental host, the
registered [TX-35 issue #38](https://github.com/tcarwash/flux_radio/issues/38)
requires a reviewed, pinned physical manifest and bound RF spectrum
monitor, initial physical REG19/REG36 readback, safe TX start/abort,
temperature/duty budget, full SPI and original firmware restoration,
and short fixed-gain SDR captures.

The **first actual measurement** should be *one* bounded
`0x1041 → 0x1040` downward bias step under a registered
sub-second low-power TX lease and post-TX restore. It may show zero
meaningful amplitude change; a one-step two-level result cannot
qualify continuous-envelope AM or 5-ms CW shaping, much less USB TX.
Only extend after measuring monotonic amplitude/phase and verifying
the independent RF shutdown, not simply because an emulator test
passed.

## 2026-12-01 physical RX census and offline pilot follow-up

A read-only RAM module physically confirmed on the unchanged K6 that
REG19 in receive mode is **0x1041**, REG30 **0xBFF1**, REG36 **0x0022**,
REG37 **0x9F1F** (chip ID 0x4829). Its postflight was clean, all 22 SPI
objects matched the original snapshot, and no RF/flash operation occurred.
A 75/75/75 ms on-air/down-step/restore **virtual** pilot subsequently
passed compiled-firmware emulator checks. The corresponding proposed
physical TX manifest remains **HOLD**, with calibrated attenuation,
measured power, reviewed lease and instrument synchronization unresolved.

See [TX-35 RX preflight and pilot](k6-tx35-rx-preflight-and-pilot-20261201.md).
