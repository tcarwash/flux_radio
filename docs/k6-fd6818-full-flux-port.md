# Full Flux port: original FD6818 (0x4819) K6

Checkpoint: 2026-12-08, branch
`research/k6-orange-dumper-20261208`.

## Decision

**Do not build another K6 application.** Use the same complete
Flux/Aura application, UI, VFO/channel management, catalog, module
host, settings, display, keypad, CPS, scan and host module API as the
FD6818B K6. Switch the RF driver at compile time. The old upstream
FD6818 driver exports 70 public method names in common with the
FD6818B driver; the latter adds one (`cw_prepare`).
The named methods require functional testing; name matching alone
does not prove TX modulation, audio routing or digital modes.

The existing Aura-based Flux host already selects the driver with
the Cargo `fd6818b` feature. The original-chip build **omits that
feature**, preserving all other shared Flux host source and overlay
patches. `firmware/k6-aura/build-fd6818.sh` is a constrained wrapper
over the existing `build-fd6818b.sh` and uses a **separate generated
source, toolchain build and output directory in this research
worktree**; no UV-21, original Flux K6, or main production build
files are overwritten.

## Reproducible full application build

```sh
# Initialize the required Sotto code submodule (for portable C DSP)
git submodule update --init sotto

python3 tools/flux.py plan --target k6-fd6818 base
python3 tools/flux.py build --target k6-fd6818 base
```

The original Aura source object is pinned at
`c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac`; the
working environment also has an isolated local Aura reference
at `/storage5/dev/aura-k6-fd6818-reference-20261208`.
The builder verifies that the pin exists, builds using the same
Flux patch stack, and writes `firmware/k6-aura/out-fd6818/`:

* `flux-fd6818.bin` — compiled full shared host
* `size.txt` — linked section accounting
* `full-build-receipt.json` — source and image digest, capacities
* `full-emu-receipt.json` — optional private NOR emulator evidence

The first guarded build links at **102,248 bytes**, leaving
**20,632 bytes** under the 122,880-byte K6 application limit.
Static `.data + .bss + .uninit + .ram0` is 17,200 bytes.
Full host module ABI is **k6-v1 / level 23** on both chipsets.
API-level handling is independent of RF chip identity; unimplemented
chip-specific callback services return errors instead of accidentally
advertising the legacy level 9 API.

## Hardware state / safe factory preservation

The orange K6 physically confirmed FD6818 `0x4819`,
SC5260-compatible LCD, RF RSSI and serial, and is currently running
the **12,760-byte RX+LCD prototype** from the preceding bench pass,
not this full image.

Its original 2 MiB NOR has vendor fonts, voice resources and other
data in regions that overlap Flux's standard module library. Both
complete SPI and MCU backups are privately recorded in
`~/radio-backups/k6-orange-v022/firmware-full-20261208-1852/`
(two byte-identical reads per region). The stock MCU first startup
page was overwritten during dumper research, so restoring exact
factory V0.22 firmware is not currently possible.

To make full-host startup safe, the original-chip wrapper
**requires** `k6_fd6818_stock_preserve`, applied to the generated
copy by `apply-fd6818-preserve.py`:

* Refuse unexpected RF chip ID before RF initialization.
* Skip Aura's first-boot formatting prompt, which erases
  factory-marked settings, logo and other resource sectors.
* Compile out NOR write-enable, page programming, sector/chip
  erasure and public write routines (read access remains available).
* Gate FM, CW/CWF, SSTV and AFSK TX entry points; no physical TX.
* Disable unvalidated OTA/FSK receive/Sotto service profiles.
* Keep host module ABI at 23, but actual module installation/storage
  writes are unavailable until a safe storage migration.

All of these gates are **specific to the original-chip profile**;
the FD6818B production build's defaults and behavior are unchanged.
The wrapper refuses manual attempts to disable stock protection or
add unsupported features. Neither this port's ordinary build
command nor `tools/flux.py` flashes hardware.

This **is** the full Flux host with chipset-specific capabilities
temporarily fenced, not a 12 KB reimplementation. It is
**not yet a fully functional production replacement** on the orange
radio. RX audio, TX, digitized RF paths, module installation and
actual K6 UI performance require separate validation. Its NOR
stores currently operate as read-only. Display and input services
are inherited from original Aura; earlier RX/LCD tests validated
the actual display, but the complete host hasn't been installed.

## Emulator evidence

Using the exact 2 MiB stock NOR image and real compiled full Flux
binary, a Cortex-M0 simulation ran **12.5 million instructions**,
without CPU fault or power loss; drew 1,115 LCD pixels with 8,062
LCD SPI operations and backlight enabled; 128 RF register writes,
no transmit-state writes. The NOR bus issued **102 read commands
(opcode 0x03)** and zero WREN, page-program, sector-erase or chip
erase commands. SHA-256 of the NOR image was unchanged:
`6ee83d2152ba028a646d2dc9e1837476447217b4d978b2d31aeffeeea89639de`.
The FD6818B chip ID (0x4829) is rejected in the simulator before
RF initialization. Emulator results do not establish reception,
audio or transmit behavior on physical hardware.

## Next work

1. Validate initial full-host UI on the orange K6, with factory
   NOR read-only and TX disabled, only after bench deployment approval.
2. Define a storage migration that keeps original vendor sectors
   byte-for-byte, and allocates an independent Flux module store in
   verified blank space or via a backed-up, explicit conversion.
   Do **not** silently invoke `first_boot_format()`.
3. Test original-chip RX audio/squelch, scanning and VFO with real
   signals; validate PTT/TX and digital modes against the
   FD6818 register semantics separately on a dummy load.
4. Once the driver capability matrix is proven, share exact
   per-chip mode and frequency capability declarations with the
   existing multi-device catalog rather than forking the app.
