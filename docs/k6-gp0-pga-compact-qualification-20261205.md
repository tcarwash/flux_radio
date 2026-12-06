# GP0 mic PGA compact host — isolated firmware qualification (2026-12-05)

> **Historical preflash record.** This file documents the original
> simulator/backup approval *before* the physical experiment.
> The K6 has subsequently been **physically flashed** with the qualified
> experimental image, 500Hz PGA0/9/12 native-FSK captures were taken,
> and the final 27 pre-existing KUL2 objects were checked byte-for-byte.
> See [the completed physical AIOC/PGA bench report](k6-gp0-pga-aioc-physical-20261205.md)
> and [derived reproducible evidence](evidence/k6-gp0-pga-aioc-20261205.json)
> for the current state. The later physical findings supersede any
> stale "not yet flashed" language in the historical steps below.

This document records a **default-disabled** memory-layout experiment for
a Quansheng K6 B-chip, performed entirely in the detached source worktree:

- Branch: `research/gp0-pga-compact-arena-20261205`
- Path: `/storage5/dev/flux-gp0-pga-20261205`
- Sotto library pinned *only in this experiment* to historical on-air
  validated `598f1bce87c22ebada2b9d0d1fcfd89107b33a09`
- Actual K6 remained on build `d51e645b7196bbc0`, API27.
- Dummy load connected; no RX/TX/PTT, radio flash, or SPI mutation
  from any firmware test.

## Original challenge

The expanded K6 API30 GP0 PGA host had an exactly-minimum
2,780B main stack reservation and only 60B free RAM0.
Build/link tests passed, but that is a poor basis for replacing
a known-good radio firmware.

## Experimental, flag-guarded compact layout

Use the existing 12,800B Flux module arena option also supported by
the SURF profile. It is **more than enough** for the 2,026B
`GP0 PGA RAW` module plus its required `644+4096+66=4806` bytes of
raw-capture scratch; it is **not** a production claim that every
full-feature module will fit.

`K6_GP0_PGA_COMPACT_ARENA=1` requires simultaneously
`K6_SOTTO_GP0_PGA_SWEEP=1`, `K6_SOTTO_MIC=1` and `K6_RAM0=1`.
The opt-in overlay modifies only the generated Aura source, before
Rust linkage, by:

1. Changing the expanded module arena **14976 -> 12800** for this cfg
   only, preserving the original 14976 byte definition without cfg.
2. Moving the **352-byte UART RX ring** out of protected RAM0 and back
   to conventional SRAM. The UART protocol / ring size is unchanged.
3. Retaining the 2928-byte App slot and the screen in protected RAM0.
4. Enforcing a new fail-closed linked ELF audit mode
   `--mode gp0-pga`, which **requires exactly 12800B arena, at least
   4096B reserved main stack, at least 256B free protected RAM0,
   exact named symbol placement and no SRAM overlap**.

No RFIC, GP0 ISR, DMA timing, output/PA, data, SPI, codec, serial protocol
or module ABI changes are introduced by this layout optimization.

## Physical-comparison-ready firmware build

Build with all of:

- `K6_RAM0=1 K6_LIVE_SERIAL=1 K6_REMOTE_UI=1`
- `K6_MEMORY_BANK=1 K6_USER_STORE=1 K6_SERIAL_TRANSPORT=1`
- `K6_SOTTO_RESOURCES=1 K6_SOTTO_ASYNC_FSK=1 K6_SOTTO_MIC=1`
- `K6_SOTTO_GP0_FAST_ISR=1 K6_SOTTO_GP0_PGA_SWEEP=1`
- `K6_SOTTO_GP0_POPCOUNT_AIR=1 K6_GP0_PGA_COMPACT_ARENA=1`
- `K6_FSK_RX_SERVICE=0 K6_CONFIG_FSK=0 K6_FSK4800_RX=0` (TX-only bench)
- `K6_NATIVE_FM=0 K6_LEAN_TXDOG=1`
- `K6_FONT_SUBSET=1 K6_RASTER_BOOT=1 K6_MODE_REGISTRY=1`
- `K6_PACKET_MAILBOX=1 K6_NATIVE_INBOX=0`
- `K6_AURA_RESET_GENERATED=1 K6_AURA_FEATURES=blowfang-host,fd6818b,lean,spilib,txdog-quiet`

