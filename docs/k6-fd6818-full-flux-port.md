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

## Physical full-host flashing — current gate

The full-Flux hardware flash was authorized by the owner and
**successfully performed** following a verified UPDATE-mode handshake. The orange K6's
spare AIOC on `usb-AIOC_All-In-One-Cable_2bbaa2ec-if04` (`/dev/ttyACM2`)
was still streaming `RX 162550000 ...` telemetry from the existing
RX+LCD application. The deliberately conservative updater refused to
send **any** bootloader commands or application bytes while that
running-firmware data was present. Its actual transfer attempt ended
before the initial handshake.

The locked full-host deployment tool is `tools/k6_fd6818_full_flash.py`.
It checks linked-size/ABI, stock-preserve and TX policy, verifies both
complete MCU and NOR backup passes, fixes the original-chip AIOC identity,
and sends CRC-framed 1KiB pages paced in 32-byte chunks. Its binary digest
and expected page count are intentionally pinned to the **current tested
candidate**. No flags performs an offline dry run; actual transfer requires
`--flash --accept-application-overwrite`. It rejects any mismatched digest,
port, unsafe artifact, or active application traffic. This utility was
updated to the broadcast-FM-gated build after the earlier successful
full-host deployment; the historical image and 100-page ACKs below remain
recorded separately.

Only after deliberately entering UPDATE mode, the *new* candidate command is:

```sh
python3 tools/k6_fd6818_full_flash.py --flash --accept-application-overwrite
```

This command runs only from the isolated K6 original-chip research
worktree, never from the UV-21 or production FD6818B builds. Its 100
application-page ACKs and any post-END UART are recorded privately.
Even after full-host startup, screen visibility, keypad, audio and
on-air RX will need a separate physical check.

## Physical full-Flux deployment checkpoint — December 8, 2026

The first two attempts correctly aborted with **no serial writes** because
an active RX-only firmware was streaming RSSI. When the owner indicated
UPDATE mode, both AIOCs were inspected, and the spare 2bbaa2ec
(`/dev/ttyACM2`) gave a valid KDH bootloader HELLO reply; the other
AIOC (e6af84bd, `/dev/ttyACM1`) did not. This confirmed the correct
K6 before beginning the transfer. The locked bench updater sent the
102,248-byte full Flux original-FD6818 image SHA-256
`d056d9f2a09596454ede73f5865c93fb95b09220371d0eea31041b545a3aab4e`.
**All 100 1KiB firmware pages ACKed**, END ACKed, and the physical
radio emitted `K6 LCD hook registered` on its UART after reboot.

This confirms on-device *startup* of the real full Flux host, but no
physical confirmation yet of LCD contents, VFO, keypad input, audio
or radio scanning. The build deliberately retains locked NOR writes,
no first-boot formatting and disabled TX. Factory NOR integrity was
verified in the emulator but has **not been reread on physical hardware
after flashing**. It must not be reported as physically verified.
Evidence: private backup tree `full-flux-first-flash/receipt.json` and
`post-end.bin`, and the sanitized receipt at
`radios/profiles/receipts/k6-fd6818-full-flux-base.json`.
The original FD6818B K6 and UV-21 were not opened or flashed.

## Original FD6818 broadcast-FM capability gate (new build, NOT flashed)

After the user confirmed that the 102,248-byte full Flux image displayed
Flux and could receive signals, they noticed an unexpected **FM RADIO**
launcher item. Tracing the shared Aura source showed this is specifically
the legacy **RDA5807 broadcast FM** application (65–108 MHz), independent
of the FD6818 narrowband FM voice receiver. It is real hardware support
on K6 boards with a connected RDA5807 but has **not yet been validated**
on this orange V0.22 device. In the original-chip target, the optional
`K6_NATIVE_FM` service is now forced off, using the existing
`k6_no_native_fm` compile-time menu, key-assignment and mode-dispatch
guards. The FM radio launcher option is omitted; analog VHF/UHF FM
reception and the Flux module catalog remain present. This option may
be exposed later as a validated board capability rather than an
unconditional app menu entry.

The subsequent unflashed build is **98,764 bytes** (97 bootloader pages),
SHA-256 `253d9fd70858440bbb89acd25f7a207ce507bd8c2f7b4f2acd6e383e64bd8772`,
leaving 24,116 bytes free. The emulator confirmed display pixels,
no CPU faults, no NOR mutations or write/erase opcodes, and no TX state
writes. Target profile safeguards remain mandatory: factory NOR read-only,
first-boot format disabled and transmitter locked out. The physical radio
still runs the **previous** 102,248-byte image, so the user will still
see FM RADIO until the next approved UPDATE-mode flash.

