# Flux K6 MENU and programmable hotkey stabilization

**Date:** 2026-11-29. **Scope:** K6 FD6818B Base + Designer + Scan + Data, local native Inbox, no physical radio access.

## Confirmed source regression

`firmware/k6-aura/apply-band-surf-shortcut.py` replaced the standard BAND
short-press handler with an unconditional `host_dispatch_module(...,"SURF")`
for the usual Scan-enabled host image. This ignored an explicitly saved
native BAND short-key assignment such as SCAN, MONITOR, POWER, or LIGHT.
The global action interceptor already handled installed module action IDs
32..254, so those bindings were unaffected by this specific branch.

The fixed builder preserves the historical **default BAND=9 → SURF**
shortcut, but respects explicit built-in or NONE assignments instead
of silently calling SURF. On no-scan builds the existing legacy
SCAN fallback for assignment 9 is retained. BAND=9 now displays as SURF
in the settings selector and remains reachable while stepping between actions;
NONE (0) remains a deliberate no-op. The long-action error beep
also now recognizes an installed module provider action ID rather than
treating it as `KeyFunction::None`.

This does **not** change the K6_ACTION ABI, library slots, module signing,
serial transport, designer, Sotto, or the native Inbox.

## Real compiled full-board evidence

Rebuilt from pinned Aura `c3aeb17a` using isolated, offline firmware and
Sotto source checkouts, with the same service/headroom/native Inbox
flags as the earlier lab image. The image is a CRC-only **simulator build**,
not a signed hardware release.

`tools/k6_hotkey_fullboard.py` seeds an actual KUL2 module named SURF
with a declared K6_ACTION(32) and a harmless return code of 73. An
ephemeral Unicorn K6Board executes the **real keypad scanner**:

- Default BAND (setting 9): exactly one SURF provider launch, return 73.
- Reassigned BAND (setting 6 / SCAN): invokes native `scan::enter`
  with **zero** SURF dispatches and zero module launches.
- SIDE1 short assigned action 32: one `key_module_run` and one
  authenticated module load/return 73.
- Native MENU → CATALOG → installed module: exactly one module launch,
  return 73; no shortcut bypass of the module loader.

All four cases pass; none modifies simulated SPI. The regression is
exercised through actual K6Board key injection, not by fabricating
pending-module RAM or calling the handler directly.

**Selected new image:** 121,996 / 122,880 bytes; **884 bytes flash free**,
unchanged **356 bytes RAM0 free**, 976-byte C-owned resident, 11,776-byte
arena, 5,240-byte reserved main stack. The exact final simulator image SHA256 is `84487f673720aa95ef5f5d1419f41cb46433e12f452fffbf559ffeb117684231`.
These are narrow margins; physical
worst-case stack, IRQ/PTT, power-cycle, and signed-module qualification
remain unverified.

Reproduce on an exact linked build:

```sh
K6_SIM_HOTKEY_IMAGE=/path/to/flux-hotkey-rc.bin \
K6_SIM_HOTKEY_ELF=/path/to/target/thumbv6m-none-eabi/release/aura \
uv run --no-project --offline --with pytest --with unicorn --with numpy --with scipy --with pyserial \
  python -m pytest -q tests/test_k6_hotkey_fullboard.py
```

The original unmodified native Inbox lab binary should fail the
BAND=SCAN case, demonstrating that a passing result depends on the fix.

## Outstanding physical checks

Confirm whether the newly flashed radio includes this patch (previous
images do **not**). On a controlled, non-transmitting bench check:
BAND default opens installed SURF, selecting another built-in BAND
function obeys it, SIDE1/SIDE2 saved module bindings launch the intended
module, and MENU→CATALOG lists, launches, returns and exits safely.
Record actual firmware build identity and recovery path before flashing.
No physical radio was used for this work.
