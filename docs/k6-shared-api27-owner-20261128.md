# Experimental K6 API27 single-owner shared service

**Offline research, 28 November 2026. Not a release or flashable hardware
qualification. No device, SPI, RF, LED, standby, or inbox persistence touched.**

## Problem and implementation

The prior linked build had only 356 bytes of free RAM0 and reserved 5,244
bytes of main stack after adding a 976-byte `k6ss_bus_t` in main SRAM. API27's
independent Rust `K6MB_BUS` allocation is another 708 bytes and cannot safely
be enabled alongside the existing service.

The opt-in `k6_shared_resident` cfg changes the API27 Rust implementation to
resolve its mailbox static via `#[link_name = "K6_SHARED_RESIDENT"]`. The
C-owned `k6ss_bus_t` starts with a `k6mb_bus_t packets` field at offset
zero; Rust's `#[repr(C)] K6MbBus` reads and writes only that prefix. The
other 268 bytes of notifications, standby policy and accounting remain C-owned.

With only `k6_packet_mailbox`, the original Rust static remains intact.
With `k6_packet_mailbox + k6_shared_resident`, a missing C owner yields a
link error, not a fallback or duplicate. The resident initializer is still
called from the preexisting experimental `main.rs` probe before entering
the application loop. This path is *not* enabled by the standard build script.

## Safety and regression evidence

- Cross-language native executable: C initialization, Rust reads/writes of
  API27 packet fields, and C LOW BATTERY event publication share one address
  without clobbering packet state.
- Cortex-M0 C asserts: bus at offset zero, 708-byte mailbox, 976-byte
  resident layout, notification and standby offsets.
- Actual full-application linked ELF includes six API27 callbacks, a single
  `K6_SHARED_RESIDENT` BSS symbol and no separate `K6MB_BUS`.
- The fail-closed `tools/k6_shared_api27_link_gate.py` checks actual ELF
  symbols, RAM0, arena, main stack, flash limit, and rejects missing callbacks
  or duplicated mailbox symbols. 44 targeted tests passed, including the
  stack-scenario measurement guard checks.
- Full-board Cortex-M0 simulation: normal boot, five real battery polls,
  exactly one trusted LOW BATTERY notification after debounce, no CPU fault.
  Stack watermark still painted: 2,676 bytes, **only in this idle/battery
  path**, not worst-case.

| Linked measurement | API27 + resident probe |
|---|---:|
| Application binary | 122,016 bytes |
| Application flash limit | 122,880 bytes |
| Flash remaining | **864 bytes** |
| RAM0 remaining | 356 bytes |
| Module arena | 11,776 bytes |
| Linked main-stack reservation | 5,244 bytes |
| Resident C shared service | 976 bytes |
| Duplicate Rust mailbox | Absent |

The flash allowance is now extremely tight. A VFO, LED, persistence or
standby UI integration must make room or pass a fresh linked size gate.
Stack watermark is not a worst-case safety margin; module execution, cable
serial, packet transfer, modem activity and interrupts remain unqualified.

## Follow-up emulator stack scenarios

The reproducible `tools/k6_shared_api27_stack_scenarios.py` ran the same
linked image through an additional 60-million-instruction boot/idle phase,
then key presses/releases for Up, Down, Menu and Exit, followed by a
simulated programming-cable handshake (`PROGRAMBF-K6BLWF`). The cable
reply grew from 24 to 38 UART bytes; the RX queue drained. No CPU faults,
power-off events, or extra stack watermark consumption occurred:
**2,676 bytes remained painted in every phase**. This is a useful sample
but is **not** worst-case stack qualification. Module execution, live
serial installation, modem RX/TX and concurrent interrupts are untested.

The script accepts `IMAGE ELF` and needs the offline Unicorn dependency:

```sh
uv run --no-project --offline --with unicorn \
  python3 tools/k6_shared_api27_stack_scenarios.py IMAGE ELF
```

## Reproduce without touching the normal generated tree

Use the isolated already-resident-probed Aura generated tree from the prior
probe; copy it to a new directory whose basename begins with
`aura-shared-api27-copy`. Leave the normal
`firmware/k6-aura/build/aura-fd6818b-port` untouched.

```sh
python3 tools/k6_shared_api27_probe_overlay.py /path/to/aura-shared-api27-copy
```

The helper checks that the copied `main.rs` already initializes the C
resident service and the compiled resident C archive is present. This overlay
adds opt-in mode registry (API26), packet mailbox (API27) and the existing
LOOPBACK-EMU-only dispatcher to the copy.

Compile `aura` offline with the resident-probe feature set documented in
`docs/k6-shared-resident-probe-20261128.md`, adding these exact flags:

```sh
--cfg k6_mode_registry --cfg k6_packet_mailbox --cfg k6_shared_resident
```

Then extract the application image using
`llvm-objcopy -O binary ELF IMAGE`. Audit:

```sh
python3 tools/k6_shared_api27_link_gate.py ELF IMAGE
uv run --no-project --offline --with unicorn \
  python3 tools/k6_shared_resident_probe_sim.py IMAGE ELF
python3 -m pytest -q tests/test_k6_shared_api27_owner.py \
  tests/test_k6_shared_api27_gate.py tests/test_k6_packet_mailbox_overlay.py \
  tests/test_k6_packet_dispatch.py tests/test_k6_shared_resident_probe.py \
  tests/test_k6_shared_services_budget.py
```

The current generated-copy workspace used for verification is
`/storage5/dev/aura-shared-api27-copy-20261128` and is deliberately
outside the source checkout. Evidence is
`docs/evidence/k6-shared-api27-owner-20261128.json`.

**Follow-up (28 November):** Real compiled HOST PROBE, KISS and API27
modules plus the full virtual cable upload/readback path now pass with
runtime stack-pointer sampling. The copied C loader and cable capability
record required separate API27 updates; see
`docs/k6-shared-api27-workload-20261128.md`.
Full modem/IRQ stress and hardware testing remain open. Actual radio
notification delivery, VFO inbox, physical KUL2 writes, LED and standby
behavior remain disabled.
