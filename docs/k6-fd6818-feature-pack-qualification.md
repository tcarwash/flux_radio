# Original FD6818 K6: physical feature-pack qualification

Radio: orange-screen original FD6818 / KD32F328, RF chip register `0x4819`.
Experimental Flux firmware image SHA-256
`8ad75ed37da6cbe96cb33bacad4c3ee0c347ba580bd8e15338d8da993591b020`
(110,900 bytes, shared **Base + Scan + Designer** profile). The owner
confirmed the Flux UI and normal FM voice reception on physical radio.
The project uses one Flux pack manifest for both FD6818 and FD6818B;
chip-specific hardware gates are in `config/k6-hardware-pack-support.json`.

## Direct hardware evidence

- Original-K6 AIOC `2bbaa2ec` resolves to `/dev/ttyACM2` at test time;
  production K6 AIOC `e6af84bd` was not touched.
- Full 2,097,152-byte SPI flash was read after the first boot's KUL2
  conversion and compared against the two-pass stock dump. **Only**
  `0x110000` and `0x111000` had changed; factory calibration at
  `0x00f000..0x010000` and all non-library bytes matched exactly.
- Cable firmware responded with **protocol 5**, 32 library slots, a
  11,776-byte arena, module API level **23**, and `scanner=true`,
  `designer=true`, `module_loader=true`. Its capability record advertised
  `fsk_rx=false`, `sotto=false`, `ota=false`.
- Built production-shared C sources `surf.c` and `explore_scan.c` using
  the standard slot-independent module-bundle builder (Cortex-M0 ROPI).
  `SURF` API16 installed into slot **0** (9,108-byte image) and
  `EXPLORE` API21 into slot **1** (3,522-byte image). Cable-only CRC32
  protection was used; the loader reported K6 library placement success.
  Automatic slot allocation and **byte-for-byte payload readback passed**.
- A named, valid K6T8 Designer theme `Flux Test` installed into slot
  **16**, with byte-for-byte readback and `DISP > THEME` name
  registration confirmed by the installer.
- The cable session was ended to **reboot the radio**; both modules and
  the theme were re-enumerated and their payloads verified byte-for-byte
  on a fresh cable session. All three entries remained in the KUL2
  directory with the same slot positions and contents.
- **After all three installations**, the complete physical 2 MiB NOR
  was read back again (`df08a3d7ee7d427d1bb7adbed63efb4a3fdf0f62994636f528c9b971b58f5aa3`).
  Compared with the original factory dump, only seven 4 KiB sectors
  changed: `0x110000`, `0x111000`, `0x112000`, `0x113000`,
  `0x114000`, `0x115000`, and `0x116000`.
  **Every byte outside the Flux KUL2 region remained identical to stock,**
  including calibration. This proves that the physical module installer
  respects the original-FD6818 NOR write allowlist.

## What is not yet proved

This establishes that **Base, Scan and Designer services and storage
integration work on original FD6818 hardware**; it does *not* establish
complete device parity. Still unverified:

- Pressing/opening SURF and Explore Scan on the actual LCD, sweeping
  the receiver, audio while scanning, and keypad/exit behavior.
- Selecting the `Flux Test` theme and verifying its rendered layout.
- The Data pack's hardware FSK receive/transmit, Sotto mic/audio path,
  OTA module upload, and all TX behavior. These remain disabled by
  hardware capability gates. Transmitter remains off in firmware.
- The non-rebooting `k6_live.py` control/status protocol did **not**
  respond on this experimental image; conventional cable API works.

A prospective `fully supported` original-FD6818 target should not
silently claim these tests passed. The actual modules were installed
without enabling any transmit mode. The owner can check SURF,
EXPLORE and `DISP > THEME > Flux Test` directly on the handheld.

Evidence locations: sanitized
`radios/profiles/receipts/k6-fd6818-feature-packs-physical.json`;
complete private NOR captures, compiled module bundles and serial
session records in
`~/radio-backups/k6-orange-v022/firmware-full-20261208-1852/physical-qualification/`.

Re-run physical read-only pack persistence qualification:

```sh
python3 tools/k6_fd6818_qualify_packs.py
```

This reboots the radio only by closing the normal cable session; it
never sends module installs, erases, programs NOR or keys TX.

## Data pack research — original FD6818 RX-only candidate

The owner's physical SURF test displayed normally. EXPLORE started
identifying repeaters immediately, confirming the scan module's hardware
runtime beyond its installation and reboot persistence. EXPLORE has a
candidate-list mode: **MENU** switches into and out of the list;
**UP/DOWN** select other candidates, **A** temporarily listens,
**B** hands the selected frequency to VFO B, `*` ignores/unignores
it, and `#` changes scan band. The compact EXPLORE build does *not*
define `K6_EXPLORE_ENABLE_TABLE_SAVE`, so key `5` currently reports
save unavailable rather than writing a permanent repeater entry.
The installed SURF is classic RSSI-based SURF, not SURF-IQ.

