# K6 linked-size recovery — 2026-12-09

Preserve the full Flux experience; size must not be solved by dropping Designer,
Data, Scan, live install/control or PWM notification behavior. This checkpoint
restores previously proven size reductions as an explicitly opt-in research
profile. Normal builds and their default flags are unchanged. An exact named
profile now passes artifact and receipt inspection; physical release and writes
remain blocked pending independent firmware attestation and radio acceptance.

## Recovered reductions

- `K6_C_LTO=2`: C-only whole-program LLVM LTO; retain the assembly-called
  `km_run` symbol, no Rust linker-plugin LTO. Default 0; thin LTO is option 1.
- `K6_COMPACT_UI=1`: reuse the existing transparent bitmap fonts, compact
  text drawing, glyph/page compositor and supported UI formatting paths.
  Requires existing ASCII font subset, not arbitrary full Unicode.
- `K6_RASTER_PACKBITS=1`: shared page renderer for default and stored boot
  logos and lossless built-in bitmap compression. Original built-in asset
  1,024 bytes becomes 340 bytes; decoder uses a 128-byte row.
  Requires compact UI and raster boot. No change to stored theme/logo format.

Late overlay function runs before first link and after branding regeneration.
Refuse a previously generated Aura source tree rather than silently mixing
non-reversible transforms. No automatic resets. Keep this separate from the
original FD6818 preservation profile and existing four-pack artifacts.

## Measured links, not released firmware

All builds used the isolated lab worktree from the prior link checkpoint,
with protected RAM0 stack, KUL2, live serial/remote UI and Scan DSP. The
four-pack additionally enabled Designer and FSK/Data (including configurable
FSK), using the existing Data pack's no-native-FM setting. No Inbox/PWM in
these measurements: native Inbox restoration and its TIM17 coexistence with
IQ are still outstanding. The link limit is 122,368 B (512 B reserve).

| Profile | Flash used | Over release ceiling | Main stack reservation | Module arena |
|---|---:|---:|---:|---:|
| Guarded Base + Scan, before reductions | 130,956 | 8,588 | — | 11,776 |
| Optimized Base + Scan | 124,404 | 2,036 | 6,672 | 11,776 |
| Optimized Base + Designer + Scan + Data | 132,972 | 10,604 | 6,288 | 11,776 |
| Same four-pack + experimental channel/settings system pages | 132,976 | 10,608 | 6,288 | 11,776 |

The Base+Scan optimization saves 6,552 bytes. The four-pack adds 8,568 bytes
relative to that profile; this is a combined link delta, not a direct per-pack
size attribution. All three optimized links passed the existing protected-RAM
layout audit: RAM0 used 3,560 B, 280 B unused; stack sizes are static reservation,
not physical high-water measurements. All exceeded the flash gate. No installable
candidate was produced and no radio contacted.

Channel/settings pages shrink the two renderer symbols by about 1,324 B, but
page loader, dispatch and installer overhead erase this benefit in the combined
profile (+4 B). The lab-only change accepting RAM0 stack for channel-page build
was not committed. Do not promote the external pages simply for size savings.

Logs: `/tmp/flux-base-scan-compact-link.log`, `/tmp/flux-fourpack-scan-link.log`,
`/tmp/flux-fourpack-scan-pages-link.log`. Four-pack ELF snapshots in `/tmp/flux-fourpack-scan-compact.elf`
and `/tmp/flux-fourpack-scan-pages.elf` for further symbol attribution.

## Validation and remaining work

47 focused tests pass, including actual Rust compact renderer and optimized
renderer pixel/cursor parity against embedded-graphics with four fonts, ASCII
characters, multiple geometries/inks, newlines and non-ASCII fallback; glyph
page and raster model parity; real formatter tests; theme/Designer source and
native theme package regressions; fail-closed size profile gates. This does
not establish on-radio LCD, runtime latency or stack high-water parity.

The four-pack budget needs structural work, not merely another small compiler
flag. Largest symbols include foreground key/UI dispatch, module rendering,
theme reader, resident Scan and its IQ acquisition. Next isolate per-service
linked costs and look at shared host rendering and code placement; preserve
existing functions and ABI. Restore native Inbox/PWM and timer ownership
explicitly.

## Release decision (2026-12-10)

The earlier requirement to keep Data enabled is superseded by the user's
approval to use a three-pack release baseline. The four-pack was measured
again with the Inbox/PWM, live serial, remote UI, Scan and Designer services,
and channel/settings/theme pages enabled. It was still 122,624 B, 256 B over
the 122,368 B release ceiling, after disabling the Scan FFT/SURF pages, FSK
configuration UI, legacy Aura/Cable host handshakes, native FM, OTA and Sotto.

Build-only size experiments did not recover the remaining space:

| Variant | Flash | Change vs. four-pack |
|---|---:|---:|
| Raster PackBits on, size level z, identical code folding | 122,624 B | baseline |
| Raster boot off | 123,616 B | +992 B |
| PackBits off | 123,568 B | +944 B |
| Identical code folding all | 122,624 B | 0 B |
| Size level s | 127,600 B | +4,976 B |
| LLVM inline threshold 0 | 122,628 B | +4 B |

The selected candidate keeps Base + Scan + Designer and disables the Data FSK
receiver. It is 120,444 B, leaving 1,924 B below the release ceiling. The
normal builder emitted `/tmp/flux-threepack-no-data-legacy-trim/flux-fd6818b.bin`
on `tyler-ldesktop`; SHA-256:
`98448aa823ab6e6513c5a31c6ee2a525d0cb75590b4220ec3bf0c73b02e48d4d`.

