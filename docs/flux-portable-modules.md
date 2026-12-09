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

## K6 RX MAP extraction: first substantial shared acquisition (2026-12-09)

The established K6 `c/k6/mod/rxmap.c` still owns its original chart,
calibration mode, serial lines, key exit, parameter-block patching and
module lifecycle. Its **actual** per-bin RF acquisition algorithm now
uses `c/common/flux_rxmap_core.h`, which implements:

- A quick RSSI read at each candidate, with configurable 5-kHz-style
  spacing and settle time; track the strongest and quietest positions.
- A fully settled four-read average on both of those positions, at
  1-ms intervals, with the original RX MAP sampling order.
- RX status register 0x63 sampled between the settled peak and floor.
- Bounded length, overflow and timing checks **before touching RF**;
  cancel callback between candidates; no target GPIO, screen or TX.

The legacy K6 RX MAP emulator tests remain **8/8 passing**, including
calibration, screen and telemetry, after the extraction. The measurement
policy is shared; the old K6 application is not deceptively advertised
as a fully migrated UV-21 application.

`modules/portable/rx_survey.c` is a practical **receive-only** consumer
of this same kernel. It runs a bounded 160-kHz micro-survey with eight
20-kHz bins and four 5-kHz candidates per bin, with 3-ms quick and 12-ms
settled reads. It reports strongest frequency, measured peak/floor,
signal count, and elapsed time on serial, then returns to the native
module host. Current center-frequency admission is conservatively
limited to 144.080–147.920 MHz or 430.080–449.920 MHz so the survey stays
inside known common amateur receive windows. Unsupported centers are
rejected without a tune. It doesn't attempt K6's full RX MAP waveform UI,
carrier-triggered calibration or physical TX/RX interoperability.

### Capability-aware build catalog

`modules/portable/catalog.json` declares, per source module, required
portable ABI services, required receiver features, supported target IDs,
per-module PIC size limits, minimum remaining arena and explicit flags
that TX and physical validation are absent. The build entrypoint now
checks the *real* `radios/profiles/targets.json` for target CPU/ABI and
receiver features rather than just trusting the source name.

```sh
# Inspect declared portable modules, no compile or hardware access.
python3 tools/flux_module_portable.py --list

# Check target capability and native memory contracts without compiling.
python3 tools/flux_module_portable.py rx_survey --plan --target all

# Generate UNSIGNED, non-installable code and receipts for each native CPU.
python3 tools/flux_module_portable.py rx_survey --target all \
    --uv21-reference /storage5/dev/blowfang-uv21-reference-20261208 \
    --out-dir /tmp/flux-portable-rxmap
```

The supported K6 and experimental original K6 produce the **same K6M
ARMv6-M** code, while the UV-21 produces **U2M ARMv7E-M** code. Every
receipt includes target status, prerequisites, source/code SHA-256,
loader magic and ABI, code and arena budgets, and `signed=false` /
`installable=false` / `physical_tested=false`. Admission rejects missing
receiver features, mismatched CPU/loader identity, unknown manifests,
unsafe source paths and over-budget images. It does not create a signed
package, enter a module library slot or change a user's radio.

This is **source-and-kernel portability plus emulator validation**, not
full feature-pack parity. Next: build a common module UI/action API,
port the remaining display/parameter behavior of an established app,
and add an explicit install-stage approval that verifies the exact
board, native signature, capability receipt and physical RAM/stack
requirements before any deployment.

### Single Flux CLI entrypoint

The portable catalog is also available through the existing target-aware
`tools/flux.py` command, alongside the unchanged legacy UV-21 native U2M
catalog. Adding `--portable` opts into the shared-source catalog; it does
**not** enable installing or signing native images.

```sh
python3 tools/flux.py catalog --portable --target k6-fd6818b list
python3 tools/flux.py catalog --portable --target k6-fd6818b \
    --module rx_survey plan
python3 tools/flux.py catalog --portable --target k6-fd6818b \
    --module rx_survey --module rx_status \
    --output /tmp/flux-module-stage stage
python3 tools/flux.py catalog --portable --target uv21-v006 \
    --module rx_survey \
    --source /storage5/dev/blowfang-uv21-reference-20261208 \
    --output /tmp/flux-uv21-modules stage
```

The stage operation compiles into an isolated temporary directory first,
then publishes the unsigned code, per-module receipts and `catalog.json`
*only if every selected target-native compile and budget check succeeds*.
Existing nonempty output directories are refused and left untouched.
`tools/flux.py catalog --target uv21 list` retains its prior, explicitly
UV-21-native U2M catalog and does not mislabel its modules as portable.

## First capability-gated shared module view (2026-12-09)

`c/common/flux_module_view.h` adds one small source-portable view/action
surface without adding fields to either signed native loader ABI. On K6M
it detects the optional existing level-6+ `lcd_text` / `lcd_bar` /
`lcd_flush` services and renders a title, status/progress, per-bin result
and completion message. On U2M the same module compiles without those
fields and continues to report on the existing serial `say()` service;
**the current UV-21 loader has no module-screen or key callback**.
Never cast a U2M API table to K6M or assume target runtime screens are
interchangeable. K6's optional `key_down()` cancellation is used between
RX reads; UV-21 work remains short and bounded, with native host exit.