With Data prioritized over Sotto and OTA, the existing original-chip
`fd6818.rs` hardware RX FIFO functions were exposed through the
shared Flux API-23 callbacks under `k6_fd6818_data_rx` and
`K6_FD6818_RX_ONLY_DATA=1`. Its one-frame FIFO primitive receives
**eight 16-bit words / 16 bytes** at the original driver's FSK rate.
The normal Data pack remains shared in `config/k6-feature-packs.json`.
The original-FD6818 capability matrix permits an experimental RX-only
Data build; **TX, Card Link and PXK6 writes remain unsupported**.
The Card Link binary requires the separately gated configured-FSK
API 24 and is correctly excluded from the original-chip install plan.
The original-FD6818 TX entry points remain hard-disabled even when
Data RX is compiled.

`python3 tools/flux.py build --target k6-fd6818 scan designer data`
compiles Base + Scan + Designer + Data RX-only in **114,340 bytes** with
**8,540 bytes headroom**, module ABI level 23. Image SHA-256:
`1645556fb2a7134fedd06bcab22fe7ec7e91e2fdd59881ef452d5da9cff4d9af`.
The compiled image booted for six million CPU instructions on the
original FD6818 emulator against the *physical installed* KUL2 flash
readback. It opened the existing KUL2 directory without changing a
single NOR sector, activating TX or faulting; wrong-chip ID `0x4829`
was rejected before touching RF registers. The shared RX-only
diagnostic `c/k6/mod/rffskrx.c` now accepts either K6 RF chip ID;
its compiled module has API 10 and keys no transmitter.

**This candidate is compiled and emulated, NOT physically flashed or
RF-validated.** It will not claim Data support on original FD6818
until a real FSK RX frame is measured on hardware, alongside existing
SURF/EXPLORE/Designer regression checks. Exact-image bootloader
flasher `tools/k6_fd6818_data_rx_flash.py` requires
`--flash --accept-fd6818-rx-only-data` and refuses an active radio.
The orange K6 still runs the earlier physically validated firmware,
and its installed KUL2 modules have not been touched.

### Automated serial UPDATE for original K6

The stock K6 bootloader listens for a short UART handshake immediately
following software reset. Standard Flux `tools/k6_install.py` already
uses `CMD_END` to reset a running application and
`tools/k6_update.py::catch_window` to capture the bootloader, avoiding
manual power-off/side-keys. The new pinned original-FD6818 RX Data
flasher supports `--serial-update` to use this same path, but first
requires a live cable session with protocol 5, 32 slots and API 23,
Scan/Designer capabilities. Installed slots 0, 1, 16 were independently
read back in the prior physical qualification. The updater deliberately
avoids a redundant library read at the last moment, since it can trigger
an AIOC fast-baud termios error on this host. Missing/mismatched host capabilities stop the update before reset;
a missed UPDATE window refuses all firmware pages. The underlying
112-page flasher retains exact SHA256, chip AIOC identity, factory
backups, flash/NOR limits and TX-disabled image checks.

### Physical serial UPDATE and Data RX installation result

**This supersedes the earlier Data "not physically flashed" checkpoint.**
On the original orange K6 AIOC `2bbaa2ec`, the active Flux cable
session accepted `CMD_END` and the stock bootloader returned its CRC-valid
0x42 UPDATE handshake **without manual power-cycling**.
The original research flasher inadvertently delayed after that handshake;
its next control request received no response and **no pages were sent**.
The corrected updater can skip this unnecessary idle delay only after
positive bootloader handshake. The bootloader remained in UPDATE; the
pinned flasher then sent and received ACKs for **all 112/112 1 KiB
application pages** plus HELLO, COUNT and END.
The hardware's post-END UART printed:

```text
K6 LCD hook registered
K6 FD6818 FLUX KUL2 open=0 (zero means existing)
```

The new **114,340-byte** Base+Scan+Designer+RX-Data image is now on the
physical radio. No NOR formatting was repeated. Fresh cable capability
query: `module_loader=true`, `scanner=true`, `designer=true`,
`fsk_rx=true`, `sotto=false`, `ota=false`, module API 23; TX remains
locked off in firmware. The shared API-10 `RF FSK RX` diagnostic module
was compiled for both chip IDs, installed into **slot 2** with verified
payload of **1,520 bytes** and no TX operations.

**This is not yet a successfully received FSK packet.** The next RF
validation needs a known FSK test signal while the orange FD6818 runs
`RF FSK RX`. Its receipt and original UART are kept privately under
`~/radio-backups/k6-orange-v022/firmware-full-20261208-1852/`.
Physical screen and FM RX following this *specific* firmware revision
are still to be checked, as is repeat-launch execution of the FSK
module. The other K6 and UV21 were not flashed.
