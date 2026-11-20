# GP0/PB1 digital injection: isolated research plan

Status: **hypothesis, not validated on FD6818B**. Branch: `research/gp0-injection`, based on local `develop` at `b3cf087`. No live-radio access required for this stage.

## Evidence from this tree

- `c/k6/mod/gp0dma.c`, `gp0rx.h`, and `gp0tone.c` already use RFIC GP0 -> MCU PB1 as a **receive** bitstream; code 13 on REG_34 is the existing output route. These consumers assume PB1 is an input.
- `docs/k6-fd6818-audio.md` warns that the translated FD6818 guide register addresses do not always match the actual B chip; do **not** blindly apply BK4819 GPIO/CDCSS bit definitions.
- The proposed BK4819 REG_51 bit 14 external CDCSS source and REG_0A input status are **unconfirmed** on the FD6818B. REG_51 is used for tone-scanning by `c/k6/xdmr.c` and `c/k6/mod/ctcssprobe.c`; preserve it.

## Critical distinction

Reading RFIC GPIO input status with PB1 left in its normal input mode **does not** prove that MCU PB1 can drive GP0. A valid loopback test requires temporarily making PB1 an output, and must first disable RFIC GP0 output drive. Otherwise the two outputs can contend through the schematic's ~100-ohm series resistor. A resistor is not an adequate contention interlock.

## Safe sequence / stop conditions

1. **Offline first:** inspect actual Aura FD6818B GPIO configuration and REG_51/REG_0A semantics; compare upstream attempts and reported noise, recording precise revision and test method. No transmitter or firmware writes.
2. Build an opt-in module that snapshots REG_33, REG_34, REG_51, PB1 mode and relevant timer/DMA ownership. Refuse to start if GP0 DMA, IF capture, DMR, or other PB1 consumers are active. Refuse if RFIC output disable cannot be confirmed by readback.
3. With RF PA disabled and the chip's GP0 output explicitly tri-stated, drive PB1 at **static low/high only**; sample the RFIC input-status register if its B-chip semantics are confirmed. Restore PB1 to input before restoring RFIC output selection. Use a watchdog and unconditional cleanup for abort/error paths.
4. Only after static loopback is demonstrated, test a timer-driven low-rate pattern in RX/no-TX mode; compare software-toggled edges against timer/DMA edges for jitter and coupling. Characterize with external measurement if available.
5. Test whether CDCSS external-input selection actually routes modulation, initially **without RF PA enabled** and with a verifiable internal monitor. RF TX tests require a separate deliberate test plan and suitable load/measurement equipment.

## Noise hypotheses to discriminate

- Software-timed GPIO jitter (compare timer/DMA).
- Ground/supply coupling from MCU switching (compare edge rates and quiet windows).
- Internal CDCSS filtering/clock recovery (compare bit rate and modulation bandwidth).
- Contention from GP0 output not disabled (stop immediately if direction cannot be proven).
- RFIC subaudio path intrinsically narrowband (do not interpret a clean low-speed test as arbitrary waveform support).

## Separation from CW

Keep changes confined to this branch and a standalone opt-in module; no edits to CW keyer, PA envelope, or default TX configuration. No automatic activation on boot. Integration requires host tests for snapshot/restore and refusal paths before any radio test.
