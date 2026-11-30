# Flux SURF launch repair — 2026-11-29

## Root cause

The packaged SURF module is 9,616 bytes. Clang for Cortex-M0 confirms its
runtime sf_t state is 1,836 bytes. The existing 11,776-byte module arena
retains 1,040 bytes for the host LCD callback stack. After the module
envelope (24 B) and code (9,616 B), there are only:

    11776 - (9616 + 24) - 1040 = 1096 bytes

SURF returns -4 from k6_main before its first screen is drawn. Our old
hotkey tests used a small synthetic module; old SURF unit tests gave the
module scratch without deducting the host LCD stack.

A read-only live serial status check on /dev/ttyUSB0 received no response,
so the specific physical radio's firmware/installed module cannot be
verified from this session.

## Fix

A **Scan-only** guarded 1,024-byte module-arena increase is selected by
K6_SURF_ARENA=1, requiring Scan and K6_RAM0=stack. The other K6 profiles
keep their original 11,776-byte arena; Scan uses 12,800 bytes. The extra
arena is taken from the main-stack reserve (not RAM0 free memory, and
without disabling or truncating SURF). The build remains guarded by strict
SRAM/owner/link checks with at least 4,096 bytes of main stack required.

The full module is otherwise unchanged, including the waveform, waterfall,
carets, scan processing, repeater database, and user controls. Fresh Scan
pack builds now fail early with an explicit SURF launch/scratch-budget
error if a later module binary exceeds the qualified available memory;
a binary that merely fits the SPI slot is not considered runnable.

## Linked measurements

| Profile | Arena | Main stack reserved | RAM0 free | Firmware |
| --- | ---: | ---: | ---: | ---: |
| Base | 11,776 B | 5,744 B | 276 B | 99,288 B |
| Base + Scan | 12,800 B | 4,704 B | 276 B | 113,924 B |
| Base + Designer + Scan + Data | 12,800 B | 4,320 B | 352 B | 122,004 B |

SURF scratch increases from **1,096 B to 2,120 B** against
sizeof(sf_t)=1,836 B; 284 B remain for the optional remembered-peaks list.
The full-feature firmware still has 876 B free flash, above the existing
512 B link gate but below our preferred 1.5 KiB.

## Actual-image simulation

With the **old** linked firmware and the real packaged SURF module in
synthetic KUL2 slot 22, the BAND key triggers:

    K6 LIB loaded slot=22 r=9616
    K6 MOD ... scratch=1096 B
    K6 MOD ret=-4 (0xfffffffc) in 0 ms

The **new** linked image with the same module and KUL2 contents reports:

    K6 LIB loaded slot=22 r=9616
    K6 MOD ... scratch=2120 B
    K6 MOD say surf screen begin
    K6 MOD say surf screen ready
    K6 MOD say surf first sweep begin
    K6 MOD say surf first sweep done

No virtual SPI changes occurred, and no physical RF operation occurred.
Proof is in /tmp/flux-surf-original-failure.stderr and
/tmp/flux-surf-launch-emulator.json. The compiled emulator is in
tools/k6_surf_launch_fullboard.py, with unit/optional fullboard checks in
tests/test_k6_surf_arena_profile.py.

## Outstanding issues

Four existing SURF timing/caret behavior tests fail on unmodified surf.c
even when run independently: refresh-sweep key latency, pulsed-station
caret location, and caret fall while paused in hold or monitor modes.
They are not part of the module launch fix; their assertions were not
weakened.

The user's physical radio and installed SURF image remain unverified.
No flash, SPI erase, RF transmission, or push to origin occurred.
