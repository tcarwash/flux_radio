# Flux modules: one source, native per-target output

**Architecture checkpoint — 2026-12-09.** The design goal is a portable
source ecosystem, *not* interchangeable executable bytes. A module author
should normally implement behavior once against a shared Flux service
contract and let the target builder compile and package it for each
radio's CPU, loader ABI, capabilities, signing key and memory arena.

## Why two signed module formats must remain

K6 FD6818B and original FD6818 use ARMv6-M, `K6M` loader table ABI 1,
and the existing K6 module API. UV-21 V0.06 uses ARMv7E-M, `U2M` loader
table ABI 2, and has a different entry signature and memory arena.
Both use Thumb PIC modules and SipHash-backed native module packages,
but **neither binary is safe to load on the other radio**. Never
rewrite module magic to spoof compatibility, share signing secrets in
Git, or bypass the loader's capability/board check.

The portable service prefix now lives in `c/common/radio_api.h` (also
present in the pinned original UV-21 source). It includes `say`,
`ticks`, `fd_read`, `fd_write`, `delay_us`, `tune`,
`rx_hz`, and `ms`. The supported overlap is explicitly *receive
only*: writes to transmit and PA registers do not have portable meaning.
The K6 tick clock can wrap after 6.55 s; use differences within that
period, or the `ms()` source for longer intervals. The two radios'
API-level values are *not* comparable numeric capability flags.

`c/common/flux_module_port.h` provides one common `radio_api_t` for
a module's logic and exactly one compiled native entrypoint for each
chosen target. Its compile-time assertions reject prefix offsets that
diverge from the native ABI, and its selected CPU architecture must match
the chosen module loader. This does **not** change any existing K6
module binary, library bank, signing key or level semantics.

## Build from one module source

Example: `modules/portable/rx_status.c`. It contains one receive-only
implementation for both targets and uses `FLUX_PORTABLE_MODULE(rx_status)`
to expose the correct `k6_main` or `um_main` entry.

```sh
python3 tools/flux_module_portable.py rx_status --target all \
    --uv21-reference /storage5/dev/blowfang-uv21-reference-20261208 \
    --out-dir /tmp/flux-portable-modules
```

This produces three **unsigned, non-installable** `.code.bin`
and JSON receipt pairs: K6 FD6818B, original FD6818 and UV-21 V0.06.
The two K6 backends share compiled bytes; UV-21 uses its own
ARMv7E-M compiler and entrypoint. Each receipt names the exact
module source, source and compiled hashes, native ABI/magic,
minimum native API level and shared-service requirements.

The builder intentionally does **not** sign, flash, open a serial port,
transmit or create an installable image. The next common catalog and
module-installer milestone is to admit portable module manifests by
*capabilities* and build target-native signed packages, enforcing exact
ABI, available memory, chip revision, selected target and module-key
provenance before installation. The existing native signed loaders remain
the authority. A module requiring K6-specific LCD, GPIO, register hacks,
TX, FSK FIFO or extra data services must declare those needs and be gated
from UV-21 unless that service is implemented behind a shared contract.

## Shared UX and device presentation

The UV-21 native SURF engine already shares the existing SURF receiver
core; this checkpoint replaces only its **rotated screen presentation**.
Frequency now increases from **left to right** across 63 bins × 2 pixels.
Bars grow upward; the historical waterfall runs downward below the
frequency/tick strip, newest sweep at the top. The 128×160 LCD remains
physically upright in portrait orientation with the familiar title and
status above the spectrum and message line below it.

The rendering adapter is `radios/uv21-reference/uv21_horizontal.inc`,
included only into the temporary, pinned UV-21 build overlay. It leaves
the upstream checkout unchanged. Existing spectrum acquisition,
history-frequency remapping, scan modes, wake, key actions, RF tuning and
native signed-module loader remain untouched. This is a UI parity
improvement, **not** evidence that UV-21 has already converged on
the K6's entire Flux launcher/module lifecycle.

## Validation

- One `rx_status.c` source compiles to ARMv6-M/K6M and ARMv7E-M/U2M.
- Compile-time native prefix offset and CPU/backend checks pass.
- Executable modules run on both CPU emulators and report the same
  receive-only information. A synthetic test key is used *only* inside
  the UV-21 emulator; the normal build product contains no signed module.
- The actual linked UV-21 SURF has a horizontal signal from an off-center
  synthetic carrier; the new history is below, controls remain upright,
  and the PA remains disabled. The original UV-21 factory hardware
  has not been flashed or physically RF-validated with this candidate.
- Emulated behavior, binary-size success and available SRAM are
  distinct from physical RF, audio, display and stack qualification.

**Next gates:** migrate one useful existing K6 module or feature-pack
app into the common userland rather than recreating a separate UV-21
version; make catalog/install tooling generate target-native signed
bundles from shared manifests; verify actual screen readability,
render performance, audio, stack and module exit on both radios.
