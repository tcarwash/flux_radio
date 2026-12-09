# System SPI storage and post-capture code placement — 2026-12-09

The system bank remains at `0x19c000..0x200000` (exclusive), 400 KiB,
separate from 512 KiB KUL2 user storage, ten received-card sectors and the
reserved 8 KiB gap. Offline inspection of the 2 MiB pre-SURF-restoration
FD6818B backup (SHA256 `d6699a6e867e83a6b3699fc6f757b8e2177f73cd853de22723cf15e28ba5f957`)
found KSD1 build `31b957433e21a993` with pages 18 (1596 B), 19 (2668 B),
20 (1224 B). Three sectors have programmed bytes, 97 are erased. This is
backup evidence, not a fresh radio read or validation of the old pages'
execution. Existing pages and directory are bound to a different build;
never reuse them as a matching new system bundle. No user storage migration
or radio write performed.

## First placement experiment: page 21

Current API34 frame is 2692 B, consisting of a 2048 B DMA ring followed by
512 B of complex samples, 4 B sample rate and 128 B of levels. The module
places the frame at the top of its scratch area, below the 1040 B LCD
callback stack reserve. After capture releases DMA/TIM17, the ring is dead
until the next capture. Compile the **existing** FFT and level conversion
source in a pure `K6_SCAN_LEVELS_ONLY` translation, with K6S page table 21.
No new algorithm, no MCU dependencies, no .bss or import from the firmware
ELF. Link at the real arena end minus reserve minus frame length plus 16.
For the guarded combined Inbox build this is ring base `0x20003770`,
code table `0x20003780`, firmware ID `cdfc02a3a9a3105e`.

| Ring placement | Bytes |
|---|---:|
| Retired DMA ring | 2048 |
| Code, table, constants | 1144 |
| K6S header, build ID, tag | 32 |
| Total envelope | 1176 |
| Spare | 872 |

`python3 tools/k6_scan_fft_page.py <linked-elf> <research-page.k6s>` builds
an offline CRC envelope using the actual linked arena and identity; not an
installable catalog artifact. The old `ks_load`/`ks_validate` implementation
verifies directory, bounds, exact destination, build identity and page table;
CRC in cable-only builds detects corruption but is **not authentication**.
Keyed page validation is possible with the existing keyed tag checker, but
signed system installation is not implemented by this checkpoint.

22 focused tests passed, including actual Thumb execution from the modeled
retired ring through the existing production C page validator, bit-exact
comparison to native FFT/level computation for six amplitude ranges,
canaries around the frame, unchanged sample rate, refusal of corrupted,
missing, wrong-build or wrong-address pages, and no execution without a
modeled retired-DMA guard. The test harness supplies that guard; it does not
establish physical DMA ownership, interrupt safety or throughput. The real
runtime remains resident; this change does not save measured MCU flash yet.

## Next decision

Measure the net size of a common loader/dispatch path before promoting any
page, including SPI read latency per IQ frame, exact DMA lease, fixed arena
placement and callback stack margin. If individual pages are too small to
pay for loader overhead, amortize the common loader across larger mutually
exclusive foreground components (UI/settings/Designer and Scan phases).
Keep the SPI transport, recovery, RF/timer ownership, module verifier, and
persistent state resident. The old KSD1 installer stages and activates the
entire bank, not a single append; require a complete matching system bundle,
registered page IDs/entry counts and safe recovery before provisioning.
No new system page is catalog admitted; no release or UV21 gate changed.
