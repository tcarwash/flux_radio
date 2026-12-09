# Original FD6818 (0x4819) K6 — isolated RX-only Flux prototype

**Hardware identity:** the orange-backlit K6 V0.22 on the spare AIOC
physically read RF REG00=0x4819 three times, and has the expected 2 MiB
SPI NOR (JEDEC 20 40 15). This is the chipset variant documented in Jeff's
original Blowfang experiments; it is **not** the first Flux K6's FD6818B.
The K6 stock-dumper recovery and complete two-pass MCU/NOR backups are in
`docs/k6-fd6818-hardware-checkpoint.md`. Stock application page zero was
overwritten by the diagnostic, so do not promise original V0.22 restoration.

## Build and emulator

From this **independent** worktree:

```sh
python3 tools/flux.py plan --target k6-fd6818 rx-only
python3 tools/flux.py build --target k6-fd6818 rx-only
python3 tools/k6_fd6818_emu.py
python3 tools/k6_fd6818_emu.py --chip 0x4829    # must refuse wrong RF chip
python3 tools/k6_fd6818_emu.py --rssi-dbm -90  # synthetic RSSI test
```

Requires Rust stable, the installed Cortex-M0 target, clang, llvm-ar,
llvm-objcopy, a local pinned Aura checkout at
`/storage5/dev/aura-k6-fd6818-reference-20261208`, and the Python
emulator's Unicorn dependency. Build is fully offline. The builder
validates exact source revision
`edf3b98c3528f909b0e0f4dda80142a70c194ff0`, requires its checkout
to be clean, exports a fresh archive and replaces *only the copy's*
`src/main.rs`. It compiles and statically links `rx_scan.c` against
our **shared** `c/common/flux_scan.h` and `flux_rf.h` using a
fixed C ABI callback struct. Rust owns the original FD6818 driver and
passes synchronous tune, wait and RSSI callbacks to portable C.
Nothing in the pinned checkout, any UV-21 worktree, or the original
FD6818B Flux K6 build is modified.

Outputs under this worktree's ignored `radios/k6/fd6818/build/`:

* `flux-k6-fd6818-rx-only.bin`: complete K6 app image at 0x08002000
* `build-receipt.json`: size, SHA-256, vector gate, flash_allowed=false
* `target/thumbv6m-none-eabi/release/aura`: ELF and disassembly symbols

For comparison, the unchanged upstream Aura reference image is 115,236
bytes. This prototype is about 5.3 KiB because it has **no Aura app,
keypad, screen, NOR storage, PTT, TX, UI, library loader, or stock
formatting gate**. It does inherit the upstream FD6818 RF driver,
pin assignments, power latch, PLL and serial implementation.

## What runs

The minimal startup takes the power latch, initializes USART1 TX at
115200, explicitly idles FD6818 SCN high before reading the ID, and
refuses any chip other than 0x4819 **before** RF initialization.
For the supported chip, the only target is 162.550 MHz VHF RX
(band-select PA14); speaker is kept muted. It polls a 3ms settled
wideband RSSI using `flux_scan_init/flux_scan_step` and prints estimated
dBm every roughly 200ms. A bootloader-started watchdog is kicked.
All measurements in the emulator are synthetic; physical response
of this image has **not yet been tested**.

The simulator now starts RF SCN high, modeling an electrically
deselected bus; the firmware also drives it high, independent of
whatever a particular bootloader left. Tests also deliberately start
SCN low, verify the wrong-chip guard, scan readback and no
unsafe REG30 state, GPIO TX, SPI flash commands or errors. Real
system calibration and actual panel orientation remain unknown.

**Flashing disabled:** `tools/flux.py` dispatches only `rx-only`,
refuses normal packs, feature/TX flags, and never calls an updater.
Neither the reference build nor this prototype has been physically
flashed to the orange K6. Preserve the private stock flash dumps.
Run physical RX-only trials only after explicitly verifying the right
cable, frequency, recovery and board behavior.

## Regression snapshot

Focused original-FD6818 build, emulator, shared display/target, K6 dumper,
boot pacing and private backup parser tests: **54 passed** on the
December 8 research worktree. The additional legacy K6 SURF/RX-DMA/
RF-lab/parity run: **55 passed, 9 skipped, 6 failed**. Four SURF
scan/peak-timing assertions have been reported in earlier baseline
work; the first (`test_keys_answer_at_once_even_during_a_refresh_sweep`)
was independently re-run against the unchanged `aad9d7fb` baseline
and failed with exactly the same 134670µs timing as this build.
The other two failures in the parity module are an **environment
dependency** (`ModuleNotFoundError: soundfile`) and not RF or
compiler regressions. The broad legacy suite is **not** marked green.
The isolated baseline comparison worktree was deleted afterward.


## First physical RX-only K6 flash (2026-12-08)