The measured build used `K6_NATIVE_INBOX=1`, `K6_INBOX_TIM17_PWM=1`,
`K6_LIVE_SERIAL=1`, `K6_REMOTE_UI=1`, `K6_SCAN_DSP=1`,
`K6_SCAN_SERVICE=1`, `K6_FSK_RX_SERVICE=0`, `K6_CONFIG_FSK=0`,
`K6_DESIGNER_SERVICE=1`, `K6_LEGACY_HOST_RUNTIME=0`,
`K6_SCAN_FFT_PAGE=0`, `K6_SURF_DRAW_PAGE=0`, `K6_THEME_PAGE=1`,
`K6_CHANNEL_PAGE=1`, `K6_SETTINGS_PAGE=1`, `K6_USER_STORE=1`,
`K6_MEMORY_BANK=1`, `K6_SYSTEM_INSTALL=1`, `K6_NATIVE_FM=0`,
`K6_OTA_SERVICE=0`, `K6_SOTTO_SERVICE=0`, `K6_C_LTO=2`,
`K6_PLUGIN_LTO=1`, `K6_FONT_SUBSET=1`, `K6_RASTER_BOOT=1`,
`K6_COMPACT_UI=1`, and `K6_RASTER_PACKBITS=1`. Rust used
`opt-level=z`, linker-plugin LTO and `--icf=safe`, with the prepared
`/tmp/flux_aeabi_mem_shim_lto.o`. Reset the generated Aura checkout to pinned
revision `c3aeb17` before rebuilding; the builder refuses mixed overlays.
This profile retains Inbox/TIM17 PWM, live serial and remote UI, channel,
settings and theme pages, and Scan/Designer services. It also retains the
ancillary cuts listed above, including native FM, OTA, Sotto, Scan FFT/SURF
pages, FSK configuration, and legacy host handshakes.

The first three-pack candidate above was a build-only artifact. The named
release profile below is the rebuilt and staged result.

## Named three-pack profile and original K6 preflight (2026-12-10)

The reproducible profile is
`fd6818b-threepack-release-20261210`. Build it with:

```sh
python3 tools/k6.py build base scan designer --no-iq \
  --size-profile fd6818b-threepack-release-20261210 \
  --output /tmp/flux-threepack-release-20261210
```

The clean pinned build is **121,516 B**, 852 B under the 122,368 B release
ceiling. Its firmware SHA-256 is
`349f42c8f600b03ed8fee60b251e68acf4b7cf6b2dd6d9a2034efefd81319a80`.
It stages Base + Scan + Designer, SURF (module API 16), Explore Scan (API 21),
and build-bound channel/settings pages. The tracked
`c/k6/k6_aeabi_mem_lto_shim.c` replaces the removed archive memory helpers
for linker-plugin LTO; it must be compiled as a native ARM object, not LLVM
bitcode.

Profile-aware receipt verification is implemented. `tools/k6.py inspect`
reports verified artifacts, while correctly leaving `install_ready` false.
The focused receipt, pack, and profile suite passes: 14 tests.

The stable AIOC serial `e6af84bd` maps to `/dev/ttyACM1` and is the
FD6818B reference cable recorded in the K6 restoration notes. Read-only
preflight returned expected build ID `c324dcbe1594b8c2`, while the radio
currently reports `773cac6cbea9e419`; its current capabilities also lack
`theme-renderer`. Module API ceiling is 25 and neither staged module exceeds
it. Preflight ended the cable session and restarted the radio.

**No firmware was flashed.** The host receipt is not radio attestation, and
the official write path still refuses installation until an independent
firmware verifier exists. The three-pack now meets the flash-size target, but
physical firmware, UI, and RF acceptance remain pending.

## Live-v2 dispatch regression and research-page recovery (2026-12-10)

The 121,516 B candidate above is **superseded; do not flash**.
The archived ELF reproduces that binary byte-for-byte via llvm-objcopy.
However, actual compiled-image emulation reproduced a live-v2 MODULE_CAPS
timeout after live-v1 CAPS successfully advertised the feature. The early
legacy-disable cfg attached to the subsequently inserted live arms rather
than the Aura arm. Corrected apply-live-serial.py to preserve the arm's
attribute, and added a build-time generated dispatcher audit and five tests.
Both legacy dispatchers are now excluded; both live dispatchers are retained.

The clean corrected named three-pack links at 123,928 B (1,560 B over
release ceiling), and the builder refuses binary emission. ELF archived
at /tmp/flux-threepack-live-v2-oversize-20261210.elf. This also exceeds
the physical application limit by 1,048 B.

Using the same named environment for a research-only link, with
K6_SCAN_FFT_PAGE=1 and K6_SURF_DRAW_PAGE=1, recovers 2,428 B:
**121,500 B**, 868 B under the release ceiling. The explicit FFT research
gate still prevents firmware emission. The corrected dispatcher source
passed the new audit. The RAM0 audit reports 3,564 B used, 276 B free,
11,776 B arena and 5,372 B static main-stack reservation.

Research ELF: /tmp/flux-threepack-live-v2-page-research-20261210/threepack.elf
Build ID: 9f66fd8587be97c9
Research bank: /tmp/flux-threepack-live-v2-research-bank-20261210
Bank SHA-256: 72ae627112b4b22c97eeaa6d5824d182938233eda7b66d6caad5fbecfef8a554
Pages 18/20/21/22/23 are 1596/1252/1176/2416/3624 B respectively
(10,064 B total envelopes). Bank and receipt explicitly research-only.
No change to the named release profile, existing page placement/lease gates,
or physical write/attestation gate.

44 focused tests pass, one skipped (extended settings parity does not apply
to legacy scalar page). This includes the linked bank in the emulated
Cortex-M0 page loader, existing Scan FFT/SURF page tests, dispatcher audit,
and receipt/pack/profile tests. The obsolete foreground gate test now
checks the actual channel/settings requirement and still asserts that the
generic pack builder refuses research admission.