## Shared feature-pack graph across K6 RF chip variants

The initial FD6818 full-host port compiled the existing Flux application,
but **incorrectly bypassed** the common `k6_feature_packs.resolve` pack
resolver. Its CLI only accepted `base` or `rx-only`. That was not actual
pack parity and would require hand-maintaining the application gates.
This has been corrected with **one canonical pack manifest**:
`config/k6-feature-packs.json`, shared service ownership policy
`config/k6-service-gates.json`, and the target-specific matrix
`config/k6-hardware-pack-support.json`. The new shared adapter
`tools/k6_target_packs.py` reuses both existing pack dependency and
build environment resolvers. It changes only the FD6818B RF-driver Cargo
selector, board-specific capabilities and factory-NOR safety settings.
The original FD6818 build is now selected with the same pack names as
the supported FD6818B K6:

```sh
python3 tools/flux.py plan --target k6-fd6818 scan designer
python3 tools/flux.py build --target k6-fd6818 base
python3 tools/flux.py build --target k6-fd6818 scan designer
```

The target registry remains `experimental` / `flash_allowed=false`.
The **shared catalog** includes every production pack, but practical
capabilities currently differ:

| Pack | FD6818B | Original FD6818 (0x4819) |
|---|---|---|
| Base | Yes | Compiles (stock NOR read-only) |
| Scan | Yes | Compiles (shared Explore/scanner API) |
| Designer | Yes | Compiles (theme renderer, installs blocked) |
| Data | Yes | Blocked: raw FSK RX/TX unvalidated |
| Sotto | Yes | Blocked: mic/voice path unvalidated |
| OTA | Yes | Blocked: NOR storage and TX protected |

**Scan feature inclusion does not imply installed scanner modules.**
The shared pack spec declares `surf` and `explore_scan` but the factory
NOR library cannot currently accept their installation. Original-chip
pack plans list these as `modules_pending_install` rather than falsely
marking them as installed. The user can still inspect the pack graph
and see why some services are blocked. This is *not yet feature parity*.

The RDA5807 broadcast-FM feature is a separate physical board capability:
the original-K6 build leaves it hidden until verified, while the normal
FD6818 FM voice receiver remains usable. On FD6818B it remains
build-profile controlled; notably the Data pack already turns native FM
off for flash budget. No unrelated changes were made to FD6818B.

### Build and emulator validation

The same shared-pack resolver produced these independent original-chip
images in `firmware/k6-aura/out-fd6818/profiles/`:

| Shared packs | Linked flash bytes | Headroom |
|---|---:|---:|
| Base | 88,424 | 34,456 |
| Base + Scan + Designer | 106,804 | 16,076 |

Both profiles keep API 23, full Flux UI, NOR writes/formats disabled
and TX blocked. The combined build was emulated for six million Cortex-M0
instructions with chip ID `0x4819`, screen rendering, no CPU fault,
no TX state writes, and no NOR mutations/erase/program commands against
the owner's captured factory NOR image. A `0x4829` mismatch rejected RF
initialization. None of these new pack profiles has been physically
flashed: the orange K6 continues running the previously validated
102,248-byte full-host image. The revised 98,764-byte FM-hidden
candidate is preserved separately for reference but also has not been
flashed. The UV-21 and FD6818B worktrees were not modified.

## Factory resources are a reference, not a permanent dependency

The owner confirmed **both K6 radios will remain on Flux**; neither
radio's exact factory-restoration procedure has been demonstrated, and
it is not a prerequisite for claiming the full available NOR for Flux.
The first two-pass byte-identical 2 MiB external NOR dump and CPS/
calibration exports remain in the private reverse-engineering archive.
There is no requirement to preserve vendor voice-prompt data in sectors
which Flux needs for its own library. The missing original application
page means the earlier MCU dump is not a byte-exact stock firmware image.

The new original FD6818 profile has **opt-in writable KUL2 storage**
controlled by `K6_FD6818_FLUX_STORAGE=1`, with `K6_USER_STORE=1` and
`K6_MEMORY_BANK=1` inherited from the shared Flux pack builder.
It changes NO FD6818B build defaults. The initial original-chip driver
check and TX lockout remain in place, as do protected RF calibration
and fonts. At NOR-driver level, *write, erase and page program* are
restricted to `[0x110000, 0x190000)` (the exact Flux KUL2 library
allocation). Whole-chip erase is unconditionally forbidden, and
Aura's legacy `first_boot_format()` is suppressed. On the first boot
of this compiled storage-enabled firmware, the KUL2 startup initializer
opens the logical directory. If neither directory copy bears the
`KUL2` magic and the directory is invalid, it erases/initializes ONLY
the two 4KiB directory sectors (`0x110000`, `0x111000`), committing
its magic last. Later module installs erase other library sectors on
allocation, deliberately reclaiming their vendor voice resources.
If either directory has `KUL2` magic but fails validation, it refuses
to autoformat and leaves the directory for explicit recovery.