The user's orange K6 was explicitly placed in UPDATE mode. The
5,300-byte RX-only image above (SHA-256
`67630cd626e7b4bf8b164544a5931e924f1a6e4bcc5a312b725c716ae6dcf128`)
was transferred over the spare AIOC `/dev/ttyACM2`, using
`tools/k6_fd6818_bench_flash.py --flash --accept-six-page-overwrite`.
This is a separate, hash-locked bench flasher; **`tools/flux.py` still
does not enable general hardware flashing for this target.**
Both identity handshake commands and all six numbered 1KiB packages
ACKed. The radio rebooted and printed:

```text
FLUX K6 FD6818 RX ONLY
CHIP 4819
RX START 162550000
RX 162550000 -110
RX 162550000 -112
RX 162550000 -109
```

An independent, read-only serial follow-up yielded 45 estimated dBm
measurements in 6.5s (range -115..-107, median -109). **These confirm
the physical boot, original chip ID and sustained register telemetry,
not verified audio/NOAA demodulation or calibrated sensitivity.**
The screenshot, keypad, speaker, PLL lock and frequency calibration
still require bench validation; no actual transmit or audio check was
conducted. We cannot physically read back NOR from the new image;
the code contains no NOR use and the emulator verified no SPI1 traffic,
but post-flash NOR data integrity has not been directly measured.
The first six application pages have now been overwritten; the
factory first page was already lost during the dumper test.
Original MCU/NOR backup is private and remains unchanged.

Private UART evidence:
`~/radio-backups/k6-orange-v022/firmware-full-20261208-1852/rx-only-first-flash/`.
The UV-21 and original FD6818B K6 were not opened, read, or flashed.


## First RX + LCD build and physical startup

The first serial-only RX prototype worked, but had no display code;
its blank screen was **expected**. The second research build adds
the original Aura SC5260 SPI2 LCD driver, contrast/display
initialization, PF7 backlight enabled, a 128x64 graphical status
screen and a live RSSI bar. NOR SPI1 remains untouched; no
keypad/audio/PTT/TX path is included.

The verified second image is **12,760 bytes** at 0x08002000,
SHA-256 `9d3cf628bf8b7f68720ba61f61ca09dfb3484f28781365551352a7ac7e473d7c`.
The 13-page paced updater `tools/k6_fd6818_bench_flash.py`
requires an exact binary/receipt match, verified private
two-pass full backups, AIOC port match and both
`--flash --accept-application-overwrite`; general Flux
flashing is still disabled.

Physical bench result: handshake ACK, package-count ACK,
**all 13 numbered 1KiB packages ACK**, end and startup reported,
serial `LCD INIT`, `LCD DRAW INITIAL`, `CHIP 4819`,
`RX START 162550000` and live RSSI. Afterward 38 independent
serial RSSI samples ranged from -101 to -98 estimated dBm
(median -99). Emulator (separate evidence) generated
1,945 LCD SPI operations and 908 illuminated framebuffer
pixels with backlight PF7 high, no SPI1 accesses or TX.
**Physical LCD confirmed visible:** after the RX+LCD flash, the user
reported that the screen looks good. This is user-reported visual
confirmation, separate from serial and emulator evidence.
No actual signal demodulation, audio or NOAA verification.
Private receipts and captures are stored under
`~/radio-backups/k6-orange-v022/firmware-full-20261208-1852/rx-only-lcd-first-flash/`.
The UV-21, production FD6818B K6 and original
upstream checkout remain untouched.

## Full Flux supersedes the RX-only research image

The limited RX-only/LCD prototype in this folder was the hardware
identity and startup validation vehicle; the next implementation
uses the actual **full Flux host**, not a duplicated application.
Build it with
`python3 tools/flux.py build --target k6-fd6818 base` from the
same isolated worktree. This emits
`firmware/k6-aura/out-fd6818/flux-fd6818.bin`, based on the same
Flux code and overlays as the FD6818B production K6.
For now it has a mandatory original-chip preserve gate:
read-only factory NOR, no TX, no factory formatting, verified ABI 23.
The orange K6 still runs this folder's RX/LCD prototype until the
full-host image passes a separate hardware deployment review.
Details: `docs/k6-fd6818-full-flux-port.md`.

The locked full-host bench updater is `tools/k6_fd6818_full_flash.py`,
with the page count derived from the current verified binary.
Its dry run and byte-exact CRC/framing tests pass. It will refuse to
flash while the orange K6 is still running its RX+LCD firmware, which
is the last observed hardware state. Put only this radio into UPDATE
mode before invoking the explicit guarded flash command described in
`docs/k6-fd6818-full-flux-port.md`.

The older K6 owner's post-flash check confirmed the full Flux display
and actual reception. The inherited **FM RADIO** launcher item is a
separate Aura RDA5807 broadcast-FM tuner, *not* the FD6818 FM voice
mode. Original-FD6818 builds now default to `K6_NATIVE_FM=0` until the
separate broadcast tuner is physically identified/validated. The next
build hides that menu feature (98,764 bytes) without disabling normal
FM voice reception, but is not physically flashed yet.