Remaining blockers: the corrected firmware's live-v2 runtime still requires
integrated execution testing, and the current pack preflight/provisioning
and system-bank installer use the legacy cable session which this profile
removes. Live transport must support an explicitly validated system-page
provisioning workflow or a compact maintenance path must be retained and
remeasured. No independent hardware attestation exists. Physical SPI latency,
stack high-water and full RF/UI acceptance remain unverified. No radio
contact or write in this checkpoint.

## Integrated live-v2 qualification and provisioning guard (2026-12-10)

The exact 121,500-byte research ELF and matching SHA-256-checked system bank
now boot together in the Cortex-M0 emulator. The test converts the ELF only
into a temporary emulator fixture, seeds a simulated KUL2 user library and
system bank, and checks the real serial client against the compiled code.
Live-v2 reports build 9f66fd8587be97c9, scanner, Designer, module loader,
cable-only, API ceiling 34; FSK RX, OTA and Sotto disabled. Live status is
not transmitting, the LCD screenshot is 1,024 bytes, and the complete SPI
contents are unchanged during the test. Reported identity is not hardware
attestation, and the named profile's admitted module ceiling remains 24.

Added explicit `k6.py preflight PACK --port PORT --transport live` support.
It does not enter or end the legacy cable session. No implicit fallback;
legacy cable remains the default for compatibility with installed firmware.
The real live client and compatibility report pass against the emulator;
only the artifact plan and serial opener are substituted because this ELF
is research-only and has no release lockfile. Install readiness remains false.

Audit found the explicit pack/starter provisioning path called the
artifact verifier with attestation disabled. A named-profile refusal now
lives in their shared `provision_artifacts` function, before serial access;
inspection and read-only preflight remain allowed. This intentionally does
not change provisioning policy for existing unnamed profiles. Tests cover
all four pack actions, including preview, and the shared artifact gate.
22 focused tests passed, seven optional other-image emulator cases skipped.

Still outstanding: safe system-bank installation for registered nonzero
arena page placements over a bounded maintenance/live transport, interrupted
transaction recovery, full module/UI/Scan execution, and physical acceptance.
No hardware was contacted, no release binary emitted, no flash performed.

## Five-page provisioning core, offline prototype (2026-12-10)

Added c/k6/system_provision_research.{c,h}, a transport-independent transaction
for the exact five-page protected Scan + Designer registry. It is not linked
into the firmware, has no serial opcode, and cannot be invoked on a radio.
The transaction binds build ID and arena at begin; checks the expected
page ID, function count, placement, capacity, build and CRC before writing;
erases the directory first and payload sectors on demand; programs within
NOR page boundaries; checks each programmed chunk; and publishes the
directory magic only after all five pages have been verified. A failed I/O
poisons the transaction. Restart begins at the directory, not a stale offset.
An interrupted upgrade can leave the bank unavailable until reprovisioned;
this is fail-closed activation, not an atomic old-bank rollback scheme.

The actual execution-address validator now shares a core with a separate
provisioning-only logical-origin validator. The runtime loader still checks
the actual destination address. The staging buffer can therefore be at the
bottom of the arena rather than overlapping the live dispatcher stack at the
FFT or wide SURF execution address. No execution from staging is allowed.
Before live integration, require exclusive ownership, bounded transfer and
physical PTT/power-off handling, and prove caller-selected placement is fixed
to the registered profile. The prototype assumes the exclusive flash lease.

Actual C tests use simulated NOR (not physical flash) and the real CRC
implementation. They reproduce the exact prior linked bank byte-for-byte,
reject wrong IDs/order, addresses, counts, capacity, build and CRC without
writes, refuse early finish and duplicate pages, and inject refused and
half-completed mutations at every erase/program operation. Reprovisioning
after every tested interruption yields the expected bank; a visible valid
directory is never mixed. Existing runtime Thumb loader tests also pass.

Standalone Cortex-M0 -Oz object text+rodata measurements: 774 B transaction,
+40 B shared validator (672 -> 712 B), total incremental estimate 814 B.
The existing 868 B research headroom would leave just 54 B before dispatch,
stack/ownership checks, alignment or linker effects. No integrated link was
performed. Need further space or a smaller transport/core implementation;
do not count this as a fitting release. Regression suite: 60 passed, one
legacy-settings-only case skipped. Physical installation gate unchanged.

## Shared settings and live system provisioning (2026-12-10)

The exact five-page research environment with K6_SHARED_SETTINGS,
K6_SETTINGS_FIELD_TABLE, K6_SHARED_EDITORS and K6_SHARED_SETTINGS_VIEW all
set to 1 links at 119224 B (3144 B release headroom). Build cc56456f8377a595,
matching bank 9657bd239118ffc28d64a7d99cdce50af2ee82468f979d2ec7d0de3fa35bc137.
The native editor test fixture retained only an integer pointer to a ctypes
allocation; capturing its backing buffer fixed a reproducible host crash.
Combined regression against the shared settings link: 116 passed, 7 skipped.

K6_LIVE_SYSTEM_RESEARCH=1 adds the C research transaction and an exclusive
live-v2 session to this exact five-page profile. The builder requires the
FFT research gate (no installable image) and the pack builder rejects the
research flag. No physical host writer is exposed. The first integrated
link is 120920 B (1448 B headroom), build 5365e49d8905d9d6. Actual UART,
Rust dispatch, C installer and emulated NOR produced the reference bank
byte-for-byte from an erased bank; wrong build and early activation refused.

