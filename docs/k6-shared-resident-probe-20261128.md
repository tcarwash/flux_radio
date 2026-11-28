# Main-SRAM shared service: actual linked battery-event probe

**Experimental isolated build only; not a flashable release.** The prior
RAM0-only projection correctly rejected 976 bytes in the 356-byte spare
RAM0 region. The protected-stack profile has another option: main SRAM
below the stack, while preserving the existing module arena.

The isolated copied generated Aura tree links the actual C
`k6ss_bus_t K6_SHARED_RESIDENT` in .bss, not a synthetic byte reservation.
It calls the real shared-service initializer once, then feeds the existing
500 ms battery polling hook into a debounced LOW BATTERY publication.
Standby is configured Off. No API27 Rust dispatcher is enabled or connected;
the C packet bus is unused, and there is no duplicate linked Rust mailbox.
There is no UI, LED, power, SPI or TX control in this probe. The 500 ms
sample counter is nominal, not a reliable wall clock; production needs a
qualified time source and handling of a full notice shelf.

| Metric | Baseline | Probe |
|---|---:|---:|
| Flash bytes | 119344 | 120024 |
| Free RAM0 | 356 | 356 |
| Arena | 11776 | 11776 |
| Stack reservation | 6232 | 5244 |

The 976-byte symbol is at 0x20004798; total main-SRAM growth is 988 bytes
including probe counters and alignment. The experimental gate additionally
requires at least 4096 bytes linked stack reservation and 256 bytes free
RAM0; these are provisional engineering margins, not physical safety proof.
The 122880-byte application flash limit leaves 2856 bytes.

Full-board Cortex-M0 simulation with a temporary empty KUL2 bank and
battery ADC channel 1 at zero: booted, five real battery poll calls observed,
one trusted ERROR/ACK notice (LOW BATTERY) in actual linked SRAM after the
third low sample. No CPU fault. At 3899.76 virtual ms the existing host
stack watermark had 2676 bytes still painted. This is only the tested
boot/idle/battery path, not worst-case module, cable, IRQ, Sotto or TX stack.
Lean debug logging is compiled out, so the test reads the actual SRAM
record and hooks the real C function rather than relying on UART strings.

Evidence: `docs/evidence/k6-shared-resident-probe-20261128.json`.

## Reproduce offline

Copy the existing generated stack-mode Aura tree to a separate directory
named `aura-resident-probe-copy` (exclude target). Do not edit the normal
generated tree. The following helper compiles the C probe into the copied
archive and patches two exact Rust source anchors:

    python3 tools/k6_shared_resident_probe_overlay.py /path/to/aura-resident-probe-copy

Build that copy offline with the same baseline Cargo features and cfgs:
`blowfang-host,fd6818b,lean,spilib,txdog-quiet`, and
`k6_live_serial k6_remote_ui k6_user_store k6_memory_bank k6_ram0
k6_ram0_stack k6_config_fsk k6_lean_txdog k6_no_native_fm k6_font_subset
k6_raster_boot k6_serial_transport k6_no_ota k6_designer k6_shared_crc32
k6_no_sotto` (each passed as `--cfg NAME` in RUSTFLAGS alongside
`-C link-arg=-Tlink.x`). Use llvm-objcopy -O binary on the resulting ELF.
Run:

    python3 tools/k6_shared_resident_probe_sim.py IMAGE ELF

The helper is intentionally not part of the normal pack build. Next:
qualify worst-case stack with actual module/cable/IRQ paths, unify C and Rust
mailbox ownership before enabling API27, expose the VFO inbox and LED
arbitration, and only then consider physical testing. No radio was accessed.