Final exact files privately under:
`/home/tyler/flux-bench/sotto-aioc-20261205/firmware-gp0-pga-compact-raw-20261205/`

| Resource | Previous expanded TX-only PGA | Final compact + raw capture |
| --- | ---: | ---: |
| ARM firmware bytes | 110920 | **111024** |
| App flash free to 122880B max | 11960 | **11856** |
| Protected RAM0 used | 3780 | **3428** |
| Protected RAM0 free | 60 | **412** |
| Main stack reserved | 2780 | **4604** |
| Shared module arena | 14976 | **12800** |
| Raw op9 GP0 capture host | OFF | **ON** |
| PGA register-gain sweep | ON | **ON** |

The final MCU image SHA256 is
`be6774aef918b9a8eeb911e685e33f5157f84b2a98af6a3dee363f1cb3bea942`
and its matching linked ELF was copied next to the binary.
The builder's default-off version and original production tree are
not changed by this isolated worktree experiment.

## Validated ARM execution — software-only, NOT analog RF evidence

The exact linked ELF and MCU binary were run through independent
Unicorn/Cortex-M0 gates, using the C API30 client:
- `gp0-pga-compact-sweep-arm-gate.json`: **PASS**, verified real
  API30 Rust callback, invalid code rejection, gain 9/11/12 writes,
  exact 0x4525 restoration after each, PA off, no SPI mutation.
- `gp0-pga-compact-irq-service-arm-gate.json`: **PASS**, checked
  GPIO route, MIC ADC, DMA1 register, vector installation, then
  restored old vector and cleared capture pointers.
- `gp0-pga-compact-rawpop-arm-gate.json`: **PASS**, called 512
  actual compiled GP0 IRQ half-buffer handlers; obtained **4096
  exact** tone-pattern raw popcounts, no overflow/loss, maximum
  779 Unicorn ARM instructions per IRQ (NOT cycle accurate).
- Source + memory audit focused regression tests:
  **25/25 PASS**, plus the explicit linked ARM audit and proof that
  default `--mode 1` refuses the compact layout (no silent bypass).

These results do **not** prove analog microphone gain, RF quality,
TIM17/PA safety under physical interrupts, or voice intelligibility.

## Firmware recovery and physical preflight

Original **exact currently installed** firmware remains saved at:
`/home/tyler/flux-bench/tx35-pa-apc-points-20261201/original-firmware-d51e645b7196bbc0.bin`
- Embedded build ID `d51e645b7196bbc0`.
- 104144 bytes.
- SHA256 `2f839cbefafac6fa590a0a49e7cb963ba6cef6883b446808cb091e575f295665`.

Existing verified complete 2MiB SPI snapshot from Dec 1:
`/home/tyler/flux-bench/tx35-pa-apc-points-20261201/spi-preflash.bin`
- SHA256 `5056de541bd176408ec1ca45d7617c4d2933c357be1753a766e7416a8e4a20f4`.
- The SPI snapshot preserves calibration/library data; it **does not**
  contain executable MCU firmware.

A **new, complete, read-only** full SPI backup was captured from the
actual current radio over the AIOC at 115200baud on Dec 5. The first
unresumable 240s read was interrupted after approximately 1MiB and was
discarded (the previous 2MiB backup was preserved). A second,
chunk-persisted read succeeded and was verified.

- Verified fresh SPI file:
  `/home/tyler/flux-bench/sotto-aioc-20261205/backup-before-pga/spi-current-20261205.bin`