The subsequent checked-SPI build adds bounded SPI transfers, bounded ready
polls, chip-select cleanup, and scopes the NOR callback pointer to each
synchronous transaction operation. Link: 121276 B (1092 B headroom).
ELF: /tmp/flux-threepack-checked-provision-20261210/threepack.elf
Build: 56e4335b0d1e2875
Bank: /tmp/flux-threepack-checked-provision-bank-20261210
SHA256: 133690e559dc2c67b04914121c9a4697ff00665bf48fb91c8ec9b1f50518d207
Arena base 0x200017d4, 11776 B; RAM0 used 3444 B/free 396 B; static stack
reservation 5364 B. Extended settings page 1628 B, within 2048 B lease.
The full simulated serial provisioning test passed on this exact new link,
including wrong build, early finish, host disconnect, stale commit, bad
chunk offset, fresh-session recovery, bank byte equality, preservation of
other SPI contents and post-install live status/screenshot. Separate
regressions: 117 passed, 7 optional other-image cases skipped; provisioning
case 1 passed. git diff --check passed.

Remaining release blockers: no physical host provisioning client, no
physical NOR timing/power/PTT or stack high-water verification, no independent
firmware attestation, legacy-dependent packed user restore and catalog
workflow, no release admission for these pages. The directory is inactive
on interrupted installation until restarted; no old-bank rollback guarantee.
Checked transfers are bounded individually, not a proven hardware shutdown
latency. No physical radio contact, flash or release binary. All source
changes remain uncommitted in the research worktree.

## Live catalog and preserved storage planning (2026-12-10)

The existing live ordinary-module mutation path handles a 7168-byte envelope
maximum on this research profile. The prior catalog's actual SURF code is
9620 B, 9668 B after the stable identity marker and envelope; EXPLORE Scan
is 3474 B, 3522 B wrapped. SURF fits the 11776 B arena as an envelope but not
the live staging lease. Do not relax the 4096 B stack guard to make it fit.
Typed theme writes and full packed recovery still rely on legacy cable code.
The earlier pack's firmware.bin is superseded and remains inadmissible.

Added tools/k6_live_catalog_plan.py: offline-only merge of validated catalog
module and theme bytes into a compact KUL2 proposal. Stable identity and
actual directory occupancy determine slots; unrelated, reserved, opaque,
and all-FF occupied objects are retained byte-for-byte. Existing differing
versions and ambiguous IDs are refused rather than replaced; insufficient
capacity is detected offline. New module envelope serials are placeholders
for the offline proposal, not live replay-safe serials. Report explicitly
marks research-only, not admitted, and physical writes forbidden. The
planner does not open a serial device. It reads only catalog artifacts, not
an installable firmware from the superseded pack.

23 catalog, KUL2 and pack tests passed, including actual SURF, EXPLORE and
theme artifacts. Additional compiled emulator test against build
56e4335b0d1e2875 passed: real live client installed the exact 3522-byte
EXPLORE envelope with a fresh replay serial and verified its readback.
Unrelated user objects and all SPI bytes outside KUL2 were unchanged; TX
remained idle. No claims about execution/RF parity or real radio writes.

Next: evaluate a bounded, non-executing staged path for larger catalog
objects and typed themes, plus backup/recovery using the existing journal.
Full-bank restore, preserving logical objects while activating directories
last, needs independent validation; do not enable named pack provisioning.
No firmware source changes or new link in this pass; 121276 B research link
and 1092 B flash headroom remain the baseline. No physical radio contacted.

## Corrected resident Scan catalog (2026-12-10)

The preceding large-module blocker was an artifact-selection mistake:
`surf.c` is the standalone legacy frontend (API16, 9620 B), but the exact
research ELF already includes `k6_scan_surf_main`, the shared EXPLORE engine,
and the SPI-backed SURF drawing and FFT pages. The actual API34 frontend
`surf_scan.c` compiles to 3492 B, or 3540 B with stable identity/envelope;
EXPLORE remains 3474/3522 B, API21. Both fit the existing 7168 B live stage
without reducing the stack guard or creating a large-object writer.

`build_catalog_modules` now supports explicit resident selection while
retaining legacy source selection/default API24 for old packs. A dedicated
`tools/k6_resident_catalog_research.py` builds only a research catalog after
checking the matching five-page receipt, actual ELF identity and symbols,
and byte-exact reconstructed bank. It binds the catalog to ELF and bank
SHA256, uses stable module IDs and records actual source/API provenance.
No pack.lock.json, firmware.bin, install command, or release admission is
created. Old named size profile receipts remain unchanged; the new API34
catalog is not accepted on a mismatched build. Source hashes and ELF symbol
checks are not independent attestation.

Artifacts: /tmp/flux-threepack-resident-catalog-20261210
Build: 56e4335b0d1e2875; firmware still 121276 B, 1092 B release headroom.
SURF SHA256 e00ab644bc4602c414f9d4194367cc5911f5436a2d727f9ff42de80fe4e40869.
25 catalog, pack and resident SURF regressions passed. Exact compiled
firmware emulator installed both actual catalog envelopes with live readback,
preserved unrelated user objects and SPI outside KUL2, and launched SURF
with API34. EXIT returned normally (result 1), module code 3516 B including
identity, scratch 7196 B, wideband stack watermark 3876 B free. TX idle.
No firmware change or physical radio contact. Typed theme installation,
full user bank recovery and physical/independent qualification remain open.

Additional IQ transition qualification: opt-in K6_SIM_SURF_ZOOM=1 reached
close-in IQ after three zoom presses and returned normally, but reported
`iq f=0 l=13 r=11000 z=1 q=0` (no valid frames). Retried with the measured
5.71 MHz DMA model rather than 85.8 kHz; same result. Do not claim integrated
IQ capture or physical RF parity. Next isolate the mod_scan_iq return
codes and whether the DMA/FFT lease or the board model refuses capture.
Isolated API holes, FFT page and catalog/profile regressions: 20 passed
(after updating a stale invalid-profile error-string expectation; refusal
still exits 2). The optional full-board IQ regression remains failing
intentionally until the cause is fixed. Wideband installation/launch remains
verified. No physical radio contacted, no release artifact produced.

## Full-board IQ and bounded live Designer theme (2026-12-10)