**Verified in emulator:** fresh startup changed exactly the two directory
sectors and printed successful `KUL2 format result=0`; a second boot
made no NOR writes; a corrupted CRC with retained KUL2 magic produced
`KUL2 recovery needed; refusing autoformat` and no writes. Neither
case touched calibration (`0xF000` through the `0x10F000` sector),
fonts or any other vendor sectors. The wrong chip ID was blocked
before radio writes or storage conversion. `tests/test_k6_fd6818_flux_store.py`
replays these transitions against the physical factory NOR dump.

The updated full shared **Base + Scan + Designer** image is 110,900 bytes
(11,980 bytes of MCU application flash left), retains Module API 23,
and supports the KUL2 directory and module writes in the whitelisted
storage range. SURF and Explore binaries are still pending actual
installation and radio testing. This storage-enabled image has
**NOT** been flashed to the orange K6, so no factory resource sector
has been reclaimed on physical hardware yet. The radio still runs
the earlier 102,248-byte full-Flux RX-tested image. VFO/settings
records outside KUL2 are not writable under this first scoped guard;
those are the next map ranges to validate for complete parity.

## Flux KUL2 candidate — attempted physical deploy (not flashed)

Owner authorized deployment of the **110,900-byte** original-FD6818
Base + Scan + Designer storage-enabled image (SHA-256
`8ad75ed37da6cbe96cb33bacad4c3ee0c347ba580bd8e15338d8da993591b020`).
The dedicated locked flasher is `tools/k6_fd6818_flux_store_flash.py`,
which verifies the two-pass MCU/NOR backups, exact application vectors,
109 CRC-framed pages, original orange AIOC identity, KUL2 library write
allowlist `[0x110000,0x190000)`, TX lockout and fresh build receipt.
With no arguments the script is a dry run.

On 2026-12-08 evening local time, first attempt on the correct orange
AIOC `2bbaa2ec` (`/dev/ttyACM2`) returned **no ACK to HELLO**; the
flasher aborted at the first control frame. **Zero application pages
were transmitted.** There is no evidence that any NOR sector or MCU
application page was changed. The radio must first be restarted into
UPDATE mode. A silent AIOC serial device is insufficient proof that
bootloader mode is active. Resume, only when UPDATE is confirmed:

```sh
python3 tools/k6_fd6818_flux_store_flash.py --flash --accept-flux-kul2-conversion
```

The currently running image remains the 102,248-byte full-Flux build
previously validated for LCD and RX. Once the 109-page transfer succeeds,
look for UART `K6 LCD hook registered` **and** `KUL2 format result=0`
(or `KUL2 open=0` if already converted), and check physical screen and
reception. Actual physical NOR readback has not yet been performed.

## LIVE physical deployment: Flux KUL2 first-boot conversion (2026-12-08)

**This supersedes the earlier unflashed checkpoints above.** The owner
again authorized the KUL2-enabled Base+Scan+Designer firmware deployment.
On the orange K6 AIOC 2bbaa2ec `/dev/ttyACM2`, the bootloader returned
successful HELLO and SET-COUNT acknowledgments, followed by **109/109**
application page ACKs for the exact pinned 110,900-byte binary:

`8ad75ed37da6cbe96cb33bacad4c3ee0c347ba580bd8e15338d8da993591b020`

After the END command the physical UART returned an ACK immediately
followed by both `K6 LCD hook registered` and
`K6 FD6818 FLUX KUL2 format result=0 previous=-2`.
This establishes that **the real FD6818 executed the full host and
reported successful first-boot KUL2 directory formatting**. Storage
writes are constrained in the linked firmware to
`[0x110000,0x190000)` and radio TX entry points are disabled.
This does **not** yet establish a physical post-conversion NOR readback
or that all Scan/Designer menus, the two pending scanner modules,
keypad and analog audio operate on this new image. Do not mark those
as physically confirmed merely because the previous Base-only image
worked. External NOR readback remains a recommended additional check.

Sanitized deployment receipt:
`radios/profiles/receipts/k6-fd6818-flux-store-emulated.json`.
Original physical UART data and signed candidate details are in the
private, access-restricted bench folder
`~/radio-backups/k6-orange-v022/firmware-full-20261208-1852/flux-kul2-first-flash/`.
No UV-21 or FD6818B K6 was flashed.