- Size **2,097,152B**, SHA256
  `e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f`
- Live re-read of four distinct **4KB sectors** at
  0, 0xF000, 0x7F000, and 0x1FF000 matched exactly.
- After backup, Flux build was still `d51e645b7196bbc0`,
  `standby_idle=true`, transmitter OFF, battery 8.18V.
- JSON provenance at the same path with suffix `.json`.
- Snapshot's current KUL2 catalog has **27 objects**, including
  **12 modules**; all module sizes are below 12,800B, and every
  existing API level is at most 30.

The offline-only `tools/k6_gp0_pga_preflash_gate.py` subsequently
verified the **exact** candidate firmware/ELF, original rollback
firmware, new SPI SHA, KUL2 module fits, ARM PGA cleanup,
DMA/vector cleanup, 4096 raw counts, and all four 446MHz
GP0 PGA modules. It returned **PASS** with the explicit
`automated_flash_authorized=false`. The report was preserved at
`/home/tyler/flux-bench/sotto-aioc-20261205/backup-before-pga/gp0-pga-fresh-preflash-audit.json`.

Targeted virtual stock bootloader tests also passed **9/9**. The
full older installer regression suite passed 29/31 after emulating a
single USB port; two tests still assume legacy CLI policy/protocol
and do not represent a linked API30 failure. The actual AIOC physical
bootloader recovery path remains untested and requires an attended
install/recovery check before treating this as physical flash approval.

The current radio was tested read-only after the command timeout:
8.18V battery, VFOs both at 446.000MHz FM, RX standby idle, transmitter
OFF, original build unchanged.

No MCU firmware has yet been flashed in this research branch.

## Important workflow limitations before *physical* GP0 raw tests

The `GP0 PGA RAW` C module reads the **PA10 PTT/RXD pin** as a
physical held-key guard. Its historical default frequency guard remains
443.500MHz, but the new strictly bounded compile-time override
`-DGPRAW_TEST_HZ=446000000u` builds a module specifically for the
radio's current **446.000MHz** VFO without any radio retuning.
Other frequencies are rejected at build time.

Four module candidates for this active VFO (PGA 0/9/11/12) are
staged but not installed:
`/home/tyler/flux-bench/sotto-aioc-20261205/gp0-pga-candidates-vfo446-20261205/`.
The matching receiver accepts `--freq-hz 446000000` and monitors
445.875MHz SDR center with the same historical fine offset.
All 21 focused module/frequency/receiver tests passed. Modules
are ~1881-2026 bytes, leaving at least 9710 bytes of estimated
scratch headroom versus >=4806 needed for 4096 raw groups.

The module must launch from a locally available CATALOG/RAM module
context **without an active live serial UART session** (the API30
microphone path deliberately refuses a live UART owner). The previously
verified AIOC HID GPIO3 drives PTT via the shared microphone connector,
but the general-purpose HID CLI remains disabled; a carefully bounded
dedicated GP0 session with 20+ second attended dummy-load TX and actual
live RX monitoring must be qualified separately.

The raw-group module collects after 800ms bias settling and sends
86 native-FSK RF packets under a 24s transmit watchdog. The AIOC's
separate USB DAC can inject a repeatable tone while the serial endpoint
is closed. None of these physical GP0 tests has yet happened.

**Remaining gates before any physical firmware change**:
the read-only, exact-artifact and virtual bootloader qualifications
are complete, but the **AIOC hardware UPDATE-mode handshake and
an operator-attended recovery/power-cycle plan** remain unverified.
A backup and simulated recovery do not prove that an unattended flash
can be recovered. This research session has intentionally made no
radio MCU or SPI flash changes.

The experimental host is intentionally TX-only and omits native FSK RX,
so the current module at slot 24 (RF FSK RX) may be unavailable during
this temporary profile. It should be restored by reverting to the
known-good firmware, not treated as a permanent production upgrade.