The previous IQ failure was an emulator fault: the original compiled
firmware made 29 acquisition calls, all returned -1, and DMA transferred
zero samples. The board routed DMA reads but not writes to its opt-in
model; after fixing that, fractional CPI exposed range(float) in the
DMA transfer loop. Both repaired without changing firmware. 21 focused
DMA/FFT tests passed (including real Thumb MMIO and fractional phase),
and exact compiled build 56e4335b0d1e2875 passed its full-board zoom/IQ
test with nonzero valid IQ frames and a normal return (90.90 s).
This models the sample clock and digital path, not analog RF fidelity.

Added research-only typed theme upload to the existing live system
provisioning lease: begin 0x8c with explicit ordinary slot and exact
build ID, same 0x89 data chunks and 0x8a final commit. Limit 1024 bytes.
Data at arena +4096 stays disjoint from the validated parser page and
the stack guard; the RAM-source parser requires at least 4096 bytes
between data end and current SP. Reject inconsistent header length,
malformed packages, reserved/occupied slots, and inactive bank. The
existing KUL2 allocator publishes a new directory only after verified
payload write. Checked NOR callbacks are scoped to the user bank
0x110000..0x190000 only for the typed publish; no generic memory writer,
no module execution, no legacy cable reintroduction. CRC-integrity
research cable-only profile, not cryptographic authentication. This
does not yet support all larger custom themes, theme selection/boot
art installation, or general full-bank restoration.

New exact research ELF /tmp/flux-threepack-live-theme-20261210/threepack.elf
Build ID 85759703dcf060c8; SHA256
2c67d9b71a0300bd454ce44cc8e7b2edccf9e789367ec3928f5b62ea628c9c16.
121820 B resident (+544 B), 548 B below 122368 release cap.
Arena 11776 B at 0x200017d4; RAM0 3444 used/396 free; stack reservation 5364.
Matching bank /tmp/flux-threepack-live-theme-bank-20261210
SHA256 e5d83917ecee41e31f032f7b9e675a8781eebce0d5c0b38eb117544fa2925ab8.
Matching catalog /tmp/flux-threepack-live-theme-catalog-20261210.
Compiled live-theme emulator test passed (8.05 s): abort, wrong build,
reserved/occupied slot, malformed checksum/length, exact default theme
and unrelated opaque objects, outside-bank byte preservation, TX idle,
LCD response. Broader suite 152 passed, 7 skipped, 3 separately selected.
No physical radio contact; research link intentionally emits no firmware
binary. Pack admission remains locked.

Host recovery hardening: load_recovery rederives canonical migration from
original raw backup rather than just trusting a separately hashed valid
directory, and rejects missing objects even with an updated checksum.
First-install path retains explicit factory semantics, checks full original
backup, calibration and (new journals) full-chip SHA256. Short calibration
reads rejected. 29 user-store/starter/pack tests passed, including new
substituted-bank and factory-backup cases. Actual live full-bank recovery
remains unimplemented.

Exact new linked firmware regression: both compiled five-page provisioning
and live catalog installation/SURF zoom tests passed (106.24 s). SURF-IQ
reported 119 valid frames, zero failed capture calls, 11152 Hz modeled rate,
normal return, 3876 B stack watermark free. User objects and non-user SPI
unchanged in catalog test; system provisioning independently matched bank.
These are model results, not RF measurement. The new theme path is only
research/emulator validated, not a supported physical host CLI. The release
cap is satisfied, but full restore, larger theme handling and independent
physical qualification are not complete. No flashable binary produced.

## Original B-chip KUL2 retention path (2026-12-10)

Rather than spending the remaining 548 B of firmware on a destructive
full-bank restore writer for an already packed radio, use the existing
KUL2 layout and copy-on-write module installs for normal upgrades.
This is an alternate qualified *research* path, not general recovery.
The named profile's physical provisioning gate remains locked.

Verified private December 9 2 MiB SPI backup at
`~/radio-backups/k6-fd6818b-pre-surf-fix-20261209/full-spi-before-surf-restoration.bin`
SHA256 `d6699a6e867e83a6b3699fc6f757b8e2177f73cd853de22723cf15e28ba5f957`.
Bank SHA256 `42dc3a2cfee6e3c97e61a3e0cf3f5656deb5cdd7ad812e80e03ef00904085a65`.
28 records, 54 free sectors. Original API34 SURF slot 0 has no stable
catalog ID marker; EXPLORE slot 8 has its stable marker but differs
from the new catalog. Both have valid cable-only CRC envelopes.
Slot 20 already contains the exact 334 B bundled theme. Many other
objects include opaque legacy data and modules needing optional Data
features: retain their bytes, do not imply runtime compatibility.
Backup predates the later slot 27 SURF FIX trial (29 records reported
after trial); cannot substitute old snapshot for a fresh on-radio backup.

Added `tools/k6_retained_upgrade.py`: double-read durable private bank
and calibration snapshot with source and target build binding, full-byte
post-boot verification (not just directory), and offline first-fit
copy-on-write feasibility review. Exact old slot plus SHA256 is required
for proposed replacements; different markers, ambiguous IDs, matching
unmarked labels, occupied opaque entries and insufficient contiguous
allocation fail closed. New serials in review are placeholders, not
replay-safe upload envelopes. The helper has no flash/serial-open route.
Radio ID is a caller-supplied binding, not independently attested.
No explicit physical replacement approval has been obtained.

