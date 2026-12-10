# Shared specialized settings editors — 2026-12-09

`K6_SHARED_EDITORS=1` builds on the gated shared settings + field-table
research profile. One 24-byte portable C record replaces the five numeric
and three text editor states in K6 SettingsUi. The existing descriptor
selects the editor kind; shared code implements the original decimal entry,
zero padding, decimal placement, coordinate hemisphere selection, multi-tap
character tables, 60-tick timeout, insertion/deletion/cursor and commit/cancel
rules. Coordinates continue to require explicit MENU confirmation even when
full; other numeric entries auto-commit at capacity. Text retains original
case policy (uppercase only callsign), NUL termination and editing display.
The K6 adapter maps single key events; repeats are ignored as before. The
normal channel/contact editors are unchanged. No new persisted format.

Hardware-dependent actions remain in the typed K6 backend, including battery
ADC calculation, bounds, offset retune, APRS frequency and coordinate
conversion and saving. Existing UI's stored-value rendering remains intact.
The common record is screen-independent. M4 execution of the policy is not
UV21 UI integration or physical qualification.

## Matched link and RAM audit

| Profile | MCU flash |
|---|---:|
| Original five-page + Inbox/PWM | 136024 B |
| Shared metadata/menu + field table | 136116 B |
| Shared specialized editors | 134680 B |

Incremental recovery 1436 B, net 1344 B versus five-page baseline; 5500 B
below all-resident 140180 B control. Remaining 12312 B above 122368 B release
ceiling. RAM0 used 3444 B vs 3564 B, free 396 B vs 276 B. Protected arena
11776 B and stack reservation 5300 B unchanged. ELF retained at
`/tmp/flux-fourpack-shared-editors.elf`; build log
`/tmp/flux-fourpack-shared-editors.log`. The research profile deliberately
refuses firmware emission/catalog admission. No radio access or promotion.

62 focused tests pass: actual C native/M0/M4 editor execution against
independent original behavior, all eight types, bounded buffers with canaries,
initial text including legacy 0xff, full/partial numeric entries, cancellation,
hemisphere toggles, timeout boundaries, cursor shifts, random event sequences,
invalid editor IDs, plus previous metadata/menu/field-map/formatter regressions.
Log `/tmp/flux-shared-editors-tests.log`. Actual linked interactive settings
flow, hardware timing and persistence are not yet qualified. The policy
harness does not execute K6 RF or calibration side effects.

Next: consolidate stored value presentation and the list view into a common
bounded view model, then measure a complete foreground settings component.
Keep working on multi-KiB improvements; don't claim the full menu symbol
footprint as removable or sacrifice module RAM, RF safety or recovery.
