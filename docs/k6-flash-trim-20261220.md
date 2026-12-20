# K6 4-pack flash trim (2026-12-20)

Base + Scan + Designer + Data, CE profile, Flux theme, clean generated tree.
The application limit is 122,880 B.

| Image | Linked flash | Free |
|---|---:|---:|
| main at `0e60528f` | 122,344 B | 536 B |
| With the trim (`K6_SIZE_TRIM=1`, default in native Inbox builds) | 120,252 B | 2,628 B |
| Base + Data, before and after | 107,348 B, 105,284 B | 15,532 B, 17,596 B |

`K6_SIZE_TRIM=0` reproduces the earlier image byte for byte (apart from the build
identity, which depends on the checkout). `.bss`, RAM0, the arena and the stack
reservation are unchanged.

## What changed

Edits are in `firmware/k6-aura/apply-size-trim.py`. Savings are approximate,
measured by applying them one after another to the 4-pack.

| Change | Saved |
|---|---:|
| Load settings in an out-of-line helper. Inlined, LLVM chose stored or default separately for each field | 612 B |
| Send CPS and live replies as they are built (`frame::send`), with no encode buffer | 420 B |
| Compiler: no jump table under 8 cases, merge shared tails of 2 instructions | 272 B |
| Drop 7 serial trace lines that nothing in the repository reads | 260 B |
| Shorten 8 refusal and mailbox lines that nothing parses | 232 B |
| Cut channel names with `str::get` (drops the slice-panic formatter) | 196 B |
| Build the two VFO sides with one helper | 96 B |
| One page sender for the normal and running-module screenshots | 60 B |

Serial lines that tools, tests or docs rely on are unchanged (`K6 MOD say/run/ret/tx`,
`K6 LIB put/run`, `K6 MENU open/run`, `K6 LCD hook`, `K6 CABLE`, `NOTIFY`, `K6 PANIC`).
Lines no longer printed: FSK start begin/done, LCD flush no hook / no module context,
`K6 MODE return=AURA`, `K6 MENU open queued`, `K6 MENU host`. The return codes
for those cases are unchanged.

## Measured but not used

| Candidate | Further saving | Why not |
|---|---:|---|
| `-arm-promote-constant` | 480 B | Off by default in LLVM and little used; needs its own qualification |
| Linker `--icf=all` | 124 B | Gives distinct functions one address; kept in reserve |
| Other inline thresholds (0 to 30) | none | 12 (current) and 14 are the best |
| GVN hoist/sink, IR outliner, IPRA, Cortex-M0 CPU target and about 20 others | 0 to 112 B, or larger | Too small for the risk, or a regression |

## Evidence

- `tools/k6_size_trim_compare.py OLD NEW --bundle .../modules/surf`: both images
  booted in the emulator with blank and three seeded sets of VFO, channel and settings
  records. The LCD and every framed cable reply (CAPS, INFO, STATUS, READ,
  SCREENSHOT, BURST, an unknown request, RUN, and the replies served while SURF ran)
  matched. App state differed only in tick counters and struct padding.
- `tools/k6_hotkey_fullboard.py` and `tools/k6_surf_launch_fullboard.py` pass on both.
- `tests/test_k6_size_trim.py`: the overlay applies once, restores exactly, refuses
  unknown source, and `frame::send` gives the bytes `frame::encode` gives.

Emulator evidence only. The image has not been flashed to a radio.

## Seen on main, not changed here

- Packs without Data (Base, Base+Scan, Base+Designer, Base+Scan+Designer) link, then
  stop at the native Inbox link gate with `RAM0 reserve breached`, with or without
  the trim. The Base image had 220 B of RAM0 free.
- Rebuilding a 4-pack on a generated tree that was not reset
  (`K6_AURA_RESET_GENERATED=0`) stops at `missing module key_down callback`, also with
  or without the trim.

## Host tests

`pytest tests -k "k6 or theme or flux"` on the development machine, branch and main side
by side: 2,767 passed and 198 failed on both, with the same failing tests. Teardown errors
were 98 on the branch and 97 on main. The extra one, `test_workbench_audio_status_reboot`,
passes its own checks; the error is a leftover-thread check from an unrelated pytest plugin
installed on that machine, and main gives it too when the test is run alone.