On the actual December 9 snapshot the reviewed hypothetical operations:
slot 0 SURF 3540 B replace; slot 8 EXPLORE 3522 B replace; slot 20
334 B theme retain. Both replacements can allocate a fresh extent before
publication; 26 other objects unchanged, 54 free sectors after. Exact
research ELF 85759703dcf060c8 booted in Unicorn with full private SPI
snapshot seeded BEFORE boot and the matching five-page system bank.
User bank and calibration byte-identical after boot. Real LiveLink
performed the two approved-for-emulator-only replacements with fresh
serials and readback, matched predicted extents, retained all other
objects and non-user SPI, TX idle, LCD responded. 1 passed in 33.01 s.
Real-bank C allocator fault-injection exercised every one of 44 mutation
cutpoints over both replacements: either old or new exact complete object
set was recoverable, never a dropped unrelated object. 36 host/storage/
installer tests passed. Fault injection is a NOR model, not a physical
power-cut qualification. No physical radio accessed; no MCU image emitted,
firmware unchanged at 121820 B / 548 B release headroom.

Next: qualify independent release and host orchestration, including fresh
full-chip backup, physical identity check, retained bank/calibration,
explicit catalog replacement review and recovery/rollback plan. Full-bank
recovery after corruption or legacy migration remains a separate problem;
this route does not make such a recovery unnecessary. Do not open the
named-pack flash gate on the basis of an older private snapshot or
emulator evidence alone.

## Physical read-only backup and fresh upgrade rehearsal (2026-12-10)

AIOC e6af84bd on the known FD6818B reference returned live build
773cac6cbea9e419, protocol 5, 32 slots, 11776 B arena; receive standby,
TX idle, VFOs 146.560/446.000 MHz. Battery 6.65 V at initial probe.
Require charged battery/stable power before any physical firmware writes.
The orange FD6818 was not accessed. No reboot, PTT, tune, or SPI mutation
command was sent to the physical radio.

Fresh private backup:
`~/radio-backups/k6-fd6818b-pre-threepack-20261211T015003Z/`
2 MiB full SPI SHA256:
2b30949a6982bc43eca0ebc62af5ba8582f7eaa751ce13f9bc9cfba63e6ba213.
Repeat independent 512 KiB bank and calibration reads matched exactly.
Bank SHA256 1b10c84c16486595c5e8f1289960776732c6d901d8ae0de4aa979c9a46b017b1.
All 28 previous objects byte-identical, plus the verified slot 27
SURF FIX trial: 29 total. Same pre/post VFOs, idle RX, build ID.
Fresh review proposes exact old-digest replacements of slots 0 and 8,
retaining 27 other objects including theme 20 and trial 27; 51 free sectors.
The existing system directory was KSD1 for build 31b957433e21a993,
not an erased bank. Exactly three system sectors were non-erased.

Extended exact compiled emulator qualification: boot from this fresh SPI
snapshot WITHOUT pre-seeding the new system pages, verify raw bank and
calibration, provision all five pages over actual LiveLink and check
byte-exact complete bank and no non-system writes, then perform the two
copy-on-write catalog replacements and preserve 27 other objects.
The saved rollback candidate 773cac6cbea9e419 also boots with upgraded SPI,
screenshot works, TX idle, user bank/calibration unmodified.
Combined fresh-snapshot upgrade/rollback rehearsal passed (34.40 s).
Rollback image checksum verified against its previous receipt:
324e153d451d5a39111e36de6af04492ae57e20f2b1505e1a0b3b6fb356c8450.
This is a built firmware candidate, NOT actual MCU flash readback.
Bootability with upgraded storage is not full restoration of old module
or system-page semantics. A complete physical rollback remains unproven.

Clean upstream Aura checkout at c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac
regenerated with pinned profile and research overrides. Prior generated
tree preserved before regeneration. Rebuilt ELF byte-identical to the
tested original: SHA256 2c67d9b71a0300bd454ce44cc8e7b2edccf9e789367ec3928f5b62ea628c9c16.
Temporary objcopy comparison (deleted): raw linked 121820 B, SHA256
4711ec6c1dd8d2801b58142da29be6f61f5956c5f51429cb0984107281aaa181,
build 85759703dcf060c8, 548 B below release cap. Five-page bank and
resident API34 catalog also byte-identical, generated dispatch audit
passed. Research gate deliberately emitted no installable MCU image.
No full release admission or independent external review yet. Source
working tree remains uncommitted; no physical upgrade authorized by
these emulator results.

## Exact user-bank rollback and independent review (2026-12-10)

The archived system bank is build 31b957433e21a993 (pages 18, 19, 20),
NOT the running build 773cac6cbea9e419. The rollback candidate's exact
receipt disables K6_SYSTEM_INSTALL, K6_CHANNEL_PAGE, K6_SETTINGS_PAGE,
K6_IQ_PAGE; linked ELF includes legacy user_restore_command. Both archived
KUL2 directory copies validate independently (29 and 28 objects), and
the three old K6S envelopes validate their original build/CRC.
Added read-only tools/k6_rollback_review.py and tests, with private
old-system-bank.bin and review.json in the fresh backup's rollback-review
subdirectory. Original system SHA256
4954da4a8fc9ac4184999df76cd105ce0c1638d3cc73439491393ee65e26f98c.
No generic raw-write recovery path introduced.

Expanded exact fresh-snapshot upgrade rehearsal to use the saved old
compiled firmware's actual legacy CPS restore handler after rollback.
All 512 KiB of archived user bank restored byte-for-byte, including all
29 objects and both directory copies; adjacent partitions unchanged.
Subsequent simulated old-firmware reboot and live screenshot/status
passed, calibration unchanged, TX idle. 1 passed in 136.94 s.
Legacy restore uses actual framed CPS writes; bulk staged/final reads
are simulator memory inspection, not full serial-wire readback coverage.
The operation is destructive during transfer and requires a durable
backup and restart-from-begin on failure. The obsolete system region
remains updated: exact old system-region restoration and physical
bootloader rollback remain unproven. This is NOT complete SPI rollback.

