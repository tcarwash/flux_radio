# Shared resident inbox -> factory VFO unread marker

**2026-11-28 — isolated emulator-only milestone; not a production pack.**

The previously linked 976-byte C-owned `K6_SHARED_RESIDENT` includes the
existing 708-byte API27 packet mailbox and the bounded four-entry notification
box. The host already publishes a trusted LOW BATTERY event after three
consecutive low battery samples, but until this experiment, the real VFO
display had no read path into that resident notification box.

This experiment adds `k6_shared_vfo_unread()`, a zero-allocation, read-only
C adapter to the **same** resident bus, and an opt-in factory-VFO
`!` marker at x=74 in the first LCD row (between standard DW and VX
status fields). It requires `--cfg k6_shared_vfo_badge`, compiled
only into a separate Aura generated copy. The default firmware and
all firmware pack selection logic remain unchanged.

**Scope and permissions:** The indicator is intentionally not an inbox
screen. It never acknowledges, expires, dismisses, or interprets any
notice; it cannot run a user action, transmit, key PTT, touch LED GPIO,
wake/standby, or access SPI persistence. The resident owner is never
duplicated. Custom Designer layouts retain their own drawing path:
this marker appears only when the *factory standby renderer* is used,
not by overwriting a custom Designer theme.

Sotto is explicitly **out of scope**. No Sotto source, protocol, service
API28–31, test model, or pack selection was modified. The existing
append-only module ABI and API27 owner remain unchanged; the same
linked SRAM/flash gates and selected ABI compatibility tests apply.

## Linked image audit

| Metric | Previous API27 | Opt-in badge | Change |
|---|---:|---:|---:|
| Firmware image (limit 122,880 B) | 122,016 B | 122,096 B | +80 B |
| Flash free | 864 B | **784 B** | -80 B |
| RAM0 free | 356 B | 356 B | 0 |
| Arena | 11,776 B | 11,776 B | 0 |
| Main stack reservation | 5,244 B | 5,244 B | 0 |
| Shared C owner | 976 B | 976 B | 0 |
| Linked Rust/C API27 callbacks | 6 | 6 | 0 |

The custom badge is small enough to fit in the narrow margin but
does not create enough room for a real interactive VFO inbox. More
flash reduction is required before adding navigation and actions.

## Full-board display evidence

`tools/k6_shared_vfo_badge_sim.py` boots the actual linked Thumb image
in Unicorn with a temporary, empty virtual KUL2 directory and compares
two *otherwise identical* board runs:

- **Healthy battery (ADC1=4095):** no trusted warning, unread=0,
  factory VFO draws no marker (zero pixels in the badge region).
- **Low battery (ADC1=0):** resident battery callback publishes the
  trusted warning after debounce, unread=1. The real VFO renderer
  reads the resident C adapter and draws exactly five pixels for
  the `!` glyph in the reserved x=74 status slot.

Both runs covered repeated VFO draw calls, returned without CPU faults,
and preserved the virtual SPI image byte-for-byte. The successful
read-only display does not imply an inbox reader or live packet
notification producer; those are subsequent integration tasks.

```sh
# The user-created copy must have the earlier C/Rust resident API27 owner.
python3 tools/k6_shared_vfo_badge_probe.py \
  /path/to/aura-shared-vfo-badge-copy-probe
# Build this copy with the exact earlier API27 RUSTFLAGS, adding:
# --cfg k6_shared_vfo_badge
# Extract the ELF to a matching .bin with llvm-objcopy.
python3 tools/k6_shared_api27_link_gate.py ELF IMAGE
uv run --no-project --offline --with unicorn --with numpy \
  python3 tools/k6_shared_vfo_badge_sim.py IMAGE ELF
```

Do not flash this image to physical hardware: the copied C loader
uses CRC-only simulation authentication, and no physical timing or power
safety has been qualified.

## Regression checkpoint

The related Python/C and ABI compatibility suite passed **155 tests** (four
optional cases skipped). All **six** virtual API27/serial/AFSK module
regressions passed on the new badge image, and the virtual cable V5
capability query plus 252-byte KUL2 install/readback passed with Designer
advertised and API27 intact. The module paths preserved the previously
observed 2,644-byte main-stack SP margin, and cable install 2,940 bytes.
No firmware source or file belonging to Sotto was changed.

## Remaining work

Interactive list/details with local-gesture-only ACK, OPEN and DISMISS;
sensible placement in Designer themes; catalog read/privacy policy;
live validated provider message previews; host-event updates from real
TX/serial/install activity; LED ownership and standby guards; guarded
KUL2 inbox consent/persistence; physical evaluation. These require
additional flash margin and explicit release testing. Sotto remains
outside implementation scope, with only compatibility checks.

Evidence: `docs/evidence/k6-shared-vfo-badge-20261128.json`.
