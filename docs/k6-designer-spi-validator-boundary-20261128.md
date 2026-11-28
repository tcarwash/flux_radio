# Designer validation in an SPI module: verified feasibility and remaining access boundary

**2026-11-28 — offline experiment only. No physical radio access. Sotto out of scope.**

The current experimental Flux K6 firmware has 748 bytes of unused flash
(122,132 / 122,880 B) with native Designer, its read-only unread indicator,
one 976-byte resident shared service and the six API27 mailbox callbacks.
The full Designer VFO must remain functional; no theme, storage or ABI
migration is authorized by this experiment.

## Why the direct renderer move is unsafe

The current SPI module screen API6 supports six 21-character text lines and
a limited 128-pixel-wide waterfall at y=21..50. It does **not** provide an
arbitrary 128x64 pixel render surface, or immutable read-only radio status
snapshots. A generic module therefore cannot replace Designer's native
layout rendering with equivalent results today. The K6T encoded art/data
already resides in SPI; the main MCU flash cost is the native CRC/geometry
parser and themed widget compositor.

We extracted a **portable freestanding C validator** into
`c/k6/mod/k6_theme_parser.c`. It is byte-compatible with the original
Rust `firmware/k6-aura/theme-reader.rs::open()` on tested K6T v6–v9
themes, including CRC, optional meters, custom battery/logo/font/name,
two layer encoding formats, geometry/source uniqueness, source-32/33
v9 fields, and range checks. It uses caller-provided bounded reads and
does not write SPI or modify global state.

`tests/test_k6_theme_c_parser_parity.py` compiles the original Rust parser
and portable C parser as host executables, then compares every returned
metadata field for valid and deterministic malformed/truncated themes.
The tests passed, including the adjusted-length overflow check.
The parser is deliberately independent of the user-library directory.

## Executable SPI-side module POC

`c/k6/mod/designer_spi_inspect.c` compiles as an actual standalone
4,372-byte Cortex-M0 K6M with API6 LCD/keypad and API5 read-only
`fl_read`. It can inspect the four-byte-magic K6T records from either:

- Legacy fixed 16 KiB user-library slots.
- Packed KUL2 with two CRC-validated directory generations and
  non-overlapping sector assignments. If the newest directory is invalid,
  the older valid copy may be used. Malformed directories refuse all reads.

It validates the selected theme using the same C parser, displays
slot, validity, compact flags/layers, and name, and offers Up/Down and
Exit. The module has no TX calls, no SPI program/erase, no implicit
acknowledgment and no access to the host notification shelf. Tests in
`tests/test_k6_designer_spi_inspect.py` use a Cortex-M0 Unicorn module
runtime with modeled SPI flash, real keypad scanning and six-line LCD.
They passed for valid/invalid themes, backup recovery, legacy layout,
overlap rejection, and no writes/TX. A measured module stack watermark
was 1,436 bytes in the valid packed theme run.

**Important: not installable/functional on our current compact
`lean + blowfang-host` image.** Its `mod_fl_read` explicitly refuses
addresses below `0x190000` for ordinary modules, while the packed
KUL2 user bank spans `0x110000..0x18FFFF`. The original module-unit
model covered the broader non-lean API5 address range, so it was not
sufficient evidence of current-firmware bookability. We added a
`flash['read_min']` restriction to the existing emulator helper and
a specific denied-read regression: the module returns -6 and displays
**SPI LIBRARY DENIED**, with no fallback reads or writes.

This permission boundary is **correct and must be retained**: the KUL2
bank is shared with unrelated modules, and will eventually hold
private inbox snapshots. It is not appropriate to expose the entire
bank to every user module or mirror private content into the
unrestricted `0x190000+` SPI region.

## Firmware-size result

An opt-in overlay
`tools/k6_theme_c_parser_probe.py` replaced the Rust parser in an
isolated copied Aura build and linked the C parser natively. After
rebuilding the final portable source, the experimental image was
122,752 B, **620 bytes larger** than the selected 122,132 B baseline
(128 B remaining). Thus the C port provides **no resident flash saving**. This
overlay is for measurement only and is not a normal pack option.
The actual 4.3-KiB SPI module has no added resident flash cost because
it is not currently linked/installed.

## Narrow path to a real offload

The next supported design is a *host-controlled theme read lease*, not a
global `fl_read` permission change. At minimum:

1. Only a user-invoked, authenticated, signed, specific Designer helper
   should obtain a bounded read lease, tied to a validated K6T logical
   object and released on return, cancellation or power-off.
2. The host should supply an immutable versioned manifest (e.g. via
   existing module scratch) with the authorized physical object
   location and length, while independently checking each SPI read's
   address and maximum size. The module must not be able to widen
   the lease or read other KUL2 entries.
3. Preserve the normal font, mode fields, stacked 128x64 VFO renderer,
   current K6T layout and fault fallback, and ensure no SPI read
   during unsafe TX, ISR or cable activity.
4. Prove the authenticated module load, lease denial, scope escape,
   current Designer FPS/stack, module swaps, and serial/cable
   recovery against the **compiled actual Flux host**, not just a
   synthetic API5 mock. Only then remove resident parsing logic and
   measure whether the host-side lease code is smaller.

The existing API28–31 tail is used by separate Sotto work; **do not
renumber or repurpose those slots.** This POC changes no Sotto files,
no packet-bus API, no production firmware flag and no physical flash.

All code stays out of the standard firmware and Catalog until the host
can securely supply theme bytes and we have achieved real flash saving.

## Additional regression and packaging outcome

A wider direct emulator, K6T package, themed-meter, and existing I2S module
suite passed **61/61 tests**, in addition to **157 passed, 4 skipped**
shared-services/API27 compatibility tests. The final concrete K6M module,
including explicit compact-host read refusal, is **4,372 bytes**. No
installer, production pack, or physical radio was touched.

The wider sweep also exposed a pre-existing Catalog editor validator bug:
`custom-11-0000000000000000-0030` (meter style 3 without its required
14-byte pair of glyph rows) was accepted. `tools/k6_feature_packs.py`
now rejects that malformed form before packaging, and the already-existing
`test_theme_meter.py` negative test passes. Built-in theme presets remain
unchanged.

Machine-readable benchmark metadata is stored in
`docs/evidence/k6-designer-spi-validator-boundary-20261128.json`.