Independent read-only Antigravity review ce2a807d70bd,
gemini-4-hydrogen-medium, completed successfully (no file edits or tests
performed by reviewer). Findings: non-atomic KSD1 replacement, missing
production live-v2 orchestration/admission, incomplete retention helper
backup contract, emulator evidence limits, CRC-only identity, legacy
full-bank destructive restore. Review independently confirms named
profile admission must remain closed. Archived original review with
private rollback evidence; no private backup data supplied to reviewer.
No firmware changes this pass.

Addressed host backup/retention contract: snapshot now captures complete
2 MiB SPI, independently rereads user bank and calibration, validates
identity before and after, persists full-chip SHA and repeat-read flags.
verify_retention validates all archived bytes and fresh full bank/cal.
Existing generic packed upgrade path now creates durable full-chip
backup BEFORE flash and verifies exact bank/cal both after flash and
after system provisioning, rather than relying solely on directory
equality. Named-profile rejection remains unchanged. Test doubles
exercise payload corruption with unchanged directory and calibration
corruption after system provisioning; both stop. 45 targeted host,
storage, rollback, starter and admission regression tests passed.
Broader legacy installer test run had 27 optional cases skipped, not
claimed passed. git diff --check clean.

Remaining: supported live-v2 host orchestration, precise rollback
strategy for the obsolete system bank, actual serial readback and
physical bootloader acceptance, stable radio power. The current
candidate is still 121820 B / 548 B release headroom. No physical radio
was accessed or written during this pass. No installable image emitted.

## Experimental compatibility cleanup (2026-12-10)

User explicitly accepts breaking changes; prioritize functionality/flash over
upgrade migration. Keep calibration backups, integrity checks, TX watchdogs
and runtime bounds. Old physical firmware remains untouched.

Unified bulk K6_UNIFIED_BULK=1: a single 0x7d read format for all three
rates (bounded counts 4/16/128 at 115200/192000/500000), exact completion
and CRC checks. Removed small-read opcode in final version. 121716 B with
small read, 121736 B without, versus 121820 B baseline. Final compiled
four-case integration passed. Host selects bulk based on advertised flag.

K6_LIVE_V2_ONLY=1 (late generated-source overlay): one prefix detector,
one request decoder, shared bounded symbol decoder for foreground,
module UI and cooperative cancellation; no V1 dispatch trampoline.
Updated LiveLink wire_v2 selector and K6_LIVE_V2_ONLY host environment.
121104 B, 1264 B headroom, build 2b63c3fd53956bb6, arena 0x2000180c /
11776 B, RAM0 3444 used / 396 free, stack reservation 5376 B.
Five matching pages and resident catalog regenerated. Five compiled
emulator cases passed (110.29 s), including active SURF screenshot/key
and wrong cancellation token rejection. 59 host tests passed, 4 xfailed.
ELF SHA256 27a58c094d1d4d0b70503f27b16b54e1234bb0d887e5d2ebed3712a9ec146c86.

K6_CURRENT_MODULES=1: remove unused API19 EXPLORE header implementation
and artwork; maintain the table slot as a no-op, no changes to other
callback offsets. Current EXPLORE uses full-frame API21. For packed
KUL2, directory lookup alone distinguishes absence; blank allocated
extent rejected as malformed. Executable loader accepts only ordinary
KM_F_LIB envelope, rejecting obsolete resident and executable page
formats in this profile. Typed system pages use separate current loader;
their format/validation remains intact. No TX or CRC validation removed.
C flag is opt-in, profile requires packed storage, Scan, experimental
system pages and no legacy host runtime. Native loader tests reject
wrong typed flags, old page loader calls, erased allocated objects and
bad tag; ordinary module loads successfully. Native suite 21 passed,
1 optional real-backup case skipped. Clean rebuilt experimental ELF
120796 B / 1572 B release headroom (308 B better than V2-only, 1024 B
better than previous 121820 B), build f0962e66caffe313, SHA256
7257ba7aa1127000fa2d559c94164f5036a62e6fd1e34b479af41222c24dcfca.
RAM layout unchanged. Five system pages and exact matching catalog rebuilt.
ELF /tmp/flux-threepack-current-modules-20261210/threepack.elf;
matching -bank and -catalog directories. Research-only; no installable
MCU image emitted, no device writes. All source changes remain local.

### K6T v9-only Designer cleanup

K6_THEME_V9_ONLY=1 removes old K6T v6/v7/v8 parsing and fixed-layout
frequency/name rendering branches in the experimental profile. CRC,
coordinate limits, layer and glyph validation unchanged. The build
marks generated source for the matching parser-page compiler; the
bank and catalog receipts carry theme_v9_only. Export with
tools/k6_theme_package.py export --v9-only, or launch the Designer
backend with K6_THEME_V9_ONLY=1. The bundled Flux preset now exports
345 B (v9). Legacy flat layouts gain separate name widgets and compact
frequency font, following the editor's default geometry; custom
layouts may need manual visual adjustment. The browser editor's
existing separate channel-name option gives precise authoring control.
No physical radio access or flash, no installable binary emitted.

120612 B linked MCU / 1756 B below release cap, 184 B saved this pass,
1208 B cumulative. Theme parser 3500 B vs 3624 B (-124 SPI bytes).
RAM unchanged: 11776 B arena at 0x2000180c, RAM0 3444 used / 396 free,
stack reservation 5376 B. Build 18c81ce27a85bd10, ELF SHA256
620601489dc86951441ea073b0ecd5d94bead5a9bfed9f6e1831463abd047ac0.
Artifacts /tmp/flux-threepack-theme-v9-20261210/threepack.elf,
matching -bank and -catalog paths. Native and Cortex-M0 parser parity
includes valid v9 presets, older v6/v8 rejection, truncation and
checksum corruption. Exact compiled live theme install test passed
(10.81s), rejects valid v6 and bad v9, preserves unrelated storage,
standby screenshot still works. Not yet a pixel-parity test of selected
v9 theme rendering, nor full regression on latest image.