Portable `rx_survey.c` now consumes these wrappers and keeps its RX MAP
measurement code common. K6 Emulator tests verify the native title,
progress 8/8, result screen, and pressing a key to stop; the UV-21
signed-test-key emulator still confirms serial telemetry and restored
module lifecycle with no PA/speaker activation. **No native UV-21
module-widget service is implemented yet.** Adding one needs an explicit
versioned API extension, a guaranteed receiver lease, bounded display
updates and physical stack/ISR confirmation; the existing U2M ABI2
must not be modified in place.

## Module-wide UV-21 parity, U2M2 host UI and RF Limits (2026-12-09)

The earlier U2M1-only serial statement documents the **previous**
firmware. The new UV-21 host adds a strictly append-only **U2M ABI2 API
level 2** that preserves the old module prefix, signed U2M format and
reader compatibility. It exposes checked native `lcd_text`, `lcd_bar`,
`lcd_flush`, and `key_poll` functions. The generic
`c/common/flux_module_view.h` checks the actual table level before
calling them; on older U2M1 firmware, the same module has a serial-only
fallback. No module receives pointers to arbitrary panel GPIO, factory
NOR, radio PA or external memory. The real emulator renders its bounded
six-line module page on the physical portrait geometry.

The third portable module, `rflimits`, calls the **unchanged original K6
RF LIMITS sampling kernel**, now factored into
`c/common/flux_rf_limits_core.h`. It reads only the known UV-21 receive
bands, records the same REG0C and four-read RSSI averages, and restores
the active receiver channel. It is not a claim that the UV-21 can receive
at the K6 lab module's other 16 MHz–1.12 GHz candidate frequencies.
The builds are K6M 1,464 B for either K6 and U2M 1,532 B with UI2;
all staged code remains unsigned and non-installable.

The module coverage report (`docs/flux-uv21-module-coverage.md`) is the
canonical progress ledger for **33 curated** Flux modules and **156** K6
source files. Use the main CLI to inspect that ledger and to plan/build
only explicitly reviewed portable entries:

```sh
python3 tools/flux.py module-coverage --target uv21 --format markdown
python3 tools/flux.py catalog --portable --target uv21-v006 list
python3 tools/flux.py catalog --portable --target uv21-v006 \
    --module rflimits plan
```

The UV-21's UI2 display/key support is recorded in
`radios/profiles/targets.json` and build receipts as **optional** because
there are still U2M1 radios with serial-only capabilities. Do not infer
that APP-level VFO or SURF code is automatically accessible from signed
modules, and do not mark audio, IF, FSK, flash journal or TX applications
portable before their actual backing service passes a native-device test.

## Enforceable module-side receive HAL (2026-12-09)

New source-portable modules must use `flux_module_rx.h` to bind a
`flux_rx_hal_t`, rather than accessing `radio_api_t.fd_read()` or
hardcoding FD6818/BK4829 registers. `c/backends/bk48xx_rx_backend.h`
owns receive diagnostics and RSSI scaling; the K6 and UV-21 adapters
own safe tune ranges and ABI identity. All shared receive algorithms
are now independent of the radio's native API table. `rx_status`,
`rx_survey`, and `rflimits` use semantic operations.

Catalog declarations add `required_hal_services`, which must be
provided by the selected target's `rx_hal_services`; admission fails
before any unsigned code is compiled if a required service is absent.
The separate source guard rejects direct hardware register/RF/TX calls,
MMIO addresses, and target-only includes in userland source. This is
an enforceable policy for the portable catalog, **not** evidence that
older K6-only modules are already abstracted. The original K6 modules
retain their own runtime until their dependencies are migrated.

See `docs/flux-hardware-abstraction.md` for the service contract and
`tests/c/flux_rx_hal_contract_test.c` for a fake non-BK driver proving
that the measurement algorithms require no FD/BK register interface.


## CW and timed receive sample prerequisites

The timed receive contract `flux_timed_rx_hal.h` describes
different sample formats (AF16, IF1, IQ16, tone events) and clock
quality, with explicit discontinuity and synthetic flags. The first
backed service is **K6 FD6818B tone-gate polling**, isolated in
`c/k6/flux_k6_tone_backend.h`. The original non-B FD6818
has not had its tone detector physically qualified and does not
advertise this service. K6 `cwlisten.c` consumes that
service and the Morse decoder is now in shared
`c/common/flux_cwid.h/.c` (original K6 include paths preserved).

UV-21 currently has **no verified U2M-accessible audio or timed
tone input**; the native emulator runs only a deliberately synthetic
cross-target Morse decoder fixture, not an on-air listener.
New portable catalog entries may require
`required_timed_rx_services`; the builder checks these against
the target's **actual advertised** `timed_rx_services`, rejects
unknown services and refuses a missing provider before compiling,
signing or installing. No PCM/IF/IQ capability is advertised merely
because a chipset or MCU might support one.
See `docs/flux-timed-receive.md`.