### Restore experimental Base + Scan + Designer + Data (2026-12-10)

User goal is return to four packs. Current three-pack v9-only baseline
120612 B. Raw Data re-enabled measured 122780 B (412 B over reserve
cap), with configurable FSK still disabled; not complete Card Link.

K6_SHARED_WEAR_LEVEL=1 shares previously monomorphized flash read,
write, CRC verification, free-slot scan, load and save primitives for
8/64/212-byte records; generic wrappers retain per-length scratch.
No storage layout change, bounds/CRC or wear leveling removed.
Native Rust NOR model tests all three payloads, erase/reuse, duplicate
write suppression, partition boundaries, corrupt-record rejection.
Measured 121836 B with fixed-frame Data (944 B saved).
Enabling the required configurable FSK API (K6_CONFIG_FSK=1) yields
122556 B, 188 B above 122368 cap. K6_CURRENT_FSK=1 retires the older
fixed-frame RX start/ready/read and TX callbacks (ABI positions remain
safe failure stubs); retains configurable FSK and shared RX stop.
Old RF diagnostic modules using these retired API10/11 calls need
porting; no claim of old waveform compatibility. No TX interlock or
watchdog removed. Final four-pack research ELF 121924 B / 444 B
release headroom / 956 B physical headroom. Build d28d6e05dd13bc2d,
ELF SHA256 f4e12e606229de0290a98d8f7f7d2b9a96065ab44e4aefabc9255e1bc4d4fa6d.
Arena 11776 B at 0x2000180c, RAM0 3444 used/396 free, stack 5368 B.
Exact 5-page bank SHA256 7d2d35b1904e2fbd7ea26da8bcc20add7fba81e5b55b32a843fd3145286b2482.
ELF /tmp/flux-fourpack-current-fsk-20261210/fourpack.elf, matching
-bank and -catalog directories. Research catalog --data requires
linked configurable FSK function and includes API34 SURF (3492 B),
API21 EXPLORE (3474 B), API24 Card Link (6247 B), v9 theme (345 B).
Exact compiled emulator installed/read back all three, launched and
exited each normally (return 1,1,0), TX idle, preserved other SPI
regions, live screenshot passed (70.13s). This is menu/launch coverage,
not on-air FSK or Card Link transfer verification. Legacy Aura/PXK6
cable services still absent, serial IQ optional and not enabled.
31 host/native/model tests passed and one optional older catalog
fixture skipped; initial FSK fixture environment lacked SciPy,
rerun with system Python passed all 7 FSK/gating cases.
No installable firmware binary or pack admitted; no physical writes.

### Four-pack bench preparation

Physical read-only probe: original AIOC e6af84bd, existing build
773cac6cbea9e419, RX idle, TX off, battery 8.18 V. No physical writes.
Added tools/k6_live_system_provision.py: verify matching research page
receipt, page digests and reconstructed bank, current build/arena and
idle status; transfer all five pages via V2, no automatic mutation
retry; read back whole active directory and allocated sector prefix
over actual live transport. Unallocated tail is intentionally ignored
because the firmware lazily erases only used sectors. No serial opener,
flash command, admission bypass or installable MCU image in this tool.
Firmware remains 121924 B with 444 B release headroom.
Exact compiled four-pack emulator test using archived original physical
SPI snapshot (29 objects, old system bank) passed in 58.33 s. Actual
host installer uploaded and read back five pages, full simulated bank
matched expected bytes; no writes outside system bank during provisioning.
Installed SURF/EXPLORE/Card Link in vacant slots 28/29/30; all returned
normally and original 29 objects preserved, TX idle. Six focused host/C
installer tests passed, one optional case skipped. Still need controlled
bench flash path and fresh physical SPI comparison before actual upgrade.
No attempt at automatic migration, no physical RF or bootloader test yet.

### First physical experimental four-pack install (2026-12-11)

Explicit owner authorization to flash original FD6818B only, AIOC
e6af84bd. Preflight old build 773cac6cbea9e419, idle, battery 7.76 V.
Fresh full 2 MiB SPI and independent KUL2/calibration rereads matched
the prior verified snapshot exactly (full SHA256
2b30949a6982bc43eca0ebc62af5ba8582f7eaa751ce13f9bc9cfba63e6ba213).
Private backup and bench receipt:
~/radio-backups/k6-fd6818b-bench-fourpack-20261211T132735Z/.
Used exact research ELF d28d6e05dd13bc2d; objcopy raw binary is
121928 B (121924 linked section bytes plus 4 alignment bytes),
SHA256 f9a4295a1ebbd06245519f4b032f5e96db26d474eb7cc8b7f0197f8afae8674a.
Explicit one-device bench transfer; no general catalog/release admission.
Initial unpaced bootloader data command rejected. Confirmed valid 0x42
UPDATE response and restarted bootloader transaction using existing
32-byte paced writer; all 120 pages ACKed, END sent, radio booted
expected build. V2 live capability reports scanner/Designer/FSK/module
loader, API34, cable-only CRC integrity, no OTA or Sotto. Post-boot
battery 7.79 V, RX standby, TX off. Exact full 512 KiB original user
bank and calibration verified both after boot and after system-page
installation. Five pages 18/20/21/22/23 installed via live V2 writer;
16384-byte active bank prefix verified on physical transport.
Installed and read back SURF slot28 (3540 B), EXPLORE slot29 (3522 B),
Card Link slot30 (6295 B). Final full user-bank read confirmed all
29 old objects unchanged plus three new objects; calibration unchanged.
Final status idle/TX off, LCD buffer captured. Theme v9 package not
installed: no fourth vacant ordinary slot, old objects preserved.
Physical module execution, display appearance and on-air FSK still
untested; emulator module execution previously passed. Bootloader
ACKs and self-reported build ID, not a direct MCU readback.
No other radio touched. General release gate remains closed.
